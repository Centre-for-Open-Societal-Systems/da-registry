from datetime import date
from typing import Optional

from openg2p_registry_core.schemas import (
    G2PGeoHistorySchema,
    G2PGeoSchema,
    G2PIntakeFormSchemaBase,
    G2PPersonHistorySchema,
    G2PPersonSchema,
    G2PRegisterBaseSchema,
    G2PRegisterHistorySchema,
)


class G2PSchemaStaff:
    """The Staff register's own fields (see models/staff.py)."""

    birth_month_ec: Optional[int] = None
    birth_year_ec: Optional[int] = None

    mobile_number: Optional[str] = None
    telegram_number: Optional[str] = None
    alternate_number: Optional[str] = None
    email: Optional[str] = None
    # Home address, one line. The platform's own column; its register and intake
    # schemas do not carry it, so it is declared here.
    address_line_1: Optional[str] = None

    department: Optional[str] = None  # a STAFF_DEPARTMENT code from Master Data
    position: Optional[str] = None  # a STAFF_POSITION code from Master Data
    joined_date: Optional[date] = None
    reports_to: Optional[str] = None  # Staff ID of the person this one reports to
    source: Optional[str] = None

    region_name: Optional[str] = None
    zone_name: Optional[str] = None
    woreda_name: Optional[str] = None
    kebele_name: Optional[str] = None
    region_code: Optional[str] = None
    zone_code: Optional[str] = None
    woreda_code: Optional[str] = None
    kebele_code: Optional[str] = None


class G2PRegisterSchemaStaff(G2PRegisterBaseSchema, G2PPersonSchema, G2PGeoSchema, G2PSchemaStaff):
    """Schema for the Staff register."""


class G2PRegisterHistorySchemaStaff(
    G2PRegisterHistorySchema,
    G2PPersonHistorySchema,
    G2PGeoHistorySchema,
    G2PSchemaStaff,
):
    """Schema for Staff history."""


class G2PIntakeFormSchemaStaff(G2PIntakeFormSchemaBase, G2PRegisterBaseSchema, G2PPersonSchema, G2PGeoSchema, G2PSchemaStaff):
    """Schema for the Staff intake form."""
