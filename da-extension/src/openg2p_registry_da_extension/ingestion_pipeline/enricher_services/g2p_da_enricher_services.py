"""Turn one row of a DA import file (CSV / XLSX) into DA register fields.

The platform's import worker hands every row over as {header: string}. This
enricher, named in incoming_model_semantic_patterns.raw_payload_enricher_class,
runs before the Jinja template (import_file_to_openg2p_da.json.j2) and:

- maps the file's column headers to DA field names, tolerating case, extra
  spaces, a trailing "*" and a few common spellings;
- turns labels into Master Data codes ("Diploma" -> DIPLOMA), reading the lists the
  form's dropdowns use (code_lists.py), so a value added in openg2p-data is accepted;
- cleans what spreadsheets do to numbers (a lost leading 0 on a phone number,
  "4.0" for a month, "2024-01-05 00:00:00" for a date);
- resolves Region / Zone / Woreda / Kebele names to the Master Data kebele (through
  the Master Data API) and builds the same geo hierarchy the intake form's geo
  widget saves.

A row that cannot be used raises ValueError with a readable message; the
platform records it against that row and carries on with the rest of the file.
Format rules (Fayda ID, phone, email, age) are checked afterwards by the DA
domain service, the same as for the web intake form.

The platform calls enrich() synchronously from the transformation worker, so it
must stay a plain def.
"""

import logging
import re
from datetime import datetime
from typing import Dict

from openg2p_registry_core.interfaces import G2PPayloadEnricherInterface
from sqlalchemy.orm import Session

from ...geo_codes import geo_codes
from ...register_domain.services.domain_validation_utils import joined_before_birth
from ...register_domain.services.required_fields import incomplete_reason, load_sections_sync
from ...register_domain.services.position_rights import import_problem
from ...register_domain.services import location_depth
from . import code_lists, master_data_api

_logger = logging.getLogger("g2p-payload-enricher-service")

SOURCE_CSV_IMPORT = "CSV_IMPORT"

# Accepted header spellings, after normalising (lower case, single spaces, no "*").
COLUMN_ALIASES = {
    "prefix": ("salutation", "title"),
    "first_name": ("name", "first name", "given name"),
    "middle_name": ("father name", "father's name", "fathers name"),
    "last_name": ("grandfather name", "grandfather's name", "grandfathers name", "grand father name"),
    "foundational_id": ("fayda id", "fayda id (fan)", "fayda fan", "fan", "fayda id (fin)", "fayda fin", "fin", "fayda"),
    "gender": ("gender", "sex"),
    "marital_status": ("marital status",),
    "birth_month_ec": ("month of birth (ec)", "birth month (ec)", "month of birth", "birth month"),
    "birth_year_ec": ("year of birth (ec)", "birth year (ec)", "year of birth", "birth year"),
    "mobile_number": ("phone number", "phone", "mobile number", "mobile"),
    "telegram_number": ("telegram number", "telegram"),
    "alternate_number": ("alternate number", "alternate phone", "alternative number"),
    "email": ("email", "email address", "e-mail"),
    "education_level": ("education level", "education"),
    "specialisation": ("specialisation", "specialization"),
    "position": ("position", "designation"),
    "joined_date": ("joining date", "joined date", "date of joining"),
    "passout_year": ("passout year (ec)", "passout year", "pass out year", "year of passing", "graduation year"),
    "reports_to": ("reports to (da id)", "reports to", "reported to", "reporting to"),
    "region": ("region",),
    "zone": ("zone",),
    "woreda": ("woreda",),
    "kebele": ("kebele",),
}
_HEADER_TO_FIELD = {alias: field for field, aliases in COLUMN_ALIASES.items() for alias in aliases}

# Coded fields (salutation, gender, marital status, qualification, specialisation,
# position) are resolved against Master Data; see code_lists.py.
# Needed to place and identify a DA at all. Other blanks are left to the
# approver; format checks still apply to whatever is filled in.
IMPORT_REQUIRED = {
    "first_name": "Name", "middle_name": "Father Name", "foundational_id": "Fayda ID",
}
# The location columns go together, down to the level the row's position
# needs (location_depth.py): Region to Kebele for a development agent, Region
# to Woreda for a supervisor, Region and Zone for an executive officer. A column below that level
# is left out, and so is the whole location of a position that has none (an
# administrator, a communication officer): such a row is not refused for it.
GEO_LABELS = {"region": "Region", "zone": "Zone", "woreda": "Woreda", "kebele": "Kebele"}

GEO_LEVELS = ("region", "zone", "woreda", "kebele")


def _normalise_header(header) -> str:
    text = str(header or "").replace("*", " ").strip().lower()
    return re.sub(r"\s+", " ", text)


def _clean(value) -> str:
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()


def _integer(value: str, label: str) -> int | None:
    if not value:
        return None
    text = value[:-2] if value.endswith(".0") else value
    if not text.isdigit():
        raise ValueError(f"{label}: '{value}' is not a whole number. Enter digits only.")
    return int(text)


def _digits(value: str) -> str | None:
    """Fayda ID: digits only. A spreadsheet number may come back as "1234.0"."""
    if not value:
        return None
    text = value[:-2] if value.endswith(".0") else value
    return re.sub(r"[\s-]", "", text)


def _phone(value: str) -> str | None:
    if not value:
        return None
    text = re.sub(r"[\s()-]", "", value)
    if text.endswith(".0"):
        text = text[:-2]
    # A phone typed into a numeric spreadsheet cell loses its leading 0.
    if re.fullmatch(r"[1-9][0-9]{8}", text):
        text = "0" + text
    return text


def _date(value: str, label: str) -> str | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"{label}: '{value}' is not a date. Use a date like 2024-01-05 or 05/01/2024.")


class _MasterDataGeo:
    """Resolves a file's or message's location against Master Data, through its
    API (master_data_api.geo_index: every unit of every level, cached): the
    platform's geo service looks units up by id, and a file names them."""

    @classmethod
    def _ancestors(cls, index: dict, value_id: str) -> list:
        """Entries above a unit, root first (Ethiopia above a region).

        The intake form's geo widget saves the chain from the root level down
        and shows a stored location only when it starts at the root, so an
        imported record carries the same chain; without the country entry the
        location section looks empty."""
        above, current, seen = [], (index.get(value_id) or {}).get("parent_level_value_id"), {value_id}
        while current and current not in seen and current in index:
            seen.add(current)
            above.append(cls._entry(index[current]))
            current = index[current]["parent_level_value_id"]
        above.reverse()
        return above

    @staticmethod
    def _entry(node: dict) -> dict:
        level = node["level_mnemonic"]
        return {
            "level": level, "level_id": node["level_id"], "level_mnemonic": level,
            "level_value_id": node["level_value_id"], "level_value_mnemonic": node["level_value_mnemonic"],
        }

    _name_index: tuple[int, dict] | None = None

    @classmethod
    def _by_name(cls, index: dict) -> dict:
        """{(level, lower-case name): [nodes]}, rebuilt when the geo index is."""
        if cls._name_index is None or cls._name_index[0] != id(index):
            by_name: dict = {}
            for node in index.values():
                key = ((node["level_mnemonic"] or "").lower(), node["level_value_mnemonic"].strip().lower())
                by_name.setdefault(key, []).append(node)
            cls._name_index = (id(index), by_name)
        return cls._name_index[1]

    @classmethod
    def resolve(cls, names: Dict[str, str], levels: tuple = GEO_LEVELS) -> dict:
        """names: {"region": .., "zone": .., "woreda": .., "kebele": ..}, read
        down to the last of `levels`. Walks the chain so a kebele name repeated
        in another woreda never matches the wrong one."""
        index = master_data_api.geo_index()
        by_name = cls._by_name(index)
        hierarchy, parent_id, trail = [], None, []
        for level in levels:
            name = str(names[level] or "").strip().lower()
            rows = [n for n in by_name.get((level, name), []) if parent_id is None or n["parent_level_value_id"] == parent_id]
            where = f" in {' / '.join(trail)}" if trail else ""
            if not rows:
                raise ValueError(f"{level.title()} '{names[level]}' was not found{where}. Check the spelling against the location list.")
            if len(rows) > 1:
                raise ValueError(f"{level.title()} '{names[level]}' matches more than one place{where}. Add the level above it to choose one.")
            hierarchy.append(cls._entry(rows[0]))
            trail.append(rows[0]["level_value_mnemonic"])
            parent_id = rows[0]["level_value_id"]
        hierarchy = cls._ancestors(index, hierarchy[0]["level_value_id"]) + hierarchy
        return {"hierarchy": hierarchy, "lowest_level_value_id": parent_id}

    @classmethod
    def resolve_by_id(cls, kebele_id: str) -> dict:
        """Hierarchy for a Master Data kebele id (e.g. kebele-ET010101101001),
        walking up its parents to the root."""
        index = master_data_api.geo_index()
        chain, current, seen = [], kebele_id, set()
        while current and current not in seen:
            seen.add(current)
            node = index.get(current)
            if node is None:
                if not chain:
                    raise ValueError(f"Location '{kebele_id}' not found in Master Data. Check the Kebele ID.")
                break
            chain.append(cls._entry(node))
            current = node["parent_level_value_id"]
        if (chain[0]["level_mnemonic"] or "").lower() != "kebele":
            raise ValueError(f"Location '{kebele_id}' is a {chain[0]['level_mnemonic']}, not a kebele. Give the ID of a kebele.")
        # Keep the whole chain up to the root (Ethiopia): the form's geo widget
        # reads the stored hierarchy from its root level down.
        chain.reverse()
        return {"hierarchy": chain, "lowest_level_value_id": kebele_id}


def _geo_from_names(row: Dict, levels: tuple = GEO_LEVELS) -> dict | None:
    """The location chain of a row's names down to the last of `levels`; None
    when it names none of them. Some but not all of them is a mistake in the
    row. A name below the last level is not read."""
    given = [level for level in levels if row.get(level)]
    if not given:
        return None
    missing = [GEO_LABELS[level] for level in levels if not row.get(level)]
    if missing:
        raise ValueError("Missing: " + ", ".join(missing))
    return _MasterDataGeo.resolve({level: row[level] for level in levels}, levels)


def _location_depth(row: Dict, session: Session) -> str | None:
    """The level the row's location ends at for its position ("none": no
    Work location), from the register metadata (location_depth.py); None when
    the metadata has no such rule (all four levels, required as the metadata
    says)."""
    rule = location_depth.find_rule(load_sections_sync(session))
    if not rule:
        return None
    position = code_lists.resolve_code("position", row.get("position"), session)
    return location_depth.depth_for(rule, {location_depth.position_field(rule): position})


def _geo_for_position(row: Dict, session: Session, kebele_id: str = "") -> dict | None:
    """The row's location as its position needs it: none for a position that
    has no Work location (whatever the row fills in), the chain down to the
    position's level otherwise. A Kebele id (DA Services) is resolved and cut
    back to that level."""
    depth = _location_depth(row, session)
    if depth == location_depth.NONE:
        return None
    if kebele_id:
        geo = _MasterDataGeo.resolve_by_id(kebele_id)
        fitted = location_depth.cut(geo, depth) if depth else None
        return fitted if fitted is not None else geo
    return _geo_from_names(row, location_depth.levels_down_to(depth) if depth else GEO_LEVELS)


def _missing_location(row: Dict, session: Session) -> list[str]:
    """The location columns a row must fill in for its position, when it fills
    in none of them; [] when it fills some (_geo_from_names names the rest) or
    its position has no Work location."""
    depth = _location_depth(row, session)
    if depth is None or depth == location_depth.NONE:
        return []
    levels = location_depth.levels_down_to(depth)
    if any(row.get(level) for level in levels):
        return []
    return [GEO_LABELS[level] for level in levels]


def _build_da_record(row: Dict, source: str, geo: dict | None, session: Session) -> Dict:
    """Canonical DA fields (row keys are DA field names, values strings) ->
    the record the intake template expects. Shared by every ingestion path."""
    out = {
        "prefix": code_lists.resolve_code("prefix", row.get("prefix"), session),
        "first_name": row.get("first_name"),
        "middle_name": row.get("middle_name"),
        "last_name": row.get("last_name") or None,
        "foundational_id": _digits(row.get("foundational_id")),
        "gender": code_lists.resolve_code("gender", row.get("gender"), session),
        "marital_status": code_lists.resolve_code("marital_status", row.get("marital_status"), session),
        "birth_month_ec": _integer(row.get("birth_month_ec"), "Month of Birth (EC)"),
        "birth_year_ec": _integer(row.get("birth_year_ec"), "Year of Birth (EC)"),
        "mobile_number": _phone(row.get("mobile_number")),
        "telegram_number": _phone(row.get("telegram_number")),
        "alternate_number": _phone(row.get("alternate_number")),
        "email": (row.get("email") or "").lower() or None,
        "education_level": code_lists.resolve_code("education_level", row.get("education_level"), session),
        "specialisation": code_lists.resolve_code("specialisation", row.get("specialisation"), session),
        "position": code_lists.resolve_code("position", row.get("position"), session),
        "joined_date": _date(row.get("joined_date"), "Joining Date"),
        "passout_year": _integer(row.get("passout_year"), "Passout Year"),
        # DA-ID of the person this one reports to; optional in a file and a push.
        "reports_to": str(row.get("reports_to") or "").strip() or None,
        "source": source,
        "upstream_reference": row.get("upstream_reference") or None,
        "upstream_approved_by": row.get("upstream_approved_by") or None,
    }
    if geo is None:
        # No Work location (allowed for an administrator; see _require_complete).
        out.update({key: None for key in (
            "geo_lowest_level_value_id", "geo_code_hierarchy_json",
            "region_name", "zone_name", "woreda_name", "kebele_name")})
        out.update(geo_codes(None))
        return out
    names = {entry["level_mnemonic"]: entry["level_value_mnemonic"] for entry in geo["hierarchy"]}
    out.update({
        "geo_lowest_level_value_id": geo["lowest_level_value_id"],
        "geo_code_hierarchy_json": geo,
        "region_name": names.get("region"),
        "zone_name": names.get("zone"),
        "woreda_name": names.get("woreda"),
        "kebele_name": names.get("kebele"),
        **geo_codes(geo),
    })
    return out


def _require_complete(record: Dict, session: Session) -> None:
    """Refuse a record that leaves a required, visible field of the register
    metadata empty (widget-required, the same rule the web form submits under).
    Also refuse a joining date that is not after the birth. The ValueError
    carries the readable reason; the platform records it against the row, and
    the DA Services exceptions list shows a missing field as a missing
    mandatory field and the joining date as an invalid field."""
    sections = load_sections_sync(session)
    # A position only an administrator can give is not taken from a file or
    # from DA Services (position_rights.py).
    reason = incomplete_reason(record, sections) or import_problem(record, sections) or joined_before_birth(record)
    if reason:
        raise ValueError(reason)


class DAImportFileEnricherService(G2PPayloadEnricherInterface):
    def enrich(self, data: Dict, session: Session) -> Dict:
        row = {}
        for header, value in (data or {}).items():
            field = _HEADER_TO_FIELD.get(_normalise_header(header))
            if field:
                row[field] = _clean(value)

        missing = [label for field, label in IMPORT_REQUIRED.items() if not row.get(field)]
        if missing:
            raise ValueError("Missing: " + ", ".join(missing))

        missing = _missing_location(row, session)
        if missing:
            raise ValueError("Missing: " + ", ".join(missing))
        geo = _geo_for_position(row, session)
        out = _build_da_record(row, SOURCE_CSV_IMPORT, geo, session)
        _require_complete(out, session)
        # No personal data here: the worker logs the ingest ID around this call.
        _logger.info("DA import row enriched: kebele %s", out["kebele_name"])
        return out


# DA Services (Frappe) -> registry. Field names of `message.da` in the partner
# ingestion request; docs/da-services-api-contract.md is the reference for
# DA Services.
DA_SERVICES_FIELDS = {
    "salutation": "prefix", "first_name": "first_name", "father_name": "middle_name",
    "grandfather_name": "last_name", "fayda_id": "foundational_id", "gender": "gender",
    "marital_status": "marital_status", "birth_month_ec": "birth_month_ec",
    "birth_year_ec": "birth_year_ec", "phone_number": "mobile_number",
    "telegram_number": "telegram_number", "alternate_number": "alternate_number", "email": "email",
    "education_level": "education_level", "specialisation": "specialisation", "position": "position",
    "joining_date": "joined_date", "passout_year": "passout_year", "reports_to": "reports_to", "region": "region", "zone": "zone", "woreda": "woreda", "kebele": "kebele",
}
DA_SERVICES_SOURCES = {"WEB_INTAKE", "CSV_IMPORT"}
DA_SERVICES_REQUIRED = {"first_name": "first_name", "middle_name": "father_name", "foundational_id": "fayda_id"}


class DAServicesEnricherService(G2PPayloadEnricherInterface):
    """A DA approved in DA Services (Frappe), sent through the partner API.

    `data` is the request's `message`: {"reference_id", "source", "approved_by",
    "da": {...}}. The location is `da.kebele_id` (Master Data id, preferred) or
    `da.region/zone/woreda/kebele` names. The record then goes through the same
    template, validation, duplicate guard and two-stage approval as a file import.
    """

    def enrich(self, data: Dict, session: Session) -> Dict:
        message = data or {}
        da = message.get("da") or {}
        if not isinstance(da, dict):
            raise ValueError("The development agent details ('da') must be an object with named fields.")
        reference = _clean(message.get("reference_id"))
        if not reference:
            raise ValueError("Missing: reference_id")
        source = _clean(message.get("source") or "WEB_INTAKE").upper()
        if source not in DA_SERVICES_SOURCES:
            raise ValueError(f"Source '{source}' is not one of the allowed sources: {', '.join(sorted(DA_SERVICES_SOURCES))}.")

        row = {DA_SERVICES_FIELDS[k]: _clean(v) for k, v in da.items() if k in DA_SERVICES_FIELDS}
        missing = [name for field, name in DA_SERVICES_REQUIRED.items() if not row.get(field)]
        kebele_id = _clean(da.get("kebele_id"))
        depth = _location_depth(row, session)
        if depth == location_depth.NONE:
            kebele_id = ""
        elif depth is None:
            if not kebele_id and any(row.get(level) for level in GEO_LEVELS) \
                    and not all(row.get(level) for level in GEO_LEVELS):
                missing.append("kebele_id (or region, zone, woreda, kebele)")
        else:
            levels = location_depth.levels_down_to(depth)
            if not kebele_id and not all(row.get(level) for level in levels):
                names = ", ".join(level for level in levels)
                missing.append(f"kebele_id (or {names})" if depth == "kebele" else names)
        if missing:
            raise ValueError("Missing: " + ", ".join(missing))

        row["upstream_reference"] = reference
        row["upstream_approved_by"] = _clean(message.get("approved_by"))
        # The location the position needs: none for an administrator or a
        # communication officer, down to the Woreda for a supervisor.
        geo = _geo_for_position(row, session, kebele_id)
        out = _build_da_record(row, source, geo, session)
        _require_complete(out, session)
        # The reference is DA Services' own record ID; no personal data here.
        _logger.info("DA Services record %s enriched: kebele %s", reference, out["kebele_name"])
        return out
