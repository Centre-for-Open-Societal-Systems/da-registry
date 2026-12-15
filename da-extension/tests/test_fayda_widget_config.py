"""Fayda ID (FAN) on the DA and Staff forms (DA-590): the form keeps digits only,
so a FAN typed or pasted the way the card prints it ("1234 5678 9012 3456",
or with dashes) is accepted, and the pattern still needs exactly 16 digits, as
the API does (validation_rules.FAYDA_FAN_PATTERN).

Reads the repository files only.
"""

import json
import pathlib
import re
import unittest

from test_staff_register import IDENTITY, widget

ROOT = pathlib.Path(__file__).resolve().parents[2]
META = ROOT / "da-extension" / "src" / "openg2p_registry_da_extension" / "meta_data"
SECTIONS_SQL = (META / "register-metadata" / "g2p_register_sections.sql").read_text()


def da_identity_section() -> dict:
    line = next(line for line in SECTIONS_SQL.splitlines() if "'da_identity_section_01'" in line)
    values = re.findall(r"'((?:[^']|'')*)'", line)
    return json.loads(next(v for v in values if v.startswith("{")).replace("''", "'"))


def fayda_widget(section: dict) -> dict:
    def walk(node):
        if isinstance(node, dict):
            yield node
            for value in node.values():
                yield from walk(value)
        elif isinstance(node, list):
            for value in node:
                yield from walk(value)

    return next(node for node in walk(section) if node.get("widget-id") == "foundational_id")


class FaydaWidgetTests(unittest.TestCase):
    def check(self, config: dict) -> None:
        self.assertEqual(config["widget-data-validation"]["pattern"], "^[0-9]{16}$")
        self.assertEqual(config["widget-data-format"]["characterType"], "numeric")
        # 16 digits and three separators, so a pasted card number is not cut before the separators are dropped.
        self.assertGreaterEqual(config["widget-data-validation"]["maxLength"], 19)

    def test_the_da_form_keeps_digits_only_and_needs_16(self):
        config = fayda_widget(da_identity_section())
        self.check(config)
        # zz-oan/20_readable_text.sql rewrites this message by its exact text.
        self.assertEqual(config["widget-data-validation"]["patternMessage"], "Fayda ID (FAN) must be exactly 16 digits")

    def test_no_da_overlay_changes_the_widget(self):
        for path in sorted((META / "zz-oan").glob("*.sql")):
            with self.subTest(path=path.name):
                self.assertNotIn("foundational_id", path.read_text())

    def test_the_staff_form_keeps_digits_only_and_needs_16(self):
        self.check(widget(IDENTITY, "foundational_id"))


if __name__ == "__main__":
    unittest.main()
