import json
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

from state.engineer import fingerprint, plan, record, status

CASES = dict(AC1="test_login", negative="test_wrong_owner", regression="test_existing")
MODELS = dict(engineer="sol", qa="luna", reviewer="terra")


class Delivery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = dict(risk="high", complexity="low", models=MODELS, cases=CASES)
        self.state = plan(self.data, "a")

    def event(self, stage, **values):
        role = {"design": "qa", "tests": "engineer"}.get(stage, stage)
        event = dict(stage=stage, model=MODELS[role], session=role, tokens=10, cached=3,
                     result="pass", evidence="log", findings="checked", source="a" if stage == "design" else "b",
                     verified=CASES, redOrMutation="failed before change", suite="0"*64)
        event.update(values)
        log = self.root / stage
        if stage == "tests":
            red = self.root / "red"
            red.write_text(json.dumps(dict(command=["test"],exit=1,output="wrong owner")))
            log.write_text(json.dumps(dict(command=["test"],exit=0,output=event.get("output","test_login ... ok\ntest_wrong_owner ... ok\n✓ test_existing"),source="b")))
            event.update(failure="wrong owner")
            if event["redOrMutation"]:
                event["redOrMutation"] = str(red)
        else:
            log.write_text(json.dumps(dict(event, result=event.get("reported",event["result"]))))
        event["evidence"] = str(log)
        return record(self.state, event, event["source"])

    def test_low_requires_test(self):
        self.state = plan(dict(self.data, risk="low"), "a")
        self.assertEqual(status(self.state, "a")["pending"], ["tests"])
        self.assertTrue(self.event("tests")["passed"])

    def test_medium_requires_reviewer(self):
        self.state = plan(dict(self.data, risk="medium"), "a")
        self.assertEqual(self.event("tests")["pending"], ["reviewer"])
        self.assertTrue(self.event("reviewer")["passed"])

    def test_missing_scenarios(self):
        with self.assertRaises(ValueError):
            plan(dict(self.data, cases={"A":"test"}), "a")

    def test_high_gates(self):
        with self.assertRaises(ValueError):
            self.event("tests")
        with self.assertRaises(ValueError):
            self.event("design", source="b")
        self.event("design")
        with self.assertRaises(ValueError):
            self.event("tests", verified={})
        with self.assertRaises(ValueError):
            self.event("tests", redOrMutation="")
        self.event("tests")
        with self.assertRaises(ValueError):
            self.event("reviewer", session="engineer")
        with self.assertRaises(ValueError):
            self.event("qa", suite="1"*64)
        self.event("reviewer")
        receipt = self.event("qa")
        self.assertTrue(receipt["passed"])
        self.assertEqual((receipt["tokens"], receipt["cached"]), (40,12))
        self.assertFalse(status(self.state,"c")["passed"])
        self.assertFalse(self.event("qa", result="fail")["passed"])

    def test_duplicate_and_writer_switch(self):
        self.event("design")
        self.event("tests")
        with self.assertRaisesRegex(ValueError,"duplicate"):
            self.event("tests")
        with self.assertRaisesRegex(ValueError,"writer changed"):
            self.event("tests",session="second")

    def test_reject_empty_suite_conflicting_report_and_same_revision(self):
        self.event("design")
        with self.assertRaises(ValueError):
            self.event("tests",output="Ran 0 tests")
        with self.assertRaisesRegex(ValueError,"missing PASS"):
            self.event("tests",output="test_login ... ok\ntest_wrong_owner ... skipped\n✓ test_existing")
        self.event("tests")
        with self.assertRaisesRegex(ValueError, "receipt mismatch"):
            self.event("reviewer",reported="fail",findings="tests passed")
        self.event("reviewer",result="fail")
        with self.assertRaisesRegex(ValueError, "revision required"):
            self.event("reviewer")

    def test_codex_meter(self):
        log = self.root / "session.jsonl"
        log.write_text(json.dumps(dict(type="turn.completed",usage=dict(input_tokens=30,
                       cached_input_tokens=20,output_tokens=2))))
        result = self.event("design",meter="codex",jsonl=str(log))
        self.assertEqual((result["tokens"],result["cached"]),(12,20))

        log.write_text(log.read_text() + "\n" + log.read_text())
        self.event("tests")
        self.event("reviewer")
        total = self.event("qa",meter="codex",jsonl=str(log))
        self.assertEqual((total["tokens"],total["cached"]),(44,46))

    def test_budget(self):
        self.assertTrue(self.event("design", tokens=650000)["stop"])
        with self.assertRaises(ValueError):
            self.event("tests")

    def test_generated_primary(self):
        kit = runpy.run_path(str(Path(__file__).resolve().parents[1] / "bin/agent-kit"))
        render = kit["harness_templates"]
        self.assertEqual(json.loads(render("opencode")["opencode.json"])["default_agent"], "engineer")
        for harness in ("codex", "copilot", "opencode"):
            self.assertTrue(any("agents/engineer.md" in v for k,v in render(harness).items() if "engineer" in k))

    def test_real_untracked_test_and_staged_change(self):
        with tempfile.TemporaryDirectory() as folder:
            import contextlib
            with contextlib.chdir(folder):
                def git(*args):
                    subprocess.run(["git", *args], check=True, capture_output=True)
                git("init")
                git("-c","user.email=a@example.org","-c","user.name=A","commit","--allow-empty","-m","base")
                base = fingerprint()
                Path("test").write_text("RED")
                red = fingerprint()
                self.assertNotEqual(red,base)
                git("add","test")
                staged = fingerprint()
                self.assertNotEqual(staged,base)
                Path("test").write_text("GREEN")
                self.assertNotEqual(staged,fingerprint())
                before = fingerprint()
                Path("test").write_text("OTHER")
                git("add","test")
                Path("test").write_text("GREEN")
                self.assertNotEqual(before, fingerprint())
