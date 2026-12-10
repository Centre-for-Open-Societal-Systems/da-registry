"""One email and one phone number per person, across every register of people (DA and Staff).

An email is a person's sign-in: Keycloak keeps one account per email, so two
active people with one email cannot both sign in, whichever register each is
in. A phone number is how a person is reached, so it is one person's as well.
The check runs when a record is saved (web form, file import, the DA Services
push, a change request), as the Fayda ID check does, so the user is told on
the contact section and can correct it there.

A value is taken by:
  - an ACTIVE record of any register below;
  - a submission of any register below that is waiting for approval, or is
    approved and not yet written to the register;
  - a change request of another record that is waiting for approval and
    carries the value (a staff member's new number waits for two approvers).
A change request is asked again when it is applied (taken_by_change_request,
from the domain services' pre_approve): a value someone else took meanwhile
stops it with the reason, not with a database error or a second holder.
It is not taken by a draft (an abandoned draft would hold the value for ever),
a rejected submission or a record that is no longer active (a development
agent who became staff keeps their email and number in the Staff register).

The record being saved is left out by its internal_record_id, so saving a
section again, or a change request on the record itself, is not a duplicate of
itself.

How a value is compared is said once per rule, in SQL (key_sql) and in Python
(key), and the two agree: emails trimmed and without regard to case; phone
numbers by their nine national digits, so 0911234567, +251911234567 and
911234567 are one number. Only the phone number itself is one person's: the
Telegram and the alternate number may be a relative's.

This is the one file that names the tables of both registers. It reads the
value, the ID and the status of a record, and writes nothing. A register is
added to the rules by adding it to REGISTERS, a value by adding it to RULES.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

from openg2p_fastapi_common.context import dbengine
from sqlalchemy import text


@dataclass(frozen=True)
class Register:
    register_table: str
    intake_table: str


REGISTERS = (
    Register("g2p_register_das", "g2p_intake_form_das"),
    Register("g2p_register_staffs", "g2p_intake_form_staffs"),
)


@dataclass(frozen=True)
class Rule:
    """A value that one person holds alone."""

    column: str  # in the register tables and in the intake tables
    label: str  # the first words of the reason; push_status reads them back
    plural: str  # in the startup warning
    exception_type: str  # what DA Services is told (push status, exceptions list)
    key_sql: str  # how the column is compared, in SQL; {column} is the column
    key: Callable[[object], str]  # the same comparison, in Python
    advice: str  # what to do about a value that is registered

    def key_of(self, column: str) -> str:
        return self.key_sql.format(column=column)

    def index(self, register: Register) -> str:
        """The unique index on the active records' values (startup_migration)."""
        return f"ux_{register.register_table}_{self.column}_active"

    @property
    def held_sql(self) -> str:
        """The rows of a register table that hold a value: the active ones that carry one."""
        column = f'"{self.column}"'
        return f"record_status = 'ACTIVE' AND {column} IS NOT NULL AND {self.key_of(column)} <> ''"

    @property
    def lock_sql(self) -> str:
        """Held by a submit until it is committed, one lock per value: two
        submits of one value take turns (taken, with the submit's session)."""
        return f"SELECT pg_advisory_xact_lock(hashtext('{self.column}:' || :value))"

    def registered_sql(self, register: Register) -> str:
        column = f'"{self.column}"'
        return (
            f'SELECT "functional_record_id" FROM "public"."{register.register_table}" '
            f"WHERE {self.key_of(column)} = :value AND \"record_status\" = 'ACTIVE' "
            'AND "internal_record_id"::text <> :own LIMIT 1'
        )

    def submission_sql(self, register: Register) -> str:
        column = f'f."{self.column}"'
        return (
            f'SELECT s.application_reference FROM "public"."{register.intake_table}" f '
            "JOIN g2p_intake_form_submissions s ON s.submission_id::text = f.submission_id::text "
            f"WHERE {self.key_of(column)} = :value AND f.internal_record_id::text <> :own "
            "AND s.draft_status = 'FINAL' AND (s.approval_status = 'PENDING' OR "
            "(s.approval_status = 'APPROVED' AND s.register_ingest_process_status NOT IN ('PROCESSED', 'FAILED'))) "
            "ORDER BY s.finalized_at LIMIT 1"
        )

    def stored_sql(self, register: Register) -> str:
        """The value a register already holds for the record itself, whatever its status."""
        return (
            f'SELECT "{self.column}" FROM "public"."{register.register_table}" '
            'WHERE "internal_record_id"::text = :own LIMIT 1'
        )

    def change_request_sql(self) -> str:
        """A change request of another record that waits for approval and
        carries the value in one of its rows."""
        column = f"(item ->> '{self.column}')"
        return (
            "SELECT cr.change_request_id FROM g2p_register_change_requests cr "
            "JOIN g2p_register_change_request_payloads p ON p.change_request_id = cr.change_request_id "
            "CROSS JOIN LATERAL json_array_elements(p.change_payload) item "
            "WHERE cr.approval_status = 'PENDING' AND cr.internal_record_id::text <> :own "
            "AND coalesce(item ->> 'edit_action', '') NOT IN ('DELETE', 'NO_CHANGE') "
            f"AND {column} IS NOT NULL AND {self.key_of(column)} = :value "
            "ORDER BY cr.created_at LIMIT 1"
        )

    def duplicate_message(self, value, registered_id: str | None, other_reference: str | None) -> str | None:
        # The wording ("This <label> is already registered / in submission") is
        # what the push status API maps to the rule's exception_type. The value
        # itself is left out: the platform logs the reason (staff API, worker),
        # and a phone number or an email is personal data. The person saving it
        # knows what they typed, and the reason names the field.
        if registered_id:
            return f"This {self.label.lower()} is already registered as {registered_id}. {self.advice}"
        if other_reference and other_reference.startswith(CHANGE_REQUEST):
            return f"This {self.label.lower()} is already in {other_reference}, which is waiting for a decision."
        if other_reference:
            return f"This {self.label.lower()} is already in submission {other_reference}, which is waiting for a decision."
        return None


def _email_key(email) -> str:
    return "" if email is None else str(email).strip().lower()


def _phone_key(number) -> str:
    """The nine national digits: what is left of +251911234567, 0911234567 or
    911234567 without the country code or the trunk 0."""
    return "" if number is None else re.sub(r"[^0-9]", "", str(number))[-9:]


EMAIL = Rule(
    column="email",
    label="Email",
    plural="emails",
    exception_type="DUPLICATE_EMAIL",
    key_sql="lower(btrim({column}))",
    key=_email_key,
    advice="Two people cannot share an email: enter this person's own email.",
)
PHONE = Rule(
    column="mobile_number",
    label="Phone number",
    plural="phone numbers",
    exception_type="DUPLICATE_PHONE",
    key_sql="right(regexp_replace({column}, '[^0-9]', '', 'g'), 9)",
    key=_phone_key,
    advice="Two people cannot share a phone number: enter this person's own number.",
)
RULES = (EMAIL, PHONE)
# How a change request is named as the holder of a value (find_owner, the reason).
CHANGE_REQUEST = "change request "

_TABLES_SQL = text(
    "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_name = ANY(:names)"
)


async def taken(record: dict, session=None) -> str | None:
    """Why the record cannot have one of its values (the first one found to be
    someone else's), or None when they are all free. A section that does not
    carry a value is not asked about it.

    The submit step passes its own session, and each value's lock is then
    taken on it first: a draft does not hold its values, so two forms with one
    email or number that are submitted at the same moment (rows of one import
    file run side by side) would each find it free. With the lock they take
    turns: it is held until the submit is committed, so the second one sees
    the first."""
    own = str(record.get("internal_record_id") or "")
    for rule in RULES:
        value = record.get(rule.column)
        if not value or not rule.key(value):
            continue
        if own and await kept(rule, value, own, session):
            # The record keeps the value it has: only a new or changed value is
            # asked about, so a record that shared a value before this rule can
            # still be saved, and nothing new can be shared.
            continue
        if session is not None:
            await session.execute(text(rule.lock_sql), {"value": rule.key(value)})
        registered, other = await find_owner(rule, value, own, session)
        message = rule.duplicate_message(value, registered, other)
        if message:
            return message
    return None


async def kept(rule: Rule, value, own_record_id: str, session=None) -> bool:
    """True when the register already holds this value for the record itself."""
    if session is not None:
        return await _kept(rule, value, own_record_id, session)
    async with dbengine.get().connect() as conn:
        return await _kept(rule, value, own_record_id, conn)


async def _kept(rule: Rule, value, own_record_id: str, conn) -> bool:
    names = [r.register_table for r in REGISTERS]
    present = set((await conn.execute(_TABLES_SQL, {"names": names})).scalars())
    for register in REGISTERS:
        if register.register_table not in present:
            continue
        row = (await conn.execute(text(rule.stored_sql(register)), {"own": own_record_id})).first()
        if row is not None:
            return rule.key(row[0]) == rule.key(value)
    return False


async def find_owner(rule: Rule, value, own_record_id: str, session=None) -> tuple[str | None, str | None]:
    """(ID of the active record, reference of another live submission) that
    already holds this value, in any register of REGISTERS. A record without
    an ID yet is reported as "another record".

    Asked on `session` when the caller has one (the submit step does, and
    holds the value's lock on it); otherwise on a connection of its own."""
    params = {"value": rule.key(value), "own": own_record_id or ""}
    if not params["value"]:
        return None, None
    if session is not None:
        return await _owner(rule, session, params)
    async with dbengine.get().connect() as conn:
        return await _owner(rule, conn, params)


async def _owner(rule: Rule, conn, params: dict) -> tuple[str | None, str | None]:
    names = [name for r in REGISTERS for name in (r.register_table, r.intake_table)]
    present = set((await conn.execute(_TABLES_SQL, {"names": names})).scalars())
    registers = [r for r in REGISTERS if r.register_table in present]
    for register in registers:
        row = (await conn.execute(text(rule.registered_sql(register)), params)).first()
        if row is not None:
            return str(row[0] or "another record"), None
    for register in registers:
        if register.intake_table not in present:
            continue
        reference = (await conn.execute(text(rule.submission_sql(register)), params)).scalar_one_or_none()
        if reference:
            return None, str(reference)
    change_request = (await conn.execute(text(rule.change_request_sql()), params)).scalar_one_or_none()
    if change_request:
        return None, CHANGE_REQUEST + str(change_request)
    return None, None


async def taken_by_change_request(change_request, session) -> str | None:
    """Why a change request cannot be applied now: a value one of its rows
    gives the record is someone else's (taken). Asked when it is approved,
    on the approval's session, so the value's lock is held until the change
    is written; the record itself and the change request are left out by the
    record's ID."""
    from openg2p_registry_core.models import G2PRegisterChangeRequestPayload

    payload = await session.get(G2PRegisterChangeRequestPayload, change_request.change_request_id)
    for item in (payload.change_payload if payload else None) or []:
        if not isinstance(item, dict) or item.get("edit_action") in ("DELETE", "NO_CHANGE"):
            continue
        message = await taken({**item, "internal_record_id": change_request.internal_record_id}, session)
        if message:
            return message
    return None
