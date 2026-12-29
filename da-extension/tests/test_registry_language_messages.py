import json
import re
from pathlib import Path

LANGUAGE_SEED = (
    Path(__file__).resolve().parents[2]
    / "da-extension/src/openg2p_registry_da_extension"
    / "meta_data/registry-configurations/registry_languages.sql"
)
LANGUAGE_ROW = r"\('[0-9a-f-]{36}',\s*'([^']+)',"

# Common group from platform 1.3.2 plus keys used by the widgets.
SHARED_COMMON_KEYS = [
    "actions", "addItem", "addRow", "allSelected", "cancel", "change",
    "chooseFile", "chooseFiles", "clear", "clearAll", "clickToAdd", "clickToAddRow",
    "close", "dateMustBeInFuture", "dateMustBeInPast", "dateMustBeOnOrAfter",
    "dateMustBeOnOrBefore", "day", "deselectAll", "edit", "editDetails", "gregorian",
    "gregorianValue", "item", "loading", "loadingOptions", "maxFileSize", "month",
    "moreSelected", "next", "nextLabel", "new", "noData", "noItems", "noOptionsFound",
    "noResults", "ofPages", "ok", "old", "openCalendar", "page", "pageNumber",
    "previous", "previousLabel", "record", "records", "remove", "removeItem", "required",
    "save", "search", "searchHint", "searchPlaceholder", "sectionModified", "sectionSaved",
    "select", "selectAction", "selectAll", "selectTitle", "selectedCount", "supportedDocuments",
    "moreFiles", "uploadFile", "upload", "view", "viewLink", "delete", "year",
]


def test_seeded_languages_supply_the_shared_common_messages():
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
        for key in SHARED_COMMON_KEYS:
            assert common.get(key, "").strip(), f"{language}: missing common.{key}"
        for key in ("error_404_title", "error_404_subtitle", "go_back"):
            assert common.get(key, "").strip(), f"{language}: missing common.{key}"
