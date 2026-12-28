"""Gender takes the Gen1 codes: MALE is Male and FEMALE is Female (openg2p-data PR #94).

- the stored-data migration (meta_data/zz-oan/99_gender_gen1_codes.sql) moves exactly the codes
  register_domain/codelists.py names, in the DA and Staff tables and pending change requests, and
  only an old code, so a re-run changes nothing;
- an old code that comes in (form save, change request, file import, DA Services push) is stored as
  the Master Data list has it, whichever codes that Master Data has;
- the salutation rule (DA-593) holds with the new codes and with the old ones.

Imports openg2p_registry_core, so it runs in the container. Repository files are read from this
test's own location.
"""

import asyncio
import importlib
import pathlib
import re
import sys
import unittest
from unittest import mock

sys.modules.setdefault("openg2p_registry_extensions", importlib.import_module("openg2p_registry_da_extension"))
from openg2p_registry_core.errors import G2PRegistryException  # noqa: E402
from openg2p_registry_da_extension.ingestion_pipeline.enricher_services import code_lists  # noqa: E402
from openg2p_registry_da_extension.ingestion_pipeline.enricher_services import g2p_staff_enricher_services as staff_enricher  # noqa: E402
from openg2p_registry_da_extension.ingestion_pipeline.enricher_services.master_data_api import MasterDataUnavailable  # noqa: E402
from openg2p_registry_da_extension.register_domain import codelists  # noqa: E402
from openg2p_registry_da_extension.register_domain.services import choice_check as cc  # noqa: E402
from openg2p_registry_da_extension.register_domain.services import g2p_register_domain_service_staff as staff  # noqa: E402
from openg2p_registry_da_extension.register_domain.services import salutation_gender as sg  # noqa: E402
from openg2p_registry_da_extension.register_domain.services.renamed_code_validator import (  # noqa: E402
    DAAttributeValueValidator,
)
from openg2p_registry_da_extension.register_domain.services.required_fields import DA_REGISTER_ID  # noqa: E402

SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "openg2p_registry_da_extension"
DA_SQL = SRC / "meta_data" / "zz-oan" / "97e_gender_gen1_codes.sql"
STAFF_SQL = SRC / "meta_data" / "zz-staff" / "30_gender_gen1_codes.sql"
MIGRATIONS = {DA_SQL: ("das", DA_REGISTER_ID), STAFF_SQL: ("staffs", staff.STAFF_REGISTER_ID)}

NEW = {"Female": "Female", "Male": "Male", "OTHER": "Other", "UNKNOWN": "Unknown"}   # Master Data after PR #94
OLD = {"FEMALE": "Female", "MALE": "Male", "OTHER": "Other", "UNKNOWN": "Unknown"}   # before it
BOTH = {**OLD, **NEW}                                                                 # a list loaded over an old one


def select(field, attribute):
    return {"widget": "select", "widget-id": field, "widget-label": field.capitalize(),
            "widget-data-path": f"{DA_REGISTER_ID}.{field}",
            "widget-data-source": {"params": {"attribute_id": attribute}}}


SECTIONS = [("Personal details", {"panels": [{"widgets": [
    select("gender", "GENDER"), select("prefix", "PREFIX"),
]}]}, False)]
PREFIX = {"MR": "Mr", "MRS": "Mrs", "MS": "Ms", "MISS": "Miss", "DR": "Dr"}


def lists(gender):
    return {"GENDER": gender, "PREFIX": PREFIX}


def patch_values(values, calls=None):
    def answer(attribute, timeout=None):
        if calls is not None:
            calls.append(attribute)
        value = values[attribute]
        if isinstance(value, Exception):
            raise value
        return value
    return mock.patch.object(cc.code_lists, "attribute_values", side_effect=answer)


class MigrationTests(unittest.TestCase):
    """Both files (DA in zz-oan, Staff in zz-staff) are checked the same way."""

    def each(self):
        for path, (register, register_id) in MIGRATIONS.items():
            with self.subTest(path.name):
                yield path.read_text(), register, register_id

    @staticmethod
    def moves(sql):
        block = re.search(r"FROM \(VALUES\n(.*?)\n  \) AS moves\(old_code, new_code\)", sql, re.S).group(1)
        return [tuple(re.findall(r"'([^']*)'", row)) for row in block.splitlines() if row.strip()]

    def test_the_migration_moves_the_codes_codelists_names(self):
        self.assertEqual(list(codelists.RENAMED), ["GENDER"])  # the one list of the DA and Staff forms PR #94 recoded
        for sql, _, _ in self.each():
            self.assertEqual(self.moves(sql), list(codelists.RENAMED["GENDER"].items()))

    def test_a_new_code_is_never_an_old_one_so_a_rerun_changes_nothing(self):
        for sql, _, _ in self.each():
            moves = self.moves(sql)
            self.assertFalse({old for old, _ in moves} & {new for _, new in moves})
            # Every update is limited to rows whose value is an old code.
            updates = re.findall(r"UPDATE .*?(?=GET DIAGNOSTICS)", sql, re.S)
            self.assertEqual(len(updates), 2)
            for update in updates:
                self.assertRegex(update, r"pg_temp\.gender_gen1\([^)]*\) IS NOT NULL")

    def test_the_old_codes_are_matched_exactly(self):
        for sql, _, _ in self.each():
            function = sql[sql.index("CREATE OR REPLACE FUNCTION pg_temp.gender_gen1"):sql.index("-- 1. Stored rows.")]
            self.assertIn("WHERE moves.old_code = code", function)
            self.assertNotIn("upper(", function.lower())

    def test_every_table_with_a_gender_is_moved(self):
        moved = []
        for sql, register, _ in self.each():
            tables = re.findall(r"'(g2p_\w+)'", sql.split("FOREACH t IN ARRAY ARRAY[")[1].split("]")[0])
            self.assertEqual(tables, [f"g2p_register_{register}", f"g2p_register_history_{register}",
                                      f"g2p_intake_form_{register}"])
            moved += tables
        # The extension's tables with a gender column are exactly these (dependents and qualifications have none).
        from openg2p_registry_da_extension.register_domain import models
        with_gender = {m.__tablename__ for m in vars(models).values()
                       if hasattr(m, "__table__") and "gender" in m.__table__.columns}
        self.assertEqual(with_gender, set(moved))

    def test_a_table_or_column_not_there_yet_is_skipped(self):
        for sql, _, _ in self.each():
            self.assertIn("""IF to_regclass('"public".' || quote_ident(t)) IS NOT NULL THEN""", sql)
            self.assertIn("column_name = 'gender'", sql)
            self.assertIn("""IF to_regclass('"public"."g2p_register_change_requests"') IS NULL
     OR to_regclass('"public"."g2p_register_change_request_payloads"') IS NULL THEN
    RETURN;""", sql)

    def test_only_pending_change_requests_of_its_own_register_move(self):
        for sql, _, register_id in self.each():
            payloads = sql[sql.index("-- 2. "):]
            self.assertIn("""r."approval_status" = 'PENDING'""", payloads)
            self.assertIn(f"""r."section_register_id" = '{register_id}'""", payloads)
            self.assertIn("jsonb_set(t.e, '{gender}'", payloads)
            self.assertIn("ORDER BY t.ord", payloads)

    def test_one_transaction_that_leaves_nothing_behind(self):
        for sql, _, _ in self.each():
            body = re.sub(r"--[^\n]*", "", sql).strip()
            self.assertTrue(body.startswith("BEGIN;"))
            self.assertTrue(body.endswith("COMMIT;"))
            self.assertIn("DROP FUNCTION pg_temp.gender_gen1(text);", sql)
            self.assertNotIn("INSERT", body.upper())

    def test_the_two_files_differ_only_in_their_register(self):
        da, staff_sql = (path.read_text() for path in MIGRATIONS)
        da, staff_sql = (sql[sql.index("BEGIN;"):] for sql in (da, staff_sql))
        swap = {"das'": "staffs'", DA_REGISTER_ID: staff.STAFF_REGISTER_ID, "2. DA change": "2. Staff change",
                "moved, 'DA'": "moved, 'Staff'"}
        for old, new in swap.items():
            da = da.replace(old, new)
        self.assertEqual(da, staff_sql)

    def test_the_da_file_runs_after_the_salutation_rule_and_before_the_dates(self):
        metadata = DA_SQL.parent.parent
        names = sorted(p.relative_to(metadata).as_posix() for p in metadata.rglob("*.sql"))
        self.assertLess(names.index("zz-oan/97d_salutation_and_gender.sql"), names.index(DA_SQL.relative_to(metadata).as_posix()))
        self.assertLess(DA_SQL.relative_to(metadata).as_posix(), "zz-staff/98_ethiopian_dates.sql")


class CodelistsTests(unittest.TestCase):
    def test_current(self):
        self.assertEqual(codelists.current("GENDER", "MALE"), "Male")
        self.assertEqual(codelists.current("GENDER", "Male"), "Male")
        self.assertEqual(codelists.current("GENDER", "OTHER"), "OTHER")
        self.assertEqual(codelists.current("PREFIX", "MALE"), "MALE")
        self.assertIsNone(codelists.current("GENDER", None))

    def test_as_listed_follows_the_list_master_data_has(self):
        for value, codes, expected in [
            ("MALE", NEW, "Male"), ("FEMALE", NEW, "Female"), ("Male", NEW, "Male"),
            ("MALE", OLD, "MALE"), ("Male", OLD, "MALE"), ("Female", OLD, "FEMALE"),
            ("MALE", BOTH, "Male"), ("Male", BOTH, "Male"),
            ("OTHER", NEW, "OTHER"), ("XYZ", NEW, "XYZ"),
            ("MALE", None, "Male"),  # the list was not read
        ]:
            with self.subTest(value=value, codes=codes):
                self.assertEqual(codelists.as_listed("GENDER", value, codes), expected)

    def test_a_list_holding_both_offers_the_new_code_only(self):
        self.assertEqual(codelists.without_renamed("GENDER", list(BOTH)), ["OTHER", "UNKNOWN", "Female", "Male"])
        self.assertEqual(codelists.without_renamed("GENDER", list(OLD)), list(OLD))


class ChoiceCheckTests(unittest.TestCase):
    def setUp(self):
        cc._down_until = 0.0
        self.addCleanup(setattr, cc, "_down_until", 0.0)

    def check(self, record, gender):
        with patch_values(lists(gender)):
            asyncio.run(cc.validate_choices(record, SECTIONS))
        return record

    def test_an_old_record_saved_again_is_accepted_and_stored_with_the_new_code(self):
        self.assertEqual(self.check({"gender": "MALE", "prefix": "MR"}, NEW), {"gender": "Male", "prefix": "MR"})
        self.assertEqual(self.check({"gender": "FEMALE"}, NEW)["gender"], "Female")
        self.assertEqual(self.check({"gender": "Female"}, NEW)["gender"], "Female")

    def test_a_master_data_not_yet_moved_keeps_its_codes(self):
        self.assertEqual(self.check({"gender": "MALE"}, OLD)["gender"], "MALE")
        self.assertEqual(self.check({"gender": "Male"}, OLD)["gender"], "MALE")

    def test_a_list_holding_both_stores_the_new_code(self):
        self.assertEqual(self.check({"gender": "MALE"}, BOTH)["gender"], "Male")

    def test_anything_else_is_still_refused(self):
        for value in ("male", "XYZ"):
            with self.subTest(value=value), self.assertRaises(G2PRegistryException) as ctx:
                self.check({"gender": value}, NEW)
            self.assertIn(f"Gender: '{value}' is not one of the choices. Choose one of: Female, Male, Other, Unknown.",
                          str(ctx.exception))

    def test_master_data_down_stores_the_new_code_and_blocks_nothing(self):
        record = {"gender": "MALE"}
        with patch_values({"GENDER": MasterDataUnavailable("down"), "PREFIX": PREFIX}):
            asyncio.run(cc.validate_choices(record, SECTIONS))
        self.assertEqual(record, {"gender": "Male"})
        record = {"gender": "FEMALE"}
        asyncio.run(cc.validate_choices(record, SECTIONS))  # still down: not read again
        self.assertEqual(record, {"gender": "Female"})

    def test_move_renamed_codes_reads_a_list_only_for_a_renamed_code(self):
        calls = []
        record = {"gender": "OTHER", "prefix": "MR"}
        with patch_values(lists(NEW), calls):
            asyncio.run(cc.move_renamed_codes(record, SECTIONS))
            self.assertEqual((record, calls), ({"gender": "OTHER", "prefix": "MR"}, []))
            record = {"gender": "MALE", "prefix": "MR"}
            asyncio.run(cc.move_renamed_codes(record, SECTIONS))
        self.assertEqual((record, calls), ({"gender": "Male", "prefix": "MR"}, ["GENDER"]))
        record = {"gender": "Female"}
        with patch_values(lists(OLD)):
            asyncio.run(cc.move_renamed_codes(record, SECTIONS))
        self.assertEqual(record, {"gender": "FEMALE"})

    def test_a_change_request_is_applied_with_the_code_the_list_has(self):
        rows = [{"internal_record_id": "r1", "gender": "MALE", "first_name": "Abebe"},
                {"internal_record_id": "r2", "gender": "FEMALE", "edit_action": "DELETE"}]
        payload = mock.Mock(change_payload=rows)
        session = mock.Mock(get=mock.AsyncMock(return_value=payload))
        load = mock.AsyncMock(return_value=SECTIONS)
        apply = cc.move_renamed_codes_when_applied
        with patch_values(lists(NEW)), mock.patch("sqlalchemy.orm.attributes.flag_modified") as flagged:
            asyncio.run(apply(mock.Mock(change_request_id="cr1"), session, load))
            flagged.assert_called_once_with(payload, "change_payload")
            self.assertEqual(rows[0], {"internal_record_id": "r1", "gender": "Male", "first_name": "Abebe"})
            self.assertEqual(rows[1]["gender"], "FEMALE")  # a deleted row is not applied
            flagged.reset_mock()
            asyncio.run(apply(mock.Mock(change_request_id="cr1"), session, load))
            flagged.assert_not_called()  # moved already: nothing changes
            # A change request without a renamed code reads neither the form nor Master Data.
            load.reset_mock()
            payload.change_payload = [{"internal_record_id": "r1", "email": "a@example.org", "gender": "OTHER"}]
            asyncio.run(apply(mock.Mock(change_request_id="cr2"), session, load))
            load.assert_not_awaited()
            flagged.assert_not_called()


class ApplyAndSaveWiringTests(unittest.TestCase):
    def source(self, module):
        return pathlib.Path(sys.modules[module.__name__].__file__).read_text()

    def test_da_and_staff_change_requests_are_moved_when_applied(self):
        from openg2p_registry_da_extension.register_domain.services import g2p_register_domain_service_da as da
        for module, register in ((da, "DA_REGISTER_ID"), (staff, "STAFF_REGISTER_ID")):
            body = self.source(module).split("async def pre_approve", 1)[1].split("\n    async def ", 1)[0]
            self.assertIn(f"await move_renamed_codes_when_applied(change_request, session, lambda: load_sections({register}))",
                          body)

    def test_a_staff_save_moves_the_code_before_the_salutation_check(self):
        body = self.source(staff).split("async def validate_domain_attributes", 1)[1].split("# ----", 1)[0]
        self.assertLess(body.index("await move_renamed_codes(record, sections)"),
                        body.index("await self._validate_salutation_and_gender(record, sections)"))

    def test_the_validator_is_registered_ahead_of_the_platforms(self):
        from openg2p_registry_da_extension import app
        self.assertIn("install_da_attribute_value_validator()", pathlib.Path(app.__file__).read_text())


class PlatformValidatorTests(unittest.TestCase):
    def run_check(self, records, codes, enabled=True, field_map=None):
        validator = object.__new__(DAAttributeValueValidator)
        with mock.patch.object(DAAttributeValueValidator, "enabled", new_callable=mock.PropertyMock, return_value=enabled), \
                mock.patch.object(DAAttributeValueValidator, "_load", mock.AsyncMock(return_value=codes)):
            asyncio.run(validator.validate_records(records, field_map=field_map or {"gender": "GENDER", "prefix": "PREFIX"}))
        return records

    def test_an_old_code_passes_the_platform_check_as_the_new_code(self):
        codes = {"GENDER": set(NEW), "PREFIX": set(PREFIX)}
        self.assertEqual(self.run_check([{"gender": "MALE", "prefix": "MR"}], codes), [{"gender": "Male", "prefix": "MR"}])
        self.assertEqual(self.run_check([{"gender": "Male"}], {"GENDER": set(OLD)}), [{"gender": "MALE"}])

    def test_anything_else_is_judged_by_the_platform_as_before(self):
        with self.assertRaises(G2PRegistryException):
            self.run_check([{"gender": "male"}], {"GENDER": set(NEW)})

    def test_with_the_check_off_nothing_is_read_or_changed(self):
        self.assertEqual(self.run_check([{"gender": "MALE"}], {}, enabled=False), [{"gender": "MALE"}])


class ImportTests(unittest.TestCase):
    """A file row or a DA Services push (code_lists.resolve_code) and a Staff file row (code_of)."""

    def resolve(self, value, gender):
        with mock.patch.object(code_lists, "field_attributes", return_value=({"gender": "GENDER"}, {"gender": "Gender"})), \
                mock.patch.object(code_lists, "attribute_values", side_effect=lambda a, timeout=None: lists(gender)[a]):
            return code_lists.resolve_code("gender", value, session=None)

    def code_of(self, value, gender):
        with mock.patch.object(staff_enricher, "list_values", side_effect=lambda a: lists(gender)[a]):
            return staff_enricher.code_of("gender", value, {"gender": ("GENDER", "Gender")})

    def test_an_old_code_is_stored_as_the_new_code(self):
        for read in (self.resolve, self.code_of):
            for value, gender, expected in [
                ("MALE", NEW, "Male"), ("FEMALE", NEW, "Female"), ("Male", NEW, "Male"), ("female", NEW, "Female"),
                ("MALE", BOTH, "Male"), ("male", BOTH, "Male"),
                ("MALE", OLD, "MALE"), ("Male", OLD, "MALE"), (" Female ", OLD, "FEMALE"),
                ("Other", NEW, "OTHER"),
            ]:
                with self.subTest(read=read.__name__, value=value, gender=list(gender)):
                    self.assertEqual(read(value, gender), expected)

    def test_an_exact_code_wins_over_a_case_insensitive_match(self):
        twins = {"ab": "First", "AB": "Second"}
        with mock.patch.object(code_lists, "field_attributes", return_value=({"x": "X"}, {"x": "X"})), \
                mock.patch.object(code_lists, "attribute_values", side_effect=lambda a, timeout=None: twins):
            self.assertEqual(code_lists.resolve_code("x", "AB", session=None), "AB")
        with mock.patch.object(staff_enricher, "list_values", side_effect=lambda a: twins):
            self.assertEqual(staff_enricher.code_of("x", "AB", {"x": ("X", "X")}), "AB")

    def test_a_value_not_in_the_list_still_names_the_new_choices(self):
        with self.assertRaisesRegex(ValueError, r"Gender: 'XYZ' is not one of the choices. Choose one of: Other, Unknown, Female, Male\."):
            self.resolve("XYZ", BOTH)


class SalutationTests(unittest.TestCase):
    RULE = {"MR": ["Male"], "MRS": ["Female"], "MS": ["Female"], "MISS": ["Female"], "DR": []}

    def test_the_rule_holds_for_new_and_old_codes(self):
        for gender in ("Male", "MALE"):
            self.assertIsNone(sg.problem("MR", gender, self.RULE))
            self.assertIn("Choose Mr or Dr as the salutation", sg.problem("MRS", gender, self.RULE))
        for gender in ("Female", "FEMALE"):
            self.assertIsNone(sg.problem("MS", gender, self.RULE))
            self.assertIn("Salutation: Mr is used with gender Male, and the gender is Female.", sg.problem("MR", gender, self.RULE))

    def test_a_renamed_gender_is_no_change_of_an_old_record(self):
        sections = [("Personal", {"panels": [{"widgets": [
            {"widget": "select", "widget-id": "prefix", "widget-data-path": "reg.prefix", sg.KEY: self.RULE}]}]}, False)]
        # Saved before the rule with a salutation that does not match; its gender is sent again moved to Male.
        read = mock.AsyncMock(return_value={"prefix": "MRS", "gender": "MALE"})
        asyncio.run(sg.check({"internal_record_id": "r1", "prefix": "MRS", "gender": "Male"}, sections, read))
        with self.assertRaises(G2PRegistryException):
            asyncio.run(sg.check({"internal_record_id": "r1", "prefix": "MRS", "gender": "OTHER"}, sections, read))


if __name__ == "__main__":
    unittest.main()
