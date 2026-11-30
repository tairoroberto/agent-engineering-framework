"""QA can inspect scoped evidence without general shell access."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from unittest.mock import patch

from state.qa_checks import check, scoped_paths
from state import routing

ROOT = Path(__file__).resolve().parents[1]
kit = SourceFileLoader("kit_qa_checks", str(ROOT / "bin/agent-kit")).load_module()


class QaChecksTests(unittest.TestCase):
    def test_json_parses_all_files_and_rejects_invalid_json(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "one.json").write_text('{"valid": true}')
            (root / "two.json").write_text('{"invalid":}')
            self.assertEqual("PASS", check(root, "json", ["one.json"])["result"])
            with self.assertRaises(json.JSONDecodeError):
                check(root, "json", ["one.json", "two.json"])

    def test_paths_cannot_escape_scope_or_use_git_pathspec_magic(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "outside").symlink_to(root.parent)
            for path in ("../secret", "/tmp/secret", ".git/config", "outside/secret"):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    scoped_paths(root, [path])
            with self.assertRaises(ValueError):
                scoped_paths(root, [])
            with patch("state.qa_checks.subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
                check(root, "diff", [":(glob)**"])
                command = run.call_args.args[0]
                self.assertIn("--literal-pathspecs", command)
                self.assertIn("--no-ext-diff", command)
                self.assertIn("--no-textconv", command)
                self.assertEqual(":(glob)**", command[-1])

    def test_diff_contains_only_requested_file_and_does_not_mutate_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout
            git("init")
            for name in ("owned", "other"):
                (root / name).write_text("before\n")
            git("add", ".")
            git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "baseline")
            for name in ("owned", "other"):
                (root / name).write_text("after\n")
            before = git("diff")
            result = check(root, "diff", ["owned"])
            self.assertIn("+after", result["diff"])
            self.assertNotIn("b/other", result["diff"])
            self.assertFalse(result["truncated"])
            self.assertEqual(before, git("diff"))

    def test_unknown_class_fails_before_recovery_and_lists_valid_classes(self):
        with patch.object(routing, "load_harness_mapping", return_value={}), patch.object(routing, "recovery_candidates") as recover:
            with self.assertRaisesRegex(ValueError, "UNKNOWN_MAPPING_CLASS.*independent-reviewer"):
                routing.resolve_mapping_class("opencode", "reviewClasses", "reviewer")
            recover.assert_not_called()

    def test_qa_adapter_grants_only_restricted_helper_commands(self):
        permissions = kit.qa_gate_permissions("flutter")
        self.assertIn('qa_checks.py diff *": allow', permissions)
        self.assertIn('qa_checks.py json *": allow', permissions)
        self.assertNotIn('"python3 *": allow', permissions)
        self.assertNotIn('"git diff*": allow', permissions)
