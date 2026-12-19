import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from state import activity, state as state_tool


class ReliabilityTests(unittest.TestCase):
    def test_rel01_installed_tlc_rejects_missing_tests_and_section(self):
        from state import spec_contract
        with tempfile.TemporaryDirectory() as raw:
            feature = Path(raw)
            (feature / "tasks.md").write_text("### T1: Example\n**Gate**: quick\n")
            errors = spec_contract.validate_artifacts(feature, tasks_only=True)
            self.assertTrue(any("Task Breakdown" in error for error in errors))
            self.assertTrue(any("Tests" in error for error in errors))

    def test_rel01_missing_validator_is_blocked(self):
        from state import spec_contract
        with tempfile.TemporaryDirectory() as raw:
            with patch.object(spec_contract, "skill_directory", return_value=Path(raw)):
                errors = spec_contract.validate_artifacts(Path(raw))
            self.assertTrue(any("TLC_UNAVAILABLE" in error for error in errors))

    def test_rel03_context_reduction_keeps_acceptance_and_decisions(self):
        capsule = {"acceptanceCriteria": [f"REQ-{n}" for n in range(20)],
                   "decisions": ["Use isolated local database"], "paths": ["state/"],
                   "dependencies": ["T1"], "partialChanges": "large diff"}
        bounded = activity.bounded_context_capsule(capsule, "developer")
        reduced = activity.reduce_context_capsule(bounded)
        for key in ("acceptanceCriteria", "decisions", "paths", "dependencies"):
            self.assertEqual(capsule[key], reduced[key])
        self.assertNotIn("partialChanges", reduced)


class GateExecutionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.source = self.root / "source.txt"
        self.source.write_text("original\n")
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "add", "source.txt"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "commit", "-qm", "initial"], cwd=self.root, check=True)
        feature = self.root / ".specs/features/example"
        feature.mkdir(parents=True)
        (feature / "spec.md").write_text("# Requirement\nKeep source intact\n")
        (feature / "tasks.md").write_text("### T1: Check source\n**Done when**: source intact\n")
        state = state_tool.default_state("example")
        state["tasks"]["T1"] = state_tool.default_task_state()
        for mock in (patch.object(state_tool, "repository_root", return_value=self.root),):
            mock.start()
            self.addCleanup(mock.stop)
        state_tool.save("example", state)

    def configure(self, command=None, **changes):
        gate = {"argv": command or [sys.executable, "-c", "print('ok')"],
                "kind": "focused-tests", "scope": ["source.txt"], "workdir": ".",
                "environment": "isolated-local", "timeout": 5}
        gate.update(changes)
        manifest = self.root / ".agent-framework.toml"
        # JSON strings are valid TOML basic strings for these test values.
        lines = ["[quality.gates.check]"]
        for key, value in gate.items():
            encoded = ("{ " + ", ".join(f"{key} = {json.dumps(item)}" for key, item in value.items()) + " }") if isinstance(value, dict) else json.dumps(value)
            lines.append(f"{key} = {encoded}")
        manifest.write_text("\n".join(lines) + "\n")

    def test_shared_evidence_and_gate_invalidation(self):
        from state import execution
        self.configure()

        def run():
            return execution.run_gate(self.root, "example", "T1", "check")["id"]

        first = run()
        state_tool.command_developer_close("example", "T1", ["--require", "focused-tests", "--scope", "source.txt"])
        for role in ("developer", "reviewer", "qa"):
            capsule = activity.current_context_capsule(self.root, {"target": "T1"}, role)
            self.assertEqual(capsule["developerClosure"]["gateIds"], [first])
            self.assertEqual(run(), first)
        self.assertEqual(len(state_tool.load("example")["gates"]), 1)
        (self.root / "source.txt").write_text("new version")
        ids = [first, run()]
        self.configure(timeout=6)
        ids.append(run())
        with patch.dict(os.environ, {"LANG": "C"}):
            with patch.dict(os.environ, {"LANG": "en_US.UTF-8"}):
                en = run()
            c = run()
        self.assertNotEqual(en, c)
        (self.root / "extra.txt").write_text("new scope")
        self.configure(timeout=6, scope=["source.txt", "extra.txt"])
        ids.append(run())
        self.assertEqual(len(set(ids)), 4)

    def test_record_explicit_operational_counts(self):
        from state import activity
        counts = {"humanInterventions": 1, "resumptions": 2, "conflicts": 0}
        for key, n in counts.items():
            state_tool.command_set("example", f"metrics.tasks.T1.{key}", str(n))
        saved = state_tool.load("example")["metrics"]["tasks"]["T1"]
        result = activity.observed_work([], saved)
        self.assertEqual({k: result[k] for k in counts}, counts)

    def test_rel02_unknown_environment_blocks_before_launch(self):
        from state import execution
        self.configure(environment="staging")
        with patch.object(execution.subprocess, "Popen") as launch:
            with self.assertRaisesRegex(ValueError, "UNSAFE_ENVIRONMENT"):
                execution.run_gate(self.root, "example", "T1", "check")
        launch.assert_not_called()

    def test_rel02_pass_is_measured_in_existing_ledger(self):
        from state import execution
        self.configure(criteria=["personal text"])
        with self.assertRaisesRegex(ValueError, "criteria"):
            execution.gate_configuration(self.root, "check")
        self.configure(criteria=["ac-1", "ac-2"])
        result = execution.run_gate(self.root, "example", "T1", "check")
        self.assertEqual(["ac-1", "ac-2"], result["criteria"])
        self.assertEqual("PASS", result["result"])
        self.assertEqual(0, result["exitCode"])
        self.assertGreaterEqual(result["durationMs"], 0)
        saved = state_tool.load("example")
        self.assertEqual(result, saved["gates"][result["id"]])
        self.assertEqual(40, len(result["commit"]))
        self.assertEqual("isolated-local", result["environment"])
        saved["tasks"]["T1"]["requiredVerification"] = ["ac-1", "ac-2", "focused-tests"]
        state_tool.save("example", saved)
        state_tool.command_developer_close("example", "T1", ["--require", "focused-tests", "--scope", "source.txt"])
        saved = state_tool.load("example")
        self.assertEqual(["ac-1", "ac-2"], saved["tasks"]["T1"]["convergence"]["developerClosure"]["requiredCriteria"])

    def test_rel02_failure_and_timeout_are_not_pass(self):
        from state import execution
        for argv, timeout in (([sys.executable, "-c", "raise SystemExit(4)"], 5),
                              ([sys.executable, "-c", "import time; time.sleep(2)"], 0.05)):
            with self.subTest(argv=argv):
                self.configure(argv, timeout=timeout)
                result = execution.run_gate(self.root, "example", "T1", "check")
                self.assertEqual("FAIL", result["result"])
                self.assertNotEqual(0, result["exitCode"])

    def test_rel02_ambient_database_credentials_are_not_inherited(self):
        from state import execution
        self.configure([sys.executable, "-c",
                        "import os; assert 'DATABASE_URL' not in os.environ; assert os.environ['APP_ENV'] == 'test'"])
        with patch.dict(os.environ, {"DATABASE_URL": "postgres://staging.invalid/app"}):
            result = execution.run_gate(self.root, "example", "T1", "check")
        self.assertEqual("PASS", result["result"])

    def test_rel02_remote_database_configuration_is_rejected(self):
        from state import execution
        self.configure(env={"DATABASE_URL": "postgres://staging.invalid/app"})
        with self.assertRaisesRegex(ValueError, "UNSAFE_ENVIRONMENT"):
            execution.run_gate(self.root, "example", "T1", "check")

    def test_rel02_mutating_gate_is_denied(self):
        from state import execution
        self.configure([sys.executable, "-c", "from pathlib import Path; Path('source.txt').write_text('changed')"])
        result = execution.run_gate(self.root, "example", "T1", "check")
        self.assertEqual("FAIL", result["result"])
        self.assertEqual("original\n", self.source.read_text())

    def test_rel02_network_is_blocked_by_operating_system(self):
        import socket
        from state import execution
        with socket.socket() as staging:
            staging.bind(("127.0.0.1", 0))
            staging.listen()
            address = staging.getsockname()
            # A closed port would produce a false positive even without isolation.
            with socket.create_connection(address, timeout=2):
                staging.accept()[0].close()
            self.configure([sys.executable, "-c", f"""
import socket, sys
try:
    socket.create_connection({address!r}, timeout=2).close()
except PermissionError:
    sys.exit(73)
"""])
            result = execution.run_gate(self.root, "example", "T1", "check")
            self.assertEqual(73, result["exitCode"])
            self.assertEqual("FAIL", result["result"])
            self.assertEqual("denied", result["network"])

    def test_disposable_staging_database_is_unchanged_and_secrets_are_absent(self):
        import sqlite3
        from contextlib import closing
        from state import execution
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / "staging.db"
            with closing(sqlite3.connect(database)) as db:
                db.execute("CREATE TABLE sample(value)")
                db.execute("INSERT INTO sample VALUES (42)")
                db.commit()
            self.configure([sys.executable, "-c", f"""
import os, sqlite3, sys
assert not set(os.environ).intersection(('DATABASE_URL','AWS_SECRET_ACCESS_KEY','OPENAI_API_KEY'))
db = sqlite3.connect({str(database)!r})
assert db.execute('SELECT value FROM sample').fetchone() == (42,)
try:
    db.execute('DELETE FROM sample')
    db.commit()
except sqlite3.OperationalError:
    sys.exit(73)
"""])
            with patch.dict(os.environ, {k:"sample-secret" for k in (
                    "DATABASE_URL","AWS_SECRET_ACCESS_KEY","OPENAI_API_KEY")}):
                result = execution.run_gate(self.root, "example", "T1", "check")
            self.assertEqual(73, result["exitCode"])
            self.assertNotIn("sample-secret", json.dumps(result))
            with closing(sqlite3.connect(database)) as db:
                self.assertEqual([(42,)], db.execute("SELECT * FROM sample").fetchall())

    def test_rel02_persistent_failure_stops_without_another_process(self):
        from state import execution
        self.configure([sys.executable, "-c", "raise SystemExit(4)"])
        execution.run_gate(self.root, "example", "T1", "check")
        with patch.object(execution.subprocess, "Popen") as launch:
            # Git identity reads use subprocess.run; do not mock them along with launch.
            with patch.object(execution, "identity", return_value={}), patch.object(execution, "git", return_value=str(self.root / '.git')):
                with self.assertRaisesRegex(ValueError, "NO_PROGRESS"):
                    execution.run_gate(self.root, "example", "T1", "check")
        launch.assert_not_called()

    def test_rel03_checkpoint_detects_stale_source_without_reverting(self):
        from state import execution
        checkpoint = execution.checkpoint(self.root, "example", "T1", ["source.txt"], ["review"])
        self.assertEqual("T1", checkpoint["task"])
        self.assertIn("spec.md", " ".join(checkpoint["references"]))
        self.source.write_text("uncommitted work\n")
        resumed = execution.recover(self.root, "example")
        self.assertEqual("SOURCE_CHANGED", resumed["status"])
        self.assertEqual("uncommitted work\n", self.source.read_text())

    def test_rel03_checkpoint_reconciles_changed_state(self):
        from state import execution
        execution.checkpoint(self.root, "example", "T1", ["source.txt"], [])
        self.assertEqual("READY", execution.recover(self.root, "example")["status"])
        state = state_tool.load("example")
        state["blocker"] = "operator action required"
        state_tool.save("example", state)
        self.assertEqual("STATE_CHANGED", execution.recover(self.root, "example")["status"])

    def test_rel03_invalid_checkpoint_is_rejected_by_state_validation(self):
        state = state_tool.load("example")
        state["checkpoint"] = {}
        self.assertTrue(any("checkpoint" in error for error in state_tool.validate_state(state)))

    def test_rel02_out_of_scope_writes_are_denied(self):
        from state import execution
        self.configure([sys.executable, "-c", "from pathlib import Path; Path('other.txt').write_text('damage')"])
        self.assertEqual("FAIL", execution.run_gate(self.root, "example", "T1", "check")["result"])
        self.assertFalse((self.root / "other.txt").exists())

    def test_rel02_edit_during_recording_cannot_reuse_pass_for_untested_source(self):
        from state import execution
        self.configure()
        original = state_tool.command_gate
        before = state_tool.source_fingerprint(["source.txt"])
        def edit_before_record(*args, **kwargs):
            self.source.write_text("concurrent edit\n")
            return original(*args, **kwargs)
        with patch.object(state_tool, "command_gate", side_effect=edit_before_record):
            result = execution.run_gate(self.root, "example", "T1", "check")
        self.assertEqual(before, result["sourceFingerprint"])
        state = state_tool.load("example")
        current = state_tool.source_fingerprint(["source.txt"])
        current_key = state_tool.gate_fingerprint("T1", "focused-tests", result["command"],
                                                ["source.txt"], current, role="developer")
        self.assertNotIn(current_key, state["tasks"]["T1"]["convergence"]["gateLedger"])

    def test_rel06_hook_reentrancy_blocks(self):
        from state import execution
        self.configure()
        with patch.dict(os.environ, {"AGENT_FRAMEWORK_GATE_ACTIVE": "1"}):
            with self.assertRaisesRegex(ValueError, "REENTRANT"):
                execution.run_gate(self.root, "example", "T1", "check")


if __name__ == "__main__":
    unittest.main()
