import json
import logging
from datetime import date

from openg2p_registry_core.services import G2PRegisterDomainService
from sqlalchemy import text

from .change_target import change_target
from .choice_check import move_renamed_codes_when_applied, validate_choices
from .domain_validation_utils import BIRTH_AND_JOINING_FIELDS, as_int, joined_before_birth, parse_date, validation_error
from .ethiopian_calendar import gregorian_to_ethiopic
from ... import contact_uniqueness
from .fayda_uniqueness import duplicate_message, find_fayda_owner
from . import location_depth, position_rights, record_status, reporting_line, salutation_gender
from .required_fields import (
    DA_REGISTER_ID,
    _same,
    came_from_another_system,
    describe,
    hidden_fields,
    is_blank,
    load_sections,
    problems,
)
from ...geo_codes import GEO_NAME_KEYS, geo_codes
from .validation_rules import (
    EMAIL_PATTERN,
    FAYDA_FAN_PATTERN,
    NAME_FIELD_LABELS,
    NAME_FIELDS,
    NAME_MAX_LENGTH,
    NAME_PATTERN,
    PHONE_FIELD_LABELS,
    PHONE_PATTERN,
    is_interactive,
    matches,
)

_logger = logging.getLogger("g2p-register-domain-service")

# The earliest year of birth the form accepts, in the Ethiopian calendar. The
# date of birth widget states the same limit as its minDate, 1 Meskerem 1920
# (12 September 1927).
MIN_BIRTH_YEAR_EC = 1920

# The same limit as the Home address box on the form (96_home_address.sql).
HOME_ADDRESS_MAX = 200


class G2PRegisterDomainServiceDA(G2PRegisterDomainService):
    """Domain rules for the DA register.

    Looked up by the platform through G2PRegisterDomainFactory as
    G2PRegisterDomainService<register mnemonic>, so the register mnemonic
    must be "DA".
    """

    async def validate_domain_attributes(self, records: list[dict]):
        sections = await load_sections(DA_REGISTER_ID) if records else []
        for record in records:
            # A change request on the record header: the status and its reason,
            # with rules of their own and none of the person's fields (record_status.py).
            if change_target.get() and record_status.is_status_change(record):
                await record_status.check(record, change_target.get())
                continue
            self._normalise_source(record)
            self._validate_names(record)
            self._validate_fayda_fan(record)
            self._validate_phones(record)
            self._validate_email(record)
            self._validate_home_address(record)
            self._derive_birth_ec(record)
            self._validate_birth_ec(record)
            self._validate_joined_date(record)
            self._validate_passout_year(record)
            context = await self._condition_context(record, sections)
            await self._validate_joined_after_birth(record)
            self._clear_hidden_fields(record, sections, context)
            self._fit_location(record, sections, context)
            await position_rights.check(record, sections)
            self._validate_required(record, sections, context)
            await self._validate_reports_to(record)
            self._validate_reports_to_reason(record)
            await self._validate_reporting_line(record, sections)
            await validate_choices(record, sections)
            await self._validate_salutation_and_gender(record, sections)
            await self._validate_marital_status_with_spouse(record, sections)
            await self._check_fayda_unique(record)
            await self._check_contacts_unique(record)
            await self._sync_flattened_geo_names(record)

    # ------------------------------------------------------------ validation --
    @staticmethod
    def _normalise_source(record: dict) -> None:
        """Drop a blank source so an insert takes the column default
        (WEB_INTAKE) and an update leaves the stored value alone."""
        if "source" in record and not str(record.get("source") or "").strip():
            record.pop("source")

    @staticmethod
    def _validate_names(record: dict) -> None:
        for field in NAME_FIELDS:
            # An absent key is a partial update of other fields, not a blank.
            if field not in record:
                continue
            value = record.get(field)
            text = "" if value is None else str(value).strip()
            if not text:
                continue
            label = NAME_FIELD_LABELS.get(field, field)
            if len(text) > NAME_MAX_LENGTH:
                validation_error(f"{label}: use {NAME_MAX_LENGTH} characters or fewer (this one has {len(text)}).")
            if not matches(NAME_PATTERN, text):
                validation_error(
                    f"{label}: use letters (Latin or Ethiopic), "
                    "spaces, hyphens and apostrophes only."
                )
            record[field] = text

    @staticmethod
    def _validate_fayda_fan(record: dict) -> None:
        if "foundational_id" not in record:
            return
        value = record.get("foundational_id")
        text = "" if value is None else str(value).strip().replace(" ", "").replace("-", "")
        if not text:
            record["foundational_id"] = None
            return
        if not matches(FAYDA_FAN_PATTERN, text):
            validation_error("Fayda ID (FAN): enter exactly 16 digits.")
        record["foundational_id"] = text

    @staticmethod
    def _validate_phones(record: dict) -> None:
        for field, label in PHONE_FIELD_LABELS.items():
            if field not in record:
                continue
            value = record.get(field)
            text = "" if value is None else str(value).strip().replace(" ", "").replace("-", "")
            if not text:
                record[field] = None
                continue
            if not matches(PHONE_PATTERN, text):
                validation_error(f"{label}: enter an Ethiopian phone number, for example 0911234567.")
            record[field] = text

    @staticmethod
    def _validate_home_address(record: dict) -> None:
        """Where the DA lives: optional, one line, up to HOME_ADDRESS_MAX
        characters. The form's text box states the same limit. A line break is
        refused, not removed: a change request stores what was sent, so a
        value tidied here would still reach the register as it came."""
        if "address_line_1" not in record:
            return
        value = record.get("address_line_1")
        text = "" if value is None else str(value).strip()
        if not text:
            record["address_line_1"] = None
            return
        if "\n" in text or "\r" in text:
            validation_error("Home address: write it on one line, without line breaks.")
        if len(text) > HOME_ADDRESS_MAX:
            validation_error(f"Home address: use {HOME_ADDRESS_MAX} characters or fewer (this one has {len(text)}).")
        record["address_line_1"] = text

    @staticmethod
    def _validate_email(record: dict) -> None:
        if "email" not in record:
            return
        value = record.get("email")
        text = "" if value is None else str(value).strip()
        if not text:
            record["email"] = None
            return
        if not matches(EMAIL_PATTERN, text):
            validation_error("Email: enter a valid email address, for example name@example.org.")
        record["email"] = text.lower()

    @staticmethod
    def _derive_birth_ec(record: dict) -> None:
        """The form takes one date of birth on the Ethiopian calendar picker;
        the stored value is the Gregorian birth_date. The month and year of
        birth in the Ethiopian calendar follow from it, so the DCI output,
        reports and month-and-year imports read the same two columns."""
        if "birth_date" not in record:
            return
        raw = record.get("birth_date")
        if raw in (None, ""):
            record["birth_date"] = None
            return
        born = parse_date(raw)
        if born is None:
            validation_error("Date of birth: enter a valid date.")
        if born > date.today():
            validation_error("Date of birth: the date is in the future. Enter a date that has passed.")
        year, month, _ = gregorian_to_ethiopic(born)
        if year < MIN_BIRTH_YEAR_EC:
            validation_error(
                f"Date of birth: enter a date in {MIN_BIRTH_YEAR_EC} of the Ethiopian calendar or later."
            )
        record["birth_date"] = born.isoformat()
        record["birth_month_ec"] = month
        record["birth_year_ec"] = year

    @staticmethod
    def _validate_birth_ec(record: dict) -> None:
        """Month / Year of Birth in the Ethiopian calendar: a real month, a
        4-digit year of 1920 or later (the limit the form states), not in the future. No
        minimum age: the FSD sets none (decision of 28 Oct 2026). The birth
        comes before the joining date (_validate_joined_after_birth)."""
        if "birth_month_ec" not in record and "birth_year_ec" not in record:
            return
        month = as_int(record.get("birth_month_ec")) if "birth_month_ec" in record else None
        year = as_int(record.get("birth_year_ec")) if "birth_year_ec" in record else None
        if "birth_month_ec" in record:
            if record.get("birth_month_ec") not in (None, "") and month is None:
                validation_error("Month of birth (Ethiopian calendar): enter a number from 1 to 13.")
            if month is not None and not 1 <= month <= 13:
                validation_error("Month of birth (Ethiopian calendar): enter a number from 1 to 13.")
            record["birth_month_ec"] = month
        if "birth_year_ec" in record:
            if record.get("birth_year_ec") not in (None, "") and year is None:
                validation_error("Year of birth (Ethiopian calendar): enter a 4-digit year.")
            record["birth_year_ec"] = year
        if year is None:
            return
        today_y, today_m, _ = gregorian_to_ethiopic(date.today())
        if year < MIN_BIRTH_YEAR_EC:
            validation_error(f"Year of birth (Ethiopian calendar): enter {MIN_BIRTH_YEAR_EC} or later.")
        # Months on the 13-month Ethiopian year; an unknown month counts as the
        # first one so a current-year birth is not refused as "future".
        if (today_y * 13 + today_m) - (year * 13 + (month or 1)) < 0:
            validation_error("Month and year of birth (Ethiopian calendar): the date is in the future. Enter a date that has passed.")

    @staticmethod
    def _validate_joined_date(record: dict) -> None:
        joined = parse_date(record.get("joined_date"))
        if joined is not None and joined > date.today():
            validation_error("Joining date: the date is in the future. Enter today or an earlier date.")

    @staticmethod
    async def _validate_joined_after_birth(record: dict) -> None:
        """The joining date comes after the birth. A section save or a change
        request carries only one of them (date of birth in the personal
        details, joining date in Position and reporting); the other is read
        from the stored record. Kept apart from the condition context, which
        the required and hidden field checks read."""
        if not any(field in record for field in BIRTH_AND_JOINING_FIELDS):
            return
        missing = [field for field in BIRTH_AND_JOINING_FIELDS if field not in record]
        if "birth_date" in missing and ("birth_month_ec" in record or "birth_year_ec" in record):
            # The birth sent as month and year replaces a stored full date: compare with what was sent.
            missing.remove("birth_date")
        stored = await G2PRegisterDomainServiceDA._stored_values(record, missing) if missing else {}
        message = joined_before_birth({**stored, **record})
        if message:
            validation_error(message)

    @staticmethod
    async def _validate_salutation_and_gender(record: dict, sections: list) -> None:
        """The salutation goes with the gender (salutation_gender.py). A save or
        change request may carry one of them; the other is read from the
        stored record."""
        await salutation_gender.check(
            record, sections, lambda fields: G2PRegisterDomainServiceDA._stored_values(record, fields))

    @staticmethod
    async def _validate_marital_status_with_spouse(record: dict, sections: list) -> None:
        """A DA with a Spouse among the family members / dependents stays
        Married (DA-602; oan-marital-status-for in 90_dependents.sql). Checked
        here for a change request, against the DA's saved rows; a form save
        and submit are checked by the intake guard (required_fields_mixin.py),
        which knows the submission. A status that does not change is not
        refused, so a DA saved before the rule is not locked."""
        target = change_target.get()
        if not target or "marital_status" not in record:
            return
        from . import g2p_register_domain_service_dependent as dependents

        rule = dependents.marital_rule(sections)
        if not rule:
            return
        stored = await G2PRegisterDomainServiceDA._stored_values(record, ["marital_status"])
        if stored and _same(record.get("marital_status"), stored.get("marital_status")):
            return
        rows = await dependents._stored_relationships(target)
        message = dependents.marital_status_problem(record.get("marital_status"), list(rows.values()), rule)
        if message:
            validation_error(message)

    @staticmethod
    def _validate_passout_year(record: dict) -> None:
        from .g2p_register_domain_service_qualification import check_passout_year

        check_passout_year(record)

    @staticmethod
    def _clear_hidden_fields(record: dict, sections: list, context: dict | None = None) -> None:
        """A field the form hides for this record keeps no value: the
        specialisation of someone who is not a development agent, the person
        an administrator reports to, the Work location of an administrator or
        a communication officer. The form can still send what was typed
        before the position was changed. `context` gives the stored values the
        conditions read and the record does not carry (the position, on a save
        of the Work location alone)."""
        seen = {**{k: v for k, v in (context or {}).items() if k not in record and not is_blank(v)}, **record}
        for _name, schema, is_list in sections:
            if is_list:
                continue
            for field in hidden_fields(schema, seen):
                if field in record and not is_blank(record.get(field)):
                    record[field] = None

    @staticmethod
    def _fit_location(record: dict, sections: list, context: dict | None = None) -> None:
        """The Work location goes down to the position's level and no further
        (location_depth.py): a Kebele chosen for a supervisor is left out and
        the Woreda kept; a location that stops above the position's level is
        refused with the level to choose."""
        rule = location_depth.find_rule(sections)
        if not rule:
            return
        problem = location_depth.fit_record(record, rule, context)
        if problem:
            validation_error(problem)

    @staticmethod
    async def _validate_reports_to(record: dict) -> None:
        """"Reports to" is the DA-ID of a person in the register: an active
        record, and not the person's own. The ID must be written as the
        register has it: a change request stores what was sent, so an ID tidied
        here (case, spaces) would still reach the register as it came."""
        if "reports_to" not in record:
            return
        value = "" if record.get("reports_to") is None else str(record.get("reports_to"))
        if not value.strip():
            record["reports_to"] = None
            return
        from openg2p_fastapi_common.context import dbengine

        async with dbengine.get().connect() as conn:
            row = (
                await conn.execute(
                    text(
                        'SELECT "internal_record_id", "record_status" FROM "public"."g2p_register_das" '
                        'WHERE "functional_record_id" = :id ORDER BY ("record_status" = \'ACTIVE\') DESC LIMIT 1'
                    ),
                    {"id": value},
                )
            ).first()
        if row is None:
            validation_error(
                f"Reports to: no one in the register has the ID {value}. Choose the person from the list."
            )
        if str(row[1]) != "ACTIVE":
            validation_error(f"Reports to: {value} is no longer active in the register. Choose another person.")
        if str(row[0]) == str(record.get("internal_record_id") or ""):
            validation_error("Reports to: a person cannot report to themselves. Choose another person.")

    @staticmethod
    def _validate_reports_to_reason(record: dict) -> None:
        """The reason the person reported to is in another place
        (reporting_line.py): at most 200 characters once trimmed; blank is
        none. It comes from the form only: a record from a file or DA Services
        does not keep one, and without a person reported to there is none. A
        reason given for a person of this place is dropped
        (_reporting_line_message). A change request stores what was sent, so
        the same is done again when it is applied (pre_approve)."""
        field = reporting_line.REASON
        if field not in record:
            return
        given = reporting_line.reason_of(record)
        if not given or came_from_another_system(record) or ("reports_to" in record and is_blank(record.get("reports_to"))):
            record[field] = None
            return
        if len(given) > reporting_line.REASON_MAX:
            validation_error(
                "Reports to, reason for another place: too long. "
                f"Enter {reporting_line.REASON_MAX} characters or fewer."
            )
        record[field] = given

    @staticmethod
    async def _validate_reporting_line(record: dict, sections: list) -> None:
        """The person reported to holds a higher designation and works in the
        same place at their own level (reporting_line.py); with a reason for
        another place, only the designation is checked. Checked when the
        record brings a new or changed person reported to, reason, designation
        or place; a change request carries only what changed, so the rest is
        read from the stored record. A stored reason counts only for the person
        it was given for: a new person reported to without a reason of its own
        is checked for the place. A record from a file or DA Services is
        checked without a reason of its own; the stored one counts while the
        person reported to stays. A link that broke the rule before is not
        locked: a save that changes none of these is not checked."""
        rule = reporting_line.find_rule(sections)
        if not rule:
            return
        fields = G2PRegisterDomainServiceDA._reporting_line_fields(rule)
        if not any(field in record for field in fields):
            return
        stored = await G2PRegisterDomainServiceDA._stored_values(record, fields)
        message = await G2PRegisterDomainServiceDA._reporting_line_message(
            record, stored, rule, location_depth.find_rule(sections))
        if message:
            validation_error(message)

    @staticmethod
    def _reporting_line_fields(rule: dict) -> list[str]:
        return ["reports_to", reporting_line.REASON, reporting_line.position_field(rule), "geo_code_hierarchy_json"]

    @staticmethod
    async def _reporting_line_message(
        record: dict, stored: dict, rule: dict, depth_rule: dict | None, session=None,
    ) -> str | None:
        """Why the record, over its stored values, breaks the reporting line,
        or None. Shared by a save (_validate_reporting_line) and the approval
        of a change request (pre_approve). Leaves the reason in the record as
        it should be stored: none from a file or DA Services (the stored one
        stays while the person does), none for a new person without a reason
        of its own, none without a person reported to, and none for a person
        who fits the place without one (else it would later spare a move the
        place check)."""
        position = reporting_line.position_field(rule)
        reason = reporting_line.REASON
        new_person = "reports_to" in record and not _same(record.get("reports_to"), stored.get("reports_to"))
        from_form = not came_from_another_system(record)
        if not from_form:
            record.pop(reason, None)
        elif reason in record:
            record[reason] = reporting_line.reason_of(record) or None
        if new_person and reason not in record:
            # The stored reason was for the person before: it goes with them, or
            # it would later spare the new person the place check.
            record[reason] = None
        view = {**{k: v for k, v in stored.items() if k not in record and not is_blank(v)}, **record}
        if is_blank(view.get("reports_to")):
            if reason in record:
                record[reason] = None
            return None
        if is_blank(view.get(position)):
            return None
        person = await reporting_line.candidate(str(view["reports_to"]), session)
        if person is None:
            return None  # refused by _validate_reports_to when it was sent
        if view.get(reason) and reporting_line.problem({**view, reason: None}, person, rule, depth_rule) is None:
            # Sent or stored: a person who now fits the place needs no reason
            # (the form clears it too), or a later move would skip the check.
            record[reason] = view[reason] = None
        if stored:
            level = reporting_line.level_of(depth_rule, person.get("position"), rule)
            changed = (
                new_person
                or (reason in record and not _same(reporting_line.reason_of(record), reporting_line.reason_of(stored)))
                or (position in record and not _same(record.get(position), stored.get(position)))
                or reporting_line.location_changed(
                    record, stored, level, reporting_line.level_of(depth_rule, view.get(position)))
            )
            if not changed:
                return None
        return reporting_line.problem(view, person, rule, depth_rule, may_give_reason=from_form)

    @staticmethod
    async def _condition_context(record: dict, sections: list) -> dict:
        """The stored values of the fields the sections' conditions read and the
        record does not carry: a change of the Work location alone does not
        carry the position its rule depends on. Read from the register record
        a change request is for, else from the record (register, then intake)
        with the record's id. Empty when there is nothing to read."""
        from .required_fields import condition_fields

        wanted = sorted({
            field for _name, schema, is_list in sections if not is_list
            for field in condition_fields(schema)
            if field not in record and field.replace("_", "").isalnum()
        })
        return await G2PRegisterDomainServiceDA._stored_values(record, wanted)

    @staticmethod
    async def _stored_values(record: dict, wanted: list[str]) -> dict:
        """The stored values of these fields: from the register record a change
        request is for, else from the record (register, then intake) with the
        record's id. Empty when there is nothing to read."""
        if not wanted:
            return {}
        from .position_rights import _change_target

        target = _change_target.get() or str(record.get("internal_record_id") or "")
        if not target:
            return {}
        from openg2p_fastapi_common.context import dbengine

        columns = ", ".join(f'"{field}"' for field in wanted)
        async with dbengine.get().connect() as conn:
            for table, order in (("g2p_register_das", ""), ("g2p_intake_form_das", ' ORDER BY "created_at" DESC')):
                row = (
                    await conn.execute(
                        text(f'SELECT {columns} FROM "public"."{table}" WHERE "internal_record_id" = :id{order} LIMIT 1'),
                        {"id": target},
                    )
                ).mappings().first()
                if row:
                    return dict(row)
        return {}

    @staticmethod
    def _validate_required(record: dict, sections: list, context: dict | None = None) -> None:
        """Required fields (widget-required in the register metadata, with its
        show / hide / require conditions), checked only when a person fills in
        the form. Only keys present in the record are checked here: the intake
        form saves one section at a time, and a change request carries only
        what changed. Absent keys are the intake guard's job
        (required_fields_mixin.py) on save and finalize; imports and partner
        pushes are checked whole by their enrichers."""
        if not is_interactive(record):
            return
        found = []
        for name, schema, is_list in sections:
            if is_list:
                continue  # rows of a child register, checked by that register's service
            # Stored values only feed the conditions; an empty one says nothing
            # and must not read as a field the record blanked.
            seen = {**{k: v for k, v in (context or {}).items() if k not in record and not is_blank(v)}, **record}
            phrases = problems(schema, seen, absent_is_missing=False)
            if phrases:
                found.append(describe(name, phrases))
        if found:
            validation_error("Required: " + "; ".join(found))

    # ------------------------------------------------------------------ geo --
    @staticmethod
    async def _check_fayda_unique(record: dict) -> None:
        """One DA per Fayda ID: refuse a Fayda ID another DA or another live
        submission already holds (see fayda_uniqueness)."""
        fayda_id = record.get("foundational_id")
        if not fayda_id:
            return
        registered, other = await find_fayda_owner(fayda_id, str(record.get("internal_record_id") or ""))
        message = duplicate_message(fayda_id, registered, other)
        if message:
            validation_error(message)

    @staticmethod
    async def _check_contacts_unique(record: dict) -> None:
        """One email and one phone number per person: refuse a value that an
        active record or a live submission of the DA or the Staff register
        already holds (see contact_uniqueness)."""
        # The record a change request is for, when the row does not name it:
        # a section is sent whole, so a row carries the record's own number.
        own = change_target.get() or str(record.get("internal_record_id") or "")
        message = await contact_uniqueness.taken({**record, "internal_record_id": own})
        if message:
            validation_error(message)

    async def _sync_flattened_geo_names(self, record: dict) -> None:
        """Flatten geo_code_hierarchy_json into region/zone/woreda/kebele_name
        so the list view and filters can use plain columns."""
        if "geo_lowest_level_value_id" not in record:
            return
        level_value_id = record.get("geo_lowest_level_value_id")
        levels = {"region": None, "zone": None, "woreda": None, "kebele": None}
        level_aliases = {
            "region": "region", "zone": "zone", "district": "zone",
            "woreda": "woreda", "ward": "woreda", "kebele": "kebele", "village": "kebele",
        }
        if level_value_id:
            from openg2p_registry_core.services import G2PGeoHierarchyService

            try:
                service = G2PGeoHierarchyService.get_component() or G2PGeoHierarchyService()
                hierarchy = await service.get_geo_hierarchy(level_value_id)
            except Exception as error:  # noqa: BLE001
                _logger.warning(f"Geo lookup for {level_value_id} failed, keeping stored names: {error}")
                if record.get("geo_code_hierarchy_json"):
                    record.update(geo_codes(record["geo_code_hierarchy_json"]))
                return
            if not (hierarchy or {}).get("hierarchy"):
                # Lookup failed (e.g. master data not reachable from this
                # worker): keep whatever names the record already carries, and
                # take the codes from the chain the record was saved with.
                if record.get("geo_code_hierarchy_json"):
                    record.update(geo_codes(record["geo_code_hierarchy_json"]))
                return
            for entry in hierarchy["hierarchy"]:
                mnemonic = (entry.get("level_mnemonic") or "").strip().lower()
                target = level_aliases.get(mnemonic)
                if target:
                    levels[target] = self._geo_display_name(entry)
        record["region_name"] = levels["region"]
        record["zone_name"] = levels["zone"]
        record["woreda_name"] = levels["woreda"]
        record["kebele_name"] = levels["kebele"]
        record.update(geo_codes(hierarchy if level_value_id else None))

    # ------------------------------------------------ location after a change --
    FLAT_GEO_COLUMNS = (
        "region_name", "zone_name", "woreda_name", "kebele_name",
        "region_code", "zone_code", "woreda_code", "kebele_code",
    )

    async def pre_approve(self, change_request, session):
        """One email and one phone number per person (contact_uniqueness),
        asked again when the change is applied: the value was free when the
        change request was made, and someone may have taken it while the
        request waited for its approvers. The same for the reporting line
        (reporting_line.py): the person reported to may have been moved or
        given another designation meanwhile."""
        await super().pre_approve(change_request, session)
        await record_status.check_when_applied(change_request, session)
        # A renamed Master Data code (GENDER MALE -> Male) is applied as the list has it (choice_check.py).
        await move_renamed_codes_when_applied(change_request, session, lambda: load_sections(DA_REGISTER_ID))
        message = await contact_uniqueness.taken_by_change_request(change_request, session)
        if message:
            validation_error("Cannot apply this change. " + message)
        await self._check_reporting_line_when_applied(change_request, session)

    @staticmethod
    async def _check_reporting_line_when_applied(change_request, session) -> None:
        """The reporting line, asked again on the approval's session, over the
        record as the register holds it now (_reporting_line_message). A change
        request is applied as it was sent, not as it was checked, so its reason
        is also set here as it should be stored: trimmed, and none from a file
        or DA Services, for a new person without a reason of its own, without a
        person reported to, or for a person who fits the place."""
        from openg2p_registry_core.models import G2PRegisterChangeRequestPayload
        from sqlalchemy.orm.attributes import flag_modified

        payload = await session.get(G2PRegisterChangeRequestPayload, change_request.change_request_id)
        # Rows that may touch the line; the position field is the rule's, read below.
        touching = {"reports_to", reporting_line.REASON, "position", "geo_code_hierarchy_json"}
        rows = [r for r in ((payload.change_payload if payload else None) or [])
                if isinstance(r, dict) and r.get("edit_action") not in ("DELETE", "NO_CHANGE") and touching & r.keys()]
        if not rows:
            return
        sections = await load_sections(DA_REGISTER_ID)
        rule = reporting_line.find_rule(sections)
        if not rule:
            return
        fields = G2PRegisterDomainServiceDA._reporting_line_fields(rule)
        rows = [r for r in rows if any(field in r for field in fields)]
        if not rows:
            return
        columns = ", ".join(f'"{field}"' for field in fields)
        stored = (
            await session.execute(
                text(f'SELECT {columns} FROM "public"."g2p_register_das" WHERE "internal_record_id" = :id'),
                {"id": change_request.internal_record_id},
            )
        ).mappings().first()
        stored = dict(stored) if stored else {}
        depth_rule = location_depth.find_rule(sections)
        before = json.dumps(payload.change_payload, sort_keys=True, default=str)
        for row in rows:
            message = await G2PRegisterDomainServiceDA._reporting_line_message(row, stored, rule, depth_rule, session)
            if message:
                validation_error("Cannot apply this change. " + message)
        if json.dumps(payload.change_payload, sort_keys=True, default=str) != before:
            flag_modified(payload, "change_payload")

    async def post_approve(self, change_request, session):
        """A change request stores only what the form sent: the Kebele id and
        its chain. The names and codes kept next to them (the Woreda and Kebele
        on the list, the codes DA Services scopes and filters by) are derived
        when a record is saved through the form, and a change request applies
        its payload as it is, so after a location change they still described
        the old place. Derive them again from the record once the change is in
        the register."""
        await super().post_approve(change_request, session)
        # A change of position can leave the Work location hidden (emptied) or
        # deeper than the new position's level (cut back): both before the names
        # and codes next to the location are derived again.
        await self._clear_hidden_after_change(change_request.internal_record_id, session)
        await self._fit_location_after_change(change_request.internal_record_id, session)
        await self._refresh_flattened_geo(change_request.internal_record_id, session)

    async def _fit_location_after_change(self, internal_record_id: str, session) -> None:
        """A change request applies its payload as it is: a development agent
        made a supervisor keeps the Kebele they had. Cut the location back to
        the new position's level (see _fit_location). A location above the
        position's level is left for the next edit to complete."""
        rule = location_depth.find_rule(await load_sections(DA_REGISTER_ID))
        if not rule:
            return
        row = (
            await session.execute(
                text(
                    'SELECT "position", "geo_lowest_level_value_id", "geo_code_hierarchy_json" '
                    'FROM "public"."g2p_register_das" WHERE "internal_record_id" = :id'
                ),
                {"id": internal_record_id},
            )
        ).mappings().first()
        if not row or not row["geo_lowest_level_value_id"]:
            return
        record = dict(row)
        before = record["geo_lowest_level_value_id"]
        if location_depth.fit_record(record, rule) or record["geo_lowest_level_value_id"] == before:
            return
        chain = record["geo_code_hierarchy_json"]
        await session.execute(
            text(
                'UPDATE "public"."g2p_register_das" SET "geo_lowest_level_value_id" = :lowest, '
                '"geo_code_hierarchy_json" = CAST(:chain AS jsonb) WHERE "internal_record_id" = :id'
            ),
            {"lowest": record["geo_lowest_level_value_id"],
             "chain": None if chain is None else json.dumps(chain), "id": internal_record_id},
        )

    async def _clear_hidden_after_change(self, internal_record_id: str, session) -> None:
        """A change request applies its payload as it is, so a field the form
        hides for the record's new position (see _clear_hidden_fields) is
        emptied once the change is in the register."""
        row = (
            await session.execute(
                text('SELECT * FROM "public"."g2p_register_das" WHERE "internal_record_id" = :id'),
                {"id": internal_record_id},
            )
        ).mappings().first()
        if not row:
            return
        record = dict(row)
        stale = [
            field
            for _name, schema, is_list in await load_sections(DA_REGISTER_ID)
            if not is_list
            for field in hidden_fields(schema, record)
            if field in record and not is_blank(record[field]) and field.replace("_", "").isalnum()
        ]
        if not stale:
            return
        assignments = ", ".join(f'"{field}" = NULL' for field in dict.fromkeys(stale))
        await session.execute(
            text(f'UPDATE "public"."g2p_register_das" SET {assignments} WHERE "internal_record_id" = :id'),
            {"id": internal_record_id},
        )

    async def _refresh_flattened_geo(self, internal_record_id: str, session) -> None:
        columns = ", ".join(f'"{name}"' for name in self.FLAT_GEO_COLUMNS)
        row = (
            await session.execute(
                text(
                    f'SELECT "geo_lowest_level_value_id", "geo_code_hierarchy_json", {columns} '
                    'FROM "public"."g2p_register_das" WHERE "internal_record_id" = :id'
                ),
                {"id": internal_record_id},
            )
        ).mappings().first()
        if not row:
            return
        if not row["geo_lowest_level_value_id"]:
            # No Work location (emptied for a position that has none): no names
            # or codes of a place either.
            stale = [name for name in self.FLAT_GEO_COLUMNS if row[name] is not None]
            if stale:
                await session.execute(
                    text(
                        'UPDATE "public"."g2p_register_das" SET '
                        + ", ".join(f'"{name}" = NULL' for name in stale)
                        + ' WHERE "internal_record_id" = :id'
                    ),
                    {"id": internal_record_id},
                )
            return
        record = {
            "geo_lowest_level_value_id": row["geo_lowest_level_value_id"],
            "geo_code_hierarchy_json": row["geo_code_hierarchy_json"],
        }
        await self._sync_flattened_geo_names(record)
        # Master Data not reachable: the names of the chain the record carries.
        for name, value in self._names_of_chain(row["geo_code_hierarchy_json"]).items():
            record.setdefault(name, value)
        changed = {
            name: record.get(name) for name in self.FLAT_GEO_COLUMNS
            if name in record and record.get(name) != row[name]
        }
        if not changed:
            return
        assignments = ", ".join(f'"{name}" = :{name}' for name in changed)
        await session.execute(
            text(f'UPDATE "public"."g2p_register_das" SET {assignments} WHERE "internal_record_id" = :id'),
            {**changed, "id": internal_record_id},
        )

    @classmethod
    def _names_of_chain(cls, chain) -> dict:
        """{"region_name": ..} from a geo_code_hierarchy_json value (dict or JSON text)."""
        if isinstance(chain, str):
            try:
                chain = json.loads(chain)
            except ValueError:
                chain = None
        names = {}
        for entry in (chain.get("hierarchy") if isinstance(chain, dict) else None) or []:
            level = str((entry or {}).get("level_mnemonic") or (entry or {}).get("level") or "").strip().lower()
            if level in ("region", "zone", "woreda", "kebele"):
                names[f"{level}_name"] = cls._geo_display_name(entry)
        return names

    @staticmethod
    def _geo_display_name(entry: dict) -> str | None:
        """The place's name as Master Data spells it. The record page shows that
        spelling, so the list must too: title-casing it made "Bure (OR)" read
        "Bure (Or)" on the list and "Dubti town" read "Dubti Town"."""
        for key in GEO_NAME_KEYS:
            value = str(entry.get(key) or "").strip()
            if value:
                return value
        return None

    # --------------------------------------------------- search / record name --
    def construct_search_text(self, payload: dict, extra: list[str] = None) -> str:
        keys = [
            "functional_record_id", "foundational_id",
            "first_name", "middle_name", "last_name",
            "mobile_number", "telegram_number", "alternate_number", "email",
            "education_level", "specialisation", "position",
            "region_name", "zone_name", "woreda_name", "kebele_name",
        ]
        parts = []
        if extra:
            parts.extend(str(v).strip() for v in extra if str(v).strip())
        parts.extend(
            str(payload.get(k) or "").strip() for k in keys if str(payload.get(k) or "").strip()
        )
        return " ".join(parts).strip()

    def construct_record_name(self, payload: dict, extra: list[str] = None) -> str:
        keys = ["first_name", "middle_name", "last_name"]
        parts = []
        if extra:
            parts.extend(str(v).strip() for v in extra if str(v).strip())
        parts.extend(
            str(payload.get(k) or "").strip() for k in keys if str(payload.get(k) or "").strip()
        )
        return " ".join(parts).strip()
