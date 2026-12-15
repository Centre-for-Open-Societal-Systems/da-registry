"""The platform's coded-value check reads a renamed code as its list has it.

With the platform's check on (REGISTRY_STAFF_PORTAL_API_VALIDATE_ATTRIBUTE_VALUES,
on in the compose stack), every dropdown value of a form save and of a change
request is compared with Master Data by exact code before the DA or Staff
domain service sees it. A record stored before the openg2p-data pack renamed
GENDER MALE to Male (PR #94) carries MALE when it is saved again, and was
refused there. This subclass, registered ahead of the platform's validator,
first moves a renamed code (register_domain/codelists.py) to the code the list
has, then runs the platform's check unchanged. A form save stores what was
moved; a change request is applied as it was sent and is moved when it is
applied (choice_check.move_renamed_codes_when_applied). With the check off it
does nothing, as the platform's.
"""

from openg2p_registry_core.services.g2p_attribute_value_validator import G2PAttributeValueValidator

from .. import codelists
from .component_registration import register_ahead_of_platform


class DAAttributeValueValidator(G2PAttributeValueValidator):
    async def validate_records(self, records, *, field_map=None):
        if self.enabled and records:
            codes = await self._load()
            for record in records:
                if not isinstance(record, dict):
                    continue
                for field, value in list(record.items()):
                    attribute_id = field_map.get(field) if field_map is not None else field.upper()
                    if attribute_id not in codelists.RENAMED or not isinstance(value, str):
                        continue
                    listed = codelists.as_listed(attribute_id, value, (codes or {}).get(attribute_id))
                    if listed != value:
                        record[field] = listed
        await super().validate_records(records, field_map=field_map)


def install_da_attribute_value_validator() -> DAAttributeValueValidator:
    return register_ahead_of_platform(DAAttributeValueValidator)
