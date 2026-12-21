import json
from pathlib import Path
import tempfile
import unittest

from state import acceptance, engineer, engineer_runtime


class V3(unittest.TestCase):
    def test_exact_cases(self):
        for output in ("✓ login without proof","✓ login\n- login skipped","✓ login\nlogin ... skipped", "✓ login with data set A\n- login with data set B skipped",
                       "✓ login\n✓ login", "✓ login\n⨯ login"):
            with self.subTest(output=output), self.assertRaises(ValueError):
                acceptance.verify_exact({"change":"login"}, output)
        acceptance.verify_exact({"a":"login[A]", "b":"login[B]"}, "✓ it login[A]  0.02s\n✓ it login[B]  0.01s")

    def test_delivery(self):
        import subprocess, sys
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            def run(*cmd, data=None, fail=False):
                p = subprocess.run(cmd, cwd=root, input=json.dumps(data), text=True, capture_output=True)
                self.assertEqual(p.returncode == 0, not fail, p.stderr or p.stdout)
                return p.stdout
            run("git","init")
            run("git","-c","user.name=t","-c","user.email=t@example.org","commit","--allow-empty","-m","base")
            def cli(*args, **kw):
                return run(sys.executable,"-B",engineer.__file__,"demo",*args,**kw)
            keys = "change negative contract concurrency regression rollback invariant".split()
            tests = {k:"test_"+k for k in keys}
            models = dict(qa="q",engineer="e",reviewer="r")
            cmd = [sys.executable,"-c","import sys,shutil;shutil.copy(sys.argv[1]+'/test',sys.argv[2])",str(root/".agent-managed/runtime/frozen"),"{report}"]
            plan = dict(complexity="high",risk="high",symbols=["Api"],models=models,
                        matrix={k:dict(test=v,expected=k) for k,v in tests.items()},
                        gates={"independent":cmd},independentCount=2, independentIds=[["","x"],["","y"]],
                        decisions={"change":dict(state="new",input="valid",preserve="region")})
            source = json.loads(cli("start",data=plan))["source"]
            runtime = root/".agent-managed/runtime"
            suite = runtime/"frozen"
            suite.mkdir()
            (suite/"test").write_text('<testsuite><testcase name="x"/><testcase name="y"/></testsuite>')
            def record(stage, result="pass", fail=False, **kwargs):
                model = models["engineer" if stage=="tests" else "qa" if stage=="design" else stage]
                event = dict(stage=stage,result=result,source=source,tokens=1,cached=0,model=model,
                             session=kwargs.pop("session",model),verified=tests,findings="checked",**kwargs)
                if stage in ("design","qa"):
                    event.update(suite=acceptance.suite_hash(suite),suitePath=str(suite))
                if stage!="tests":
                    path = runtime/(stage+result)
                    path.write_text(json.dumps(event))
                    event.update(evidence=str(path))
                return cli("record",data=event,fail=fail)
            record("design")
            (root/"app").write_text("ok")
            source = json.loads(cli("status",fail=True))["source"]
            red,green = runtime/"red",runtime/"green"
            red.write_text(json.dumps(dict(command=["run"],exit=1,output="FAIL test_change broken",source="old")))
            green.write_text(json.dumps(dict(command=["run"],exit=0,output="\n".join("✓ "+v for v in tests.values()),source=source)))
            record("tests",evidence=str(green),redOrMutation=str(red),failedCase="change",failure="broken")
            brief = json.loads(cli("brief","engineer"))
            self.assertEqual(brief["writer"], "e")
            self.assertNotIn("independentIds",brief)
            resume = dict(writer="e",successor="next",digest=brief["digest"])
            cli("resume",data=dict(resume,successor="q"),fail=True)
            (root/"app").write_text("stale")
            cli("resume",data=resume,fail=True)
            (root/"app").write_text("ok")
            result=json.loads(cli("resume",data=resume))
            self.assertEqual(result["tokens"],2)
            cli("resume",data=resume,fail=True)
            self.assertEqual(json.loads(cli("brief","engineer"))["writer"],"next")
            record("tests",session="e",fail=True)
            usage = runtime/"late"
            usage.write_text("late native usage")
            late = dict(stage="usage",session="e",role="engineer",model="e",tokens=3,cached=0,
                        evidence=str(usage),result="pass",source=source)
            self.assertEqual(json.loads(cli("record",data=late))["tokens"],5)
            self.assertEqual(json.loads(cli("brief","engineer"))["writer"],"next")
            (root/"app").write_text("edited")
            old = green.read_bytes()
            green.unlink()
            self.assertNotIn("command",json.loads(cli("brief","engineer")))
            green.write_text('{"command":["stale"]}')
            self.assertNotIn("command",json.loads(cli("brief","engineer")))
            green.write_bytes(old)
            (root/"app").write_text("ok")
            record("qa",fail=True)
            self.assertEqual(json.loads(cli("gate","independent",*cmd))["next"],"qa")
            record("reviewer",fail=True)
            record("qa",fail=True)
            info = json.loads(cli("handoff"))
            self.assertIn("app", info["changed"])
            record("qa",execution=json.loads(green.read_text()),session="new",handoff="stale",fail=True)
            qa = json.loads(cli("brief","qa"))
            self.assertEqual(qa["handoff"],info["digest"])
            self.assertNotIn("changed",qa)
            self.assertNotIn("independentIds",qa)
            self.assertEqual(qa["command"],["run"])
            record("qa",execution=json.loads(green.read_text()),session="new",handoff=qa["handoff"])
            record("reviewer","evidence_required")
            self.assertFalse(json.loads(cli("status",fail=True))["passed"])
            run("git","add","app")
            (root/"app").write_text("different")
            run("git","add","app")
            (root/"app").write_text("ok")
            self.assertTrue(json.loads(cli("handoff"))["fullReview"])
            run("git","reset","--","app")
            record("reviewer",fail=True)
            cli("supplement",data={"note":"See full independent log"})
            self.assertIn("full independent log",cli("bundle"))
            self.assertIn("reportHash",cli("bundle"))
            record("reviewer")
            self.assertTrue(json.loads(cli("status"))["passed"])
            (suite/"test").write_text("modified")
            cli("status",fail=True)

    def test_junit(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"report"
            p.write_text('<testsuite><testcase name="b"/></testsuite>')
            with self.assertRaises(ValueError):
                acceptance.independent_result(p,1,[["","a"]])
            for case in ('<testcase name="a"/>','<testcase name="b"><skipped/></testcase>', ''):
                p.write_text('<testsuite><testcase name="a"/>'+case+'</testsuite>')
                with self.assertRaises(ValueError):
                    acceptance.independent_result(p,2)

    def test_decisions(self):
        data = {"matrix":{"change":{"expected":"profile","test":"creates"}}}
        with self.assertRaises(ValueError):
            acceptance.decisions(data, True)
        data["decisions"] = {"change":{"state":"new","input":"verified","preserve":"region"}}
        self.assertIn("change",acceptance.decisions(data, True))
        data["decisions"]["change"]["input"] = ""
        with self.assertRaises(ValueError):
            acceptance.decisions(data, True)

    def test_mutation(self):
        green=dict(source="a",command=["run"],exit=0,output="✓ keeps region")
        mutant=dict(source="b",command=["run"],exit=1,output="FAIL keeps region wrong region")
        acceptance.mutation(green,mutant,"keeps region","wrong region")
        for invalid in (dict(mutant,output="FAIL keeps region suffix wrong region"),
                        dict(mutant,output="FAIL keeps region wrong region\nconnection refused"),dict(mutant,source="a"),dict(mutant,exit=0),dict(mutant,command=["other"]),
                        dict(mutant,output="FAIL unrelated wrong region")):
            with self.assertRaises(ValueError):
                acceptance.mutation(green,invalid,"keeps region","wrong region")

    def test_usage(self):
        state = dict(complexity="low",events=[dict(stage="qa",role="qa",result="pass",tokens=111,cached=200,
                     startedMs=12,endedMs=82,repeatedReads=2,calls=[dict(input=100,output=5,reasoning=1,cache=dict(read=0,write=0))])])
        row = engineer_runtime.metrics(state)[0]
        self.assertEqual((row["ms"],row["uncached"],row["messages"],row["firstCold"]),(70,111,106,100))
        del state["events"][0]["calls"][0]["reasoning"]
        self.assertIsNone(engineer_runtime.metrics(state)[0]["messages"])

    def test_stable_local_change_and_index_drift(self):
        import subprocess, os
        with tempfile.TemporaryDirectory() as d:
            old = Path.cwd()
            self.addCleanup(os.chdir,old)
            os.chdir(d)
            def git(*args):
                subprocess.run(["git",*args],capture_output=True,check=True)
            git("init")
            Path("rules").write_text("base")
            git("add","rules")
            git("-c","user.name=A","-c","user.email=t@example.org","commit","-m","base")
            Path("rules").write_text("local")
            Path("app").write_text("first")
            git("add","app")
            state=dict(events=[dict(stage="reviewer",snapshot=acceptance.snapshot(),source="old",
                                    digest="review",role="reviewer",tokens=1)],models={"qa":"q","reviewer":"r"},
                       cases={},decisions={},impact={})
            git("restore","--staged","app")
            self.assertEqual(acceptance.handoff(state,"unstaged")["changed"],["app"])
            Path("app").write_text("second")
            git("add","app")
            info=acceptance.handoff(state,"new")
            self.assertFalse(info["fullReview"])
            self.assertEqual(info["changed"],["app"])
            Path("rules").write_text("other")
            self.assertTrue(acceptance.handoff(state,"next")["fullReview"])
            git("add","rules")
            Path("rules").write_text("local")
            self.assertTrue(acceptance.handoff(state,"next")["fullReview"])
            os.chdir(old)
