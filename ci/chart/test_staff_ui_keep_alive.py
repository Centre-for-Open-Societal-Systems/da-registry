import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class StaffUiKeepAliveTimeoutTest(unittest.TestCase):
    def test_staff_ui_keep_alive_timeout_exceeds_envoy_idle_default(self):
        values = (ROOT / "helm" / "openg2p-da-registry" / "values.yaml").read_text(encoding="utf-8")
        staff_ui = values.split("  staffUi:", 1)[1].split("  staffApi:", 1)[0]
        match = re.search(r"^      KEEP_ALIVE_TIMEOUT: ['\"]([0-9]+)['\"]$", staff_ui, re.MULTILINE)
        self.assertIsNotNone(match, "staffUi.envVars must set KEEP_ALIVE_TIMEOUT as a quoted string")
        self.assertGreater(int(match.group(1)), 3_600_000, "must exceed Envoy's 1-hour idle default")


if __name__ == "__main__":
    unittest.main()
