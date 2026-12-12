"""Required-field checks for the DA intake service, from the register metadata.

widget-required (with the show / hide / require conditions of
widget-data-options, see required_fields.py) is the single source of truth.

- save ("Next"): a new record of a web-intake section must carry every
  required, visible field of that section. An update is checked with what the
  submission already stores for the section's fields: the staff form leaves out
  a field it never had a value for (the specialisation that appears once a
  position is chosen), so a required field empty in both is refused too. A list section whose table is marked required (education &
  professional records) is refused with no rows; one that is not (dependents)
  may stay empty.
- submit (finalize): every section of the submission is checked on the server
  for every channel - web, file import and partner push - so an incomplete
  submission never starts an approval.
- a Spouse among the family members only while the DA is Married (DA-602,
  oan-marital-status-for on the relationship column): a save of the list is
  compared with the marital status the submission holds, a save of the
  marital status with the list it holds, and the submit with both.

Messages are readable and name the section, e.g.
"Cannot submit for approval. Required: DA contact details: fill in Mobile Number".
"""

from __future__ import annotations

import json
import logging
from typing import Any

from openg2p_registry_da_extension.register_domain.services.domain_validation_utils import validation_error
from openg2p_registry_da_extension.register_domain.services.required_fields import (
    DA_REGISTER_ID,
    came_from_another_system,
    condition_fields,
    describe,
    fields_in_schema,
    has_requirements,
    list_requires_row,
    load_sections,
    problems,
    row_problems,
    section_name_of,
)

from openg2p_registry_da_extension import contact_uniqueness
from openg2p_registry_da_extension.register_domain.services import location_depth, reporting_line
from openg2p_registry_da_extension.register_domain.services.g2p_register_domain_service_dependent import (
    marital_rule,
    marital_status_problem,
    relationship_problem,
)
from openg2p_registry_da_extension.register_domain.services.validation_rules import is_interactive

_logger = logging.getLogger("da-intake-guard")

EMPTY_LIST = "add at least one row"


def _add(found: dict[str, list[str]], name: str, phrases: list[str]) -> None:
    bucket = found.setdefault(name, [])
    for phrase in phrases:
        if phrase not in bucket:
            bucket.append(phrase)
    if not bucket:
        del found[name]


def _values(row) -> dict:
    """A stored intake row as {column: value}."""
    if hasattr(row, "to_dict"):
        values = row.to_dict()
        if isinstance(values, dict):
            return dict(values)
    return {key: value for key, value in vars(row).items() if not key.startswith("_")}


def _schema(section) -> Any:
    schema = getattr(section, "section_ui_schema", None)
    if isinstance(schema, str):
        try:
            return json.loads(schema)
        except ValueError:
            return None
    return schema


def _list_rule(section) -> dict:
    """The section's oan-marital-status-for rule when it is a list section; empty otherwise."""
    return marital_rule([("", _schema(section), True)]) if getattr(section, "is_list", False) else {}


def _sentence(found: dict[str, list[str]]) -> str:
    return "Required: " + "; ".join(describe(name, phrases) for name, phrases in found.items())


class RequiredFieldsMixin:
    """Placed ahead of the platform intake service; see the module docstring."""

    async def save_intake_form_submission_with_session(
        self, submission_id, section_id, section_payload, section_register_id, form_id, register_id,
        created_by, session, documents=None,
    ):
        section = await self._get_section_or_error(section_id, session)
        schema = section.section_ui_schema
        if has_requirements(schema):
            existing = await self._existing_record_ids(submission_id, section_register_id, session)
            name = section_name_of(section)
            found: dict[str, list[str]] = {}
            is_list = bool(getattr(section, "is_list", False))
            records = [r for r in self._records_for_validation(section_payload) if isinstance(r, dict)]
            # A condition may read a field another section holds (Work location is
            # required unless the position is ADMIN): take it from the submission.
            wanted = [] if is_list else condition_fields(schema)
            parent = await self._parent_record(submission_id, session, register_id) if wanted else {}
            context = {field: parent[field] for field in wanted if parent.get(field) not in (None, "")}
            for record in records:
                if not is_interactive(record):
                    continue
                # A record is new unless the submission already holds it, whatever
                # edit_action the client put on it: the staff UI sends UPDATE for a
                # section it believes it saved, even when nothing was stored.
                new = str(record.get("internal_record_id") or "") not in existing
                if is_list:
                    if record.get("edit_action") != "DELETE":
                        _add(found, name, row_problems(schema, record, absent_is_missing=new))
                else:
                    seen = {**{k: v for k, v in context.items() if k not in record}, **record}
                    if not new:
                        stored = await self._stored_record(
                            submission_id, section_register_id, record.get("internal_record_id"), session)
                        seen = {**{f: stored[f] for f in fields_in_schema(schema) if f in stored}, **seen}
                    _add(found, name, problems(schema, seen, absent_is_missing=new))
            if is_list and list_requires_row(schema, await self._parent_record(submission_id, session, register_id)):
                kept = {str(r.get("internal_record_id")) for r in records if r.get("internal_record_id")} | existing
                deleted = {
                    str(r.get("internal_record_id")) for r in (section_payload or [])
                    if isinstance(r, dict) and r.get("edit_action") == "DELETE"
                }
                if not records and not (kept - deleted):
                    _add(found, name, [EMPTY_LIST])
            if found:
                validation_error(_sentence(found))
        await self._check_spouse_and_marital_status(submission_id, section, section_payload, session, register_id)
        result = await super().save_intake_form_submission_with_session(
            submission_id, section_id, section_payload, section_register_id, form_id, register_id,
            created_by, session, documents=documents,
        )
        # The form's own register (DA, Staff): a section of the record itself, not a list of another register.
        form_register = register_id or DA_REGISTER_ID
        if section_register_id == form_register and any(
            isinstance(r, dict) and "position" in r for r in self._records_for_validation(section_payload) or []
        ):
            await self._fit_stored_location(
                getattr(result, "submission_id", None) or submission_id, session, form_register)
        return result

    async def _check_spouse_and_marital_status(self, submission_id, section, section_payload, session, register_id) -> None:
        """A Spouse among the family members only while the DA is Married
        (DA-602): a save of the list is compared with the marital status the
        submission holds, a save of the marital status with the list it holds.
        A form without the rule (Staff) reads nothing."""
        records = [r for r in self._records_for_validation(section_payload) or [] if isinstance(r, dict)]
        rule = _list_rule(section)
        if rule:
            after = [r.get("relationship") for r in records]
            if not relationship_problem([], after, None, rule):
                return
            parent = await self._parent_record(submission_id, session, register_id)
            message = relationship_problem([], after, parent.get("marital_status"), rule)
        else:
            changed = [r for r in records if "marital_status" in r]
            if getattr(section, "is_list", False) or not changed or not submission_id:
                return
            message = None
            for rule, relationships in await self._saved_relationships(submission_id, session):
                message = message or marital_status_problem(changed[0].get("marital_status"), relationships, rule)
        if message:
            validation_error(message)

    async def _saved_relationships(self, submission_id, session) -> list[tuple[dict, list]]:
        """(rule, relationships) of each list section of the submission's form
        that carries the oan-marital-status-for rule, from the rows the
        submission holds."""
        try:
            submission = await self._get_submission_or_error(submission_id, session)
            sections = [s for s in await self._get_form_sections(submission.form_id, session) if _list_rule(s)]
            out = []
            for section in sections:
                intake_class = await self._resolve_intake_form_class(section.section_register_id, session)
                rows = await self._get_intake_rows(intake_class, submission.submission_id, session)
                rows = rows.values() if isinstance(rows, dict) else rows
                out.append((_list_rule(section), [getattr(row, "relationship", None) for row in rows]))
            return out
        except Exception as exc:  # noqa: BLE001 - nothing stored yet: the submit decides
            _logger.warning("intake guard: no family member rows for submission %s (%s)", submission_id, exc)
            return []

    async def _fit_stored_location(self, submission_id, session, register_id: str = DA_REGISTER_ID) -> None:
        """A change of position on the form reaches the Work location already
        saved in the submission: emptied for a position that has none, cut back
        to the Woreda for a supervisor (location_depth.py). The form then shows
        it so, and the record that is approved, and that DA Services reads,
        carries it so. `register_id` is the form's own register: the rule is
        the one of that register's form, and so is the stored record."""
        if not submission_id:
            return
        rule = location_depth.find_rule(await load_sections(register_id))
        if not rule:
            return
        try:
            submission = await self._get_submission_or_error(submission_id, session)
            intake_class = await self._resolve_intake_form_class(register_id, session)
            rows = await self._get_intake_rows(intake_class, submission.submission_id, session)
        except Exception as exc:  # noqa: BLE001 - nothing stored yet
            _logger.warning("location fit: no record for submission %s (%s)", submission_id, exc)
            return
        changed = False
        for row in rows.values() if isinstance(rows, dict) else rows:
            stored = {key: getattr(row, key, None) for key in (
                location_depth.position_field(rule), "geo_lowest_level_value_id", "geo_code_hierarchy_json")}
            for key, value in location_depth.fitted_columns(stored, rule).items():
                if hasattr(row, key):
                    setattr(row, key, value)
                    changed = True
        if changed:
            await session.flush()

    async def _parent_record(self, submission_id, session, register_id: str | None = None) -> dict:
        """The record of the form's own register (`register_id`: DA, Staff)
        that the submission holds so far: what a condition reading another
        section's field is decided by (the Work location depends on the
        position), and a list section's need for a row (the position decides
        whether an education record is required). Empty when nothing is stored
        yet; the submit check then decides."""
        if not submission_id:
            return {}
        try:
            submission = await self._get_submission_or_error(submission_id, session)
            intake_class = await self._resolve_intake_form_class(register_id or DA_REGISTER_ID, session)
            rows = await self._get_intake_rows(intake_class, submission.submission_id, session)
        except Exception as exc:  # noqa: BLE001 - nothing stored yet
            _logger.warning("intake guard: no record for submission %s (%s)", submission_id, exc)
            return {}
        for row in rows.values() if isinstance(rows, dict) else rows:
            return _values(row)
        return {}

    async def _stored_record(self, submission_id, section_register_id, internal_record_id, session) -> dict:
        """The values the submission stores for one record of the register, by
        column; empty when it stores none."""
        if not submission_id or not internal_record_id:
            return {}
        try:
            submission = await self._get_submission_or_error(submission_id, session)
            intake_class = await self._resolve_intake_form_class(section_register_id, session)
            rows = await self._get_intake_rows(intake_class, submission.submission_id, session)
        except Exception as exc:  # noqa: BLE001 - nothing stored: the record is checked as sent
            _logger.warning("intake guard: no stored record for submission %s (%s)", submission_id, exc)
            return {}
        if isinstance(rows, dict):
            row = rows.get(str(internal_record_id), rows.get(internal_record_id))
        else:
            row = next((r for r in rows if str(getattr(r, "internal_record_id", "")) == str(internal_record_id)), None)
        return _values(row) if row is not None else {}

    async def _existing_record_ids(self, submission_id, section_register_id, session) -> set[str]:
        """internal_record_ids the submission already stores for this register."""
        if not submission_id:
            return set()
        try:
            submission = await self._get_submission_or_error(submission_id, session)
            intake_class = await self._resolve_intake_form_class(section_register_id, session)
            rows = await self._get_intake_rows(intake_class, submission.submission_id, session)
        except Exception as exc:  # noqa: BLE001 - unknown submission: the platform decides below
            _logger.warning("intake guard: no stored rows for submission %s (%s)", submission_id, exc)
            return set()
        # The platform returns {internal_record_id: row}; accept a list of rows too.
        ids = rows.keys() if isinstance(rows, dict) else (getattr(r, "internal_record_id", None) for r in rows)
        return {str(i) for i in ids if i}

    @staticmethod
    async def _check_contacts_at_submit(record: dict, session=None) -> None:
        """One email and one phone number per person (contact_uniqueness),
        asked again when the form is sent for approval: a draft does not hold
        its values, so two drafts may carry the same email or number, and the
        first to be submitted keeps it. On the submit's own session, so that
        two submits of one value take turns."""
        message = await contact_uniqueness.taken(record, session)
        if message:
            validation_error("Cannot submit for approval. " + message)

    @staticmethod
    async def _check_reporting_line_at_submit(sections, parent: dict, session=None) -> None:
        """The person reported to holds a higher designation and works in the
        same place at their own level (reporting_line.py), asked again when
        the form is sent for approval: that person's record may have changed
        since the section was saved. With a reason for another place (it is
        saved from the form only) the place is not asked. A form without the
        rule (Staff) reads nothing."""
        named = [(section_name_of(s), getattr(s, "section_ui_schema", None), bool(getattr(s, "is_list", False))) for s in sections]
        rule = reporting_line.find_rule(named)
        if not rule:
            return
        reports_to = str(parent.get("reports_to") or "").strip()
        if not reports_to or not str(parent.get(reporting_line.position_field(rule)) or "").strip():
            return
        person = await reporting_line.candidate(reports_to, session)
        if person is None:
            return  # the save refused it; the register lost it since: approval decides
        message = reporting_line.problem(parent, person, rule, location_depth.find_rule(named),
                                       may_give_reason=not came_from_another_system(parent))
        if message:
            validation_error("Cannot submit for approval. " + message)

    @staticmethod
    def _check_spouse_at_submit(sections, payloads: dict, parent: dict) -> None:
        """A Spouse among the family members only while the DA is Married
        (DA-602), asked again when the form is sent for approval: the list and
        the marital status are saved in different sections."""
        for section in sections:
            rule = _list_rule(section)
            if not rule:
                continue
            payload = payloads.get(section.section_id)
            relationships = [r.get("relationship") for r in (payload.records if payload else []) if isinstance(r, dict)]
            message = relationship_problem([], relationships, parent.get("marital_status"), rule)
            if message:
                validation_error("Cannot submit for approval. " + message)

    async def finalize_submission_with_session(
        self, submission_id, session, finalized_by=None, bearer_token=None, requester_sub=None,
    ):
        submission = await self._get_submission_or_error(submission_id, session)
        sections = await self._get_form_sections(submission.form_id, session)
        payloads = {p.section_id: p for p in await self._build_section_payloads(submission, session)}
        found: dict[str, list[str]] = {}
        # The DA record as the sections of the submission hold it: what a list
        # section's need for a row, and "came from a file or DA Services", are
        # decided by.
        parent: dict = {}
        for section in sections:
            if getattr(section, "is_list", False):
                continue
            payload = payloads.get(section.section_id)
            for record in (payload.records if payload else [])[:1]:
                if isinstance(record, dict):
                    parent.update({k: v for k, v in record.items() if v is not None or k not in parent})
        for section in sections:
            schema = section.section_ui_schema
            if not has_requirements(schema):
                continue
            payload = payloads.get(section.section_id)
            records = [r for r in (payload.records if payload else []) if isinstance(r, dict)]
            name = section_name_of(section)
            if getattr(section, "is_list", False):
                # A list section that needs a row for this record must hold one;
                # each row carries its own required fields. A list that may stay
                # empty is skipped.
                if not records and list_requires_row(schema, parent):
                    _add(found, name, [EMPTY_LIST])
                for record in records:
                    _add(found, name, row_problems(schema, record, absent_is_missing=True))
                continue
            for record in [records[0] if records else {}]:
                # The whole record: a condition may read another section's field.
                _add(found, name, problems(schema, {**parent, **record}, absent_is_missing=True))
        if found:
            validation_error("Cannot submit for approval. " + _sentence(found))
        await self._check_reporting_line_at_submit(sections, parent, session)
        self._check_spouse_at_submit(sections, payloads, parent)
        await self._check_contacts_at_submit(parent, session)
        return await super().finalize_submission_with_session(
            submission_id, session, finalized_by, bearer_token=bearer_token, requester_sub=requester_sub,
        )
