"""Education records and dependents: lists (child registers of DA).

Covers what the registry adds around the platform's list sections: the
required-field checks reading a list section's table and columns, the passout
year and certificate rules of a record, the import template giving a file row
its first record, and the statements that keep the DA record's one-value
fields and the records in step.
"""

import asyncio
import json
import pathlib
import re
import unittest
from unittest import mock
from datetime import date

import jinja2

from openg2p_registry_da_extension import qualification_sync
from openg2p_registry_da_extension.register_domain.services import (
    g2p_register_domain_service_qualification as q,
)
from openg2p_registry_da_extension.register_domain.services import required_fields as rf
from openg2p_registry_da_extension.register_domain.services.ethiopian_calendar import gregorian_to_ethiopic

SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "openg2p_registry_da_extension"
WIDGETS = pathlib.Path(__file__).resolve().parents[2] / "ui" / "staff-ui" / "overrides" / "src" / "oan" / "widgets"


def table(required, columns):
    return {"panels": [{"widgets": [{
        "widget": "dialog-table", "widget-label": "Education & Professional",
        "widget-data-path": "reg.records", "widget-required": required,
        "widget-data-columns": [
            {"column-key": key, "widget-label": label, "widget-data-path": key, "widget-required": needed}
            for key, label, needed in columns
        ],
    }]}]}


EDUCATION = table(True, [("education_level", "Education Level", True), ("passout_year", "Passout Year", True),
                         ("joined_date", "Joining Date", False)])
DEPENDENTS = table(False, [("member_name", "Family Member Name", True), ("relationship", "Relationship", True)])


class ListSectionRequirementTests(unittest.TestCase):
    def test_a_required_table_needs_a_row_and_an_optional_one_does_not(self):
        self.assertTrue(rf.list_requires_row(EDUCATION))
        self.assertFalse(rf.list_requires_row(DEPENDENTS))

    def test_a_new_row_must_fill_its_required_columns(self):
        self.assertEqual(rf.row_problems(EDUCATION, {"education_level": "DEGREE"}, absent_is_missing=True),
                         ["fill in Passout Year"])
        self.assertEqual(rf.row_problems(EDUCATION, {"education_level": "DEGREE", "passout_year": 2010},
                                         absent_is_missing=True), [])

    def test_an_update_is_refused_only_for_a_column_it_blanks(self):
        self.assertEqual(rf.row_problems(EDUCATION, {"joined_date": "2015-01-10"}, absent_is_missing=False), [])
        self.assertEqual(rf.row_problems(EDUCATION, {"passout_year": ""}, absent_is_missing=False),
                         ["fill in Passout Year"])

    def test_a_file_row_is_asked_for_a_required_lists_columns_and_not_for_an_optional_lists(self):
        # A file row or a push carries one education in the record's own fields.
        sections = [("Education", EDUCATION, True), ("Family members / dependents", DEPENDENTS, True)]
        self.assertIsNone(rf.incomplete_reason({"education_level": "DEGREE", "passout_year": 2010}, sections))
        self.assertEqual(rf.incomplete_reason({"education_level": "DEGREE"}, sections),
                         "Required: Education: fill in Passout Year")


class RecordRuleTests(unittest.TestCase):
    def test_passout_year_is_an_ethiopian_year_not_in_the_future(self):
        this_year = gregorian_to_ethiopic(date.today())[0]
        record = {"passout_year": str(this_year)}
        q.check_passout_year(record)
        self.assertEqual(record["passout_year"], this_year)
        for bad in (this_year + 1, 1900, "twenty"):
            with self.assertRaises(Exception):
                q.check_passout_year({"passout_year": bad})
        q.check_passout_year({"passout_year": None})

    def test_a_new_record_needs_every_required_field(self):
        with self.assertRaises(Exception) as raised:
            q._check({"edit_action": "ADD", "education_level": "DEGREE"})
        self.assertIn("Passout year", str(getattr(raised.exception, "message", raised.exception)))

    def test_position_specialisation_and_joining_date_are_not_part_of_a_record(self):
        q._check({"edit_action": "ADD", "education_level": "DEGREE", "passout_year": 2010})
        self.assertEqual([field for field, _label in q.REQUIRED], ["education_level", "passout_year"])

    def test_no_certificates_is_stored_as_nothing(self):
        for empty in ([], None, ""):
            record = {"certificates": empty}
            asyncio.run(q._certificates(record, q.file_limits([])))
            self.assertIsNone(record["certificates"])

    def test_limits_come_from_the_file_column_of_the_section_metadata(self):
        schema = {"panels": [{"widgets": [{"widget": "dialog-table", "widget-data-columns": [
            {"column-key": "education_level"},
            {"column-key": "certificates",
             "oan-file-rules": {"accept": ".pdf,.jpg,.jpeg,.png,.webp", "maxSize": 2097152, "maxFiles": 3}}]}]}]}
        limits = q.file_limits([("Education & Professional", schema, True)])
        self.assertEqual(limits, {"extensions": {"pdf", "jpg", "jpeg", "png", "webp"}, "max_bytes": 2097152,
                                  "max_files": 3, "name_max": 100})
        # No metadata: the defaults, which say the same.
        self.assertEqual(q.file_limits([]), limits)
        schema["panels"][0]["widgets"][0]["widget-data-columns"][1]["oan-file-rules"]["nameMaxLength"] = 50
        self.assertEqual(q.file_limits([("Education & Professional", schema, True)])["name_max"], 50)

    def test_the_metadata_names_the_length_of_a_file_name_and_keeps_its_widget(self):
        sql = (SRC / "meta_data" / "zz-oan" / "80_qualification_list.sql").read_text()
        column = next(line for line in sql.splitlines() if "'column-key','certificates'" in line)
        self.assertIn("'widget','oan-file-list-cell'", column)
        self.assertIn("'nameMaxLength',100", sql)

    def test_a_file_of_another_type_or_too_large_is_refused(self):
        limits = q.file_limits([])
        q.check_file("degree.PDF", 2 * 1024 * 1024, limits)
        q.check_file("scan.webp", 10, limits)
        for name, size, part in (("notes.docx", 10, "cannot be attached"), ("noextension", 10, "cannot be attached"),
                                 ("big.pdf", 2 * 1024 * 1024 + 1, "larger than 2 MB")):
            with self.assertRaises(Exception) as raised:
                q.check_file(name, size, limits)
            self.assertIn(part, str(getattr(raised.exception, "message", raised.exception)))

    def test_an_inline_file_is_checked_before_it_is_stored(self):
        too_big = {"__type": "File", "name": "big.pdf", "data": "A" * (4 * (2 * 1024 * 1024 // 3) + 400),
                   "title": "Degree"}
        wrong = {"__type": "File", "name": "notes.txt", "data": "aGVsbG8=", "title": "Notes"}
        for item in (too_big, wrong):
            with mock.patch.object(q, "_store_file") as store:
                with self.assertRaises(Exception):
                    asyncio.run(q._certificates({"certificates": [item]}, q.file_limits([])))
                store.assert_not_called()

    def test_a_file_the_row_already_carries_is_kept_and_a_new_reference_is_checked(self):
        saved = [{"document_id": "1", "name": "1.pdf"}, {"document_id": "2", "name": "2.pdf", "title": "Diploma"}]
        checked = []

        async def attached(_record):
            return {"1"}

        async def check(document_id, _limits):
            checked.append(document_id)

        with mock.patch.object(q, "_attached_ids", attached), mock.patch.object(q, "_check_reference", check):
            record = {"internal_record_id": "row", "certificates": list(saved)}
            asyncio.run(q._certificates(record, q.file_limits([])))
            self.assertEqual(record["certificates"], saved)
            self.assertEqual(checked, ["2"])
            with self.assertRaises(Exception):
                more = saved + [{"document_id": "3", "name": "3.pdf", "title": "C"},
                                {"document_id": "4", "name": "4.pdf", "title": "D"}]
                asyncio.run(q._certificates({"internal_record_id": "row", "certificates": more}, q.file_limits([])))


def _message(exception) -> str:
    return str(getattr(exception, "message", exception))


class CertificateNameTests(unittest.TestCase):
    """Each certificate file has a name ("title"), required for a new file."""

    PDF = "JVBERi0xLjQK"  # "%PDF-1.4\n"

    def new_file(self, **extra):
        return {"__type": "File", "name": "degree.pdf", "type": "application/pdf", "size": 9, "data": self.PDF,
                **extra}

    def run_certificates(self, record, attached=(), stored=None):
        async def attached_ids(_record):
            return set(attached)

        async def check(_document_id, _limits):
            return None

        def store(item, _created_by):
            return dict(stored or {"document_id": "new-1", "name": item["name"]})

        with mock.patch.object(q, "_attached_ids", attached_ids), mock.patch.object(q, "_check_reference", check), \
                mock.patch.object(q, "_store_file", side_effect=store) as store_file:
            asyncio.run(q._certificates(record, q.file_limits([])))
        return store_file

    def test_a_new_file_without_a_name_is_refused_before_it_is_stored(self):
        for extra in ({}, {"title": ""}, {"title": "   "}, {"title": None}):
            with mock.patch.object(q, "_store_file") as store:
                with self.assertRaises(Exception) as raised:
                    asyncio.run(q._certificates({"certificates": [self.new_file(**extra)]}, q.file_limits([])))
                store.assert_not_called()
            self.assertIn("enter a name for degree.pdf", _message(raised.exception))

    def test_a_name_longer_than_the_limit_is_refused(self):
        with self.assertRaises(Exception) as raised:
            self.run_certificates({"certificates": [self.new_file(title="x" * 101)]})
        self.assertIn("longer than 100 characters", _message(raised.exception))
        record = {"certificates": [self.new_file(title="x" * 100)]}
        self.run_certificates(record)
        self.assertEqual(len(record["certificates"][0]["title"]), 100)

    def test_a_new_file_keeps_its_name_tidied(self):
        record = {"certificates": [self.new_file(title="  BSc   degree\tcertificate ")]}
        self.run_certificates(record)
        self.assertEqual(record["certificates"],
                         [{"document_id": "new-1", "name": "degree.pdf", "title": "BSc degree certificate"}])

    def test_the_same_file_under_two_names_keeps_both_names_and_not_in_the_cache(self):
        cached = {"document_id": "same", "name": "degree.pdf"}
        first = {"certificates": [self.new_file(title="Degree")]}
        second = {"certificates": [self.new_file(title="Degree copy")]}
        self.run_certificates(first, stored=cached)
        self.run_certificates(second, stored=cached)
        self.assertEqual(first["certificates"][0], {"document_id": "same", "name": "degree.pdf", "title": "Degree"})
        self.assertEqual(second["certificates"][0]["title"], "Degree copy")
        self.assertNotIn("title", cached)

    def test_names_need_not_differ(self):
        record = {"certificates": [self.new_file(title="Certificate"),
                                   self.new_file(name="other.pdf", title="Certificate")]}
        self.run_certificates(record)
        self.assertEqual([c["title"] for c in record["certificates"]], ["Certificate", "Certificate"])

    def test_a_stored_file_without_a_name_is_accepted(self):
        # Files attached before names were asked for must not block saving the record.
        saved = [{"document_id": "1", "name": "1.pdf"}, {"document_id": "2", "name": "2.pdf", "title": " Diploma "}]
        record = {"internal_record_id": "row", "certificates": [dict(item) for item in saved]}
        self.run_certificates(record, attached={"1", "2"})
        self.assertEqual(record["certificates"], [{"document_id": "1", "name": "1.pdf"},
                                                  {"document_id": "2", "name": "2.pdf", "title": "Diploma"}])

    def test_a_stored_file_with_a_name_too_long_is_refused(self):
        record = {"internal_record_id": "row", "certificates": [{"document_id": "1", "name": "1.pdf",
                                                                  "title": "x" * 101}]}
        with self.assertRaises(Exception):
            self.run_certificates(record, attached={"1"})

    def test_a_new_document_reference_needs_a_name(self):
        record = {"internal_record_id": "row", "certificates": [{"document_id": "9", "name": "9.pdf"}]}
        with self.assertRaises(Exception) as raised:
            self.run_certificates(record, attached={"1"})
        self.assertIn("enter a name for 9.pdf", _message(raised.exception))
        record = {"internal_record_id": "row", "certificates": [{"document_id": "9", "name": "9.pdf",
                                                                  "title": "Transcript"}]}
        self.run_certificates(record, attached={"1"})
        self.assertEqual(record["certificates"], [{"document_id": "9", "name": "9.pdf", "title": "Transcript"}])

    def test_the_name_is_kept_through_pre_approve(self):
        from sqlalchemy.orm import attributes

        from openg2p_registry_da_extension.register_domain.services import required_fields

        payload = mock.Mock(change_payload=[
            {"edit_action": "ADD", "internal_record_id": "row", "education_level": "DEGREE", "passout_year": 2010,
             "certificates": [self.new_file(title="BSc degree certificate")]},
        ])
        session = mock.Mock(get=mock.AsyncMock(return_value=payload))

        async def no_sections(_register_id):
            return []

        async def attached_ids(_record):
            return set()

        service = q.G2PRegisterDomainServiceQualification.__new__(q.G2PRegisterDomainServiceQualification)
        with mock.patch.object(required_fields, "load_sections", no_sections), \
                mock.patch.object(q, "_attached_ids", attached_ids), \
                mock.patch.object(q, "_check_reference", mock.AsyncMock()), \
                mock.patch.object(q, "_store_file", return_value={"document_id": "new-1", "name": "degree.pdf"}), \
                mock.patch.object(q, "_save_pending_documents", mock.AsyncMock()), \
                mock.patch.object(attributes, "flag_modified"), \
                mock.patch.object(q.G2PRegisterDomainService, "pre_approve", mock.AsyncMock()) as base:
            asyncio.run(service.pre_approve(mock.Mock(change_request_id="cr-1"), session))
            # Run again, as when the change request is validated and then approved:
            # the stored reference keeps its name.
            asyncio.run(service.pre_approve(mock.Mock(change_request_id="cr-1"), session))
        self.assertEqual(payload.change_payload[0]["certificates"],
                         [{"document_id": "new-1", "name": "degree.pdf", "title": "BSc degree certificate"}])
        self.assertEqual(base.await_count, 2)

    def test_a_change_request_made_before_names_were_asked_for_is_still_approved(self):
        from sqlalchemy.orm import attributes

        from openg2p_registry_da_extension.register_domain.services import required_fields

        payload = mock.Mock(change_payload=[
            {"edit_action": "ADD", "internal_record_id": "row", "education_level": "DEGREE", "passout_year": 2010,
             "certificates": [self.new_file()]},
        ])
        session = mock.Mock(get=mock.AsyncMock(return_value=payload))

        async def no_sections(_register_id):
            return []

        async def attached_ids(_record):
            return set()

        service = q.G2PRegisterDomainServiceQualification.__new__(q.G2PRegisterDomainServiceQualification)
        with mock.patch.object(required_fields, "load_sections", no_sections), \
                mock.patch.object(q, "_attached_ids", attached_ids), \
                mock.patch.object(q, "_store_file", return_value={"document_id": "new-1", "name": "degree.pdf"}), \
                mock.patch.object(q, "_save_pending_documents", mock.AsyncMock()), \
                mock.patch.object(attributes, "flag_modified"), \
                mock.patch.object(q.G2PRegisterDomainService, "pre_approve", mock.AsyncMock()):
            asyncio.run(service.pre_approve(mock.Mock(change_request_id="cr-1"), session))
        self.assertEqual(payload.change_payload[0]["certificates"], [{"document_id": "new-1", "name": "degree.pdf"}])


class ImportTemplateTests(unittest.TestCase):
    def render(self, expanded):
        source = (SRC / "templates" / "import_file_to_openg2p_da.json.j2").read_text()
        return json.loads(jinja2.Environment().from_string(source).render(expanded=expanded))

    def test_a_row_becomes_the_first_education_record(self):
        out = self.render({"first_name": "Selam", "education_level": "DEGREE", "specialisation": "AGRONOMY",
                           "position": "DEVELOPMENT_AGENT", "passout_year": 2010, "joined_date": "2015-01-10",
                           "upstream_reference": "REF-1", "source": "CSV_IMPORT"})
        (row,) = out["da_qualification"]
        self.assertEqual((row["education_level"], row["passout_year"]), ("DEGREE", 2010))
        self.assertEqual(sorted(row), ["education_level", "internal_record_id", "passout_year", "source"])
        self.assertRegex(row["internal_record_id"], r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-a[0-9a-f]{3}-[0-9a-f]{12}$")
        self.assertEqual(out["da_identity"][0]["upstream_reference"], "REF-1")

    def test_every_row_gets_its_own_record_id(self):
        ids = {self.render({"education_level": "DEGREE"})["da_qualification"][0]["internal_record_id"]
               for _ in range(20)}
        self.assertEqual(len(ids), 20)

    def test_the_professional_details_go_to_the_record_itself(self):
        out = self.render({"position": "SUPERVISOR", "joined_date": "2015-01-10", "reports_to": "DA-1000000001",
                           "upstream_reference": "REF-1", "source": "WEB_INTAKE"})
        self.assertEqual(out["da_service"], [{
            "position": "SUPERVISOR", "specialisation": None, "joined_date": "2015-01-10",
            "reports_to": "DA-1000000001", "geo_lowest_level_value_id": None, "geo_code_hierarchy_json": None,
            "region_name": None, "zone_name": None, "woreda_name": None, "kebele_name": None,
            "upstream_reference": "REF-1", "source": "WEB_INTAKE"}])

    def test_the_work_location_goes_with_the_designation(self):
        # One section (97c_designation_location_reporting.sql): a change of
        # designation brings the location it needs.
        chain = {"lowest_level_value_id": "woreda-ET010101", "hierarchy": [
            {"level_mnemonic": "woreda", "level_value_id": "woreda-ET010101"}]}
        out = self.render({"position": "SUPERVISOR", "geo_lowest_level_value_id": "woreda-ET010101",
                           "geo_code_hierarchy_json": chain, "woreda_name": "Tahtay Adiyabo",
                           "education_level": "DEGREE", "source": "CSV_IMPORT"})
        (service,) = out["da_service"]
        self.assertEqual((service["geo_lowest_level_value_id"], service["geo_code_hierarchy_json"],
                          service["woreda_name"]), ("woreda-ET010101", chain, "Tahtay Adiyabo"))
        self.assertNotIn("da_location", out)
        self.assertEqual(list(out), ["da_identity", "da_contact", "da_service", "da_qualification"])

    def test_a_person_without_an_education_sends_no_education_record(self):
        self.assertNotIn("da_qualification", self.render({"position": "ADMIN", "source": "CSV_IMPORT"}))


class SyncStatementTests(unittest.TestCase):
    def test_each_trigger_stands_down_when_the_other_fired_it(self):
        functions = [s for s in qualification_sync.FUNCTIONS if "RETURNS trigger" in s]
        self.assertEqual(len(functions), 2)
        for function in functions:
            self.assertIn("pg_trigger_depth() > 1", function)

    def test_the_main_row_is_the_latest_active_one(self):
        chooser = qualification_sync.FUNCTIONS[0]
        self.assertIn("record_status = 'ACTIVE'", chooser)
        self.assertIn("passout_year DESC NULLS LAST, q.created_at DESC", chooser)

    def test_only_the_education_fields_are_mirrored(self):
        # Position, specialisation and joining date belong to the DA record alone.
        self.assertEqual(qualification_sync.FIELDS, ("education_level", "passout_year"))
        for statement in qualification_sync.FUNCTIONS:
            for field in ("position", "specialisation", "joined_date"):
                for column in (f".{field}", f"{field} ="):
                    self.assertNotIn(column, statement)

    def test_every_mirrored_field_is_written_both_ways(self):
        to_da, _row_changed, to_row = qualification_sync.FUNCTIONS
        for field in qualification_sync.FIELDS:
            self.assertIn(f"{field} = main.{field}", to_da)
            self.assertIn(f"{field} = NEW.{field}", to_row)

    def test_triggers_are_created_not_replaced_and_backfills_are_guarded(self):
        self.assertEqual([(t, n) for t, n, _s in qualification_sync.TRIGGERS],
                         [("g2p_register_qualifications", "da_qualification_row_changed"),
                          ("g2p_register_das", "da_one_value_fields_changed")])
        for _table, _name, statement in qualification_sync.TRIGGERS:
            self.assertNotIn("DROP TRIGGER", statement)
        for _what, needed, _statement in qualification_sync.BACKFILLS:
            self.assertTrue(needed.strip().startswith("SELECT EXISTS"))


class EducationStarTests(unittest.TestCase):
    """DA-606: the form stars Education while a row is required, by the same
    two "require" actions the API reads (any one of them, not the platform's
    last-wins), and never in view mode. The rule itself stays in the metadata."""

    SQL = (SRC / "meta_data" / "zz-oan" / "80_qualification_list.sql").read_text()
    WIDGET = (WIDGETS / "RecordFilesTableWidget.tsx").read_text()

    def test_the_table_is_required_only_by_the_position(self):
        table = self.SQL.split("'da_qualification_table'", 1)[1].split("'widget-data-path'", 1)[0]
        self.assertIn("'widget-required', false", table)
        self.assertEqual(table.count("'action', 'require'"), 2)
        self.assertEqual(
            re.findall(r"'field', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90\.position', 'operator', 'equals', 'value', '(\w+)'",
                       table),
            ["DEVELOPMENT_AGENT", "SENIOR_DA"])

    def test_the_dependents_table_gets_no_star(self):
        dependents = (SRC / "meta_data" / "zz-oan" / "90_dependents.sql").read_text()
        self.assertNotIn("'require'", dependents)

    def test_the_widget_stars_the_label_while_any_require_action_holds(self):
        self.assertIn("evaluateCondition", self.WIDGET)
        self.assertIn("rule.action === 'require'", self.WIDGET)
        self.assertIn("requireConditions(config).some(holds)", self.WIDGET)
        self.assertIn("!config['widget-readonly']", self.WIDGET)
        self.assertIn("owt-field-required", self.WIDGET)
        self.assertIn('aria-hidden="true">*</span>', self.WIDGET)

    def test_a_cleared_position_is_not_read_from_the_saved_record(self):
        # Only a field the form does not hold falls back to the record.
        self.assertIn("getValueByPath(values, String(condition.field ?? '')) !== undefined", self.WIDGET)


if __name__ == "__main__":
    unittest.main()
