import fcntl
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from state import worktrees


class WorktreeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "repository"
        self.root.mkdir()
        self.git("init", "-q")
        (self.root / "source.txt").write_text("original\n")
        self.git("add", "source.txt")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "initial")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True,
                              text=True, check=True).stdout.strip()

    def create(self, task="T1", **kwargs):
        return worktrees.create(self.root, "feature", task, owner="developer", run_id="run-1",
                                scope=kwargs.pop("scope", [f"src/{task}/"]), **kwargs)

    def test_rel04_two_independent_worktrees_and_capacity(self):
        first = self.create()
        second = self.create("T2")
        self.assertNotEqual(first["path"], second["path"])
        self.assertEqual(first, self.create())
        with self.assertRaisesRegex(ValueError, "CAPACITY"):
            self.create("T3")
        self.assertEqual(2, len(worktrees.inspect(self.root)))

    def test_rel04_owned_path_and_external_resource_conflicts(self):
        self.create(scope=["src/shared"], resources=["android-emulator"])
        with self.assertRaisesRegex(ValueError, "CONFLICT"):
            self.create("T2", scope=["src/shared/nested"])
        with self.assertRaisesRegex(ValueError, "RESOURCE"):
            self.create("T2", resources=["android-emulator"])

    def test_rel04_dirty_worktree_is_never_removed(self):
        value = self.create()
        pending = Path(value["path"]) / "pending.txt"
        pending.write_text("keep this work\n")
        with self.assertRaisesRegex(ValueError, "DIRTY"):
            worktrees.release(self.root, "feature", "T1", owner="developer", run_id="run-1")
        self.assertEqual("keep this work\n", pending.read_text())

    def test_rel04_clean_base_worktree_can_be_explicitly_released(self):
        value = self.create()
        worktrees.release(self.root, "feature", "T1", owner="developer", run_id="run-1")
        self.assertFalse(Path(value["path"]).exists())
        self.assertEqual([], worktrees.inspect(self.root))
        self.assertTrue(Path(self.create()["path"]).is_dir())

    def test_rel04_common_directory_leases_apply_from_other_worktree(self):
        first = self.create(resources=["ios-simulator"])
        with self.assertRaisesRegex(ValueError, "RESOURCE"):
            worktrees.create(Path(first["path"]), "feature", "T2", owner="developer",
                             run_id="run-2", scope=["other/"], resources=["ios-simulator"])

    def test_rel04_restarted_inspection_detects_missing_tree_without_releasing_lease(self):
        value = self.create()
        self.git("worktree", "remove", value["path"])
        records = worktrees.inspect(self.root)
        self.assertEqual("MISSING", records[0]["health"])
        self.assertEqual(1, len(records))

    def test_rel04_reject_scope_traversal_and_changed_identity(self):
        with self.assertRaisesRegex(ValueError, "scope"):
            self.create(scope=["../other"])
        self.create()
        with self.assertRaisesRegex(ValueError, "IDENTITY"):
            worktrees.create(self.root, "feature", "T1", owner="other", run_id="other",
                             scope=["src/T1/"])

    def test_rel04_wrong_owner_cannot_release(self):
        value = self.create()
        with self.assertRaisesRegex(ValueError, "IDENTITY"):
            worktrees.release(self.root, "feature", "T1", owner="other", run_id="run-2")
        self.assertTrue(Path(value["path"]).is_dir())

    def test_rel04_interrupted_creation_keeps_resource_reserved(self):
        original = worktrees.git
        def interrupted(root, *args, **kwargs):
            if args[:2] == ("worktree", "add"):
                raise ValueError("simulated crash")
            return original(root, *args)
        with patch.object(worktrees, "git", side_effect=interrupted):
            with self.assertRaisesRegex(ValueError, "simulated crash"):
                self.create(resources=["emulator"])
        self.assertEqual("RECOVERY_REQUIRED", worktrees.inspect(self.root)[0]["health"])
        with self.assertRaisesRegex(ValueError, "RESOURCE"):
            self.create("T2", resources=["emulator"])
        worktrees.release(self.root, "feature", "T1", owner="developer", run_id="run-1")
        self.assertEqual([], worktrees.inspect(self.root))
        self.assertEqual("active", self.create("T2", resources=["emulator"])["lifecycle"])

    def test_surviving_git_child_keeps_registry_locked(self):
        original = subprocess.run
        children = []
        def interrupt(command, **kwargs):
            if "add" in command and "worktree" in command:
                children.append(subprocess.Popen(
                    [sys.executable, "-c", "import sys; sys.stdin.read()"],
                    stdin=subprocess.PIPE, pass_fds=kwargs.get("pass_fds", ())))
                raise ValueError("parent interrupted")
            return original(command, **kwargs)
        try:
            with patch.object(subprocess, "run", side_effect=interrupt):
                with self.assertRaisesRegex(ValueError, "parent interrupted"):
                    self.create()
            with (self.root / ".git/agent-framework-worktrees.lock").open() as lock:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            for child in children:
                child.communicate(timeout=5)
        worktrees.release(self.root, "feature", "T1", owner="developer", run_id="run-1")
        self.assertEqual([], worktrees.inspect(self.root))

    def test_interrupted_release_only_clears_unregistered_missing_tree(self):
        lease = self.create()
        path = Path(lease["path"])
        with worktrees.registry(self.root) as (_, records, persist, _fd):
            records["feature/T1"]["lifecycle"] = "releasing"
            persist()
        with self.assertRaisesRegex(ValueError, "WORKTREE_LEASE_MISMATCH"):
            with worktrees.execution_lease(path, "feature", "T1", "developer", "run-1"):
                self.fail("interrupted lease cannot dispatch")
        moved = path.with_name("moved")
        path.rename(moved)
        with self.assertRaisesRegex(ValueError, "WORKTREE_MISSING"):
            worktrees.release(self.root, "feature", "T1", owner="developer", run_id="run-1")
        moved.rename(path)
        self.git("worktree", "remove", str(path))
        worktrees.release(self.root, "feature", "T1", owner="developer", run_id="run-1")
        self.assertEqual([], worktrees.inspect(self.root))


if __name__ == "__main__":
    unittest.main()
