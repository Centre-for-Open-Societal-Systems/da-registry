"""A Keycloak user for each person in the DA register and in the Staff register.

Everyone in the register (development agents, supervisors, officers, the
administrator) signs in to DA Services with a Keycloak account. Once a record
is approved and has its DA-ID, the celery worker creates that account:

- username: the DA-ID;
- first name, last name, email: from the record;
- an attribute (DA_KEYCLOAK_RECORD_ATTRIBUTE, "da_record_id") holding the
  record's internal_record_id, which the token carries so DA Services can open
  the record without searching for it;
- roles by position (DA_KEYCLOAK_ROLES);
- no sign-in secret: the registry never gives an account one, and no two
  accounts ever share one. The person sets their own through the invite mail.

Keycloak then mails the person a link to choose their own sign-in secret (its
"execute actions" mail, action UPDATE_PASSWORD): the mail carries a link and
nothing else, and the link is good for DA_KEYCLOAK_INVITE_LINK_SECONDS. Until
the link is used nobody can sign in to the account. Only an account this code
created is invited, once; an account Keycloak already had keeps what it has.
The realm needs its email (SMTP) settings. A mail that could not be sent does
not undo the account: it is tried again (invite_status FAILED, invite_error).
DA_KEYCLOAK_INVITE_EMAIL "false" switches the mail off, for a realm without
email settings: an administrator then sets each account's secret in Keycloak.

A username or an email that Keycloak already has is not created again: the
attribute and the roles are put on that account. An account that already
carries another record's id is left alone and the record fails with a reason:
two people in the register share an email, and one of them must be corrected.

The Staff register goes the same way, with the Staff ID as the username, a
switch of its own (STAFF_KEYCLOAK_USERS_ENABLED) and roles of its own
(STAFF_KEYCLOAK_ROLES): the two registers share position codes for different
posts (EXECUTIVE_OFFICER), so one never gets the other's roles.

Each register is off until its switch is "true", so a deployment does nothing
until the service account has the rights and the settings are in.

When it runs: after the platform's worker task that gives a record its DA-ID,
and every DA_KEYCLOAK_RETRY_SECONDS for what is due. What was done is kept in
the table da_keycloak_users, one row per record, so a record is not sent twice
and a failure can be read (status FAILED, last_error).

A failure, of an account or of a mail, is tried again after a wait that grows
(retry_plan: 2 minutes, 5, 15, 1 hour, 3 hours, then every 6 hours) for
DA_KEYCLOAK_RETRY_DAYS, then left for an administrator. One record never holds
up the others: Keycloak refusing a record's request (403, 5xx) is that
record's failure and the run goes on; three in a row stop the run, which
carries on next time with the records never tried first. Keycloak out of reach
(no connection, no token) touches no record and counts no try. Why the last
run stopped, and since when, is the one row of the table da_keycloak_runs.

Not covered: a later change of name, email or position is not carried to
Keycloak, and an account is not disabled when its record stops being active.

Settings (environment of the celery worker):
  DA_KEYCLOAK_USERS_ENABLED       "true" to switch it on for the DA register
  STAFF_KEYCLOAK_USERS_ENABLED    "true" to switch it on for the Staff register;
                                  the settings below are for both
  DA_KEYCLOAK_ADMIN_URL           https://<keycloak>/admin/realms/<realm>;
                                  default: derived from the token URL
  DA_KEYCLOAK_TOKEN_URL, DA_KEYCLOAK_CLIENT_ID, DA_KEYCLOAK_CLIENT_SECRET
                                  the service account; default: the DA_AWE_*
                                  / Master Data client the worker already uses
                                  (register_domain/services/awe_service_token.py).
                                  It needs the realm-management roles
                                  manage-users, view-users, query-users and,
                                  for client roles, view-clients.
  DA_KEYCLOAK_RECORD_ATTRIBUTE    default "da_record_id"; must be an attribute
                                  of the realm's user profile
  DA_KEYCLOAK_INVITE_EMAIL        on unless "false": Keycloak mails each new
                                  account a link to set its own sign-in secret
  DA_KEYCLOAK_INVITE_ACTIONS      default "UPDATE_PASSWORD"; comma separated
                                  Keycloak required actions, e.g.
                                  "UPDATE_PASSWORD,VERIFY_EMAIL"
  DA_KEYCLOAK_INVITE_LINK_SECONDS how long the link works, default 259200
                                  (3 days)
  DA_KEYCLOAK_INVITE_CLIENT_ID, DA_KEYCLOAK_INVITE_REDIRECT_URI
                                  optional, together: where the person lands
                                  after the link (a client of the realm and
                                  one of its valid redirect URIs)
  DA_KEYCLOAK_ROLES               JSON, position code -> roles, "*" for every
                                  position; a role is "client-id:Role name"
                                  or "realm role":
                                  {"*": ["da-services:User"], "SUPERVISOR": ["da-services:Supervisor"]}
  STAFF_KEYCLOAK_ROLES            the same for the designations of the Staff
                                  register; without it a staff account gets no role
  DA_KEYCLOAK_BATCH               records per run, default 25
  DA_KEYCLOAK_RETRY_SECONDS       default 600: how often it looks again, and
                                  the first wait after a failure
  DA_KEYCLOAK_RETRY_DAYS          default 7: for how long a failure is tried
                                  again
  DA_KEYCLOAK_MAX_ATTEMPTS        optional cap on the tries; by default one
                                  more than the retry plan has waits
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Any

import httpx
from sqlalchemy import text

from .contact_uniqueness import REGISTERS

_logger = logging.getLogger("da-keycloak-users")

TABLE = "da_keycloak_users"
# The platform's worker tasks after which a record has its DA-ID.
TRIGGER_TASKS = frozenset({"functional_id_allocation_worker", "functional_id_updation_worker"})
# One run at a time across worker processes and replicas.
_ADVISORY_LOCK = 760417211
# One row: when the last run was, and why it stopped if it did (RUN_OUTCOME).
RUNS_TABLE = "da_keycloak_runs"
# Keycloak refusing this many records (or mails) in a row is Keycloak's trouble,
# not theirs: the run stops there and goes on at the next one.
STOP_AFTER = 3
# The waits between the tries of one failure, in seconds; the last is repeated
# until DA_KEYCLOAK_RETRY_DAYS are covered (retry_plan).
RETRY_STEPS = (120, 300, 900, 3600, 10800, 21600)

CREATE_TABLE = f"""
    CREATE TABLE IF NOT EXISTS "public"."{TABLE}" (
        internal_record_id VARCHAR PRIMARY KEY,
        functional_record_id VARCHAR,
        keycloak_user_id VARCHAR,
        status VARCHAR NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        last_error TEXT,
        updated_at TIMESTAMP NOT NULL DEFAULT now(),
        invite_status VARCHAR,
        invite_attempts INTEGER NOT NULL DEFAULT 0,
        invite_error TEXT,
        invite_at TIMESTAMP,
        account_closed BOOLEAN NOT NULL DEFAULT false,
        account_error TEXT,
        account_at TIMESTAMP
    )
"""

# The invite columns, for a table made before they existed. Read first, so the
# ALTER (a short table lock) runs once and not on every run.
INVITE_COLUMNS = {
    "invite_status": "VARCHAR",
    "invite_attempts": "INTEGER NOT NULL DEFAULT 0",
    "invite_error": "TEXT",
    "invite_at": "TIMESTAMP",
}
# Whether this code disabled the account because its record is not active
# (follow_status), what Keycloak said when that last failed, and when.
ACCOUNT_COLUMNS = {
    "account_closed": "BOOLEAN NOT NULL DEFAULT false",
    "account_error": "TEXT",
    "account_at": "TIMESTAMP",
}
# A closing or opening that failed is tried again after this many seconds.
ACCOUNT_WAIT = 900
EXISTING_COLUMNS = f"""
    SELECT column_name FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = '{TABLE}'
"""

# The registers by the name in their settings; their tables are named once, in contact_uniqueness.
REGISTER_TABLES = dict(zip(("DA", "STAFF"), (register.register_table for register in REGISTERS), strict=True))
# The people of every register; a statement reads those of the registers that are on.
_COLUMNS = ("internal_record_id, functional_record_id, first_name, middle_name, last_name, email, position, "
            "record_status, created_at")
PEOPLE = "(" + " UNION ALL ".join(
    f"""SELECT '{name}' AS register, {_COLUMNS} FROM "public"."{table}\"""" for name, table in REGISTER_TABLES.items()
) + ")"

PENDING = f"""
    SELECT d.internal_record_id, d.functional_record_id, d.first_name, d.middle_name, d.last_name,
           d.email, d.position, d.register
    FROM {PEOPLE} d
    LEFT JOIN "public"."{TABLE}" k ON k.internal_record_id = d.internal_record_id
    WHERE d.register = ANY(CAST(:registers AS text[])) AND d.record_status = 'ACTIVE'
      AND d.functional_record_id IS NOT NULL AND d.functional_record_id NOT LIKE 'TEMP-%'
      AND (k.internal_record_id IS NULL
           OR (k.status = 'FAILED' AND k.attempts < :max_attempts
               AND k.updated_at < now() - make_interval(secs => (CAST(:delays AS integer[]))[LEAST(k.attempts, :steps)])))
    ORDER BY (k.internal_record_id IS NOT NULL), d.created_at
    LIMIT :batch
"""

RECORD_OUTCOME = f"""
    INSERT INTO "public"."{TABLE}"
        (internal_record_id, functional_record_id, keycloak_user_id, status, attempts, last_error, updated_at,
         invite_status)
    VALUES (:id, :da_id, :user_id, :status, 1, :error, now(), :invite)
    ON CONFLICT (internal_record_id) DO UPDATE SET
        functional_record_id = EXCLUDED.functional_record_id,
        keycloak_user_id = COALESCE(EXCLUDED.keycloak_user_id, "{TABLE}".keycloak_user_id),
        status = EXCLUDED.status,
        attempts = "{TABLE}".attempts + 1,
        last_error = EXCLUDED.last_error,
        updated_at = now(),
        invite_status = COALESCE("{TABLE}".invite_status, EXCLUDED.invite_status)
"""

# Accounts this code created that still wait for their invite mail: never sent,
# or failed and due again. An account made before the mail was switched on has
# no invite_status and is never mailed.
INVITES_PENDING = f"""
    SELECT internal_record_id, functional_record_id, keycloak_user_id
    FROM "public"."{TABLE}"
    WHERE keycloak_user_id IS NOT NULL
      AND (invite_status = 'PENDING'
           OR (invite_status = 'FAILED' AND invite_attempts < :max_attempts
               AND invite_at < now() - make_interval(secs => (CAST(:delays AS integer[]))[LEAST(invite_attempts, :steps)])))
    ORDER BY (invite_status = 'FAILED'), updated_at
    LIMIT :batch
"""

INVITE_OUTCOME = f"""
    UPDATE "public"."{TABLE}"
    SET invite_status = :status, invite_attempts = invite_attempts + 1, invite_error = :error, invite_at = now()
    WHERE internal_record_id = :id
"""


_ACCOUNTS = f"""
    SELECT k.internal_record_id, k.functional_record_id, k.keycloak_user_id
    FROM "public"."{TABLE}" k
    JOIN {PEOPLE} d ON d.internal_record_id = k.internal_record_id
    WHERE d.register = ANY(CAST(:registers AS text[])) AND k.keycloak_user_id IS NOT NULL AND k.status IN ('CREATED', 'LINKED')
      AND {{which}}
      AND (k.account_error IS NULL OR k.account_at IS NULL OR k.account_at < now() - make_interval(secs => :wait))
    ORDER BY k.account_at NULLS FIRST, k.updated_at
    LIMIT :batch
"""
# The accounts of people who are no longer active and can still sign in, and
# the accounts this code closed of people who are active again.
ACCOUNTS_TO_CLOSE = _ACCOUNTS.format(which="d.record_status <> 'ACTIVE' AND NOT k.account_closed")
ACCOUNTS_TO_OPEN = _ACCOUNTS.format(which="d.record_status = 'ACTIVE' AND k.account_closed")
ACCOUNT_OUTCOME = f"""
    UPDATE "public"."{TABLE}"
    SET account_closed = :closed, account_error = :error, account_at = now()
    WHERE internal_record_id = :id
"""
CREATE_RUNS_TABLE = f"""
    CREATE TABLE IF NOT EXISTS "public"."{RUNS_TABLE}" (
        id INTEGER PRIMARY KEY,
        last_run_at TIMESTAMP,
        last_ok_at TIMESTAMP,
        stopped_reason TEXT,
        stopped_since TIMESTAMP
    )
"""

# The one row of the last run. A run that stopped keeps its reason, and the
# time since which runs have been stopping; a run that did not clears both.
RUN_OUTCOME = f"""
    INSERT INTO "public"."{RUNS_TABLE}" AS r (id, last_run_at, last_ok_at, stopped_reason, stopped_since)
    VALUES (1, now(),
            CASE WHEN CAST(:reason AS TEXT) IS NULL THEN now() END,
            CAST(:reason AS TEXT),
            CASE WHEN CAST(:reason AS TEXT) IS NULL THEN NULL ELSE now() END)
    ON CONFLICT (id) DO UPDATE SET
        last_run_at = now(),
        last_ok_at = CASE WHEN EXCLUDED.stopped_reason IS NULL THEN now() ELSE r.last_ok_at END,
        stopped_since = CASE WHEN EXCLUDED.stopped_reason IS NULL THEN NULL
                             ELSE COALESCE(r.stopped_since, now()) END,
        stopped_reason = EXCLUDED.stopped_reason
"""


class KeycloakUnavailable(RuntimeError):
    """Keycloak could not be reached, or gave the service account no token:
    nothing about a record is wrong, so the run stops, no record is touched and
    no attempt is counted. The reason is kept in the runs table."""


class KeycloakRefused(RuntimeError):
    """Keycloak answered one admin request with 401, 403 or 5xx. That may be
    this record's trouble or Keycloak's: the record fails with the reason and
    the run goes on; STOP_AFTER of them in a row stop the run."""


def _text(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def _number(name: str, default: int) -> int:
    try:
        return int(_text(name) or default)
    except ValueError:
        return default


def retry_plan(first_seconds: int, days: int) -> list[int]:
    """The waits between the tries of one failure, in seconds: RETRY_STEPS (none
    shorter than `first_seconds`), then the last step again until `days` are
    covered. A failure is given up after one more try than there are waits."""
    delays = [max(int(first_seconds), step) for step in RETRY_STEPS]
    total, wanted = sum(delays), max(int(days), 1) * 86400
    while total < wanted:
        delays.append(delays[-1])
        total += delays[-1]
    return delays


def _delays(cfg: dict) -> list[int]:
    return list(cfg.get("retry_delays") or retry_plan(cfg.get("retry_seconds") or RETRY_STEPS[0], 7))


def _registers(cfg: dict) -> list[str]:
    return list(cfg.get("registers", ["DA"]))


def _due(cfg: dict) -> dict:
    """The parameters of PENDING (with its registers) and INVITES_PENDING."""
    delays = _delays(cfg)
    return {"max_attempts": cfg.get("max_attempts") or len(delays) + 1, "delays": delays, "steps": len(delays),
            "batch": cfg["batch"]}


def settings() -> dict:
    from .register_domain.services.awe_service_token import service_token_settings

    shared = service_token_settings()
    token_url = _text("DA_KEYCLOAK_TOKEN_URL", shared["token_url"])
    retry_seconds = _number("DA_KEYCLOAK_RETRY_SECONDS", 600)
    delays = retry_plan(retry_seconds, _number("DA_KEYCLOAK_RETRY_DAYS", 7))
    registers = [name for name in REGISTER_TABLES if _text(f"{name}_KEYCLOAK_USERS_ENABLED").lower() == "true"]
    return {
        "enabled": bool(registers),
        "registers": registers,
        "token_url": token_url,
        "client_id": _text("DA_KEYCLOAK_CLIENT_ID", shared["client_id"]),
        "client_secret": _text("DA_KEYCLOAK_CLIENT_SECRET", shared["client_secret"]),
        "admin_url": _text("DA_KEYCLOAK_ADMIN_URL", admin_url_of(token_url)).rstrip("/"),
        "attribute": _text("DA_KEYCLOAK_RECORD_ATTRIBUTE", "da_record_id"),
        "roles": role_mapping(_text("DA_KEYCLOAK_ROLES")),
        "staff_roles": role_mapping(_text("STAFF_KEYCLOAK_ROLES")),
        # On unless it says "false": the mail is the only way an account gets its secret.
        "invite_email": _text("DA_KEYCLOAK_INVITE_EMAIL").lower() != "false",
        "follow_status": _text("DA_KEYCLOAK_FOLLOW_STATUS").lower() != "false",
        "invite_actions": [a.strip() for a in _text("DA_KEYCLOAK_INVITE_ACTIONS", "UPDATE_PASSWORD").split(",")
                           if a.strip()],
        "invite_link_seconds": _number("DA_KEYCLOAK_INVITE_LINK_SECONDS", 259200),
        "invite_client_id": _text("DA_KEYCLOAK_INVITE_CLIENT_ID"),
        "invite_redirect_uri": _text("DA_KEYCLOAK_INVITE_REDIRECT_URI"),
        "batch": _number("DA_KEYCLOAK_BATCH", 25),
        # One more try than the plan has waits, unless a number is set.
        "max_attempts": _number("DA_KEYCLOAK_MAX_ATTEMPTS", len(delays) + 1),
        "retry_seconds": retry_seconds,
        "retry_delays": delays,
    }


def admin_url_of(token_url: str) -> str:
    """https://kc/realms/staff/protocol/openid-connect/token -> https://kc/admin/realms/staff"""
    marker = "/realms/"
    if marker not in token_url:
        return ""
    base, rest = token_url.split(marker, 1)
    realm = rest.split("/", 1)[0]
    return f"{base}/admin/realms/{realm}" if realm else ""


def role_mapping(raw: str) -> dict[str, list[str]]:
    """A roles setting (DA_KEYCLOAK_ROLES, STAFF_KEYCLOAK_ROLES); anything that is not a JSON object of
    lists gives no roles and a logged error, never a stopped worker."""
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except ValueError:
        _logger.error("A KEYCLOAK_ROLES setting is not valid JSON; no roles will be given")
        return {}
    if not isinstance(value, dict):
        _logger.error("A KEYCLOAK_ROLES setting must be a JSON object of position -> roles; no roles will be given")
        return {}
    return {str(k): [str(r) for r in v] for k, v in value.items() if isinstance(v, list)}


def roles_for(position: str | None, mapping: dict[str, list[str]]) -> list[tuple[str | None, str]]:
    """(client id or None for a realm role, role name) for a position: the
    roles of "*" and then the position's own, each once."""
    found: list[tuple[str | None, str]] = []
    for name in mapping.get("*", []) + mapping.get(str(position or ""), []):
        client, _, role = name.rpartition(":")
        pair = (client.strip() or None, role.strip())
        if pair[1] and pair not in found:
            found.append(pair)
    return found


def user_representation(record: dict, cfg: dict) -> dict:
    """The Keycloak user of a register record. Ethiopian names are a given
    name, the father's and the grandfather's: the first is the first name, the
    other two the last name."""
    last = " ".join(str(record.get(k) or "").strip() for k in ("middle_name", "last_name")).strip()
    user: dict[str, Any] = {
        "username": str(record["functional_record_id"]),
        "enabled": True,
        "firstName": str(record.get("first_name") or "").strip(),
        "lastName": last,
        "attributes": {cfg["attribute"]: [str(record["internal_record_id"])]},
    }
    email = str(record.get("email") or "").strip().lower()
    if email:
        user["email"] = email
    # No credentials: the account cannot sign in until the person sets their
    # own through the invite mail (send_invite).
    return user


class KeycloakAdmin:
    """The few Keycloak admin calls this needs, with the service account's token."""

    def __init__(self, cfg: dict, client: httpx.Client | None = None):
        self.cfg = cfg
        self.http = client or httpx.Client(timeout=20)
        self._token: str | None = None
        self._expires = 0.0
        self._clients: dict[str, str] = {}
        self._roles: dict[tuple[str | None, str], dict] = {}

    def _bearer(self) -> str:
        if self._token and time.time() < self._expires - 30:
            return self._token
        missing = [k for k in ("token_url", "client_id", "client_secret", "admin_url") if not self.cfg.get(k)]
        if missing:
            raise KeycloakUnavailable("settings missing: " + ", ".join(missing))
        try:
            response = self.http.post(self.cfg["token_url"], data={
                "grant_type": "client_credentials",
                "client_id": self.cfg["client_id"],
                "client_secret": self.cfg["client_secret"],
            })
        except httpx.HTTPError as error:
            raise KeycloakUnavailable(f"token request failed: {error}") from error
        if response.status_code >= 400:
            raise KeycloakUnavailable(f"the service account was refused a token ({response.status_code})")
        body = response.json()
        self._token = body["access_token"]
        self._expires = time.time() + int(body.get("expires_in", 300))
        return self._token

    def _call(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = self.http.request(
                method, self.cfg["admin_url"] + path,
                headers={"Authorization": "Bearer " + self._bearer()}, **kwargs,
            )
        except httpx.HTTPError as error:
            raise KeycloakUnavailable(f"{method} {path} failed: {error}") from error
        if response.status_code in (401, 403):
            raise KeycloakRefused(
                f"the service account may not {method} {path.split('?')[0]} ({response.status_code}): "
                "it needs the realm-management roles manage-users, view-users, query-users and view-clients"
            )
        if response.status_code >= 500:
            said = _reason(response)
            raise KeycloakRefused(f"{method} {path.split('?')[0]} answered {response.status_code}"
                                  + (f": {said}" if said and said != "{}" else ""))
        return response

    def find(self, **query: str) -> dict | None:
        response = self._call("GET", "/users", params={**query, "exact": "true"})
        users = response.json() if response.status_code == 200 else []
        return users[0] if users else None

    def get(self, user_id: str) -> dict:
        return self._call("GET", f"/users/{user_id}").json()

    def create(self, user: dict) -> str | None:
        """The new user's id; None when Keycloak already has the username or the email."""
        response = self._call("POST", "/users", json=user)
        if response.status_code == 409:
            return None
        if response.status_code >= 400:
            raise ValueError(f"Keycloak refused the user ({response.status_code}): {_reason(response)}")
        return response.headers.get("Location", "").rstrip("/").rsplit("/", 1)[-1] or None

    def set_attribute(self, user: dict, name: str, value: str) -> None:
        attributes = dict(user.get("attributes") or {})
        if attributes.get(name) == [value]:
            return
        attributes[name] = [value]
        response = self._call("PUT", f"/users/{user['id']}", json={**user, "attributes": attributes})
        if response.status_code >= 400:
            raise ValueError(f"Keycloak refused the attribute {name} ({response.status_code}): {_reason(response)}")

    def has_credentials(self, user_id: str) -> bool:
        """Whether the account has anything to sign in with (a password, a
        one-time code device, ...). When Keycloak does not say, the answer is
        yes: nobody is sent a set-password mail on a guess."""
        response = self._call("GET", f"/users/{user_id}/credentials")
        return response.status_code != 200 or bool(response.json())

    def _role(self, client: str | None, role: str) -> dict:
        """Keycloak's own record of a role. The name is taken as written when
        Keycloak has it; otherwise the one role whose name differs only in
        upper and lower case is used, and the difference is logged."""
        key = (client, role)
        if key in self._roles:
            return self._roles[key]
        roles_path = f"/clients/{self._client_uuid(client)}/roles" if client else "/roles"
        where = f" on client {client!r}" if client else ""
        found = self._call("GET", f"{roles_path}/{role}")
        if found.status_code < 400:
            self._roles[key] = found.json()
            return self._roles[key]
        listed = self._call("GET", roles_path, params={"search": role})
        alike = [r for r in (listed.json() if listed.status_code == 200 else [])
                 if str(r.get("name") or "").casefold() == role.casefold()]
        if not alike:
            raise ValueError(f"Keycloak has no role {role!r}{where}")
        if len(alike) > 1:
            names = ", ".join(repr(n) for n in sorted(r["name"] for r in alike))
            raise ValueError(f"Keycloak has no role {role!r}{where}, and more than one that differs only "
                             f"in upper and lower case ({names}): write the name exactly in DA_KEYCLOAK_ROLES")
        _logger.warning("Keycloak has no role %r%s; giving %r, which differs only in upper and lower case. "
                        "Correct the name in DA_KEYCLOAK_ROLES.", role, where, alike[0]["name"])
        self._roles[key] = alike[0]
        return alike[0]

    def give_roles(self, user_id: str, roles: list[tuple[str | None, str]]) -> None:
        for client, role in roles:
            found = self._role(client, role)
            target = (f"/users/{user_id}/role-mappings/clients/{self._client_uuid(client)}" if client
                      else f"/users/{user_id}/role-mappings/realm")
            response = self._call("POST", target, json=[found])
            if response.status_code >= 400:
                raise ValueError(f"Keycloak refused the role {role!r} ({response.status_code}): {_reason(response)}")

    def set_enabled(self, user_id: str, enabled: bool, da_id: str) -> str:
        """Enable or disable the account of the record with this DA-ID, and
        end its sessions when it is disabled. "DONE", or why nothing was
        written: "SAME" (already so), "GONE" (Keycloak no longer has it) or
        "FOREIGN" (its username is not the DA-ID: an account that was there
        before the record, found by its email, which may be someone's own
        login for other work and is left as it is)."""
        found = self._call("GET", f"/users/{user_id}")
        if found.status_code == 404:
            return "GONE"
        if found.status_code >= 400:
            raise ValueError(f"Keycloak did not show the account ({found.status_code}): {_reason(found)}")
        user = found.json()
        if str(user.get("username") or "").lower() != str(da_id or "").lower():
            return "FOREIGN"
        if bool(user.get("enabled")) == enabled:
            return "SAME"
        response = self._call("PUT", f"/users/{user_id}", json={**user, "enabled": enabled})
        if response.status_code >= 400:
            raise ValueError(f"Keycloak did not {'enable' if enabled else 'disable'} the account "
                             f"({response.status_code}): {_reason(response)}")
        if not enabled:
            # A disabled account gets no new token; this ends the sessions it has.
            self._call("POST", f"/users/{user_id}/logout")
        return "DONE"

    def send_invite(self, user_id: str) -> None:
        """Have Keycloak mail the user a link to carry out the invite actions
        (by default, to choose their own sign-in secret). Keycloak sends the
        mail itself, from the realm's email settings."""
        params: dict[str, Any] = {"lifespan": int(self.cfg.get("invite_link_seconds") or 259200)}
        if self.cfg.get("invite_client_id") and self.cfg.get("invite_redirect_uri"):
            params["client_id"] = self.cfg["invite_client_id"]
            params["redirect_uri"] = self.cfg["invite_redirect_uri"]
        actions = list(self.cfg.get("invite_actions") or ["UPDATE_PASSWORD"])
        response = self._call("PUT", f"/users/{user_id}/execute-actions-email", params=params, json=actions)
        if response.status_code >= 400:
            raise ValueError(f"Keycloak did not send the invite mail ({response.status_code}): {_reason(response)}")

    def _client_uuid(self, client_id: str) -> str:
        if client_id not in self._clients:
            response = self._call("GET", "/clients", params={"clientId": client_id})
            clients = response.json() if response.status_code == 200 else []
            if not clients:
                raise ValueError(f"Keycloak has no client {client_id!r}")
            self._clients[client_id] = clients[0]["id"]
        return self._clients[client_id]


def _reason(response: httpx.Response) -> str:
    try:
        body = response.json()
        return str(body.get("errorMessage") or body.get("error_description") or body.get("error") or body)[:200]
    except ValueError:
        return response.text[:200]


def ensure_user(admin: KeycloakAdmin, record: dict, cfg: dict) -> tuple[str, str]:
    """(Keycloak user id, "CREATED" or "LINKED") for a register record."""
    wanted = user_representation(record, cfg)
    status = "LINKED"
    user = admin.find(username=wanted["username"])
    if user is None:
        user_id = admin.create(wanted)
        if user_id:
            status = "CREATED"
            user = admin.get(user_id)
        else:
            # Keycloak has the email under another username: that account is theirs.
            user = admin.find(email=wanted.get("email", "")) if wanted.get("email") else None
            if user is None:
                raise ValueError("Keycloak says the user exists, and no user has this ID or this email")
    elif not admin.has_credentials(user["id"]):
        # Nobody can sign in to this account yet: an earlier run made it under the
        # DA-ID and failed before its invite mail (a role Keycloak did not have,
        # say). It is still ours to finish, so it gets its mail.
        status = "CREATED"
    value = wanted["attributes"][cfg["attribute"]][0]
    held = (user.get("attributes") or {}).get(cfg["attribute"]) or []
    if held and held != [value]:
        # An account is one person's. Two records with one email would
        # otherwise take the account from each other in turn.
        raise ValueError(
            f"the Keycloak account {user.get('username')!r} already belongs to another record ({held[0]}): "
            "two people cannot share an email. Correct the email of one of them."
        )
    admin.set_attribute(user, cfg["attribute"], value)
    if (admin.get(user["id"]).get("attributes") or {}).get(cfg["attribute"]) != [value]:
        raise ValueError(
            f"Keycloak did not keep the attribute {cfg['attribute']!r}: add it to the realm's user profile"
        )
    roles = cfg.get("staff_roles", {}) if record.get("register") == "STAFF" else cfg["roles"]
    admin.give_roles(user["id"], roles_for(record.get("position"), roles))
    return str(user["id"]), status


def invite_status_for(record: dict, status: str, cfg: dict) -> str | None:
    """What a record's row says about its invite mail right after its account
    was handled: PENDING for an account just created here that has an email,
    NO_EMAIL for one without, nothing when the mail is off or the account was
    already Keycloak's."""
    if not cfg.get("invite_email") or status != "CREATED":
        return None
    return "PENDING" if str(record.get("email") or "").strip() else "NO_EMAIL"


def add_invite_columns(conn) -> None:
    """Add the columns a table made by an earlier version lacks: the invite's and the account's."""
    present = {row[0] for row in conn.execute(text(EXISTING_COLUMNS))}
    wanted = {**INVITE_COLUMNS, **ACCOUNT_COLUMNS}
    missing = [f'ADD COLUMN IF NOT EXISTS "{name}" {kind}' for name, kind in wanted.items() if name not in present]
    if missing:
        conn.execute(text(f'ALTER TABLE "public"."{TABLE}" ' + ", ".join(missing)))
        conn.commit()


def send_waiting_invites(conn, admin: KeycloakAdmin, cfg: dict) -> tuple[int, str | None]:
    """Send the invite mail of every account that waits for one, up to a
    batch: (how many were sent, why the step stopped or None). A mail that
    fails is recorded with its reason and tried again by the retry plan; it
    never undoes the account. Keycloak out of reach stops the step and counts
    no attempt; so do STOP_AFTER mails refused in a row (no SMTP, most often),
    which are recorded."""
    rows = conn.execute(text(INVITES_PENDING), _due(cfg)).mappings().all()
    sent, refused = 0, 0
    for row in rows:
        outcome = {"id": row["internal_record_id"], "status": "SENT", "error": None}
        try:
            admin.send_invite(row["keycloak_user_id"])
            sent, refused = sent + 1, 0
        except KeycloakUnavailable as error:
            _logger.warning("Keycloak users: invite mails stopped, %s (runs again later)", error)
            return sent, str(error)[:500]
        except Exception as error:  # noqa: BLE001 - no SMTP, a missing right, a user gone: tried again later
            outcome["status"], outcome["error"] = "FAILED", str(error)[:500]
            refused = refused + 1 if isinstance(error, KeycloakRefused) else 0
            _logger.error("Keycloak invite mail for %s failed: %s", row["functional_record_id"], outcome["error"])
        conn.execute(text(INVITE_OUTCOME), outcome)
        conn.commit()
        if refused >= STOP_AFTER:
            return sent, f"Keycloak refused {STOP_AFTER} mails in a row, the last: {outcome['error']}"[:500]
    return sent, None


def follow_status(conn, admin: KeycloakAdmin, cfg: dict) -> tuple[int, int, str | None]:
    """Keep the accounts in step with the record status: disable the account
    of a person who is no longer active, enable again one this code disabled
    when the person is active again. (closed, reopened, why the step stopped
    or None). An account that is not the record's own (another username) or
    that Keycloak no longer has is marked with the reason and left. One that
    Keycloak refuses is recorded and tried again after ACCOUNT_WAIT; Keycloak
    out of reach stops the step and marks nothing."""
    params = {"batch": cfg["batch"], "wait": ACCOUNT_WAIT, "registers": _registers(cfg)}
    done, refused = {False: 0, True: 0}, 0
    for query, enabled in ((ACCOUNTS_TO_CLOSE, False), (ACCOUNTS_TO_OPEN, True)):
        for row in conn.execute(text(query), params).mappings().all():
            outcome = {"id": row["internal_record_id"], "closed": not enabled, "error": None}
            try:
                answer = admin.set_enabled(row["keycloak_user_id"], enabled, row["functional_record_id"])
                refused = 0
                if answer == "FOREIGN":
                    outcome["error"] = "the account is under another username, not the record's ID: left as it is"
                elif answer == "GONE":
                    outcome["error"] = "Keycloak no longer has this account"
                else:
                    done[enabled] += 1
            except KeycloakUnavailable as error:
                return done[False], done[True], str(error)[:500]
            except Exception as error:  # noqa: BLE001 - one account's failure must not stop the others
                outcome["closed"], outcome["error"] = enabled, str(error)[:500]
                refused = refused + 1 if isinstance(error, KeycloakRefused) else 0
                _logger.error("Keycloak account of %s was not %s: %s", row["functional_record_id"],
                              "enabled" if enabled else "disabled", outcome["error"])
            conn.execute(text(ACCOUNT_OUTCOME), outcome)
            conn.commit()
            if refused >= STOP_AFTER:
                stopped = f"Keycloak refused {STOP_AFTER} accounts in a row, the last: {outcome['error']}"[:500]
                return done[False], done[True], stopped
    return done[False], done[True], None


def send_invites(conn, admin: KeycloakAdmin, cfg: dict) -> int:
    """send_waiting_invites, for a caller that wants only how many were sent."""
    return send_waiting_invites(conn, admin, cfg)[0]


def sync_pending(engine, cfg: dict | None = None, admin: KeycloakAdmin | None = None) -> dict:
    """Create or link the Keycloak user of every record that still needs one,
    up to a batch. Returns counts by outcome."""
    cfg = cfg or settings()
    counts = {"CREATED": 0, "LINKED": 0, "FAILED": 0, "INVITED": 0, "CLOSED": 0, "REOPENED": 0}
    with engine.connect() as conn:
        if not conn.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": _ADVISORY_LOCK}).scalar():
            return counts  # another worker is at it
        try:
            conn.execute(text(CREATE_TABLE))
            conn.execute(text(CREATE_RUNS_TABLE))
            conn.commit()
            add_invite_columns(conn)
            rows = conn.execute(text(PENDING), {**_due(cfg), "registers": _registers(cfg)}).mappings().all()
            if not rows and not cfg.get("invite_email") and not cfg.get("follow_status"):
                return counts
            admin = admin or KeycloakAdmin(cfg)
            stopped, refused = None, 0
            for row in rows:
                record = dict(row)
                outcome = {"id": record["internal_record_id"], "da_id": record["functional_record_id"],
                           "user_id": None, "status": "FAILED", "error": None, "invite": None}
                try:
                    outcome["user_id"], outcome["status"] = ensure_user(admin, record, cfg)
                    outcome["invite"] = invite_status_for(record, outcome["status"], cfg)
                    refused = 0
                except KeycloakUnavailable as error:
                    # Out of reach: no record is at fault, none is touched, no attempt is counted.
                    stopped = str(error)[:500]
                    break
                except Exception as error:  # noqa: BLE001 - one record's failure must not stop the others
                    outcome["error"] = str(error)[:500]
                    # Keycloak refusing one record is that record's failure too: it is recorded and waits
                    # its turn again, so it can never keep the records after it from their account.
                    refused = refused + 1 if isinstance(error, KeycloakRefused) else 0
                    _logger.error("Keycloak user for %s failed: %s", record["functional_record_id"], outcome["error"])
                conn.execute(text(RECORD_OUTCOME), outcome)
                conn.commit()
                counts[outcome["status"]] += 1
                if refused >= STOP_AFTER:
                    stopped = f"Keycloak refused {STOP_AFTER} records in a row, the last: {outcome['error']}"[:500]
                    break
            # After the accounts: the invite mails, of this run and of earlier ones that failed.
            if stopped is None and cfg.get("invite_email"):
                counts["INVITED"], stopped = send_waiting_invites(conn, admin, cfg)
            # Last: the accounts of people whose record stopped being active, or is active again.
            if stopped is None and cfg.get("follow_status"):
                counts["CLOSED"], counts["REOPENED"], stopped = follow_status(conn, admin, cfg)
            if stopped is not None:
                _logger.warning("Keycloak users: stopped, %s (runs again later)", stopped)
            conn.execute(text(RUN_OUTCOME), {"reason": stopped})
            conn.commit()
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": _ADVISORY_LOCK})
            conn.commit()
    if any(counts.values()):
        _logger.info("Keycloak users: %s created, %s linked, %s failed, %s invite mails sent, %s disabled, %s enabled again",
                     counts["CREATED"], counts["LINKED"], counts["FAILED"], counts["INVITED"],
                     counts["CLOSED"], counts["REOPENED"])
    return counts


def run_quietly() -> None:
    """One run from the worker; never raises into the task that triggered it."""
    try:
        cfg = settings()
        if not cfg["enabled"]:
            return
        from openg2p_registry_celery_worker.engine import Engine

        sync_pending(Engine.get_engine(), cfg)
    except Exception as error:  # noqa: BLE001
        _logger.error("Keycloak users: run failed: %s", error)


def start_retry_timer() -> None:
    """A daemon thread in the worker's main process that runs again every
    DA_KEYCLOAK_RETRY_SECONDS, for records that failed while Keycloak was down."""
    cfg = settings()
    if not cfg["enabled"]:
        return

    def loop() -> None:
        while True:
            time.sleep(max(cfg["retry_seconds"], 60))
            run_quietly()

    threading.Thread(target=loop, name="da-keycloak-users", daemon=True).start()
