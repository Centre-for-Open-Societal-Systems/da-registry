"""Names take up to 100 characters, on the form and in the API: the three
names of a DA and of a staff member (DA-599) and a family member's name
(DA-600, was 300).

Imports openg2p_registry_core, so it runs in the container.
"""

import json
import pathlib
import re
import unittest

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_da_extension.register_domain.services import g2p_register_domain_service_dependent as dep
from openg2p_registry_da_extension.register_domain.services import g2p_register_domain_service_staff as staff
from openg2p_registry_da_extension.register_domain.services.g2p_register_domain_service_da import (
    G2PRegisterDomainServiceDA as Service,
)
from openg2p_registry_da_extension.register_domain.services.validation_rules import NAME_MAX_LENGTH

META = pathlib.Path(dep.__file__).resolve().parents[2] / "meta_data"
NAMES = ("first_name", "middle_name", "last_name")


def da_identity() -> dict:
    sql = (META / "register-metadata" / "g2p_register_sections.sql").read_text()
    text = re.search(r"'da_identity_section_01',.*?,'(\{.*?\})','", sql).group(1)
    return json.loads(text.replace("''", "'"))


def widgets(node):
    if isinstance(node, dict):
        if "widget-id" in node:
            yield node
        for value in node.values():
            yield from widgets(value)
    elif isinstance(node, list):
        for value in node:
            yield from widgets(value)


def message(error) -> str:
    return str(getattr(error, "message", None) or error)


class LimitTests(unittest.TestCase):
    def test_the_limit_is_100(self):
        self.assertEqual(NAME_MAX_LENGTH, 100)
        self.assertEqual(staff.NAME_MAX_LENGTH, 100)


class DaNameTests(unittest.TestCase):
    def test_exactly_100_is_accepted(self):
        record = {field: "a" * 100 for field in NAMES}
        Service._validate_names(record)
        self.assertEqual(len(record["first_name"]), 100)

    def test_101_is_refused_with_a_message_that_says_what_to_do(self):
        for field, label in (("first_name", "Name"), ("middle_name", "Father's name"),
                             ("last_name", "Grandfather's name")):
            with self.subTest(field=field):
                with self.assertRaises(G2PRegistryException) as ctx:
                    Service._validate_names({field: "a" * 101})
                self.assertEqual(message(ctx.exception), f"{label}: use 100 characters or fewer (this one has 101).")

    def test_the_form_states_the_same_limit(self):
        found = {w["widget-id"]: w for w in widgets(da_identity()) if w["widget-id"] in NAMES}
        self.assertEqual(set(found), set(NAMES))
        for field, widget in found.items():
            with self.subTest(field=field):
                self.assertEqual(widget["widget-data-validation"]["maxLength"], NAME_MAX_LENGTH)


class StaffNameTests(unittest.TestCase):
    def test_101_is_refused_and_100_accepted(self):
        record = {"first_name": "a" * 100}
        staff.G2PRegisterDomainServiceStaff._validate_names(record)
        with self.assertRaises(G2PRegistryException) as ctx:
            staff.G2PRegisterDomainServiceStaff._validate_names({"last_name": "a" * 101})
        self.assertEqual(message(ctx.exception), "Grandfather's name: use 100 characters or fewer (this one has 101).")

    def test_the_form_states_the_same_limit(self):
        from test_staff_register import IDENTITY, widget

        for field in NAMES:
            with self.subTest(field=field):
                self.assertEqual(widget(IDENTITY, field)["widget-data-validation"]["maxLength"], staff.NAME_MAX_LENGTH)


class FamilyMemberNameTests(unittest.TestCase):
    def row(self, name: str) -> dict:
        return {"edit_action": "ADD", "member_name": name, "relationship": "REL_SON"}

    def test_exactly_100_is_accepted(self):
        record = self.row("a" * 100)
        dep._check(record)
        self.assertEqual(len(record["member_name"]), 100)

    def test_101_is_refused_with_a_message_that_says_what_to_do(self):
        with self.assertRaises(G2PRegistryException) as ctx:
            dep._check(self.row("a" * 101))
        self.assertEqual(message(ctx.exception), "Family member name: use 100 characters or fewer (this one has 101).")

    def test_spaces_inside_are_squeezed_before_counting(self):
        record = self.row("a" * 50 + "     " + "b" * 49)
        dep._check(record)
        self.assertEqual(len(record["member_name"]), 100)

    def test_the_form_states_the_same_limit(self):
        sql = (META / "zz-oan" / "90_dependents.sql").read_text()
        column = re.search(r"'column-key','member_name'.*?'maxLength', (\d+)\)", sql, re.S)
        self.assertEqual(int(column.group(1)), NAME_MAX_LENGTH)


if __name__ == "__main__":
    unittest.main()
