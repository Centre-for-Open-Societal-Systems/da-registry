"""The month and year of birth the forms show for a person without a full date are display only."""
import json
import unittest
from pathlib import Path

from openg2p_registry_da_extension.register_domain.services.choice_check import choice_fields
from openg2p_registry_da_extension.register_domain.services.required_fields import hidden_fields, problems

FIXTURES = Path(__file__).resolve().parents[2] / "ui" / "staff-ui" / "tests" / "fixtures"
PERSON = {"first_name": "Aster", "middle_name": "Abebe", "last_name": "Kebede", "gender": "FEMALE",
          "foundational_id": "1234567890123456"}
KNOWN = {"birth_date": None, "birth_month_ec": 4, "birth_year_ec": 1980}


class KnownBirthMonthAndYearTest(unittest.TestCase):
    def test_the_server_checks_are_as_before(self):
        for section in ("da_identity_section_01", "staff_identity_section_01"):
            schema = json.loads((FIXTURES / f"{section}.json").read_text(encoding="utf-8"))["section"]
            with self.subTest(section):
                # Not a Master Data list, and never emptied when a full date hides them.
                self.assertNotIn("birth_month_ec", choice_fields([(section, schema, False)]))
                self.assertEqual(hidden_fields(schema, {**PERSON, **KNOWN, "birth_date": "1988-01-05"}), [])
                # A year is enough for a record from an import; without one the full date is asked for.
                self.assertFalse(problems(schema, {**PERSON, **KNOWN}, absent_is_missing=True))
                self.assertIn("Date of birth", str(problems(schema, PERSON, absent_is_missing=True)))


if __name__ == "__main__":
    unittest.main()
