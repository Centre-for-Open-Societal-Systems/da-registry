"""Run the promote button's Python step against a fake gh; no writes leave the test."""
import base64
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
OLD = "b" * 40  # the commit staging is at before the promotion
NEWER = "e" * 40  # a commit that reaches develop during the promotion
BUMP = "f" * 40
HEAD = "repos/example/registry/git/ref/heads/develop"
CHECKS = "repos/example/registry/actions/workflows/checks.yml/dispatches"
WORKFLOWS = "repos/example/registry/contents/.github/workflows?ref="
REPO = "repos/example/registry"
SELF = ".github/workflows/promote.yml@refs/heads/develop"

# Answers by path from a JSON file, each a value, {"error": text}, or {"turns": [...]} with one answer for each call of
# that path (the last one stays); every call is recorded.
FAKE_GH = r'''import json, sys
folder = sys.argv[1]
args = sys.argv[2:]
assert args[0] == "api"
path = args[1]
body = json.load(sys.stdin) if "--input" in args else None
with open(folder + "/calls", "a+", encoding="utf-8") as calls:
    calls.seek(0)
    turn = sum(json.loads(line)[0] == path for line in calls)
    calls.write(json.dumps([path, args[2:], body]) + "\n")
with open(folder + "/answers.json", encoding="utf-8") as source: answer = json.load(source)[path]
if isinstance(answer, dict) and "turns" in answer: answer = answer["turns"][min(turn, len(answer["turns"]) - 1)]
if isinstance(answer, dict) and "error" in answer:
    print(answer["error"], file=sys.stderr)
    raise SystemExit(1)
if answer is not None: print(json.dumps(answer))
'''


def init_yaml(version):
    return f"# Repository\nname: registry\nversion: {version}\nport: 8000\n"


def tree(sha, init, content="1"):
    """The answers for the tree of `sha`: init.yaml with this text, or none, and one other file."""
    entries = [{"path": "README.md", "mode": "100644", "sha": f"readme-{content}"}]
    if init is not None:
        entries.append({"path": "init.yaml", "mode": "100644", "sha": f"init-{sha[0]}"})
    blob = {"content": base64.b64encode((init or "").encode()).decode()}
    return {f"{REPO}/git/trees/{sha}": {"tree": entries}, f"{REPO}/git/blobs/init-{sha[0]}": blob}


def moves(*shas):
    return {"turns": [{"object": {"sha": sha}} for sha in shas]}


def run(ident, conclusion="success", path=".github/workflows/checks.yml", event="push", status="completed"):
    return {"id": ident, "path": path, "event": event, "status": status, "conclusion": conclusion}


def check(ident, name, conclusion="success", app="other-app", status="completed"):
    return {"id": ident, "name": name, "status": status, "conclusion": conclusion, "app": {"slug": app}}


def status(ident, context, state="success"):
    return {"id": ident, "context": context, "state": state}


class PromoteTests(unittest.TestCase):
    def promote(self, direction="develop to staging", runs=((run(1),),), checks=((),), statuses=((),), extra=(), new=3, moved=None,
                init=init_yaml("1.0.7"), staging_init=init_yaml("1.0.6"), staging_content="0", more=None, marked_only=False):
        source, target = direction.split(" to ")
        answers = {
            f"{REPO}/git/ref/heads/{source}": {"object": {"sha": SHA}},
            f"{REPO}/compare/{SHA}...{target}?per_page=100": [
                {"ahead_by": len(extra), "behind_by": new, "commits": [{"sha": sha, "commit": {"message": message}}],
                 "merge_base_commit": {"sha": OLD}}
                for sha, message in extra] or [{"ahead_by": 0, "behind_by": new, "commits": [], "merge_base_commit": {"sha": OLD}}],
            f"{REPO}/actions/runs?head_sha={SHA}&per_page=100": [{"workflow_runs": list(page)} for page in runs],
            f"{REPO}/commits/{SHA}/check-runs?per_page=100": [{"check_runs": list(page)} for page in checks],
            f"{REPO}/commits/{SHA}/statuses?per_page=100": [list(page) for page in statuses],
            f"{REPO}/git/refs/heads/{target}": moved or {"object": {"sha": SHA}},
            **tree(SHA, init), **tree(OLD, staging_init, staging_content),
            "graphql": {"data": {"createCommitOnBranch": {"commit": {"oid": BUMP}}}},
            f"{REPO}/statuses/{SHA}": {"state": "success"},
            CHECKS: None, WORKFLOWS + BUMP: [{"name": "checks.yml"}, {"name": "images.yml"}],
            **(more or {}),
        }
        with tempfile.TemporaryDirectory() as folder:
            temp = Path(folder)
            (temp / "gh.py").write_text(FAKE_GH, encoding="utf-8")
            (temp / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
            env = dict(os.environ, DIRECTION=direction, GITHUB_REPOSITORY="example/registry", RETRY_SECONDS="0",
                       GITHUB_STEP_SUMMARY=str(temp / "summary"), GH_COMMAND=json.dumps([sys.executable, str(temp / "gh.py"), folder]))
            done = subprocess.run([sys.executable, "-c", STEP["run"]], env=env, text=True, timeout=30,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            calls = [json.loads(line) for line in (temp / "calls").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(done.stdout, (temp / "summary").read_text(encoding="utf-8"))
        self.assertNotIn("\n", done.stdout.strip())
        writes = [(path, args, body) for path, args, body in calls if "--method" in args or path == "graphql"]
        # The mark goes to exactly the commit that is moved, right before the move, and never stands alone.
        moves_target = [index for index, write in enumerate(writes) if "/git/refs/heads/" in write[0]]
        marks = [index for index, write in enumerate(writes) if "/statuses/" in write[0]]
        self.assertEqual(marks, [0] if marked_only else [index - 1 for index in moves_target])
        for index in marks:
            path, args, body = writes[index]
            self.assertEqual((path, args), (f"{REPO}/statuses/{SHA}", ["--method", "POST", "--input", "-"]))
            self.assertEqual(body, {"state": "success", "context": "promotion", "description": f"All checks were green for {target}"})
        return done.returncode, done.stdout, [write for write in writes if "/statuses/" not in write[0]]

    def assert_refused(self, *phrases, **answers):
        code, out, writes = self.promote(**answers)
        self.assertEqual((code, writes), (1, []), out)
        for phrase in phrases:
            self.assertIn(phrase, out)

    def assert_raised(self, write, version, expected_head=SHA):
        path, _, body = write
        self.assertEqual(path, "graphql")
        request = body["variables"]["input"]
        self.assertEqual(request["branch"], {"repositoryNameWithOwner": "example/registry", "branchName": "develop"})
        self.assertEqual(request["expectedHeadOid"], expected_head)
        self.assertEqual(request["message"], {"headline": f"chore: raise the version to {version}"})
        [addition] = request["fileChanges"]["additions"]
        self.assertEqual((addition["path"], base64.b64decode(addition["contents"]).decode()), ("init.yaml", init_yaml(version)))

    def test_the_button_offers_two_directions_and_only_actions_own_token(self):
        direction = WORKFLOW[True]["workflow_dispatch"]["inputs"]["direction"]
        self.assertEqual(direction["options"], ["develop to staging", "staging to main"])
        self.assertEqual(JOB["env"], {"DIRECTION": "${{ inputs.direction }}", "GH_TOKEN": "${{ github.token }}"})
        self.assertEqual({name for name, access in WORKFLOW["permissions"].items() if access == "write"}, {"contents", "actions", "statuses"})
        self.assertNotIn("${{", STEP["run"])
        self.assertEqual(len(JOB["steps"]), 1)

    def assert_moved(self, write, target):
        self.assertEqual(write, (f"{REPO}/git/refs/heads/{target}", ["--method", "PATCH", "--input", "-"], {"sha": SHA, "force": False}))

    def test_staging_moves_to_the_checked_commit_and_then_develop_gets_the_next_version(self):
        code, out, writes = self.promote()
        self.assertEqual((code, len(writes)), (0, 3), out)
        self.assert_moved(writes[0], "staging")
        self.assert_raised(writes[1], "1.0.8")
        self.assertEqual(writes[2], (CHECKS, ["--method", "POST", "--input", "-"], {"ref": "develop"}))
        self.assertIn("staging now is at aaaaaaa", out)
        self.assertIn("develop now has version 1.0.8 (fffffff); its checks have started.", out)

    def test_staging_to_main_only_moves_main(self):
        code, out, writes = self.promote("staging to main")
        self.assertEqual((code, len(writes)), (0, 1), out)
        self.assert_moved(writes[0], "main")
        self.assertIn("main now is at aaaaaaa", out)

    def test_a_repository_without_init_yaml_has_no_version_to_raise(self):
        for staging_init in (None, init_yaml("1.0.6")):
            code, out, writes = self.promote(init=None, staging_init=staging_init)
            self.assertEqual((code, len(writes)), (0, 1), out)
            self.assert_moved(writes[0], "staging")

    def test_a_first_version_file_is_promoted_and_raised(self):
        code, out, writes = self.promote(staging_init=None)
        self.assertEqual((code, len(writes)), (0, 3), out)
        self.assert_raised(writes[1], "1.0.8")

    def test_a_version_raised_in_between_stays(self):
        code, out, writes = self.promote(more={HEAD: moves(SHA, NEWER), **tree(NEWER, init_yaml("1.1.0"))})
        self.assertEqual((code, len(writes)), (0, 1), out)
        self.assertIn("already is 1.1.0 and stays", out)

    def test_only_a_new_version_is_nothing_to_promote(self):
        code, out, writes = self.promote(new=1, staging_content="1", runs=((run(1, "failure"),),))
        self.assertEqual((code, writes), (0, []), out)
        self.assertIn("Nothing to promote: only the version is new", out)

    def test_another_change_in_init_yaml_is_promoted(self):
        code, out, writes = self.promote(new=1, staging_content="1", staging_init=init_yaml("1.0.6").replace("8000", "8001"))
        self.assertEqual((code, len(writes)), (0, 3), out)

    def test_develop_moving_in_between_is_read_again(self):
        code, out, writes = self.promote(more={
            HEAD: moves(SHA, SHA, NEWER), **tree(NEWER, init_yaml("1.0.7"), "2"),
            "graphql": {"turns": [{"error": "Expected branch to point to"}, {"data": {"createCommitOnBranch": {"commit": {"oid": BUMP}}}}]}})
        self.assertEqual((code, len(writes)), (0, 4), out)
        self.assert_raised(writes[1], "1.0.8")
        self.assert_raised(writes[2], "1.0.8", NEWER)

    def test_a_version_that_cannot_be_raised_ends_red_and_says_that_staging_moved(self):
        code, out, writes = self.promote(more={"graphql": {"error": "Something went wrong\n::error::x"}})
        self.assertEqual((code, len(writes)), (1, 2), out)
        for phrase in ("staging now is at aaaaaaa", 'NOT raised: "Something went wrong"', "Run this button again"):
            self.assertIn(phrase, out)
        self.assertNotIn("Not promoted", out)

    def test_develop_moving_every_time_ends_red(self):
        shas = [digit * 40 for digit in "0123456789"]
        more = {HEAD: moves(SHA, *shas), "graphql": {"error": "Expected branch to point to"}}
        for sha in shas:
            more.update(tree(sha, init_yaml("1.0.7")))
        code, out, writes = self.promote(more=more)
        self.assertEqual((code, len(writes)), (1, 6), out)
        self.assertIn("develop kept moving", out)

    def test_the_second_click_only_raises_the_version(self):
        code, out, writes = self.promote(new=0, staging_init=init_yaml("1.0.7"), staging_content="1", runs=((run(1, "failure"),),))
        self.assertEqual((code, len(writes)), (0, 2), out)
        self.assert_raised(writes[0], "1.0.8")
        self.assertEqual(writes[1][0], CHECKS)
        self.assertIn("Nothing to promote", out)

    def test_a_second_click_with_newer_content_raises_the_version_and_moves_nothing(self):
        code, out, writes = self.promote(staging_init=init_yaml("1.0.7"))
        self.assertEqual((code, len(writes)), (1, 2), out)
        self.assert_raised(writes[0], "1.0.8")
        self.assertIn("Not promoted. staging already has version 1.0.7", out)
        self.assertIn("Promote again when the checks of develop are green.", out)

    def test_checks_that_do_not_start_end_red(self):
        code, out, writes = self.promote(more={CHECKS: {"error": "Resource not accessible"}})
        self.assertEqual((code, len(writes)), (1, 3), out)
        self.assertIn("develop now has version 1.0.8 (fffffff), but not all its checks started (checks.yml: \"Resource not accessible\")", out)

    def test_every_check_a_push_starts_is_started(self):
        others = [CHECKS.replace("checks.yml", name) for name in ("build.yml", "dashboard-delivery.yml")]
        names = [{"name": name} for name in ("promote.yml", "checks.yml", "build.yml", "dashboard-delivery.yml")]
        code, out, writes = self.promote(more={WORKFLOWS + BUMP: names, others[0]: {"error": "no"}, others[1]: None})
        self.assertEqual((code, [path for path, _, _ in writes[2:]]), (1, [CHECKS, *others]), out)
        self.assertIn('not all its checks started (build.yml: "no")', out)

    def test_an_unreadable_list_of_workflows_ends_red(self):
        code, out, writes = self.promote(more={WORKFLOWS + BUMP: {"error": "no"}})
        self.assertEqual((code, len(writes)), (1, 2), out)
        self.assertIn("develop now has version 1.0.8 (fffffff), but not all its checks started", out)

    def test_the_button_knows_every_workflow_a_push_to_develop_starts(self):
        for path in (ROOT / ".github/workflows").glob("*.yml"):
            if "push" in yaml.safe_load(path.read_text(encoding="utf-8"))[True]:
                self.assertIn(f'"{path.name}"', STEP["run"])

    def test_a_version_commit_whose_answer_got_lost_still_gets_its_checks(self):
        code, out, writes = self.promote(more={HEAD: moves(SHA, SHA, BUMP), **tree(BUMP, init_yaml("1.0.8"), "1"), "graphql": {"error": "timeout"}})
        self.assertEqual((code, len(writes)), (0, 3), out)
        self.assertEqual(writes[2][0], CHECKS)
        self.assertIn("develop now has version 1.0.8 (fffffff); its checks have started.", out)

    def test_a_broken_version_is_refused_before_anything_moves(self):
        for text in ("name: registry\n", "version: 1.0\n", "version: 01.0.7\n", "version: 1.0.7-rc.1\n", "version: 1.0.7\nversion: 1.0.8\n"):
            self.assert_refused("init.yaml on develop does not have exactly one line", init=text)

    def test_line_ends_and_comments_of_init_yaml_stay(self):
        text = "name: registry\r\nversion: 1.0.9\r\n# é\r\n"
        _, out, writes = self.promote(init=text)
        [addition] = writes[1][2]["variables"]["input"]["fileChanges"]["additions"]
        self.assertEqual(base64.b64decode(addition["contents"]).decode(), text.replace("1.0.9", "1.0.10"), out)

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

    def test_a_mark_that_cannot_be_set_moves_nothing(self):
        code, out, writes = self.promote(more={f"{REPO}/statuses/{SHA}": {"error": "Resource not accessible"}}, marked_only=True)
        self.assertEqual((code, writes), (1, []), out)
        self.assertIn('Not promoted. GitHub said "Resource not accessible".', out)

    def test_an_earlier_mark_is_no_check(self):
        self.assert_refused("has no checks yet", runs=((),), statuses=((status(1, "promotion"),),))
        code, out, _ = self.promote("staging to main", statuses=((status(1, "promotion", "failure"),),))
        self.assertEqual(code, 0, out)

    def test_a_refusal_by_github_is_shown_on_one_line(self):
        code, out, _ = self.promote(moved={"error": "Update is not a fast forward\n::error::x"})
        self.assertEqual(code, 1)
        self.assertIn('GitHub said "Update is not a fast forward".', out)


if __name__ == "__main__":
    unittest.main()
