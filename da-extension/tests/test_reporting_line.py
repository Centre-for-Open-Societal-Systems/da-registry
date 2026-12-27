"""Who a person may report to (reporting_line.py, 97c_designation_location_reporting.sql).

A person reports to someone of a higher designation:

  Development agent < Senior DA < Supervisor
    < Executive officer = Communication officer < Admin

who works in the same place at their own level: a senior DA or a supervisor
in the same Woreda (a senior DA works in one Kebele and is reported to from
its whole Woreda), an executive officer in the same Zone; the administrator
and a communication officer anywhere. A save is checked only when it brings a
new or changed person, designation or place.
"""

import asyncio
import copy
import inspect
from pathlib import Path
import pathlib
import re
import unittest
from types import SimpleNamespace
from unittest import mock

from openg2p_registry_da_extension.register_domain.services import reporting_line as rl
from openg2p_registry_da_extension.register_domain.services.g2p_register_domain_service_da import (
    G2PRegisterDomainServiceDA as DA,
)
from openg2p_registry_da_extension.register_domain.services.required_fields_mixin import RequiredFieldsMixin

SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "openg2p_registry_da_extension"
ZZ_OAN = SRC / "meta_data" / "zz-oan"

DEPTH = {
    "field": "reg.position",
    "levels": {"DEVELOPMENT_AGENT": "kebele", "SENIOR_DA": "kebele", "SUPERVISOR": "woreda",
               "EXECUTIVE_OFFICER": "zone", "ADMIN": "none", "COMMUNICATION_OFFICER": "none"},
    "default": "kebele",
}
RANKS = [["DEVELOPMENT_AGENT"], ["SENIOR_DA"], ["SUPERVISOR"], ["EXECUTIVE_OFFICER", "COMMUNICATION_OFFICER"],
         ["ADMIN"]]
# As 97c seeds it: a senior DA is reported to from the whole Woreda ("match").
RANK = {"field": "reg.position", "ranks": RANKS, "match": {"SENIOR_DA": "woreda"},
        "location": {"hierarchy": "reg.geo_code_hierarchy_json", "levels": DEPTH["levels"], "default": "kebele"}}
# The rule without "match": each person is reported to at the level they work at.
BARE = {k: v for k, v in RANK.items() if k != "match"}

# The section as 97c lays it out: designation, Work location, Reports to.
MERGED = {"section-id": "da_service", "panels": [{"panel-orientation": "vertical", "panels": [
    {"panel-id": "panel_da_position", "widgets": [
        {"widget": "select", "widget-id": "position", "widget-label": "Designation", "widget-required": True,
         "widget-data-path": "reg.position"}]},
    {"panel-id": "panel_da_geo", "widgets": [
        {"widget": "geo-hierarchy", "widget-id": "da_geo_hierarchy", "widget-required": False,
         "widget-data-options": {}, "oan-location-depth": DEPTH,
         "widget-data-path": {"value": "reg.geo_lowest_level_value_id", "hierarchy": "reg.geo_code_hierarchy_json"}}]},
    {"panel-id": "panel_da_reports_to", "widgets": [
        {"widget": "oan-reports-to", "widget-id": "reports_to", "widget-label": "Reports to (ID)",
         "widget-required": True, "widget-data-path": {"value": "reg.reports_to", "reason": "reg.reports_to_reason"},
         "oan-optional-keys": ["reason"], rl.KEY: RANK,
         "widget-data-options": {"actions": [{"action": "hide", "condition": {
             "field": "reg.position", "operator": "equals", "value": "ADMIN"}}]}}]},
]}]}
SECTIONS = [("Designation, location and reporting", MERGED, False)]


def chain(region="ET01", zone="ET0101", woreda="ET010101", kebele="ET01010101"):
    levels = [("country", "ET"), ("region", region), ("zone", zone), ("woreda", woreda), ("kebele", kebele)]
    hierarchy = [{"level_mnemonic": level, "level_value_id": f"{level}-{code}"} for level, code in levels if code]
    return {"lowest_level_value_id": hierarchy[-1]["level_value_id"], "hierarchy": hierarchy}


HERE = chain()
OTHER_KEBELE = chain(kebele="ET01010102")
OTHER_WOREDA = chain(woreda="ET010102", kebele="ET01010201")
OTHER_ZONE = chain(zone="ET0102", woreda="ET010201", kebele="ET01020101")
TO_WOREDA = chain(kebele=None)


def person(position, place=None, did="DA-2000000001"):
    return {"functional_record_id": did, "internal_record_id": "them", "record_status": "ACTIVE",
            "position": position, "geo_code_hierarchy_json": place}


def problem(position, candidate, place=HERE, rule=RANK):
    record = {"position": position, "reports_to": candidate["functional_record_id"], "geo_code_hierarchy_json": place}
    return rl.problem(record, candidate, rule, DEPTH)


class RankTests(unittest.TestCase):
    def test_a_development_agent_reports_to_anyone_above(self):
        for above, place in (("SENIOR_DA", HERE), ("SUPERVISOR", TO_WOREDA), ("EXECUTIVE_OFFICER", chain(woreda=None, kebele=None)),
                             ("COMMUNICATION_OFFICER", None), ("ADMIN", None)):
            self.assertIsNone(problem("DEVELOPMENT_AGENT", person(above, place)), above)

    def test_not_to_the_same_designation(self):
        for position in ("DEVELOPMENT_AGENT", "SENIOR_DA", "SUPERVISOR"):
            self.assertIn("does not hold a designation above", problem(position, person(position, HERE)))

    def test_not_to_a_lower_one(self):
        self.assertIn("does not hold a designation above", problem("SUPERVISOR", person("SENIOR_DA", HERE)))

    def test_an_executive_officer_and_a_communication_officer_report_to_the_administrator_only(self):
        self.assertIn("above", problem("EXECUTIVE_OFFICER", person("COMMUNICATION_OFFICER")))
        self.assertIn("above", problem("COMMUNICATION_OFFICER", person("EXECUTIVE_OFFICER", HERE), place=None))
        self.assertIsNone(problem("EXECUTIVE_OFFICER", person("ADMIN")))
        self.assertIsNone(problem("COMMUNICATION_OFFICER", person("ADMIN"), place=None))

    def test_a_supervisor_reports_to_an_executive_officer(self):
        self.assertIsNone(problem("SUPERVISOR", person("EXECUTIVE_OFFICER", chain(woreda=None, kebele=None)), TO_WOREDA))

    def test_a_designation_not_ranked_is_not_checked(self):
        self.assertIsNone(problem("ADVISOR", person("DEVELOPMENT_AGENT", OTHER_ZONE)))
        self.assertIsNone(problem("DEVELOPMENT_AGENT", person("ADVISOR", OTHER_ZONE)))

    def test_the_designations_above(self):
        self.assertEqual(rl.above(RANK, "SUPERVISOR"), ["EXECUTIVE_OFFICER", "COMMUNICATION_OFFICER", "ADMIN"])
        self.assertEqual(rl.above(RANK, "ADMIN"), [])


class PlaceTests(unittest.TestCase):
    def test_a_senior_da_of_the_same_woreda(self):
        self.assertIsNone(problem("DEVELOPMENT_AGENT", person("SENIOR_DA", HERE)))
        # A senior DA of another Kebele of the same Woreda.
        self.assertIsNone(problem("DEVELOPMENT_AGENT", person("SENIOR_DA", OTHER_KEBELE)))
        self.assertEqual(problem("DEVELOPMENT_AGENT", person("SENIOR_DA", OTHER_WOREDA)),
                         "Reports to: DA-2000000001 works in another Woreda. Choose a person of this Woreda.")

    def test_without_match_a_senior_da_of_the_same_kebele(self):
        self.assertIsNone(problem("DEVELOPMENT_AGENT", person("SENIOR_DA", HERE), rule=BARE))
        self.assertEqual(problem("DEVELOPMENT_AGENT", person("SENIOR_DA", OTHER_KEBELE), rule=BARE),
                         "Reports to: DA-2000000001 works in another Kebele. Choose a person of this Kebele.")

    def test_a_supervisor_of_the_same_woreda(self):
        self.assertIsNone(problem("DEVELOPMENT_AGENT", person("SUPERVISOR", TO_WOREDA)))
        # A supervisor saved before the Woreda rule still holds a Kebele: the Woreda decides.
        self.assertIsNone(problem("DEVELOPMENT_AGENT", person("SUPERVISOR", OTHER_KEBELE)))
        self.assertIn("works in another Woreda", problem("DEVELOPMENT_AGENT", person("SUPERVISOR", OTHER_WOREDA)))

    def test_an_executive_officer_of_the_same_zone(self):
        self.assertIsNone(problem("SUPERVISOR", person("EXECUTIVE_OFFICER", OTHER_WOREDA), TO_WOREDA))
        self.assertIn("works in another Zone", problem("SUPERVISOR", person("EXECUTIVE_OFFICER", OTHER_ZONE), TO_WOREDA))

    def test_the_administrator_and_a_communication_officer_anywhere(self):
        for position in ("ADMIN", "COMMUNICATION_OFFICER"):
            self.assertIsNone(problem("DEVELOPMENT_AGENT", person(position, OTHER_ZONE)))
            self.assertIsNone(problem("DEVELOPMENT_AGENT", person(position, None)))

    def test_a_person_whose_location_does_not_reach_the_level(self):
        self.assertIn("works in another Woreda",
                      problem("DEVELOPMENT_AGENT", person("SENIOR_DA", chain(woreda=None, kebele=None))))

    def test_compared_by_id_not_by_name(self):
        renamed = chain()
        for entry in renamed["hierarchy"]:
            entry["level_value_display_name"] = "Another name"
        self.assertIsNone(problem("DEVELOPMENT_AGENT", person("SENIOR_DA", renamed)))


def validate(record, stored, candidate, sections=SECTIONS):
    stored_values = mock.AsyncMock(return_value=stored)
    lookup = mock.AsyncMock(return_value=candidate)
    with mock.patch.object(DA, "_stored_values", stored_values), mock.patch.object(rl, "candidate", lookup):
        asyncio.run(DA._validate_reporting_line(record, sections))
    return stored_values, lookup


def message(raised):
    return str(getattr(raised.exception, "message", None) or getattr(raised.exception, "detail", raised.exception))


class SaveTests(unittest.TestCase):
    STORED_DA = {"reports_to": "DA-2000000001", "position": "DEVELOPMENT_AGENT", "geo_code_hierarchy_json": HERE}

    def test_a_new_record_is_checked(self):
        record = {"position": "DEVELOPMENT_AGENT", "reports_to": "DA-2000000001", "geo_code_hierarchy_json": HERE}
        with self.assertRaises(Exception) as raised:
            validate(record, {}, person("SENIOR_DA", OTHER_WOREDA))
        self.assertIn("works in another Woreda", message(raised))
        validate(dict(record), {}, person("SENIOR_DA", HERE))
        validate(dict(record), {}, person("SENIOR_DA", OTHER_KEBELE))

    def test_a_new_person_reported_to_is_checked(self):
        record = {"reports_to": "DA-2000000002"}
        with self.assertRaises(Exception) as raised:
            validate(record, self.STORED_DA, person("DEVELOPMENT_AGENT", HERE, "DA-2000000002"))
        self.assertIn("DA-2000000002 does not hold a designation above", message(raised))

    def test_a_link_that_broke_the_rule_before_is_not_locked(self):
        # A change request sends the section whole, with what it already had.
        record = {**self.STORED_DA, "joined_date": "2015-01-10"}
        validate(record, self.STORED_DA, person("SENIOR_DA", OTHER_WOREDA))
        validate({"email": "a@example.org", "joined_date": "2015-01-10"}, self.STORED_DA, person("SENIOR_DA", OTHER_WOREDA))

    def test_a_supervisor_whose_kebele_is_left_out_on_save_is_not_refused(self):
        # A supervisor saved before the Woreda rule holds a Kebele; the form
        # cuts it to the Woreda. The Zone of their executive officer is the same.
        stored = {"reports_to": "DA-2000000001", "position": "SUPERVISOR", "geo_code_hierarchy_json": HERE}
        record = {**stored, "geo_lowest_level_value_id": "woreda-ET010101", "geo_code_hierarchy_json": TO_WOREDA}
        # Both links break the rule, but the save changes neither.
        validate(dict(record), stored, person("SENIOR_DA", OTHER_KEBELE))
        validate(dict(record), stored, person("EXECUTIVE_OFFICER", OTHER_ZONE))

    def test_a_move_to_another_kebele_of_the_same_woreda_under_a_supervisor(self):
        stored = {**self.STORED_DA}
        record = {"geo_lowest_level_value_id": "kebele-ET01010102", "geo_code_hierarchy_json": OTHER_KEBELE}
        validate(record, stored, person("SUPERVISOR", TO_WOREDA))

    def test_a_move_to_another_kebele_of_the_same_woreda_under_a_senior_da(self):
        # A change request carries only the new Work location.
        record = {"geo_lowest_level_value_id": "kebele-ET01010102", "geo_code_hierarchy_json": OTHER_KEBELE}
        validate(record, dict(self.STORED_DA), person("SENIOR_DA", HERE))

    def test_a_move_away_from_the_senior_da_is_refused(self):
        record = {"geo_lowest_level_value_id": "kebele-ET01010201", "geo_code_hierarchy_json": OTHER_WOREDA}
        with self.assertRaises(Exception) as raised:
            validate(record, dict(self.STORED_DA), person("SENIOR_DA", HERE))
        self.assertIn("works in another Woreda", message(raised))

    def test_without_match_a_move_away_from_the_senior_da_is_refused_at_the_kebele(self):
        schema = copy.deepcopy(MERGED)
        schema["panels"][0]["panels"][2]["widgets"][0][rl.KEY] = BARE
        bare = [(SECTIONS[0][0], schema, False)]
        record = {"geo_lowest_level_value_id": "kebele-ET01010102", "geo_code_hierarchy_json": OTHER_KEBELE}
        with self.assertRaises(Exception) as raised:
            validate(record, dict(self.STORED_DA), person("SENIOR_DA", HERE), sections=bare)
        self.assertIn("works in another Kebele", message(raised))

    def test_a_new_designation_is_checked(self):
        with self.assertRaises(Exception) as raised:
            validate({"position": "SENIOR_DA"}, dict(self.STORED_DA), person("SENIOR_DA", HERE))
        self.assertIn("does not hold a designation above", message(raised))

    def test_the_administrator_reports_to_no_one(self):
        record = {"position": "ADMIN", "reports_to": None}
        _stored, lookup = validate(record, {"reports_to": "DA-2000000001", "position": "SUPERVISOR"}, person("SENIOR_DA"))
        lookup.assert_not_awaited()
        # Made administrator by a request that leaves the stored person alone: not checked either.
        validate({"position": "ADMIN"}, {"reports_to": "DA-2000000001", "position": "SUPERVISOR"}, person("SENIOR_DA"))

    def test_without_the_rule_nothing_is_read(self):
        plain = [("Section", {"panels": [{"widgets": [
            {"widget": "oan-reports-to", "widget-data-path": "reg.reports_to"}]}]}, False)]
        stored, lookup = validate({"reports_to": "DA-2000000001", "position": "SENIOR_DA"}, {}, person("DEVELOPMENT_AGENT"),
                                  sections=plain)
        stored.assert_not_awaited()
        lookup.assert_not_awaited()

    def test_a_save_without_the_three_fields_reads_nothing(self):
        stored, lookup = validate({"email": "a@example.org"}, self.STORED_DA, person("DEVELOPMENT_AGENT"))
        stored.assert_not_awaited()
        lookup.assert_not_awaited()

    def test_an_id_no_one_has_is_left_to_the_reports_to_check(self):
        validate({"reports_to": "DA-0000000000", "position": "DEVELOPMENT_AGENT"}, {}, None)

    def test_it_runs_after_the_location_is_fitted(self):
        source = inspect.getsource(DA.validate_domain_attributes)
        self.assertLess(source.index("self._fit_location("), source.index("self._validate_reporting_line("))
        self.assertLess(source.index("self._validate_reports_to("), source.index("self._validate_reporting_line("))


class SubmitTests(unittest.TestCase):
    @staticmethod
    def sections(schema=MERGED):
        return [SimpleNamespace(section_ui_schema=schema, is_list=False, section_description="Designation")]

    def submit(self, parent, candidate, sections=None):
        lookup = mock.AsyncMock(return_value=candidate)
        with mock.patch.object(rl, "candidate", lookup):
            asyncio.run(RequiredFieldsMixin._check_reporting_line_at_submit(sections or self.sections(), parent, "session"))
        return lookup

    def test_a_submission_that_breaks_the_rule_is_refused(self):
        parent = {"position": "DEVELOPMENT_AGENT", "reports_to": "DA-2000000001", "geo_code_hierarchy_json": HERE}
        with self.assertRaises(Exception) as raised:
            self.submit(parent, person("SENIOR_DA", OTHER_WOREDA))
        self.assertTrue(message(raised).startswith("Cannot submit for approval. Reports to: DA-2000000001 works in another Woreda"))
        lookup = self.submit(parent, person("SENIOR_DA", HERE))
        lookup.assert_awaited_once_with("DA-2000000001", "session")
        self.submit(parent, person("SENIOR_DA", OTHER_KEBELE))  # same Woreda

    def test_a_form_without_the_rule_reads_nothing(self):
        staff = {"panels": [{"widgets": [{"widget": "oan-reports-to", "widget-data-path": "staff.reports_to"}]}]}
        lookup = self.submit({"position": "MINISTER", "reports_to": "ST-1"}, None, self.sections(staff))
        lookup.assert_not_awaited()

    def test_it_is_asked_before_the_submission_goes_on(self):
        source = inspect.getsource(RequiredFieldsMixin.finalize_submission_with_session)
        self.assertLess(source.index("_check_reporting_line_at_submit(sections, parent, session)"),
                        source.index("super().finalize_submission_with_session"))


class MetadataTests(unittest.TestCase):
    SQL = (ZZ_OAN / "97c_designation_location_reporting.sql").read_text()

    def test_it_runs_after_the_parts_are_built_and_before_the_dates(self):
        names = sorted(p.relative_to(ZZ_OAN.parent).as_posix() for p in ZZ_OAN.parent.rglob("*.sql"))
        at = names.index("zz-oan/97c_designation_location_reporting.sql")
        for before in ("85_position_and_reporting.sql", "87_joining_after_birth.sql", "95_work_location.sql",
                       "97b_designation.sql"):
            self.assertLess(names.index(f"zz-oan/{before}"), at, before)
        self.assertGreater(names.index("zz-staff/98_ethiopian_dates.sql"), at)

    def test_one_vertical_panel_stacks_the_three_parts(self):
        self.assertIn("'panel-id', 'da_designation_location_reporting',\n        'panel-orientation', 'vertical'", self.SQL)
        parts = self.SQL.index("parts.position_panel,"), self.SQL.index("'panel-id', 'panel_da_geo'"), \
            self.SQL.index("jsonb_set(parts.reports_to_panel")
        self.assertEqual(list(parts), sorted(parts))
        self.assertIn("ARRAY['panel_da_position', 'panel_da_geo', 'panel_da_reports_to']", self.SQL)
        # Each part opens with its sub-heading, a text-only widget of the staff UI overrides.
        for heading in ("heading_designation", "heading_work_location", "heading_reporting"):
            self.assertIn(f"'widget-id', '{heading}'", self.SQL)
        register = (Path(__file__).resolve().parents[2] / "ui/staff-ui/overrides/src/oan/widgets/register.ts").read_text()
        self.assertIn("widgetRegistry.register({ widget: 'oan-sub-heading'", register)

    def test_the_ranks(self):
        ranks = re.findall(r"jsonb_build_array\(('[A-Z_]+'(?:, '[A-Z_]+')*)\)", self.SQL)
        self.assertEqual([[c.strip("' ") for c in r.split(",")] for r in ranks], RANKS)

    def test_the_levels_are_the_geo_widgets(self):
        self.assertIn("'levels', parts.geo #> '{oan-location-depth,levels}'", self.SQL)
        # The one place named here is where people report to a senior DA, not where the senior DA works.
        self.assertEqual(re.findall(r"'(SUPERVISOR|SENIOR_DA|EXECUTIVE_OFFICER)', '(kebele|woreda|zone|none)'", self.SQL),
                         [("SENIOR_DA", "woreda")])
        self.assertIn("'match', jsonb_build_object('SENIOR_DA', 'woreda')", self.SQL)
        self.assertEqual(RANK["match"], {"SENIOR_DA": "woreda"})  # the tests use the seeded rule

    def test_a_senior_da_is_reported_to_from_the_whole_woreda(self):
        rule = {**RANK, "match": {"SENIOR_DA": "woreda"}}
        self.assertEqual(rl.level_of(DEPTH, "SENIOR_DA", rule), "woreda")
        self.assertEqual(rl.level_of(DEPTH, "SENIOR_DA"), "kebele")  # where the senior DA works
        self.assertEqual(rl.level_of(DEPTH, "SUPERVISOR", rule), "woreda")
        here = {"position": "DEVELOPMENT_AGENT", "geo_code_hierarchy_json": HERE}
        self.assertIsNone(rl.problem(here, {"functional_record_id": "DA-1", "position": "SENIOR_DA",
                                            "geo_code_hierarchy_json": OTHER_KEBELE}, rule, DEPTH))
        self.assertIn("works in another Woreda", rl.problem(
            here, {"functional_record_id": "DA-1", "position": "SENIOR_DA", "geo_code_hierarchy_json": OTHER_WOREDA},
            rule, DEPTH))

    def test_the_old_section_is_deleted_once_its_widget_moved(self):
        deletes = re.findall(r"DELETE FROM \"public\".\"(\w+)\"\s+WHERE \"\w+\" = '(\w+)'\s+AND EXISTS", self.SQL)
        self.assertEqual(deletes, [("g2p_register_ui_tab_sections", "da_tab_section_location"),
                                   ("g2p_intake_form_ui_tab_sections", "da_intake_section_location"),
                                   ("g2p_register_sections", "da_location_section_03")])
        self.assertEqual(self.SQL.count("DELETE FROM"), 3)
        self.assertNotIn("INSERT", self.SQL)


REASON = "Woreda supervisor on leave"


def reasoned(position, candidate, place=HERE, reason=REASON, **kwargs):
    record = {"position": position, "reports_to": candidate["functional_record_id"], "geo_code_hierarchy_json": place,
              rl.REASON: reason}
    return rl.problem(record, candidate, RANK, DEPTH, **kwargs)


USE_THE_FORM = (" A person who reports to someone of another place is not imported from a file: register them on"
                " the form, which asks for the reason.")


class OtherPlaceTests(unittest.TestCase):
    """Someone in another place, with the reason (from the form only)."""

    def test_with_a_reason_the_place_is_not_checked(self):
        self.assertIsNone(reasoned("DEVELOPMENT_AGENT", person("SENIOR_DA", OTHER_ZONE)))
        self.assertIsNone(reasoned("DEVELOPMENT_AGENT", person("SUPERVISOR", OTHER_WOREDA)))
        self.assertIsNone(reasoned("SUPERVISOR", person("EXECUTIVE_OFFICER", OTHER_ZONE), TO_WOREDA))
        # Nor whether this person's own location reaches the level yet.
        self.assertIsNone(reasoned("DEVELOPMENT_AGENT", person("SUPERVISOR", OTHER_WOREDA), None))

    def test_with_a_reason_the_designation_still_is(self):
        self.assertIn("does not hold a designation above", reasoned("SUPERVISOR", person("SENIOR_DA", OTHER_ZONE), TO_WOREDA))
        self.assertIn("does not hold a designation above", reasoned("DEVELOPMENT_AGENT", person("DEVELOPMENT_AGENT", OTHER_ZONE)))
        self.assertIn("above", reasoned("EXECUTIVE_OFFICER", person("COMMUNICATION_OFFICER", OTHER_ZONE)))

    def test_a_blank_reason_is_none(self):
        for blank in ("", "   ", None):
            self.assertIn("works in another Woreda", reasoned("DEVELOPMENT_AGENT", person("SENIOR_DA", OTHER_ZONE), reason=blank))

    def test_the_form_is_told_a_reason_may_be_given(self):
        found = reasoned("DEVELOPMENT_AGENT", person("SUPERVISOR", OTHER_WOREDA), reason="", may_give_reason=True)
        self.assertEqual(found, "Reports to: DA-2000000001 works in another Woreda. Choose a person of this Woreda."
                                " Or, to keep this person, give the reason they are in another place.")
        # Not a file or a push: they cannot give one.
        self.assertNotIn("reason", reasoned("DEVELOPMENT_AGENT", person("SUPERVISOR", OTHER_WOREDA), reason=""))
        # Nor for a designation that is not above.
        self.assertNotIn("reason", reasoned("SUPERVISOR", person("SENIOR_DA", OTHER_ZONE), TO_WOREDA, reason="",
                                            may_give_reason=True))

    def test_a_file_row_is_told_to_use_the_form(self):
        # A file cannot give the reason (decided 16 Dec 2026: the form only), so its row says where it can be given.
        record = {"position": "DEVELOPMENT_AGENT", "reports_to": "DA-2000000001", "geo_code_hierarchy_json": HERE,
                  "source": "CSV_IMPORT"}
        found = rl.problem(record, person("SUPERVISOR", OTHER_WOREDA), RANK, DEPTH)
        self.assertEqual(found, "Reports to: DA-2000000001 works in another Woreda. Choose a person of this Woreda."
                         + USE_THE_FORM)
        # Not for a designation that is not above: the form would refuse that too.
        low = rl.problem({**record, "position": "SUPERVISOR", "geo_code_hierarchy_json": TO_WOREDA},
                         person("SENIOR_DA", OTHER_ZONE), RANK, DEPTH)
        self.assertNotIn("form", low)

    def test_a_push_is_told_nothing_more(self):
        for origin in ({"upstream_reference": "FR-DA-0001"}, {"source": "CSV_IMPORT", "upstream_reference": "FR-DA-0001"}):
            record = {"position": "DEVELOPMENT_AGENT", "reports_to": "DA-2000000001", "geo_code_hierarchy_json": HERE,
                      **origin}
            self.assertEqual(rl.problem(record, person("SUPERVISOR", OTHER_WOREDA), RANK, DEPTH),
                             "Reports to: DA-2000000001 works in another Woreda. Choose a person of this Woreda.")


def check_reason(record):
    DA._validate_reports_to_reason(record)
    return record


class ReasonFieldTests(unittest.TestCase):
    def test_trimmed(self):
        self.assertEqual(check_reason({rl.REASON: "  " + REASON + "  "})[rl.REASON], REASON)

    def test_blank_is_none(self):
        for blank in ("", "   ", None):
            self.assertIsNone(check_reason({rl.REASON: blank})[rl.REASON])

    def test_200_characters_at_most(self):
        self.assertEqual(len(check_reason({rl.REASON: "x" * 200 + "   "})[rl.REASON]), 200)
        with self.assertRaises(Exception) as raised:
            check_reason({rl.REASON: "x" * 201})
        self.assertEqual(message(raised),
                         "Reports to, reason for another place: too long. Enter 200 characters or fewer.")

    def test_none_without_a_person_reported_to(self):
        self.assertIsNone(check_reason({"reports_to": None, rl.REASON: REASON})[rl.REASON])
        self.assertIsNone(check_reason({"reports_to": " ", rl.REASON: REASON})[rl.REASON])

    def test_not_from_a_file_or_a_push(self):
        self.assertIsNone(check_reason({"source": "CSV_IMPORT", rl.REASON: REASON})[rl.REASON])
        self.assertIsNone(check_reason({"upstream_reference": "FR-DA-0001", rl.REASON: REASON})[rl.REASON])

    def test_a_record_without_it_is_left_alone(self):
        self.assertEqual(check_reason({"email": "a@example.org"}), {"email": "a@example.org"})

    def test_it_runs_before_the_reporting_line(self):
        source = inspect.getsource(DA.validate_domain_attributes)
        self.assertLess(source.index("self._validate_reports_to_reason("), source.index("self._validate_reporting_line("))


class OtherPlaceSaveTests(unittest.TestCase):
    STORED = {"reports_to": "DA-2000000001", "position": "DEVELOPMENT_AGENT", "geo_code_hierarchy_json": HERE,
              rl.REASON: REASON}

    def test_a_new_person_without_a_reason_drops_the_old_one(self):
        # The stored reason was for the person before; kept, it would spare a later move the place check.
        record = {"reports_to": "DA-2000000009"}
        validate(record, dict(self.STORED), person("SUPERVISOR", TO_WOREDA, did="DA-2000000009"))
        self.assertIn(rl.REASON, record)
        self.assertIsNone(record[rl.REASON])
        same = {"reports_to": "DA-2000000001"}
        validate(same, dict(self.STORED), person("SUPERVISOR", OTHER_WOREDA))
        self.assertNotIn(rl.REASON, same)  # the same person resent keeps the reason

    def test_a_new_record_of_another_place_with_a_reason(self):
        record = {"position": "DEVELOPMENT_AGENT", "reports_to": "DA-2000000001", "geo_code_hierarchy_json": HERE,
                  rl.REASON: REASON}
        validate(record, {}, person("SUPERVISOR", OTHER_WOREDA))

    def test_without_one_it_is_refused_and_says_a_reason_may_be_given(self):
        record = {"position": "DEVELOPMENT_AGENT", "reports_to": "DA-2000000001", "geo_code_hierarchy_json": HERE}
        with self.assertRaises(Exception) as raised:
            validate(record, {}, person("SUPERVISOR", OTHER_WOREDA))
        self.assertIn("works in another Woreda", message(raised))
        self.assertIn("give the reason they are in another place", message(raised))

    def test_the_designation_is_checked_with_a_reason(self):
        record = {"position": "SUPERVISOR", "reports_to": "DA-2000000001", "geo_code_hierarchy_json": TO_WOREDA,
                  rl.REASON: REASON}
        with self.assertRaises(Exception) as raised:
            validate(record, {}, person("SENIOR_DA", OTHER_ZONE))
        self.assertIn("does not hold a designation above", message(raised))

    def test_a_file_row_or_a_push_is_checked_without_it(self):
        for origin in ({"source": "CSV_IMPORT"}, {"source": "WEB_INTAKE", "upstream_reference": "FR-DA-0001"}):
            record = {"position": "DEVELOPMENT_AGENT", "reports_to": "DA-2000000001", "geo_code_hierarchy_json": HERE,
                      rl.REASON: REASON, **origin}
            with self.assertRaises(Exception) as raised:
                validate(record, {}, person("SUPERVISOR", OTHER_WOREDA))
            self.assertIn("works in another Woreda", message(raised))
            self.assertNotIn("give the reason", message(raised))
            # A file row is sent to the form; a push is told nothing more.
            self.assertEqual(message(raised).endswith(USE_THE_FORM), "upstream_reference" not in origin)

    def test_the_stored_reason_keeps_the_person_through_a_move(self):
        record = {"geo_lowest_level_value_id": "kebele-ET01020101", "geo_code_hierarchy_json": OTHER_ZONE}
        validate(record, dict(self.STORED), person("SUPERVISOR", OTHER_WOREDA))

    def test_the_stored_reason_is_not_for_a_new_person(self):
        with self.assertRaises(Exception) as raised:
            validate({"reports_to": "DA-2000000002"}, dict(self.STORED), person("SUPERVISOR", OTHER_WOREDA, "DA-2000000002"))
        self.assertIn("DA-2000000002 works in another Woreda", message(raised))
        # With a reason of its own it is taken.
        validate({"reports_to": "DA-2000000002", rl.REASON: "Acting for the Woreda"}, dict(self.STORED),
                 person("SUPERVISOR", OTHER_WOREDA, "DA-2000000002"))

    def test_taking_the_reason_away_is_checked(self):
        with self.assertRaises(Exception) as raised:
            validate({rl.REASON: None}, dict(self.STORED), person("SUPERVISOR", OTHER_WOREDA))
        self.assertIn("works in another Woreda", message(raised))

    def test_a_reason_for_a_person_of_this_place_is_not_kept_so_a_later_move_is_checked(self):
        record = {"position": "DEVELOPMENT_AGENT", "reports_to": "DA-2000000001", "geo_code_hierarchy_json": HERE,
                  rl.REASON: REASON}
        validate(record, {}, person("SUPERVISOR", TO_WOREDA))
        self.assertIsNone(record[rl.REASON])
        # A later move with no reason is checked for the place.
        move = {"geo_lowest_level_value_id": "kebele-ET01010201", "geo_code_hierarchy_json": OTHER_WOREDA}
        with self.assertRaises(Exception) as raised:
            validate(move, record, person("SUPERVISOR", TO_WOREDA))
        self.assertIn("works in another Woreda", message(raised))

    def test_a_stored_reason_goes_when_a_move_brings_the_person_into_this_place(self):
        # The DA moves to the Woreda of the person reported to: the reason is not
        # needed any more (the form clears it too), so a later move away is checked.
        for origin in ({}, {"upstream_reference": "FR-DA-0001"}):
            record = {"geo_lowest_level_value_id": "kebele-ET01010201", "geo_code_hierarchy_json": OTHER_WOREDA, **origin}
            validate(record, dict(self.STORED), person("SUPERVISOR", OTHER_WOREDA))
            self.assertIn(rl.REASON, record)
            self.assertIsNone(record[rl.REASON])
        stored = {**self.STORED, "geo_code_hierarchy_json": OTHER_WOREDA, rl.REASON: None}
        with self.assertRaises(Exception) as raised:
            validate({"geo_lowest_level_value_id": "kebele-ET01010101", "geo_code_hierarchy_json": HERE}, stored,
                     person("SUPERVISOR", OTHER_WOREDA))
        self.assertIn("works in another Woreda", message(raised))

    def test_a_reason_for_a_person_of_another_place_is_kept_trimmed(self):
        record = {"position": "DEVELOPMENT_AGENT", "reports_to": "DA-2000000001", "geo_code_hierarchy_json": HERE,
                  rl.REASON: "  " + REASON + " "}
        validate(record, {}, person("SUPERVISOR", OTHER_WOREDA))
        self.assertEqual(record[rl.REASON], REASON)

    def test_a_push_keeps_the_stored_reason_while_the_person_stays(self):
        # An exception given on the form and approved; DA Services then pushes a
        # promotion with the same person reported to.
        for origin in ({"upstream_reference": "FR-DA-0001"}, {"source": "CSV_IMPORT"}):
            record = {"position": "SENIOR_DA", "reports_to": "DA-2000000001", "geo_code_hierarchy_json": HERE, **origin}
            validate(record, dict(self.STORED), person("SUPERVISOR", OTHER_WOREDA))
            self.assertNotIn(rl.REASON, record)  # the stored one is not overwritten
            # A reason the push sends itself is not taken.
            sent = {**record, rl.REASON: "From DA Services"}
            validate(sent, dict(self.STORED), person("SUPERVISOR", OTHER_WOREDA))
            self.assertNotIn(rl.REASON, sent)

    def test_a_push_naming_a_new_person_of_another_woreda_is_refused(self):
        record = {"position": "DEVELOPMENT_AGENT", "reports_to": "DA-2000000009", "geo_code_hierarchy_json": HERE,
                  "upstream_reference": "FR-DA-0001", rl.REASON: "From DA Services"}
        with self.assertRaises(Exception) as raised:
            validate(record, dict(self.STORED), person("SUPERVISOR", OTHER_WOREDA, "DA-2000000009"))
        self.assertEqual(message(raised),
                         "Reports to: DA-2000000009 works in another Woreda. Choose a person of this Woreda.")

    def test_the_reason_is_read_with_the_stored_values(self):
        stored, _lookup = validate({rl.REASON: REASON}, dict(self.STORED), person("SUPERVISOR", OTHER_WOREDA))
        self.assertIn(rl.REASON, stored.await_args.args[1])


STORED_DA = {"reports_to": "DA-2000000001", rl.REASON: None, "position": "DEVELOPMENT_AGENT",
             "geo_code_hierarchy_json": HERE}


def approve(rows, stored, candidate, sections=SECTIONS):
    """pre_approve of a change request with these payload rows, for a record
    the register holds as `stored`, the person reported to being `candidate`."""
    from sqlalchemy.orm import attributes

    from openg2p_registry_da_extension import contact_uniqueness
    from openg2p_registry_da_extension.register_domain.services import g2p_register_domain_service_da as service

    payload = mock.Mock(change_payload=rows)
    result = mock.Mock()
    result.mappings.return_value.first.return_value = stored
    session = mock.Mock(get=mock.AsyncMock(return_value=payload), execute=mock.AsyncMock(return_value=result))
    lookup = mock.AsyncMock(return_value=candidate)
    sections_of = mock.AsyncMock(return_value=sections)
    change_request = mock.Mock(change_request_id="CR-9", internal_record_id="rec-1")
    with mock.patch.object(service, "load_sections", sections_of), mock.patch.object(rl, "candidate", lookup), \
            mock.patch.object(attributes, "flag_modified") as modified, \
            mock.patch.object(contact_uniqueness, "taken_by_change_request", mock.AsyncMock(return_value=None)), \
            mock.patch.object(DA.__mro__[1], "pre_approve", new=mock.AsyncMock()):
        asyncio.run(DA.__new__(DA).pre_approve(change_request, session))
    return SimpleNamespace(modified=modified, lookup=lookup, session=session, sections=sections_of)


def row(**fields):
    return {"edit_action": "UPDATE", "internal_record_id": "rec-1", **fields}


class ApprovalTests(unittest.TestCase):
    """Asked again when a change request is approved: the person reported to
    may have been moved or given another designation while it waited."""

    def test_a_boss_moved_while_the_request_waited_is_refused(self):
        with self.assertRaises(Exception) as raised:
            approve([row(reports_to="DA-2000000009")], dict(STORED_DA), person("SUPERVISOR", OTHER_WOREDA, "DA-2000000009"))
        self.assertTrue(message(raised).startswith(
            "Cannot apply this change. Reports to: DA-2000000009 works in another Woreda."), message(raised))

    def test_a_boss_demoted_while_the_request_waited_is_refused(self):
        with self.assertRaises(Exception) as raised:
            approve([row(reports_to="DA-2000000009")], dict(STORED_DA), person("DEVELOPMENT_AGENT", HERE, "DA-2000000009"))
        self.assertEqual(message(raised), "Cannot apply this change. Reports to: DA-2000000009 does not hold a "
                                          "designation above this person's. Choose a person of a higher designation.")

    def test_a_move_away_from_the_boss_is_refused(self):
        with self.assertRaises(Exception) as raised:
            approve([row(geo_lowest_level_value_id="kebele-ET01010201", geo_code_hierarchy_json=OTHER_WOREDA)],
                    dict(STORED_DA), person("SENIOR_DA", HERE))
        self.assertIn("works in another Woreda", message(raised))

    def test_a_fitting_change_is_applied_on_the_approvals_session(self):
        found = approve([row(reports_to="DA-2000000009")], dict(STORED_DA), person("SENIOR_DA", OTHER_KEBELE, "DA-2000000009"))
        self.assertIs(found.lookup.await_args.args[1], found.session)
        # A move within the senior DA's Woreda.
        approve([row(geo_lowest_level_value_id="kebele-ET01010102", geo_code_hierarchy_json=OTHER_KEBELE)],
                dict(STORED_DA), person("SENIOR_DA", HERE))

    def test_an_unchanged_link_that_broke_the_rule_before_is_still_applied(self):
        # The section sent whole, with the person it already had, and another joining date.
        approve([row(**STORED_DA, joined_date="2015-01-10")], dict(STORED_DA), person("SENIOR_DA", OTHER_WOREDA))

    def test_rows_without_the_fields_read_nothing(self):
        found = approve([row(email="a@example.org"), {"edit_action": "DELETE", "reports_to": "DA-1"}], dict(STORED_DA),
                        person("SENIOR_DA", OTHER_WOREDA))
        found.sections.assert_not_awaited()
        found.session.execute.assert_not_awaited()
        found.lookup.assert_not_awaited()

    def test_it_follows_the_contact_check(self):
        source = inspect.getsource(DA.pre_approve)
        self.assertLess(source.index("taken_by_change_request"), source.index("_check_reporting_line_when_applied"))


class ApprovalReasonTests(unittest.TestCase):
    """A change request is stored as it was sent, not as it was checked: its
    reason is set as it should be stored when it is applied."""

    STORED = {**STORED_DA, rl.REASON: REASON}

    def test_a_new_person_without_a_reason_empties_the_old_one(self):
        rows = [row(reports_to="DA-2000000009")]
        found = approve(rows, dict(self.STORED), person("SUPERVISOR", TO_WOREDA, "DA-2000000009"))
        self.assertIsNone(rows[0][rl.REASON])
        found.modified.assert_called_once()
        # The same person resent keeps it; a new person with a reason of its own takes that.
        rows = [row(reports_to="DA-2000000001"), row(reports_to="DA-2000000009", **{rl.REASON: "kept"})]
        approve(rows, dict(self.STORED), person("SUPERVISOR", OTHER_WOREDA, "DA-2000000009"))
        self.assertNotIn(rl.REASON, rows[0])
        self.assertEqual(rows[1][rl.REASON], "kept")

    def test_trimmed_for_a_person_of_another_place(self):
        rows = [row(**{rl.REASON: "  " + REASON + "  "})]
        approve(rows, dict(STORED_DA), person("SUPERVISOR", OTHER_WOREDA))
        self.assertEqual(rows[0][rl.REASON], REASON)

    def test_none_for_a_person_who_fits_the_place_so_a_later_move_is_checked(self):
        rows = [row(reports_to="DA-2000000009", **{rl.REASON: REASON})]
        found = approve(rows, dict(STORED_DA), person("SUPERVISOR", TO_WOREDA, "DA-2000000009"))
        self.assertIsNone(rows[0][rl.REASON])
        found.modified.assert_called_once()
        # The record as applied; a later move with no reason is checked for the place.
        applied = {**STORED_DA, **{k: v for k, v in rows[0].items() if k in STORED_DA}}
        with self.assertRaises(Exception) as raised:
            approve([row(geo_lowest_level_value_id="kebele-ET01010201", geo_code_hierarchy_json=OTHER_WOREDA)],
                    applied, person("SUPERVISOR", TO_WOREDA, "DA-2000000009"))
        self.assertIn("works in another Woreda", message(raised))

    def test_none_without_a_person_reported_to(self):
        for rows, stored in (([row(reports_to="", **{rl.REASON: REASON})], STORED_DA),
                             ([row(**{rl.REASON: REASON})], {**STORED_DA, "reports_to": None})):
            approve(rows, dict(stored), person("SUPERVISOR", OTHER_WOREDA))
            self.assertIsNone(rows[0][rl.REASON])

    def test_a_push_does_not_set_it_and_keeps_the_stored_one(self):
        rows = [row(upstream_reference="FR-DA-0001", position="SENIOR_DA", reports_to="DA-2000000001",
                    geo_code_hierarchy_json=HERE, **{rl.REASON: "From DA Services"})]
        approve(rows, dict(self.STORED), person("SUPERVISOR", OTHER_WOREDA))
        self.assertNotIn(rl.REASON, rows[0])
        # Naming a new person of another Woreda: refused, and no reason may be given.
        with self.assertRaises(Exception) as raised:
            approve([row(upstream_reference="FR-DA-0001", reports_to="DA-2000000009")], dict(self.STORED),
                    person("SUPERVISOR", OTHER_WOREDA, "DA-2000000009"))
        self.assertEqual(message(raised), "Cannot apply this change. Reports to: DA-2000000009 works in another "
                                          "Woreda. Choose a person of this Woreda.")

    def test_nothing_to_set_is_not_written(self):
        found = approve([row(reports_to="DA-2000000001")], dict(self.STORED), person("SUPERVISOR", OTHER_WOREDA))
        found.modified.assert_not_called()


class OtherPlaceSubmitTests(unittest.TestCase):
    sections = staticmethod(SubmitTests.sections)
    submit = SubmitTests.submit

    def test_a_submission_with_a_reason_is_not_asked_the_place(self):
        parent = {"position": "DEVELOPMENT_AGENT", "reports_to": "DA-2000000001", "geo_code_hierarchy_json": HERE,
                  rl.REASON: REASON}
        self.submit(parent, person("SUPERVISOR", OTHER_WOREDA))
        with self.assertRaises(Exception) as raised:
            self.submit({**parent, "position": "SUPERVISOR"}, person("SENIOR_DA", OTHER_WOREDA))
        self.assertIn("does not hold a designation above", message(raised))

    def test_without_one_a_form_is_told_a_reason_may_be_given_a_file_is_not(self):
        parent = {"position": "DEVELOPMENT_AGENT", "reports_to": "DA-2000000001", "geo_code_hierarchy_json": HERE}
        with self.assertRaises(Exception) as raised:
            self.submit(parent, person("SUPERVISOR", OTHER_WOREDA))
        self.assertIn("give the reason", message(raised))
        with self.assertRaises(Exception) as raised:
            self.submit({**parent, "source": "CSV_IMPORT"}, person("SUPERVISOR", OTHER_WOREDA))
        self.assertNotIn("give the reason", message(raised))
        self.assertTrue(message(raised).endswith(USE_THE_FORM), message(raised))


class OtherPlaceStorageTests(unittest.TestCase):
    """The reason is a column of the DA tables, added to old databases at startup,
    and a field a change request on the section may carry."""

    def test_a_column_of_the_register_history_and_intake_tables(self):
        from openg2p_registry_da_extension.register_domain.models.da import (
            G2PIntakeFormDA, G2PRegisterDA, G2PRegisterHistoryDA)
        from openg2p_registry_da_extension.register_domain.schemas.da import G2PSchemaDA

        for model in (G2PRegisterDA, G2PRegisterHistoryDA, G2PIntakeFormDA):
            self.assertIn(rl.REASON, model.__table__.columns, model.__name__)
        self.assertIn(rl.REASON, G2PSchemaDA.__annotations__)

    def test_added_to_old_databases_at_startup(self):
        from openg2p_registry_da_extension import startup_migration as sm

        self.assertEqual(sm.DA_COLUMNS[rl.REASON], "VARCHAR")
        catalog = {"columns": {table: {c: None for c in sm.DA_COLUMNS if c != rl.REASON} for table in sm.DA_TABLES}}
        plan = sm.pending_ddl(catalog)
        for table in sm.DA_TABLES:
            self.assertIn(f'ALTER TABLE "public"."{table}" ADD COLUMN IF NOT EXISTS "{rl.REASON}" VARCHAR', plan)

    def test_the_section_binds_it_so_a_change_request_may_carry_it(self):
        # What the platform's G2PChangeRequestSectionPayloadService allows: every
        # string of an object widget-data-path whose last part is an ORM column.
        from openg2p_registry_da_extension.register_domain.services import required_fields as rf

        self.assertEqual(rf.fields_in_schema(MERGED)[-2:], ["reports_to", rl.REASON])

    def test_the_reason_is_not_required_reports_to_is(self):
        from openg2p_registry_da_extension.register_domain.services import required_fields as rf

        self.assertNotIn(rl.REASON, rf.required_fields_in_schema(MERGED))
        self.assertIn("reports_to", rf.required_fields_in_schema(MERGED))
        record = {"position": "DEVELOPMENT_AGENT", "reports_to": "DA-1", "geo_lowest_level_value_id": "k",
                  "geo_code_hierarchy_json": HERE}
        self.assertEqual(rf.problems(MERGED, record, absent_is_missing=True), [])
        self.assertEqual(rf.problems(MERGED, {**record, "reports_to": None}, absent_is_missing=True),
                         ["fill in Reports to (ID)"])

    def test_hidden_with_reports_to(self):
        from openg2p_registry_da_extension.register_domain.services import required_fields as rf

        hidden = rf.hidden_fields(MERGED, {"position": "ADMIN"})
        self.assertIn("reports_to", hidden)
        self.assertIn(rl.REASON, hidden)
        self.assertNotIn(rl.REASON, rf.hidden_fields(MERGED, {"position": "SUPERVISOR"}))

    def test_position_rights_rule_reports_to_by_its_value(self):
        from openg2p_registry_da_extension.register_domain.services import position_rights as pr

        widget = {"widget": "oan-reports-to", "widget-label": "Reports to (ID)", "oan-change-roles": ["Data Supervisor"],
                  "widget-data-path": {"value": "reg.reports_to", "reason": "reg.reports_to_reason"}}
        rules = pr.field_rules([("Section", {"panels": [{"widgets": [widget]}]}, False)])
        self.assertEqual(sorted(rules), ["reports_to"])


class OtherPlaceNotFromAFileOrAPushTests(unittest.TestCase):
    """A file import and a DA Services push cannot bring a reason: their
    templates, column names and push fields do not name one."""

    def test_the_import_template_and_the_enricher_do_not_map_it(self):
        from openg2p_registry_da_extension.ingestion_pipeline.enricher_services import g2p_da_enricher_services as enricher

        self.assertNotIn(rl.REASON, (SRC / "templates" / "import_file_to_openg2p_da.json.j2").read_text())
        self.assertNotIn(rl.REASON, enricher.COLUMN_ALIASES)
        self.assertNotIn(rl.REASON, set(enricher.DA_SERVICES_FIELDS) | set(enricher.DA_SERVICES_FIELDS.values()))
        self.assertNotIn(rl.REASON, inspect.getsource(enricher))
        record = enricher._build_da_record({"reports_to": "DA-1", rl.REASON: REASON}, "CSV_IMPORT", None, mock.MagicMock())
        self.assertNotIn(rl.REASON, record)


class OtherPlaceMetadataTests(unittest.TestCase):
    SQL = (ZZ_OAN / "97c_designation_location_reporting.sql").read_text()

    def test_reports_to_writes_the_reason(self):
        self.assertIn("'{widgets,1,widget-data-path}', jsonb_build_object(\n"
                      "              'value', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.reports_to',\n"
                      "              'reason', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3f90.reports_to_reason')", self.SQL)
        self.assertIn("'{widgets,1,oan-optional-keys}', '[\"reason\"]'::jsonb", self.SQL)
        self.assertIn("RAISE EXCEPTION 'The DA Reports to does not write the reason for another place'", self.SQL)

    def test_the_widget_reads_and_writes_it(self):
        widget = (Path(__file__).resolve().parents[2] / "ui/staff-ui/overrides/src/oan/widgets/ReportsToWidget.tsx").read_text()
        for text in ("reports_to_other_places: 'Show people from other places'", "reports_to_other_place: 'Other place'",
                     "const REASON_MAX = 200;", "onChange(id === null ? null : { value: id, reason: why })"):
            self.assertIn(text, widget)


if __name__ == "__main__":
    unittest.main()
