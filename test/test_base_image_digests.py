"""Guard: docker/base-images.json matches RP_VERSION and every openg2p base digest offline.

Docker ignores the tag whenever a digest is attached, so raising RP_VERSION without updating the
digests would stay green and quietly keep the old platform. This test reads no network; update the
version and digests together with scripts/bump-rp-version.sh <version> or ci/deploy/bump_pin.py --write.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REMEDIATION = (
    "Run scripts/bump-rp-version.sh <version> (or ci/deploy/bump_pin.py --write) "
    "so docker/base-images.json and every @sha256 digest move together with RP_VERSION."
)


def test_base_image_digests_match_rp_version():
    manifest = json.loads((ROOT / "docker/base-images.json").read_text(encoding="utf-8"))
    version = manifest["platformVersion"]
    images = manifest["images"]

    pin = json.loads((ROOT / "ci/deploy/oan-chart.json").read_text(encoding="utf-8"))["registry"]["platformVersion"]
    assert version == pin, (
        f"docker/base-images.json platformVersion ({version}) != ci/deploy/oan-chart.json ({pin}). {REMEDIATION}"
    )

    mismatches = []
    seen = set()
    ref_re = re.compile(r"(openg2p/openg2p-registry-[a-z-]+):(\$\{RP_VERSION\}|[^\s@'\"`]+)(?:@(sha256:[0-9a-f]{64}))?")
    files = sorted((ROOT / "docker").glob("**/Dockerfile")) + [ROOT / "ci/pipelines/dev.groovy"]

    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        for rp in re.findall(r"(?m)^ARG RP_VERSION=(\S+)$", text):
            if rp != version:
                mismatches.append(f"{rel}: ARG RP_VERSION={rp} (base-images.json has {version})")
        for rp in re.findall(r"""RP_VERSION\s*=\s*["']([^"']+)["']""", text):
            if rp != version:
                mismatches.append(f"{rel}: RP_VERSION={rp} (base-images.json has {version})")
        for image, tag, digest in ref_re.findall(text):
            if image not in images:
                mismatches.append(f"{rel}: {image} is missing from docker/base-images.json")
                continue
            seen.add(image)
            if not digest:
                mismatches.append(f"{rel}: {image}:{tag} has no @sha256 digest")
            elif digest != images[image]:
                mismatches.append(f"{rel}: {image} digest {digest} != docker/base-images.json ({images[image]})")

    missing = sorted(set(images) - seen)
    assert not missing, f"docker/base-images.json lists unused images {missing}. {REMEDIATION}"
    assert not mismatches, "Base image version/digest mismatch:\n  - " + "\n  - ".join(mismatches) + "\n" + REMEDIATION
