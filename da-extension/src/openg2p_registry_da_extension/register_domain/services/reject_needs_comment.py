"""A rejection carries a remark (DA-612).

An approver who rejects a submission or a change request says why. The staff
UI keeps Reject off until the message box has text (overrides of
ApprovalCard.tsx), and the staff API refuses a reject decision without a
comment (POST /awe/submit_task_decision), whichever client sends it.

Installed with install_da_awe_proxy_service(): the instance goes to the front
of the platform's component registry, so G2PAweProxyControllerService
.get_component() (what the controller calls) resolves to it. No platform code
is changed. A decision made in the AWE portal itself does not pass here.
"""

from openg2p_registry_core.controller_services import G2PAweProxyControllerService

from .component_registration import register_ahead_of_platform
from .domain_validation_utils import validation_error

REJECT_NEEDS_COMMENT = "Message: write why you reject this request. A rejection needs a remark."


class RejectNeedsComment:
    """Placed ahead of the platform's AWE proxy service; see the module docstring."""

    async def submit_task_decision(self, payload, *args, **kwargs):
        action = str(getattr(payload, "action", "") or "").strip().lower()
        if action == "reject" and not str(getattr(payload, "comment", None) or "").strip():
            validation_error(REJECT_NEEDS_COMMENT)
        return await super().submit_task_decision(payload, *args, **kwargs)


class DAAweProxyControllerService(RejectNeedsComment, G2PAweProxyControllerService):
    pass


def install_da_awe_proxy_service() -> DAAweProxyControllerService:
    return register_ahead_of_platform(DAAweProxyControllerService)
