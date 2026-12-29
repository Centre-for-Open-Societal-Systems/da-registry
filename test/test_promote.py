"""Run the workflow's Python step against a fake gh; no writes leave the test."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/promote.yml").read_text(encoding="utf-8"))
STEP = WORKFLOW["jobs"]["promote"]["steps"][0]
CODE = STEP["run"]
SHA = "a" * 40
OTHER_SHA = "b" * 40
REPO = "example/registry"

# Field shapes and representative values saved from read-only REST calls to public PR #139.
REAL_CHECKS = [{"total_count": 10, "check_runs": [
    {"id": 161835300176, "name": "contracts", "conclusion": "failure", "status": "completed", "app": {"slug": "github-actions"}},
    {"id": 161835299628, "name": "chart", "conclusion": "success", "status": "completed", "app": {"slug": "github-actions"}},
]}]
REAL_STATUSES = [[]]
REAL_FILES = [[{"filename": ".github/workflows/checks.yml", "status": "modified"}]]
REAL_COMPARE = [{"ahead_by": 14, "commits": [{"sha": "f6487d963d697cc4c26758cd466019ed4f716ba3",
                                                 "commit": {"message": "Merge pull request #45 from Centre-for-Open-Societal-Systems/develop\n\nPromote develop to staging"}}]}]

FAKE_GH = r'''import json, os, sys
args = sys.argv[1:]
if args[0] != "api": raise SystemExit(2)
args = args[1:]
scenario = os.environ["FAKE_SCENARIO"]
with open(os.environ["FAKE_STATE_FILE"], encoding="utf-8") as source: state = json.load(source)
SHA, OTHER_SHA, REPO = "a" * 40, "b" * 40, "example/registry"
real_checks = json.loads(os.environ["REAL_CHECKS"])
real_statuses = json.loads(os.environ["REAL_STATUSES"])
real_files = json.loads(os.environ["REAL_FILES"])
real_compare = json.loads(os.environ["REAL_COMPARE"])
method, path, i = "GET", None, 0
while i < len(args):
    if args[i] == "--method": method = args[i + 1]; i += 2
    elif args[i] in ("--input", "--jq"): i += 2
    elif args[i] in ("--paginate", "--slurp"): i += 1
    elif args[i].startswith("repos/"): path = args[i]; i += 1
    else: i += 1
if "/actions/runs?" in path:
    def run(ident, path, event, status="completed", conclusion="success"):
        return {"id": ident, "path": path, "event": event, "status": status,
                "conclusion": conclusion, "head_sha": SHA}
    runs = [run(1, ".github/workflows/checks.yml@develop", "push")]
    if scenario == "mixed_events": answer = [{"workflow_runs": [run(1, ".github/workflows/checks.yml@develop", "pull_request", conclusion="failure")]}, {"workflow_runs": [run(2, ".github/workflows/checks.yml@develop", "push")]}]
    if scenario == "old_red_new_green": runs = [run(1, ".github/workflows/checks.yml@develop", "push", conclusion="failure"), run(2, ".github/workflows/checks.yml@develop", "push")]
    if scenario == "startup_failure": runs = [run(3, ".github/workflows/checks.yml@develop", "push", conclusion="startup_failure")]
    if scenario == "in_progress": runs = [run(4, ".github/workflows/checks.yml@develop", "push", status="in_progress", conclusion=None)]
    if scenario == "only_self": runs = [run(5, ".github/workflows/promote.yml@promote-workflow", "workflow_dispatch", conclusion="failure")]
    if scenario == "old_red_self": runs = [run(1, ".github/workflows/promote.yml@promote-workflow", "workflow_dispatch", conclusion="failure"), run(2, ".github/workflows/checks.yml@develop", "push")]
    if scenario == "none": runs = []
    if scenario != "mixed_events": answer = [{"total_count": len(runs), "workflow_runs": runs}]
elif method == "PATCH":
    assert args[args.index("--input") + 1] == "-", "gh sends the body only with --input"
    state["patches"] += 1
    if scenario == "workflow_refused":
        with open(os.environ["FAKE_STATE_FILE"], "w", encoding="utf-8") as output: json.dump(state, output)
        print("refusing to allow a GitHub App to create or update workflow without workflows permission", file=sys.stderr)
        raise SystemExit(1)
    if scenario == "patch_refused":
        with open(os.environ["FAKE_STATE_FILE"], "w", encoding="utf-8") as output: json.dump(state, output)
        print("branch protection says no\n::error::injected", file=sys.stderr)
        raise SystemExit(1)
    answer = {}
elif "/pulls/" in path and scenario == "first_pr_error":
    print("Not Found\n::error::unsafe", file=sys.stderr)
    raise SystemExit(1)
elif "/pulls/" in path and "/files" in path:
    answer = real_files if scenario == "real_shapes" else [[{"filename": ".github/workflows/checks.yml", "status": "modified"}] if scenario == "workflow_refused" else []]
elif "/pulls/" in path:
    state["pr_reads"] += 1
    pr = {"state": "open", "draft": False,
          "head": {"ref": "develop", "sha": SHA, "repo": {"full_name": REPO}},
          "base": {"ref": "staging"}, "merged": False}
    if scenario == "draft": pr["draft"] = True
    if scenario == "fork": pr["head"]["repo"]["full_name"] = "someone/registry"
    if scenario == "wrong_pair": pr["base"]["ref"] = "main"
    if scenario == "head_moved" and state["pr_reads"] == 2: pr["head"]["sha"] = OTHER_SHA
    if scenario == "confirmation_error" and state["patches"] and state["pr_reads"] >= 3:
        print("Confirmation unavailable\n::error::unsafe", file=sys.stderr)
        raise SystemExit(1)
    if state["patches"] and state["pr_reads"] >= 3: pr["merged"] = True
    answer = [] if scenario == "unexpected" else pr
elif "/check-runs?" in path:
    checks = []
    if scenario == "real_shapes":
        checks = real_checks[0]["check_runs"]
        checks = [{**run, "conclusion": "success"} for run in checks]
    elif scenario not in ("none", "only_self", "startup_failure"):
        checks = [{"id": 1, "name": "unit", "conclusion": "success", "app": {"slug": "github-actions"}}]
    if scenario == "mixed_events": checks = [{"id": 1, "name": "unit", "conclusion": "failure", "app": {"slug": "github-actions"}}, {"id": 2, "name": "unit", "conclusion": "success", "app": {"slug": "github-actions"}}]
    if scenario in ("red", "other_red"):
        checks.append({"id": 2, "name": "unit" if scenario == "red" else "other", "conclusion": "failure", "app": {"slug": "other-app"}})
    if scenario == "pending": checks.append({"id": 3, "name": "build", "conclusion": None, "status": "in_progress", "app": {"slug": "other-app"}})
    if scenario in ("good", "old_red", "workflow_refused", "head_moved", "patch_refused"):
        checks.append({"id": 4, "name": "promote-branch (manual button)", "conclusion": "failure", "app": {"slug": "github-actions"}})
    if scenario == "cancelled": checks.append({"id": 8, "name": "cancelled job", "conclusion": "cancelled", "status": "completed", "app": {"slug": "other-app"}})
    if scenario in ("none", "only_self"): checks.append({"id": 5, "name": "promote-branch (manual button)", "conclusion": "failure", "app": {"slug": "github-actions"}})
    if scenario == "other_red": checks.append({"id": 6, "name": "other", "conclusion": "failure", "app": {"slug": "github-actions"}})
    if scenario == "other_app_red": checks.append({"id": 8, "name": "promote-branch (manual button)", "conclusion": "failure", "app": {"slug": "other-app"}})
    if scenario == "old_red": checks.append({"id": 7, "name": "unit", "conclusion": "success", "app": {"slug": "github-actions"}})
    if scenario == "multi_page_red": answer = [{"check_runs": [{"id": 1, "name": "unit", "conclusion": "success"}]}, {"check_runs": [{"id": 2, "name": "unit", "conclusion": "failure"}]}]
    elif scenario == "neutral_skipped": answer = [{"check_runs": [{"id": 1, "name": "lint", "conclusion": "neutral"}, {"id": 2, "name": "tests", "conclusion": "skipped"}]}]
    else: answer = [{"total_count": len(checks), "check_runs": checks}]
elif "/statuses?" in path:
    statuses = [] if scenario in ("none", "only_self", "startup_failure") else [{"id": 10, "context": "commit status", "state": "success"}]
    if scenario == "status_red": statuses = [{"id": 11, "context": "commit status", "state": "failure"}]
    if scenario == "status_pending": statuses = [{"id": 11, "context": "commit status", "state": "pending"}]
    if scenario == "status_old_red": statuses = [{"id": 9, "context": "commit status", "state": "failure"}, {"id": 10, "context": "commit status", "state": "success"}]
    if scenario == "status_multi_page_red": answer = [[{"id": 9, "context": "commit status", "state": "success"}], [{"id": 10, "context": "commit status", "state": "failure"}]]
    else: answer = real_statuses if scenario == "real_shapes" else [statuses]
elif "/git/ref/heads/" in path:
    answer = {"ref": "refs/heads/staging", "object": {"sha": OTHER_SHA, "type": "commit"}}
elif "/compare/" in path:
    if scenario == "real_shapes": answer = [{**real_compare[0], "ahead_by": 0, "commits": []}]
    else:
        ahead = scenario == "target_ahead" and f"{SHA}...{OTHER_SHA}" in path
        commits = [{"sha": "c" * 40, "commit": {"message": "::error::fake command"}}] if ahead else []
        answer = [{"ahead_by": 1 if ahead else 0, "commits": commits}]
else: answer = {}
print(json.dumps(answer))
with open(os.environ["FAKE_STATE_FILE"], "w", encoding="utf-8") as output: json.dump(state, output)
'''


class PromoteTests(unittest.TestCase):
    def run_promotion(self, scenario, number="42", code=CODE):
        with tempfile.TemporaryDirectory() as temp:
            fake, state_path, summary = (Path(temp) / name for name in ("fake.py", "state.json", "summary.md"))
            fake.write_text(FAKE_GH, encoding="utf-8")
            state_path.write_text(json.dumps({"patches": 0, "pr_reads": 0}), encoding="utf-8")
            env = dict(os.environ, PROMOTION_PR=number, PROMOTION_PAIRS="develop:staging staging:main",
                       GITHUB_REPOSITORY=REPO,
                       GITHUB_STEP_SUMMARY=str(summary), GH_COMMAND=json.dumps([sys.executable, str(fake)]),
                       FAKE_SCENARIO=scenario, FAKE_STATE_FILE=str(state_path),
                       REAL_CHECKS=json.dumps(REAL_CHECKS), REAL_STATUSES=json.dumps(REAL_STATUSES),
                       REAL_FILES=json.dumps(REAL_FILES), REAL_COMPARE=json.dumps(REAL_COMPARE))
            result = subprocess.run([sys.executable, "-c", code], env=env, text=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
            state = json.loads(state_path.read_text(encoding="utf-8"))
            return result, state, summary.read_text(encoding="utf-8")

    def test_workflow_owns_the_script_and_inputs_are_env_only(self):
        self.assertEqual(STEP["shell"], "python")
        self.assertNotIn("${{", CODE)
        self.assertFalse((ROOT / "ci/promote.py").exists())

    def test_good_promotion_and_saved_real_api_shapes(self):
        for scenario in ("good", "real_shapes"):
            result, state, summary = self.run_promotion(scenario)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(state["patches"], 1)
            self.assertIn("shows it as merged", summary)

    def test_draft_fork_and_wrong_pair(self):
        for scenario, phrase in (("draft", "develop -> staging"), ("fork", "outside this repository"),
                                 ("wrong_pair", '"develop -> main"')):
            self.assert_refused(scenario, phrase)

    def test_red_pending_cancelled_and_other_red_checks_are_named(self):
        for scenario, phrase in (("red", '"other-app" "unit" is "failure"'), ("pending", '"other-app" "build" is "in_progress"'),
                                 ("cancelled", '"other-app" "cancelled job" is "cancelled"'),
                                 ("other_red", '"other-app" "other" is "failure"'),
                                 ("multi_page_red", '"no app" "unit" is "failure"'),
                                 ("other_app_red", '"other-app" "promote-branch (manual button)" is "failure"')):
            self.assert_refused(scenario, phrase)

    def test_neutral_and_skipped_checks_are_green(self):
        result, state, _ = self.run_promotion("neutral_skipped")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(state["patches"], 1)

    def test_no_checks_is_refused(self):
        self.assert_refused("none", "has no checks or commit statuses")

    def test_old_red_run_of_this_workflow_is_ignored(self):
        result, state, _ = self.run_promotion("old_red")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(state["patches"], 1)

    def test_workflow_runs_by_event_and_latest_per_event(self):
        self.assert_refused("mixed_events", '"pull_request" is "failure"')
        result, state, _ = self.run_promotion("old_red_new_green")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(state["patches"], 1)

    def test_startup_failure_and_running_workflow_runs_are_refused(self):
        self.assert_refused("startup_failure", '"startup_failure"')
        self.assert_refused("in_progress", '"in_progress"')

    def test_only_promotion_runs_means_no_checks(self):
        self.assert_refused("only_self", "has no checks or commit statuses")

    def test_old_red_promotion_run_is_ignored(self):
        result, state, _ = self.run_promotion("old_red_self")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(state["patches"], 1)

    def test_red_check_from_other_app_is_refused(self):
        self.assert_refused("other_app_red", '"other-app" "promote-branch (manual button)" is "failure"')

    def test_gh_errors_show_first_line_and_post_patch_confirmation_says_moved(self):
        result, _, summary = self.run_promotion("first_pr_error")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('"Not Found"', result.stdout)
        self.assertNotIn("\n::error::", result.stdout)
        self.assertEqual(result.stdout.strip(), summary.strip())
        result, state, summary = self.run_promotion("confirmation_error")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("has moved to the checked head, but only merge confirmation failed", result.stdout)
        self.assertIn('"Confirmation unavailable"', result.stdout)
        self.assertEqual(result.stdout.strip(), summary.strip())
        self.assertEqual(state["patches"], 1)

    def test_failed_and_pending_commit_statuses_are_named(self):
        self.assert_refused("status_red", '"commit status" is "failure"')
        self.assert_refused("status_pending", '"commit status" is "pending"')
        self.assert_refused("status_multi_page_red", '"commit status" is "failure"')

    def test_latest_commit_status_per_context_wins(self):
        result, state, _ = self.run_promotion("status_old_red")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(state["patches"], 1)

    def test_target_only_commit_is_named_and_refused_safely(self):
        result, state, summary = self.run_promotion("target_ahead")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ccccccc "::error::fake command"', result.stdout)
        self.assertNotIn("\n::error::", result.stdout)
        self.assertEqual(state["patches"], 0)
        self.assertEqual(result.stdout.strip(), summary.strip())

    def test_workflow_file_refusal_requires_manual_push(self):
        result, state, summary = self.run_promotion("workflow_refused")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("has to be pushed by hand", result.stdout)
        self.assertEqual(result.stdout.strip(), summary.strip())
        self.assertEqual(state["patches"], 1)

    def test_other_refusal_shows_github_message_safely(self):
        result, state, summary = self.run_promotion("patch_refused")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('"branch protection says no\\n::error::injected"', result.stdout)
        self.assertNotIn("\n::error::", result.stdout)
        self.assertEqual(result.stdout.strip(), summary.strip())
        self.assertEqual(state["patches"], 1)

    def test_unexpected_error_reports_its_kind(self):
        result, _, summary = self.run_promotion("unexpected")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "Promotion stopped with an unexpected AttributeError error.")
        self.assertEqual(result.stdout.strip(), summary.strip())

    def test_head_moved_after_checks_is_refused(self):
        self.assert_refused("head_moved", "changed after its checks")

    def test_pull_request_number_must_be_digits_only(self):
        result, state, summary = self.run_promotion("good", "42;echo")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("digits only", result.stdout)
        self.assertEqual(result.stdout.strip(), summary.strip())
        self.assertEqual(state["pr_reads"], 0)

    def assert_refused(self, scenario, phrase):
        result, state, summary = self.run_promotion(scenario)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(phrase, result.stdout)
        self.assertEqual(result.stdout.strip(), summary.strip())
        self.assertEqual(state["patches"], 0)


if __name__ == "__main__":
    unittest.main()
