"""Making a development agent Inactive, and Active again.

The record section (97f_record_status.sql) is the platform's record header, with
the status and its reason. A change request on it carries those two fields and
is applied like every other DA change: the approval is in DA Services, which
sends the request (awe_meta_data/20_approval_stage.sql).

What a status change must hold, asked when the change request is made
(validate_domain_attributes) and again when it is applied (pre_approve):

* The status is ACTIVE or INACTIVE, written so. The register stores what was
  sent, so a value tidied here would still reach it as it came.
* The request changes the status and its reason only. The header sends the
  record's other header values back; they must be the record's own.
* Inactive needs a reason, and no active person may still report to the
  person: their "Reports to" would point at someone who is gone.
* Active again is refused while another active person, a submission or a
  change request holds the person's Fayda ID, email or phone number: the three
  are free for someone else while the record is not active.

The Keycloak account follows the status (keycloak_users.py).
"""

from datetime import date, datetime

from sqlalchemy import text

from ... import contact_uniqueness
from .domain_validation_utils import validation_error
from .fayda_uniqueness import duplicate_message, find_fayda_owner

SECTION = "da_record_section_00"
STATUSES = ("ACTIVE", "INACTIVE")
REASON_MAX = 200
# How many of the people reporting to a person a refusal names.
NAMED = 5

_STATUS, _REASON = "record_status", "record_status_reason"
# What a row carries beside the two fields without changing anything, and what
# the platform writes itself on every approval, whatever the row says.
_CARRIED = frozenset({_STATUS, _REASON, "internal_record_id", "link_internal_record_id", "edit_action",
                      "last_approved_at", "last_approved_by"})

_RECORD = text('SELECT * FROM "public"."g2p_register_das" WHERE "internal_record_id" = :id')
_REPORTING = text(
    'SELECT "functional_record_id" FROM "public"."g2p_register_das" '
    'WHERE "reports_to" = :da_id AND "record_status" = \'ACTIVE\' ORDER BY "functional_record_id"'
)


def is_status_change(row: dict) -> bool:
    return _STATUS in row or _REASON in row


def _blank(value) -> bool:
    return value is None or not str(value).strip()


def _same(sent, stored) -> bool:
    """A header value sent back equals the stored one (a date comes back as text)."""
    if _blank(sent) or _blank(stored):
        return _blank(sent) and _blank(stored)
    if isinstance(stored, (datetime, date)) and isinstance(sent, str):
        try:
            parsed = datetime.fromisoformat(sent.strip().replace("Z", "+00:00"))
        except ValueError:
            return False
        if isinstance(stored, datetime):
            return parsed.replace(tzinfo=None) == stored.replace(tzinfo=None)
        return parsed.date() == stored
    return str(sent).strip() == str(stored).strip()


def problem(row: dict, stored: dict | None, reporting: list[str] | tuple = (), taken: str | None = None) -> str | None:
    """What is wrong with a status change, or None. `stored` is the record as
    the register holds it, `reporting` the DA-IDs of the active people who
    report to the person, `taken` what holds the person's Fayda ID, email or
    phone number now (asked only for a record that is made active)."""
    if not stored:
        return "Status: this person is not in the register, so there is no status to change."
    status = row.get(_STATUS, stored.get(_STATUS))
    if status not in STATUSES:
        return "Status: choose Active or Inactive."
    for field, value in row.items():
        if field in _CARRIED or (field == "documents" and not value):
            continue
        if field not in stored or not _same(value, stored[field]):
            return f"The record status section changes only the status and its reason; '{field}' cannot be changed here."
    reason = row.get(_REASON, stored.get(_REASON) if _STATUS not in row else None)
    if not _blank(reason) and len(str(reason).strip()) > REASON_MAX:
        return f"Status, reason: use {REASON_MAX} characters or fewer (this one has {len(str(reason).strip())})."
    if status == "INACTIVE" and _blank(reason):
        return "Status: write why this person is made inactive."
    if status == stored.get(_STATUS):
        return None
    if status == "INACTIVE" and reporting:
        named = ", ".join(reporting[:NAMED]) + (f" and {len(reporting) - NAMED} more" if len(reporting) > NAMED else "")
        who = "1 active person reports" if len(reporting) == 1 else f"{len(reporting)} active people report"
        return (f"Status: {who} to this person ({named}). Give them another person to report to first, "
                "then make this person inactive.")
    if status == "ACTIVE" and taken:
        return "Cannot make this person active again. " + taken
    return None


async def _read(session, statement, params):
    if session is not None:
        return await session.execute(statement, params)
    from openg2p_fastapi_common.context import dbengine

    async with dbengine.get().connect() as conn:
        return await conn.execute(statement, params)


async def _taken(stored: dict, session) -> str | None:
    """What holds the person's Fayda ID, email or phone number now, as the
    rules that keep them to one person say it (fayda_uniqueness, contact_uniqueness)."""
    own = str(stored.get("internal_record_id") or "")
    fayda_id = stored.get("foundational_id")
    if fayda_id:
        message = duplicate_message(fayda_id, *await find_fayda_owner(fayda_id, own))
        if message:
            return message
    contacts = {"internal_record_id": own, "email": stored.get("email"), "mobile_number": stored.get("mobile_number")}
    return await contact_uniqueness.taken(contacts, session) if session is not None else await contact_uniqueness.taken(contacts)


async def check(row: dict, record_id: str, session=None) -> None:
    """Refuse a status change that problem() finds fault with. `session` is the
    approval's own when the change is applied; none when the request is made."""
    stored = (await _read(session, _RECORD, {"id": record_id})).mappings().first()
    stored = dict(stored) if stored else None
    reporting, taken = [], None
    wanted = row.get(_STATUS)
    if stored and wanted in STATUSES and wanted != stored.get(_STATUS):
        if wanted == "INACTIVE":
            found = await _read(session, _REPORTING, {"da_id": stored.get("functional_record_id")})
            reporting = [str(da_id) for da_id in found.scalars().all()]
        else:
            taken = await _taken(stored, session)
    message = problem(row, stored, reporting, taken)
    if message:
        validation_error(message)


async def check_when_applied(change_request, session) -> None:
    """The same check over the rows of a change request on the record section,
    on the approval's session: the people reporting and the person's values may
    have changed since the request was made."""
    if getattr(change_request, "section_id", None) != SECTION:
        return
    from openg2p_registry_core.models import G2PRegisterChangeRequestPayload

    payload = await session.get(G2PRegisterChangeRequestPayload, change_request.change_request_id)
    for row in (payload.change_payload if payload else None) or []:
        if isinstance(row, dict) and row.get("edit_action") not in ("DELETE", "NO_CHANGE") and is_status_change(row):
            await check(row, str(change_request.internal_record_id), session=session)
