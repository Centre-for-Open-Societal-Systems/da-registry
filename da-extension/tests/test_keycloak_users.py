"""A Keycloak account for each person in the DA register (keycloak_users.py)."""

import json
import os
import unittest
from unittest import mock

import httpx

from openg2p_registry_da_extension import keycloak_users as ku

CFG = {"attribute": "da_record_id", "roles": {}, "batch": 25, "max_attempts": 10, "retry_seconds": 600}
INVITE = {**CFG, "invite_email": True, "invite_actions": ["UPDATE_PASSWORD"], "invite_link_seconds": 259200,
          "invite_client_id": "", "invite_redirect_uri": "", "token_url": "https://kc.example/token",
          "client_id": "registry", "client_secret": "s", "admin_url": "https://kc.example/admin/realms/staff"}
RECORD = {"internal_record_id": "rec-1", "functional_record_id": "DA-1000000001", "first_name": " Almaz ",
          "middle_name": "Kassa", "last_name": "Desta", "email": "Almaz.Kassa@Example.org", "position": "SUPERVISOR"}


class Admin:
    """Keycloak, as far as ensure_user uses it."""

    def __init__(self, users=None, keeps_attribute=True, taken_emails=()):
        self.users = {u["id"]: u for u in users or []}
        self.keeps_attribute, self.taken_emails = keeps_attribute, set(taken_emails)
        self.created, self.roles = [], []
        self.can_sign_in = set()  # ids of accounts that have a sign-in secret

    def has_credentials(self, user_id):
        return user_id in self.can_sign_in

    def find(self, **query):
        (key, value), = query.items()
        return next((u for u in self.users.values() if u.get(key) == value), None)

    def get(self, user_id):
        return self.users[user_id]

    def create(self, user):
        if user.get("email") in self.taken_emails or self.find(username=user["username"]):
            return None
        stored = {**user, "id": f"kc-{len(self.users) + 1}"}
        if not self.keeps_attribute:
            stored["attributes"] = {}
        self.users[stored["id"]] = stored
        self.created.append(user)
        return stored["id"]

    def set_attribute(self, user, name, value):
        if self.keeps_attribute:
            self.users[user["id"]] = {**self.users[user["id"]], "attributes": {name: [value]}}

    def give_roles(self, user_id, roles):
        self.roles.append((user_id, roles))


class UserTests(unittest.TestCase):
    def test_the_username_is_the_da_id_and_the_attribute_the_records_own_id(self):
        user = ku.user_representation(RECORD, CFG)
        self.assertEqual(user["username"], "DA-1000000001")
        self.assertEqual(user["attributes"], {"da_record_id": ["rec-1"]})
        self.assertEqual((user["firstName"], user["lastName"], user["email"]),
                         ("Almaz", "Kassa Desta", "almaz.kassa@example.org"))
        self.assertTrue(user["enabled"])

    def test_an_account_is_never_given_a_sign_in_secret(self):
        # Nobody can sign in until the person sets their own through the invite mail.
        self.assertNotIn("credentials", ku.user_representation(RECORD, CFG))
        self.assertNotIn("credentials", ku.user_representation(RECORD, INVITE))

    def test_the_old_shared_first_secret_setting_does_nothing(self):
        env = {"DA_KEYCLOAK_INITIAL_PASSWORD": "one-for-everyone", "DA_KEYCLOAK_FORCE_PASSWORD_CHANGE": "false"}
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = ku.settings()
        self.assertNotIn("credentials", ku.user_representation(RECORD, cfg))
        self.assertNotIn("one-for-everyone", repr(cfg))
        source = open(ku.__file__).read()
        self.assertNotIn("DA_KEYCLOAK_INITIAL_PASSWORD", source)
        self.assertNotIn("DA_KEYCLOAK_FORCE_PASSWORD_CHANGE", source)

    def test_a_record_without_an_email_sends_none(self):
        self.assertNotIn("email", ku.user_representation({**RECORD, "email": None}, CFG))


class RoleTests(unittest.TestCase):
    MAPPING = {"*": ["da-services:User"], "SUPERVISOR": ["da-services:Supervisor", "offline_access"]}

    def test_a_position_gets_the_roles_of_everyone_and_its_own(self):
        self.assertEqual(ku.roles_for("SUPERVISOR", self.MAPPING),
                         [("da-services", "User"), ("da-services", "Supervisor"), (None, "offline_access")])

    def test_a_position_that_is_not_listed_gets_the_roles_of_everyone(self):
        self.assertEqual(ku.roles_for("ADMIN", self.MAPPING), [("da-services", "User")])
        self.assertEqual(ku.roles_for(None, {}), [])

    def test_a_setting_that_is_not_a_json_object_gives_no_roles(self):
        with self.assertLogs("da-keycloak-users", level="ERROR"):
            self.assertEqual(ku.role_mapping("not json"), {})
        with self.assertLogs("da-keycloak-users", level="ERROR"):
            self.assertEqual(ku.role_mapping('["a"]'), {})
        self.assertEqual(ku.role_mapping('{"*": ["a:b"], "X": "not a list"}'), {"*": ["a:b"]})


class EnsureUserTests(unittest.TestCase):
    def test_a_new_person_gets_an_account_with_their_roles(self):
        admin = Admin()
        cfg = {**CFG, "roles": {"SUPERVISOR": ["da-services:Supervisor"]}}
        user_id, status = ku.ensure_user(admin, RECORD, cfg)
        self.assertEqual(status, "CREATED")
        self.assertEqual(admin.users[user_id]["attributes"], {"da_record_id": ["rec-1"]})
        self.assertEqual(admin.roles, [(user_id, [("da-services", "Supervisor")])])

    def test_a_username_keycloak_already_has_is_linked_not_created_again(self):
        admin = Admin([{"id": "kc-9", "username": "DA-1000000001", "attributes": {}}])
        admin.can_sign_in.add("kc-9")
        user_id, status = ku.ensure_user(admin, RECORD, CFG)
        self.assertEqual((user_id, status), ("kc-9", "LINKED"))
        self.assertEqual(admin.created, [])
        self.assertEqual(admin.users["kc-9"]["attributes"], {"da_record_id": ["rec-1"]})

    def test_an_account_under_the_da_id_that_nobody_can_sign_in_to_yet_is_still_ours_to_invite(self):
        # An earlier run made the account and failed before its invite mail (a role Keycloak did not
        # have, say). Found again by its DA-ID it used to count as Keycloak's own, and was never mailed.
        admin = Admin([{"id": "kc-9", "username": "DA-1000000001", "attributes": {"da_record_id": ["rec-1"]}}])
        user_id, status = ku.ensure_user(admin, RECORD, CFG)
        self.assertEqual((user_id, status), ("kc-9", "CREATED"))
        self.assertEqual(admin.created, [])
        self.assertEqual(ku.invite_status_for(RECORD, status, INVITE), "PENDING")

    def test_an_account_found_by_its_email_is_never_ours_to_invite(self):
        admin = Admin([{"id": "kc-3", "username": "almaz", "email": "almaz.kassa@example.org", "attributes": {}}],
                      taken_emails={"almaz.kassa@example.org"})
        _user_id, status = ku.ensure_user(admin, RECORD, CFG)  # kc-3 has no sign-in secret either
        self.assertEqual(status, "LINKED")
        self.assertIsNone(ku.invite_status_for(RECORD, status, INVITE))

    def test_an_email_keycloak_already_has_links_that_account(self):
        admin = Admin([{"id": "kc-3", "username": "almaz", "email": "almaz.kassa@example.org", "attributes": {}}],
                      taken_emails={"almaz.kassa@example.org"})
        user_id, status = ku.ensure_user(admin, RECORD, CFG)
        self.assertEqual((user_id, status), ("kc-3", "LINKED"))
        self.assertEqual(admin.users["kc-3"]["attributes"], {"da_record_id": ["rec-1"]})

    def test_an_account_that_belongs_to_another_record_is_not_taken_over(self):
        # Two records with one email: the second must not get the first one's account.
        admin = Admin([{"id": "kc-3", "username": "da-2000000002", "email": "almaz.kassa@example.org",
                        "attributes": {"da_record_id": ["rec-other"]}}],
                      taken_emails={"almaz.kassa@example.org"})
        with self.assertRaises(ValueError) as raised:
            ku.ensure_user(admin, RECORD, CFG)
        self.assertIn("already belongs to another record (rec-other)", str(raised.exception))
        self.assertEqual(admin.users["kc-3"]["attributes"], {"da_record_id": ["rec-other"]})
        self.assertEqual(admin.roles, [])

    def test_running_again_for_the_same_record_changes_nothing(self):
        admin = Admin()
        first = ku.ensure_user(admin, RECORD, CFG)
        admin.can_sign_in.add(first[0])  # the person used the invite mail
        second = ku.ensure_user(admin, RECORD, CFG)
        self.assertEqual((first[1], second[1], first[0]), ("CREATED", "LINKED", second[0]))
        self.assertEqual(len(admin.created), 1)

    def test_an_attribute_keycloak_does_not_keep_is_reported(self):
        with self.assertRaises(ValueError) as raised:
            ku.ensure_user(Admin(keeps_attribute=False), RECORD, CFG)
        self.assertIn("add it to the realm's user profile", str(raised.exception))


class SettingsTests(unittest.TestCase):
    def test_the_admin_address_follows_the_token_address(self):
        self.assertEqual(ku.admin_url_of("https://kc.example/realms/staff/protocol/openid-connect/token"),
                         "https://kc.example/admin/realms/staff")
        self.assertEqual(ku.admin_url_of("https://kc.example/auth/realms/staff/protocol/openid-connect/token"),
                         "https://kc.example/auth/admin/realms/staff")
        self.assertEqual(ku.admin_url_of("nonsense"), "")

    def test_it_is_off_until_switched_on(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(ku.settings()["enabled"])
        with mock.patch.dict(os.environ, {"DA_KEYCLOAK_USERS_ENABLED": "true"}, clear=True):
            self.assertTrue(ku.settings()["enabled"])

    def test_the_service_account_defaults_to_the_one_the_worker_already_has(self):
        env = {"REGISTRY_CELERY_WORKERS_MASTER_DATA_TOKEN_URL": "http://kc/realms/staff/protocol/openid-connect/token",
               "REGISTRY_CELERY_WORKERS_MASTER_DATA_CLIENT_ID": "da-registry-backend",
               "REGISTRY_CELERY_WORKERS_MASTER_DATA_CLIENT_SECRET": "s"}
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = ku.settings()
        self.assertEqual((cfg["client_id"], cfg["admin_url"], cfg["attribute"]),
                         ("da-registry-backend", "http://kc/admin/realms/staff", "da_record_id"))

    def test_when_off_a_run_does_nothing_and_never_raises(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(ku, "sync_pending") as sync:
            ku.run_quietly()
        sync.assert_not_called()


class StatementTests(unittest.TestCase):
    def test_only_active_records_with_a_real_da_id_are_taken(self):
        self.assertIn("d.record_status = 'ACTIVE'", ku.PENDING)
        self.assertIn("NOT LIKE 'TEMP-%'", ku.PENDING)

    def test_a_record_already_done_is_not_taken_again_and_a_failure_waits_before_its_next_try(self):
        self.assertIn("k.internal_record_id IS NULL", ku.PENDING)
        self.assertIn("k.status = 'FAILED' AND k.attempts < :max_attempts", ku.PENDING)
        self.assertIn("k.updated_at < now() - make_interval(", ku.PENDING)

    def test_the_table_is_created_only_when_missing_and_nothing_is_dropped(self):
        self.assertIn("CREATE TABLE IF NOT EXISTS", ku.CREATE_TABLE)
        for statement in (ku.CREATE_TABLE, ku.PENDING, ku.RECORD_OUTCOME):
            self.assertNotIn("DROP", statement)
            self.assertNotIn("g2p_register_das\" SET", statement)

    def test_no_sign_in_secret_is_ever_logged(self):
        source = open(ku.__file__).read()
        for line in source.splitlines():
            if "_logger." in line:
                self.assertNotIn("password", line.lower())
                self.assertNotIn("credentials", line.lower())


def keycloak(answers):
    """A KeycloakAdmin whose HTTP calls go to `answers(request)`; the calls are kept."""
    calls = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 300})
        return answers(request)

    cfg = dict(INVITE)
    return ku.KeycloakAdmin(cfg, httpx.Client(transport=httpx.MockTransport(handle))), cfg, calls


class Rows:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def __iter__(self):
        return iter(self.rows)


class Conn:
    """A database connection, as far as the invite step uses it."""

    def __init__(self, waiting=(), columns=()):
        self.waiting, self.columns = list(waiting), list(columns)
        self.outcomes, self.statements, self.commits = [], [], 0

    def execute(self, statement, params=None):
        sql = str(statement)
        self.statements.append(sql)
        if sql == ku.INVITES_PENDING:
            return Rows(self.waiting)
        if sql == ku.EXISTING_COLUMNS:
            return Rows([(name,) for name in self.columns])
        if sql == ku.INVITE_OUTCOME:
            self.outcomes.append(params)
        return Rows([])

    def commit(self):
        self.commits += 1


class InviteSettingsTests(unittest.TestCase):
    def test_the_mail_is_on_unless_switched_off(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            cfg = ku.settings()
        self.assertTrue(cfg["invite_email"])
        self.assertEqual((cfg["invite_actions"], cfg["invite_link_seconds"]), (["UPDATE_PASSWORD"], 259200))
        for value, on in (("true", True), ("yes", True), ("", True), ("false", False), ("FALSE", False)):
            with mock.patch.dict(os.environ, {"DA_KEYCLOAK_INVITE_EMAIL": value}, clear=True):
                self.assertEqual(ku.settings()["invite_email"], on, value)

    def test_the_actions_the_link_time_and_the_landing_place_can_be_set(self):
        env = {"DA_KEYCLOAK_INVITE_ACTIONS": " UPDATE_PASSWORD , VERIFY_EMAIL ,",
               "DA_KEYCLOAK_INVITE_LINK_SECONDS": "3600", "DA_KEYCLOAK_INVITE_CLIENT_ID": "staff-portal",
               "DA_KEYCLOAK_INVITE_REDIRECT_URI": "https://da.example/"}
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = ku.settings()
        self.assertTrue(cfg["invite_email"])
        self.assertEqual(cfg["invite_actions"], ["UPDATE_PASSWORD", "VERIFY_EMAIL"])
        self.assertEqual((cfg["invite_link_seconds"], cfg["invite_client_id"], cfg["invite_redirect_uri"]),
                         (3600, "staff-portal", "https://da.example/"))


class WhoIsInvitedTests(unittest.TestCase):
    def test_an_account_created_here_with_an_email_waits_for_its_mail(self):
        self.assertEqual(ku.invite_status_for(RECORD, "CREATED", INVITE), "PENDING")

    def test_an_account_without_an_email_is_marked_and_not_tried(self):
        self.assertEqual(ku.invite_status_for({**RECORD, "email": "  "}, "CREATED", INVITE), "NO_EMAIL")
        self.assertEqual(ku.invite_status_for({**RECORD, "email": None}, "CREATED", INVITE), "NO_EMAIL")

    def test_an_account_keycloak_already_had_is_not_invited(self):
        # It keeps the sign-in it has; a link would let its mailbox reset it.
        self.assertIsNone(ku.invite_status_for(RECORD, "LINKED", INVITE))

    def test_nobody_is_invited_while_the_mail_is_off(self):
        self.assertIsNone(ku.invite_status_for(RECORD, "CREATED", {**INVITE, "invite_email": False}))

    def test_an_account_made_before_the_mail_was_switched_on_is_never_mailed(self):
        self.assertIn("invite_status = 'PENDING'", ku.INVITES_PENDING)
        self.assertIn("invite_status = 'FAILED' AND invite_attempts < :max_attempts", ku.INVITES_PENDING)
        self.assertNotIn("invite_status IS NULL", ku.INVITES_PENDING)
        self.assertIn('COALESCE("da_keycloak_users".invite_status, EXCLUDED.invite_status)', ku.RECORD_OUTCOME)


class InviteCallTests(unittest.TestCase):
    def test_keycloak_is_asked_to_mail_the_link(self):
        admin, _cfg, calls = keycloak(lambda request: httpx.Response(204))
        admin.send_invite("kc-7")
        request = calls[-1]
        self.assertEqual(request.method, "PUT")
        self.assertEqual(request.url.path, "/admin/realms/staff/users/kc-7/execute-actions-email")
        self.assertEqual(dict(request.url.params), {"lifespan": "259200"})
        self.assertEqual(json.loads(request.content), ["UPDATE_PASSWORD"])
        self.assertEqual(request.headers["Authorization"], "Bearer t")

    def test_the_landing_place_is_sent_only_when_both_parts_are_set(self):
        admin, cfg, calls = keycloak(lambda request: httpx.Response(204))
        cfg.update(invite_client_id="staff-portal", invite_redirect_uri="https://da.example/",
                   invite_actions=["UPDATE_PASSWORD", "VERIFY_EMAIL"], invite_link_seconds=3600)
        admin.send_invite("kc-7")
        self.assertEqual(dict(calls[-1].url.params),
                         {"lifespan": "3600", "client_id": "staff-portal", "redirect_uri": "https://da.example/"})
        self.assertEqual(json.loads(calls[-1].content), ["UPDATE_PASSWORD", "VERIFY_EMAIL"])
        cfg.update(invite_redirect_uri="")
        admin.send_invite("kc-7")
        self.assertEqual(dict(calls[-1].url.params), {"lifespan": "3600"})

    def test_a_refusal_carries_keycloaks_reason(self):
        admin, _cfg, _calls = keycloak(lambda request: httpx.Response(400, json={"errorMessage": "User email missing"}))
        with self.assertRaises(ValueError) as raised:
            admin.send_invite("kc-7")
        self.assertIn("Keycloak did not send the invite mail (400): User email missing", str(raised.exception))

    def test_a_realm_without_mail_settings_or_a_missing_right_is_reported(self):
        for status in (500, 403):
            admin, _cfg, _calls = keycloak(lambda request, status=status: httpx.Response(status, json={}))
            with self.assertRaises(ku.KeycloakRefused):
                admin.send_invite("kc-7")

    def test_what_keycloak_said_about_a_mail_it_could_not_send_is_kept(self):
        said = {"errorMessage": "Failed to send execute actions email"}
        admin, _cfg, _calls = keycloak(lambda request: httpx.Response(500, json=said))
        with self.assertRaises(ku.KeycloakRefused) as raised:
            admin.send_invite("kc-7")
        self.assertIn("answered 500: Failed to send execute actions email", str(raised.exception))


class InviteStepTests(unittest.TestCase):
    WAITING = [{"internal_record_id": "rec-1", "functional_record_id": "DA-1000000001", "keycloak_user_id": "kc-1"},
               {"internal_record_id": "rec-2", "functional_record_id": "DA-1000000002", "keycloak_user_id": "kc-2"}]

    def test_every_waiting_account_gets_its_mail_and_is_marked_sent(self):
        admin = mock.Mock()
        conn = Conn(self.WAITING)
        self.assertEqual(ku.send_invites(conn, admin, INVITE), 2)
        self.assertEqual([c.args for c in admin.send_invite.call_args_list], [("kc-1",), ("kc-2",)])
        self.assertEqual(conn.outcomes, [{"id": "rec-1", "status": "SENT", "error": None},
                                         {"id": "rec-2", "status": "SENT", "error": None}])
        self.assertEqual(conn.commits, 2)

    def test_a_mail_that_fails_is_recorded_and_the_others_still_go(self):
        admin = mock.Mock()
        admin.send_invite.side_effect = [ku.KeycloakRefused("PUT /users/kc-1/execute-actions-email answered 500"), None]
        conn = Conn(self.WAITING)
        with self.assertLogs("da-keycloak-users", level="ERROR"):
            sent = ku.send_invites(conn, admin, INVITE)
        self.assertEqual(sent, 1)
        self.assertEqual([o["status"] for o in conn.outcomes], ["FAILED", "SENT"])
        self.assertIn("answered 500", conn.outcomes[0]["error"])

    def test_a_failed_mail_waits_before_its_next_try_and_stops_after_the_limit(self):
        self.assertIn("invite_at < now() - make_interval(", ku.INVITES_PENDING)
        self.assertIn("invite_attempts = invite_attempts + 1", ku.INVITE_OUTCOME)
        self.assertNotIn("status =", ku.INVITE_OUTCOME.replace("invite_status =", ""))  # the account's own status is untouched

    def test_the_columns_are_added_once_to_a_table_made_before_them(self):
        old = Conn(columns=["internal_record_id", "status", "attempts"])
        ku.add_invite_columns(old)
        alter = [s for s in old.statements if s.startswith("ALTER TABLE")]
        self.assertEqual(len(alter), 1)
        for name in ("invite_status", "invite_attempts", "invite_error", "invite_at"):
            self.assertIn(f'ADD COLUMN IF NOT EXISTS "{name}"', alter[0])
        self.assertNotIn("DROP", alter[0])
        new = Conn(columns=["internal_record_id", *ku.INVITE_COLUMNS, *ku.ACCOUNT_COLUMNS])
        ku.add_invite_columns(new)
        self.assertEqual([s for s in new.statements if s.startswith("ALTER TABLE")], [])


class Scalar:
    def __init__(self, value):
        self.value = value

    def scalar(self):
        return self.value


class RunConn(Conn):
    """A database connection, as far as a whole run (sync_pending) uses it."""

    def __init__(self, pending=(), waiting=()):
        super().__init__(waiting, columns=["internal_record_id", *ku.INVITE_COLUMNS])
        self.pending, self.records, self.runs = list(pending), [], []

    def execute(self, statement, params=None):
        sql = str(statement)
        if "pg_try_advisory_lock" in sql:
            return Scalar(True)
        if sql == ku.PENDING:
            self.statements.append(sql)
            return Rows(self.pending)
        if sql == ku.RECORD_OUTCOME:
            self.records.append(params)
            return Rows([])
        if sql == ku.RUN_OUTCOME:
            self.runs.append(params)
            return Rows([])
        return super().execute(statement, params)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class Engine:
    def __init__(self, conn):
        self.conn = conn

    def connect(self):
        return self.conn


def person(n):
    return {"internal_record_id": f"rec-{n}", "functional_record_id": f"DA-100000000{n}", "first_name": "A",
            "middle_name": "B", "last_name": "C", "email": f"p{n}@example.org", "position": "SUPERVISOR"}


class Realm:
    """A Keycloak realm behind the admin API: creates users, and answers `refuse`
    (a status code) when the user of one of `refused` (usernames) is created."""

    def __init__(self, refuse=None, refused=(), mail=204):
        self.refuse, self.refused, self.mail = refuse, {u.lower() for u in refused}, mail
        self.users, self.mailed = {}, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.split("/admin/realms/staff", 1)[1]
        if request.method == "GET" and path == "/users":
            name = request.url.params.get("username")
            return httpx.Response(200, json=[u for u in self.users.values() if name and u["username"] == name.lower()])
        if request.method == "POST" and path == "/users":
            user = json.loads(request.content)
            if user["username"].lower() in self.refused:
                return httpx.Response(self.refuse, json={"errorMessage": "refused"})
            user = {**user, "id": f"kc-{len(self.users) + 1}", "username": user["username"].lower()}
            self.users[user["id"]] = user
            return httpx.Response(201, headers={"Location": str(request.url) + "/" + user["id"]})
        user_id = path.split("/")[2]
        if path.endswith("/execute-actions-email"):
            self.mailed.append(user_id)
            return httpx.Response(self.mail, json={"errorMessage": "Failed to send execute actions email"})
        if request.method == "PUT":
            self.users[user_id].update(json.loads(request.content))
            return httpx.Response(204)
        return httpx.Response(200, json=self.users[user_id])


def run(conn, realm, token=200):
    """One run of sync_pending with the real KeycloakAdmin against `realm`."""
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(token, json={"access_token": "t", "expires_in": 300})
        return realm(request)

    admin = ku.KeycloakAdmin(dict(INVITE), httpx.Client(transport=httpx.MockTransport(handle)))
    return ku.sync_pending(Engine(conn), dict(INVITE), admin=admin)


class OneRecordDoesNotStopTheOthersTests(unittest.TestCase):
    """Keycloak refusing one record's request (403, 5xx) used to stop the whole
    run without a trace, and the next run started at the same record: nobody
    after it got an account or a mail. Seen as: no new account since one day."""

    def refused_first(self, status):
        conn = RunConn([person(1), person(2), person(3)])
        realm = Realm(refuse=status, refused=["DA-1000000001"])
        with self.assertLogs("da-keycloak-users", level="ERROR"):
            counts = run(conn, realm)
        return conn, realm, counts

    def test_a_500_for_one_record_is_recorded_and_the_others_get_their_account(self):
        conn, realm, counts = self.refused_first(500)
        self.assertEqual([(r["da_id"], r["status"]) for r in conn.records],
                         [("DA-1000000001", "FAILED"), ("DA-1000000002", "CREATED"), ("DA-1000000003", "CREATED")])
        self.assertIn("answered 500", conn.records[0]["error"])
        self.assertEqual(sorted(u["username"] for u in realm.users.values()), ["da-1000000002", "da-1000000003"])
        self.assertEqual((counts["CREATED"], counts["FAILED"]), (2, 1))

    def test_a_403_for_one_record_is_recorded_and_the_others_get_their_account(self):
        conn, realm, counts = self.refused_first(403)
        self.assertEqual([r["status"] for r in conn.records], ["FAILED", "CREATED", "CREATED"])
        self.assertIn("manage-users", conn.records[0]["error"])  # the reason says which rights are needed
        self.assertEqual(counts["CREATED"], 2)

    def test_the_run_is_not_marked_stopped_when_only_one_record_was_refused(self):
        conn, _, _ = self.refused_first(500)
        self.assertEqual([r["reason"] for r in conn.runs], [None])

    def test_keycloak_refusing_three_records_in_a_row_stops_the_run_and_says_why(self):
        conn = RunConn([person(n) for n in range(1, 6)])
        realm = Realm(refuse=500, refused=[f"DA-100000000{n}" for n in range(1, 6)])
        with self.assertLogs("da-keycloak-users", level="WARNING") as logs:
            run(conn, realm)
        self.assertEqual([r["status"] for r in conn.records], ["FAILED"] * 3)  # the fourth and fifth were not tried
        self.assertEqual(len(conn.runs), 1)
        self.assertIn("3 records in a row", conn.runs[0]["reason"])
        self.assertTrue(any("stopped" in line for line in logs.output))
        self.assertEqual(realm.mailed, [])  # no mail step in a stopped run

    def test_a_record_s_own_fault_between_refusals_does_not_count_towards_the_stop(self):
        conn = RunConn([person(n) for n in range(1, 5)])
        realm = Realm(refuse=500, refused=["DA-1000000001", "DA-1000000002", "DA-1000000004"])
        with self.assertLogs("da-keycloak-users", level="ERROR"):
            run(conn, realm)
        self.assertEqual([r["status"] for r in conn.records], ["FAILED", "FAILED", "CREATED", "FAILED"])
        self.assertEqual([r["reason"] for r in conn.runs], [None])


class KeycloakOutOfReachTests(unittest.TestCase):
    """No token or no connection: nothing about a record is wrong, so no record
    is touched and no attempt is counted; the reason is kept where it can be read."""

    def test_no_token_touches_no_record_and_the_reason_is_kept(self):
        conn = RunConn([person(1), person(2)])
        with self.assertLogs("da-keycloak-users", level="WARNING") as logs:
            counts = run(conn, Realm(), token=401)
        self.assertEqual(conn.records, [])
        self.assertEqual(len(conn.runs), 1)
        self.assertIn("refused a token (401)", conn.runs[0]["reason"])
        self.assertTrue(any("stopped" in line for line in logs.output))
        self.assertEqual(sum(counts.values()), 0)

    def test_a_run_that_reached_keycloak_clears_the_reason(self):
        conn = RunConn([person(1)])
        run(conn, Realm())
        self.assertEqual([r["reason"] for r in conn.runs], [None])

    def test_the_admin_api_refusing_a_call_is_not_keycloak_out_of_reach(self):
        for status in (401, 403, 500, 503):
            admin, _, _ = keycloak(lambda request, status=status: httpx.Response(status, json={}))
            with self.assertRaises(ku.KeycloakRefused):
                admin.get("kc-1")
        self.assertFalse(issubclass(ku.KeycloakRefused, ku.KeycloakUnavailable))

    def test_no_connection_is_keycloak_out_of_reach(self):
        def down(request):
            raise httpx.ConnectError("no route", request=request)

        admin, _, _ = keycloak(down)
        with self.assertRaises(ku.KeycloakUnavailable):
            admin.get("kc-1")

    def test_the_run_status_table_is_created_only_when_missing(self):
        self.assertIn("CREATE TABLE IF NOT EXISTS", ku.CREATE_RUNS_TABLE)
        self.assertIn("stopped_since = CASE", ku.RUN_OUTCOME)  # kept from the first run that stopped


class InviteOutOfReachTests(unittest.TestCase):
    WAITING = [{"internal_record_id": f"rec-{n}", "functional_record_id": f"DA-100000000{n}", "keycloak_user_id": f"kc-{n}"}
               for n in range(1, 6)]

    def test_keycloak_out_of_reach_counts_no_mail_attempt(self):
        admin = mock.Mock()
        admin.send_invite.side_effect = ku.KeycloakUnavailable("token request failed: timeout")
        conn = Conn(self.WAITING)
        with self.assertLogs("da-keycloak-users", level="WARNING"):
            sent, stopped = ku.send_waiting_invites(conn, admin, INVITE)
        self.assertEqual((sent, conn.outcomes), (0, []))
        self.assertIn("token request failed", stopped)
        self.assertEqual(admin.send_invite.call_count, 1)

    def test_three_mails_refused_in_a_row_stop_the_mail_step(self):
        admin = mock.Mock()
        admin.send_invite.side_effect = ku.KeycloakRefused("PUT /users/x/execute-actions-email answered 500")
        conn = Conn(self.WAITING)
        with self.assertLogs("da-keycloak-users", level="ERROR"):
            sent, stopped = ku.send_waiting_invites(conn, admin, INVITE)
        self.assertEqual(sent, 0)
        self.assertEqual([o["status"] for o in conn.outcomes], ["FAILED"] * 3)
        self.assertIn("3 mails in a row", stopped)


class RetryPlanTests(unittest.TestCase):
    """A failure is tried again after a wait that grows (2 min, 5 min, 15 min,
    1 h, 3 h, then every 6 h) for DA_KEYCLOAK_RETRY_DAYS (7), not ten times in
    twenty minutes: a mail server down for an afternoon loses nobody."""

    def test_the_waits_grow_to_six_hours_and_cover_the_days(self):
        delays = ku.retry_plan(120, 7)
        self.assertEqual(delays[:6], [120, 300, 900, 3600, 10800, 21600])
        self.assertEqual(set(delays[6:]), {21600})
        self.assertGreaterEqual(sum(delays), 7 * 86400)
        self.assertLess(sum(delays[:-1]), 7 * 86400)

    def test_a_longer_first_wait_is_kept(self):
        self.assertEqual(ku.retry_plan(600, 7)[:4], [600, 600, 900, 3600])

    def test_settings_give_the_plan_and_as_many_tries_as_it_has_waits(self):
        with mock.patch.dict(os.environ, {"DA_KEYCLOAK_RETRY_SECONDS": "120"}, clear=False):
            os.environ.pop("DA_KEYCLOAK_MAX_ATTEMPTS", None)
            os.environ.pop("DA_KEYCLOAK_RETRY_DAYS", None)
            cfg = ku.settings()
        self.assertEqual(cfg["retry_delays"], ku.retry_plan(120, 7))
        self.assertEqual(cfg["max_attempts"], len(cfg["retry_delays"]) + 1)

    def test_days_and_an_explicit_number_of_tries_can_be_set(self):
        with mock.patch.dict(os.environ, {"DA_KEYCLOAK_RETRY_SECONDS": "120", "DA_KEYCLOAK_RETRY_DAYS": "1",
                                          "DA_KEYCLOAK_MAX_ATTEMPTS": "4"}, clear=False):
            cfg = ku.settings()
        self.assertEqual(cfg["retry_delays"], ku.retry_plan(120, 1))
        self.assertEqual(cfg["max_attempts"], 4)

    def test_both_steps_wait_by_the_plan_and_take_what_was_never_tried_first(self):
        wait = "make_interval(secs => (CAST(:delays AS integer[]))[LEAST("
        self.assertIn("k.updated_at < now() - " + wait + "k.attempts, :steps)])", ku.PENDING)
        self.assertIn("invite_at < now() - " + wait + "invite_attempts, :steps)])", ku.INVITES_PENDING)
        self.assertIn("ORDER BY (k.internal_record_id IS NOT NULL), d.created_at", ku.PENDING)
        self.assertIn("ORDER BY (invite_status = 'FAILED'), updated_at", ku.INVITES_PENDING)


class RoleNameTests(unittest.TestCase):
    """A role is found whatever its upper and lower case. On 8 Dec 2026 the
    oan-client role "executive" became "Executive" in Keycloak, the setting
    still said "oan-client:executive", and every new Executive Officer got an
    account without that role and without the invite mail."""

    def realm(self, names):
        mapped = []

        def answers(request: httpx.Request) -> httpx.Response:
            path = request.url.path.split("/admin/realms/staff", 1)[1]
            if path == "/clients":
                return httpx.Response(200, json=[{"id": "c-1", "clientId": request.url.params["clientId"]}])
            if path in ("/clients/c-1/roles", "/roles"):
                wanted = request.url.params.get("search", "").lower()
                return httpx.Response(200, json=[{"id": "r-" + n, "name": n} for n in names if wanted in n.lower()])
            if path.startswith(("/clients/c-1/roles/", "/roles/")):
                name = path.rsplit("/", 1)[1]
                return httpx.Response(200, json={"id": "r-" + name, "name": name}) if name in names else httpx.Response(404, json={})
            if request.method == "POST" and "/role-mappings/" in path:
                mapped.append((path, [r["name"] for r in json.loads(request.content)]))
                return httpx.Response(204)
            return httpx.Response(404, json={})

        admin, _, calls = keycloak(answers)
        return admin, mapped, calls

    def test_a_role_written_in_another_case_is_found_and_given(self):
        admin, mapped, _ = self.realm(["Executive", "Supervisor"])
        with self.assertLogs("da-keycloak-users", level="WARNING") as logs:
            admin.give_roles("kc-1", [("oan-client", "executive")])
        self.assertEqual(mapped, [("/users/kc-1/role-mappings/clients/c-1", ["Executive"])])
        self.assertTrue(any("'executive'" in line and "'Executive'" in line for line in logs.output))

    def test_a_role_written_as_keycloak_has_it_needs_no_search(self):
        admin, mapped, calls = self.realm(["Executive", "executive"])
        admin.give_roles("kc-1", [("oan-client", "executive")])
        self.assertEqual(mapped[0][1], ["executive"])  # the exact name wins over one that differs in case
        self.assertFalse(any("search" in str(c.url) for c in calls))

    def test_a_role_keycloak_does_not_have_in_any_case_is_reported(self):
        admin, mapped, _ = self.realm(["Supervisor", "Executive Assistant"])
        with self.assertRaises(ValueError) as raised:
            admin.give_roles("kc-1", [("oan-client", "executive")])
        self.assertIn("Keycloak has no role 'executive' on client 'oan-client'", str(raised.exception))
        self.assertEqual(mapped, [])

    def test_two_roles_that_differ_only_in_case_are_not_guessed_between(self):
        admin, mapped, _ = self.realm(["Executive", "EXECUTIVE"])
        with self.assertRaises(ValueError) as raised:
            admin.give_roles("kc-1", [("oan-client", "executive")])
        self.assertIn("'EXECUTIVE', 'Executive'", str(raised.exception))
        self.assertEqual(mapped, [])

    def test_a_realm_role_is_found_the_same_way(self):
        admin, mapped, _ = self.realm(["Offline_Access"])
        with self.assertLogs("da-keycloak-users", level="WARNING"):
            admin.give_roles("kc-1", [(None, "offline_access")])
        self.assertEqual(mapped, [("/users/kc-1/role-mappings/realm", ["Offline_Access"])])

    def test_the_same_role_is_looked_up_once_in_a_run(self):
        admin, mapped, calls = self.realm(["Executive"])
        with self.assertLogs("da-keycloak-users", level="WARNING") as logs:
            admin.give_roles("kc-1", [("oan-client", "executive")])
            admin.give_roles("kc-2", [("oan-client", "executive")])
        self.assertEqual(len(mapped), 2)
        self.assertEqual(sum("search" in str(c.url) for c in calls), 1)
        self.assertEqual(len(logs.output), 1)


class WhoCanSignInTests(unittest.TestCase):
    def test_an_account_without_a_sign_in_secret_has_no_credentials(self):
        admin, _, calls = keycloak(lambda request: httpx.Response(200, json=[]))
        self.assertFalse(admin.has_credentials("kc-1"))
        self.assertTrue(calls[-1].url.path.endswith("/users/kc-1/credentials"))

    def test_an_account_with_a_password_has(self):
        admin, _, _ = keycloak(lambda request: httpx.Response(200, json=[{"type": "password"}]))
        self.assertTrue(admin.has_credentials("kc-1"))


class MailAfterAFailedFirstRunTests(unittest.TestCase):
    """The whole case: the role is missing, then it is there."""

    def realm(self, roles):
        users, mailed = {}, []

        def answers(request: httpx.Request) -> httpx.Response:
            path = request.url.path.split("/admin/realms/staff", 1)[1]
            if path == "/clients":
                return httpx.Response(200, json=[{"id": "c-1", "clientId": "oan-client"}])
            if path == "/clients/c-1/roles":
                return httpx.Response(200, json=[{"id": n, "name": n} for n in roles])
            if path.startswith("/clients/c-1/roles/"):
                name = path.rsplit("/", 1)[1]
                return httpx.Response(200, json={"id": name, "name": name}) if name in roles else httpx.Response(404, json={})
            if path == "/users" and request.method == "GET":
                name = request.url.params.get("username")
                return httpx.Response(200, json=[u for u in users.values() if name and u["username"] == name.lower()])
            if path == "/users":
                user = {**json.loads(request.content), "id": f"kc-{len(users) + 1}"}
                user["username"] = user["username"].lower()
                users[user["id"]] = user
                return httpx.Response(201, headers={"Location": str(request.url) + "/" + user["id"]})
            user_id = path.split("/")[2]
            if path.endswith("/credentials"):
                return httpx.Response(200, json=[])
            if path.endswith("/execute-actions-email"):
                mailed.append(user_id)
                return httpx.Response(204)
            if "/role-mappings/" in path:
                users[user_id].setdefault("roles", []).extend(r["name"] for r in json.loads(request.content))
                return httpx.Response(204)
            if request.method == "PUT":
                users[user_id].update(json.loads(request.content))
                return httpx.Response(204)
            return httpx.Response(200, json=users[user_id])

        return answers, users, mailed

    def one_run(self, answers):
        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/token"):
                return httpx.Response(200, json={"access_token": "t", "expires_in": 300})
            return answers(request)

        cfg = {**INVITE, "roles": {"SUPERVISOR": ["oan-client:Field Supervisor"]}}
        conn = RunConn([person(1)])
        ku.sync_pending(Engine(conn), cfg, admin=ku.KeycloakAdmin(cfg, httpx.Client(transport=httpx.MockTransport(handle))))
        return conn

    def test_the_account_waits_for_its_mail_once_the_role_is_there(self):
        roles = []
        answers, users, mailed = self.realm(roles)
        with self.assertLogs("da-keycloak-users", level="ERROR"):
            first = self.one_run(answers)
        self.assertEqual([(r["status"], r["invite"]) for r in first.records], [("FAILED", None)])
        self.assertIn("Keycloak has no role 'Field Supervisor' on client 'oan-client'", first.records[0]["error"])
        self.assertEqual((len(users), mailed), (1, []))  # the account is there, without the role and without a mail

        roles.append("Field Supervisor")  # an administrator creates the role
        second = self.one_run(answers)
        self.assertEqual([(r["status"], r["invite"]) for r in second.records], [("CREATED", "PENDING")])
        self.assertEqual((len(users), users["kc-1"]["roles"]), (1, ["Field Supervisor"]))  # no second account


class FollowSettingsTests(unittest.TestCase):
    def test_accounts_follow_the_record_status_unless_switched_off(self):
        for value, on in (("", True), ("true", True), ("false", False), ("FALSE", False)):
            with mock.patch.dict(os.environ, {"DA_KEYCLOAK_FOLLOW_STATUS": value}, clear=True):
                self.assertEqual(ku.settings()["follow_status"], on, value)


class OpenOrCloseAnAccountTests(unittest.TestCase):
    """An inactive person cannot sign in: their account is disabled, and
    enabled again when the record is made active."""

    def realm(self, user):
        sent = []

        def answers(request: httpx.Request) -> httpx.Response:
            if request.method == "GET":
                return httpx.Response(200, json=user) if user else httpx.Response(404, json={"error": "User not found"})
            sent.append((request.method, request.url.path.rsplit("/users/", 1)[1],
                         json.loads(request.content) if request.content else None))
            return httpx.Response(204)

        admin, _, _ = keycloak(answers)
        return admin, sent

    def test_closing_disables_the_account_and_ends_its_sessions(self):
        admin, sent = self.realm({"id": "kc-1", "username": "da-1000000001", "enabled": True, "email": "a@example.org"})
        self.assertEqual(admin.set_enabled("kc-1", False, "DA-1000000001"), "DONE")
        self.assertEqual(sent[0][:2], ("PUT", "kc-1"))
        self.assertEqual((sent[0][2]["enabled"], sent[0][2]["email"]), (False, "a@example.org"))
        self.assertEqual(sent[1][:2], ("POST", "kc-1/logout"))

    def test_opening_enables_it_and_ends_nothing(self):
        admin, sent = self.realm({"id": "kc-1", "username": "da-1000000001", "enabled": False})
        self.assertEqual(admin.set_enabled("kc-1", True, "DA-1000000001"), "DONE")
        self.assertEqual([(m, path, body["enabled"]) for m, path, body in sent], [("PUT", "kc-1", True)])

    def test_an_account_already_as_wanted_is_not_written(self):
        admin, sent = self.realm({"id": "kc-1", "username": "da-1000000001", "enabled": False})
        self.assertEqual(admin.set_enabled("kc-1", False, "DA-1000000001"), "SAME")
        self.assertEqual(sent, [])

    def test_an_account_under_another_username_is_someone_elses_and_is_left_alone(self):
        # Found by its email when the record was linked: it may be a staff member's own login.
        admin, sent = self.realm({"id": "kc-1", "username": "almaz", "enabled": True})
        self.assertEqual(admin.set_enabled("kc-1", False, "DA-1000000001"), "FOREIGN")
        self.assertEqual(sent, [])

    def test_an_account_keycloak_no_longer_has_is_reported_as_gone(self):
        admin, sent = self.realm(None)
        self.assertEqual(admin.set_enabled("kc-1", False, "DA-1000000001"), "GONE")
        self.assertEqual(sent, [])

    def test_a_refused_write_is_an_error(self):
        def answers(request: httpx.Request) -> httpx.Response:
            if request.method == "GET":
                return httpx.Response(200, json={"id": "kc-1", "username": "da-1000000001", "enabled": True})
            return httpx.Response(400, json={"errorMessage": "nope"})

        admin, _, _ = keycloak(answers)
        with self.assertRaises(ValueError) as raised:
            admin.set_enabled("kc-1", False, "DA-1000000001")
        self.assertIn("Keycloak did not disable the account (400): nope", str(raised.exception))


class StatusAdmin:
    """Stands in for KeycloakAdmin in the follow step."""

    def __init__(self, answers=None):
        self.answers, self.calls = dict(answers or {}), []

    def set_enabled(self, user_id, enabled, da_id):
        self.calls.append((user_id, enabled, da_id))
        answer = self.answers.get(user_id, "DONE")
        if isinstance(answer, Exception):
            raise answer
        return answer


class StatusConn(Conn):
    def __init__(self, to_close=(), to_open=()):
        super().__init__()
        self.to_close, self.to_open, self.marks = list(to_close), list(to_open), []

    def execute(self, statement, params=None):
        sql = str(statement)
        if sql == ku.ACCOUNTS_TO_CLOSE:
            self.statements.append(sql)
            return Rows(self.to_close)
        if sql == ku.ACCOUNTS_TO_OPEN:
            self.statements.append(sql)
            return Rows(self.to_open)
        if sql == ku.ACCOUNT_OUTCOME:
            self.marks.append(params)
            return Rows([])
        return super().execute(statement, params)


def account(n):
    return {"internal_record_id": f"rec-{n}", "functional_record_id": f"DA-100000000{n}", "keycloak_user_id": f"kc-{n}"}


class AccountsFollowTheStatusTests(unittest.TestCase):
    def test_the_account_of_an_inactive_person_is_closed_and_marked(self):
        conn, admin = StatusConn(to_close=[account(1)]), StatusAdmin()
        self.assertEqual(ku.follow_status(conn, admin, INVITE), (1, 0, None))
        self.assertEqual(admin.calls, [("kc-1", False, "DA-1000000001")])
        self.assertEqual(conn.marks, [{"id": "rec-1", "closed": True, "error": None}])
        self.assertGreaterEqual(conn.commits, 1)

    def test_the_account_of_a_person_made_active_again_is_opened(self):
        conn, admin = StatusConn(to_open=[account(2)]), StatusAdmin()
        self.assertEqual(ku.follow_status(conn, admin, INVITE), (0, 1, None))
        self.assertEqual(admin.calls, [("kc-2", True, "DA-1000000002")])
        self.assertEqual(conn.marks, [{"id": "rec-2", "closed": False, "error": None}])

    def test_only_accounts_this_code_closed_are_opened_and_only_open_ones_closed(self):
        self.assertIn("NOT k.account_closed", ku.ACCOUNTS_TO_CLOSE)
        self.assertIn("d.record_status <> 'ACTIVE'", ku.ACCOUNTS_TO_CLOSE)
        self.assertIn("k.account_closed", ku.ACCOUNTS_TO_OPEN)
        self.assertNotIn("NOT k.account_closed", ku.ACCOUNTS_TO_OPEN)
        self.assertIn("d.record_status = 'ACTIVE'", ku.ACCOUNTS_TO_OPEN)
        for query in (ku.ACCOUNTS_TO_CLOSE, ku.ACCOUNTS_TO_OPEN):
            self.assertIn("k.keycloak_user_id IS NOT NULL", query)

    def test_someone_elses_account_or_one_that_is_gone_is_marked_with_why_and_not_tried_again(self):
        conn = StatusConn(to_close=[account(1), account(2)])
        admin = StatusAdmin({"kc-1": "FOREIGN", "kc-2": "GONE"})
        self.assertEqual(ku.follow_status(conn, admin, INVITE), (0, 0, None))
        self.assertEqual([m["closed"] for m in conn.marks], [True, True])
        self.assertIn("another username", conn.marks[0]["error"])
        self.assertIn("no longer has", conn.marks[1]["error"])

    def test_one_account_keycloak_refuses_does_not_keep_the_next_from_closing(self):
        conn = StatusConn(to_close=[account(1), account(2)])
        admin = StatusAdmin({"kc-1": ValueError("Keycloak did not disable the account (400): nope")})
        with self.assertLogs("da-keycloak-users", level="ERROR"):
            self.assertEqual(ku.follow_status(conn, admin, INVITE), (1, 0, None))
        self.assertEqual(conn.marks[0], {"id": "rec-1", "closed": False,
                                         "error": "Keycloak did not disable the account (400): nope"})
        self.assertEqual(conn.marks[1], {"id": "rec-2", "closed": True, "error": None})

    def test_keycloak_out_of_reach_stops_the_step_and_marks_nothing(self):
        conn = StatusConn(to_close=[account(1), account(2)])
        admin = StatusAdmin({"kc-1": ku.KeycloakUnavailable("Keycloak cannot be reached")})
        self.assertEqual(ku.follow_status(conn, admin, INVITE), (0, 0, "Keycloak cannot be reached"))
        self.assertEqual((conn.marks, admin.calls), ([], [("kc-1", False, "DA-1000000001")]))

    def test_a_failed_account_waits_before_it_is_tried_again(self):
        for query in (ku.ACCOUNTS_TO_CLOSE, ku.ACCOUNTS_TO_OPEN):
            self.assertIn("k.account_at IS NULL OR k.account_at < now() - make_interval(secs => :wait)", query)


class RunFollowsTheStatusTests(unittest.TestCase):
    class RunStatusConn(RunConn):
        def __init__(self, to_close=()):
            super().__init__()
            self.to_close, self.marks = list(to_close), []

        def execute(self, statement, params=None):
            sql = str(statement)
            if sql == ku.ACCOUNTS_TO_CLOSE:
                return Rows(self.to_close)
            if sql == ku.ACCOUNT_OUTCOME:
                self.marks.append(params)
                return Rows([])
            return super().execute(statement, params)

    def test_a_run_closes_the_accounts_of_inactive_people(self):
        conn, admin = self.RunStatusConn([account(1)]), StatusAdmin()
        admin.find = admin.get = admin.create = admin.send_invite = mock.Mock(side_effect=AssertionError("no account work"))
        counts = ku.sync_pending(Engine(conn), {**INVITE, "follow_status": True}, admin=admin)
        self.assertEqual((counts["CLOSED"], counts["REOPENED"]), (1, 0))
        self.assertEqual(conn.marks, [{"id": "rec-1", "closed": True, "error": None}])

    def test_a_run_with_the_setting_off_leaves_the_accounts_alone(self):
        conn, admin = self.RunStatusConn([account(1)]), StatusAdmin()
        counts = ku.sync_pending(Engine(conn), {**INVITE, "follow_status": False}, admin=admin)
        self.assertEqual((counts["CLOSED"], admin.calls, conn.marks), (0, [], []))

    def test_the_table_gets_the_columns_that_remember_a_closed_account(self):
        self.assertEqual(set(ku.ACCOUNT_COLUMNS), {"account_closed", "account_error", "account_at"})
        conn = Conn(columns=["internal_record_id", *ku.INVITE_COLUMNS])
        ku.add_invite_columns(conn)
        added = [sql for sql in conn.statements if sql.startswith("ALTER TABLE")]
        self.assertEqual(len(added), 1)
        self.assertIn('ADD COLUMN IF NOT EXISTS "account_closed" BOOLEAN NOT NULL DEFAULT false', added[0])


STAFF_RECORD = {**RECORD, "internal_record_id": "rec-s", "functional_record_id": "STAFF-1000000001",
                "position": "EXECUTIVE_OFFICER", "register": "STAFF"}


class StaffAccountTests(unittest.TestCase):
    """A person in the Staff register gets an account the same way, by a switch and roles of its own."""

    def test_each_register_has_its_own_switch_and_staff_is_off_until_switched_on(self):
        for env, registers in (({}, []), ({"DA_KEYCLOAK_USERS_ENABLED": "true"}, ["DA"]),
                               ({"STAFF_KEYCLOAK_USERS_ENABLED": "true"}, ["STAFF"]),
                               ({"DA_KEYCLOAK_USERS_ENABLED": "true", "STAFF_KEYCLOAK_USERS_ENABLED": "TRUE"},
                                ["DA", "STAFF"])):
            with mock.patch.dict(os.environ, env, clear=True):
                cfg = ku.settings()
            self.assertEqual((cfg["registers"], cfg["enabled"]), (registers, bool(registers)), env)

    def test_the_account_is_under_the_staff_id_with_the_records_name_and_email(self):
        admin = Admin()
        user_id, status = ku.ensure_user(admin, STAFF_RECORD, CFG)
        user = admin.users[user_id]
        self.assertEqual((status, user["username"], user["email"]),
                         ("CREATED", "STAFF-1000000001", "almaz.kassa@example.org"))
        self.assertEqual(user["attributes"], {"da_record_id": ["rec-s"]})
        self.assertEqual(ku.invite_status_for(STAFF_RECORD, status, INVITE), "PENDING")

    def test_a_staff_member_never_gets_the_roles_of_a_da_position_with_the_same_code(self):
        # EXECUTIVE_OFFICER is a position of both registers, and another post in each.
        env = {"DA_KEYCLOAK_ROLES": '{"*": ["c:Everyone"], "EXECUTIVE_OFFICER": ["c:Data Editor"]}'}
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = {**CFG, **{k: v for k, v in ku.settings().items() if k in ("roles", "staff_roles")}}
        admin = Admin()
        user_id, _ = ku.ensure_user(admin, STAFF_RECORD, cfg)
        self.assertEqual(admin.roles, [(user_id, [])])

    def test_staff_roles_come_from_their_own_setting_and_da_people_do_not_get_them(self):
        with mock.patch.dict(os.environ, {"STAFF_KEYCLOAK_ROLES": '{"*": ["oan-client:Grievance Officer"]}'}, clear=True):
            cfg = {**CFG, **{k: v for k, v in ku.settings().items() if k in ("roles", "staff_roles")}}
        admin = Admin()
        staff_id, _ = ku.ensure_user(admin, STAFF_RECORD, cfg)
        da_id, _ = ku.ensure_user(admin, {**RECORD, "email": "other@example.org", "register": "DA"}, cfg)
        self.assertEqual(admin.roles, [(staff_id, [("oan-client", "Grievance Officer")]), (da_id, [])])

    def test_each_register_reads_its_own_table(self):
        self.assertEqual(ku.REGISTER_TABLES, {"DA": "g2p_register_das", "STAFF": "g2p_register_staffs"})

    def test_only_the_registers_that_are_on_are_read(self):
        for statement in (ku.PENDING, ku.ACCOUNTS_TO_CLOSE, ku.ACCOUNTS_TO_OPEN):
            self.assertIn('"public"."g2p_register_das"', statement)
            self.assertIn('"public"."g2p_register_staffs"', statement)
            self.assertIn("d.register = ANY(", statement)

        class Params(RunConn):
            asked = {}

            def execute(self, statement, params=None):
                if str(statement) in (ku.PENDING, ku.ACCOUNTS_TO_CLOSE, ku.ACCOUNTS_TO_OPEN):
                    self.asked[str(statement)] = params["registers"]
                return super().execute(statement, params)

        conn = Params()
        ku.sync_pending(Engine(conn), {**INVITE, "follow_status": True, "registers": ["STAFF"]}, admin=Admin())
        self.assertEqual(list(conn.asked.values()), [["STAFF"]] * 3)

    def test_a_run_creates_the_account_and_mails_the_link(self):
        conn = RunConn([STAFF_RECORD], waiting=[{"internal_record_id": "rec-s", "keycloak_user_id": "kc-1",
                                                "functional_record_id": "STAFF-1000000001"}])
        realm = Realm()
        counts = run(conn, realm)
        self.assertEqual((counts["CREATED"], counts["INVITED"], realm.mailed), (1, 1, ["kc-1"]))
        self.assertEqual(conn.records[0]["da_id"], "STAFF-1000000001")


if __name__ == "__main__":
    unittest.main()
