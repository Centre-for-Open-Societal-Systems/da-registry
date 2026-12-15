import json
import re
from pathlib import Path

LANGUAGE_SEED = (
    Path(__file__).resolve().parents[1]
    / "da-extension/src/openg2p_registry_da_extension"
    / "meta_data/registry-configurations/registry_languages.sql"
)
LANGUAGE_ROW = r"\('[0-9a-f-]{36}',\s*'([^']+)',"


def test_seeded_languages_supply_the_staff_ui_404_messages():
    sql = LANGUAGE_SEED.read_text(encoding="utf-8")
    languages = re.findall(LANGUAGE_ROW, sql, re.IGNORECASE)
    rows = re.findall(
        LANGUAGE_ROW + r"\s*'(?:[^']|'')*',\s*"
        r"(?:NULL|'(?:[^']|'')*'),\s*'?(?:true|false)'?,\s*"
        r"'(\{(?:[^']|'')*\})',\s*'(\{(?:[^']|'')*\})'\)",
        sql,
        re.IGNORECASE,
    )
    assert languages, "No language rows found in the seed"
    assert [language for language, _, _ in rows] == languages, "A seeded language was not parsed"
    for language, core, domain in rows:
        # The pinned staff UI merges the bundles at the top level.
        messages = json.loads(core.replace("''", "'")) | json.loads(domain.replace("''", "'"))
        common = messages.get("common", {})
        for key in ("error_404_title", "error_404_subtitle", "go_back"):
            assert common.get(key, "").strip(), f"{language}: missing common.{key}"
