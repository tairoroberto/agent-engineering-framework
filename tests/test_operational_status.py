"""Acceptance checks for deterministic, non-mutating operational visibility."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from state import operational_status as status


class OperationalStatusTest(unittest.TestCase):
    def git(self, root, *args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

    def test_worktree_commits_dirty_files_and_evidence_are_preserved(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.git(root, "init", "-b", "main")
            self.git(root, "config", "user.email", "test@example.invalid")
            self.git(root, "config", "user.name", "Test")
            (root / "file").write_text("base")
            self.git(root, "add", "file")
            self.git(root, "commit", "-m", "base")
            self.git(root, "checkout", "-b", "delivery")
            (root / "file").write_text("delivery")
            self.git(root, "commit", "-am", "delivery")
            sha = self.git(root, "rev-parse", "HEAD")
            self.git(root, "mv", "file", "renamed file")
            path = root / ".specs/features/f/state.json"
            path.parent.mkdir(parents=True)
            payload = {"tasks": {"T1": {"status": "passed", "complexity": "LOW", "risk": "LOW",
                "reviewIteration": 1, "convergence": {"gateLedger": {"abc": {"result": "PASS", "gateId": "g"}}}},
                "T2": {"status": "blocked", "risk": "HIGH", "complexity": "MEDIUM"}}}
            path.write_text(json.dumps(payload))
            before = self.git(root, "status", "--porcelain")
            with mock.patch.object(status, "processes", return_value={"availability": "unknown", "items": []}):
                report = status.collect(root, {})
            self.assertEqual(before, self.git(root, "status", "--porcelain"))
            self.assertEqual(json.loads(path.read_text()), payload)
            self.assertEqual(report["counts"]["completed"], 1)
            self.assertEqual(report["counts"]["blocked"], 1)
            self.assertEqual(next(b for b in report["branches"] if b["name"] == "delivery")["pendingCommits"], [sha])
            tree = report["worktrees"][0]
            rename = next(c for c in tree["changes"] if c["status"] == "R ")
            self.assertEqual((rename["path"], rename["originalPath"]), ("renamed file", "file"))
            self.assertEqual(tree["validations"][0]["current"], "unverified")
            self.assertIn("blocked", status.render(report))

    def test_verified_implementation_is_distinct_from_acceptance(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            path = root / ".specs/features/demo/state.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({
                "tasks": {"T1": {"status": "blocked", "reviewIteration": 2, "convergence": {
                    "developerClosure": {"status": "VERIFIED"},
                    "reviewFindings": [{"severity": "MAJOR"}, {"severity": "MINOR"}]}}},
                "gates": {"reviewer-T1": {"result": "FAIL"}}}))
            task = status.evidence(root, Path(".specs/features"))["tasks"][0]
            self.assertEqual(task["status"], "blocked")
            self.assertEqual(task["recordedClosure"], "VERIFIED")
            self.assertEqual(task["recordedReview"], "FAIL")
            self.assertEqual(task["blockingFindings"], 1)

    def test_missing_worktree_and_denied_process_listing_are_unknown(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            missing = root / "missing tree"
            def git_result(_root, *args):
                if args[0] == "worktree":
                    return f"worktree {missing}\0HEAD abc\0branch refs/heads/main\0prunable absent\0\0"
                return "main abc\n" if args[0] == "for-each-ref" else ""
            with mock.patch.object(status, "git", side_effect=git_result), mock.patch.object(
                    status.subprocess, "run", side_effect=PermissionError):
                report = status.collect(root, {})
            self.assertFalse(report["worktrees"][0]["available"])
            self.assertIn("dirty=unknown validations=unknown", status.render(report))
            self.assertEqual(report["processes"]["availability"], "unknown")
            self.assertEqual(report["tokens"]["availability"], "unknown")

    def test_invalid_state_is_reported_and_unsafe_state_path_rejected(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            path = root / "custom/f/state.json"
            path.parent.mkdir(parents=True)
            path.write_text("broken")
            self.assertEqual(len(status.evidence(root, Path("custom"))["errors"]), 1)
            with self.assertRaises(ValueError):
                status.collect(root, {"path": "../outside"})

    def test_modes_preserve_classification_and_risk_floor(self):
        for complexity, risk, expected in [("LOW", "LOW", "FAST"), ("HIGH", "LOW", "STANDARD"),
                ("LOW", "HIGH", "CRITICAL"), ("HIGH", "CRITICAL", "CRITICAL"), (None, None, "UNKNOWN")]:
            self.assertEqual(status.execution_mode({"complexity": complexity, "risk": risk}), expected)

    def test_cli_json_is_read_only_and_retains_human_status_header(self):
        cli = Path(__file__).resolve().parents[1] / "bin/agent-kit"
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.git(root, "init", "-b", "main")
            manifest = root / ".agent-framework.toml"
            manifest.write_text('framework_version = "1"\nprofile = "generic"\nharnesses = ["codex"]\n')
            before = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            import sys
            result = subprocess.run([sys.executable, str(cli), "--root", raw, "status", "--json"],
                                    capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["kind"], "OperationalStatus")
            self.assertEqual(report["tokens"]["availability"], "unknown")
            self.assertIsNone(report["integrationTarget"])
            human = subprocess.check_output([sys.executable, str(cli), "--root", raw, "status"], text=True)
            self.assertIn("FRAMEWORK:", human)
            self.assertIn("NEXT:", human)
            after = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertEqual(before, after)

    def test_optional_invalid_receipt_preserves_valid_usage_and_both_status_formats(self):
        import sys
        from state import activity

        cli = Path(__file__).resolve().parents[1] / "bin/agent-kit"
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            receipts = root / activity.RECEIPTS
            receipts.parent.mkdir(parents=True)
            valid = {"model": "fixture/model", "inputTokens": 12, "outputTokens": 3,
                     "costMicrounits": 7, "role": "developer", "result": "PASS"}
            (root / ".agent-framework.toml").write_text(
                'framework_version = "1"\nprofile = "generic"\nharnesses = ["codex"]\n')
            receipts.write_text("null\n" + json.dumps(valid) + "\n")
            usage = activity.usage_report(root)
            self.assertEqual(usage["models"]["fixture/model"]["inputTokens"], 12)
            self.assertEqual(usage["models"]["fixture/model"]["outputTokens"], 3)
            self.assertEqual(usage["models"]["fixture/model"]["runs"], 1)
            self.assertEqual(usage["invalidEntries"], 1)
            self.assertTrue(usage["tokensUnknown"])
            self.assertTrue(usage["costUnknown"])
            args = [sys.executable, str(cli), "--root", raw, "status"]
            report = json.loads(subprocess.check_output([*args, "--json"], text=True))
            self.assertEqual(report["tokens"]["models"]["fixture/model"]["outputTokens"], 3)
            self.assertTrue(report["tokens"]["partial"])
            self.assertEqual(report["tokens"]["invalidEntries"], 1)
            self.assertIn("TOKEN COVERAGE: partial/unknown", subprocess.check_output(args, text=True))


if __name__ == "__main__":
    unittest.main()
