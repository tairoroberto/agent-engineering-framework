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

    def test_rank_based_roles_and_opt_ins(self):
        for complexity, risk, options, roles in (
            ("low", "low", {}, {"engineer"}),
            ("medium", "low", {}, {"engineer", "reviewer"}),
            ("low", "medium", {}, {"engineer", "reviewer"}),
            ("low", "low", {"review": True}, {"engineer", "reviewer"}),
            ("medium", "low", {"qa": True}, {"engineer", "reviewer", "qa"}),
            ("low", "high", {"qa": False}, {"engineer", "reviewer", "qa"}),
            ("critical", "low", {"qa": False}, {"engineer", "reviewer", "qa"}),
        ):
            with self.subTest(complexity=complexity, risk=risk, options=options):
                state = plan(dict(self.data, complexity=complexity, risk=risk, **options), "a")
                self.assertEqual(set(state["models"]), roles)
                self.assertEqual("design" in status(state, "a")["pending"], "qa" in roles)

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

    def test_compact(self):
        import runpy
        kit=runpy.run_path(str(ENGINE.parents[1]/"bin/agent-kit"))
        models={name:"openai/"+name for name in ("engineer","reviewer","qa")}
        templates=kit["harness_templates"]("opencode",compact=models,allowed_providers=["openai"],
                                          extra_models=[dict(id="openai/extra",provider="openai")]*50)
        self.assertEqual(sorted(k for k in templates if k.startswith("agents/")),
                         ["agents/engineer.md","agents/qa.md","agents/reviewer.md"])
        for role in ("qa","reviewer"):
            self.assertIn("edit: deny",templates["agents/"+role+".md"])
        self.assertIn("agent: engineer",kit["managed_command"]("feature","test",compact=True))
        with self.assertRaises(SystemExit):
            kit["compact_models"](dict(harnesses=["opencode"],engineer={"models":models},
                                       orchestrator_model="openai/engineer"), {"harnesses":{}})

    def test_local_learning(self):
        from state.engineer_runtime import learn
        state={"events":[{"digest":"abc"}]}
        candidate=dict(note="Check constructors before dependency injection",scope="profile",evidence="abc")
        learn(state,candidate)
        learn(state,candidate)
        self.assertEqual(state["candidates"],[candidate])
        with self.assertRaises(ValueError):
            learn(state,dict(candidate,evidence="wrong"))

    def test_latest_qa_exit_required(self):
        import sqlite3
        from unittest.mock import patch
        from state.engineer_runtime import receipt
        Path("opencode").mkdir()
        db=sqlite3.connect("opencode/opencode.db")
        db.executescript("""
        CREATE TABLE session_v2(id,directory,idle_outcome);
        CREATE TABLE session_message(id,session_id,type,seq,data);
        CREATE TABLE session_part(session_id,message_id,type,time_created,ordinal,data);
        """)
        db.execute("INSERT INTO session_v2 VALUES ('q',?,'succeeded')",(str(Path.cwd()),))
        model={"model":{"providerID":"p","id":"m"},"agent":"qa","finish":"stop"}
        db.execute("INSERT INTO session_message VALUES ('a','q','assistant',1,?)",(json.dumps(model),))
        response=dict(text="PASS abc def",messageID="a")
        db.execute("INSERT INTO session_part VALUES ('q','a','text',4,1,?)",(json.dumps(response),))
        Path("stream").write_text(json.dumps(dict(sessionID="q",type="text",part=response,timestamp=1)))
        Path("green").write_text(json.dumps(dict(command=["run"])))
        state=dict(models={"qa":"p/m"},cases={"change":"test_x"},events=[dict(stage="tests",source="abc",evidence="green")])
        data=dict(stage="qa",stream="stream",source="abc",suite="def",suitePath="suite")
        with patch.dict(os.environ,{"XDG_DATA_HOME":str(Path.cwd())}):
            for code in (0,1):
                tool={"name":"shell","state":{"input":{"command":"run"},"status":"completed",
                      "metadata":{"exit":code},"content":[{"text":"✓ test_x"}]}}
                db.execute("INSERT INTO session_part VALUES ('q','a','tool',?,1,?)",(2+code,json.dumps(tool)))
                db.commit()
                if code:
                    with self.assertRaisesRegex(ValueError,"last independent"):
                        receipt(state,data,"abc",Path.cwd())
                else:
                    self.assertEqual(receipt(state,data,"abc",Path.cwd())["result"],"pass")
        db.close()

    def test_pest_single_failure(self):
        log = "FAIL Tests\\Feature\n ⨯ it student creates account\n FAILED Test\n Expected 201 got 401\n Tests: 1 failed (1 assertions)"
        acceptance.verify_red("student creates account","Expected 201 got 401",log,False)
        for altered in (log.replace("1 failed","2 failed"),log.replace(" FAILED"," ⨯ it another case\n FAILED"),
                        log.replace("FAILED Test","FAILED Test\n Tests: 1 failed")):
            for filtered in (False, True):
                with self.assertRaises(ValueError):
                    acceptance.verify_red("student creates account","Expected 201 got 401",altered,filtered)
