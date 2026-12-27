"""The DA form says "Designation" where it said "Position" (2 Dec 2026).

Only the words staff read change, the import sheet's column heading among
them; the field, the code list and its codes keep the name "position".
"""

import pathlib
import unittest
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / "da-extension" / "src" / "openg2p_registry_da_extension"
OAN = SRC / "meta_data" / "zz-oan"
SQL = (OAN / "97b_designation.sql").read_text()
WIDGETS = ROOT / "ui" / "staff-ui" / "overrides" / "src" / "oan" / "widgets"


class MetadataTests(unittest.TestCase):
    def test_the_form_the_record_page_and_the_list_say_designation(self):
        for before, after in (
            ('\'"widget-label": "Position"\'', '\'"widget-label": "Designation"\''),
            ('\'"panel-title": "Position"\'', '\'"panel-title": "Designation"\''),
            ('\'"section-title": "Position and reporting"\'', '\'"section-title": "Designation and reporting"\''),
            ('\'"display_label": "Position"\'', '\'"display_label": "Designation"\''),
        ):
            with self.subTest(text=before):
                self.assertIn(f"{before}, {after}", SQL)
        self.assertEqual(SQL.count('"display_label": "Designation"'), 2)  # the list columns and the filters
        self.assertIn("""'{"position": "Designation"}'::jsonb""", SQL)

    def test_only_the_da_register_is_changed_here(self):
        where = """WHERE "register_id" = (SELECT d."register_id" FROM "public"."g2p_register_definitions" d WHERE d."register_mnemonic" = 'DA')"""
        self.assertEqual(SQL.count(where), 2)
        self.assertEqual(SQL.count('UPDATE "public"."g2p_register_'), 2)

    def test_it_runs_after_the_files_that_write_the_old_word_and_before_the_dates(self):
        names = sorted(p.relative_to(OAN.parent).as_posix() for p in OAN.parent.rglob("*.sql"))
        self.assertGreater(names.index("zz-oan/97b_designation.sql"), names.index("zz-oan/85_position_and_reporting.sql"))
        self.assertLess(names.index("zz-oan/97b_designation.sql"), names.index("zz-staff/98_ethiopian_dates.sql"))

    def test_the_field_and_the_list_keep_their_names(self):
        statements = "\n".join(line for line in SQL.splitlines() if not line.lstrip().startswith("--"))
        for name in ("data-path", "attribute_id", "DA_POSITION", "widget-id"):
            self.assertNotIn(name, statements)
        template = (SRC / "templates" / "import_file_to_openg2p_da.json.j2").read_text()
        self.assertIn('"position": {{ f(\'position\') }}', template)


class ImportFileTests(unittest.TestCase):
    """The import sheet's column is "Designation"; a file made from the old sheet, with "Position", still loads."""

    def test_the_templates_name_the_column_designation(self):
        header = (ROOT / "import-templates" / "DA_Import_Template.csv").read_text().splitlines()[0].split(",")
        self.assertIn("Designation", header)
        self.assertNotIn("Position", header)
        self.assertEqual(header.index("Designation"), header.index("Specialisation") + 1)
        with zipfile.ZipFile(ROOT / "import-templates" / "DA_Import_Template.xlsx") as book:
            sheet = book.read("xl/worksheets/sheet1.xml").decode()
            how_to = book.read("xl/worksheets/sheet2.xml").decode()
        self.assertIn('<c r="P1" s="2" t="inlineStr"><is><t>Designation</t></is></c>', sheet)
        self.assertNotIn("osition", how_to)

    def test_the_import_reads_either_heading(self):
        enricher = (SRC / "ingestion_pipeline" / "enricher_services" / "g2p_da_enricher_services.py").read_text()
        self.assertIn('"position": ("position", "designation"),', enricher)


class WidgetTests(unittest.TestCase):
    def test_the_reports_to_list_says_designation(self):
        text = (WIDGETS / "ReportsToWidget.tsx").read_text()
        for label in ("'All designations'", "reports_to_position: 'Designation'", "'Reports to (designation)'"):
            self.assertIn(label, text)
        self.assertNotIn("'All positions'", text)

    def test_the_work_location_note_says_designation(self):
        text = (WIDGETS / "GeoByPositionWidget.tsx").read_text()
        self.assertIn("'No work location is needed for this designation.'", text)


if __name__ == "__main__":
    unittest.main()
