"""Turn one row of a Staff import file (CSV / XLSX) into Staff register fields.

The platform's import worker hands every row over as {header: string}. This
enricher, named in incoming_model_semantic_patterns.raw_payload_enricher_class,
runs before the Jinja template (import_file_to_openg2p_staff.json.j2) and:

- maps the file's column headers to Staff field names, tolerating case, extra
  spaces, a trailing "*" and a few common spellings;
- turns labels into Master Data codes ("Bureau Head" -> BUREAU_HEAD), reading
  the lists the Staff form's dropdowns name, so a value added to a list is
  accepted without a code change;
- cleans what spreadsheets do to numbers (a lost leading 0 on a phone number,
  "4.0" for a month, "2024-01-05 00:00:00" for a date);
- resolves the Work location names against Master Data, down to the level the
  row's designation needs (the rule of the Staff form), and builds the chain
  the form's location box saves.

A row that cannot be used raises ValueError with a readable message; the
platform records it against that row and carries on with the rest of the file.
The format rules (Fayda ID, phone, email, date of birth) are checked afterwards
by the Staff domain service, the same as for the web form.

The Staff import stands on its own: it does not use the DA import's enricher
or its code lists. What it shares is not a rule of either register: the Master
Data API client, the reader of required fields, and the names of the geo codes.

The platform calls enrich() synchronously from the transformation worker, so it
must stay a plain def.
"""

import logging
import re
import threading
import time
from datetime import datetime
from typing import Any, Dict

from openg2p_registry_core.interfaces import G2PPayloadEnricherInterface
from sqlalchemy.orm import Session

from ...geo_codes import geo_codes
from ...register_domain import codelists
from ...register_domain.services.domain_validation_utils import joined_before_birth
from ...register_domain.services.required_fields import incomplete_reason, load_sections_sync
from . import master_data_api

_logger = logging.getLogger("g2p-payload-enricher-service")

STAFF_REGISTER_ID = "7a2d3e9f-5b8c-4d4f-8e3a-9c6b2f8d4a10"
SOURCE_CSV_IMPORT = "CSV_IMPORT"

# Accepted header spellings, after normalising (lower case, single spaces, no "*").
COLUMN_ALIASES = {
    "prefix": ("salutation", "title"),
    "first_name": ("name", "first name", "given name"),
    "middle_name": ("father name", "father's name", "fathers name"),
    "last_name": ("grandfather name", "grandfather's name", "grandfathers name", "grand father name"),
    "foundational_id": ("fayda id", "fayda id (fan)", "fayda fan", "fan", "fayda"),
    "gender": ("gender", "sex"),
    "marital_status": ("marital status",),
    "birth_month_ec": ("month of birth (ec)", "birth month (ec)", "month of birth", "birth month"),
    "birth_year_ec": ("year of birth (ec)", "birth year (ec)", "year of birth", "birth year"),
    "mobile_number": ("phone number", "phone", "mobile number", "mobile"),
    "telegram_number": ("telegram number", "telegram"),
    "alternate_number": ("alternate number", "alternate phone", "alternative number"),
    "email": ("email", "email address", "e-mail"),
    "department": ("department", "unit", "office"),
    "position": ("designation", "position"),
    "joined_date": ("joining date", "joined date", "date of joining"),
    "reports_to": ("reports to (staff id)", "reports to", "reported to", "reporting to"),
    "region": ("region",),
    "zone": ("zone",),
    "woreda": ("woreda",),
    "kebele": ("kebele",),
}
_HEADER_TO_FIELD = {alias: field for field, aliases in COLUMN_ALIASES.items() for alias in aliases}

# Needed to identify a staff member at all; the rest is what the Staff form requires.
IMPORT_REQUIRED = {"first_name": "Name", "middle_name": "Father Name", "foundational_id": "Fayda ID"}

GEO_LEVELS = ("region", "zone", "woreda", "kebele")
GEO_LABELS = {"region": "Region", "zone": "Zone", "woreda": "Woreda", "kebele": "Kebele"}
NO_LOCATION = "none"

CACHE_SECONDS = 300
MAX_CHOICES_SHOWN = 10

_lock = threading.Lock()
_values: dict[str, tuple[float, dict[str, str]]] = {}  # list -> (expires, {code: display})


# ----------------------------------------------------------------- cleaning --
def _normalise_header(header) -> str:
    return re.sub(r"\s+", " ", str(header or "").replace("*", " ").strip().lower())


def _clean(value) -> str:
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()


def _integer(value: str | None, label: str) -> int | None:
    if not value:
        return None
    text = value[:-2] if value.endswith(".0") else value
    if not text.isdigit():
        raise ValueError(f"{label}: '{value}' is not a whole number. Enter digits only.")
    return int(text)


def _digits(value: str | None) -> str | None:
    """Fayda ID: digits only. A spreadsheet number may come back as "1234.0"."""
    if not value:
        return None
    return re.sub(r"[\s-]", "", value[:-2] if value.endswith(".0") else value)


def _phone(value: str | None) -> str | None:
    if not value:
        return None
    text = re.sub(r"[\s()-]", "", value)
    if text.endswith(".0"):
        text = text[:-2]
    # A phone typed into a numeric spreadsheet cell loses its leading 0.
    return "0" + text if re.fullmatch(r"[1-9][0-9]{8}", text) else text


def _date(value: str | None, label: str) -> str | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"{label}: '{value}' is not a date. Use a date like 2024-01-05 or 05/01/2024.")


# --------------------------------------------------- the Staff form's lists --
def _walk(node: Any):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def form_lists(sections: list) -> dict[str, tuple[str, str]]:
    """{field: (Master Data list, label)} for every dropdown of the Staff form."""
    out: dict[str, tuple[str, str]] = {}
    for _name, schema, is_list in sections:
        if is_list:
            continue
        for widget in _walk(schema):
            path = widget.get("widget-data-path")
            source = widget.get("widget-data-source")
            attribute = ((source or {}).get("params") or {}).get("attribute_id") if isinstance(source, dict) else None
            if attribute and isinstance(path, str) and "." in path:
                out.setdefault(path.rsplit(".", 1)[-1], (attribute, str(widget.get("widget-label") or "")))
    return out


def list_values(attribute_id: str) -> dict[str, str]:
    """{code: display} of one Master Data list, read through its API and cached."""
    now = time.monotonic()
    with _lock:
        hit = _values.get(attribute_id)
        if hit and hit[0] > now:
            return hit[1]
    payload = master_data_api.post(
        "/attributes/get_attribute_values", {"attribute_id": attribute_id}, {"current_page": 1, "page_size": 1000}
    ) or {}
    rows = payload.get("attribute_values") if isinstance(payload, dict) else payload
    values = {
        str(row["value_id"]): str(row.get("value_display") or row.get("value_code") or row["value_id"])
        for row in rows or [] if row.get("value_id")
    }
    with _lock:
        _values[attribute_id] = (now + CACHE_SECONDS, values)
    return values


def invalidate() -> None:
    with _lock:
        _values.clear()


def _same(text: Any) -> str:
    return re.sub(r"[\s_]+", " ", str(text or "")).strip().lower()


def code_of(field: str, value: str | None, lists: dict[str, tuple[str, str]]) -> str | None:
    """The code of a value given as the code or as the label, whatever the
    case; None for a blank. A value that is a code exactly is that code, and a
    code the openg2p-data pack renamed (GENDER MALE -> Male, codelists.py) is
    read as the list has it. Anything else is refused, with what is allowed."""
    if not value:
        return None
    if field not in lists:
        return value
    attribute, label = lists[field]
    every = list_values(attribute)
    values = {code: every[code] for code in codelists.without_renamed(attribute, every)}
    listed = codelists.as_listed(attribute, str(value).strip(), values)
    if listed in values:
        return listed
    wanted = _same(value)
    for code, display in values.items():
        if wanted in (_same(code), _same(display)):
            return code
    shown = list(values.values())
    allowed = ", ".join(shown[:MAX_CHOICES_SHOWN]) + (f" and {len(shown) - MAX_CHOICES_SHOWN} more" if len(shown) > MAX_CHOICES_SHOWN else "")
    raise ValueError(f"{label or field}: '{value}' is not in the list. Use one of: {allowed}.")


# ------------------------------------------------------------ Work location --
def location_rule(sections: list) -> dict | None:
    """The Staff form's rule of how far down the Work location goes for a
    designation ("oan-location-depth" on its location box)."""
    for _name, schema, is_list in sections:
        if is_list:
            continue
        for widget in _walk(schema):
            rule = widget.get("oan-location-depth")
            if isinstance(rule, dict):
                return rule
    return None


def location_level(rule: dict | None, position: str | None) -> str:
    """The level the Work location ends at for a designation; "none" when it has none."""
    if not rule:
        return GEO_LEVELS[-1]
    level = (rule.get("levels") or {}).get(position or "") or rule.get("default") or GEO_LEVELS[-1]
    return str(level).strip().lower()


def _entry(node: dict) -> dict:
    level = node["level_mnemonic"]
    return {
        "level": level, "level_id": node["level_id"], "level_mnemonic": level,
        "level_value_id": node["level_value_id"], "level_value_mnemonic": node["level_value_mnemonic"],
    }


def resolve_location(names: Dict[str, str], levels: tuple) -> dict:
    """The chain of the named places down to the last of `levels`, with the
    levels above the Region (the country) in front, as the form's box saves it.
    Each name is looked for under the one before it, so a Kebele name used in
    two Woredas never matches the wrong one."""
    index = master_data_api.geo_index()
    chain, parent_id, trail = [], None, []
    for level in levels:
        wanted = str(names[level] or "").strip().lower()
        rows = [
            node for node in index.values()
            if (node["level_mnemonic"] or "").lower() == level
            and node["level_value_mnemonic"].strip().lower() == wanted
            and (parent_id is None or node["parent_level_value_id"] == parent_id)
        ]
        where = f" in {' / '.join(trail)}" if trail else ""
        if not rows:
            raise ValueError(f"{GEO_LABELS[level]} '{names[level]}' was not found{where}. Check the spelling against the location list.")
        if len(rows) > 1:
            raise ValueError(f"{GEO_LABELS[level]} '{names[level]}' matches more than one place{where}. Add the level above it to choose one.")
        chain.append(_entry(rows[0]))
        trail.append(rows[0]["level_value_mnemonic"])
        parent_id = rows[0]["level_value_id"]
    above, current, seen = [], (index.get(chain[0]["level_value_id"]) or {}).get("parent_level_value_id"), set()
    while current and current not in seen and current in index:
        seen.add(current)
        above.append(_entry(index[current]))
        current = index[current]["parent_level_value_id"]
    above.reverse()
    return {"hierarchy": above + chain, "lowest_level_value_id": parent_id}


def work_location(row: Dict, level: str) -> dict | None:
    """The row's Work location for a designation of that level: none when the
    designation has none (whatever the row fills in), else the places from the
    Region down to the level. A column below the level is not read."""
    if level == NO_LOCATION:
        return None
    levels = GEO_LEVELS[: GEO_LEVELS.index(level) + 1] if level in GEO_LEVELS else GEO_LEVELS
    missing = [GEO_LABELS[name] for name in levels if not row.get(name)]
    if missing:
        raise ValueError("Missing: " + ", ".join(missing))
    return resolve_location({name: row[name] for name in levels}, levels)


# ------------------------------------------------------------------- record --
def build_record(row: Dict, geo: dict | None, lists: dict[str, tuple[str, str]]) -> Dict:
    """A row whose keys are Staff field names and whose values are cleaned
    strings -> the record the intake template expects."""
    out = {
        "prefix": code_of("prefix", row.get("prefix"), lists),
        "first_name": row.get("first_name"),
        "middle_name": row.get("middle_name"),
        "last_name": row.get("last_name") or None,
        "foundational_id": _digits(row.get("foundational_id")),
        "gender": code_of("gender", row.get("gender"), lists),
        "marital_status": code_of("marital_status", row.get("marital_status"), lists),
        "birth_month_ec": _integer(row.get("birth_month_ec"), "Month of Birth (EC)"),
        "birth_year_ec": _integer(row.get("birth_year_ec"), "Year of Birth (EC)"),
        "mobile_number": _phone(row.get("mobile_number")),
        "telegram_number": _phone(row.get("telegram_number")),
        "alternate_number": _phone(row.get("alternate_number")),
        "email": (row.get("email") or "").lower() or None,
        "department": code_of("department", row.get("department"), lists),
        "position": code_of("position", row.get("position"), lists),
        "joined_date": _date(row.get("joined_date"), "Joining Date"),
        # Staff ID of the person this one reports to.
        "reports_to": str(row.get("reports_to") or "").strip() or None,
        "source": SOURCE_CSV_IMPORT,
    }
    names = {entry["level_mnemonic"]: entry["level_value_mnemonic"] for entry in (geo or {}).get("hierarchy", [])}
    out.update({
        "geo_lowest_level_value_id": geo["lowest_level_value_id"] if geo else None,
        "geo_code_hierarchy_json": geo,
        "region_name": names.get("region"),
        "zone_name": names.get("zone"),
        "woreda_name": names.get("woreda"),
        "kebele_name": names.get("kebele"),
        **geo_codes(geo),
    })
    return out


class StaffImportFileEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        row = {}
        for header, value in (data or {}).items():
            field = _HEADER_TO_FIELD.get(_normalise_header(header))
            if field:
                row[field] = _clean(value)

        missing = [label for field, label in IMPORT_REQUIRED.items() if not row.get(field)]
        if missing:
            raise ValueError("Missing: " + ", ".join(missing))

        sections = load_sections_sync(session, STAFF_REGISTER_ID)
        lists = form_lists(sections)
        position = code_of("position", row.get("position"), lists)
        geo = work_location(row, location_level(location_rule(sections), position))
        record = build_record(row, geo, lists)
        # What the Staff form requires (widget-required, with its conditions),
        # checked on the whole record, and a joining date after the birth; the
        # reason is recorded against the row.
        reason = incomplete_reason(record, sections) or joined_before_birth(record)
        if reason:
            raise ValueError(reason)
        # No personal data here: the worker logs the ingest ID around this call.
        _logger.info("Staff import row enriched: department %s", record["department"])
        return record
