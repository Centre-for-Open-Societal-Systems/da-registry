"""Master Data codes the DA registry stores that the openg2p-data pack renamed.

The ETH-OAN pack gave Gen2 values the Gen1 code (openg2p-data PR #94,
scripts/packs/eth_oan_additions/recodes/). Of the lists the DA and Staff forms
use, only GENDER changed: MALE is Male and FEMALE is Female (OTHER and UNKNOWN
are unchanged). The DA's own lists (DA_MARITAL_STATUS, DA_EDUCATION_LEVEL,
DA_RELATIONSHIP, ...), PREFIX and the Staff lists kept their codes.

RENAMED is what still reads an old code: the stored-data migration
(meta_data/zz-oan/99_gender_gen1_codes.sql) and every way a value comes in (the
form, a change request, a file import, a DA Services push), which store a
renamed code as the list has it. tests/test_gender_gen1_codes.py checks the
migration against this table.

No framework imports, so it can be read on its own.
"""

from __future__ import annotations

from typing import Any, Iterable

RENAMED: dict[str, dict[str, str]] = {
    "GENDER": {
        "MALE": "Male",
        "FEMALE": "Female",
    },
}


def current(list_id: str, value: Any) -> Any:
    """The code a value has now: a renamed code becomes its new code, anything else is unchanged."""
    if not isinstance(value, str):
        return value
    return RENAMED.get(list_id, {}).get(value, value)


def is_renamed(list_id: str, value: Any) -> bool:
    """Whether a value is an old or a new code of a rename in this list."""
    renamed = RENAMED.get(list_id, {})
    return isinstance(value, str) and (value in renamed or value in renamed.values())


def without_renamed(list_id: str, codes: Iterable[str]) -> list[str]:
    """The codes of a list without an old code whose new code the list also has, so a
    Master Data that holds both offers and matches the new one only."""
    codes = list(codes)
    renamed = RENAMED.get(list_id, {})
    present = set(codes)
    return [code for code in codes if not (code in renamed and renamed[code] in present)]


def as_listed(list_id: str, value: Any, codes: Iterable[str] | None) -> Any:
    """The code a value has in a Master Data list that holds `codes`.

    A renamed code becomes its new code when the list has it; a new code
    becomes its old one while the list still has only the old one (a Master
    Data not yet moved). Anything else is returned unchanged. When the list
    could not be read (`codes` None) a renamed code becomes its new code.
    """
    renamed = RENAMED.get(list_id)
    if not renamed or not isinstance(value, str):
        return value
    if codes is None:
        return current(list_id, value)
    present = set(codes)
    new = renamed.get(value)
    if new is not None and new in present:
        return new
    if value in present:
        return value
    for old, new in renamed.items():
        if new == value and old in present:
            return old
    return value
