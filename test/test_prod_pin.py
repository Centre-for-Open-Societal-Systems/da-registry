"""Prod deploys only a staging-channel rc that UAT ran, with ATI's pinned values, and moves only between reviewed versions."""
import copy
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ci" / "deploy"))
import oan_chart  # noqa: E402

PIN = json.loads((ROOT / "ci/deploy/oan-chart-prod.json").read_text(encoding="utf-8"))["registry"]
KUBECONFIG = """apiVersion: v1
kind: Config
clusters:
- name: ati
  cluster:
    server: %s
"""


def metadata(version, chart="openg2p-da-registry"):
    return json.dumps({"name": "da-registry", "chart": chart, "version": version, "status": "deployed"})


class CommittedProdPinTests(unittest.TestCase):
    def test_committed_pin_is_a_staging_rc_with_atis_values(self):
        pin = oan_chart.prod_profile()
        self.assertRegex(pin["repository"], r"/repository/(staging|main)/$")
        self.assertRegex(pin["version"], r"^\d+\.\d+\.\d+-(staging|rc)\.\d+$")
        self.assertEqual([url.rsplit("/environments/", 1)[1] for url, _ in oan_chart.prod_values_files(pin)],
                         ["ati/values/domain.yaml", "ati/values/hosts/da.yaml", "ati/values/da.yaml"])
        self.assertTrue(oan_chart.is_deployable(pin, "prod"))
        self.assertFalse(oan_chart.is_deployable(pin, "staging"))

    def test_values_and_hosts_check_come_from_one_oan_helm_commit(self):
        commit = PIN["values"]["commit"]
        urls = [url for url, _ in oan_chart.prod_values_files(PIN)] + [oan_chart.prod_hosts_check(PIN)[0]]
        self.assertEqual({re.search(r"oan-helm/([0-9a-f]{40})/", url).group(1) for url in urls}, {commit})

    def test_dev_pin_is_not_the_prod_pin(self):
        dev = json.loads((ROOT / "ci/deploy/oan-chart.json").read_text(encoding="utf-8"))["registry"]
        self.assertFalse(oan_chart.is_deployable(dev, "prod"))
        with self.assertRaises(ValueError):
            oan_chart.validate_prod(dev)


class ProdPinRulesTests(unittest.TestCase):
    def setUp(self):
        self.pin = copy.deepcopy(PIN)

    def rejected(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            oan_chart.validate_prod(self.pin)

    def test_develop_channel_is_rejected(self):
        self.pin["repository"] = re.sub(r"/repository/(staging|main)/$", "/repository/", self.pin["repository"])
        self.rejected("staging or main channel")

    def test_main_channel_holds_only_release_candidates(self):
        self.pin["repository"] = re.sub(r"/repository/(staging|main)/$", "/repository/main/", self.pin["repository"])
        self.pin.update(version="1.0.9-rc.3", upgradeFrom=[])
        self.assertIs(oan_chart.validate_prod(self.pin), self.pin)
        self.pin["version"] = "1.0.9-staging.3"
        self.rejected("only the release candidates")

    def test_develop_build_is_rejected(self):
        self.pin["version"] = "1.0.0-develop.14"
        self.rejected("staging rc")

    def test_both_staging_channel_lines_are_accepted(self):
        # Staging published DA as 1.0.0-rc.<n> before 1.0.1-staging.<n>; ATI runs 1.0.1-staging.1.
        for version, previous in (("1.0.0-rc.101", []), ("1.0.1-staging.4", ["1.0.1-staging.1"])):
            self.pin.update(version=version, upgradeFrom=previous)
            self.assertIs(oan_chart.validate_prod(self.pin), self.pin)

    def test_develop_build_in_upgrade_from_is_rejected(self):
        self.pin["upgradeFrom"] = ["1.0.1-develop.16"]
        self.rejected("upgradeFrom")

    def test_moving_commit_is_rejected(self):
        self.pin["repository"] = re.sub(r"[0-9a-f]{40}", "main", self.pin["repository"])
        self.rejected("immutable")

    def test_values_outside_ati_are_rejected(self):
        self.pin["values"]["files"][2]["path"] = "environments/staging/values/da.yaml"
        self.rejected("environments/ati")

    def test_unpinned_values_are_rejected(self):
        self.pin["values"]["files"][0]["sha256"] = ""
        self.rejected("sha256")

    def test_upgrade_from_itself_is_rejected(self):
        self.pin["upgradeFrom"] = [self.pin["version"]]
        self.rejected("upgradeFrom")

    def test_other_release_is_rejected(self):
        self.pin["namespace"] = "farmer"
        self.rejected("namespace da-registry")


class RequireCurrentTests(unittest.TestCase):
    def setUp(self):
        self.pin = copy.deepcopy(PIN)
        # The next move: ATI runs 1.0.1-staging.1, the newest UAT rc is 1.0.1-staging.4.
        self.pin.update(version="1.0.1-staging.4", upgradeFrom=["1.0.1-staging.1"])

    def test_committed_pin_redeploys_what_ati_runs(self):
        self.assertIn("redeploy", oan_chart.require_current(PIN, metadata(PIN["version"])))

    def test_redeploy_of_the_pinned_chart(self):
        self.assertIn("redeploy", oan_chart.require_current(self.pin, metadata("1.0.1-staging.4")))

    def test_upgrade_from_a_listed_version(self):
        self.assertIn("upgrade", oan_chart.require_current(self.pin, metadata("1.0.1-staging.1")))

    def test_unlisted_version_is_blocked(self):
        with self.assertRaisesRegex(ValueError, "neither the pinned"):
            oan_chart.require_current(self.pin, metadata("1.0.1-staging.3"))

    def test_downgrade_is_blocked(self):
        self.pin.update(version="1.0.1-staging.1", upgradeFrom=[])
        with self.assertRaisesRegex(ValueError, "neither the pinned"):
            oan_chart.require_current(self.pin, metadata("1.0.1-staging.4"))

    def test_missing_release_is_blocked(self):
        with self.assertRaisesRegex(ValueError, "no prod release"):
            oan_chart.require_current(self.pin, "")

    def test_other_chart_is_blocked(self):
        with self.assertRaisesRegex(ValueError, "runs chart"):
            oan_chart.require_current(self.pin, metadata("1.0.1-staging.4", chart="openg2p-farmer-registry"))


class ClusterTests(unittest.TestCase):
    def test_prod_kubeconfig(self):
        text = KUBECONFIG % PIN["cluster"]["apiServers"][0]
        self.assertIn("prod only", oan_chart.check_cluster(PIN, text, "prod-da-kubeconfig"))

    def test_other_credential_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "credential"):
            oan_chart.check_cluster(PIN, KUBECONFIG % PIN["cluster"]["apiServers"][0], "staging-rke2-kubeconfig")

    def test_staging_server_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "server"):
            oan_chart.check_cluster(PIN, KUBECONFIG % "https://10.0.1.212:6443", "prod-da-kubeconfig")


class ProdPipelineTests(unittest.TestCase):
    def test_prod_actions_run_only_on_main_and_deploy_needs_a_backup(self):
        operator = (ROOT / "ci/pipelines/operator.groovy").read_text(encoding="utf-8")
        self.assertIn("env.BRANCH_NAME == 'main' ? ['prod-dry-run', 'prod-deploy']", operator)
        self.assertIn("prod-deploy needs PROD_BACKUP_REF", operator)
        self.assertIn("submitter: 'admin'", operator)

    def test_operator_job_runs_only_on_main_and_loads_only_prod(self):
        operator = (ROOT / "ci/pipelines/operator.groovy").read_text(encoding="utf-8")
        self.assertIn("env.CHANGE_ID || env.BRANCH_NAME != 'main'", operator)
        self.assertIn("load('ci/pipelines/prod.groovy')", operator)
        self.assertEqual(re.findall(r"load\(([^)]*)\)", operator), ["'ci/pipelines/prod.groovy'"])
        self.assertIn("load('ci/pipelines/operator.groovy')", (ROOT / "Jenkinsfile.operator").read_text(encoding="utf-8"))
        # The merge job never deploys prod.
        self.assertNotIn("prod", (ROOT / "Jenkinsfile").read_text(encoding="utf-8"))

    def test_deploy_script_checks_what_da_sh_checks(self):
        script = (ROOT / "ci/deploy/deploy-prod.sh").read_text(encoding="utf-8")
        for secret in ("registry-db-admin", "commons-keycloak", "master-data-db-user", "awe-db-user",
                       "commons-services-staff-portal", "audit-manager", "consent-manager", "da-keycloak-users",
                       "commons-minio", "ecr-creds"):
            self.assertIn(secret, script)
        self.assertIn("db-proxy get deploy db-router", script)

    def test_deploy_script_checks_before_it_upgrades(self):
        script = (ROOT / "ci/deploy/deploy-prod.sh").read_text(encoding="utf-8")
        order = ["check-cluster prod", "require-deployable prod", "verify prod", "values-files prod",
                 "require-current prod", "hosts-check prod", "--dry-run=server", "--atomic --wait"]
        positions = [script.index(step) for step in order]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("PROD_BACKUP_REF", script)
        self.assertNotIn("--reuse-values", script)
        self.assertNotIn("--reset-values", script)


if __name__ == "__main__":
    unittest.main()
