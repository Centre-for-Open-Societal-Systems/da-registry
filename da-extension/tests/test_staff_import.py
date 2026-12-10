"""Staff file import (CSV / XLSX): its configuration, its template and its sheet.

Reads the repository files only, so it runs on a bare host. What the import
does with a row is in test_staff_import_enricher.py.
"""

import ast
import csv
import html
import pathlib
import re
import unittest
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / "da-extension" / "src" / "openg2p_registry_da_extension"
SQL = (SRC / "meta_data" / "zz-staff" / "20_staff_import.sql").read_text()
TEMPLATE = (SRC / "templates" / "import_file_to_openg2p_staff.json.j2").read_text()
ENRICHER = (SRC / "ingestion_pipeline" / "enricher_services" / "g2p_staff_enricher_services.py").read_text()
SHEETS = ROOT / "import-templates"

STAFF = "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10"
FORM = "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a11"
MODEL = "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a21"
DA_MODEL = "6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fb2"


def aliases() -> dict[str, tuple]:
    """COLUMN_ALIASES of the enricher, read from its source (no platform import)."""
    for node in ast.walk(ast.parse(ENRICHER)):
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "COLUMN_ALIASES":
            return ast.literal_eval(node.value)
    raise AssertionError("COLUMN_ALIASES not found")


class ConfigurationTests(unittest.TestCase):
    def test_the_import_is_offered_on_the_staff_form(self):
        self.assertIn(f"'{STAFF}','{FORM}','{MODEL}','Staff Import','Staff from a CSV or Excel (.xlsx) file'", SQL)

    def test_it_has_a_data_model_of_its_own(self):
        self.assertIn(f"('{MODEL}','STAFF_IMPORT_FILE','$.data_model=>^STAFF_IMPORT_FILE$'", SQL)
        self.assertNotIn(DA_MODEL, SQL)
        self.assertNotIn("6f1c2d8e", SQL)

    def test_a_row_goes_to_the_staff_enricher_and_the_staff_template(self):
        pattern = re.search(r"\('7a2d[^']+4a23','([^']+)','([^']+)','([^']+)',NULL,NULL,'([^']+)',NULL,'\$\.body','(\w+)'\)", SQL)
        self.assertEqual(pattern.groups(), (MODEL, STAFF, FORM, "$.headers.sender_id=>^Staff Portal$", "StaffImportFileEnricherService"))
        self.assertIn(f"('IN-TMPL-STAFF-IMPORT','{STAFF}','{MODEL}','7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a20'", SQL)
        self.assertIn("'7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a20','import_file_to_openg2p_staff.json.j2','templates'", SQL)
        exported = (SRC / "ingestion_pipeline" / "enricher_services" / "__init__.py").read_text()
        self.assertIn("StaffImportFileEnricherService", exported)

    def test_every_statement_can_run_again(self):
        self.assertEqual(SQL.count("INSERT INTO"), SQL.count("ON CONFLICT"))

    def test_the_da_import_is_as_it_was(self):
        da = (SRC / "meta_data" / "registry-configurations" / "g2p_registry_import_file_configurations.sql").read_text()
        self.assertIn("'DA Import'", da)
        self.assertNotIn("Staff", da)
        rules = (SRC / "meta_data" / "registry-inbound-message-rules" / "incoming_model_semantic_patterns.sql").read_text()
        self.assertNotIn("Staff", rules.replace("Staff Portal", ""))


class TemplateTests(unittest.TestCase):
    def test_the_row_is_split_into_the_sections_of_the_staff_form(self):
        self.assertEqual(re.findall(r'^  "(\w+)": \[', TEMPLATE, re.M), ["staff_identity", "staff_contact", "staff_service"])
        register = (SRC / "meta_data" / "zz-staff" / "10_staff_register.sql").read_text()
        for mnemonic in ("staff_identity", "staff_contact", "staff_service"):
            self.assertIn(f"'{mnemonic}'", register)

    def test_the_department_and_the_designation_go_to_the_record(self):
        service = TEMPLATE[TEMPLATE.index('"staff_service"'):]
        self.assertEqual(re.findall(r'"(\w+)": \{\{', service)[:4], ["department", "position", "joined_date", "reports_to"])

    def test_the_work_location_goes_with_the_designation(self):
        # One section holds both (10_staff_register.sql), so a key for a section of its own must not come back.
        service = TEMPLATE[TEMPLATE.index('"staff_service"'):]
        self.assertEqual(
            re.findall(r'"(\w+)": \{\{', service)[4:],
            ["geo_lowest_level_value_id", "geo_code_hierarchy_json", "region_name", "zone_name", "woreda_name", "kebele_name",
             "region_code", "zone_code", "woreda_code", "kebele_code", "source"],
        )
        self.assertNotIn("staff_location", TEMPLATE)

    def test_no_field_of_a_development_agent_is_sent(self):
        for name in ("specialisation", "passout_year", "education_level", "upstream_reference"):
            self.assertNotIn(name, TEMPLATE)
        self.assertEqual(re.findall(r'"da_\w+"', TEMPLATE), [])

    def test_every_field_the_template_sends_is_one_the_enricher_builds(self):
        sent = set(re.findall(r"f\('(\w+)'\)", TEMPLATE))
        built = set(re.findall(r'^        "(\w+)":', ENRICHER, re.M)) | {"region_code", "zone_code", "woreda_code", "kebele_code"}
        self.assertEqual(sent - built, set())


class SheetTests(unittest.TestCase):
    HEADERS = next(csv.reader((SHEETS / "Staff_Import_Template.csv").read_text().splitlines()))

    def test_the_sheet_has_the_staff_columns(self):
        self.assertEqual(self.HEADERS[13:17], ["Department", "Designation", "Joining Date", "Reports To (Staff ID)"])
        self.assertEqual(self.HEADERS[-4:], ["Region", "Zone", "Woreda", "Kebele"])
        for column in ("Position", "Specialisation", "Education Level", "Passout Year (EC)", "Reports To (DA ID)"):
            self.assertNotIn(column, self.HEADERS)

    def test_every_column_of_the_sheet_is_read(self):
        known = {alias for names in aliases().values() for alias in names}
        self.assertEqual([h for h in self.HEADERS if h.lower() not in known], [])
        self.assertEqual(len(self.HEADERS), len(aliases()))

    def test_the_old_word_is_still_read(self):
        self.assertEqual(aliases()["position"], ("designation", "position"))

    def test_the_excel_sheet_has_the_same_columns_the_lists_and_the_notes(self):
        with zipfile.ZipFile(SHEETS / "Staff_Import_Template.xlsx") as book:
            names = re.findall(r'<sheet [^>]*name="([^"]+)"', book.read("xl/workbook.xml").decode())
            first = book.read("xl/worksheets/sheet1.xml").decode()
            parts = [book.read(name).decode() for name in book.namelist() if name.startswith("xl/") and name.endswith(".xml")]
        strings = {html.unescape(text) for part in parts for text in re.findall(r"<t[^>]*>([^<]*)</t>", part)}
        self.assertEqual(names, ["Staff", "Lists", "How to fill"])
        for header in self.HEADERS:
            self.assertIn(header, strings)
        for value in ("Bureau Head", "Minister", "Finance Executive Office", "Farmer Training Centre"):
            self.assertIn(value, strings)
        self.assertEqual(first.count('<dataValidation '), 5)  # Salutation, Gender, Marital Status, Department, Designation

    def test_the_da_sheet_did_not_get_the_staff_columns(self):
        header = (SHEETS / "DA_Import_Template.csv").read_text().splitlines()[0].split(",")
        self.assertNotIn("Department", header)
        self.assertIn("Reports To (DA ID)", header)


if __name__ == "__main__":
    unittest.main()
