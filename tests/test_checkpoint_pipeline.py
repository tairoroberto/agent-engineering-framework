import json
import unittest
from unittest.mock import patch

from tests.test_reliability import GateExecutionTests
from state import execution, state as state_tool


class CheckpointPipelineTests(unittest.TestCase):
    setUp = GateExecutionTests.setUp
    configure = GateExecutionTests.configure
    def configure_pipeline(self, names=None):
        self.configure()
        manifest = self.root / ".agent-framework.toml"
        manifest.write_text(manifest.read_text() + "\n[quality.checkpoints.ready]\n"
                            + f"gates = {json.dumps(names or ['check'])}\n")

    def fast_task(self):
        self.configure_pipeline()
        state = state_tool.load("example")
        state["tasks"]["T1"].update(complexity="LOW", risk="LOW", requiredVerification=["fast-gates", "focused-tests"])
        state_tool.save("example", state)

    def test_fast_requires_real_tests_and_closes_without_review(self):
        self.fast_task()
        result = execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        self.assertEqual("complete", result["next"])
        state = state_tool.load("example")
        self.assertEqual("passed", state["tasks"]["T1"]["status"])
        self.assertEqual([], state["checkpoint"]["pendingActions"])
        self.assertNotIn("reviewer", state["gates"])

        directory = self.root / ".specs/features/example"
        (directory / "tasks.md").write_text(
            "### T1: Check source\n**Complexity**: LOW\n**Risk**: LOW\n**Status**: Passed\n")
        stamp = state_tool.now()
        state["gates"]["protocol"] = {"result": "PASS", "at": stamp, "command": "verify", "evidence": "source.txt:1"}
        (directory / "validation.md").write_text(f"Verdict: PASS\nDate: {stamp}\nsource.txt:1\n")
        self.assertEqual([], state_tool.completion_errors("example", state))
        self.source.write_text("changed after tests")
        self.assertTrue(any("Developer PASS" in e for e in state_tool.completion_errors("example", state)))

    def test_fast_failure_never_completes(self):
        import sys
        self.fast_task()
        self.configure([sys.executable, "-c", "raise SystemExit(1)"])
        manifest = self.root / ".agent-framework.toml"
        manifest.write_text(manifest.read_text() + '\n[quality.checkpoints.ready]\ngates = ["check"]\n')
        result = execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        self.assertEqual("FAIL", result["result"])
        self.assertNotEqual("passed", state_tool.load("example")["tasks"]["T1"]["status"])

    def test_fast_lint_alone_cannot_close(self):
        self.fast_task()
        manifest = self.root / ".agent-framework.toml"
        manifest.write_text(manifest.read_text().replace("focused-tests", "lint"))
        with self.assertRaisesRegex(ValueError, "TEST_GATE_REQUIRED"):
            execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        self.assertNotEqual("passed", state_tool.load("example")["tasks"]["T1"]["status"])

    def test_pipeline_success_creates_recoverable_closure_not_review(self):
        self.configure_pipeline()
        value = execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        self.assertEqual("PASS", value["result"])
        state = state_tool.load("example")
        task = state["tasks"]["T1"]
        self.assertEqual("gates", task["status"])
        self.assertEqual(0, task["reviewIteration"])
        self.assertEqual("VERIFIED", task["convergence"]["developerClosure"]["status"])
        self.assertEqual("READY", execution.recover(self.root, "example")["status"])
        self.assertEqual(["independent-review"], state["checkpoint"]["pendingActions"])

    def test_pipeline_preflights_every_gate_before_launch(self):
        self.configure_pipeline(["check", "missing"])
        with patch.object(execution, "run_gate") as run:
            with self.assertRaisesRegex(ValueError, "GATE_NOT_CONFIGURED"):
                execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        run.assert_not_called()

    def test_pipeline_failure_preserves_checkpoint_without_closure(self):
        import sys
        self.configure([sys.executable, "-c", "raise SystemExit(4)"])
        manifest = self.root / ".agent-framework.toml"
        manifest.write_text(manifest.read_text() + '\n[quality.checkpoints.ready]\ngates = ["check"]\n')
        value = execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        self.assertEqual("FAIL", value["result"])
        state = state_tool.load("example")
        self.assertIsNone(state["tasks"]["T1"]["convergence"]["developerClosure"])
        self.assertEqual(["fix-gate:check"], state["checkpoint"]["pendingActions"])

    def test_pipeline_failure_invalidates_previous_closure(self):
        import sys
        self.configure_pipeline()
        execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        self.configure([sys.executable, "-c", "raise SystemExit(4)"])
        manifest = self.root / ".agent-framework.toml"
        manifest.write_text(manifest.read_text() + '\n[quality.checkpoints.ready]\ngates = ["check"]\n')
        execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        self.assertIsNone(state_tool.load("example")["tasks"]["T1"]["convergence"]["developerClosure"])

    def test_identical_measured_pass_is_reused_without_launch(self):
        self.configure_pipeline()
        first = execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        with patch.object(execution.subprocess, "Popen", wraps=execution.subprocess.Popen) as launch:
            second = execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        self.assertFalse(any("sandbox-exec" in str(call) for call in launch.call_args_list))
        self.assertEqual(first["gateIds"], second["gateIds"])
        self.assertEqual(1, len(state_tool.load("example")["gates"]))

    def test_configuration_change_invalidates_measured_pass(self):
        self.configure_pipeline()
        first = execution.run_gate(self.root, "example", "T1", "check")
        manifest = self.root / ".agent-framework.toml"
        manifest.write_text(manifest.read_text().replace("timeout = 5", "timeout = 6"))
        second = execution.run_gate(self.root, "example", "T1", "check")
        self.assertNotEqual(first["id"], second["id"])

    def test_review_cannot_approve_source_changed_after_review_started(self):
        self.configure_pipeline()
        execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        state_tool.command_review_start("example", "T1")
        self.source.write_text("changed during review\n")
        with self.assertRaisesRegex(SystemExit, "current source"):
            state_tool.command_review_result("example", "T1", "PASS", ["--findings", "[]"])
        self.assertNotEqual("passed", state_tool.load("example")["tasks"]["T1"]["status"])

    def test_gate_configuration_change_during_review_blocks_pass(self):
        self.configure_pipeline()
        execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        state_tool.command_review_start("example", "T1")
        manifest = self.root / ".agent-framework.toml"
        manifest.write_text(manifest.read_text().replace("timeout = 5", "timeout = 6"))
        with self.assertRaisesRegex(SystemExit, "current gate configuration"):
            state_tool.command_review_result("example", "T1", "PASS", ["--findings", "[]"])

    def test_new_evidence_cutoff_requires_fresh_gate(self):
        self.configure_pipeline()
        first = execution.run_gate(self.root, "example", "T1", "check")
        state = state_tool.load("example")
        old_cutoff = state["tasks"]["T1"].get("evidenceSince")
        state["tasks"]["T1"]["risk"] = "HIGH"
        state_tool.save("example", state)
        self.assertNotEqual(old_cutoff, state_tool.load("example")["tasks"]["T1"].get("evidenceSince"))
        second = execution.run_gate(self.root, "example", "T1", "check")
        self.assertNotEqual(first["id"], second["id"])

    def test_no_progress_clears_old_closure_and_review_pending_action(self):
        import sys
        self.configure_pipeline()
        execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        self.configure([sys.executable, "-c", "raise SystemExit(4)"])
        manifest = self.root / ".agent-framework.toml"
        manifest.write_text(manifest.read_text() + '\n[quality.checkpoints.ready]\ngates = ["check"]\n')
        execution.run_gate(self.root, "example", "T1", "check")
        with self.assertRaisesRegex(ValueError, "NO_PROGRESS"):
            execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        state = state_tool.load("example")
        self.assertIsNone(state["tasks"]["T1"]["convergence"]["developerClosure"])
        self.assertEqual(["reconcile-gate:check"], state["checkpoint"]["pendingActions"])

    def test_manifest_edit_during_gate_does_not_certify_new_configuration(self):
        self.configure_pipeline()
        original = execution.subprocess.Popen
        def edit_after_launch(*args, **kwargs):
            process = original(*args, **kwargs)
            if "sandbox-exec" in str(args[0]):
                manifest = self.root / ".agent-framework.toml"
                manifest.write_text(manifest.read_text().replace("timeout = 5", "timeout = 6"))
            return process
        with patch.object(execution.subprocess, "Popen", side_effect=edit_after_launch):
            value = execution.run_task_checkpoint(self.root, "example", "T1", "ready")
        self.assertEqual("EXTERNAL", value["result"])
        self.assertIsNone(state_tool.load("example")["tasks"]["T1"]["convergence"]["developerClosure"])


# unittest also discovers imported TestCase classes; import the fixture privately.
del GateExecutionTests

if __name__ == "__main__":
    unittest.main()
