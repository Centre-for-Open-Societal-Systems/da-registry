"""The salutation and the gender match (DA-593): Mr with Male; Mrs, Ms and
Miss with Female; Dr or no salutation with any gender. On a save, a change
request (which may carry only one of the two), a file import and a DA
Services push, for DA and Staff.

Imports openg2p_registry_core, so it runs in the container.
"""

import asyncio
import pathlib
import re
import sys
import unittest
from unittest import mock

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_da_extension.register_domain.services import g2p_register_domain_service_staff as staff
from openg2p_registry_da_extension.register_domain.services import salutation_gender as sg
from openg2p_registry_da_extension.register_domain.services.g2p_register_domain_service_da import (
    G2PRegisterDomainServiceDA as Service,
)

META = pathlib.Path(sg.__file__).resolve().parents[2] / "meta_data"
SQL = (META / "zz-oan" / "97d_salutation_and_gender.sql").read_text()
RULE = {"MR": ["Male"], "MRS": ["Female"], "MS": ["Female"], "MISS": ["Female"], "DR": []}
SECTIONS = [("Personal details", {"panels": [{"widgets": [
    {"widget": "select", "widget-id": "prefix", "widget-data-path": "reg.prefix", sg.KEY: RULE},
    {"widget": "select", "widget-id": "gender", "widget-data-path": "reg.gender"},
]}]}, False)]


def refused(prefix, gender) -> str:
    message = sg.problem(prefix, gender, RULE)
    assert message, (prefix, gender)
    return message


class RuleTests(unittest.TestCase):
    def test_matching_pairs_pass(self):
        for prefix, gender in (("MR", "MALE"), ("MRS", "FEMALE"), ("MS", "FEMALE"), ("MISS", "FEMALE"),
                               ("DR", "MALE"), ("DR", "FEMALE"), ("DR", "OTHER"), ("DR", "UNKNOWN"),
                               (None, "OTHER"), ("", "FEMALE"), ("MR", None), ("MR", "")):
            with self.subTest(prefix=prefix, gender=gender):
                self.assertIsNone(sg.problem(prefix, gender, RULE))

    def test_mr_with_female_is_refused_with_what_to_choose(self):
        self.assertEqual(
            refused("MR", "FEMALE"),
            "Salutation: Mr is used with gender Male, and the gender is Female. "
            "Choose Mrs, Ms, Miss or Dr as the salutation, or correct the gender.",
        )

    def test_ms_miss_and_mrs_with_male_are_refused(self):
        for prefix in ("MS", "MISS", "MRS"):
            with self.subTest(prefix=prefix):
                self.assertIn("Choose Mr or Dr as the salutation, or correct the gender.", refused(prefix, "MALE"))

    def test_a_gender_other_than_male_or_female_takes_dr_or_none(self):
        for prefix in ("MR", "MS", "MISS", "MRS"):
            for gender in ("OTHER", "UNKNOWN", "TRANSGENDER"):
                with self.subTest(prefix=prefix, gender=gender):
                    self.assertIn("choose Dr as the salutation or leave it empty.", refused(prefix, gender))
        self.assertEqual(
            refused("MR", "OTHER"),
            "Salutation: Mr is used with gender Male. With gender Other, choose Dr as the salutation or leave it empty.",
        )

    def test_codes_are_compared_without_regard_to_case(self):
        self.assertIsNone(sg.problem("Mr", "Male", RULE))
        self.assertIsNone(sg.problem("mr", " male ", RULE))
        self.assertIn("gender is Female", refused("MR", "Female"))

    def test_a_salutation_the_rule_does_not_list_goes_with_any_gender(self):
        self.assertIsNone(sg.problem("PROF", "FEMALE", RULE))

    def test_without_the_key_there_is_no_rule(self):
        self.assertEqual(sg.find_rule([("Personal", {"panels": []}, False)]), {})
        self.assertEqual(sg.find_rule(SECTIONS), RULE)


def da_check(record: dict, stored: dict | None = None):
    read = mock.AsyncMock(return_value=dict(stored or {}))
    with mock.patch.object(Service, "_stored_values", read):
        asyncio.run(Service._validate_salutation_and_gender(record, SECTIONS))
    return read


class DaSaveTests(unittest.TestCase):
    def test_a_new_record_is_checked_as_sent(self):
        with self.assertRaises(G2PRegistryException) as ctx:
            da_check({"prefix": "MR", "gender": "FEMALE"})
        self.assertIn("Salutation: Mr is used with gender Male", str(ctx.exception))
        da_check({"prefix": "MS", "gender": "FEMALE"})

    def test_a_change_of_the_gender_alone_is_checked_against_the_stored_salutation(self):
        with self.assertRaises(G2PRegistryException):
            da_check({"internal_record_id": "r1", "gender": "FEMALE"}, {"prefix": "MR", "gender": "MALE"})
        read = da_check({"internal_record_id": "r1", "gender": "FEMALE"}, {"prefix": "DR", "gender": "MALE"})
        self.assertEqual(read.await_args.args[1], ["prefix", "gender"])

    def test_a_change_of_the_salutation_alone_is_checked_against_the_stored_gender(self):
        with self.assertRaises(G2PRegistryException):
            da_check({"internal_record_id": "r1", "prefix": "MISS"}, {"prefix": None, "gender": "MALE"})

    def test_a_record_saved_before_the_rule_is_not_locked(self):
        da_check({"internal_record_id": "r1", "prefix": "MR", "gender": "FEMALE", "first_name": "Almaz"},
                 {"prefix": "MR", "gender": "FEMALE"})
        with self.assertRaises(G2PRegistryException):
            da_check({"internal_record_id": "r1", "prefix": "MR", "gender": "OTHER"}, {"prefix": "MR", "gender": "FEMALE"})

    def test_a_record_without_either_reads_nothing(self):
        read = da_check({"internal_record_id": "r1", "email": "a@b.org"})
        read.assert_not_awaited()

    def test_it_runs_for_every_save(self):
        # validate_domain_attributes is the one entry of the web form, change requests, file import and push.
        text = pathlib.Path(sys.modules[Service.__module__].__file__).read_text()
        body = text.split("async def validate_domain_attributes", 1)[1].split("# ----", 1)[0]
        self.assertIn("await self._validate_salutation_and_gender(record, sections)", body)


class StaffTests(unittest.TestCase):
    def test_staff_refuses_a_mismatch_and_reads_the_stored_record(self):
        read = mock.AsyncMock(return_value={"prefix": "MR", "gender": "MALE"})
        with mock.patch.object(staff, "stored_values", read):
            with self.assertRaises(G2PRegistryException):
                asyncio.run(staff.G2PRegisterDomainServiceStaff._validate_salutation_and_gender(
                    {"internal_record_id": "s1", "gender": "FEMALE"}, SECTIONS))
            read.assert_awaited_once_with("s1", ["prefix", "gender"])
            asyncio.run(staff.G2PRegisterDomainServiceStaff._validate_salutation_and_gender(
                {"internal_record_id": "s1", "gender": "MALE", "prefix": "DR"}, SECTIONS))

    def test_the_staff_form_states_the_same_rule(self):
        from test_staff_register import IDENTITY, widget

        self.assertEqual(widget(IDENTITY, "prefix")[sg.KEY], RULE)


class MetadataTests(unittest.TestCase):
    def test_the_da_form_states_the_rule_on_the_salutation(self):
        self.assertIn("result ->> 'widget-id' = 'prefix'", SQL)
        self.assertIn("'da_identity_section_01'", SQL)
        pairs = dict(re.findall(r"'([A-Z]+)', jsonb_build_array\(([^)]*)\)", SQL))
        self.assertEqual({k: re.findall(r"'([A-Za-z]+)'", v) for k, v in pairs.items()}, RULE)

    def test_the_codes_are_the_master_data_codes(self):
        doc = (pathlib.Path(__file__).resolve().parents[2] / "docs" / "da-services-staff-api.md").read_text()
        prefixes = next(line for line in doc.splitlines() if line.startswith("| `prefix` |"))
        genders = next(line for line in doc.splitlines() if line.startswith("| `gender` |"))
        self.assertEqual(set(RULE), set(re.findall(r"`([A-Z]+)`", prefixes.split("|")[3])))
        self.assertLessEqual({g for gs in RULE.values() for g in gs}, set(re.findall(r"`([A-Za-z]+)`", genders.split("|")[3])))

    def test_it_runs_after_the_section_is_built_and_before_the_dates(self):
        names = sorted(p.relative_to(META).as_posix() for p in META.rglob("*.sql"))
        self.assertLess(names.index("zz-oan/97d_salutation_and_gender.sql"), names.index("zz-staff/98_ethiopian_dates.sql"))


if __name__ == "__main__":
    unittest.main()
