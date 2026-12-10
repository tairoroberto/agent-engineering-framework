import unittest
from unittest.mock import patch

from tests.test_execution_policy import ExecutionPolicyTests
from tests.test_spec_closure import SpecClosureTests
from state import activity, execution, routing


class ProposalArtifactTests(unittest.TestCase):
    setUp = ExecutionPolicyTests.setUp
    sync_state = ExecutionPolicyTests.sync_state
    proposal = ExecutionPolicyTests.proposal

    def test_artifact_changes_invalidate_proposal(self):
        for name in ("spec.md", "design.md", "context.md"):
            with self.subTest(name=name):
                proposal = self.proposal()
                (self.feature / name).write_text("changed contract\n")
                with self.assertRaisesRegex(ValueError, "PROPOSAL_STALE"):
                    activity.approve_proposal(self.root, proposal["proposalId"], [])
                (self.feature / name).unlink()

    def test_removed_blocked_task_cannot_drop_review_evidence(self):
        runtime = routing.state_tool
        with patch.object(runtime, "repository_root", return_value=self.root):
            state = runtime.load("sample")
            task = runtime.default_task_state()
            task["status"] = "blocked"
            task["reviewIteration"] = 1
            state["tasks"]["T2"] = task
            state["blockedTasks"].append("T2")
            runtime.save("sample", state)
            with self.assertRaisesRegex(SystemExit, "RETIREMENT_REQUIRES_RECONCILIATION"):
                routing.command_sync("sample")
            self.assertIn("T2", runtime.load("sample")["tasks"])


class ReviewEvidenceTests(unittest.TestCase):
    setUp = SpecClosureTests.setUp

    def test_review_counter_is_not_pass_evidence(self):
        self.state["gates"]["reviewer"]["result"] = "FAIL"
        self.assertIn("ready_for_pr requires current successful review for T1",
                      routing.state_tool.completion_errors("sample", self.state))

    def test_other_task_review_cannot_cover_this_task(self):
        self.state["gates"]["reviewer"]["task"] = "T2"
        self.assertIn("ready_for_pr requires current successful review for T1",
                      routing.state_tool.completion_errors("sample", self.state))

    def test_checkpoint_validation_does_not_require_tomllib(self):
        with patch.object(execution, "tomllib", None):
            self.assertTrue(execution.checkpoint_errors({}))
            with self.assertRaisesRegex(ValueError, "CONFIGURATION_UNSUPPORTED"):
                execution.gate_configuration(self.root, "tests")


    def test_feature_pass_without_current_boundary_cannot_hide_failed_task_review(self):
        self.state["featureReview"] = {"status": "PASS"}
        self.state["gates"]["reviewer"]["result"] = "FAIL"
        self.assertIn("ready_for_pr requires current successful review for T1",
                      routing.state_tool.completion_errors("sample", self.state))

    def test_review_older_than_task_cutoff_cannot_close(self):
        self.state["tasks"]["T1"]["evidenceSince"] = "2026-12-09T12:02:01Z"
        self.assertIn("ready_for_pr requires current successful review for T1",
                      routing.state_tool.completion_errors("sample", self.state))


del ExecutionPolicyTests, SpecClosureTests
