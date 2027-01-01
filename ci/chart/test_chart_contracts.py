"""Render this repository's registry chart with the platform subchart and check how the API pods start."""
import os
import subprocess
import unittest
from pathlib import Path

import yaml

CHART = Path(__file__).resolve().parents[2] / "helm" / "openg2p-da-registry"
HELM = os.environ.get("HELM", "helm")


class ChartContracts(unittest.TestCase):
    def documents(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return [document for document in yaml.safe_load_all(result.stdout) if document]

    def test_the_celery_worker_replaces_its_database_connections_at_every_use(self):
        # Its task modules run on separate event loops and share the pool.
        environment = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))["registry"]["celeryWorker"]["envVars"]
        self.assertEqual(environment["REGISTRY_CELERY_WORKERS_DB_POOL_RECYCLE"], "0")

    def test_a_failed_startup_migration_fails_the_pod_and_the_init_waits_for_the_grant(self):
        # The APIs are off in the chart's own values (a deployment turns them on and names the images).
        command = [HELM, "template", "oan-check", str(CHART), "--namespace", "oan-check"]
        for key in ("staffApi", "partnerApi"):
            command += ["--set", f"registry.{key}.enabled=true",
                        "--set-string", f"registry.{key}.image.repository=example.invalid/{key}",
                        "--set-string", f"registry.{key}.image.tag=fixture"]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        for component, module, prefix, env in (
            ("staff-portal-api", "openg2p_registry_staff_api", "STAFF_PORTAL", "REGISTRY_STAFF_PORTAL_API"),
            ("partner-api", "openg2p_registry_partner_api", "PARTNER", "REGISTRY_PARTNER_API"),
        ):
            with self.subTest(component=component):
                deployment, = [
                    doc for doc in self.documents(result)
                    if doc["kind"] == "Deployment"
                    and doc["spec"]["selector"]["matchLabels"].get("app.kubernetes.io/component") == component
                ]
                pod = deployment["spec"]["template"]["spec"]
                container = pod["containers"][0]
                self.assertEqual(container["command"], ["sh", "-c"])
                start, = container["args"]
                self.assertTrue(start.startswith(f"python3 -m {module}.main migrate && exec "), start)
                self.assertNotIn(";", start)
                init, = [item for item in pod["initContainers"] if item["name"] == "postgres-checker"]
                wait = init["args"][1]
                self.assertIn("has_schema_privilege(current_user,'public','CREATE')", wait)
                self.assertIn(f'PGPASSWORD="${{{env}_DB_PASSWORD}}"', wait)
                self.assertNotIn("pg_isready", wait)
                names = {entry["name"] for entry in init["env"]}
                self.assertLessEqual({f"{env}_DB_{key}" for key in ("HOSTNAME", "USERNAME", "PASSWORD", "DBNAME")}, names)
                self.assertTrue(all("value" not in entry for entry in init["env"] if entry["name"].endswith("_DB_PASSWORD")))

    def test_own_helper_containers_run_non_root(self):
        docs = [d for tpl, extra in (("ecr-pull-secret.yaml", ["--set", "ecrPullSecret.enabled=true", "--set-string", "ecrPullSecret.registry=123456789012.dkr.ecr.ap-south-1.amazonaws.com"]),
                                     ("sample-approver-password.yaml", []))
                for d in self.documents(subprocess.run([HELM, "template", "oan-check", str(CHART), "--show-only", f"templates/{tpl}", *extra], capture_output=True, text=True, encoding="utf-8"))
                if d["kind"] in ("Job", "CronJob")]
        self.assertEqual(len(docs), 3)
        for d in docs:
            pod = d["spec"]["jobTemplate"]["spec"]["template"]["spec"] if d["kind"] == "CronJob" else d["spec"]["template"]["spec"]
            self.assertIs(pod["securityContext"]["runAsNonRoot"], True, d["metadata"]["name"])
            self.assertGreater(pod["securityContext"]["runAsUser"], 0, d["metadata"]["name"])
            for c in (pod.get("initContainers") or []) + pod["containers"]:
                self.assertIn("ALL", c["securityContext"]["capabilities"]["drop"], c["name"])
                self.assertIs(c["securityContext"]["allowPrivilegeEscalation"], False, c["name"])
                self.assertIs(c["securityContext"]["readOnlyRootFilesystem"], True, c["name"])
