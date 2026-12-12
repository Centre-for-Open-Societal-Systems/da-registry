"""A Spouse among the family members / dependents only while the DA is
Married, and a DA with a Spouse stays Married (DA-602): on a form save of
either section and on submit (intake guard), on a change request of the list
(dependents service) and of the marital status (DA service).

Imports openg2p_registry_core, so it runs in the container.
"""

import asyncio
import importlib
import pathlib
import re
import sys
import unittest
from unittest import mock

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_da_extension.register_domain.services import g2p_register_domain_service_dependent as dep
from openg2p_registry_da_extension.register_domain.services import required_fields as rf
from openg2p_registry_da_extension.register_domain.services.change_target import change_deleted, change_target
from openg2p_registry_da_extension.register_domain.services.g2p_register_domain_service_da import (
    G2PRegisterDomainServiceDA as Service,
)

ROOT = pathlib.Path(__file__).resolve().parents[2]
METADATA = (ROOT / "da-extension/src/openg2p_registry_da_extension/meta_data/zz-oan/90_dependents.sql").read_text()
RULE = {"REL_SPOUSE": ["MARRIED"]}
DEPENDENT_REGISTER = "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fb0"


def table(rule=RULE) -> dict:
    column = {"widget": "select", "column-key": "relationship", "widget-data-path": "relationship",
              dep.ONCE_KEY: ["REL_FATHER", "REL_MOTHER"]}
    if rule is not None:
        column[dep.MARITAL_KEY] = rule
    return {"panels": [{"widgets": [{"widget": "dialog-table", "widget-data-path": "dep.records",
                                      "widget-data-columns": [column]}]}]}


IDENTITY = {"panels": [{"widgets": [{"widget": "select", "widget-id": "marital_status",
                                     "widget-data-path": "reg.marital_status"}]}]}
SECTIONS = [("Personal details", IDENTITY, False), ("Family members / dependents", table(), True)]


def row(relationship, action="ADD", row_id="", **more) -> dict:
    return {"edit_action": action, "internal_record_id": row_id, "member_name": "Name",
            "relationship": relationship, **more}


class RuleTests(unittest.TestCase):
    def test_the_form_states_spouse_needs_married(self):
        self.assertEqual(dep.marital_rule(SECTIONS), RULE)
        self.assertIn("'oan-marital-status-for', jsonb_build_object('REL_SPOUSE', jsonb_build_array('MARRIED'))", METADATA)
        doc = (ROOT / "docs/da-services-staff-api.md").read_text()
        relationships = next(l for l in doc.splitlines() if l.startswith("| `relationship` (dependents)"))
        statuses = next(l for l in doc.splitlines() if l.startswith("| `marital_status` |"))
        self.assertIn("`REL_SPOUSE`", relationships)
        self.assertIn("`MARRIED`", statuses)

    def test_without_the_key_there_is_no_rule(self):
        self.assertEqual(dep.marital_rule([("Family", table(rule=None), True)]), {})

    def test_a_spouse_is_refused_unless_married(self):
        for status, now in (("SINGLE", "it is Single"), ("DIVORCED", "it is Divorced"), (None, "it is not filled in"),
                            ("", "it is not filled in")):
            with self.subTest(status=status):
                self.assertEqual(
                    dep.relationship_problem([], ["REL_SON", "REL_SPOUSE"], status, RULE),
                    "Family members / dependents: a Spouse can be added only when the marital status is Married "
                    f"({now}). Set the marital status in the personal details first, or choose another relationship.",
                )
        self.assertIsNone(dep.relationship_problem([], ["REL_SPOUSE"], "MARRIED", RULE))
        self.assertIsNone(dep.relationship_problem([], ["REL_SPOUSE"], "Married", RULE))
        self.assertIsNone(dep.relationship_problem([], ["REL_SON", "REL_FATHER"], "SINGLE", RULE))

    def test_a_spouse_saved_before_the_rule_does_not_lock_the_list(self):
        self.assertIsNone(dep.relationship_problem(["REL_SPOUSE"], ["REL_SPOUSE", "REL_SON"], "SINGLE", RULE))
        self.assertIsNotNone(dep.relationship_problem(["REL_SPOUSE"], ["REL_SPOUSE", "REL_SPOUSE"], "SINGLE", RULE))

    def test_a_status_other_than_married_is_refused_with_a_spouse(self):
        for status in ("SINGLE", "WIDOWED", None, ""):
            with self.subTest(status=status):
                self.assertEqual(
                    dep.marital_status_problem(status, ["REL_SON", "REL_SPOUSE"], RULE),
                    "Marital status: the family members / dependents list has a Spouse, so the marital status "
                    "must be Married. Remove the Spouse from the list first.",
                )
        self.assertIsNone(dep.marital_status_problem("MARRIED", ["REL_SPOUSE"], RULE))
        self.assertIsNone(dep.marital_status_problem("SINGLE", ["REL_SON"], RULE))


def change_list(records, stored=None, marital="SINGLE", deleted=frozenset()):
    """A change request of the family members list of DA da-1."""
    rf.set_sections_for_tests(rf.DA_REGISTER_ID, SECTIONS)
    target_token, deleted_token = change_target.set("da-1"), change_deleted.set(frozenset(deleted))
    status = mock.AsyncMock(return_value=marital)
    try:
        with mock.patch.object(dep, "_stored_relationships", mock.AsyncMock(return_value=dict(stored or {}))), \
                mock.patch.object(dep, "_stored_marital_status", status):
            service = dep.G2PRegisterDomainServiceDependent.__new__(dep.G2PRegisterDomainServiceDependent)
            asyncio.run(service.validate_domain_attributes(records))
    finally:
        change_deleted.reset(deleted_token)
        change_target.reset(target_token)
        rf.set_sections_for_tests(rf.DA_REGISTER_ID, None)
    return status


class ListChangeRequestTests(unittest.TestCase):
    def test_adding_a_spouse_to_a_da_who_is_not_married_is_refused(self):
        with self.assertRaises(G2PRegistryException) as ctx:
            change_list([row("REL_SPOUSE")], stored={"r1": "REL_SON"})
        self.assertIn("a Spouse can be added only when the marital status is Married (it is Single)", str(ctx.exception))

    def test_changing_a_son_to_a_spouse_is_refused(self):
        with self.assertRaises(G2PRegistryException):
            change_list([row("REL_SPOUSE", "UPDATE", "r1")], stored={"r1": "REL_SON"})

    def test_a_married_da_may_add_a_spouse(self):
        status = change_list([row("REL_SPOUSE")], stored={"r1": "REL_SON"}, marital="MARRIED")
        status.assert_awaited_once_with("da-1")

    def test_other_rows_do_not_read_the_marital_status(self):
        status = change_list([row("REL_DAUGHTER")], stored={"r1": "REL_SON"})
        status.assert_not_awaited()

    def test_a_spouse_saved_before_the_rule_does_not_block_other_changes(self):
        change_list([row("REL_SPOUSE", "UPDATE", "r1", member_name="New name"), row("REL_SON")],
                    stored={"r1": "REL_SPOUSE"})


def change_identity(record, stored_status, relationships):
    """A change request of the personal details of DA da-1."""
    token = change_target.set("da-1")
    rows = mock.AsyncMock(return_value={f"r{i}": r for i, r in enumerate(relationships)})
    try:
        with mock.patch.object(Service, "_stored_values", mock.AsyncMock(return_value={"marital_status": stored_status})), \
                mock.patch.object(dep, "_stored_relationships", rows):
            asyncio.run(Service._validate_marital_status_with_spouse(record, SECTIONS))
    finally:
        change_target.reset(token)
    return rows


class MaritalStatusChangeRequestTests(unittest.TestCase):
    def test_leaving_married_with_a_spouse_is_refused(self):
        for status in ("SINGLE", "DIVORCED", None, ""):
            with self.subTest(status=status):
                with self.assertRaises(G2PRegistryException) as ctx:
                    change_identity({"marital_status": status}, "MARRIED", ["REL_SPOUSE", "REL_SON"])
                self.assertIn("Marital status: the family members / dependents list has a Spouse", str(ctx.exception))

    def test_leaving_married_without_a_spouse_passes(self):
        rows = change_identity({"marital_status": "SINGLE"}, "MARRIED", ["REL_SON"])
        rows.assert_awaited_once_with("da-1")

    def test_an_unchanged_status_reads_no_rows(self):
        # A section is sent whole: a DA saved before the rule is not locked.
        rows = change_identity({"marital_status": "SINGLE", "first_name": "Abebe"}, "SINGLE", ["REL_SPOUSE"])
        rows.assert_not_awaited()

    def test_a_change_without_the_status_or_outside_a_change_request_is_not_checked(self):
        rows = change_identity({"first_name": "Abebe"}, "MARRIED", ["REL_SPOUSE"])
        rows.assert_not_awaited()
        read = mock.AsyncMock()
        with mock.patch.object(Service, "_stored_values", read):
            asyncio.run(Service._validate_marital_status_with_spouse({"marital_status": "SINGLE"}, SECTIONS))
        read.assert_not_awaited()


class IntakeGuardTests(unittest.IsolatedAsyncioTestCase):
    """A form save of either section, and the submit."""

    @classmethod
    def setUpClass(cls):
        sys.modules.setdefault("openg2p_registry_extensions", importlib.import_module("openg2p_registry_da_extension"))
        cls.guard = importlib.import_module("openg2p_registry_da_extension.register_domain.services.da_intake_guard")

    def service(self, parent=None, saved=()):
        svc = self.guard.DAIntakeFormDataService.__new__(self.guard.DAIntakeFormDataService)
        self.identity = mock.Mock(section_ui_schema=IDENTITY, section_id="id", is_list=False,
                                  section_register_id=rf.DA_REGISTER_ID, section_description="Personal details")
        self.family = mock.Mock(section_ui_schema=table(), section_id="dep", is_list=True,
                                section_register_id=DEPENDENT_REGISTER, section_description="Family members")
        svc._records_for_validation = staticmethod(
            lambda records: [r for r in (records or []) if (r or {}).get("edit_action") != "DELETE"])
        svc._parent_record = mock.AsyncMock(return_value=dict(parent or {}))
        svc._get_submission_or_error = mock.AsyncMock(return_value=mock.Mock(form_id="f1", submission_id="sub"))
        svc._get_form_sections = mock.AsyncMock(return_value=[self.identity, self.family])
        svc._resolve_intake_form_class = mock.AsyncMock(return_value=object)
        svc._get_intake_rows = mock.AsyncMock(
            return_value={f"r{i}": mock.Mock(relationship=r) for i, r in enumerate(saved)})
        return svc

    async def save(self, svc, section, records):
        await svc._check_spouse_and_marital_status("sub", section, records, None, rf.DA_REGISTER_ID)

    async def test_saving_a_spouse_while_not_married_is_refused(self):
        svc = self.service(parent={"marital_status": "SINGLE"})
        with self.assertRaises(G2PRegistryException) as ctx:
            await self.save(svc, self.family, [row("REL_SON"), row("REL_SPOUSE")])
        self.assertIn("a Spouse can be added only when the marital status is Married (it is Single)", str(ctx.exception))

    async def test_saving_a_spouse_while_married_passes_and_a_deleted_spouse_does_not_count(self):
        await self.save(self.service(parent={"marital_status": "MARRIED"}), self.family, [row("REL_SPOUSE")])
        svc = self.service(parent={"marital_status": "SINGLE"})
        await self.save(svc, self.family, [row("REL_SPOUSE", "DELETE", "r1"), row("REL_SON")])
        svc._parent_record.assert_not_awaited()

    async def test_saving_a_status_other_than_married_with_a_saved_spouse_is_refused(self):
        svc = self.service(saved=("REL_SON", "REL_SPOUSE"))
        with self.assertRaises(G2PRegistryException) as ctx:
            await self.save(svc, self.identity, [{"edit_action": "UPDATE", "internal_record_id": "x", "marital_status": "SINGLE"}])
        self.assertIn("Marital status: the family members / dependents list has a Spouse", str(ctx.exception))
        svc._resolve_intake_form_class.assert_awaited_once_with(DEPENDENT_REGISTER, None)

    async def test_saving_married_or_without_a_spouse_passes(self):
        await self.save(self.service(saved=("REL_SPOUSE",)), self.identity, [{"marital_status": "MARRIED"}])
        await self.save(self.service(saved=("REL_SON",)), self.identity, [{"marital_status": "SINGLE"}])
        svc = self.service(saved=("REL_SPOUSE",))
        await self.save(svc, self.identity, [{"first_name": "Abebe"}])
        svc._get_form_sections.assert_not_awaited()

    def test_the_submit_checks_both_sections(self):
        payloads = {"dep": mock.Mock(records=[row("REL_SPOUSE")])}
        sections = [mock.Mock(section_ui_schema=IDENTITY, section_id="id", is_list=False),
                    mock.Mock(section_ui_schema=table(), section_id="dep", is_list=True)]
        with self.assertRaises(G2PRegistryException) as ctx:
            self.guard.DAIntakeFormDataService._check_spouse_at_submit(sections, payloads, {"marital_status": None})
        self.assertIn("Cannot submit for approval. Family members / dependents: a Spouse can be added only", str(ctx.exception))
        self.guard.DAIntakeFormDataService._check_spouse_at_submit(sections, payloads, {"marital_status": "MARRIED"})

    def test_save_and_submit_call_the_checks(self):
        text = pathlib.Path(sys.modules["openg2p_registry_da_extension.register_domain.services.required_fields_mixin"].__file__).read_text()
        self.assertRegex(text, r"await self\._check_spouse_and_marital_status\([^)]*\)\n\s+result = await super\(\)\.save_intake")
        self.assertIn("self._check_spouse_at_submit(sections, payloads, parent)", text)
        self.assertTrue(re.search(r"_check_spouse_at_submit.*\n.*_check_contacts_at_submit", text))


if __name__ == "__main__":
    unittest.main()
