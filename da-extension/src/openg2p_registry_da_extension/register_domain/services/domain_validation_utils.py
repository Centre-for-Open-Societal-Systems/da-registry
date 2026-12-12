from datetime import date, datetime

from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException

from .ethiopian_calendar import gregorian_to_ethiopic


def validation_error(message: str) -> None:
    raise G2PRegistryException(
        code=G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1],
        message=message,
    )


def parse_date(value) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
        except ValueError:
            pass
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                continue
    return None


def as_int(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# The joining date comes after the birth (DA-598). No minimum age: the FSD sets
# none (decision of 28 Oct 2026).
JOINED_BEFORE_BIRTH = "Joining date: the date is on or before the date of birth. Enter a joining date after the date of birth."
BIRTH_AND_JOINING_FIELDS = ("birth_date", "birth_month_ec", "birth_year_ec", "joined_date")


def joined_before_birth(values: dict) -> str | None:
    """The message when the joining date is not after the birth; None when it
    is, or when either is unknown. A full date of birth is compared by day. A
    month and year of birth (Ethiopian calendar: what a file import or a DA
    Services push carries) is compared by month, and a year alone by year."""
    joined = parse_date(values.get("joined_date"))
    if joined is None:
        return None
    born = parse_date(values.get("birth_date"))
    if born is not None:
        return None if joined > born else JOINED_BEFORE_BIRTH
    year = as_int(values.get("birth_year_ec"))
    if year is None:
        return None
    month = as_int(values.get("birth_month_ec"))
    joined_year, joined_month, _ = gregorian_to_ethiopic(joined)
    if month:
        return None if (joined_year, joined_month) > (year, month) else JOINED_BEFORE_BIRTH
    return None if joined_year > year else JOINED_BEFORE_BIRTH
