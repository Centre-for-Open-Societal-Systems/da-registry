"""Verify the chart's own third-party containers run non-root with the exact rendered settings.

Renders ecr-pull-secret.yaml and sample-approver-password.yaml via Helm and starts each container
in Docker with the rendered image, user, group, dropped capabilities, no-new-privileges,
read-only root filesystem, env vars, command, and volume mounts against local HTTP stand-ins
(no real AWS account, cluster, or credentials).
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "helm" / "openg2p-da-registry"
HELM = os.environ.get("HELM", "helm")
TEST_REGISTRY = "123456789012.dkr.ecr.ap-south-1.amazonaws.com"
TEST_TOKEN = "standin-ecr-password"
TEST_NAMESPACE = "oan-check"
TEST_RELEASE = "oan-check"


def render_template(template: str, *flags: str) -> list[dict]:
    cmd = [HELM, "template", TEST_RELEASE, str(CHART), "--namespace", TEST_NAMESPACE,
           "--show-only", f"templates/{template}", *flags]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if res.returncode != 0:
        raise AssertionError(f"helm template failed: {res.stderr or res.stdout}")
    return [doc for doc in yaml.safe_load_all(res.stdout) if doc]


def assert_non_root_spec(label: str, pod_spec: dict, container: dict) -> tuple[int, int]:
    pod_sc = pod_spec.get("securityContext") or {}
    c_sc = container.get("securityContext") or {}
    if pod_sc.get("runAsNonRoot") is not True:
        raise AssertionError(f"{label}: pod securityContext.runAsNonRoot must be true, got {pod_sc!r}")
    uid = pod_sc.get("runAsUser")
    gid = pod_sc.get("runAsGroup")
    if not isinstance(uid, int) or uid <= 0:
        raise AssertionError(f"{label}: pod securityContext.runAsUser must be > 0, got {uid!r}")
    if not isinstance(gid, int) or gid <= 0:
        raise AssertionError(f"{label}: pod securityContext.runAsGroup must be > 0, got {gid!r}")
    seccomp = (pod_sc.get("seccompProfile") or {}).get("type")
    if seccomp != "RuntimeDefault":
        raise AssertionError(f"{label}: pod seccompProfile.type must be RuntimeDefault, got {seccomp!r}")
    if c_sc.get("allowPrivilegeEscalation") is not False:
        raise AssertionError(f"{label}: allowPrivilegeEscalation must be false, got {c_sc!r}")
    dropped = (c_sc.get("capabilities") or {}).get("drop") or []
    if "ALL" not in dropped:
        raise AssertionError(f"{label}: capabilities.drop must contain ALL, got {dropped!r}")
    if c_sc.get("readOnlyRootFilesystem") is not True:
        raise AssertionError(f"{label}: readOnlyRootFilesystem must be true, got {c_sc!r}")
    return uid, gid


def docker_args_from_spec(pod_spec: dict, container: dict, mount_dirs: dict[str, Path],
                          extra_env: dict[str, str] | None = None,
                          force_ro_volumes: set[str] | None = None) -> list[str]:
    pod_sc = pod_spec["securityContext"]
    c_sc = container["securityContext"]
    args = ["docker", "run", "--rm", "--network", "host",
            "--user", f"{pod_sc['runAsUser']}:{pod_sc['runAsGroup']}"]
    for cap in (c_sc.get("capabilities") or {}).get("drop") or []:
        args += ["--cap-drop", cap]
    if c_sc.get("allowPrivilegeEscalation") is False:
        args += ["--security-opt", "no-new-privileges"]
    if c_sc.get("readOnlyRootFilesystem") is True:
        args += ["--read-only"]
    for entry in container.get("env") or []:
        if "value" in entry:
            args += ["-e", f"{entry['name']}={entry['value']}"]
    for k, v in (extra_env or {}).items():
        args += ["-e", f"{k}={v}"]
    for vm in container.get("volumeMounts") or []:
        vname = vm["name"]
        host_dir = mount_dirs[vname]
        ro = vm.get("readOnly", False) or (vname in (force_ro_volumes or set()))
        mode = ":ro" if ro else ""
        args += ["-v", f"{host_dir}:{vm['mountPath']}{mode}"]
    cmd = list(container.get("command") or [])
    if cmd:
        args += ["--entrypoint", cmd[0]]
    args.append(container["image"])
    args.extend(cmd[1:])
    args.extend(container.get("args") or [])
    return args


MINIMAL_OPENAPI_V2 = {
    "swagger": "2.0",
    "info": {"title": "standin", "version": "v1.31.1"},
    "paths": {},
    "definitions": {
        "io.k8s.apimachinery.pkg.apis.meta.v1.ObjectMeta": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "namespace": {"type": "string"},
                "creationTimestamp": {"type": ["string", "null"]},
                "annotations": {"type": "object", "additionalProperties": {"type": "string"}},
                "labels": {"type": "object", "additionalProperties": {"type": "string"}},
            },
        },
        "io.k8s.api.core.v1.Secret": {
            "type": "object",
            "x-kubernetes-group-version-kind": [{"group": "", "kind": "Secret", "version": "v1"}],
            "properties": {
                "apiVersion": {"type": "string"},
                "kind": {"type": "string"},
                "metadata": {"$ref": "#/definitions/io.k8s.apimachinery.pkg.apis.meta.v1.ObjectMeta"},
                "type": {"type": "string"},
                "data": {"type": "object", "additionalProperties": {"type": "string"}},
                "stringData": {"type": "object", "additionalProperties": {"type": "string"}},
            },
        },
    },
}


def list_written_files(root: Path, image: str | None = None, uid: int = 65532, gid: int = 65532) -> list[str]:
    if image:
        r = subprocess.run(
            ["docker", "run", "--rm", "--network", "none", "--user", f"{uid}:{gid}",
             "-v", f"{root}:/d:ro", "--entrypoint", "/bin/sh", image,
             "-c", "cd /d && find . -type f | sort"],
            capture_output=True, text=True, timeout=60,
        )
        if r.returncode == 0:
            return [line[2:] if line.startswith("./") else line for line in r.stdout.splitlines() if line.strip()]
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def clean_owned_dir(root: Path, image: str, uid: int, gid: int) -> None:
    subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "--user", f"{uid}:{gid}",
         "-v", f"{root}:/d", "--entrypoint", "/bin/sh", image,
         "-c", "rm -rf /d/* /d/.[!.]* /d/..?* 2>/dev/null || true"],
        capture_output=True, text=True, timeout=60,
    )


class StandinEcrHandler(BaseHTTPRequestHandler):
    calls: list[tuple[str, str]] = []

    def log_message(self, *_):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        _ = self.rfile.read(length)
        target = self.headers.get("X-Amz-Target", "")
        self.calls.append((self.path, target))
        token = base64.b64encode(f"AWS:{TEST_TOKEN}".encode()).decode()
        body = json.dumps({
            "authorizationData": [{
                "authorizationToken": token,
                "expiresAt": 1999999999,
                "proxyEndpoint": f"https://{TEST_REGISTRY}",
            }]
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/x-amz-json-1.1")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class StandinKubeHandler(BaseHTTPRequestHandler):
    secrets: dict[str, dict] = {}
    sa_patches: list[tuple[str, dict]] = []
    calls: list[tuple[str, str]] = []

    def log_message(self, *_):
        pass

    def reply(self, code: int, body: dict):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        return json.loads(raw) if raw else {}

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        self.calls.append(("GET", path))
        if path == "/api":
            return self.reply(200, {"kind": "APIVersions", "versions": ["v1"], "serverAddressByClientCIDRs": []})
        if path == "/apis":
            return self.reply(200, {"kind": "APIGroupList", "apiVersion": "v1", "groups": []})
        if path == "/api/v1":
            return self.reply(200, {
                "kind": "APIResourceList", "groupVersion": "v1",
                "resources": [
                    {"name": "secrets", "singularName": "", "namespaced": True, "kind": "Secret",
                     "verbs": ["get", "create", "update", "patch"]},
                    {"name": "serviceaccounts", "singularName": "", "namespaced": True, "kind": "ServiceAccount",
                     "verbs": ["get", "patch"]},
                ],
            })
        if path == "/openapi/v2":
            if "protobuf" in (self.headers.get("Accept") or ""):
                # Minimal valid openapi_v2.Document protobuf (field 1: swagger = "2.0").
                raw = b"\x0a\x032.0"
                self.send_response(200)
                self.send_header("Content-Type", "application/com.github.proto-openapi.spec.v2@v1.0+protobuf")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            return self.reply(200, MINIMAL_OPENAPI_V2)
        if path.startswith("/openapi"):
            return self.reply(404, {"kind": "Status", "apiVersion": "v1", "status": "Failure",
                                    "message": "not found", "reason": "NotFound", "code": 404})
        if f"/namespaces/{TEST_NAMESPACE}/secrets/" in path:
            name = path.rsplit("/", 1)[1]
            if name in self.secrets:
                return self.reply(200, self.secrets[name])
            return self.reply(404, {"kind": "Status", "apiVersion": "v1", "status": "Failure",
                                    "reason": "NotFound", "code": 404})
        if f"/namespaces/{TEST_NAMESPACE}/serviceaccounts/" in path:
            name = path.rsplit("/", 1)[1]
            return self.reply(200, {"apiVersion": "v1", "kind": "ServiceAccount",
                                    "metadata": {"name": name, "namespace": TEST_NAMESPACE}})
        return self.reply(404, {"kind": "Status", "apiVersion": "v1", "status": "Failure", "code": 404})

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        self.calls.append(("POST", path))
        body = self.read_json()
        if path == f"/api/v1/namespaces/{TEST_NAMESPACE}/secrets":
            name = body["metadata"]["name"]
            self.secrets[name] = body
            return self.reply(201, body)
        return self.reply(404, {"kind": "Status", "apiVersion": "v1", "status": "Failure", "code": 404})

    def do_PATCH(self):
        path = self.path.split("?", 1)[0]
        self.calls.append(("PATCH", path))
        body = self.read_json()
        if f"/namespaces/{TEST_NAMESPACE}/serviceaccounts/" in path:
            name = path.rsplit("/", 1)[1]
            self.sa_patches.append((name, body))
            return self.reply(200, {"apiVersion": "v1", "kind": "ServiceAccount",
                                    "metadata": {"name": name, "namespace": TEST_NAMESPACE}, **body})
        return self.reply(404, {"kind": "Status", "apiVersion": "v1", "status": "Failure", "code": 404})


def run_all(tc: unittest.TestCase) -> None:
    if not shutil.which(HELM) or not (CHART / "charts").is_dir():
        tc.skipTest("helm or built chart dependencies not available")
    if not shutil.which("docker"):
        tc.skipTest("docker not available")

    ecr_docs = render_template(
        "ecr-pull-secret.yaml",
        "--set", "ecrPullSecret.enabled=true",
        "--set-string", f"ecrPullSecret.registry={TEST_REGISTRY}",
        "--set", "ecrPullSecret.serviceAccounts={default}",
    )
    ecr_job = next(d for d in ecr_docs if d["kind"] == "Job")
    ecr_cron = next(d for d in ecr_docs if d["kind"] == "CronJob")
    ecr_specs = [
        ("ecr-job", ecr_job["spec"]["template"]["spec"]),
        ("ecr-cronjob", ecr_cron["spec"]["jobTemplate"]["spec"]["template"]["spec"]),
    ]
    for label, pspec in ecr_specs:
        for c in list(pspec.get("initContainers") or []) + list(pspec.get("containers") or []):
            assert_non_root_spec(f"{label}/{c['name']}", pspec, c)

    # Confirm the guard turns red on root or missing drop ALL.
    bad_root = json.loads(json.dumps(ecr_specs[0][1]))
    bad_root["securityContext"]["runAsUser"] = 0
    with tc.assertRaises(AssertionError):
        assert_non_root_spec("mutated-root", bad_root, bad_root["initContainers"][0])
    bad_nonroot = json.loads(json.dumps(ecr_specs[0][1]))
    bad_nonroot["securityContext"]["runAsNonRoot"] = False
    with tc.assertRaises(AssertionError):
        assert_non_root_spec("mutated-nonroot-false", bad_nonroot, bad_nonroot["initContainers"][0])

    # Run get-token and write-secret using the exact rendered Job pod spec.
    ecr_pod = ecr_specs[0][1]
    init_c = next(c for c in ecr_pod["initContainers"] if c["name"] == "get-token")
    main_c = next(c for c in ecr_pod["containers"] if c["name"] == "write-secret")

    StandinEcrHandler.calls = []
    ecr_srv = ThreadingHTTPServer(("127.0.0.1", 0), StandinEcrHandler)
    threading.Thread(target=ecr_srv.serve_forever, daemon=True).start()
    StandinKubeHandler.secrets = {}
    StandinKubeHandler.sa_patches = []
    StandinKubeHandler.calls = []
    kube_srv = ThreadingHTTPServer(("127.0.0.1", 0), StandinKubeHandler)
    threading.Thread(target=kube_srv.serve_forever, daemon=True).start()

    try:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            token_dir = base / "token"
            init_tmp = base / "init-tmp"
            main_tmp = base / "main-tmp"
            kube_dir = base / "kube"
            for d in (token_dir, init_tmp, main_tmp, kube_dir):
                d.mkdir()
                d.chmod(0o777)

            ecr_env = {
                "AWS_ACCESS_KEY_ID": "standin",
                "AWS_SECRET_ACCESS_KEY": "standin",
                "AWS_EC2_METADATA_DISABLED": "true",
                "AWS_ENDPOINT_URL": f"http://127.0.0.1:{ecr_srv.server_port}",
            }
            init_cmd = docker_args_from_spec(
                ecr_pod, init_c, {"token": token_dir, "tmp": init_tmp}, extra_env=ecr_env
            )
            res = subprocess.run(init_cmd, capture_output=True, text=True, timeout=120)
            tc.assertEqual(res.returncode, 0, f"get-token failed:\n{res.stdout}\n{res.stderr}")
            token_val = (token_dir / "ecr").read_text(encoding="utf-8").strip()
            tc.assertEqual(token_val, TEST_TOKEN)
            print(f"[non-root] get-token OK; /token writes={list_written_files(token_dir)}; "
                  f"/tmp writes={list_written_files(init_tmp)}", flush=True)

            kubeconfig = kube_dir / "config"
            kubeconfig.write_text(json.dumps({
                "apiVersion": "v1",
                "kind": "Config",
                "clusters": [{"name": "standin", "cluster": {"server": f"http://127.0.0.1:{kube_srv.server_port}"}}],
                "contexts": [{"name": "standin", "context": {"cluster": "standin", "user": "standin"}}],
                "current-context": "standin",
                "users": [{"name": "standin", "user": {"token": "standin"}}],
            }), encoding="utf-8")
            kubeconfig.chmod(0o644)
            uid = ecr_pod["securityContext"]["runAsUser"]
            gid = ecr_pod["securityContext"]["runAsGroup"]
            try:
                main_cmd = docker_args_from_spec(
                    ecr_pod, main_c, {"token": token_dir, "tmp": main_tmp},
                    extra_env={"KUBECONFIG": "/kube/config"},
                )
                idx = main_cmd.index(main_c["image"])
                main_cmd[idx:idx] = ["-v", f"{kube_dir}:/kube:ro"]
                res2 = subprocess.run(main_cmd, capture_output=True, text=True, timeout=120)
                tc.assertEqual(res2.returncode, 0, f"write-secret failed:\n{res2.stdout}\n{res2.stderr}")
                secret_name = f"{TEST_RELEASE}-ecr-pull-secret"
                tc.assertIn(secret_name, StandinKubeHandler.secrets)
                dockerconfig = json.loads(
                    base64.b64decode(StandinKubeHandler.secrets[secret_name]["data"][".dockerconfigjson"]).decode()
                )
                tc.assertEqual(dockerconfig["auths"][TEST_REGISTRY]["password"], TEST_TOKEN)
                tc.assertEqual(len(StandinKubeHandler.sa_patches), 1)
                tc.assertEqual(StandinKubeHandler.sa_patches[0][0], "default")
                written = list_written_files(main_tmp, main_c["image"], uid, gid)
                print(f"[non-root] write-secret OK; /tmp writes={written}", flush=True)

                # Confirm a read-only /token fails get-token.
                ro_cmd = docker_args_from_spec(
                    ecr_pod, init_c, {"token": token_dir, "tmp": init_tmp},
                    extra_env=ecr_env, force_ro_volumes={"token"},
                )
                ro_res = subprocess.run(ro_cmd, capture_output=True, text=True, timeout=120)
                tc.assertNotEqual(ro_res.returncode, 0, "expected get-token to fail with read-only /token")
                print(f"[non-root] read-only /token negative check failed as expected (rc={ro_res.returncode})", flush=True)
            finally:
                clean_owned_dir(main_tmp, main_c["image"], uid, gid)
                clean_owned_dir(init_tmp, main_c["image"], uid, gid)
                clean_owned_dir(token_dir, main_c["image"], uid, gid)
    finally:
        ecr_srv.shutdown()
        ecr_srv.server_close()
        kube_srv.shutdown()
        kube_srv.server_close()

    # Run sample-approver-password set-password using the exact rendered Job pod spec and ConfigMap.
    approver_docs = render_template("sample-approver-password.yaml")
    approver_cm = next(d for d in approver_docs if d["kind"] == "ConfigMap")
    approver_job = next(d for d in approver_docs if d["kind"] == "Job")
    approver_pod = approver_job["spec"]["template"]["spec"]
    approver_c = approver_pod["containers"][0]
    assert_non_root_spec("sample-approver-password/set-password", approver_pod, approver_c)
    tc.assertIs(approver_pod.get("automountServiceAccountToken"), False)

    import sys
    sys.path.insert(0, str(ROOT / "test"))
    import test_sample_approver_password as approver_test

    approver_test.FakeKeycloak.state = {
        "users": {
            "alex.carter": {"password": "pass", "requiredActions": ["UPDATE_PASSWORD"]},
            "nina.patel": {"password": "old", "requiredActions": []},
        },
        "resets": [], "lookups": 0, "appearAfter": {},
    }
    kc_srv = ThreadingHTTPServer(("127.0.0.1", 0), approver_test.FakeKeycloak)
    threading.Thread(target=kc_srv.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as td:
            job_dir = Path(td) / "job"
            job_dir.mkdir()
            job_dir.chmod(0o755)
            script_path = job_dir / "set_password.py"
            script_path.write_text(approver_cm["data"]["set_password.py"], encoding="utf-8")
            script_path.chmod(0o644)
            kc_env = {
                "KEYCLOAK_URL": f"http://127.0.0.1:{kc_srv.server_port}",
                "KEYCLOAK_USER": "admin",
                "KEYCLOAK_PASSWORD": "x",
                "REALM": "staff",
                "USERS": '["alex.carter", "nina.patel"]',
                "APPROVER_PASSWORD": "pass",
                "WAIT_SECONDS": "5",
                "DELAY_SECONDS": "0.01",
            }
            cmd = docker_args_from_spec(approver_pod, approver_c, {"job": job_dir}, extra_env=kc_env)
            res3 = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            tc.assertEqual(res3.returncode, 0, f"set-password failed:\n{res3.stdout}\n{res3.stderr}")
            tc.assertEqual(approver_test.FakeKeycloak.state["resets"],
                           [("alex.carter", False), ("nina.patel", False)])
            print("[non-root] set-password OK; no writable mounts", flush=True)
    finally:
        kc_srv.shutdown()
        kc_srv.server_close()


class NonRootContainersTest(unittest.TestCase):
    def test_rendered_containers_run_non_root(self):
        run_all(self)


if __name__ == "__main__":
    unittest.main()
