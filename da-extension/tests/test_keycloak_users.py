"""A Keycloak account for each person in the DA register (keycloak_users.py)."""

import json
import os
import unittest
from unittest import mock

import httpx

from openg2p_registry_da_extension import keycloak_users as ku

CFG = {"attribute": "da_record_id", "roles": {}, "batch": 25, "max_attempts": 10, "retry_seconds": 600}
INVITE = {**CFG, "invite_email": True, "invite_actions": ["UPDATE_PASSWORD"], "invite_link_seconds": 259200,
          "invite_client_id": "", "invite_redirect_uri": "", "token_url": "https://kc.example/token",
          "client_id": "registry", "client_secret": "s", "admin_url": "https://kc.example/admin/realms/staff"}
RECORD = {"internal_record_id": "rec-1", "functional_record_id": "DA-1000000001", "first_name": " Almaz ",
          "middle_name": "Kassa", "last_name": "Desta", "email": "Almaz.Kassa@Example.org", "position": "SUPERVISOR"}


class Admin:
    """Keycloak, as far as ensure_user uses it."""

    def __init__(self, users=None, keeps_attribute=True, taken_emails=()):
        self.users = {u["id"]: u for u in users or []}
        self.keeps_attribute, self.taken_emails = keeps_attribute, set(taken_emails)
        self.created, self.roles = [], []

    def find(self, **query):
        (key, value), = query.items()
        return next((u for u in self.users.values() if u.get(key) == value), None)

    def get(self, user_id):
        return self.users[user_id]

    def create(self, user):
        if user.get("email") in self.taken_emails or self.find(username=user["username"]):
            return None
        stored = {**user, "id": f"kc-{len(self.users) + 1}"}
        if not self.keeps_attribute:
            stored["attributes"] = {}
        self.users[stored["id"]] = stored
        self.created.append(user)
        return stored["id"]

    def set_attribute(self, user, name, value):
        if self.keeps_attribute:
            self.users[user["id"]] = {**self.users[user["id"]], "attributes": {name: [value]}}

    def give_roles(self, user_id, roles):
        self.roles.append((user_id, roles))


class UserTests(unittest.TestCase):
    def test_the_username_is_the_da_id_and_the_attribute_the_records_own_id(self):
        user = ku.user_representation(RECORD, CFG)
        self.assertEqual(user["username"], "DA-1000000001")
        self.assertEqual(user["attributes"], {"da_record_id": ["rec-1"]})
        self.assertEqual((user["firstName"], user["lastName"], user["email"]),
                         ("Almaz", "Kassa Desta", "almaz.kassa@example.org"))
        self.assertTrue(user["enabled"])

    def test_an_account_is_never_given_a_sign_in_secret(self):
        # Nobody can sign in until the person sets their own through the invite mail.
        self.assertNotIn("credentials", ku.user_representation(RECORD, CFG))
        self.assertNotIn("credentials", ku.user_representation(RECORD, INVITE))

    def test_the_old_shared_first_secret_setting_does_nothing(self):
        env = {"DA_KEYCLOAK_INITIAL_PASSWORD": "one-for-everyone", "DA_KEYCLOAK_FORCE_PASSWORD_CHANGE": "false"}
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = ku.settings()
        self.assertNotIn("credentials", ku.user_representation(RECORD, cfg))
        self.assertNotIn("one-for-everyone", repr(cfg))
        source = open(ku.__file__).read()
        self.assertNotIn("DA_KEYCLOAK_INITIAL_PASSWORD", source)
        self.assertNotIn("DA_KEYCLOAK_FORCE_PASSWORD_CHANGE", source)

    def test_a_record_without_an_email_sends_none(self):
        self.assertNotIn("email", ku.user_representation({**RECORD, "email": None}, CFG))


class RoleTests(unittest.TestCase):
    MAPPING = {"*": ["da-services:User"], "SUPERVISOR": ["da-services:Supervisor", "offline_access"]}

    def test_a_position_gets_the_roles_of_everyone_and_its_own(self):
        self.assertEqual(ku.roles_for("SUPERVISOR", self.MAPPING),
                         [("da-services", "User"), ("da-services", "Supervisor"), (None, "offline_access")])

    def test_a_position_that_is_not_listed_gets_the_roles_of_everyone(self):
        self.assertEqual(ku.roles_for("ADMIN", self.MAPPING), [("da-services", "User")])
        self.assertEqual(ku.roles_for(None, {}), [])

    def test_a_setting_that_is_not_a_json_object_gives_no_roles(self):
        with self.assertLogs("da-keycloak-users", level="ERROR"):
            self.assertEqual(ku.role_mapping("not json"), {})
        with self.assertLogs("da-keycloak-users", level="ERROR"):
            self.assertEqual(ku.role_mapping('["a"]'), {})
        self.assertEqual(ku.role_mapping('{"*": ["a:b"], "X": "not a list"}'), {"*": ["a:b"]})


class EnsureUserTests(unittest.TestCase):
    def test_a_new_person_gets_an_account_with_their_roles(self):
        admin = Admin()
        cfg = {**CFG, "roles": {"SUPERVISOR": ["da-services:Supervisor"]}}
        user_id, status = ku.ensure_user(admin, RECORD, cfg)
        self.assertEqual(status, "CREATED")
        self.assertEqual(admin.users[user_id]["attributes"], {"da_record_id": ["rec-1"]})
        self.assertEqual(admin.roles, [(user_id, [("da-services", "Supervisor")])])

    def test_a_username_keycloak_already_has_is_linked_not_created_again(self):
        admin = Admin([{"id": "kc-9", "username": "DA-1000000001", "attributes": {}}])
        user_id, status = ku.ensure_user(admin, RECORD, CFG)
        self.assertEqual((user_id, status), ("kc-9", "LINKED"))
        self.assertEqual(admin.created, [])
        self.assertEqual(admin.users["kc-9"]["attributes"], {"da_record_id": ["rec-1"]})

    def test_an_email_keycloak_already_has_links_that_account(self):
        admin = Admin([{"id": "kc-3", "username": "almaz", "email": "almaz.kassa@example.org", "attributes": {}}],
                      taken_emails={"almaz.kassa@example.org"})
        user_id, status = ku.ensure_user(admin, RECORD, CFG)
        self.assertEqual((user_id, status), ("kc-3", "LINKED"))
        self.assertEqual(admin.users["kc-3"]["attributes"], {"da_record_id": ["rec-1"]})

    def test_an_account_that_belongs_to_another_record_is_not_taken_over(self):
        # Two records with one email: the second must not get the first one's account.
        admin = Admin([{"id": "kc-3", "username": "da-2000000002", "email": "almaz.kassa@example.org",
                        "attributes": {"da_record_id": ["rec-other"]}}],
                      taken_emails={"almaz.kassa@example.org"})
        with self.assertRaises(ValueError) as raised:
            ku.ensure_user(admin, RECORD, CFG)
        self.assertIn("already belongs to another record (rec-other)", str(raised.exception))
        self.assertEqual(admin.users["kc-3"]["attributes"], {"da_record_id": ["rec-other"]})
        self.assertEqual(admin.roles, [])

    def test_running_again_for_the_same_record_changes_nothing(self):
        admin = Admin()
        first = ku.ensure_user(admin, RECORD, CFG)
        second = ku.ensure_user(admin, RECORD, CFG)
        self.assertEqual((first[1], second[1], first[0]), ("CREATED", "LINKED", second[0]))
        self.assertEqual(len(admin.created), 1)

    def test_an_attribute_keycloak_does_not_keep_is_reported(self):
        with self.assertRaises(ValueError) as raised:
            ku.ensure_user(Admin(keeps_attribute=False), RECORD, CFG)
        self.assertIn("add it to the realm's user profile", str(raised.exception))


class SettingsTests(unittest.TestCase):
    def test_the_admin_address_follows_the_token_address(self):
        self.assertEqual(ku.admin_url_of("https://kc.example/realms/staff/protocol/openid-connect/token"),
                         "https://kc.example/admin/realms/staff")
        self.assertEqual(ku.admin_url_of("https://kc.example/auth/realms/staff/protocol/openid-connect/token"),
                         "https://kc.example/auth/admin/realms/staff")
        self.assertEqual(ku.admin_url_of("nonsense"), "")

    def test_it_is_off_until_switched_on(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(ku.settings()["enabled"])
        with mock.patch.dict(os.environ, {"DA_KEYCLOAK_USERS_ENABLED": "true"}, clear=True):
            self.assertTrue(ku.settings()["enabled"])

    def test_the_service_account_defaults_to_the_one_the_worker_already_has(self):
        env = {"REGISTRY_CELERY_WORKERS_MASTER_DATA_TOKEN_URL": "http://kc/realms/staff/protocol/openid-connect/token",
               "REGISTRY_CELERY_WORKERS_MASTER_DATA_CLIENT_ID": "da-registry-backend",
               "REGISTRY_CELERY_WORKERS_MASTER_DATA_CLIENT_SECRET": "s"}
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = ku.settings()
        self.assertEqual((cfg["client_id"], cfg["admin_url"], cfg["attribute"]),
                         ("da-registry-backend", "http://kc/admin/realms/staff", "da_record_id"))

    def test_when_off_a_run_does_nothing_and_never_raises(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(ku, "sync_pending") as sync:
            ku.run_quietly()
        sync.assert_not_called()


class StatementTests(unittest.TestCase):
    def test_only_active_records_with_a_real_da_id_are_taken(self):
        self.assertIn("d.record_status = 'ACTIVE'", ku.PENDING)
        self.assertIn("NOT LIKE 'TEMP-%'", ku.PENDING)

    def test_a_record_already_done_is_not_taken_again_and_a_failure_waits_before_its_next_try(self):
        self.assertIn("k.internal_record_id IS NULL", ku.PENDING)
        self.assertIn("k.status = 'FAILED' AND k.attempts < :max_attempts", ku.PENDING)
        self.assertIn("make_interval(secs => :retry_seconds)", ku.PENDING)

    def test_the_table_is_created_only_when_missing_and_nothing_is_dropped(self):
        self.assertIn("CREATE TABLE IF NOT EXISTS", ku.CREATE_TABLE)
        for statement in (ku.CREATE_TABLE, ku.PENDING, ku.RECORD_OUTCOME):
            self.assertNotIn("DROP", statement)
            self.assertNotIn("g2p_register_das\" SET", statement)

    def test_no_sign_in_secret_is_ever_logged(self):
        source = open(ku.__file__).read()
        for line in source.splitlines():
            if "_logger." in line:
                self.assertNotIn("password", line.lower())
                self.assertNotIn("credentials", line.lower())


def keycloak(answers):
    """A KeycloakAdmin whose HTTP calls go to `answers(request)`; the calls are kept."""
    calls = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 300})
        return answers(request)

    cfg = dict(INVITE)
    return ku.KeycloakAdmin(cfg, httpx.Client(transport=httpx.MockTransport(handle))), cfg, calls


class Rows:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def __iter__(self):
        return iter(self.rows)


class Conn:
    """A database connection, as far as the invite step uses it."""

    def __init__(self, waiting=(), columns=()):
        self.waiting, self.columns = list(waiting), list(columns)
        self.outcomes, self.statements, self.commits = [], [], 0

    def execute(self, statement, params=None):
        sql = str(statement)
        self.statements.append(sql)
        if sql == ku.INVITES_PENDING:
            return Rows(self.waiting)
        if sql == ku.EXISTING_COLUMNS:
            return Rows([(name,) for name in self.columns])
        if sql == ku.INVITE_OUTCOME:
            self.outcomes.append(params)
        return Rows([])

    def commit(self):
        self.commits += 1


class InviteSettingsTests(unittest.TestCase):
    def test_the_mail_is_on_unless_switched_off(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            cfg = ku.settings()
        self.assertTrue(cfg["invite_email"])
        self.assertEqual((cfg["invite_actions"], cfg["invite_link_seconds"]), (["UPDATE_PASSWORD"], 259200))
        for value, on in (("true", True), ("yes", True), ("", True), ("false", False), ("FALSE", False)):
            with mock.patch.dict(os.environ, {"DA_KEYCLOAK_INVITE_EMAIL": value}, clear=True):
                self.assertEqual(ku.settings()["invite_email"], on, value)

    def test_the_actions_the_link_time_and_the_landing_place_can_be_set(self):
        env = {"DA_KEYCLOAK_INVITE_ACTIONS": " UPDATE_PASSWORD , VERIFY_EMAIL ,",
               "DA_KEYCLOAK_INVITE_LINK_SECONDS": "3600", "DA_KEYCLOAK_INVITE_CLIENT_ID": "staff-portal",
               "DA_KEYCLOAK_INVITE_REDIRECT_URI": "https://da.example/"}
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = ku.settings()
        self.assertTrue(cfg["invite_email"])
        self.assertEqual(cfg["invite_actions"], ["UPDATE_PASSWORD", "VERIFY_EMAIL"])
        self.assertEqual((cfg["invite_link_seconds"], cfg["invite_client_id"], cfg["invite_redirect_uri"]),
                         (3600, "staff-portal", "https://da.example/"))


class WhoIsInvitedTests(unittest.TestCase):
    def test_an_account_created_here_with_an_email_waits_for_its_mail(self):
        self.assertEqual(ku.invite_status_for(RECORD, "CREATED", INVITE), "PENDING")

    def test_an_account_without_an_email_is_marked_and_not_tried(self):
        self.assertEqual(ku.invite_status_for({**RECORD, "email": "  "}, "CREATED", INVITE), "NO_EMAIL")
        self.assertEqual(ku.invite_status_for({**RECORD, "email": None}, "CREATED", INVITE), "NO_EMAIL")

    def test_an_account_keycloak_already_had_is_not_invited(self):
        # It keeps the sign-in it has; a link would let its mailbox reset it.
        self.assertIsNone(ku.invite_status_for(RECORD, "LINKED", INVITE))

    def test_nobody_is_invited_while_the_mail_is_off(self):
        self.assertIsNone(ku.invite_status_for(RECORD, "CREATED", {**INVITE, "invite_email": False}))

    def test_an_account_made_before_the_mail_was_switched_on_is_never_mailed(self):
        self.assertIn("invite_status = 'PENDING'", ku.INVITES_PENDING)
        self.assertIn("invite_status = 'FAILED' AND invite_attempts < :max_attempts", ku.INVITES_PENDING)
        self.assertNotIn("invite_status IS NULL", ku.INVITES_PENDING)
        self.assertIn('COALESCE("da_keycloak_users".invite_status, EXCLUDED.invite_status)', ku.RECORD_OUTCOME)


class InviteCallTests(unittest.TestCase):
    def test_keycloak_is_asked_to_mail_the_link(self):
        admin, _cfg, calls = keycloak(lambda request: httpx.Response(204))
        admin.send_invite("kc-7")
        request = calls[-1]
        self.assertEqual(request.method, "PUT")
        self.assertEqual(request.url.path, "/admin/realms/staff/users/kc-7/execute-actions-email")
        self.assertEqual(dict(request.url.params), {"lifespan": "259200"})
        self.assertEqual(json.loads(request.content), ["UPDATE_PASSWORD"])
        self.assertEqual(request.headers["Authorization"], "Bearer t")

    def test_the_landing_place_is_sent_only_when_both_parts_are_set(self):
        admin, cfg, calls = keycloak(lambda request: httpx.Response(204))
        cfg.update(invite_client_id="staff-portal", invite_redirect_uri="https://da.example/",
                   invite_actions=["UPDATE_PASSWORD", "VERIFY_EMAIL"], invite_link_seconds=3600)
        admin.send_invite("kc-7")
        self.assertEqual(dict(calls[-1].url.params),
                         {"lifespan": "3600", "client_id": "staff-portal", "redirect_uri": "https://da.example/"})
        self.assertEqual(json.loads(calls[-1].content), ["UPDATE_PASSWORD", "VERIFY_EMAIL"])
        cfg.update(invite_redirect_uri="")
        admin.send_invite("kc-7")
        self.assertEqual(dict(calls[-1].url.params), {"lifespan": "3600"})

    def test_a_refusal_carries_keycloaks_reason(self):
        admin, _cfg, _calls = keycloak(lambda request: httpx.Response(400, json={"errorMessage": "User email missing"}))
        with self.assertRaises(ValueError) as raised:
            admin.send_invite("kc-7")
        self.assertIn("Keycloak did not send the invite mail (400): User email missing", str(raised.exception))

    def test_a_realm_without_mail_settings_or_a_missing_right_is_reported(self):
        for status in (500, 403):
            admin, _cfg, _calls = keycloak(lambda request, status=status: httpx.Response(status, json={}))
            with self.assertRaises(ku.KeycloakUnavailable):
                admin.send_invite("kc-7")


class InviteStepTests(unittest.TestCase):
    WAITING = [{"internal_record_id": "rec-1", "functional_record_id": "DA-1000000001", "keycloak_user_id": "kc-1"},
               {"internal_record_id": "rec-2", "functional_record_id": "DA-1000000002", "keycloak_user_id": "kc-2"}]

    def test_every_waiting_account_gets_its_mail_and_is_marked_sent(self):
        admin = mock.Mock()
        conn = Conn(self.WAITING)
        self.assertEqual(ku.send_invites(conn, admin, INVITE), 2)
        self.assertEqual([c.args for c in admin.send_invite.call_args_list], [("kc-1",), ("kc-2",)])
        self.assertEqual(conn.outcomes, [{"id": "rec-1", "status": "SENT", "error": None},
                                         {"id": "rec-2", "status": "SENT", "error": None}])
        self.assertEqual(conn.commits, 2)

    def test_a_mail_that_fails_is_recorded_and_the_others_still_go(self):
        admin = mock.Mock()
        admin.send_invite.side_effect = [ku.KeycloakUnavailable("PUT /users/kc-1/execute-actions-email answered 500"), None]
        conn = Conn(self.WAITING)
        with self.assertLogs("da-keycloak-users", level="ERROR"):
            sent = ku.send_invites(conn, admin, INVITE)
        self.assertEqual(sent, 1)
        self.assertEqual([o["status"] for o in conn.outcomes], ["FAILED", "SENT"])
        self.assertIn("answered 500", conn.outcomes[0]["error"])

    def test_a_failed_mail_waits_before_its_next_try_and_stops_after_the_limit(self):
        self.assertIn("invite_at < now() - make_interval(secs => :retry_seconds)", ku.INVITES_PENDING)
        self.assertIn("invite_attempts = invite_attempts + 1", ku.INVITE_OUTCOME)
        self.assertNotIn("status =", ku.INVITE_OUTCOME.replace("invite_status =", ""))  # the account's own status is untouched

    def test_the_columns_are_added_once_to_a_table_made_before_them(self):
        old = Conn(columns=["internal_record_id", "status", "attempts"])
        ku.add_invite_columns(old)
        alter = [s for s in old.statements if s.startswith("ALTER TABLE")]
        self.assertEqual(len(alter), 1)
        for name in ("invite_status", "invite_attempts", "invite_error", "invite_at"):
            self.assertIn(f'ADD COLUMN IF NOT EXISTS "{name}"', alter[0])
        self.assertNotIn("DROP", alter[0])
        new = Conn(columns=["internal_record_id", *ku.INVITE_COLUMNS])
        ku.add_invite_columns(new)
        self.assertEqual([s for s in new.statements if s.startswith("ALTER TABLE")], [])


if __name__ == "__main__":
    unittest.main()
