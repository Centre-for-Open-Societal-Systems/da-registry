"""Family members / dependents of a DA: at most one Father and one Mother
(DA-603), on a form save or submit (the whole list) and on a change request
(the rows that change, against the DA's saved rows).

Imports openg2p_registry_core, so it runs in the container.
"""

import asyncio
import pathlib
import re
import unittest
from unittest import mock

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_da_extension.register_domain.services import g2p_register_domain_service_dependent as dep
from openg2p_registry_da_extension.register_domain.services import required_fields as rf
from openg2p_registry_da_extension.register_domain.services.change_target import change_deleted, change_target

ROOT = pathlib.Path(__file__).resolve().parents[2]
METADATA = (ROOT / "da-extension/src/openg2p_registry_da_extension/meta_data/zz-oan/90_dependents.sql").read_text()
ONCE = {"REL_FATHER", "REL_MOTHER"}


def table(once=("REL_FATHER", "REL_MOTHER")) -> dict:
    column = {"widget": "select", "column-key": "relationship", "widget-data-path": "relationship"}
    if once is not None:
        column[dep.ONCE_KEY] = list(once)
    return {"panels": [{"widgets": [{"widget": "dialog-table", "widget-data-path": "dep.records",
                                      "widget-data-columns": [column]}]}]}


SECTIONS = [("Personal details", {"panels": []}, False), ("Family members / dependents", table(), True)]


def row(relationship, action="ADD", row_id="", **more) -> dict:
    return {"edit_action": action, "internal_record_id": row_id, "member_name": "Name",
            "relationship": relationship, **more}


def validate(records, target=None, stored=None, deleted=frozenset()):
    rf.set_sections_for_tests(rf.DA_REGISTER_ID, SECTIONS)
    target_token, deleted_token = change_target.set(target), change_deleted.set(frozenset(deleted))
    read = mock.AsyncMock(return_value=dict(stored or {}))
    try:
        with mock.patch.object(dep, "_stored_relationships", read):
            service = dep.G2PRegisterDomainServiceDependent.__new__(dep.G2PRegisterDomainServiceDependent)
            asyncio.run(service.validate_domain_attributes(records))
    finally:
        change_deleted.reset(deleted_token)
        change_target.reset(target_token)
        rf.set_sections_for_tests(rf.DA_REGISTER_ID, None)
    return read


class BirthDateTests(unittest.TestCase):
    def test_a_dependent_has_the_birth_date_limits_and_messages_of_the_agent(self):
        agent = (ROOT / "da-extension/src/openg2p_registry_da_extension/meta_data/zz-oan/50_birth_date_picker.sql").read_text()

        def limits(sql):
            return {key: re.findall(rf"'{key}', '([^']+)'", sql)
                    for key in ("minDate", "minDateMessage", "maxDate", "maxDateMessage")}

        self.assertEqual(limits(METADATA), limits(agent))
        self.assertEqual(limits(METADATA)["minDate"], ["1927-09-12"])


class OnceCodesTests(unittest.TestCase):
    def test_the_codes_come_from_the_relationship_column(self):
        self.assertEqual(dep.once_codes(SECTIONS), ONCE)

    def test_without_the_key_there_is_no_rule(self):
        self.assertEqual(dep.once_codes([("Family", table(once=None), True)]), set())

    def test_the_form_lists_father_and_mother_and_they_are_relationship_codes(self):
        listed = set(re.findall(r"'(REL_[A-Z]+)'", re.search(r"'oan-once-per-record', jsonb_build_array\(([^)]*)\)", METADATA).group(1)))
        self.assertEqual(listed, ONCE)
        # The DA_RELATIONSHIP codes as the staff API doc lists them (the list itself is in openg2p-data).
        doc = (ROOT / "docs/da-services-staff-api.md").read_text()
        line = next(l for l in doc.splitlines() if l.startswith("| `relationship` (dependents)"))
        self.assertLessEqual(listed, set(re.findall(r"`(REL_[A-Z]+)`", line)))


class CheckOnceTests(unittest.TestCase):
    def refused(self, values, label):
        with self.assertRaises(G2PRegistryException) as ctx:
            dep.check_once([], values, ONCE)
        self.assertIn(f"a development agent can have only one {label}", str(ctx.exception))

    def test_two_fathers_or_two_mothers_are_refused(self):
        self.refused(["REL_FATHER", "REL_SON", "REL_FATHER"], "Father")
        self.refused(["REL_MOTHER", "REL_MOTHER"], "Mother")

    def test_one_of_each_and_any_number_of_others_pass(self):
        dep.check_once([], ["REL_FATHER", "REL_MOTHER", "REL_SON", "REL_SON", "REL_SPOUSE", "REL_SPOUSE", None], ONCE)


class FormSaveTests(unittest.TestCase):
    """No change request: the records are the whole list."""

    def test_two_fathers_are_refused(self):
        with self.assertRaises(G2PRegistryException):
            validate([row("REL_FATHER"), row("REL_FATHER")])

    def test_a_deleted_father_does_not_count(self):
        validate([row("REL_FATHER", "DELETE", "r1"), row("REL_FATHER")])

    def test_an_unchanged_father_counts(self):
        with self.assertRaises(G2PRegistryException):
            validate([row("REL_FATHER", "NO_CHANGE", "r1"), row("REL_FATHER")])

    def test_father_mother_and_two_spouses_pass_and_nothing_is_read(self):
        read = validate([row("REL_FATHER"), row("REL_MOTHER"), row("REL_SPOUSE"), row("REL_SPOUSE")])
        read.assert_not_awaited()

    def test_without_the_key_in_the_form_there_is_no_rule(self):
        rf.set_sections_for_tests(rf.DA_REGISTER_ID, [("Family", table(once=None), True)])
        try:
            service = dep.G2PRegisterDomainServiceDependent.__new__(dep.G2PRegisterDomainServiceDependent)
            asyncio.run(service.validate_domain_attributes([row("REL_FATHER"), row("REL_FATHER")]))
        finally:
            rf.set_sections_for_tests(rf.DA_REGISTER_ID, None)


class ChangeRequestTests(unittest.TestCase):
    """A change request carries the rows that change; the DA's saved rows are read."""

    STORED = {"r1": "REL_FATHER", "r2": "REL_SON"}

    def test_adding_a_second_father_is_refused(self):
        with self.assertRaises(G2PRegistryException) as ctx:
            validate([row("REL_FATHER")], target="da-1", stored=self.STORED)
        self.assertIn("Edit the Father already in the list instead of adding another.", str(ctx.exception))

    def test_the_saved_rows_of_the_da_of_the_request_are_read(self):
        read = validate([row("REL_MOTHER")], target="da-1", stored=self.STORED)
        read.assert_awaited_once_with("da-1")

    def test_swapping_father_to_mother_and_adding_a_father_passes(self):
        validate([row("REL_MOTHER", "UPDATE", "r1"), row("REL_FATHER")], target="da-1", stored=self.STORED)

    def test_deleting_the_father_and_adding_another_passes(self):
        validate([row("REL_FATHER")], target="da-1", stored=self.STORED, deleted={"r1"})

    def test_an_update_of_the_name_alone_passes(self):
        validate([{"edit_action": "UPDATE", "internal_record_id": "r1", "member_name": "New name"}],
                 target="da-1", stored=self.STORED)

    def test_changing_the_son_to_a_father_is_refused(self):
        with self.assertRaises(G2PRegistryException):
            validate([row("REL_FATHER", "UPDATE", "r2")], target="da-1", stored=self.STORED)


class SavedDuplicateTests(unittest.TestCase):
    """A DA saved with two Fathers before the rule is not locked."""

    STORED = {"r1": "REL_FATHER", "r2": "REL_FATHER", "r3": "REL_SON"}

    def test_other_changes_and_removing_one_pass(self):
        validate([row("REL_DAUGHTER", "UPDATE", "r3")], target="da-1", stored=self.STORED)
        validate([], target="da-1", stored=self.STORED, deleted={"r2"})
        validate([row("REL_MOTHER")], target="da-1", stored=self.STORED)

    def test_a_third_father_is_refused(self):
        with self.assertRaises(G2PRegistryException):
            validate([row("REL_FATHER")], target="da-1", stored=self.STORED)


class WorkerPathTests(unittest.TestCase):
    def test_without_a_change_request_target_only_the_rows_sent_are_counted(self):
        # A change request made by the platform's worker does not pass ChangeTargetMixin:
        # its rows are counted on their own, so one Father passes. No dependents come that way today.
        read = validate([row("REL_FATHER")])
        read.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
