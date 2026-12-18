"""Guard: every register that gets a functional ID has an ID type in the ID generator, locally and on a cluster.

After approval the platform's worker asks the ID generator for an ID of the type named after the register
(the register mnemonic in lower case: DA -> "da", Staff -> "staff"). The generator answers 404 "Unknown ID type"
for a type it is not configured with; the worker gives up after its retries and the record keeps its temporary
id (TEMP-...) for good. Nothing else reports it.

The types are configured twice: docker/local-dev/id-generator.yaml for the local stack, and
registry.idgenerator.idGenerator.appConfig.idTypes in the chart values (helm/openg2p-da-registry/values.yaml) for
Dev and Staging. The environment values of oan-helm do not set the types, so the chart's are the ones deployed.
"""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
META = ROOT / "da-extension/src/openg2p_registry_da_extension/meta_data"
CHART_VALUES = ROOT / "helm/openg2p-da-registry/values.yaml"
LOCAL_POOLS = ROOT / "docker/local-dev/id-generator.yaml"
ID_LENGTH = 10  # DA- and Staff IDs are the prefix and 10 digits (register_domain/id_generator)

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
