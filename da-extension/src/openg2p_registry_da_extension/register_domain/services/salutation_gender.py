"""The salutation and the gender of a person match (DA-593).

The salutation widget lists, under "oan-gender-for-salutation", the genders
each salutation goes with (97d_salutation_and_gender.sql for DA,
10_staff_register.sql for Staff): Mr with Male; Mrs, Ms and Miss with Female;
Dr, with an empty list, with any gender. A salutation the key does not list,
and no salutation, also go with any gender. So a gender other than Male or
Female (Other, Unknown) takes Dr or no salutation.

Codes are compared without regard to case, so a list that renames MALE to
Male still matches. A save or change request may carry only one of the two;
the other is read from the stored record. A record saved before the rule is
not locked: it is checked only when its salutation or gender changes, and a
gender code the pack renamed (MALE stored, Male sent; codelists.py) is no
change.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from .. import codelists
from .domain_validation_utils import validation_error
from .required_fields import _same, _walk

KEY = "oan-gender-for-salutation"
FIELDS = ("prefix", "gender")


def find_rule(sections) -> dict[str, list[str]]:
    """{salutation code: [gender codes]} from the salutation widget; empty when
    the form states none."""
    for _name, schema, is_list in sections or []:
        if is_list:
            continue
        for widget in _walk(schema):
            rule = widget.get(KEY)
            if isinstance(rule, dict):
                return {str(code): [str(g) for g in (genders or [])] for code, genders in rule.items()}
    return {}


def _now(field: str, value: Any) -> Any:
    """A stored or sent gender as its code is now (MALE is Male), to tell whether it changed."""
    return codelists.current("GENDER", value) if field == "gender" else value


def _key(value: Any) -> str:
    return "" if value is None else str(value).strip().casefold()


def _label(code: Any) -> str:
    return str(code).strip().replace("_", " ").capitalize()


def _either(labels: list[str]) -> str:
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " or " + labels[-1]


def problem(prefix: Any, gender: Any, rule: dict[str, list[str]]) -> str | None:
    """Why this salutation does not go with this gender, or None."""
    if not _key(prefix) or not _key(gender):
        return None
    by_key = {_key(code): (code, {_key(g) for g in genders}) for code, genders in rule.items()}
    code, genders = by_key.get(_key(prefix), (None, set()))
    if not genders or _key(gender) in genders:
        return None
    wanted = _either([_label(g) for g in rule[code]])
    # The salutations of this gender first, then those of any gender (Dr).
    fitting = [_label(c) for c, gs in rule.items() if gs and _key(gender) in {_key(g) for g in gs}]
    fitting += [_label(c) for c, gs in rule.items() if not gs]
    if any(_key(gender) in {_key(g) for g in gs} for gs in rule.values()):
        return (
            f"Salutation: {_label(code)} is used with gender {wanted}, and the gender is {_label(gender)}. "
            f"Choose {_either(fitting)} as the salutation, or correct the gender."
        )
    if fitting:
        return (
            f"Salutation: {_label(code)} is used with gender {wanted}. "
            f"With gender {_label(gender)}, choose {_either(fitting)} as the salutation or leave it empty."
        )
    return (
        f"Salutation: {_label(code)} is used with gender {wanted}. "
        f"With gender {_label(gender)}, leave the salutation empty."
    )


async def check(record: dict, sections, read_stored: Callable[[list[str]], Awaitable[dict]]) -> None:
    """Refuse a salutation and gender that do not match. `read_stored(fields)`
    gives the stored values of the record (empty for a new one)."""
    rule = find_rule(sections)
    if not rule or not any(field in record for field in FIELDS):
        return
    stored = await read_stored(list(FIELDS))
    view = {field: record[field] if field in record else stored.get(field) for field in FIELDS}
    if stored and all(_same(_now(field, view[field]), _now(field, stored.get(field))) for field in FIELDS):
        return
    message = problem(view["prefix"], view["gender"], rule)
    if message:
        validation_error(message)
