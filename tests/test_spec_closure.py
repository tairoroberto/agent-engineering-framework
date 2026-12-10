import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from state import state as state_tool


class SpecClosureTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source_path = self.root / "source.py"
        self.source_path.write_text("value = 1\n")
        (self.root / "validation.md").write_text(
            "Verdict: PASS\nDate: 2026-12-09T12:03:00Z\nEvidence: source.py:1\n"
        )
        for mock in (
            patch.object(state_tool, "repository_root", return_value=self.root),
            patch.object(state_tool, "feature_dir", return_value=self.root),
            patch.dict(os.environ, {"AGENT_FRAMEWORK_ROUTING_MODULE": ""}),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        scope = ["source.py"]
        source = state_tool.source_fingerprint(scope)
        command = "python3 -m unittest tests.test_behavior"
        receipt = {
            "task": "T1", "kind": "focused-tests", "role": "developer",
            "result": "PASS", "command": command, "evidence": "Ran 3 tests: OK",
            "scope": scope, "sourceFingerprint": source,
            "gateFingerprint": state_tool.gate_fingerprint(
                "T1", "focused-tests", command, scope, source, role="developer"
            ),
            "at": "2026-12-09T12:00:00Z",
        }
        self.state = {
            "created": "2026-12-09T10:00:00Z", "blocker": None,
            "tasks": {"T1": {
                "status": "passed", "risk": "HIGH", "reviewIteration": 1,
                "requiredVerification": ["task-gates", "independent-reviewer"],
                "convergence": {"developerClosure": {
                    "status": "VERIFIED", "scope": scope, "sourceFingerprint": source,
                    "requiredGates": ["focused-tests"], "gateIds": ["T1-tests"],
                }},
            }},
            "gates": {
                "T1-tests": receipt,
                "protocol": {"result": "PASS", "at": "2026-12-09T12:01:00Z",
                             "command": "protocol check", "evidence": "Contract valid"},
                "reviewer": {"result": "PASS", "at": "2026-12-09T12:02:00Z",
                             "task": "T1", "role": "reviewer", "sourceFingerprint": source,
                             "command": "independent review", "evidence": "No findings"},
            },
        }

    def errors(self):
        return state_tool.completion_errors("sample", self.state)

    def assert_test_failure(self):
        self.assertTrue(any("Developer PASS" in error and "task T1" in error
                            for error in self.errors()))

    def test_high_and_critical_accept_current_developer_test_pass(self):
        for risk in ("HIGH", "CRITICAL"):
            for kind in ("focused-tests", "required-tests"):
                with self.subTest(risk=risk, kind=kind):
                    task = self.state["tasks"]["T1"]
                    task["risk"] = risk
                    task["convergence"]["developerClosure"]["requiredGates"] = [kind]
                    receipt = self.state["gates"]["T1-tests"]
                    receipt["kind"] = kind
                    receipt["gateFingerprint"] = state_tool.gate_fingerprint(
                        "T1", kind, receipt["command"], receipt["scope"],
                        receipt["sourceFingerprint"], role="developer"
                    )
                    self.assertEqual([], self.errors())

    def test_rejects_skip_fail_and_external(self):
        for result in ("SKIP", "FAIL", "EXTERNAL"):
            with self.subTest(result=result):
                self.state["gates"]["T1-tests"]["result"] = result
                self.assert_test_failure()

    def test_rejects_missing_receipt(self):
        del self.state["gates"]["T1-tests"]
        self.assert_test_failure()

    def test_rejects_missing_closure_without_convergence(self):
        del self.state["tasks"]["T1"]["convergence"]
        self.assert_test_failure()

    def test_rejects_receipt_not_referenced_by_closure(self):
        self.state["tasks"]["T1"]["convergence"]["developerClosure"]["gateIds"] = []
        self.assert_test_failure()

    def test_rejects_missing_test_requirement_and_invalid_closure(self):
        original = copy.deepcopy(self.state)
        for key, value in (("requiredGates", ["static-analysis"]), ("scope", []),
                           ("scope", ["../source.py"]), ("status", "UNVERIFIED")):
            with self.subTest(key=key, value=value):
                self.state = copy.deepcopy(original)
                self.state["tasks"]["T1"]["convergence"]["developerClosure"][key] = value
                self.assert_test_failure()

    def test_rejects_wrong_task_role_scope_and_fingerprint(self):
        original = copy.deepcopy(self.state)
        for key, value in (("task", "T2"), ("role", "qa"), ("scope", ["other.py"]),
                           ("sourceFingerprint", "0" * 64), ("gateFingerprint", "0" * 64),
                           ("command", ""), ("evidence", "placeholder"), ("at", "invalid")):
            with self.subTest(key=key):
                self.state = copy.deepcopy(original)
                self.state["gates"]["T1-tests"][key] = value
                self.assert_test_failure()

    def test_rejects_changed_source(self):
        self.source_path.write_text("value = 2\n")
        self.assert_test_failure()

    def test_fingerprint_error_is_closure_failure(self):
        with patch.object(state_tool, "source_fingerprint", side_effect=OSError("unreadable")):
            self.assert_test_failure()

    def test_rejects_stale_receipt_after_correction(self):
        self.state["tasks"]["T1"]["evidenceSince"] = "2026-12-09T12:00:01Z"
        self.assert_test_failure()

    def test_latest_skip_cannot_reuse_older_pass(self):
        receipt = {**self.state["gates"]["T1-tests"], "result": "SKIP",
                   "at": "2026-12-09T12:00:01Z"}
        self.state["gates"]["new-tests"] = receipt
        self.assert_test_failure()

    def test_review_round_is_per_task(self):
        self.state["reviewIteration"] = 1
        self.state["tasks"]["T1"]["reviewIteration"] = 0
        self.state["tasks"]["T2"] = {"status": "passed", "risk": "LOW",
                                       "requiredVerification": ["reviewer"], "reviewIteration": 1}
        self.assertIn("ready_for_pr requires a recorded review round for T1", self.errors())

    def test_legacy_without_required_verification_keeps_old_contract(self):
        task = self.state["tasks"]["T1"]
        del task["requiredVerification"]
        del task["convergence"]
        task["reviewIteration"] = 0
        del self.state["gates"]["T1-tests"]
        errors = self.errors()
        self.assertIn("ready_for_pr requires gate full PASS", errors)
        self.assertIn("ready_for_pr requires gate qa PASS", errors)
        self.assertFalse(any("T1" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
