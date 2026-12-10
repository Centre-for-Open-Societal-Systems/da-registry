"""Staff register: staff members of the Ministry and the bureaus, in its own tables.

The field list is the Staff register's own; it is not the DA register's list.
"""

from openg2p_registry_core.models import (
    G2PGeo,
    G2PGeoHistory,
    G2PPerson,
    G2PPersonHistory,
    G2PRegister,
    G2PRegisterHistory,
)
from openg2p_registry_core.models.g2p_intake_form import G2PIntakeForm
from sqlalchemy import Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from ..services import G2PRegisterDomainServiceStaff

SOURCE_WEB_INTAKE = "WEB_INTAKE"


class G2PStaff:
    """Staff profile.

    Columns inherited from the platform and used as-is:
      G2PPerson  prefix (Salutation), first_name (Name), middle_name (Father's
                 name), last_name (Grandfather's name), gender, marital_status,
                 foundational_id (Fayda ID)
      G2PGeo     geo_lowest_level_value_id, geo_code_hierarchy_json
      G2PRegister functional_record_id (the Staff ID), record_name, search_text,
                 record_status
    """

    # Month and year of birth in the Ethiopian calendar (month 1-13).
    birth_month_ec: Mapped[int] = mapped_column(Integer, nullable=True)
    birth_year_ec: Mapped[int] = mapped_column(Integer, nullable=True)

    # Contact details as flat columns (the list view and its filters read plain columns).
    mobile_number: Mapped[str] = mapped_column(String, nullable=True)
    telegram_number: Mapped[str] = mapped_column(String, nullable=True)
    alternate_number: Mapped[str] = mapped_column(String, nullable=True)
    email: Mapped[str] = mapped_column(String, nullable=True)

    # The unit the person works in and their designation: STAFF_DEPARTMENT and
    # STAFF_POSITION codes (Master Data).
    department: Mapped[str] = mapped_column(String, nullable=True, index=True)
    position: Mapped[str] = mapped_column(String, nullable=True)
    joined_date: Mapped[str] = mapped_column(Date, nullable=True)
    # Staff ID of the person this one reports to.
    reports_to: Mapped[str] = mapped_column(String, nullable=True)

    # A record that arrives without a source came in through the web intake form.
    source: Mapped[str] = mapped_column(
        String, nullable=True, default=SOURCE_WEB_INTAKE, server_default=SOURCE_WEB_INTAKE
    )

    # Names and Master Data codes of the Work location, for the list view and filters.
    region_name: Mapped[str] = mapped_column(String, nullable=True)
    zone_name: Mapped[str] = mapped_column(String, nullable=True)
    woreda_name: Mapped[str] = mapped_column(String, nullable=True)
    kebele_name: Mapped[str] = mapped_column(String, nullable=True)
    region_code: Mapped[str] = mapped_column(String, nullable=True, index=True)
    zone_code: Mapped[str] = mapped_column(String, nullable=True, index=True)
    woreda_code: Mapped[str] = mapped_column(String, nullable=True, index=True)
    kebele_code: Mapped[str] = mapped_column(String, nullable=True, index=True)


# All Register classes should have the prefix G2PRegister
class G2PRegisterStaff(G2PRegister, G2PPerson, G2PGeo, G2PStaff):
    __tablename__ = "g2p_register_staffs"

    def get_record_name_fields(self) -> str:
        return G2PRegisterDomainServiceStaff().construct_record_name(self.to_dict())

    def get_search_text_fields(self) -> str:
        return G2PRegisterDomainServiceStaff().construct_search_text(self.to_dict())


# All Register History classes should have the prefix G2PRegisterHistory
class G2PRegisterHistoryStaff(G2PRegisterHistory, G2PPersonHistory, G2PGeoHistory, G2PStaff):
    __tablename__ = "g2p_register_history_staffs"


# All Intake Form classes should have the prefix G2PIntakeForm
class G2PIntakeFormStaff(G2PIntakeForm, G2PRegister, G2PPerson, G2PGeo, G2PStaff):
    __tablename__ = "g2p_intake_form_staffs"

    def get_record_name_fields(self) -> str:
        return G2PRegisterDomainServiceStaff().construct_record_name(self.to_dict())

    def get_search_text_fields(self) -> str:
        return G2PRegisterDomainServiceStaff().construct_search_text(self.to_dict())
