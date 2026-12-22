"""Guard: every register that gets a functional ID has an ID type in the ID generator, locally and on a cluster.

After approval the platform's worker asks the ID generator for an ID of the type named after the register
(the register mnemonic in lower case: DA -> "da", Staff -> "staff"). The generator answers 404 "Unknown ID type"
for a type it is not configured with; the worker gives up after its retries and the record keeps its temporary
id (TEMP-...) for good. Nothing else reports it.

The types are configured twice: docker/local-dev/id-generator.yaml for the local stack, and
registry.idgenerator.idGenerator.appConfig.idTypes in the chart values (helm/openg2p-da-registry/values.yaml) for
Dev and Staging. The environment values of oan-helm do not set the types, so the chart's are the ones deployed.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
META = ROOT / "da-extension/src/openg2p_registry_da_extension/meta_data"
CHART_VALUES = ROOT / "helm/openg2p-da-registry/values.yaml"
LOCAL_POOLS = ROOT / "docker/local-dev/id-generator.yaml"
ID_LENGTH = 10  # DA- and Staff IDs are the prefix and 10 digits (register_domain/id_generator)
CHART = CHART_VALUES.parent
HELM = os.environ.get("HELM", "helm")
ANNOTATION = "checksum/id-types"
DEPLOYMENT = "charts/registry/charts/idgenerator/templates/id-generator/deployment.yaml"

VALUE = r"'(?:[^']|'')*'|NULL|-?\d+(?:\.\d+)?"


def registers():
    """(mnemonic, functional_id_generation_required) of every register definition in meta_data."""
    found = []
    for path in sorted(META.rglob("*.sql")):
        sql = re.sub(r"--[^\n]*", "", path.read_text(encoding="utf-8"))
        for columns, values in re.findall(
            r'INSERT\s+INTO\s+"public"\."g2p_register_definitions"\s*\(([^)]*)\)\s*VALUES\s*\((.*?)\)\s*ON\s+CONFLICT',
            sql, re.S):
            names = [c.strip().strip('"') for c in columns.split(",")]
            row = dict(zip(names, (v.strip("'") for v in re.findall(VALUE, values))))
            found.append((row["register_mnemonic"], row["functional_id_generation_required"].upper() == "TRUE"))
    return found


def needs_an_id():
    return {mnemonic.lower() for mnemonic, required in registers() if required}


def test_the_registers_that_get_an_id_are_da_and_staff():
    # Keeps the guard honest: if the SQL stops parsing, the checks below must not pass on an empty set.
    assert needs_an_id() == {"da", "staff"}
    assert {"qualification", "dependent"} <= {m.lower() for m, _ in registers()}


def test_the_chart_configures_an_id_type_for_each_register():
    values = yaml.safe_load(CHART_VALUES.read_text(encoding="utf-8"))
    types = values["registry"]["idgenerator"]["idGenerator"]["appConfig"]["idTypes"]
    missing = sorted(needs_an_id() - set(types))
    assert not missing, (
        f"helm/openg2p-da-registry/values.yaml: no ID type for {missing}; records of that register keep a TEMP id "
        "on Dev and Staging")
    for name in needs_an_id():
        assert types[name] == {"idLength": ID_LENGTH}, name


def test_the_local_stack_configures_an_id_type_for_each_register():
    types = yaml.safe_load(LOCAL_POOLS.read_text(encoding="utf-8"))["id_generator"]["id_types"]
    missing = sorted(needs_an_id() - set(types))
    assert not missing, f"docker/local-dev/id-generator.yaml: no ID type for {missing}"
    for name in needs_an_id():
        assert types[name] == {"id_length": ID_LENGTH}, name


# A change of the ID types must restart the ID generator. It reads its config once, at startup (get_settings is
# lru_cached and the pools are created then), its chart (openg2p-id-generator 1.1.2) mounts the config with subPath and
# puts no checksum of it on the pod, and the deploy changes no image of it: after #129 the ConfigMap had "staff" and the
# running pod still did not. A pod annotation that follows the types makes Helm roll the pod when they change.


def test_a_change_of_the_id_types_restarts_the_id_generator():
    values = yaml.safe_load(CHART_VALUES.read_text(encoding="utf-8"))["registry"]["idgenerator"]["idGenerator"]
    # The platform chart renders podAnnotations with its root context, where the types are under idGenerator;
    # ".Values.appConfig.idTypes" fails there with a nil pointer and the whole release fails to render.
    assert (values.get("podAnnotations") or {}).get(ANNOTATION) == (
        "{{ toJson .Values.idGenerator.appConfig.idTypes | sha256sum }}")


def checksum(*flags):
    out = subprocess.run([HELM, "template", "r", str(CHART), "--set", "registry.idgenerator.enabled=true",
                          "--show-only", DEPLOYMENT, *flags], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    found = re.search(r"%s: '([0-9a-f]{64})'" % re.escape(ANNOTATION), out.stdout)
    assert found, "the ID generator pod has no %s annotation" % ANNOTATION
    return found.group(1)


@pytest.mark.skipif(not shutil.which(HELM), reason="helm not installed")
@pytest.mark.skipif(not (CHART / "charts").is_dir(), reason="chart dependencies not built (helm dependency build)")
def test_the_rendered_checksum_follows_the_id_types():
    both = checksum()
    assert checksum() == both  # a deploy that changes nothing restarts nothing
    assert checksum("--set", "registry.idgenerator.idGenerator.appConfig.idTypes.staff=null") != both
    assert checksum("--set", "registry.idgenerator.idGenerator.appConfig.idTypes.staff.idLength=11") != both
