"""A merge into main promotes staging's chart to a release candidate in oan-helm repository/main/ and deploys nothing."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "ci/pipelines/main.groovy").read_text(encoding="utf-8")


class MainPipelineTests(unittest.TestCase):
    def test_publishes_to_the_main_channel(self):
        # Without --release-candidate, oan-helm publish_chart.py files an -rc.<n> chart under repository/staging/.
        self.assertIn("publish_chart.py built-chart/*.tgz --release-candidate", MAIN)

    def test_jenkinsfile_routes_main_pushes_only(self):
        jenkinsfile = (ROOT / "Jenkinsfile").read_text(encoding="utf-8")
        self.assertIn("env.CHANGE_ID ? 'dev' : ([staging: 'staging', main: 'main'][env.BRANCH_NAME] ?: 'dev')", jenkinsfile)

    def test_promotes_the_da_release_with_atis_overlay(self):
        spec = importlib.util.spec_from_file_location("promote_rc", str(ROOT / "ci/release/promote_rc.py"))
        promote_rc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(promote_rc)
        self.assertEqual((promote_rc.CHART, promote_rc.RELEASE, promote_rc.NAMESPACE, promote_rc.OVERLAY),
                         ("openg2p-da-registry", "da-registry", "da-registry", "environments/ati/values/da.yaml"))


if __name__ == "__main__":
    unittest.main()
