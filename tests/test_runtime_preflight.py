from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
STATE_DIR = ROOT / "state"
if str(STATE_DIR) not in sys.path:
    sys.path.insert(0, str(STATE_DIR))

import activity
import environment


class RuntimePreflightTest(unittest.TestCase):
    def context(self, root: Path, *, executables: dict[str, str | None]) -> environment.EnvironmentContext:
        return environment.EnvironmentContext(
            root=root,
            home=root / "home",
            runner=environment.SubprocessRunner(),
            system="Darwin",
            architecture="arm64",
            executable_finder=lambda name: executables.get(name),
        )

    def test_reports_distinct_blockers_and_remedies_without_running_commands(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            config = root / ".opencode" / "agents"
            config.mkdir(parents=True)
            (config / "developer-low.md").write_text("agent\n", encoding="utf-8")
            result = environment.preflight_task(
                self.context(root, executables={"opencode": None, "python3": None}),
                harness="opencode",
                agent="developer-low",
                required_executables=("python3",),
            )

        self.assertFalse(result.ready)
        self.assertEqual(
            ["HARNESS_MISSING", "TEST_EXECUTABLE_MISSING"],
            [blocker.reason for blocker in result.blockers],
        )
        self.assertTrue(all(blocker.remedy for blocker in result.blockers))
        self.assertEqual((), result.commands)

    def test_missing_selected_agent_config_is_its_own_blocker(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            result = environment.preflight_task(
                self.context(root, executables={"opencode": "/bin/opencode", "python3": "/usr/bin/python3"}),
                harness="opencode",
                agent="developer-low",
                required_executables=("python3",),
            )

        self.assertFalse(result.ready)
        self.assertEqual("AGENT_CONFIG_MISSING", result.blockers[0].reason)
        self.assertIn(".opencode/agents/developer-low.md", result.blockers[0].remedy)

    def test_disabled_preflight_is_ready_without_inspection(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            result = environment.preflight_task(
                self.context(Path(raw), executables={}),
                harness="opencode",
                agent="developer-low",
                required_executables=("not-a-command",),
                enabled=False,
            )

        self.assertTrue(result.ready)
        self.assertEqual("DISABLED", result.mode)
        self.assertEqual((), result.blockers)

    def test_run_dispatch_blocks_before_command_builder_or_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            plan = {
                "planId": "plan", "target": "T1",
                "preflight": {"enabled": True, "requiredExecutables": []},
                "roles": [{
                    "role": "developer", "model": "model", "provider": "openai",
                    "agent": "developer-low", "harness": "opencode",
                }],
            }
            with patch.object(activity, "load_plan", return_value=plan), patch.object(
                activity, "current_context_capsule", return_value={}
            ), patch.object(activity.shutil, "which", return_value=None), patch.object(
                activity.subprocess, "run"
            ) as launch:
                result = activity.run_dispatch(root, "plan", "developer")

        self.assertEqual("PREFLIGHT_BLOCKED", result["kind"])
        self.assertEqual("HARNESS_MISSING", result["preflight"]["blockers"][0]["reason"])
        self.assertTrue(result["preflight"]["blockers"][0]["remedy"])
        launch.assert_not_called()

    def test_approved_task_preflight_is_carried_into_hash_bound_plan(self) -> None:
        proposal = {
            "proposalId": "proposal",
            "provider": "openai",
            "harness": "opencode",
            "target": "T1",
            "workflow": "continue",
            "inputs": {},
            "preflight": {"enabled": True, "requiredExecutables": ["python3"]},
            "contextCapsule": {},
            "roles": [{
                "role": "developer",
                "recommended": {"model": "model"},
                "alternatives": [{
                    "model": "model", "provider": "openai", "eligible": True,
                    "agent": "developer-low", "reasoningEffort": "low",
                    "class": "cost-efficient-coding", "estimate": {},
                }],
                "floor": "cost-efficient-coding",
                "locked": False,
                "crossHarnessAlternatives": [],
                "contextCapsule": {},
            }],
        }
        with patch.object(activity, "load_proposal", return_value=proposal), patch.object(
            activity, "current_inputs", return_value={}
        ), patch.object(activity, "safe_write_json"):
            plan = activity.approve_proposal(Path("/tmp/root"), "proposal", [])

        self.assertEqual(
            {"enabled": True, "requiredExecutables": ["python3"]},
            plan["preflight"],
        )
        self.assertIn("preflight", plan)

    def test_selected_task_metadata_is_scoped_to_that_task(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            tasks = Path(raw) / "tasks.md"
            tasks.write_text(
                "### T1: guarded\n**Preflight**: enabled\n"
                "**Required Executables**: python3\n\n"
                "### T2: unaffected\n",
                encoding="utf-8",
            )

            self.assertEqual(
                {"enabled": True, "requiredExecutables": ["python3"]},
                activity.task_preflight_metadata(tasks, "T1"),
            )
            self.assertIsNone(activity.task_preflight_metadata(tasks, "T2"))

    def test_run_dispatch_preflights_each_attempt_including_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            config = root / ".opencode" / "agents"
            config.mkdir(parents=True)
            (config / "developer-low.md").write_text("agent\n", encoding="utf-8")
            plan = {
                "planId": "plan", "proposalId": "proposal", "harness": "opencode",
                "target": "T1",
                "preflight": {"enabled": True, "requiredExecutables": []},
                "roles": [{
                    "modelClass": "standard", "requiredFloor": "standard", "reasoningEffort": "low",
                    "role": "developer", "model": "first", "provider": "openai",
                    "agent": "developer-low", "harness": "opencode",
                }],
            }
            completed = type("Completed", (), {
                "returncode": 1, "stdout": "quota exceeded", "stderr": ""
            })()
            with patch.object(activity, "load_plan", return_value=plan), patch.object(
                activity, "current_context_capsule", return_value={}
            ), patch.object(activity.shutil, "which", side_effect=lambda name: (
                "/fake/opencode" if name == "opencode" else None
            )), patch.object(
                activity.opencode_compat, "installed_major", return_value=2
            ), patch.object(
                activity, "next_fallback",
                return_value={"kind": "ApprovedFallback", "model": "second", "provider": "openai",
                              "agent": "developer-low", "harness": "missing"},
            ), patch.object(activity.child_process, "supervise", return_value=completed) as launch:
                result = activity.run_dispatch(root, "plan", "developer")

            self.assertEqual(activity.usage_report(root)["models"]["unknown"]["runs"], 1)

        self.assertEqual("PREFLIGHT_BLOCKED", result["kind"])
        self.assertEqual("HARNESS_MISSING", result["preflight"]["blockers"][0]["reason"])
        launch.assert_called_once()

    def test_unconfigured_task_preserves_launch_path(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            plan = {
                "planId": "plan", "target": "T2",
                "roles": [{
                    "role": "developer", "model": "model", "provider": "openai",
                    "agent": "developer-low", "harness": "opencode",
                }],
            }
            completed = type("Completed", (), {"returncode": 0, "stdout": "", "stderr": ""})()
            with patch.object(activity, "load_plan", return_value=plan), patch.object(
                activity, "current_context_capsule", return_value={}
            ), patch.object(activity.shutil, "which", return_value="/bin/opencode"), patch.object(
                activity.opencode_compat, "installed_major", return_value=2
            ), patch.object(activity, "record_receipt", return_value={"receipt": "ok"}), patch.object(
                activity.child_process, "supervise", return_value=completed
            ) as launch:
                result = activity.run_dispatch(root, "plan", "developer")

        self.assertEqual("DispatchCompleted", result["kind"])
        launch.assert_called_once()

    def test_invalid_runtime_metadata_does_not_echo_input(self) -> None:
        secret = "super-secret;cat ~/.ssh/id_rsa"
        with tempfile.TemporaryDirectory() as raw:
            result = environment.preflight_task(
                self.context(Path(raw), executables={"opencode": "/bin/opencode"}),
                harness="opencode",
                agent="developer-low",
                required_executables=(secret,),
            )

        serialized = repr(result.to_dict())
        self.assertFalse(result.ready)
        self.assertNotIn(secret, serialized)


if __name__ == "__main__":
    unittest.main()
