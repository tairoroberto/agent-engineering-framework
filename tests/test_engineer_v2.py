import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from state import acceptance
from state.engineer import plan, status

ENGINE = Path(__file__).resolve().parents[1] / "state/engineer.py"


class V2(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        old = Path.cwd()
        self.addCleanup(os.chdir, old)
        os.chdir(temp.name)
        for args in (["init"], ["config", "user.name", "A"], ["config", "user.email", "a@example.org"]):
            subprocess.run(["git", *args], check=True, capture_output=True)
        for name, code in [("Api.php","class Api implements Contract"), ("tests/OldTest.php","new Api();"),
                           ("tests/Unit/ArchTest.php","architectural invariant")]:
            path = Path(name)
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(code)
        subprocess.run(["git","add","."],check=True)
        subprocess.run(["git","commit","-m","base"],check=True,capture_output=True)
        keys = "change negative regression contract concurrency rollback invariant".split()
        self.data = dict(complexity="medium", risk="high", symbols=["Api"], gates={"unit":["true"]},
                         matrix={k:dict(test="test_"+k,expected=k) for k in keys},
                         models=dict(engineer="sol", reviewer="terra", qa="luna"))

    def test_impact(self):
        result = plan(self.data,"a")
        self.assertEqual(result["impact"]["tests"]["paths"], ["tests/OldTest.php"])
        self.assertEqual(result["impact"]["architecture"]["count"],1)
        self.assertIn("gate:unit", status(result, "a")["pending"])

    def test_incomplete(self):
        for name in ("concurrency","contract","rollback","invariant","negative"):
            matrix = self.data["matrix"].copy()
            del matrix[name]
            with self.assertRaises(ValueError):
                plan(dict(self.data,matrix=matrix),"a")
        self.data["matrix"]["negative"]=self.data["matrix"]["change"]
        with self.assertRaises(ValueError):
            plan(self.data,"a")

    def test_freeze(self):
        original=acceptance.suite_hash("tests")
        Path("tests/OldTest.php").write_text("pass")
        self.assertNotEqual(original,acceptance.suite_hash("tests"))

    def test_false_green(self):
        for output in ("✓ test_change_extra","test_change ... skipped","printed PASS test_change","✓ test_change test_negative"):
            with self.assertRaises(ValueError):
                acceptance.verify_cases({"one":"test_change","two":"test_negative"},output)

    def test_cli(self):
        def run(action,*args,input=None):
            return subprocess.run([sys.executable,"-B",str(ENGINE),"demo",action,*args],
                                  input=json.dumps(input),text=True,capture_output=True)
        base=run("prepare",input=self.data)
        self.assertEqual(base.returncode,0,base.stderr)
        self.assertNotEqual(run("gate","unit","true").returncode,0)
        self.assertNotEqual(run("capture","true").returncode,0)
        source=json.loads(base.stdout)["source"]
        output=Path(".agent-managed/runtime/design.json")
        event=dict(stage="design",source=source,model="luna",session="q",suite=acceptance.suite_hash("tests"),
                   suitePath="tests",result="pass",tokens=20,cached=10,findings="verified",evidence=str(output))
        output.write_text(json.dumps(event))
        result=run("record",input=event)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertNotEqual(run("gate","unit","false").returncode,0)
        self.assertNotIn("gate:unit",json.loads(run("gate","unit","true").stdout)["pending"])
        Path("tests/OldTest.php").unlink()
        self.assertIn("stale:design",json.loads(run("status").stdout)["pending"])
        self.assertNotEqual(run("capture","true").returncode,0)
        self.assertNotEqual(run("gate","unit","true").returncode,0)

    def test_associated_failure(self):
        for line in ("FAIL test_login_extra missing","FAIL test_login\nFAIL test_other missing"):
            with self.assertRaises(ValueError):
                acceptance.verify_red("test_login","missing",line,False)
        acceptance.verify_red("test_login","missing","⨯ test_login\nmissing\n1 failed",True)
        with self.assertRaises(ValueError):
            acceptance.verify_cases({"a":"test_login"},"PASS: trying test_login")

    def test_complete_low(self):
        from state.engineer import record
        state = plan(dict(self.data,complexity="low",risk="low",gates={},
                          matrix={"change":dict(test="test_login",expected="ok")}),"a")
        Path("red").write_text(json.dumps(dict(exit=1,output="FAIL test_login wrong status",source="a",command=["run"])))
        Path("green").write_text(json.dumps(dict(exit=0,output="✓ test_login",source="b",command=["run"])))
        event = dict(stage="tests",source="b",model="sol",session="s",tokens=12,cached=1,
                     failedCase="change",failure="wrong status",result="pass",verified=state["cases"],
                     evidence="green",redOrMutation="red")
        self.assertTrue(record(state,event,"b")["passed"])
        Path("red").unlink()
        self.assertFalse(status(state,"b")["passed"])
