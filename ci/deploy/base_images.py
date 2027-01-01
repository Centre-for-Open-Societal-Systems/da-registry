#!/usr/bin/env python3
"""Resolve and update the exact Docker Hub index digests for openg2p base images.

Standard library only. Shared by ci/deploy/bump_pin.py and scripts/bump-rp-version.sh so
RP_VERSION and its @sha256 digests always move together or fail before writing any file.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_FILE = "docker/base-images.json"
ACCEPT = ", ".join([
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
])
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def _http_get(url, headers=None):
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=30) as response:
        return dict((k.lower(), v) for k, v in response.headers.items()), response.read()


def resolve_digest(image, version, get=_http_get):
    """Return the multi-platform index digest (containing linux/amd64) for docker.io/<image>:<version>."""
    token_url = f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{image}:pull"
    _, token_body = get(token_url, {"Accept": "application/json"})
    token = json.loads(token_body)["token"]
    manifest_url = f"https://registry-1.docker.io/v2/{image}/manifests/{version}"
    headers, raw = get(manifest_url, {"Authorization": f"Bearer {token}", "Accept": ACCEPT})
    digest = headers.get("docker-content-digest", "")
    calculated = "sha256:" + hashlib.sha256(raw).hexdigest()
    if not DIGEST_RE.fullmatch(digest):
        raise ValueError(f"missing or invalid Docker-Content-Digest for {image}:{version}")
    if digest != calculated:
        raise ValueError(f"manifest digest mismatch for {image}:{version}: header={digest} calculated={calculated}")
    manifest = json.loads(raw)
    entries = manifest.get("manifests")
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"{image}:{version} is not a multi-platform index")
    has_amd64 = any(
        (entry.get("platform") or {}).get("os") == "linux"
        and (entry.get("platform") or {}).get("architecture") == "amd64"
        for entry in entries
    )
    if not has_amd64:
        raise ValueError(f"{image}:{version} index does not contain linux/amd64")
    return digest


def resolve_digests(version, images, get=_http_get):
    """Resolve every image before anything is written; raises ValueError/OSError on the first failure."""
    resolved = {}
    for image in sorted(images):
        resolved[image] = resolve_digest(image, version, get=get)
    return resolved


def load_manifest(root=None):
    root = Path(root) if root else ROOT
    return json.loads((root / MANIFEST_FILE).read_text(encoding="utf-8"))


def write_platform_pins(root, version, digests):
    """Write version and digests to docker/base-images.json, Dockerfiles, and ci/pipelines/dev.groovy."""
    root = Path(root)
    changed = []
    manifest_path = root / MANIFEST_FILE
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected = set(manifest["images"])
    if set(digests) != expected:
        raise ValueError(f"digest keys do not match {MANIFEST_FILE}: {sorted(digests)} != {sorted(expected)}")
    for image, digest in digests.items():
        if not DIGEST_RE.fullmatch(digest):
            raise ValueError(f"invalid digest for {image}: {digest}")

    def rewrite(path, pattern, replacement):
        text = path.read_text(encoding="utf-8")
        updated, count = re.subn(pattern, replacement, text)
        if count and updated != text:
            path.write_text(updated, encoding="utf-8")
            rel = path.relative_to(root).as_posix()
            if rel not in changed:
                changed.append(rel)

    new_manifest_text = json.dumps({"platformVersion": version, "images": dict(sorted(digests.items()))}, indent=2) + "\n"
    if manifest_path.read_text(encoding="utf-8") != new_manifest_text:
        manifest_path.write_text(new_manifest_text, encoding="utf-8")
        changed.append(MANIFEST_FILE)

    dev_groovy = root / "ci/pipelines/dev.groovy"
    if dev_groovy.is_file():
        rewrite(dev_groovy, r'(RP_VERSION\s*=\s*")[^"]+(")', lambda m: m.group(1) + version + m.group(2))
        for image, digest in digests.items():
            rewrite(dev_groovy, re.escape(image) + r":\$\{RP_VERSION\}(?:@sha256:[0-9a-f]{64})?",
                    f"{image}:${{RP_VERSION}}@{digest}")

    dockerfiles = sorted((root / "docker").glob("*/Dockerfile")) + sorted((root / "docker").glob("*/*/Dockerfile"))
    for dockerfile in dockerfiles:
        rewrite(dockerfile, r"ARG RP_VERSION=\S+", "ARG RP_VERSION=" + version)
        for image, digest in digests.items():
            rewrite(dockerfile, r"(?m)^(FROM\s+" + re.escape(image) + r":\$\{RP_VERSION\})(?:@sha256:[0-9a-f]{64})?",
                    lambda m, d=digest: m.group(1) + "@" + d)

    return changed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="target platform version (e.g. 1.2.2-rc.625)")
    parser.add_argument("--root", default=str(ROOT), help="repository root")
    parser.add_argument("--write", action="store_true", help="write docker/base-images.json, Dockerfiles, and dev.groovy")
    args = parser.parse_args(argv)
    root = Path(args.root)
    manifest = load_manifest(root)
    digests = resolve_digests(args.version, manifest["images"].keys())
    if not args.write:
        for image, digest in digests.items():
            print(f"{image}:{args.version}@{digest}")
        return 0
    for path in write_platform_pins(root, args.version, digests):
        print("updated " + path)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError) as error:
        raise SystemExit("FAIL: " + str(error))
