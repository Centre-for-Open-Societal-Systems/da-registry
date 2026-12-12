"""A dropdown value must be one of its list.

The form offers each dropdown's choices from Master Data (the widget's
widget-data-source.params.attribute_id), but the server used to accept any
text a request carried, so a value such as gender "XYZ" reached the register
and later showed as a raw code. This check reads the same declaration the
form reads and refuses a value that is not in the list, naming the choices.

It runs for every channel from validate_domain_attributes (web save, change
request, file import, DA Services push). The file import and DA Services
enrichers have already turned labels into codes, so a correct row passes.
When Master Data cannot be read the check stops at the first failure, stays off
for a minute and logs a warning instead of making every save wait; a list is
cached for five minutes, an empty list is not cached.

A code the openg2p-data pack renamed (GENDER MALE -> Male, codelists.py) is
stored as the list has it: an old record saved again, a change request, a file
row or a push that still carries MALE is accepted and stored as Male. While a
Master Data still has the old codes, Male is stored as MALE. When the list
cannot be read, a renamed code is stored as its new code.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from openg2p_registry_core.services.g2p_attribute_value_validator import G2PAttributeValueValidator

from .. import codelists
from ...ingestion_pipeline.enricher_services import code_lists
from ...ingestion_pipeline.enricher_services.master_data_api import MasterDataUnavailable
from .domain_validation_utils import validation_error

_logger = logging.getLogger("da-choice-check")

# A web save must not wait on Master Data once per dropdown while it is down:
# one failure ends the check for that save and for the next minute.
TIMEOUT_SECONDS = 5.0
RETRY_AFTER_SECONDS = 60.0
_down_until = 0.0


def choice_fields(sections: list) -> dict[str, tuple[str, str]]:
    """{field: (attribute_id, label)} for every dropdown of the register's sections."""
    out: dict[str, tuple[str, str]] = {}
    for _name, schema, _is_list in sections:
        if isinstance(schema, str):
            try:
                schema = json.loads(schema)
            except ValueError:
                continue
        labels = code_lists._label_map(schema)
        for field, attribute_id in G2PAttributeValueValidator.field_map_from_ui_schema(schema).items():
            label = labels.get(field) or field.replace("_", " ").capitalize()
            out.setdefault(field, (attribute_id, label))
    return out


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


async def validate_choices(record: dict, sections: list) -> None:
    """Refuse a dropdown value that is not in its Master Data list."""
    global _down_until
    fields = choice_fields(sections)
    if time.monotonic() < _down_until:
        _move_unread(record, fields)
        return
    for field, (attribute_id, label) in fields.items():
        value = record.get(field)
        if _is_blank(value) or not isinstance(value, (str, int)):
            continue
        try:
            values = await asyncio.to_thread(code_lists.attribute_values, attribute_id, TIMEOUT_SECONDS)
        except MasterDataUnavailable as exc:
            _down_until = time.monotonic() + RETRY_AFTER_SECONDS
            _logger.warning("Choice check skipped for %.0f s, Master Data is unavailable (%s): %s",
                            RETRY_AFTER_SECONDS, field, exc)
            _move_unread(record, fields)
            return
        ids = [k for k in values if not k.startswith("__")]
        if not ids:
            _logger.warning("Choice check skipped for %s: list %s has no values", field, attribute_id)
            _move_unread(record, {field: (attribute_id, label)})
            continue  # an empty list cannot say what is wrong
        text = str(value).strip()
        listed = codelists.as_listed(attribute_id, text, ids)
        if listed != text:
            record[field] = text = listed
        if text in ids or ("__code__" + text) in values:
            continue
        allowed = code_lists.format_choices([values[i] for i in ids])
        validation_error(f"{label}: '{text}' is not one of the choices. Choose one of: {allowed}.")


def _move_unread(record: dict, fields: dict[str, tuple[str, str]]) -> None:
    """A renamed code whose list was not read becomes its new code (codelists.py)."""
    for field, (attribute_id, _label) in fields.items():
        value = record.get(field)
        if isinstance(value, str) and codelists.is_renamed(attribute_id, value.strip()):
            record[field] = codelists.current(attribute_id, value.strip())


async def move_renamed_codes(record: dict, sections: list) -> None:
    """Store a renamed code (codelists.py) as its list has it, without judging
    any other value: for the Staff register, whose dropdowns the form and the
    platform check, and for a change request when it is applied. A list is read
    only for a field that holds a renamed code."""
    global _down_until
    for field, (attribute_id, _label) in choice_fields(sections).items():
        value = record.get(field)
        if not isinstance(value, str) or not codelists.is_renamed(attribute_id, value.strip()):
            continue
        ids = None
        if time.monotonic() >= _down_until:
            try:
                values = await asyncio.to_thread(code_lists.attribute_values, attribute_id, TIMEOUT_SECONDS)
                ids = [k for k in values if not k.startswith("__")] or None
            except MasterDataUnavailable as exc:
                _down_until = time.monotonic() + RETRY_AFTER_SECONDS
                _logger.warning("Master Data is unavailable (%s), %s takes the new code: %s", attribute_id, field, exc)
        record[field] = codelists.as_listed(attribute_id, value.strip(), ids)


async def move_renamed_codes_when_applied(change_request, session, load_sections) -> None:
    """A change request is applied as it was sent, not as it was checked: a
    renamed code in its payload (one made before the move, or one that carried
    the old code) is stored as the list has it (move_renamed_codes). The form
    (`load_sections()`) and the lists are read only when a row holds such a code."""
    from openg2p_registry_core.models import G2PRegisterChangeRequestPayload
    from sqlalchemy.orm.attributes import flag_modified

    payload = await session.get(G2PRegisterChangeRequestPayload, change_request.change_request_id)
    rows = [
        row for row in ((payload.change_payload if payload else None) or [])
        if isinstance(row, dict) and row.get("edit_action") != "DELETE"
        and any(isinstance(v, str) and codelists.is_renamed(list_id, v.strip())
                for v in row.values() for list_id in codelists.RENAMED)
    ]
    if not rows:
        return
    sections = await load_sections()
    before = json.dumps(rows, sort_keys=True, default=str)
    for row in rows:
        await move_renamed_codes(row, sections)
    if json.dumps(rows, sort_keys=True, default=str) != before:
        flag_modified(payload, "change_payload")
