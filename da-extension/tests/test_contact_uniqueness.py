"""One email and one phone number per person, across the DA and the Staff
registers (contact_uniqueness, and _check_contacts_unique of both domain
services). The database is replaced by a connection that answers from a list,
so this runs without a database; the SQL itself is run on the local stack.

Imports openg2p_registry_core, so it runs in the container, not on a bare host.
"""

import asyncio
import inspect
import unittest
from unittest import mock

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_da_extension import contact_uniqueness as cu
from openg2p_registry_da_extension import startup_migration as sm
from openg2p_registry_da_extension.register_domain.services import g2p_register_domain_service_da as da_module
from openg2p_registry_da_extension.register_domain.services import g2p_register_domain_service_staff as staff_module
from openg2p_registry_da_extension.register_domain.services.exceptions import EXCEPTION_TYPES
from openg2p_registry_da_extension.register_domain.services.push_status import exception_type
from openg2p_registry_da_extension.register_domain.services.required_fields_mixin import RequiredFieldsMixin

DA, STAFF = cu.REGISTERS
EMAIL, PHONE = cu.RULES
SERVICES = (
    ("DA", da_module.G2PRegisterDomainServiceDA),
    ("Staff", staff_module.G2PRegisterDomainServiceStaff),
)
# One value of each rule, as it is typed.
VALUES = ((EMAIL, "a@example.org"), (PHONE, "0911234567"))


# By default the register holds no value for the record being saved, so every
# value is looked up; TestAKeptValue covers the record that keeps its value.
_NOT_KEPT = mock.patch.object(cu, "kept", mock.AsyncMock(return_value=False))


def setUpModule():
    _NOT_KEPT.start()


def tearDownModule():
    _NOT_KEPT.stop()


def each(*, services=False):
    """(name of the case, [service,] rule, value) for every rule, and for every service when asked."""
    for rule, value in VALUES:
        if not services:
            yield rule.column, rule, value
            continue
        for name, service in SERVICES:
            yield f"{name} {rule.column}", service, rule, value


def check(service, record: dict, owner: tuple):
    lookup = mock.AsyncMock(return_value=owner)
    with mock.patch.object(cu, "find_owner", lookup):
        asyncio.run(service._check_contacts_unique(record))
    return lookup


class TestBothServicesRefuseATakenValue(unittest.TestCase):
    def test_a_free_value_passes(self):
        for case, service, rule, value in each(services=True):
            with self.subTest(case):
                lookup = check(service, {rule.column: value, "internal_record_id": ""}, (None, None))
                lookup.assert_awaited_once_with(rule, value, "", None)

    def test_a_value_of_an_active_record_is_refused_whichever_register_holds_it(self):
        for case, service, rule, value in each(services=True):
            for holder in ("DA-6170653590", "STAFF-1234567890"):
                with self.subTest(case, holder=holder):
                    with self.assertRaises(G2PRegistryException) as raised:
                        check(service, {rule.column: value}, (holder, None))
                    self.assertIn(f"This {rule.label.lower()} is already registered as {holder}", str(raised.exception.message))
                    self.assertNotIn(str(value), str(raised.exception.message))

    def test_a_value_of_a_submission_waiting_for_approval_is_refused(self):
        for case, service, rule, value in each(services=True):
            with self.subTest(case):
                with self.assertRaises(G2PRegistryException) as raised:
                    check(service, {rule.column: value}, (None, "2026DEC04-13332-6706"))
                self.assertIn(
                    f"This {rule.label.lower()} is already in submission 2026DEC04-13332-6706", str(raised.exception.message)
                )

    def test_the_record_itself_is_left_out_of_the_lookup(self):
        for case, service, rule, value in each(services=True):
            with self.subTest(case):
                lookup = check(service, {rule.column: value, "internal_record_id": "0cafd44c"}, (None, None))
                lookup.assert_awaited_once_with(rule, value, "0cafd44c", None)

    def test_a_section_without_the_value_skips_the_lookup(self):
        for case, service, rule, _ in each(services=True):
            for record in ({"first_name": "Abebe"}, {rule.column: None}, {rule.column: ""}, {rule.column: "   "}):
                with self.subTest(case, record=record):
                    check(service, record, ("DA-1", None)).assert_not_awaited()

    def test_a_contact_section_is_asked_about_its_email_and_then_its_phone_number(self):
        for name, service in SERVICES:
            with self.subTest(register=name):
                record = {"email": "a@example.org", "mobile_number": "0911234567", "internal_record_id": "0cafd44c"}
                lookup = check(service, record, (None, None))
                self.assertEqual(
                    lookup.await_args_list,
                    [mock.call(EMAIL, "a@example.org", "0cafd44c", None), mock.call(PHONE, "0911234567", "0cafd44c", None)],
                )

    def test_the_first_value_that_is_taken_is_the_one_reported(self):
        for name, service in SERVICES:
            with self.subTest(register=name):
                with self.assertRaises(G2PRegistryException) as raised:
                    lookup = mock.AsyncMock(side_effect=[(None, None), ("STAFF-1", None)])
                    with mock.patch.object(cu, "find_owner", lookup):
                        asyncio.run(
                            service._check_contacts_unique({"email": "a@example.org", "mobile_number": "0911234567"})
                        )
                self.assertIn("This phone number is already registered as STAFF-1", str(raised.exception.message))

    def test_only_the_phone_number_itself_is_one_person_s(self):
        # The Telegram and the alternate number may be a relative's.
        self.assertEqual([rule.column for rule in cu.RULES], ["email", "mobile_number"])
        for name, service in SERVICES:
            with self.subTest(register=name):
                record = {"telegram_number": "0911234567", "alternate_number": "0911234567"}
                check(service, record, ("DA-1", None)).assert_not_awaited()

    def test_both_services_run_the_check_on_every_save(self):
        # validate_domain_attributes is the one way in for the form, a file, the push and a change request.
        for name, service in SERVICES:
            with self.subTest(register=name):
                self.assertIn(
                    "await self._check_contacts_unique(record)", inspect.getsource(service.validate_domain_attributes)
                )


class TestTheValuesAreAskedAgainAtSubmit(unittest.TestCase):
    """A draft does not hold its values, so the form is checked again when it is sent for approval."""

    @staticmethod
    def submit(record, owner):
        lookup = mock.AsyncMock(return_value=owner)
        with mock.patch.object(cu, "find_owner", lookup):
            asyncio.run(RequiredFieldsMixin._check_contacts_at_submit(record))
        return lookup

    def test_a_free_value_is_submitted(self):
        for case, rule, value in each():
            with self.subTest(case):
                lookup = self.submit({rule.column: value, "internal_record_id": "0cafd44c"}, (None, None))
                lookup.assert_awaited_once_with(rule, value, "0cafd44c", None)

    def test_a_value_another_form_was_submitted_with_stops_the_submit(self):
        for case, rule, value in each():
            with self.subTest(case):
                with self.assertRaises(G2PRegistryException) as raised:
                    self.submit({rule.column: value, "internal_record_id": "0cafd44c"}, (None, "REF-1"))
                message = str(raised.exception.message)
                self.assertTrue(
                    message.startswith(f"Cannot submit for approval. This {rule.label.lower()} is already in submission REF-1"),
                    message,
                )

    def test_a_value_registered_meanwhile_stops_the_submit(self):
        for case, rule, value in each():
            with self.subTest(case):
                with self.assertRaises(G2PRegistryException) as raised:
                    self.submit({rule.column: value}, ("STAFF-1", None))
                self.assertIn("is already registered as STAFF-1", str(raised.exception.message))

    def test_submits_of_one_value_take_turns(self):
        # The lock is taken on the submit's own transaction, before the value is looked up,
        # on the value as it is compared: one lock for every way of writing it.
        for rule, typed, compared in ((EMAIL, " A@Example.org ", "a@example.org"), (PHONE, "+251911234567", "911234567")):
            with self.subTest(rule.column):
                order = []
                session = mock.Mock()
                session.execute = mock.AsyncMock(
                    side_effect=lambda statement, params: order.append((str(statement), params))
                )
                lookup = mock.AsyncMock(side_effect=lambda *_: order.append("lookup") or (None, None))
                with mock.patch.object(cu, "find_owner", lookup):
                    asyncio.run(RequiredFieldsMixin._check_contacts_at_submit({rule.column: typed}, session))
                self.assertEqual(order, [(rule.lock_sql, {"value": compared}), "lookup"])
                lookup.assert_awaited_once_with(rule, typed, "", session)  # asked on the submit's own session
                self.assertIn("pg_advisory_xact_lock", rule.lock_sql)  # released when the submit is committed

    def test_an_email_and_a_phone_number_do_not_wait_for_each_other(self):
        self.assertNotEqual(EMAIL.lock_sql, PHONE.lock_sql)
        self.assertIn("'email:'", EMAIL.lock_sql)
        self.assertIn("'mobile_number:'", PHONE.lock_sql)

    def test_a_save_takes_no_lock(self):
        # Only the submit passes a session; a save asks on a connection of its own and holds nothing.
        for name, service in SERVICES:
            with self.subTest(register=name):
                lookup = check(service, {"email": "a@example.org", "mobile_number": "0911234567"}, (None, None))
                self.assertTrue(all(call.args[3] is None for call in lookup.await_args_list))

    def test_a_form_without_the_values_is_not_looked_up(self):
        self.submit({"first_name": "Abebe"}, ("DA-1", None)).assert_not_awaited()

    def test_the_submit_step_runs_the_check_before_the_platform_takes_the_form(self):
        source = inspect.getsource(RequiredFieldsMixin.finalize_submission_with_session)
        self.assertLess(
            source.index("_check_contacts_at_submit(parent, session)"),
            source.index("super().finalize_submission_with_session"),
        )


class Conn:
    """Answers the four kinds of query of find_owner and keeps them."""

    def __init__(self, tables, registered=None, submissions=None, change_request=None):
        self.tables, self.registered, self.submissions = tables, registered or {}, submissions or {}
        self.change_request = change_request
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, statement, params):
        sql = str(statement)
        self.calls.append((sql, params))
        result = mock.Mock()
        if "information_schema.tables" in sql:
            result.scalars.return_value = [t for t in params["names"] if t in self.tables]
            return result
        if "g2p_register_change_requests" in sql:
            result.scalar_one_or_none.return_value = self.change_request
            return result
        for register in cu.REGISTERS:
            if f'"{register.register_table}"' in sql:
                found = self.registered.get(register.register_table)
                result.first.return_value = None if found is None else (found,)
                return result
            if f'"{register.intake_table}"' in sql:
                result.scalar_one_or_none.return_value = self.submissions.get(register.intake_table)
                return result
        raise AssertionError(f"unexpected query: {sql}")


ALL_TABLES = {DA.register_table, DA.intake_table, STAFF.register_table, STAFF.intake_table}


def find(conn, rule, value, own=""):
    engine = mock.Mock()
    engine.connect.return_value = conn
    with mock.patch.object(cu, "dbengine") as dbengine:
        dbengine.get.return_value = engine
        return asyncio.run(cu.find_owner(rule, value, own))


class TestWhoHoldsAValue(unittest.TestCase):
    def test_no_one_holds_it(self):
        for case, rule, value in each():
            with self.subTest(case):
                conn = Conn(ALL_TABLES)
                self.assertEqual(find(conn, rule, value), (None, None))
                # both registers and both intake tables were asked, about this rule's column
                asked = " ".join(sql for sql, _ in conn.calls)
                for table in ALL_TABLES:
                    self.assertIn(f'"{table}"', asked)
                self.assertIn(f'"{rule.column}"', asked)

    def test_an_active_da_holds_it(self):
        for case, rule, value in each():
            with self.subTest(case):
                conn = Conn(ALL_TABLES, registered={DA.register_table: "DA-1"})
                self.assertEqual(find(conn, rule, value), ("DA-1", None))

    def test_an_active_staff_member_holds_it(self):
        for case, rule, value in each():
            with self.subTest(case):
                conn = Conn(ALL_TABLES, registered={STAFF.register_table: "STAFF-1"})
                self.assertEqual(find(conn, rule, value), ("STAFF-1", None))

    def test_a_submission_of_either_register_holds_it(self):
        for case, rule, value in each():
            for table in (DA.intake_table, STAFF.intake_table):
                with self.subTest(case, table=table):
                    self.assertEqual(find(Conn(ALL_TABLES, submissions={table: "REF-1"}), rule, value), (None, "REF-1"))

    def test_a_registered_record_is_reported_before_a_submission(self):
        for case, rule, value in each():
            with self.subTest(case):
                conn = Conn(
                    ALL_TABLES, registered={STAFF.register_table: "STAFF-1"}, submissions={DA.intake_table: "REF-1"}
                )
                self.assertEqual(find(conn, rule, value), ("STAFF-1", None))

    def test_a_record_without_an_id_yet_is_still_a_holder(self):
        for case, rule, value in each():
            with self.subTest(case):
                conn = Conn(ALL_TABLES, registered={DA.register_table: ""})
                self.assertEqual(find(conn, rule, value), ("another record", None))

    def test_the_email_is_compared_trimmed_and_in_lower_case_and_the_own_record_is_passed(self):
        conn = Conn(ALL_TABLES)
        find(conn, EMAIL, "  Abc.Def@Example.ORG ", own="0cafd44c")
        self.assertTrue(conn.calls[1:])
        for _sql, params in conn.calls[1:]:
            self.assertEqual(params, {"value": "abc.def@example.org", "own": "0cafd44c"})

    def test_every_way_of_writing_a_phone_number_is_compared_as_one_number(self):
        for typed in ("0911234567", "+251911234567", "911234567", "+251 911 234 567", "0911-234-567", 911234567):
            with self.subTest(typed=typed):
                conn = Conn(ALL_TABLES)
                find(conn, PHONE, typed, own="0cafd44c")
                self.assertTrue(conn.calls[1:])
                for _sql, params in conn.calls[1:]:
                    self.assertEqual(params, {"value": "911234567", "own": "0cafd44c"})

    def test_a_caller_with_a_session_is_answered_on_it_and_no_other_connection_is_opened(self):
        for case, rule, value in each():
            with self.subTest(case):
                conn = Conn(ALL_TABLES, registered={DA.register_table: "DA-1"})
                with mock.patch.object(cu, "dbengine") as dbengine:
                    self.assertEqual(asyncio.run(cu.find_owner(rule, value, "", conn)), ("DA-1", None))
                dbengine.get.assert_not_called()

    def test_a_blank_value_asks_nothing(self):
        for rule, blanks in ((EMAIL, (None, "", "   ")), (PHONE, (None, "", "   ", "n/a", "-"))):
            for blank in blanks:
                with self.subTest(rule.column, blank=blank):
                    conn = Conn(ALL_TABLES)
                    self.assertEqual(find(conn, rule, blank), (None, None))
                    self.assertEqual(conn.calls, [])

    def test_a_register_whose_tables_do_not_exist_is_left_out(self):
        for case, rule, value in each():
            with self.subTest(case):
                conn = Conn({DA.register_table, DA.intake_table})
                self.assertEqual(find(conn, rule, value), (None, None))
                self.assertFalse([sql for sql, _ in conn.calls if "staffs" in sql and "information_schema" not in sql])


class TestAWaitingChangeRequest(unittest.TestCase):
    """A change request that waits for its approvers holds the value it gives
    its record, and is asked again when it is applied."""

    def test_a_waiting_change_request_of_another_record_holds_the_value(self):
        for case, rule, value in each():
            with self.subTest(case):
                conn = Conn(ALL_TABLES, change_request="CR-1")
                self.assertEqual(find(conn, rule, value, own="rec-1"), (None, "change request CR-1"))
                message = rule.duplicate_message(value, None, "change request CR-1")
                self.assertEqual(
                    message, f"This {rule.label.lower()} is already in change request CR-1, which is waiting for a decision."
                )
                self.assertEqual(exception_type(message), rule.exception_type)

    def test_a_record_and_a_submission_are_reported_before_a_change_request(self):
        for case, rule, value in each():
            with self.subTest(case):
                conn = Conn(ALL_TABLES, submissions={DA.intake_table: "REF-1"}, change_request="CR-1")
                self.assertEqual(find(conn, rule, value), (None, "REF-1"))

    def test_the_change_request_query(self):
        for rule in cu.RULES:
            with self.subTest(rule.column):
                sql = rule.change_request_sql()
                self.assertIn("cr.approval_status = 'PENDING'", sql)
                self.assertIn("cr.internal_record_id::text <> :own", sql)
                self.assertIn("NOT IN ('DELETE', 'NO_CHANGE')", sql)
                column = f"(item ->> '{rule.column}')"
                self.assertIn(f"{rule.key_of(column)} = :value", sql)

    def apply(self, service, rows, owner):
        payload = mock.Mock(change_payload=rows)
        session = mock.Mock(get=mock.AsyncMock(return_value=payload), execute=mock.AsyncMock())
        lookup = mock.AsyncMock(return_value=owner)
        change_request = mock.Mock(change_request_id="CR-9", internal_record_id="rec-1")
        with mock.patch.object(cu, "find_owner", lookup), \
                mock.patch.object(service.__mro__[1], "pre_approve", new=mock.AsyncMock()):
            asyncio.run(service.__new__(service).pre_approve(change_request, session))
        return lookup, session

    def test_a_value_taken_while_the_change_waited_stops_it_with_the_reason(self):
        for case, service, rule, value in each(services=True):
            with self.subTest(case):
                with self.assertRaises(G2PRegistryException) as raised:
                    self.apply(service, [{"edit_action": "UPDATE", rule.column: value}], ("DA-7", None))
                message = str(raised.exception.message)
                self.assertTrue(message.startswith(f"Cannot apply this change. This {rule.label.lower()} is already registered as DA-7"), message)
                self.assertNotIn(str(value), message)

    def test_a_free_value_is_applied_and_the_record_itself_is_left_out(self):
        for case, service, rule, value in each(services=True):
            with self.subTest(case):
                lookup, session = self.apply(service, [{"edit_action": "UPDATE", rule.column: value}], (None, None))
                self.assertEqual(lookup.await_args.args[2], "rec-1")
                self.assertIs(lookup.await_args.args[3], session)  # on the approval's session, with its lock

    def test_rows_that_change_nothing_ask_nothing(self):
        for name, service in SERVICES:
            with self.subTest(name):
                lookup, _ = self.apply(service, [{"edit_action": "NO_CHANGE", "email": "a@example.org"},
                                                 {"edit_action": "UPDATE", "department": "X"}], ("DA-7", None))
                lookup.assert_not_awaited()


class TestAChangeRequestRowWithoutItsRecordId(unittest.TestCase):
    def test_the_record_the_change_request_is_for_is_left_out(self):
        # A section is sent whole, so a row carries the record's own number; the row may not name the record.
        from openg2p_registry_da_extension.register_domain.services.change_target import change_target

        for case, service, rule, value in each(services=True):
            with self.subTest(case):
                token = change_target.set("rec-of-the-change")
                try:
                    lookup = check(service, {rule.column: value}, (None, None))
                finally:
                    change_target.reset(token)
                self.assertEqual(lookup.await_args.args[2], "rec-of-the-change")


class TestTheWorker(unittest.TestCase):
    def test_the_worker_puts_the_da_intake_service_in_front_too(self):
        # The worker saves and submits file rows and DA Services pushes, so the submit-step checks run there.
        import openg2p_registry_da_extension as package

        source = inspect.getsource(package)
        self.assertIn("install_da_intake_guard()", source)
        self.assertIn("worker_process_init", source)


class TestAKeptValue(unittest.TestCase):
    """Only a new or changed value is looked up: a record that already shared a
    value before the rule can still be saved, and nothing new can be shared."""

    def test_a_value_the_record_already_has_is_not_looked_up(self):
        for case, service, rule, value in each(services=True):
            with self.subTest(case):
                with mock.patch.object(cu, "kept", mock.AsyncMock(return_value=True)) as kept:
                    lookup = check(service, {"internal_record_id": "rec-1", rule.column: value}, ("DA-7", None))
                kept.assert_awaited()
                lookup.assert_not_awaited()

    def test_a_changed_value_is_looked_up(self):
        for case, service, rule, value in each(services=True):
            with self.subTest(case):
                with self.assertRaises(G2PRegistryException):
                    check(service, {"internal_record_id": "rec-1", rule.column: value}, ("DA-7", None))

    def test_a_new_record_is_not_asked_what_it_keeps(self):
        with mock.patch.object(cu, "kept", mock.AsyncMock(return_value=True)) as kept:
            with self.assertRaises(G2PRegistryException):
                check(SERVICES[0][1], {"mobile_number": "0911234567"}, ("DA-7", None))
        kept.assert_not_awaited()

    def stored(self, value):
        class Conn:
            def __init__(self):
                self.calls = []

            async def execute(self, statement, params):
                sql = str(statement); self.calls.append((sql, params))
                result = mock.Mock()
                if "information_schema" in sql:
                    result.scalars.return_value = list(params["names"])
                else:
                    result.first.return_value = None if value is None or "g2p_register_das" not in sql else (value,)
                return result
        return Conn()

    def test_the_stored_value_is_compared_as_the_rule_compares_it(self):
        cases = ((PHONE, "+251 911 234 567", "0911234567", True), (PHONE, "0911234567", "0911234568", False),
                 (EMAIL, " A@Example.org ", "a@example.org", True), (EMAIL, "a@example.org", "b@example.org", False),
                 (PHONE, None, "0911234567", False))
        for rule, stored, sent, expected in cases:
            with self.subTest(rule.column, stored=stored, sent=sent):
                conn = self.stored(stored)
                self.assertIs(asyncio.run(cu._kept(rule, sent, "rec-1", conn)), expected)
                self.assertTrue(any(params == {"own": "rec-1"} for _sql, params in conn.calls))


class TestHowAValueIsCompared(unittest.TestCase):
    """The SQL of a rule and its Python say the same thing; the SQL is run on the local stack."""

    def test_an_email_without_its_spaces_and_capitals(self):
        self.assertEqual(EMAIL.key_of('"email"'), 'lower(btrim("email"))')
        self.assertEqual(EMAIL.key("  Abc.Def@Example.ORG "), "abc.def@example.org")
        self.assertEqual(EMAIL.key(None), "")

    def test_a_phone_number_by_its_nine_national_digits(self):
        self.assertEqual(
            PHONE.key_of('"mobile_number"'), "right(regexp_replace(\"mobile_number\", '[^0-9]', '', 'g'), 9)"
        )
        for typed in ("0911234567", "+251911234567", "911234567", "251911234567", " 0911 234 567 "):
            with self.subTest(typed=typed):
                self.assertEqual(PHONE.key(typed), "911234567")
        self.assertEqual(PHONE.key(None), "")

    def test_two_numbers_stay_two_numbers(self):
        self.assertNotEqual(PHONE.key("0911234567"), PHONE.key("0911234568"))
        self.assertNotEqual(PHONE.key("0911234567"), PHONE.key("0711234567"))  # another operator's range
        self.assertEqual(PHONE.key("0111234567"), "111234567")  # a landline


class TestTheQueries(unittest.TestCase):
    def test_only_an_active_record_other_than_this_one_holds_a_value(self):
        for rule in cu.RULES:
            for register in cu.REGISTERS:
                with self.subTest(rule.column, table=register.register_table):
                    sql = rule.registered_sql(register)
                    self.assertIn(f'"{register.register_table}"', sql)
                    self.assertIn("\"record_status\" = 'ACTIVE'", sql)
                    self.assertIn('"internal_record_id"::text <> :own', sql)
                    column = f'"{rule.column}"'
                    self.assertIn(f"WHERE {rule.key_of(column)} = :value", sql)

    def test_a_draft_or_a_rejected_submission_does_not_hold_a_value(self):
        for rule in cu.RULES:
            for register in cu.REGISTERS:
                with self.subTest(rule.column, table=register.intake_table):
                    sql = rule.submission_sql(register)
                    self.assertIn(f'"{register.intake_table}"', sql)
                    self.assertIn("s.draft_status = 'FINAL'", sql)
                    self.assertIn("s.approval_status = 'PENDING'", sql)
                    self.assertIn("s.approval_status = 'APPROVED' AND s.register_ingest_process_status NOT IN", sql)
                    self.assertNotIn("REJECTED", sql)
                    self.assertIn("f.internal_record_id::text <> :own", sql)
                    column = f'f."{rule.column}"'
                    self.assertIn(f"WHERE {rule.key_of(column)} = :value", sql)

    def test_the_queries_are_the_ones_the_email_rule_had(self):
        self.assertIn('WHERE lower(btrim("email")) = :value', EMAIL.registered_sql(DA))
        self.assertIn('WHERE lower(btrim(f."email")) = :value', EMAIL.submission_sql(DA))

    def test_the_other_numbers_of_a_person_are_not_compared(self):
        for rule in cu.RULES:
            for register in cu.REGISTERS:
                both = rule.registered_sql(register) + rule.submission_sql(register)
                self.assertNotIn("telegram", both)
                self.assertNotIn("alternate", both)

    def test_the_rules_cover_the_da_and_the_staff_registers(self):
        self.assertEqual(
            [(r.register_table, r.intake_table) for r in cu.REGISTERS],
            [("g2p_register_das", "g2p_intake_form_das"), ("g2p_register_staffs", "g2p_intake_form_staffs")],
        )


class TestMessagesAndPushStatus(unittest.TestCase):
    def test_messages(self):
        for case, rule, value in each():
            with self.subTest(case):
                self.assertIsNone(rule.duplicate_message(value, None, None))
                self.assertIn("is already registered as STAFF-1", rule.duplicate_message(value, "STAFF-1", None))
                self.assertIn("is already in submission REF", rule.duplicate_message(value, None, "REF"))

    def test_the_reasons_as_the_user_reads_them(self):
        self.assertEqual(
            EMAIL.duplicate_message("a@example.org", "DA-1", None),
            "This email is already registered as DA-1. "
            "Two people cannot share an email: enter this person's own email.",
        )
        self.assertEqual(
            PHONE.duplicate_message("0911234567", "DA-1", None),
            "This phone number is already registered as DA-1. "
            "Two people cannot share a phone number: enter this person's own number.",
        )
        self.assertEqual(
            PHONE.duplicate_message("0911234567", None, "REF-1"),
            "This phone number is already in submission REF-1, which is waiting for a decision.",
        )

    def test_each_reason_has_its_own_exception_type_and_a_fayda_reason_stays_a_duplicate_identity(self):
        for rule, value, kind in ((EMAIL, "a@example.org", "DUPLICATE_EMAIL"), (PHONE, "0911234567", "DUPLICATE_PHONE")):
            with self.subTest(rule.column):
                self.assertEqual(rule.exception_type, kind)
                self.assertEqual(exception_type(rule.duplicate_message(value, "DA-1", None)), kind)
                self.assertEqual(exception_type(rule.duplicate_message(value, None, "REF")), kind)
                # wrapped by the pipeline, and by the submit step
                self.assertEqual(
                    exception_type(f"Validation failed: {rule.label} {value} is already registered as DA-1. Two ..."), kind
                )
                self.assertEqual(
                    exception_type(
                        f"Cannot submit for approval. {rule.label} {value} is already in submission REF, which ..."
                    ),
                    kind,
                )
        self.assertEqual(exception_type("Fayda ID 1 is already registered as DA-1."), "DUPLICATE_IDENTITY")
        self.assertEqual(exception_type("Fayda ID 1 is already in submission REF, which is waiting"), "DUPLICATE_IDENTITY")

    def test_a_number_in_the_wrong_format_is_not_a_duplicate(self):
        reason = "Phone number: enter an Ethiopian phone number, for example 0911234567."
        self.assertEqual(exception_type(reason), "INVALID_FIELD")

    def test_the_exceptions_list_can_be_filtered_by_each_type(self):
        for rule in cu.RULES:
            self.assertIn(rule.exception_type, EXCEPTION_TYPES)


class PlanConn:
    """Answers "how many values are shared" per (table, column)."""

    def __init__(self, shared):
        self.shared, self.asked = shared, []

    async def execute(self, statement, *_):
        sql = str(statement)
        self.asked.append(sql)
        result = mock.Mock()
        table = next((r.register_table for r in cu.REGISTERS if f'"{r.register_table}"' in sql), None)
        column = next((rule.column for rule in cu.RULES if f'"{rule.column}"' in sql), None)
        result.scalar_one.return_value = self.shared.get((table, column), 0)
        result.scalars.return_value.all.return_value = []
        return result


def plan(catalog, shared=None):
    conn = PlanConn(shared or {})
    with mock.patch.object(sm, "read_catalog", mock.AsyncMock(return_value=catalog)), mock.patch.object(
        sm, "pending_ddl", return_value=[]
    ):
        return asyncio.run(sm._plan(conn)), conn


def catalog(tables, indexes=(), columns=("email", "mobile_number")):
    return {
        "columns": {t: dict.fromkeys(columns) for t in tables},
        "indexes": {sm.FAYDA_INDEX, *indexes},
        "triggers": set(),
    }


class TestTheUniqueIndex(unittest.TestCase):
    BOTH = [DA.register_table, STAFF.register_table]

    def test_the_email_index_is_on_the_active_records_emails_without_regard_to_case(self):
        ddl = sm.contact_index_ddl(EMAIL, DA)
        self.assertIn('CREATE UNIQUE INDEX IF NOT EXISTS "ux_g2p_register_das_email_active"', ddl)
        self.assertIn('((lower(btrim("email"))))', ddl)
        self.assertIn("WHERE record_status = 'ACTIVE' AND \"email\" IS NOT NULL AND lower(btrim(\"email\")) <> ''", ddl)

    def test_the_phone_index_is_on_the_active_records_national_numbers(self):
        ddl = sm.contact_index_ddl(PHONE, STAFF)
        self.assertIn('CREATE UNIQUE INDEX IF NOT EXISTS "ux_g2p_register_staffs_mobile_number_active"', ddl)
        key = "right(regexp_replace(\"mobile_number\", '[^0-9]', '', 'g'), 9)"
        self.assertIn(f"(({key}))", ddl)
        self.assertIn(f"WHERE record_status = 'ACTIVE' AND \"mobile_number\" IS NOT NULL AND {key} <> ''", ddl)

    def test_the_index_names_are_the_ones_the_email_rule_had(self):
        # An environment that already has the email index is not given a second one.
        self.assertEqual(EMAIL.index(DA), "ux_g2p_register_das_email_active")
        self.assertEqual(EMAIL.index(STAFF), "ux_g2p_register_staffs_email_active")

    def test_each_register_gets_an_index_for_each_rule(self):
        statements, _ = plan(catalog(self.BOTH))
        self.assertEqual(
            statements,
            [
                sm.contact_index_ddl(EMAIL, DA),
                sm.contact_index_ddl(EMAIL, STAFF),
                sm.contact_index_ddl(PHONE, DA),
                sm.contact_index_ddl(PHONE, STAFF),
            ],
        )

    def test_an_index_that_exists_is_not_planned_again(self):
        existing = [rule.index(register) for rule in cu.RULES for register in cu.REGISTERS]
        statements, _ = plan(catalog(self.BOTH, indexes=existing))
        self.assertEqual(statements, [])

    def test_an_environment_with_the_email_indexes_gets_the_phone_ones(self):
        statements, _ = plan(catalog(self.BOTH, indexes=[EMAIL.index(DA), EMAIL.index(STAFF)]))
        self.assertEqual(statements, [sm.contact_index_ddl(PHONE, DA), sm.contact_index_ddl(PHONE, STAFF)])

    def test_a_register_whose_table_does_not_exist_is_left_alone(self):
        statements, _ = plan(catalog([DA.register_table]))
        self.assertEqual(statements, [sm.contact_index_ddl(EMAIL, DA), sm.contact_index_ddl(PHONE, DA)])

    def test_a_table_without_the_column_is_left_alone(self):
        statements, _ = plan(catalog(self.BOTH, columns=("email",)))
        self.assertEqual(statements, [sm.contact_index_ddl(EMAIL, DA), sm.contact_index_ddl(EMAIL, STAFF)])

    def test_shared_emails_leave_the_index_out_and_do_not_stop_startup(self):
        with self.assertLogs(sm._logger, "WARNING") as logs:
            statements, _ = plan(catalog(self.BOTH), shared={(DA.register_table, "email"): 3})
        self.assertEqual(
            statements,
            [sm.contact_index_ddl(EMAIL, STAFF), sm.contact_index_ddl(PHONE, DA), sm.contact_index_ddl(PHONE, STAFF)],
        )
        self.assertEqual(len(logs.output), 1)
        self.assertIn("ux_g2p_register_das_email_active: 3 emails are shared", logs.output[0])
        self.assertNotIn("@", logs.output[0])  # the emails themselves are not logged

    def test_shared_phone_numbers_leave_the_index_out_and_do_not_stop_startup(self):
        with self.assertLogs(sm._logger, "WARNING") as logs:
            statements, conn = plan(catalog(self.BOTH), shared={(DA.register_table, "mobile_number"): 7})
        self.assertEqual(
            statements,
            [sm.contact_index_ddl(EMAIL, DA), sm.contact_index_ddl(EMAIL, STAFF), sm.contact_index_ddl(PHONE, STAFF)],
        )
        self.assertEqual(len(logs.output), 1)
        self.assertIn("ux_g2p_register_das_mobile_number_active: 7 phone numbers are shared", logs.output[0])
        self.assertNotRegex(logs.output[0], r"[0-9]{9}")  # the numbers themselves are not logged
        # counted by the number as it is compared, among the rows that hold one
        counted = next(sql for sql in conn.asked if '"g2p_register_das"' in sql and '"mobile_number"' in sql)
        key = PHONE.key_of('"mobile_number"')
        self.assertIn(f"WHERE {PHONE.held_sql} GROUP BY {key} HAVING COUNT(*) > 1", counted)


if __name__ == "__main__":
    unittest.main()
