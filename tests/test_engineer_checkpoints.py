import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from state import acceptance, engineer


class Checkpoints(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.work = self.root / "author"
        self.git("init")
        (self.root / "tracked").write_text("base")
        self.git("add", "tracked")
        self.git("-c", "user.name=T", "-c", "user.email=t@example.org", "commit", "-m", "base")
        self.git("worktree", "add", "--detach", str(self.work))
        self.test_dir = self.root / ".agent-managed/frozen"
        self.test_dir.mkdir(parents=True)
        (self.test_dir / "cases").write_text("fixture")
        cases = "change negative invariant regression rollback concurrency contract".split()
        plan = dict(complexity="high", risk="high", symbols=["Api"], models=dict(engineer="w", qa="q", reviewer="r"),
                    matrix={k:dict(expected=k,test="test_"+k) for k in cases}, independentCount=1,
                    independentIds=[["", "case"]], gates=dict(independent=["run", str(self.test_dir), "{report}"]),
                    decisions=dict(change=dict(state="new", input="valid", preserve="name")))
        result = self.cli("start", data=plan)
        receipt = dict(stage="design", source=result["source"], result="pass", findings="challenge",
                       session="qa", model="q", tokens=37, cached=65, suite=acceptance.suite_hash(self.test_dir))
        self.receipt = self.root / ".agent-managed/design"
        self.receipt.write_text(json.dumps(receipt))
        self.cli("record", data=dict(receipt, evidence=str(self.receipt), suitePath=str(self.test_dir)))
        (self.work / "binary").write_bytes(b"\0payload")
        self.git("add", "binary", cwd=self.work)

    def git(self, *args, cwd=None):
        return subprocess.check_output(["git", *args], cwd=cwd or self.root, stderr=subprocess.PIPE)

    def cli(self, *args, data=None, fail=False, cwd=None, feature="task"):
        p = subprocess.run([sys.executable, "-B", engineer.__file__, feature, *args],
                           cwd=cwd or self.work, text=True, capture_output=True, input=json.dumps(data))
        self.assertEqual(p.returncode == 0, not fail, p.stderr or p.stdout)
        return p.stderr if fail else json.loads(p.stdout)

    def test_loss_and_recovery(self):
        saved = self.cli("checkpoint")
        self.assertEqual(saved, self.cli("checkpoint"))
        self.git("worktree", "remove", "--force", str(self.work))
        self.receipt.unlink()
        shutil.rmtree(self.test_dir)
        restored = self.cli("recover", saved["checkpoint"], cwd=self.root)
        self.assertEqual((restored["tokens"], restored["cached"], restored["next"]), (37, 65, "tests"))
        self.assertEqual((self.root / "binary").read_bytes(), b"\0payload")
        self.assertEqual(self.git("diff"), b"")
        self.assertTrue(self.cli("handoff", cwd=self.root)["fullReview"])
        self.assertIn("fresh", self.cli("recover", saved["checkpoint"], cwd=self.root, fail=True))
        self.cli("checkpoint", cwd=self.root)

    def test_refuse_unsafe_or_partial_state(self):
        self.assertIn("digest", self.cli("recover", "../", fail=True))
        saved = self.cli("checkpoint")
        (self.root / "tracked").write_text("mine")
        self.assertIn("stage all", self.cli("recover", saved["checkpoint"], cwd=self.root, fail=True))
        self.assertEqual((self.root / "tracked").read_text(), "mine")
        (Path(saved["path"]) / "index.patch").write_text("tampered")
        self.assertIn("damaged", self.cli("recover", saved["checkpoint"], cwd=self.root, fail=True))
        (self.work / "untracked").write_text("new")
        self.assertIn("stage all", self.cli("checkpoint", fail=True))
        (self.work / "untracked").unlink()
        (self.work / "tracked").write_text("unstaged")
        self.assertIn("stage all", self.cli("checkpoint", fail=True))
        (self.work / "tracked").write_text("base")
        self.receipt.write_text("tampered")
        self.assertIn("stale receipt", self.cli("checkpoint", fail=True))
        (self.work / ".env").write_text("private")
        self.git("add", "-f", ".env", cwd=self.work)
        self.assertIn("credentials", self.cli("checkpoint", fail=True))

    def test_recreate_configuration_without_copying_it(self):
        (self.work / ".agent-framework.toml").write_text("local setting")
        saved = self.cli("checkpoint")
        self.assertNotIn("local setting", (Path(saved["path"]) / "manifest.json").read_text())
        self.git("worktree", "remove", "--force", str(self.work))
        self.assertIn("configuration", self.cli("recover", saved["checkpoint"], cwd=self.root, fail=True))
        self.assertFalse((self.root / "binary").exists())
        (self.root / ".agent-framework.toml").write_text("local setting")
        status = self.cli("recover", saved["checkpoint"], cwd=self.root)
        self.assertEqual(saved["source"], status["source"])

    def test_base_mismatch(self):
        saved = self.cli("checkpoint")
        self.git("-c", "user.name=T", "-c", "user.email=t@example.org", "commit", "--allow-empty", "-m", "next")
        self.assertIn("wrong feature or base", self.cli("recover", saved["checkpoint"], cwd=self.root, fail=True))
        self.assertFalse((self.root / "binary").exists())

    def test_identical_green_requires_new_capture_and_gates(self):
        # Use a second isolated delivery with a deterministic test command.
        def cli(*args, **kwargs):
            return self.cli(*args, feature="low", **kwargs)
        cmd = [sys.executable, "-c", "print('✓ works')"]
        plan = dict(complexity="low", risk="low", models=dict(engineer="w"),
                    matrix=dict(change=dict(expected="ok", test="works")), gates=dict(unit=cmd))
        src = cli("start", data=plan)["source"]
        green = self.root / ".agent-managed/green"
        red = self.root / ".agent-managed/red"
        red.write_text(json.dumps(dict(command=cmd, source="old", exit=1, output="FAIL works broken")))
        green.write_text(json.dumps(cli("capture", *cmd)))
        event = dict(stage="tests", session="writer", model="w", tokens=7, cached=4, source=src,
                     evidence=str(green), redOrMutation=str(red), failure="broken", failedCase="change",
                     result="pass", verified=dict(change="works"))
        cli("record", data=event)
        self.assertTrue(cli("gate", "unit", *cmd)["passed"])
        saved = cli("checkpoint")
        self.git("worktree", "remove", "--force", str(self.work))
        self.work = self.root
        result = cli("recover", saved["checkpoint"])
        self.assertEqual(result["pending"], ["tests", "gate:unit"])
        cli("record", data=event, fail=True)
        green.write_text(json.dumps(cli("capture", *cmd)))
        self.assertEqual(cli("record", data=event)["tokens"], 14)
        self.assertTrue(cli("gate", "unit", *cmd)["passed"])

    def test_open_decisions_survive_without_reopening_resolved_ones(self):
        question = dict(source="s", stage="reviewer", result="decision_required")
        answer = dict(question, result="pass")
        self.assertEqual(acceptance.active_events(dict(events=[question], revalidateFrom=1)), [question])
        self.assertEqual(acceptance.active_events(dict(events=[question, answer], revalidateFrom=2)), [])
