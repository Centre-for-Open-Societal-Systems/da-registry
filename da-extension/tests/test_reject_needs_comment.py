"""A rejection carries a remark (DA-612): the staff API refuses a reject
decision without a comment and passes every other decision to the platform.

Imports the platform, so it runs in the container.
"""

import asyncio
import unittest
from unittest import mock

from openg2p_registry_core.controller_services import G2PAweProxyControllerService
from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_da_extension.register_domain.services import reject_needs_comment as rnc


class _Platform:
    """Stands in for the platform service: records the decisions it is given."""

    def __init__(self):
        self.calls = []

    async def submit_task_decision(self, payload, *, bearer_token):
        self.calls.append((payload.action, payload.comment, bearer_token))
        return {"decision": payload.action}


class _Guarded(rnc.RejectNeedsComment, _Platform):
    pass


def decide(action, comment):
    service = _Guarded()
    payload = mock.Mock(action=action, comment=comment)
    result = asyncio.run(service.submit_task_decision(payload, bearer_token="t"))
    return service, result


class RejectTests(unittest.TestCase):
    def test_a_reject_without_a_comment_is_refused_and_never_reaches_the_workflow(self):
        for comment in (None, "", "   \n"):
            with self.subTest(comment=comment):
                service = _Guarded()
                with self.assertRaises(G2PRegistryException) as ctx:
                    asyncio.run(service.submit_task_decision(mock.Mock(action="reject", comment=comment), bearer_token="t"))
                self.assertIn("Message: write why you reject this request. A rejection needs a remark.", str(ctx.exception))
                self.assertEqual(service.calls, [])

    def test_a_reject_with_a_comment_passes(self):
        service, result = decide("reject", "The Fayda ID belongs to someone else.")
        self.assertEqual(result, {"decision": "reject"})
        self.assertEqual(service.calls, [("reject", "The Fayda ID belongs to someone else.", "t")])

    def test_the_action_is_read_without_regard_to_case(self):
        with self.assertRaises(G2PRegistryException):
            decide("Reject", "")

    def test_an_approval_or_abstention_needs_no_comment(self):
        for action in ("approve", "abstain"):
            with self.subTest(action=action):
                service, _ = decide(action, None)
                self.assertEqual(len(service.calls), 1)


class InstallTests(unittest.TestCase):
    def test_install_puts_the_service_first_and_keeps_the_platform_one_behind_it(self):
        from openg2p_fastapi_common.context import component_registry

        self.assertTrue(issubclass(rnc.DAAweProxyControllerService, G2PAweProxyControllerService))
        self.assertIs(rnc.DAAweProxyControllerService.__mro__[1], rnc.RejectNeedsComment)
        platform = G2PAweProxyControllerService()
        try:
            service = rnc.install_da_awe_proxy_service()
            self.assertIs(G2PAweProxyControllerService.get_component(), service)
            self.assertIs(rnc.install_da_awe_proxy_service(), service)  # idempotent
        finally:
            for component in [c for c in component_registry if isinstance(c, G2PAweProxyControllerService)]:
                component_registry.remove(component)
        del platform

    def test_the_extension_installs_it(self):
        from pathlib import Path

        app = Path(rnc.__file__).resolve().parents[2] / "app.py"
        self.assertIn("install_da_awe_proxy_service()", app.read_text())


if __name__ == "__main__":
    unittest.main()
