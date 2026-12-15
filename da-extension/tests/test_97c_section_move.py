"""Rows on the old Work location section move to the new one (97c_designation_location_reporting.sql).

97c deletes da_location_section_03 on every seed run. A change request, its documents, the version history and the
section's documents that still name it move to da_service_section_02 first: a pending change request can still be
approved (the platform looks its section up) and does not hold back later ones, and the history still shows.
"""

import pathlib
import re
import unittest

SQL = (pathlib.Path(__file__).resolve().parents[1] / "src" / "openg2p_registry_da_extension" / "meta_data" / "zz-oan"
       / "97c_designation_location_reporting.sql").read_text()
GUARD = """jsonb_path_exists("section_ui_schema"::jsonb, '$.** ? (@."widget-id" == "da_geo_hierarchy")')"""


def move_block():
    start = SQL.index("FOREACH t IN ARRAY")
    return SQL[SQL.rindex("DO $$", 0, start):SQL.index("END $$;", start)]


class SectionMoveTests(unittest.TestCase):
    def test_every_table_that_names_the_section_moves(self):
        tables = re.findall(r"'(g2p_\w+)'", move_block().split("FOREACH t IN ARRAY ARRAY[")[1].split("]")[0])
        self.assertEqual(tables, [
            "g2p_register_change_requests", "g2p_change_request_documents", "g2p_register_verifications",
            "g2p_register_history_das", "g2p_register_document_history", "g2p_register_section_documents",
        ])

    def test_it_moves_from_the_old_section_to_the_new_one(self):
        block = move_block()
        self.assertIn("""EXECUTE format('UPDATE "public".%I SET "section_id" = %L WHERE "section_id" = %L',
                     t, 'da_service_section_02', 'da_location_section_03');""", block)
        # tab_id stays: both sections are on da_details_tab.
        self.assertNotIn("tab_id", block)

    def test_only_once_the_widget_moved(self):
        block = move_block()
        guard = block.index("IF NOT EXISTS")
        self.assertIn("WHERE \"section_id\" = 'da_service_section_02'", block[guard:])
        self.assertIn(GUARD, block[guard:])
        self.assertLess(guard, block.index("RETURN;"))
        self.assertLess(block.index("RETURN;"), block.index("FOREACH"))

    def test_a_table_not_there_yet_is_skipped(self):
        self.assertIn("""IF to_regclass('"public".' || quote_ident(t)) IS NOT NULL THEN""", move_block())

    def test_it_runs_before_the_section_is_deleted(self):
        self.assertLess(SQL.index("FOREACH t IN ARRAY"), SQL.index("DELETE FROM"))

    def test_the_check_refuses_a_change_request_left_behind(self):
        check = SQL[SQL.rindex("DO $$"):]
        # The table check and the query are two IFs: plpgsql plans a whole condition, so one IF fails on a new database.
        self.assertIn("""IF to_regclass('"public"."g2p_register_change_requests"') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM "public"."g2p_register_change_requests" WHERE "section_id" = 'da_location_section_03') THEN
      RAISE EXCEPTION 'A DA change request is still on the old Work location section';""", check)

    def test_the_header_says_what_happens(self):
        header = SQL[:SQL.index("WITH service AS")]
        self.assertNotIn("decide it before reseeding", header)
        self.assertIn("a senior DA in the same Woreda", header)
        self.assertNotIn("senior DA in the same\n-- Kebele", header)


if __name__ == "__main__":
    unittest.main()
