"""Domain service of a DA's family members / dependents (child of DA).

A record is one row of the "Family members / dependents" table: the family
member's name, the relationship to the DA and, optionally, the date of birth.

A DA has at most one row of each relationship listed under
oan-once-per-record on the relationship column (Father, Mother; DA-603).

A relationship listed under oan-marital-status-for on the same column is
allowed only while the DA has one of the marital statuses it names (a Spouse
while Married; DA-602). Here a change request is checked against the DA's
saved marital status; the DA domain service refuses a change of the marital
status while such a row is saved, and the intake guard checks a form save and
submit (required_fields_mixin.py), which know the submission.
"""

import logging
from datetime import date

from openg2p_registry_core.services import G2PRegisterDomainService

from .change_target import change_deleted, change_target
from .domain_validation_utils import parse_date, validation_error
from .validation_rules import NAME_MAX_LENGTH

_logger = logging.getLogger("g2p-register-domain-service")

REQUIRED = (("member_name", "Family member name"), ("relationship", "Relationship"))
_SKIP_ACTIONS = {"DELETE", "NO_CHANGE"}

# Relationships a DA has at most once (Father, Mother): the codes the section
# metadata lists under this key on the relationship column (90_dependents.sql).
ONCE_KEY = "oan-once-per-record"
# {relationship: [marital statuses]}: the codes the section metadata lists under
# this key on the relationship column (90_dependents.sql). Compared without regard to case.
MARITAL_KEY = "oan-marital-status-for"
_STORED_SQL = (
    'SELECT "internal_record_id"::text, "relationship" FROM "public"."g2p_register_dependents" '
    """WHERE "link_internal_record_id"::text = :da AND "record_status" = 'ACTIVE'"""
)
_MARITAL_SQL = 'SELECT "marital_status" FROM "public"."g2p_register_das" WHERE "internal_record_id"::text = :da'


def _is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _check(record: dict) -> None:
    fields = REQUIRED if record.get("edit_action") == "ADD" else [f for f in REQUIRED if f[0] in record]
    missing = [label for field, label in fields if _is_blank(record.get(field))]
    if missing:
        validation_error("Required: Family members / dependents: fill in " + ", ".join(missing) + ".")
    name = record.get("member_name")
    if isinstance(name, str):
        record["member_name"] = " ".join(name.split())
        if len(record["member_name"]) > NAME_MAX_LENGTH:
            validation_error(
                f"Family member name: use {NAME_MAX_LENGTH} characters or fewer "
                f"(this one has {len(record['member_name'])})."
            )
    born = parse_date(record.get("date_of_birth"))
    if born is not None and born > date.today():
        validation_error("Date of birth: the date is in the future. Enter today or an earlier date.")


def once_codes(sections) -> set[str]:
    """The relationships a DA has at most once; empty when the form lists none."""
    from .required_fields import _walk

    for _name, schema, _is_list in sections or []:
        for widget in _walk(schema):
            if widget.get("column-key") == "relationship" and isinstance(widget.get(ONCE_KEY), list):
                return {str(code) for code in widget[ONCE_KEY]}
    return set()


def after_change(stored: dict, records: list[dict], deleted) -> list:
    """Relationships of the DA's rows once a change request is applied: the
    stored rows, less the deleted ones, with its UPDATE and ADD rows."""
    rows = {row_id: relationship for row_id, relationship in stored.items() if row_id not in deleted}
    for index, record in enumerate(records):
        action = record.get("edit_action")
        if action in _SKIP_ACTIONS:
            continue
        row_id = str(record.get("internal_record_id") or "")
        if action != "ADD" and row_id in rows:
            if "relationship" in record:
                rows[row_id] = record.get("relationship")
        else:
            rows[f"new:{index}"] = record.get("relationship")
    return list(rows.values())


def check_once(before: list, after: list, once: set[str]) -> None:
    """Refuse a list that has a code of `once` more than once. A DA saved with
    such a duplicate before this rule is not blocked from other changes: only
    a change that adds to the duplicate is refused."""

    def count(values: list, code: str) -> int:
        return sum(1 for value in values if str(value or "").strip() == code)

    for code in sorted(once):
        n = count(after, code)
        if n > 1 and n > count(before, code):
            label = code.removeprefix("REL_").replace("_", " ").capitalize()
            validation_error(
                f"Family members / dependents: a development agent can have only one {label}. "
                f"Edit the {label} already in the list instead of adding another."
            )


def marital_rule(sections) -> dict[str, list[str]]:
    """{relationship: [marital statuses]} from the list sections; empty when the form states none."""
    from .required_fields import _walk

    for _name, schema, is_list in sections or []:
        if not is_list:
            continue
        for widget in _walk(schema):
            rule = widget.get(MARITAL_KEY)
            if widget.get("column-key") == "relationship" and isinstance(rule, dict):
                return {str(code): [str(s) for s in (statuses or [])] for code, statuses in rule.items()}
    return {}


def _key(value) -> str:
    return "" if value is None else str(value).strip().casefold()


def _label(code) -> str:
    return str(code).strip().removeprefix("REL_").replace("_", " ").capitalize()


def _either(codes: list[str]) -> str:
    labels = [_label(code) for code in codes]
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " or " + labels[-1]


def _count(values, code: str) -> int:
    return sum(1 for value in values if _key(value) == _key(code))


def relationship_problem(before: list, after: list, marital_status, rule: dict) -> str | None:
    """Why the list `after` cannot be saved with this marital status, or None.
    Only a change that adds such a row is refused (`before` is the list as it
    was), so a DA saved with one before the rule is not locked."""
    for code, statuses in rule.items():
        if _key(marital_status) in {_key(s) for s in statuses}:
            continue
        n = _count(after, code)
        if n and n > _count(before, code):
            now = f"it is {_label(marital_status)}" if _key(marital_status) else "it is not filled in"
            return (
                f"Family members / dependents: a {_label(code)} can be added only when the marital status is "
                f"{_either(statuses)} ({now}). Set the marital status in the personal details first, "
                "or choose another relationship."
            )
    return None


def marital_status_problem(marital_status, relationships: list, rule: dict) -> str | None:
    """Why the DA cannot have this marital status with these family member
    rows, or None."""
    for code, statuses in rule.items():
        if _count(relationships, code) and _key(marital_status) not in {_key(s) for s in statuses}:
            return (
                f"Marital status: the family members / dependents list has a {_label(code)}, so the marital "
                f"status must be {_either(statuses)}. Remove the {_label(code)} from the list first."
            )
    return None


async def _stored_marital_status(da_id: str):
    """The marital status saved on the DA's register record; None without one."""
    from openg2p_fastapi_common.context import dbengine
    from sqlalchemy import text

    async with dbengine.get().connect() as conn:
        row = (await conn.execute(text(_MARITAL_SQL), {"da": da_id})).first()
    return row[0] if row else None


async def _stored_relationships(da_id: str) -> dict:
    """{row id: relationship} of the DA's active family member rows."""
    from openg2p_fastapi_common.context import dbengine
    from sqlalchemy import text

    async with dbengine.get().connect() as conn:
        return {row_id: relationship for row_id, relationship in await conn.execute(text(_STORED_SQL), {"da": da_id})}


class G2PRegisterDomainServiceDependent(G2PRegisterDomainService):
    _KEYS = ("member_name", "relationship")

    async def validate_domain_attributes(self, records: list[dict]):
        for record in records:
            if record.get("edit_action") not in _SKIP_ACTIONS:
                _check(record)
        if not records:
            return
        from .required_fields import DA_REGISTER_ID, load_sections

        sections = [s for s in await load_sections(DA_REGISTER_ID) if s[2]]
        once, marital = once_codes(sections), marital_rule(sections)
        if not once and not marital:
            return
        target = change_target.get()
        if target:
            # A change request carries only the rows that change; compare with the DA's saved rows.
            stored = await _stored_relationships(target)
            before, after = list(stored.values()), after_change(stored, records, change_deleted.get())
            check_once(before, after, once)
            if marital and relationship_problem(before, after, None, marital):
                # A row that needs a marital status is added: read the DA's.
                message = relationship_problem(before, after, await _stored_marital_status(target), marital)
                if message:
                    validation_error(message)
        else:
            # A form save sends the whole list (saved rows left out are deleted), and a submit
            # checks the saved rows. A row that does not carry its relationship is not counted
            # on a save; the submit counts it.
            check_once([], [r.get("relationship") for r in records if r.get("edit_action") != "DELETE"], once)

    def _joined(self, payload: dict, extra: list[str] | None) -> str:
        parts = [str(item).strip() for item in (extra or []) if str(item).strip()]
        parts.extend(str(payload.get(key) or "").strip() for key in self._KEYS if str(payload.get(key) or "").strip())
        return " ".join(parts).strip()

    def construct_search_text(self, payload: dict, extra: list[str] = None) -> str:
        return self._joined(payload, extra)

    def construct_record_name(self, payload: dict, extra: list[str] = None) -> str:
        return self._joined(payload, extra)
