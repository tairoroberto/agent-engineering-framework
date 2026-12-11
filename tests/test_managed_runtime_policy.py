import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def git(root, *args, check=True, **kwargs):
    return subprocess.run(
        ["git", *args], cwd=root, check=check, capture_output=True, text=True, **kwargs
    )


class ManagedRuntimePolicyTests(unittest.TestCase):
    def fixture(self):
        directory = tempfile.TemporaryDirectory()
        root = Path(directory.name)
        git(root, "init", "-q")
        git(root, "config", "user.email", "test@example.invalid")
        git(root, "config", "user.name", "Runtime Policy Test")
        (root / ".gitignore").write_text(
            (ROOT / ".gitignore").read_text(encoding="utf-8"), encoding="utf-8"
        )
        return directory, root

    def test_runtime_is_ignored_but_managed_assets_remain_trackable(self):
        directory, root = self.fixture()
        with directory:
            runtime = root / ".agent-managed/runtime/proposals/plan.json"
            managed = root / ".agent-managed/agent-engineering-framework/core/policy.md"
            runtime.parent.mkdir(parents=True)
            managed.parent.mkdir(parents=True)
            runtime.write_text('{"local": true}\n', encoding="utf-8")
            managed.write_text("managed source\n", encoding="utf-8")

            ignored = git(root, "check-ignore", "--stdin", input=".agent-managed/runtime/proposals/plan.json\n")
            self.assertEqual(ignored.stdout.strip(), ".agent-managed/runtime/proposals/plan.json")
            self.assertEqual(
                git(root, "check-ignore", "--stdin", check=False, input=".agent-managed/agent-engineering-framework/core/policy.md\n").stdout,
                "",
            )

    def test_inventory_detects_forced_runtime_tracking_without_reading_contents(self):
        directory, root = self.fixture()
        with directory:
            runtime = root / ".agent-managed/runtime/decision-audit.jsonl"
            runtime.parent.mkdir(parents=True)
            runtime.write_text("secret-like payload\n", encoding="utf-8")
            git(root, "add", "-f", ".agent-managed/runtime/decision-audit.jsonl")

            tracked = git(root, "ls-files", "-z", "--", ".agent-managed/runtime").stdout
            paths = tracked.split("\0")
            self.assertEqual(paths[:-1], [".agent-managed/runtime/decision-audit.jsonl"])
            self.assertNotIn("secret-like payload", tracked)

    def test_framework_index_has_no_tracked_runtime_files_when_git_is_available(self):
        inventory = git(
            ROOT,
            "ls-files",
            "-z",
            "--",
            ".agent-managed/runtime",
            check=False,
        )
        if inventory.returncode != 0:
            self.skipTest("framework checkout is not a Git worktree")

        paths = inventory.stdout.split("\0")
        self.assertEqual(paths, [""])


if __name__ == "__main__":
    unittest.main()
