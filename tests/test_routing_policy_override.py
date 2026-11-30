import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from state import routing, state


class RoutingPolicyOverrideTest(unittest.TestCase):
    def test_project_policy_path_overrides_framework_default(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            policy = routing.load_policy()
            policy["routingStage"] = "PROJECT_OVERRIDE_FIXTURE"
            path = Path(raw) / "routing-policy.json"
            path.write_text(json.dumps(policy), encoding="utf-8")
            with mock.patch.dict(os.environ, {"AGENT_FRAMEWORK_ROUTING_POLICY": str(path)}):
                self.assertEqual("PROJECT_OVERRIDE_FIXTURE", routing.load_policy()["routingStage"])
                policy["defaults"].update({"complexity": "HIGH", "risk": "CRITICAL"})
                path.write_text(json.dumps(policy), encoding="utf-8")
                task = state.default_task_state()
                self.assertEqual(("HIGH", "CRITICAL"), (task["complexity"], task["risk"]))


if __name__ == "__main__":
    unittest.main()
