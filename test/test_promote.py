"""Run the promote button's Python step against a fake gh; no writes leave the test."""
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
JOB = WORKFLOW["jobs"]["promote"]
STEP = JOB["steps"][0]
SHA = "a" * 40
REPO = "repos/example/registry"
SELF = ".github/workflows/promote.yml@refs/heads/develop"

# Answers by path from a JSON file, each a value or {"error": text}; every call is recorded.
FAKE_GH = r'''import json, sys
folder = sys.argv[1]
args = sys.argv[2:]
assert args[0] == "api"
path = args[1]
body = json.load(sys.stdin) if "--input" in args else None
with open(folder + "/calls", "a", encoding="utf-8") as calls: calls.write(json.dumps([path, args[2:], body]) + "\n")
with open(folder + "/answers.json", encoding="utf-8") as source: answer = json.load(source)[path]
if isinstance(answer, dict) and "error" in answer:
    print(answer["error"], file=sys.stderr)
    raise SystemExit(1)
print(json.dumps(answer))
'''


def run(ident, conclusion="success", path=".github/workflows/checks.yml", event="push", status="completed"):
    return {"id": ident, "path": path, "event": event, "status": status, "conclusion": conclusion}


def check(ident, name, conclusion="success", app="other-app", status="completed"):
    return {"id": ident, "name": name, "status": status, "conclusion": conclusion, "app": {"slug": app}}


def status(ident, context, state="success"):
    return {"id": ident, "context": context, "state": state}


class PromoteTests(unittest.TestCase):
    def promote(self, direction="develop to staging", runs=((run(1),),), checks=((),), statuses=((),), extra=(), new=3, moved=None):
        source, target = direction.split(" to ")
        answers = {
            f"{REPO}/git/ref/heads/{source}": {"object": {"sha": SHA}},
            f"{REPO}/compare/{SHA}...{target}?per_page=100": [
                {"ahead_by": len(extra), "behind_by": new, "commits": [{"sha": sha, "commit": {"message": message}}]}
                for sha, message in extra] or [{"ahead_by": 0, "behind_by": new, "commits": []}],
            f"{REPO}/actions/runs?head_sha={SHA}&per_page=100": [{"workflow_runs": list(page)} for page in runs],
            f"{REPO}/commits/{SHA}/check-runs?per_page=100": [{"check_runs": list(page)} for page in checks],
            f"{REPO}/commits/{SHA}/statuses?per_page=100": [list(page) for page in statuses],
            f"{REPO}/git/refs/heads/{target}": moved or {"object": {"sha": SHA}},
        }
        with tempfile.TemporaryDirectory() as folder:
            temp = Path(folder)
            (temp / "gh.py").write_text(FAKE_GH, encoding="utf-8")
            (temp / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
            env = dict(os.environ, DIRECTION=direction, GITHUB_REPOSITORY="example/registry",
                       GITHUB_STEP_SUMMARY=str(temp / "summary"), GH_COMMAND=json.dumps([sys.executable, str(temp / "gh.py"), folder]))
            done = subprocess.run([sys.executable, "-c", STEP["run"]], env=env, text=True, timeout=30,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            calls = [json.loads(line) for line in (temp / "calls").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(done.stdout, (temp / "summary").read_text(encoding="utf-8"))
        self.assertEqual(sum(path.endswith(f"/git/ref/heads/{source}") for path, _, _ in calls), 1)
        self.assertNotIn("\n", done.stdout.strip())
        writes = [(path, args, body) for path, args, body in calls if "--method" in args]
        return done.returncode, done.stdout, writes

    def assert_refused(self, *phrases, **answers):
        code, out, writes = self.promote(**answers)
        self.assertEqual((code, writes), (1, []), out)
        for phrase in phrases:
            self.assertIn(phrase, out)

    def test_the_button_offers_two_directions_and_only_actions_own_token(self):
        direction = WORKFLOW[True]["workflow_dispatch"]["inputs"]["direction"]
        self.assertEqual(direction["options"], ["develop to staging", "staging to main"])
        self.assertEqual(JOB["env"], {"DIRECTION": "${{ inputs.direction }}", "GH_TOKEN": "${{ github.token }}"})
        self.assertEqual({name for name, access in WORKFLOW["permissions"].items() if access == "write"}, {"contents"})
        self.assertNotIn("${{", STEP["run"])
        self.assertEqual(len(JOB["steps"]), 1)

    def test_both_directions_move_the_target_to_the_checked_commit_without_force(self):
        for direction, target in (("develop to staging", "staging"), ("staging to main", "main")):
            code, out, writes = self.promote(direction)
            self.assertEqual(code, 0, out)
            self.assertEqual(writes, [(f"{REPO}/git/refs/heads/{target}", ["--method", "PATCH", "--input", "-"],
                                       {"sha": SHA, "force": False})])
            self.assertIn(f"{target} now is at aaaaaaa", out)

    def test_nothing_to_promote_ends_green_whatever_the_checks_say(self):
        code, out, writes = self.promote(new=0, runs=((run(1, "failure"),),))
        self.assertEqual((code, writes), (0, []), out)
        self.assertIn("Nothing to promote", out)

    def test_target_commits_the_source_lacks_are_listed(self):
        self.assert_refused("staging has 2 commit(s) that develop lacks", 'ccccccc "Merge pull request #1"', 'ddddddd "::error::x"',
                            extra=(("c" * 40, "Merge pull request #1\n\nbody"), ("d" * 40, "::error::x")))

    def test_a_commit_without_checks_is_refused(self):
        self.assert_refused("has no checks yet", runs=((),))
        self.assert_refused("has no checks yet", runs=((run(9, path=SELF, event="workflow_dispatch"),),))

    def test_red_and_running_results_are_named(self):
        for conclusion in ("failure", "cancelled", "timed_out", "startup_failure", "action_required"):
            self.assert_refused(f'workflow ".github/workflows/checks.yml" (push) is {conclusion}', runs=((run(1, conclusion),),))
        self.assert_refused("(push) is in_progress", runs=((run(1, None, status="in_progress"),),))
        self.assert_refused("(push) is failure", runs=((run(1, path=".github/workflows/a.yml"),), (run(2, "failure"),)))
        self.assert_refused('check "scan" (other-app) is failure', checks=((check(1, "scan", "failure"),),))
        self.assert_refused('check "scan" (other-app) is queued', checks=((check(1, "scan", None, status="queued"),),))
        self.assert_refused('status "ci" is pending', statuses=((status(1, "ci", "pending"),),))

    def test_only_the_latest_result_counts(self):
        code, out, _ = self.promote(runs=((run(2), run(1, "failure")),), checks=((check(4, "scan"), check(3, "scan", "failure")),),
                                    statuses=((status(6, "ci"), status(5, "ci", "failure")),))
        self.assertEqual(code, 0, out)
        self.assert_refused("(push) is failure", runs=((run(1), run(2, "failure")),))

    def test_neutral_and_skipped_are_green_and_a_refused_click_does_not_count(self):
        code, out, _ = self.promote(runs=((run(1), run(2, "skipped", path=".github/workflows/a.yml"),
                                           run(3, "failure", path=SELF, event="workflow_dispatch")),),
                                    checks=((check(4, "lint", "neutral"),
                                             check(5, "promote-branch (manual button)", "failure", app="github-actions")),))
        self.assertEqual(code, 0, out)

    def test_a_refusal_by_github_is_shown_on_one_line(self):
        code, out, _ = self.promote(moved={"error": "Update is not a fast forward\n::error::x"})
        self.assertEqual(code, 1)
        self.assertIn('GitHub said "Update is not a fast forward".', out)


if __name__ == "__main__":
    unittest.main()
