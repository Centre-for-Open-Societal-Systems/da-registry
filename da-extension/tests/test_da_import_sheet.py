"""The DA import sheet (import-templates/DA_Import_Template.csv and .xlsx),
as of 16 Dec 2026:

- no column for a person who reports to someone of another place: that is
  given on the form only, with its reason (decided 16 Dec 2026), and the notes
  say so;
- Grandfather Name is required, as on the form
  (97g_grandfather_name_required.sql); Salutation stays optional;
- the notes say who a person may report to and where an executive officer
  works, and the drop-downs offer what the form offers.
"""

import csv
import html
import pathlib
import re
import unittest
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SHEETS = ROOT / "import-templates"
SRC = ROOT / "da-extension" / "src" / "openg2p_registry_da_extension"
ENRICHER = (SRC / "ingestion_pipeline" / "enricher_services" / "g2p_da_enricher_services.py").read_text()

COLUMNS = [
    "Salutation", "Name", "Father Name", "Grandfather Name", "Fayda ID", "Gender", "Marital Status",
    "Month of Birth (EC)", "Year of Birth (EC)", "Phone Number", "Telegram Number", "Alternate Number", "Email",
    "Education Level", "Specialisation", "Designation", "Joining Date", "Passout Year (EC)",
    "Region", "Zone", "Woreda", "Kebele", "Reports To (DA ID)",
]


def csv_rows():
    return list(csv.reader((SHEETS / "DA_Import_Template.csv").read_text().splitlines()))


def cells(sheet_xml: str) -> dict:
    """{"A1": text} of a sheet written with inline strings."""
    found = {}
    for ref, body in re.findall(r'<c r="([A-Z]+\d+)"[^>]*?(?:/>|>(.*?)</c>)', sheet_xml, re.S):
        text = "".join(re.findall(r"<t[^>]*>(.*?)</t>", body or "", re.S))
        if text:
            found[ref] = html.unescape(text)
    return found


def book():
    with zipfile.ZipFile(SHEETS / "DA_Import_Template.xlsx") as archive:
        return archive.read("xl/worksheets/sheet1.xml").decode(), archive.read("xl/worksheets/sheet2.xml").decode()


def letter(index: int) -> str:
    return chr(ord("A") + index)


def lists(sheet_xml: str) -> dict:
    """{"A2:A5000": '"Mr,Mrs"'} of the sheet's drop-downs."""
    return dict(re.findall(r'<dataValidation sqref="([A-Z0-9:]+)"[^>]*type="list"[^>]*><formula1>(.*?)</formula1>',
                           sheet_xml))


class ColumnTests(unittest.TestCase):
    def test_the_csv_has_the_columns_it_had(self):
        self.assertEqual(csv_rows()[0], COLUMNS)
        self.assertEqual(len(COLUMNS), 23)

    def test_the_excel_sheet_has_the_same_columns(self):
        sheet, _ = book()
        found = cells(sheet)
        self.assertEqual([found.get(f"{letter(i)}1") for i in range(len(COLUMNS))], COLUMNS)
        self.assertIn('<dimension ref="A1:W5000"/>', sheet)
        self.assertNotIn("X1", found)

    def test_every_column_is_read_by_the_import(self):
        aliases = set(re.findall(r'"([^"]+)"', ENRICHER.split("COLUMN_ALIASES = {", 1)[1].split("\n}", 1)[0]))
        for column in COLUMNS:
            with self.subTest(column=column):
                self.assertIn(column.lower(), aliases)

    def test_no_column_gives_a_reason_for_another_place(self):
        sheet, _ = book()
        for text in (" ".join(csv_rows()[0]), " ".join(cells(sheet).values()), ENRICHER.split("COLUMN_ALIASES = {", 1)[1].split("\n}", 1)[0]):
            self.assertNotIn("another place", text.lower())
            self.assertNotIn("reason", text.lower())


class ExampleRowTests(unittest.TestCase):
    def test_the_example_row_fills_every_required_column(self):
        header, row = csv_rows()[:2]
        example = dict(zip(header, row))
        for column in ("Name", "Father Name", "Grandfather Name", "Fayda ID", "Gender",
                       "Year of Birth (EC)", "Phone Number", "Email", "Designation", "Reports To (DA ID)"):
            with self.subTest(column=column):
                self.assertTrue(example[column].strip())
        self.assertRegex(example["Reports To (DA ID)"], r"^DA-\d{10}$")

    def test_the_excel_example_row_is_the_csv_s(self):
        sheet, _ = book()
        found = cells(sheet)
        header, row = csv_rows()[:2]
        self.assertEqual([found.get(f"{letter(i)}2", "") for i in range(len(header))], row)


class DropDownTests(unittest.TestCase):
    def test_the_salutations_and_genders_of_the_form(self):
        sheet, _ = book()
        found = lists(sheet)
        self.assertEqual(found.get("A2:A5000"), '"Mr,Mrs,Miss,Ms,Dr"')
        self.assertEqual(found.get("F2:F5000"), '"Male,Female,Other"')

    def test_the_other_lists_are_as_they_were(self):
        sheet, _ = book()
        found = lists(sheet)
        self.assertEqual(found.get("G2:G5000"), '"Single,Married,Widowed,Divorced,Separated"')
        self.assertEqual(found.get("N2:N5000"), '"Certificate,Diploma,Degree,Masters"')
        self.assertEqual(found.get("P2:P5000"),
                         '"Development Agent,Senior DA,Supervisor,Communication officer,Executive officer,Admin"')
        self.assertIn('<dataValidations count="7">', sheet)


class NotesTests(unittest.TestCase):
    def setUp(self):
        _, how_to = book()
        found = cells(how_to)
        rows = sorted({int(re.sub(r"\D", "", ref)) for ref in found})
        self.notes = {found.get(f"A{n}", ""): found.get(f"B{n}", "") for n in rows}

    def test_grandfather_name_is_required_salutation_is_not(self):
        required = self.notes["Required"]
        self.assertTrue(required.startswith("Name, Father Name, Grandfather Name, Fayda ID, Gender,"), required)
        self.assertIn("Salutation and Marital Status are optional.", required)

    def test_the_required_columns_have_the_required_heading(self):
        sheet, _ = book()
        for ref, name in (("D1", "Grandfather Name"), ("B1", "Name")):
            self.assertIn(f'<c r="{ref}" s="3" t="inlineStr"><is><t>{name}</t></is></c>', sheet)
        self.assertIn('<c r="A1" s="2" t="inlineStr"><is><t>Salutation</t></is></c>', sheet)

    def test_an_executive_officer_works_in_a_zone(self):
        location = self.notes["Location"]
        self.assertIn("Supervisor: Region, Zone and Woreda", location)
        self.assertIn("Executive officer: Region and Zone", location)
        self.assertNotIn("Supervisor and Executive officer", location)

    def test_who_a_person_may_report_to(self):
        rule = self.notes["Reports To (DA ID)"]
        self.assertIn("a higher designation", rule)
        self.assertIn("same Woreda", rule)
        self.assertIn("same Zone", rule)

    def test_someone_of_another_place_is_registered_on_the_form(self):
        rule = self.notes["Reports To (DA ID)"]
        self.assertIn("another Woreda or Zone", rule)
        self.assertIn("on the form", rule)
        self.assertIn("reason", rule)
        self.assertNotIn("Reports To From Another Place", " ".join(self.notes))
        self.assertNotIn("Reports To Reason", " ".join(self.notes))

    def test_the_example_row_is_said_to_be_an_example(self):
        self.assertIn("Row 2 is an example", " ".join(self.notes.values()))

    def test_the_lists_note_says_which_salutation_goes_with_which_gender(self):
        self.assertIn("Mr with Male", self.notes["Lists"])
        self.assertIn("Dr, or no salutation, with any gender", self.notes["Lists"])


if __name__ == "__main__":
    unittest.main()
