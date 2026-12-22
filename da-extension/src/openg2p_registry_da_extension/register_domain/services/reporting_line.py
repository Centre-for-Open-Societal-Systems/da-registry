"""Who a person may report to: someone of a higher designation, in the same
place at that person's own level (asked for on 10 Dec 2026).

The rule is a key of OAN's own on the "Reports to" widget of the DA form
(97c_designation_location_reporting.sql):

    "oan-reports-to-rank": {
        "field": "<register_id>.position",
        "ranks": [["DEVELOPMENT_AGENT"], ["SENIOR_DA"], ["SUPERVISOR"],
                  ["EXECUTIVE_OFFICER", "COMMUNICATION_OFFICER"], ["ADMIN"]],
        "match": {"SENIOR_DA": "woreda"},
        "location": {"hierarchy": "<register_id>.geo_code_hierarchy_json",
                     "levels": {...}, "default": "kebele"}
    }

"ranks" go from the lowest designation to the highest; designations in one
group are of the same rank. A person reports to someone of a higher rank: a
development agent to a senior DA, a supervisor, an executive officer, a
communication officer or the administrator; an executive officer or a
communication officer to the administrator only. A designation not named is
not checked.

The place: the person reported to works at the level their own designation
has (location_depth.py): a supervisor in a Woreda, an executive officer in a
Zone, the administrator and a communication officer at no one place. The
person must be in that same Woreda or Zone. A senior DA works in one Kebele
but is reported to from the whole Woreda: the rule's "match" names that level
({"SENIOR_DA": "woreda"}, level_of), so the person must be in the senior DA's
Woreda. Places are compared by their Master Data ids in the stored location
chain (geo_code_hierarchy_json), never by name. The levels are the geo
widget's "oan-location-depth"; "location" in this key is a copy for the form
only.

Someone in another place: on the form, a person may report to someone of a
higher designation who works elsewhere (a Woreda supervisor on leave), with
the reason in reports_to_reason ("Reports to" widget, data path key
"reason"; at most 200 characters). With a reason the place is not checked;
the designation still is. A file import and a DA Services push cannot bring a
reason (their templates do not map one): a reason they send is not taken,
and a stored one counts only while the person reported to stays. A reason for
a person who fits the place is not kept. A file row refused for the place is
told where the reason can be given: on the form (decided 16 Dec 2026: no
column of the import sheet gives it).

Where it is checked: on every save of the record (form section, change
request, file import, DA Services push) by the DA domain service, on submit
(required_fields_mixin.py), and again when a change request is approved (the
DA domain service's pre_approve). A saved record is checked only when it
brings a new or changed person reported to, reason, designation or place; a
link that broke the rule before it existed is not locked.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from . import location_depth
from .required_fields import _field_of, _walk, is_blank

KEY = "oan-reports-to-rank"
# Why the person reported to is in another place.
REASON = "reports_to_reason"
REASON_MAX = 200
OTHER_PLACE = " Or, to keep this person, give the reason they are in another place."
# Said to a row of an import file, which cannot give the reason.
USE_THE_FORM = (
    " A person who reports to someone of another place is not imported from a file: register them on the form,"
    " which asks for the reason."
)


def _from_a_file(record: dict) -> bool:
    """A row of an import file in the registry portal: its source says so, and
    it is not a DA Services push (which carries the record's reference there)."""
    from .validation_rules import is_interactive

    return not is_interactive(record) and is_blank(record.get("upstream_reference"))


def rule_of(widget: Any) -> dict | None:
    rule = widget.get(KEY) if isinstance(widget, dict) else None
    if not isinstance(rule, dict) or not isinstance(rule.get("ranks"), list):
        return None
    return rule


def find_rule(sections: list) -> dict | None:
    """The rule of the register's "Reports to" widget, from (name, schema,
    is_list) sections; None for a register without one (Staff)."""
    for _name, schema, is_list in sections or []:
        if is_list:
            continue
        for widget in _walk(schema):
            rule = rule_of(widget)
            if rule:
                return rule
    return None


def position_field(rule: dict) -> str:
    return _field_of(rule.get("field")) or "position"


def rank_of(rule: dict, position: Any) -> int | None:
    code = "" if position is None else str(position).strip()
    if not code:
        return None
    for index, group in enumerate(rule.get("ranks") or []):
        if isinstance(group, list) and code in {str(g) for g in group}:
            return index
    return None


def above(rule: dict, position: Any) -> list[str]:
    """The designations above this one, nearest first."""
    mine = rank_of(rule, position)
    if mine is None:
        return []
    return [str(code) for group in (rule.get("ranks") or [])[mine + 1:] if isinstance(group, list) for code in group]


def entry_id(chain: Any, level: str) -> str | None:
    """The Master Data id of the chain's entry at `level`, or None."""
    found = location_depth.chain_of(chain)
    for entry in (found or {}).get("hierarchy") or []:
        if isinstance(entry, dict) and location_depth._level(entry) == level:
            value = str(entry.get("level_value_id") or "").strip()
            return value or None
    return None


def level_of(depth_rule: dict | None, position: Any, rule: dict | None = None) -> str:
    """The level a person of this designation works at; "none" without a rule.
    With the reporting rule, the level its "match" names for that designation
    wins: the place at which people report to them (a senior DA works in one
    Kebele and is reported to from the whole Woreda)."""
    match = (rule or {}).get("match") if isinstance((rule or {}).get("match"), dict) else {}
    named = match.get(str(position or "").strip())
    if named:
        return str(named).strip().lower()
    if not depth_rule:
        return location_depth.NONE
    return location_depth.depth_for(depth_rule, {location_depth.position_field(depth_rule): position})


def reason_of(record: dict) -> str:
    """The reason the person reported to is in another place, trimmed; ""
    when there is none."""
    value = record.get(REASON)
    return "" if value is None else str(value).strip()


def problem(
    record: dict, candidate: dict, rule: dict, depth_rule: dict | None, *, may_give_reason: bool = False,
) -> str | None:
    """Why `record` may not report to `candidate` (a stored row with
    functional_record_id, position and geo_code_hierarchy_json), or None.
    With a reason in the record (reason_of) the place is not checked. With
    `may_give_reason` (the form) a place that does not fit says a reason may
    be given; a row of an import file is told to use the form."""
    who = str(candidate.get("functional_record_id") or record.get("reports_to") or "").strip()
    mine = rank_of(rule, record.get(position_field(rule)))
    theirs = rank_of(rule, candidate.get("position"))
    if mine is None or theirs is None or not above(rule, record.get(position_field(rule))):
        # Not ranked, or the highest designation: its "Reports to" is hidden
        # and emptied (the widget's hide action), not checked here.
        return None
    if theirs <= mine:
        return (
            f"Reports to: {who} does not hold a designation above this person's. "
            "Choose a person of a higher designation."
        )
    if reason_of(record):
        return None
    level = level_of(depth_rule, candidate.get("position"), rule)
    if level == location_depth.NONE:
        return None
    place = location_depth.label(level)
    own = entry_id(record.get("geo_code_hierarchy_json"), level)
    if not own:
        return f"Reports to: choose this person's Work location first, down to the {place}."
    if entry_id(candidate.get("geo_code_hierarchy_json"), level) != own:
        return (
            f"Reports to: {who} works in another {place}. Choose a person of this {place}."
            + (OTHER_PLACE if may_give_reason else USE_THE_FORM if _from_a_file(record) else "")
        )
    return None


def location_changed(record: dict, stored: dict, level: str, own_level: str | None = None) -> bool:
    """Whether the record brings another place than the stored one, at `level`
    (the level of the person reported to), or at the record's own level
    `own_level` when that is higher. A chain cut back to a higher level that
    keeps the place (a supervisor's Kebele left out) is not a change."""
    none = location_depth.NONE
    if level == none or own_level == none or "geo_code_hierarchy_json" not in record:
        return False
    order = location_depth.LEVEL_ORDER
    if own_level in order and level in order and order.index(own_level) < order.index(level):
        level = own_level
    return entry_id(record.get("geo_code_hierarchy_json"), level) != entry_id(stored.get("geo_code_hierarchy_json"), level)


_CANDIDATE_SQL = (
    'SELECT "functional_record_id", "internal_record_id", "record_status", "position", "geo_code_hierarchy_json" '
    'FROM "public"."g2p_register_das" WHERE "functional_record_id" = :id '
    'ORDER BY ("record_status" = \'ACTIVE\') DESC LIMIT 1'
)


async def candidate(reports_to: str, session=None) -> dict | None:
    """The person with this DA-ID in the register, or None. On `session` when
    the caller has one (the submit step)."""
    if session is not None:
        row = (await session.execute(text(_CANDIDATE_SQL), {"id": reports_to})).mappings().first()
        return dict(row) if row else None
    from openg2p_fastapi_common.context import dbengine

    async with dbengine.get().connect() as conn:
        row = (await conn.execute(text(_CANDIDATE_SQL), {"id": reports_to})).mappings().first()
    return dict(row) if row else None
