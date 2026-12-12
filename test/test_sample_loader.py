"""The db-seed sample loader enters each sample DA through the intake API and approves it at stage 1 as
alex.carter, then stage 2 as nina.patel, signing them in like the staff portal."""

import importlib.util
from pathlib import Path

import pytest

SEED = Path(__file__).resolve().parents[1] / "docker/db-seed"


@pytest.fixture(scope="module")
def loader():
    spec = importlib.util.spec_from_file_location("da_sample_loader", SEED / "load_sample_data.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_approvers_sign_in_like_the_portal_and_keycloak_is_never_changed():
    code = (SEED / "load_sample_data.py").read_text(encoding="utf-8")
    # The only token grant is the intake service account's client credentials.
    assert code.count('"grant_type"') == 1 and '"grant_type": "client_credentials"' in code
    for forbidden in ("KEYCLOAK_ADMIN", "admin-cli", "/admin/realms", "directAccessGrants", '"grant_type": "password"',
                      "/approve_change_request", "INSERT INTO g2p_register"):
        assert forbidden not in code, forbidden
    for required in ("/auth/start_authentication_transaction", "kc-form-login", "/auth/callback",
                     "/awe/claim_task", "/awe/submit_task_decision", "INTAKE_SEED_APPROVER_1",
                     "INTAKE_SEED_APPROVER_2", "INTAKE_SEED_PASSWORD", "STAFF_IAM_URL"):
        assert required in code, required


class FakeApprover:
    def __init__(self, name, stage, open_tasks, calls):
        self.username, self.stage, self.open_tasks, self.calls = name, stage, open_tasks, calls

    def post(self, path, payload, once=False):
        self.calls.append((self.username, path, payload))
        if path == "/awe/list_my_tasks":
            if payload["status"] != "open":
                return {"data": {"items": []}}
            return {"data": {"items": [t for t in self.open_tasks if t["stage_order"] == self.stage]}}
        if path == "/awe/submit_task_decision":
            self.open_tasks[:] = [t for t in self.open_tasks if t["id"] != payload["task_id"]]
            if self.stage == 1:
                self.open_tasks.append({"id": "t2", "artifact_id": payload["artifact_id"], "stage_order": 2})
        return {}


def test_each_submission_is_approved_at_stage_1_then_stage_2(loader):
    calls, tasks = [], [{"id": "t1", "artifact_id": "sub-1", "stage_order": 1},
                        {"id": "other", "artifact_id": "sub-9", "stage_order": 1}]
    approvers = [FakeApprover("alex.carter", 1, tasks, calls), FakeApprover("nina.patel", 2, tasks, calls)]
    loader.approve(approvers, "sub-1", 5)
    decisions = [(user, p["task_id"], p["current_stage"], p["action"]) for user, path, p in calls
                 if path == "/awe/submit_task_decision"]
    assert decisions == [("alex.carter", "t1", 1, "approve"), ("nina.patel", "t2", 2, "approve")]
    assert [t["id"] for t in tasks] == ["other"]  # another intake's task is left alone


def test_a_stage_task_that_never_opens_fails(loader):
    approvers = [FakeApprover("alex.carter", 1, [], []), FakeApprover("nina.patel", 2, [], [])]
    loader.time.sleep = lambda seconds: None
    with pytest.raises(RuntimeError, match="sub-1 is not approved within 0s"):
        loader.approve(approvers, "sub-1", 0)


KEYCLOAK_TOKEN = "https://keycloak.example.org/realms/staff/protocol/openid-connect/token"


@pytest.mark.parametrize("name, label, environ, expected", [
    ("STAFF_IAM_URL", "staff-iam", {"STAFF_TOKEN_URL": KEYCLOAK_TOKEN}, "https://staff-iam.example.org"),
    ("MDS_API_URL", "master-data", {"STAFF_TOKEN_URL": KEYCLOAK_TOKEN},
     "https://master-data.example.org"),
    ("MDS_API_URL", "master-data", {"MDS_API_URL": "http://mds.internal/", "STAFF_TOKEN_URL": KEYCLOAK_TOKEN},
     "http://mds.internal"),
    ("STAFF_IAM_URL", "staff-iam",
     {"STAFF_TOKEN_URL": "https://auth.example.org/realms/staff/protocol/openid-connect/token"}, ""),
    ("STAFF_IAM_URL", "staff-iam", {}, ""),
])
def test_iam_and_master_data_are_the_hosts_beside_keycloak(loader, monkeypatch, name, label, environ, expected):
    for var in ("STAFF_IAM_URL", "MDS_API_URL", "STAFF_TOKEN_URL"):
        monkeypatch.delenv(var, raising=False)
    for var, value in environ.items():
        monkeypatch.setenv(var, value)
    assert loader.beside_keycloak(name, label) == expected


def test_image_pins_an_openg2p_data_with_the_sample_das():
    text = (SEED / "Dockerfile").read_text(encoding="utf-8")
    assert "ARG OPENG2P_DATA_REF=6fd66b59b792980e32121587c33252b9d43275d0" in text


class FlakyOpener:
    """Answers with the given outcomes in turn: an exception to raise, or a status code."""

    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), 0

    def open(self, request, timeout):
        import contextlib
        import io
        import urllib.error

        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        if outcome >= 400:
            raise urllib.error.HTTPError(request.full_url, outcome, "x", {}, io.BytesIO(b"{}"))
        response = io.BytesIO(b"{}")
        response.status, response.headers = outcome, {}
        return contextlib.nullcontext(response)


def test_network_errors_and_gateway_statuses_are_retried(loader, monkeypatch):
    import urllib.error
    import urllib.request

    monkeypatch.setattr(loader.time, "sleep", lambda seconds: None)
    request = urllib.request.Request("https://master-data.example.org/geo/get_all_geo_levels")
    opener = FlakyOpener(urllib.error.URLError("connection reset"), TimeoutError("timed out"), 502, 200)
    assert loader.fetch(opener, request)[0] == 200 and opener.calls == 4
    assert loader.fetch(FlakyOpener(401), request)[0] == 401
    with pytest.raises(RuntimeError, match="unreachable"):
        loader.fetch(FlakyOpener(*[OSError("unreachable")] * loader.NETWORK_ATTEMPTS), request)


def test_tls_checks_follow_the_chart_setting(loader, monkeypatch):
    import ssl

    monkeypatch.setenv("INTAKE_SEED_VERIFY_TLS", "false")
    assert loader.tls_context().verify_mode == ssl.CERT_NONE
    monkeypatch.delenv("INTAKE_SEED_VERIFY_TLS")
    assert loader.tls_context().verify_mode == ssl.CERT_REQUIRED


GEO = {"ET01010102": {"level_value_id": "ET01010102", "level_id": "l4", "level_mnemonic": "kebele",
                      "level_value_mnemonic": "Kebele 02", "parent_level_value_id": None}}
DA = {"da_id": "DA-1", "fayda_fan": "9311502628318720", "geo_pcode": "ET01010102"}


@pytest.mark.parametrize("earlier, submits, outcome", [
    ([], [None], "approved"),
    ([("sub-wait", "FINAL", "PENDING", "rec-1")], [], "approved"),
    ([("sub-draft", "DRAFT", None, "rec-2")], [("sub-draft", "rec-2")], "approved"),
])
def test_a_rerun_approves_waiting_submissions_and_completes_drafts(loader, monkeypatch, earlier, submits, outcome):
    sent, approved = [], []
    monkeypatch.setattr(loader, "earlier_submissions", lambda fayda: earlier)
    monkeypatch.setattr(loader, "submit", lambda client, fields, geo, draft=None: sent.append(draft) or
                        ("submitted", (draft or ("sub-new",))[0]))
    monkeypatch.setattr(loader, "approve", lambda approvers, sid, timeout: approved.append(sid))
    assert loader.load_one(None, [], 5, GEO, {}, DA, {}) == outcome
    assert sent == submits and len(approved) == 1


@pytest.mark.parametrize("message, outcome", [
    ("Fayda ID 9311502628318720 is already registered as DA-3700000001. Open that record instead.", "skipped"),
    ("Fayda ID 9311502628318720 is already in submission APP-1, which is waiting for a decision.", "skipped"),
    ("Something already went wrong", "failed"),
])
def test_only_the_uniqueness_wording_counts_as_already_there(loader, monkeypatch, message, outcome):
    monkeypatch.setattr(loader, "earlier_submissions", lambda fayda: [])
    client = type("C", (), {"staff": "s", "call": lambda self, base, path, payload, **kw: (False, message, None)})()
    assert loader.load_one(client, [], 5, GEO, {}, DA, {}) == outcome


def test_a_missing_kebele_skips_that_da_only(loader):
    assert loader.load_one(None, [], 5, {}, {}, DA, {}) == "failed"


def test_sample_data_never_fails_the_upgrade(loader, monkeypatch, tmp_path):
    pack = tmp_path / "packs" / "ETH-OAN" / "samples"
    pack.mkdir(parents=True)
    (pack / "development_agents.json").write_text("[]", encoding="utf-8")
    for name in ("STAFF_API_URL", "STAFF_TOKEN_URL", "STAFF_CLIENT_ID", "INTAKE_SEED_PASSWORD", "STAFF_IAM_URL",
                 "MDS_API_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENG2P_DATA_DIR", str(tmp_path))
    assert loader.main() == 0


class RegistryDatabase:
    """The intake tables as the platform fills them: created_by is the signed-in account's name."""

    def __init__(self, *submissions):
        self.submissions = list(submissions)  # (submission, draft, approval, identity record, created_by)

    def rows(self, sql, params):
        assert "s.first_created_at" in sql and "s.created_at" not in sql
        if "f.internal_record_id::text = %s" in sql:
            return [(sid, draft, approval, record) for sid, draft, approval, record, _ in self.submissions
                    if record == params[0]]
        if "f.foundational_id = %s" in sql:
            return [(sid, draft, approval, record) for sid, draft, approval, record, created_by in self.submissions
                    if created_by == params[-1]]
        raise AssertionError(sql)


SERVICE_ACCOUNT = "service-account-da-registry"  # what the platform stores, whatever the payload's created_by


def resume_with(loader, monkeypatch, database):
    sent, approved = [], []
    monkeypatch.setattr(loader, "registry_rows", database.rows)
    monkeypatch.setattr(loader, "submit", lambda client, fields, geo, draft=None: sent.append(draft) or
                        ("pending", "Fayda ID is already in submission APP-1, which is waiting for a decision."))
    monkeypatch.setattr(loader, "approve", lambda approvers, sid, timeout: approved.append(sid))
    return loader.load_one(None, [], 5, GEO, {}, DA, {}), sent, approved


def test_the_loaders_own_waiting_submission_is_approved_whoever_the_platform_says_created_it(loader, monkeypatch):
    own = loader.seed_record_id(DA["fayda_fan"])
    outcome, sent, approved = resume_with(loader, monkeypatch, RegistryDatabase(
        ("sub-own", "FINAL", "PENDING", own, SERVICE_ACCOUNT)))
    assert outcome == "approved" and approved == ["sub-own"] and sent == []


def test_the_loaders_own_draft_is_completed(loader, monkeypatch):
    own = loader.seed_record_id(DA["fayda_fan"])
    _, sent, _ = resume_with(loader, monkeypatch, RegistryDatabase(("sub-draft", "DRAFT", None, own, SERVICE_ACCOUNT)))
    assert sent == [("sub-draft", own)]


@pytest.mark.parametrize("draft, approval", [("FINAL", "PENDING"), ("DRAFT", None)])
def test_a_submission_somebody_else_entered_is_never_completed_or_approved(loader, monkeypatch, draft, approval):
    outcome, sent, approved = resume_with(loader, monkeypatch, RegistryDatabase(
        ("sub-tester", draft, approval, "a-testers-record", "nina.patel")))
    assert approved == [] and sent == [None] and outcome == "skipped"


def test_the_identity_record_carries_the_loaders_own_id(loader):
    saved = []

    class Client:
        staff = "https://da.example.org"

        def call(self, base, path, payload, **kw):
            saved.append(payload)
            if path.endswith("save_intake_form_submission") and payload["submission_id"] is None:
                return True, "", {"submission_id": "sub-1"}
            return True, "", {}

    fields = loader.sections_for(DA, {})
    assert loader.submit(Client(), fields, {"kebele_id": "x"}) == ("submitted", "sub-1")
    own = loader.seed_record_id(DA["fayda_fan"])
    records = [p["section_payload"][0]["internal_record_id"] for p in saved if "section_payload" in p]
    # identity, contact, and the designation section with its Work location (97c)
    assert records == [own] * 3
    assert loader.seed_record_id(DA["fayda_fan"]) == own != loader.seed_record_id("9311502628318721")


def test_the_registry_database_connection_is_closed(loader, monkeypatch):
    import sys
    import types as t

    closed = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, params):
            raise RuntimeError("UndefinedColumn")

    class Conn:
        def cursor(self):
            return Cursor()

        def close(self):
            closed.append(True)

    monkeypatch.setitem(sys.modules, "psycopg2", t.SimpleNamespace(connect=lambda **kw: Conn()))
    for name, value in (("PGHOST", "db"), ("PGDATABASE", "da")):
        monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError):
        loader.registry_rows("SELECT 1", ())
    assert closed == [True]


class StageTwoApprover:
    """Stage 1 was approved by an earlier run; the stage 2 task waits, claimed or open."""

    def __init__(self, stage, claimed, status, calls, lose_decision=False):
        self.username, self.stage, self.claimed, self.status, self.calls = f"u{stage}", stage, claimed, status, calls
        self.lose_decision = lose_decision

    def post(self, path, payload, once=False):
        self.calls.append((self.username, path, once))
        if path == "/awe/list_my_tasks":
            wanted = "claimed" if self.claimed else "open"
            if self.stage == 2 and payload["status"] == wanted and self.status.get("sub-1") != "APPROVED":
                return {"data": {"items": [{"id": "t2", "artifact_id": "sub-1", "stage_order": 2}]}}
            return {"data": {"items": []}}
        if path == "/awe/submit_task_decision":
            self.status["sub-1"] = "APPROVED"
            if self.lose_decision:
                raise RuntimeError("POST /awe/submit_task_decision: timed out")
        return {}


@pytest.mark.parametrize("claimed", [False, True])
def test_approval_resumes_at_the_stage_reached(loader, monkeypatch, claimed):
    status, calls = {}, []
    monkeypatch.setattr(loader, "approval_status", status.get)
    loader.approve([StageTwoApprover(1, claimed, status, calls), StageTwoApprover(2, claimed, status, calls)],
                   "sub-1", 5)
    sent = [(user, path) for user, path, _ in calls if path != "/awe/list_my_tasks"]
    assert sent == ([] if claimed else [("u2", "/awe/claim_task")]) + [("u2", "/awe/submit_task_decision")]
    assert all(once for _, path, once in calls if path != "/awe/list_my_tasks")


def test_a_lost_decision_is_read_again_not_resent(loader, monkeypatch):
    monkeypatch.setattr(loader.time, "sleep", lambda seconds: None)
    status, calls = {}, []
    monkeypatch.setattr(loader, "approval_status", status.get)
    loader.approve([StageTwoApprover(1, True, status, calls, True), StageTwoApprover(2, True, status, calls, True)],
                   "sub-1", 5)
    assert [path for _, path, _ in calls].count("/awe/submit_task_decision") == 1


def test_the_retry_log_leaves_out_the_query(loader, monkeypatch):
    import urllib.request

    logged = []
    monkeypatch.setattr(loader.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(loader, "log", logged.append)
    loader.fetch(FlakyOpener(503, 200), urllib.request.Request("https://staff-iam.example.org/auth/callback?code=secret"))
    assert logged and all("secret" not in line for line in logged)


def test_a_failure_before_the_first_da_ends_without_failing(loader, monkeypatch, tmp_path):
    pack = tmp_path / "packs" / "ETH-OAN" / "samples"
    pack.mkdir(parents=True)
    (pack / "development_agents.json").write_text("[]", encoding="utf-8")  # no individuals.json
    for name, value in (("STAFF_API_URL", "https://da.example.org"), ("STAFF_TOKEN_URL",
                        "https://keycloak.example.org/t"), ("STAFF_CLIENT_ID", "c"), ("INTAKE_SEED_PASSWORD", "p")):
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("OPENG2P_DATA_DIR", str(tmp_path))
    source = (Path(__file__).resolve().parents[1] / "docker/db-seed/load_sample_data.py").read_text(encoding="utf-8")
    assert "except Exception as exc:  # a setting, the pack or a service" in source
    with pytest.raises(FileNotFoundError):
        loader.main()


def test_no_request_starts_after_the_hard_limit(loader, monkeypatch):
    import urllib.request

    monkeypatch.setattr(loader, "HARD_LIMIT", -1)
    opener = FlakyOpener(200)
    with pytest.raises(loader.OutOfTime):
        loader.fetch(opener, urllib.request.Request("https://da.example.org/x"))
    assert opener.calls == 0


def test_a_try_never_waits_past_the_hard_limit(loader, monkeypatch):
    import urllib.request

    timeouts = []

    class Recording(FlakyOpener):
        def open(self, request, timeout):
            timeouts.append(timeout)
            return super().open(request, timeout)

    monkeypatch.setattr(loader, "HARD_LIMIT", loader.time.time() - loader.STARTED + 5)
    loader.fetch(Recording(200), urllib.request.Request("https://da.example.org/x"))
    assert 0 < timeouts[0] <= 5


def test_a_refused_decision_waits_before_the_task_is_read_again(loader, monkeypatch):
    slept, status, calls = [], {}, []
    monkeypatch.setattr(loader.time, "sleep", slept.append)
    monkeypatch.setattr(loader, "approval_status", status.get)

    class RefusedOnce(StageTwoApprover):
        refused = False

        def post(self, path, payload, once=False):
            if path == "/awe/submit_task_decision" and not RefusedOnce.refused:
                RefusedOnce.refused = True
                raise RuntimeError("/awe/submit_task_decision: 409 conflict")
            return super().post(path, payload, once)

    loader.approve([RefusedOnce(1, True, status, calls), RefusedOnce(2, True, status, calls)], "sub-1", 5)
    assert slept == [3] and status["sub-1"] == "APPROVED"


def test_an_approver_signs_in_through_iam_and_the_keycloak_form(loader, monkeypatch):
    """The whole portal sign-in against a stand-in IAM and Keycloak (the module's own http() helper once
    shadowed the http package here, so every sign-in failed before the first request)."""
    import json
    import threading
    import urllib.parse
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    seen = {}

    class StandIn(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def answer(self, code, body=b"", headers=()):
            self.send_response(code)
            for name, value in headers:
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.path.startswith("/auth/start_authentication_transaction"):
                return self.answer(200, json.dumps({"redirectUrl": f"{base}/realms/staff/auth?client_id=x"}).encode(),
                                   [("Set-Cookie", "txn=1; Path=/")])
            seen["login"] = dict(urllib.parse.parse_qsl(data.decode(), keep_blank_values=True))
            seen["login_cookie"] = self.headers.get("Cookie")
            self.answer(302, headers=[("Location", f"{base}/auth/callback?code=one-time")])

        def do_GET(self):
            if self.path.startswith("/realms/staff/auth"):
                seen["prompt"] = "prompt=login" in self.path
                form = f'<form id="kc-form-login" class="x" action="{base}/realms/staff/login-actions/authenticate?s=1&amp;t=2">'
                return self.answer(200, form.encode())
            self.answer(302, headers=[("Location", "/en"), ("Set-Cookie", "X-Access-Token=staff-token; Path=/")])

    server = ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
    base = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        session = loader.StaffSession(base, base, "alex.carter", "pass")
    finally:
        server.shutdown()
    assert session._token == "staff-token"
    assert seen["prompt"] is True
    assert seen["login"] == {"username": "alex.carter", "password": "pass", "credentialId": ""}
    assert "txn=1" in (seen["login_cookie"] or "")


def test_staff_calls_go_as_the_signed_in_submit_user_and_master_data_keeps_the_client_token(loader, monkeypatch):
    """The registry's service account holds no staff portal role, so entering a DA as it is refused
    ("Insufficient resource_access roles"); the staff API is called as the signed-in submit user instead."""
    monkeypatch.setenv("STAFF_API_URL", "http://staff")
    monkeypatch.setenv("MDS_API_URL", "http://mds")
    client = loader.Client()
    seen = []

    class Submitter:
        username = "alex.carter"

        def post(self, path, payload, once=False, pagination=None):
            seen.append((path, once))
            if path == "/bad":
                raise RuntimeError("/bad as alex.carter: 200 None Forbidden.")
            return {"submission_id": "s-1"}

    client.submitter = Submitter()
    monkeypatch.setattr(client, "token", lambda kind: pytest.fail("no client token for the staff API"))
    assert client.call(client.staff, "/intake/save", {"a": 1}, once=True) == (True, "", {"submission_id": "s-1"})
    assert client.call(client.staff, "/bad", {}) == (False, "/bad as alex.carter: 200 None Forbidden.", None)
    assert seen == [("/intake/save", True), ("/bad", False)]
    kinds = []
    monkeypatch.setattr(client, "token", lambda kind: kinds.append(kind) or "t")
    monkeypatch.setattr(loader, "http", lambda *a, **k: (200, b'{"response_header": {"response_status": "SUCCESS"}}'))
    assert client.call(client.master_data, "/geo/get_all_geo_levels", {})[0] is True
    assert kinds == ["mds"]


class ListClient:
    """Master Data answers for code_lists(): the value ids of each list, or a failure."""

    master_data = "mds"

    def __init__(self, lists):
        self.lists, self.asked = lists, []

    def call(self, base, path, payload, pagination=None, once=False):
        self.asked.append((base, path, payload["attribute_id"]))
        codes = self.lists.get(payload["attribute_id"])
        if codes is None:
            return False, "HTTP 503", None
        return True, "", {"attribute_values": [{"value_id": code} for code in codes]}


def test_coded_fields_are_sent_as_the_master_data_list_spells_them(loader):
    # The pack's people carry the recoded shared lists (openg2p-data PR #94: Male, married); the DA form reads GENDER
    # and DA_MARITAL_STATUS, whatever codes this Master Data has.
    da = {**DA, "prefix": "MR"}
    person = {"gender": "Male", "marital_status": "married"}
    client = ListClient({"GENDER": ["Female", "Male", "OTHER", "UNKNOWN"], "PREFIX": ["MR", "MRS"],
                         "DA_MARITAL_STATUS": ["SINGLE", "MARRIED"]})
    lists = loader.code_lists(client)
    assert sorted(a for _, _, a in client.asked) == ["DA_MARITAL_STATUS", "GENDER", "PREFIX"]
    identity = loader.sections_for(da, person, lists)["identity"]
    assert (identity["prefix"], identity["gender"], identity["marital_status"]) == ("MR", "Male", "MARRIED")
    old = loader.code_lists(ListClient({"GENDER": ["FEMALE", "MALE"], "DA_MARITAL_STATUS": ["MARRIED"]}))
    identity = loader.sections_for(da, person, old)["identity"]
    assert (identity["prefix"], identity["gender"], identity["marital_status"]) == ("MR", "MALE", "MARRIED")


def test_a_list_not_read_leaves_the_pack_codes(loader):
    lists = loader.code_lists(ListClient({}))
    assert lists == {}
    identity = loader.sections_for(DA, {"gender": "Male", "marital_status": "married"}, lists)["identity"]
    assert (identity["gender"], identity["marital_status"]) == ("Male", "married")
    assert loader.as_listed("ab", ["AB", "ab"]) == "ab"  # a code exactly wins
    assert loader.as_listed(None, ["MALE"]) is None
