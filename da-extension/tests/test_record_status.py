"""A development agent's record is made Inactive, and Active again, from the
record header: a change request on the record section that carries the status
and its reason, applied like every other DA change (the approval is in DA
Services)."""

import asyncio
import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from openg2p_registry_da_extension.register_domain.services import g2p_register_domain_service_da as service
from openg2p_registry_da_extension.register_domain.services import record_status as rs
from openg2p_registry_da_extension.register_domain.services.change_target import change_target

DA = service.G2PRegisterDomainServiceDA
REGISTER = "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90"
SQL = (Path(service.__file__).resolve().parents[2] / "meta_data" / "zz-oan" / "97f_record_status.sql").read_text()

STORED = {"internal_record_id": "rec-1", "functional_record_id": "DA-1000000001", "record_name": "Almaz Kassa Desta",
          "record_status": "ACTIVE", "record_status_reason": None, "foundational_id": "9311000000000001",
          "email": "almaz@example.org", "mobile_number": "0911000001", "created_by": "Staff Admin"}
CLOSED = {**STORED, "record_status": "INACTIVE", "record_status_reason": "Left the service"}


def message(raised):
    return str(getattr(raised.exception, "message", None) or getattr(raised.exception, "detail", raised.exception))


class WhichRowsTests(unittest.TestCase):
    def test_a_row_with_the_status_or_its_reason_is_a_status_change(self):
        self.assertTrue(rs.is_status_change({"record_status": "INACTIVE"}))
        self.assertTrue(rs.is_status_change({"record_status_reason": "Left the service"}))

    def test_any_other_row_is_not(self):
        self.assertFalse(rs.is_status_change({"email": "a@example.org", "position": "SUPERVISOR"}))


class MakingInactiveTests(unittest.TestCase):
    def test_with_a_reason_and_no_one_reporting_it_is_accepted(self):
        self.assertIsNone(rs.problem({"record_status": "INACTIVE", "record_status_reason": "Left the service"}, STORED))

    def test_a_reason_is_required(self):
        for reason in (None, "", "   "):
            said = rs.problem({"record_status": "INACTIVE", "record_status_reason": reason}, STORED)
            self.assertIn("write why this person is made inactive", said)
        self.assertIn("write why", rs.problem({"record_status": "INACTIVE"}, STORED))

    def test_a_person_others_report_to_stays_active_until_they_are_moved(self):
        said = rs.problem({"record_status": "INACTIVE", "record_status_reason": "Left"}, STORED,
                          reporting=["DA-2000000001", "DA-2000000002"])
        self.assertIn("2 active people report to this person (DA-2000000001, DA-2000000002)", said)
        self.assertIn("another person to report to", said)

    def test_one_person_reporting_is_said_in_the_singular(self):
        said = rs.problem({"record_status": "INACTIVE", "record_status_reason": "Left"}, STORED, reporting=["DA-2000000001"])
        self.assertIn("1 active person reports to this person (DA-2000000001)", said)

    def test_a_long_list_of_people_is_cut_short(self):
        people = [f"DA-20000000{n:02d}" for n in range(12)]
        said = rs.problem({"record_status": "INACTIVE", "record_status_reason": "Left"}, STORED, reporting=people)
        self.assertIn("12 active people report to this person (DA-2000000000, DA-2000000001, DA-2000000002, "
                      "DA-2000000003, DA-2000000004 and 7 more)", said)


class MakingActiveAgainTests(unittest.TestCase):
    def test_it_is_accepted_when_nothing_of_the_person_was_taken_meanwhile(self):
        self.assertIsNone(rs.problem({"record_status": "ACTIVE", "record_status_reason": "Came back"}, CLOSED))

    def test_no_reason_is_needed(self):
        self.assertIsNone(rs.problem({"record_status": "ACTIVE", "record_status_reason": ""}, CLOSED))
        self.assertIsNone(rs.problem({"record_status": "ACTIVE"}, CLOSED))

    def test_it_is_refused_when_another_person_now_holds_their_fayda_id_email_or_phone(self):
        said = rs.problem({"record_status": "ACTIVE"}, CLOSED,
                          taken="This email is already registered as DA-3000000001.")
        self.assertEqual(said, "Cannot make this person active again. This email is already registered as DA-3000000001.")

    def test_people_reporting_do_not_matter_for_making_active(self):
        self.assertIsNone(rs.problem({"record_status": "ACTIVE"}, CLOSED, reporting=["DA-2000000001"]))


class WhatTheSectionMayCarryTests(unittest.TestCase):
    def test_only_active_and_inactive_are_statuses(self):
        for value in ("ARCHIVED", "active", "Inactive", "", None, "DELETED"):
            said = rs.problem({"record_status": value, "record_status_reason": "x"}, STORED)
            self.assertIn("choose Active or Inactive", said, value)

    def test_the_header_values_it_sends_back_unchanged_are_fine(self):
        row = {"edit_action": "UPDATE", "internal_record_id": "rec-1", "link_internal_record_id": "", "documents": [],
               "record_name": "Almaz Kassa Desta", "functional_record_id": "DA-1000000001", "created_by": "Staff Admin",
               "last_approved_at": "2026-12-01T10:00:00", "last_approved_by": "Someone Else",
               "record_status": "INACTIVE", "record_status_reason": "Left the service"}
        self.assertIsNone(rs.problem(row, STORED))

    def test_a_date_sent_back_as_text_is_the_same_date(self):
        from datetime import datetime
        stored = {**STORED, "created_at": datetime(2026, 12, 1, 10, 0, 0)}
        row = {"record_status": "INACTIVE", "record_status_reason": "Left", "created_at": "2026-12-01T10:00:00Z"}
        self.assertIsNone(rs.problem(row, stored))

    def test_any_other_change_in_the_same_request_is_refused(self):
        said = rs.problem({"record_status": "INACTIVE", "record_status_reason": "Left", "record_name": "Someone Else"}, STORED)
        self.assertIn("changes only the status and its reason; 'record_name' cannot be changed here", said)
        said = rs.problem({"record_status": "INACTIVE", "record_status_reason": "Left", "email": "new@example.org"}, STORED)
        self.assertIn("'email' cannot be changed here", said)

    def test_a_reason_over_200_characters_is_refused(self):
        said = rs.problem({"record_status": "INACTIVE", "record_status_reason": "a" * 201}, STORED)
        self.assertIn("Status, reason: use 200 characters or fewer (this one has 201).", said)
        self.assertIsNone(rs.problem({"record_status": "INACTIVE", "record_status_reason": "a" * 200}, STORED))

    def test_the_reason_alone_may_be_corrected(self):
        self.assertIsNone(rs.problem({"record_status_reason": "Retired in Tahsas 2019"}, CLOSED))
        self.assertIn("write why", rs.problem({"record_status_reason": " "}, CLOSED))

    def test_a_person_who_is_not_in_the_register_has_no_status_to_change(self):
        self.assertIn("is not in the register", rs.problem({"record_status": "INACTIVE", "record_status_reason": "x"}, None))


class Result:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def first(self):
        return self.rows[0] if self.rows else None

    def all(self):
        return self.rows

    def scalars(self):
        return self


class Conn:
    """Answers the two reads of a check: the record, then who reports to it."""

    def __init__(self, stored, reporting=()):
        self.stored, self.reporting, self.asked = stored, list(reporting), []

    async def execute(self, statement, params=None):
        sql = str(statement)
        self.asked.append((sql, params))
        if '"reports_to" = :da_id' in sql:
            return Result(self.reporting)
        return Result([self.stored] if self.stored else [])

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False


def check(row, stored, reporting=(), fayda=(None, None), contact=None, session=None):
    conn = session or Conn(stored, reporting)
    with mock.patch("openg2p_fastapi_common.context.dbengine.get", return_value=SimpleNamespace(connect=lambda: conn)), \
         mock.patch.object(rs, "find_fayda_owner", mock.AsyncMock(return_value=fayda)) as fayda_asked, \
         mock.patch.object(rs.contact_uniqueness, "taken", mock.AsyncMock(return_value=contact)) as contact_asked:
        asyncio.run(rs.check(row, "rec-1", session=session))
    return conn, fayda_asked, contact_asked


class CheckTests(unittest.TestCase):
    def test_it_reads_the_record_the_request_is_for_and_who_reports_to_it(self):
        conn, _, _ = check({"record_status": "INACTIVE", "record_status_reason": "Left"}, STORED)
        self.assertEqual(conn.asked[0][1], {"id": "rec-1"})
        self.assertIn('"record_status" = \'ACTIVE\'', conn.asked[1][0])
        self.assertEqual(conn.asked[1][1], {"da_id": "DA-1000000001"})

    def test_a_person_with_people_reporting_is_refused(self):
        with self.assertRaises(Exception) as raised:
            check({"record_status": "INACTIVE", "record_status_reason": "Left"}, STORED, reporting=["DA-2000000001"])
        self.assertIn("1 active person reports to this person", message(raised))

    def test_making_active_asks_whether_the_persons_own_values_are_still_free(self):
        _, fayda_asked, contact_asked = check({"record_status": "ACTIVE"}, CLOSED)
        fayda_asked.assert_awaited_once_with("9311000000000001", "rec-1")
        sent = contact_asked.await_args.args[0]
        self.assertEqual((sent["email"], sent["mobile_number"], sent["internal_record_id"]),
                         ("almaz@example.org", "0911000001", "rec-1"))

    def test_a_fayda_id_someone_else_holds_now_keeps_the_person_inactive(self):
        with self.assertRaises(Exception) as raised:
            check({"record_status": "ACTIVE"}, CLOSED, fayda=("DA-3000000001", None))
        self.assertIn("Cannot make this person active again.", message(raised))
        self.assertIn("DA-3000000001", message(raised))

    def test_a_phone_number_someone_else_holds_now_keeps_the_person_inactive(self):
        with self.assertRaises(Exception) as raised:
            check({"record_status": "ACTIVE"}, CLOSED, contact="This phone number is already registered as DA-3000000002.")
        self.assertIn("Cannot make this person active again. This phone number is already registered as DA-3000000002.",
                      message(raised))

    def test_making_inactive_does_not_ask_about_the_persons_values(self):
        _, fayda_asked, contact_asked = check({"record_status": "INACTIVE", "record_status_reason": "Left"}, STORED)
        fayda_asked.assert_not_awaited()
        contact_asked.assert_not_awaited()

    def test_on_approval_it_reads_on_the_approvals_own_session(self):
        session = Conn(STORED)
        engine = mock.Mock(side_effect=AssertionError("no second connection while a change is applied"))
        with mock.patch("openg2p_fastapi_common.context.dbengine.get", engine):
            asyncio.run(rs.check({"record_status": "INACTIVE", "record_status_reason": "Left"}, "rec-1", session=session))
        self.assertEqual(len(session.asked), 2)


class WiringTests(unittest.TestCase):
    def test_a_status_row_of_a_change_request_gets_the_status_check_and_no_other(self):
        row = {"record_status": "INACTIVE", "record_status_reason": "Left"}
        token = change_target.set("rec-1")
        try:
            with mock.patch.object(rs, "check", mock.AsyncMock()) as checked, \
                 mock.patch.object(service, "load_sections", mock.AsyncMock(return_value=[])), \
                 mock.patch.object(DA, "_validate_required", side_effect=AssertionError("not for a status change")):
                asyncio.run(DA().validate_domain_attributes([row]))
        finally:
            change_target.reset(token)
        checked.assert_awaited_once_with(row, "rec-1")

    def test_when_the_change_is_applied_each_row_is_checked_again(self):
        rows = [{"edit_action": "UPDATE", "record_status": "INACTIVE", "record_status_reason": "Left"},
                {"edit_action": "NO_CHANGE", "record_status": "ACTIVE"}]
        session = mock.Mock()
        session.get = mock.AsyncMock(return_value=SimpleNamespace(change_payload=rows))
        request = SimpleNamespace(change_request_id="cr-1", internal_record_id="rec-1", section_id=rs.SECTION)
        with mock.patch.object(rs, "check", mock.AsyncMock()) as checked:
            asyncio.run(rs.check_when_applied(request, session))
        checked.assert_awaited_once_with(rows[0], "rec-1", session=session)

    def test_a_change_of_another_section_is_not_a_status_change(self):
        session = mock.Mock()
        session.get = mock.AsyncMock(side_effect=AssertionError("nothing to read"))
        request = SimpleNamespace(change_request_id="cr-1", internal_record_id="rec-1", section_id="da_contact_section_04")
        with mock.patch.object(rs, "check", mock.AsyncMock()) as checked:
            asyncio.run(rs.check_when_applied(request, session))
        checked.assert_not_awaited()

    def test_the_da_service_asks_for_it_before_a_change_is_applied(self):
        import inspect
        self.assertIn("record_status.check_when_applied(change_request, session)", inspect.getsource(DA.pre_approve))


def header_schema():
    found = re.search(r"\$schema\$(.*?)\$schema\$", SQL, re.S)
    assert found, "97f_record_status.sql holds the section's schema between $schema$ marks"
    return json.loads(found.group(1))


class MetadataTests(unittest.TestCase):
    def test_the_record_section_is_the_header_with_the_status_and_its_reason(self):
        schema = header_schema()
        self.assertIs(schema["section-editable"], True)
        (widget,) = schema["panels"][0]["panels"][0]["widgets"]
        self.assertEqual(widget["widget"], "header-section")
        self.assertNotIn("widget-variant", widget)  # the platform's own header, not the photo picker
        paths = widget["widget-data-path"]
        self.assertEqual(paths["status"], REGISTER + ".record_status")
        self.assertEqual(paths["statusReason"], REGISTER + ".record_status_reason")
        self.assertEqual(paths["functionalId"], REGISTER + ".functional_record_id")
        self.assertEqual(paths["name"], REGISTER + ".record_name")

    def test_the_choices_are_active_and_inactive(self):
        (widget,) = header_schema()["panels"][0]["panels"][0]["widgets"]
        options = widget["widget-field-config"]["status"]["data-source"]["options"]
        self.assertEqual(options, [{"label": "Active", "value": "ACTIVE"}, {"label": "Inactive", "value": "INACTIVE"}])
        self.assertEqual([o["value"] for o in options], list(rs.STATUSES))

    def test_the_header_has_no_picture_and_the_portal_leaves_no_empty_place_for_one(self):
        # The photo is the Personal details section's (60_profile_photo.sql). The
        # platform's header draws a picture slot whatever it is given, so a header
        # with no picture would show an empty avatar above the person's own photo.
        (widget,) = header_schema()["panels"][0]["panels"][0]["widgets"]
        self.assertFalse({"image", "imageUrl"} & set(widget["widget-data-path"]))
        register = (Path(__file__).resolve().parents[2] / "ui/staff-ui/overrides/src/oan/widgets/register.ts").read_text()
        self.assertIn("function hasPicture(", register)
        self.assertIn(".hdr-avatar-wrapper { display: none; }", register)

    def test_it_is_written_to_the_das_record_section_only(self):
        self.assertIn(f"WHERE \"section_id\" = '{rs.SECTION}'", SQL)
        self.assertEqual(rs.SECTION, "da_record_section_00")
        self.assertIn(f"AND \"register_id\" = '{REGISTER}'", SQL)

    def test_the_platform_takes_the_status_and_reason_from_this_section_and_nothing_else_of_the_person(self):
        core = pytest.importorskip("openg2p_registry_core.services.g2p_change_request_section_payload_service")
        payload_service = core.G2PChangeRequestSectionPayloadService.__new__(core.G2PChangeRequestSectionPayloadService)
        columns = {"record_name", "record_status", "record_status_reason", "functional_record_id", "created_at",
                   "created_by", "last_approved_at", "last_approved_by", "email", "mobile_number", "position"}
        allowed = payload_service.resolve_allowed_fields(header_schema(), REGISTER, columns)
        self.assertLessEqual({"record_status", "record_status_reason"}, allowed)
        self.assertFalse({"email", "mobile_number", "position"} & allowed)


if __name__ == "__main__":
    unittest.main()
