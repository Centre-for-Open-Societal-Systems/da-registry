"""DA domain rules (G2PRegisterDomainServiceDA): formats, Ethiopian-calendar
age check and the web-intake-only required check.

Imports openg2p_registry_core, so it runs in the container, not on a bare host.
"""

import unittest

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_da_extension.register_domain.services.g2p_register_domain_service_da import (
    G2PRegisterDomainServiceDA as Service,
)


_REQUIRED = {"first_name": "Name", "middle_name": "Father's name", "gender": "Gender", "email": "Email",
            "foundational_id": "Fayda ID (FAN)"}  # what widget-required in the metadata would give
REQUIRED = [("Contact", {"panels": [{"widgets": [
    {"widget": "input", "widget-label": label, "widget-required": True, "widget-data-path": f"reg.{field}"}
    for field, label in _REQUIRED.items()]}]}, False)]


def validate(record: dict) -> dict:
    """Run the synchronous checks in the order the service runs them."""
    Service._normalise_source(record)
    Service._validate_names(record)
    Service._validate_fayda_fan(record)
    Service._validate_phones(record)
    Service._validate_email(record)
    Service._derive_birth_ec(record)
    Service._validate_birth_ec(record)
    Service._validate_joined_date(record)
    Service._validate_required(record, REQUIRED)
    return record


class TestFormats(unittest.TestCase):
    def test_values_are_cleaned(self):
        record = validate({
            "foundational_id": "3234 5678-9014 0001", "mobile_number": "0911 22 33 44",
            "email": "A@B.ORG", "birth_month_ec": "4", "birth_year_ec": "1985",
        })
        self.assertEqual(record["foundational_id"], "3234567890140001")
        self.assertEqual(record["mobile_number"], "0911223344")
        self.assertEqual(record["email"], "a@b.org")
        self.assertEqual((record["birth_month_ec"], record["birth_year_ec"]), (4, 1985))

    def test_birth_year_limit_is_the_one_the_form_states(self):
        with self.assertRaises(G2PRegistryException) as ctx:
            validate({"birth_year_ec": 1800})
        self.assertIn("Year of birth (Ethiopian calendar): enter 1920 or later.", str(ctx.exception))
        validate({"birth_year_ec": 1920})

    def test_rejections_name_the_field(self):
        cases = [
            ({"foundational_id": "12345"}, "Fayda ID (FAN): enter exactly 16 digits."),
            ({"foundational_id": "556556221254"}, "Fayda ID (FAN): enter exactly 16 digits."),
            ({"foundational_id": "32345678901400012"}, "Fayda ID (FAN): enter exactly 16 digits."),
            ({"telegram_number": "12345"}, "Telegram number: enter an Ethiopian phone number"),
            ({"email": "x@y"}, "Email: enter a valid email address"),
            ({"first_name": "Abc123"}, "Name: use letters"),
            ({"birth_month_ec": 14, "birth_year_ec": 1985}, "Month of birth (Ethiopian calendar): enter a number from 1 to 13."),
        ]
        for record, message in cases:
            with self.subTest(record=record):
                with self.assertRaises(G2PRegistryException) as ctx:
                    validate(dict(record))
                self.assertIn(message, str(ctx.exception))


class TestRequired(unittest.TestCase):
    def test_web_intake_blank_required_field_is_rejected(self):
        with self.assertRaises(G2PRegistryException) as ctx:
            validate({"first_name": "Abebe", "email": "", "source": "WEB_INTAKE"})
        self.assertIn("Required: Contact: fill in Email", str(ctx.exception))

    def test_absent_key_is_a_partial_save_not_a_blank(self):
        validate({"first_name": "Abebe", "source": "WEB_INTAKE"})

    def test_import_rows_are_format_checked_only(self):
        record = validate({"first_name": "Abebe", "email": "", "source": "CSV_IMPORT"})
        self.assertIsNone(record["email"])

    def test_blank_source_is_dropped_so_the_column_default_applies(self):
        self.assertEqual(validate({"source": ""}), {})


if __name__ == "__main__":
    unittest.main()


class TestDateOfBirth(unittest.TestCase):
    """The form's one date of birth (Ethiopian calendar picker, Gregorian
    value) gives the month and year of birth in the Ethiopian calendar."""

    def test_month_and_year_follow_the_date(self):
        record = validate({"birth_date": "1993-01-09"})
        self.assertEqual(record["birth_date"], "1993-01-09")
        self.assertEqual((record["birth_month_ec"], record["birth_year_ec"]), (5, 1985))

    def test_first_day_of_1920_is_accepted_and_the_day_before_is_not(self):
        validate({"birth_date": "1927-09-12"})
        with self.assertRaises(G2PRegistryException) as ctx:
            validate({"birth_date": "1927-09-11"})
        self.assertIn("Date of birth: enter a date in 1920 of the Ethiopian calendar or later.", str(ctx.exception))

    def test_future_date_is_refused(self):
        with self.assertRaises(G2PRegistryException) as ctx:
            validate({"birth_date": "2999-01-01"})
        self.assertIn("Date of birth: the date is in the future.", str(ctx.exception))

    def test_month_and_year_alone_still_work(self):
        record = validate({"birth_month_ec": 4, "birth_year_ec": 1985})
        self.assertNotIn("birth_date", record)



class TestJoinedAfterBirth(unittest.TestCase):
    """DA-598: the joining date comes after the birth. No minimum age."""

    def test_by_day_with_a_full_date_of_birth(self):
        from openg2p_registry_da_extension.register_domain.services.domain_validation_utils import joined_before_birth

        refused = {"birth_date": "1990-05-01", "joined_date": "1990-05-01"}
        self.assertIn("Joining date: the date is on or before the date of birth", joined_before_birth(refused))
        self.assertIsNotNone(joined_before_birth({"birth_date": "1990-05-01", "joined_date": "1989-01-01"}))
        self.assertIsNone(joined_before_birth({"birth_date": "1990-05-01", "joined_date": "1990-05-02"}))

    def test_by_ethiopian_month_with_a_month_and_year_of_birth(self):
        from openg2p_registry_da_extension.register_domain.services.domain_validation_utils import joined_before_birth

        born = {"birth_month_ec": 4, "birth_year_ec": 1985}
        self.assertIsNotNone(joined_before_birth({**born, "joined_date": "1992-12-20"}))  # 11 Tahsas 1985
        self.assertIsNotNone(joined_before_birth({**born, "joined_date": "1990-01-01"}))
        self.assertIsNone(joined_before_birth({**born, "joined_date": "1993-01-09"}))  # 1 Tir 1985

    def test_by_year_with_a_year_of_birth_alone(self):
        from openg2p_registry_da_extension.register_domain.services.domain_validation_utils import joined_before_birth

        self.assertIsNotNone(joined_before_birth({"birth_year_ec": 1985, "joined_date": "1993-09-10"}))  # 5 Pagume 1985
        self.assertIsNone(joined_before_birth({"birth_year_ec": 1985, "joined_date": "1993-09-11"}))  # 1 Meskerem 1986

    def test_nothing_to_compare_is_not_refused(self):
        from openg2p_registry_da_extension.register_domain.services.domain_validation_utils import joined_before_birth

        for values in ({}, {"joined_date": "2015-09-11"}, {"birth_date": "1990-05-01"}, {"birth_year_ec": 1985, "joined_date": None}):
            with self.subTest(values=values):
                self.assertIsNone(joined_before_birth(values))


class TestJoinedAfterBirthOnSave(unittest.TestCase):
    """A section save or change request carries one of the two dates; the other is read from the record."""

    def check(self, record: dict, stored: dict):
        import asyncio
        from unittest import mock

        read = mock.AsyncMock(return_value=stored)
        with mock.patch.object(Service, "_stored_values", read):
            asyncio.run(Service._validate_joined_after_birth(record))
        return read

    def test_a_joining_date_alone_is_checked_against_the_stored_birth(self):
        with self.assertRaises(G2PRegistryException) as ctx:
            self.check({"internal_record_id": "r1", "joined_date": "1990-05-01"},
                       {"birth_date": "1990-05-01", "birth_month_ec": 8, "birth_year_ec": 1982})
        self.assertIn("Joining date: the date is on or before the date of birth", str(ctx.exception))
        read = self.check({"internal_record_id": "r1", "joined_date": "2015-09-11"}, {"birth_date": "1990-05-01"})
        self.assertEqual(read.await_args.args[1], ["birth_date", "birth_month_ec", "birth_year_ec"])

    def test_a_date_of_birth_alone_is_checked_against_the_stored_joining_date(self):
        record = validate({"internal_record_id": "r1", "birth_date": "2016-01-01"})
        with self.assertRaises(G2PRegistryException):
            self.check(record, {"joined_date": "2015-09-11"})

    def test_a_birth_sent_as_month_and_year_is_not_mixed_with_the_stored_full_date(self):
        # Tahsas 2010 EC is December 2017: after the stored joining date, whatever the old birth_date said.
        import asyncio
        from unittest import mock

        stored = {"birth_date": "1990-05-01", "joined_date": "2015-09-11"}
        read = mock.AsyncMock(side_effect=lambda record, fields: {f: stored[f] for f in fields if f in stored})
        with mock.patch.object(Service, "_stored_values", read):
            with self.assertRaises(G2PRegistryException):
                asyncio.run(Service._validate_joined_after_birth({"internal_record_id": "r1", "birth_month_ec": 4, "birth_year_ec": 2010}))
            self.assertNotIn("birth_date", read.await_args.args[1])
            asyncio.run(Service._validate_joined_after_birth({"internal_record_id": "r1", "birth_month_ec": 4, "birth_year_ec": 1982}))

    def test_a_record_without_either_date_reads_nothing(self):
        read = self.check({"internal_record_id": "r1", "email": "a@b.org"}, {})
        read.assert_not_awaited()

    def test_a_whole_row_reads_nothing(self):
        row = {"internal_record_id": "r1", "birth_date": "1990-05-01", "birth_month_ec": 8, "birth_year_ec": 1982,
               "joined_date": "1990-05-01"}
        with self.assertRaises(G2PRegistryException):
            self.check(row, {})
        read = self.check({**row, "joined_date": "2015-09-11"}, {})
        read.assert_not_awaited()


class TestJoinedAfterBirthOnTheForm(unittest.TestCase):
    """The pickers do not bound each other (zz-oan/87_joining_after_birth.sql): with a stored
    joining date before the date of birth the platform's date widgets set each other's error
    forever and the record page crashed. The API keeps the rule."""

    def test_the_bounds_are_taken_off(self):
        from pathlib import Path

        folder = Path(__file__).resolve().parents[1] / "src/openg2p_registry_da_extension/meta_data/zz-oan"
        sql = (folder / "87_joining_after_birth.sql").read_text()
        self.assertIn("- 'minDateField' - 'minDateMessage'", sql)
        self.assertIn("- 'maxDateField'", sql)
        self.assertIn("'Enter a date of birth that has passed.'", sql)
        self.assertNotIn("jsonb_build_object(\n          'minDateField'", sql)
        self.assertIn("'da_identity_section_01', 'da_service_section_02'", sql)
        self.assertIn("RAISE EXCEPTION 'A DA date picker is still bound by another field'", sql)
        for other in folder.parent.rglob("*.sql"):
            if other.name != "87_joining_after_birth.sql":
                self.assertNotIn("minDateField", other.read_text(), other.name)
                self.assertNotIn("maxDateField", other.read_text(), other.name)
        # After the date of birth picker and Position and reporting, which build the two widgets.
        names = sorted(p.name for p in folder.glob("*.sql"))
        self.assertLess(names.index("50_birth_date_picker.sql"), names.index("87_joining_after_birth.sql"))
        self.assertLess(names.index("85_position_and_reporting.sql"), names.index("87_joining_after_birth.sql"))
