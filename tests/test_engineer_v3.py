import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from state import acceptance, engineer, engineer_runtime


class V3(unittest.TestCase):
    def test_native_prompt_binds_independent_qa(self):
        import os
        import sqlite3
        from unittest.mock import patch
        source, suite = "a" * 64, "b" * 64
        prompt = f"source {source}\nsuite {suite}"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "opencode").mkdir()
            with sqlite3.connect(root / "opencode/opencode.db") as db:
                db.executescript("""
                    CREATE TABLE session_v2(id,directory,idle_outcome);
                    CREATE TABLE session_message(id,session_id,type,seq,data);
                    CREATE TABLE session_part(session_id,message_id,type,time_created,ordinal,data);
                """)
                db.execute("INSERT INTO session_v2 VALUES ('q',?,'succeeded')", (str(Path.cwd()),))
                model = {"model": {"providerID": "p", "id": "m"}, "agent": "qa", "finish": "stop"}
                db.execute("INSERT INTO session_message VALUES ('old','q','user',0,?)", (json.dumps({"text": prompt}),))
                db.execute("INSERT INTO session_message VALUES ('u','q','user',2,?)", (json.dumps({"text": prompt}),))
                db.execute("INSERT INTO session_message VALUES ('previous','q','assistant',1,?)", (json.dumps(dict(model, finish="tool-calls")),))
                db.execute("INSERT INTO session_message VALUES ('a','q','assistant',3,?)", (json.dumps(model),))
                response = dict(text=f"PASS source {source} suite {suite[:48]}", messageID="a")
                db.execute("INSERT INTO session_part VALUES ('q','a','text',4,1,?)", (json.dumps(response),))
                tool = {"name": "shell", "state": {"input": {"command": "run"}, "status": "completed",
                        "metadata": {"exit": 0}, "content": [{"text": "✓ test_x"}]}}
                db.execute("INSERT INTO session_part VALUES ('q','a','tool',2,1,?)", (json.dumps(tool),))
                green = root / "green"
                green.write_text(json.dumps(dict(command=["run"])))
                stream = root / "stream"
                state = dict(version=3, models={"qa": "p/m"}, cases={"change": "test_x"},
                             events=[dict(stage="tests", source=source, evidence=str(green))])
                request = dict(stage="qa", stream=str(stream), source=source, suite=suite, suitePath="suite")
                with patch.dict(os.environ, {"XDG_DATA_HOME": folder}):
                    for user_text, seq, reply, exit_code, passes in (
                        (prompt, 2, response["text"], 0, True),
                        (prompt, 2, "PASS", 0, True),
                        (f"Source: `{source}`\nSUITE: `{suite.upper()}`", 2, "PASS", 0, True),
                        (prompt, 2, f"PASS Source: {'c' * 64} suite {suite}", 0, False),
                        (prompt, 2, f"PASS SOURCE:{'C' * 64} suite {suite}", 0, False),
                        (prompt, 2, f"PASS source {source} Suite: {'C' * 64}", 0, False),
                        (prompt + f"\nSource: {'c' * 64}", 2, "PASS", 0, False),
                        (f"source {source}", 2, "PASS", 0, False),
                        (prompt.replace(source, "c" * 64), 2, "PASS", 0, False),
                        (prompt, 4, "PASS", 0, False),
                        (prompt, 2, f"PASS source {source} suite {'c' * 64}", 0, False),
                        (prompt, 2, "PASS", 1, False),
                    ):
                        with self.subTest(seq=seq, reply=reply, exit_code=exit_code):
                            db.execute("UPDATE session_message SET seq=?,data=? WHERE id='u'", (seq, json.dumps({"text": user_text})))
                            response["text"] = reply
                            db.execute("UPDATE session_part SET data=? WHERE type='text'", (json.dumps(response),))
                            tool["state"]["metadata"]["exit"] = exit_code
                            db.execute("UPDATE session_part SET data=? WHERE type='tool'", (json.dumps(tool),))
                            stream.write_text(json.dumps(dict(sessionID="q", type="text", part=response, timestamp=1)))
                            db.commit()
                            if passes:
                                event = engineer_runtime.receipt(state, request, source, root)
                                self.assertEqual(event["result"], "pass")
                                self.assertEqual(event["promptBinding"]["message"], "u")
                                self.assertEqual(event["suite"], suite)
                                self.assertEqual(event["nativeMessages"], 2)
                                self.assertEqual(event["nativeMessageTotal"], 2)
                                # Reused session: count only messages not covered by the previous receipt.
                                state["events"].append(dict(stage="qa",session="q",nativeMessageTotal=1))
                                try:
                                    resumed = engineer_runtime.receipt(state, request, source, root)
                                    self.assertEqual(resumed["nativeMessages"], 1)
                                    self.assertEqual(resumed["nativeMessageTotal"], 2)
                                    del state["events"][-1]["nativeMessageTotal"]
                                    self.assertIsNone(engineer_runtime.receipt(state, request, source, root)["nativeMessages"])
                                finally:
                                    state["events"].pop()
                            else:
                                with self.assertRaises(ValueError):
                                    engineer_runtime.receipt(state, request, source, root)

    def test_exact_cases(self):
        for output in ("✓ login without proof","✓ login\n- login skipped","✓ login\nlogin ... skipped", "✓ login with data set A\n- login with data set B skipped",
                       "✓ login\n✓ login", "✓ login\n⨯ login"):
            with self.subTest(output=output), self.assertRaises(ValueError):
                acceptance.verify_exact({"change":"login"}, output)
        acceptance.verify_exact({"a":"login[A]", "b":"login[B]"}, "✓ it login[A]  0.02s\n✓ it login[B]  0.01s")

    def test_native_reporters(self):
        case = "test_cache (test_report.Report.test_cache)"
        python = f"{case} ... ok\n\nRan 1 test in 0.001s\n\nOK"
        failure = (f"{case} ... FAIL\n\n{'='*70}\nFAIL: {case}\n{'-'*70}\n"
                   "AssertionError: 1 != 2\n\nRan 1 test in 0.001s\n\nFAILED (failures=1)")
        flutter = ("00:00 +0: loading /tmp/test/a.dart\n00:00 +0: /tmp/test/a.dart: newest wins\n"
                   "00:00 +1: All tests passed!")
        error = ("00:00 +0: newest wins\n00:00 +0 -1: newest wins [E]\n"
                 "  Expected: 1\n    Actual: 2\n00:00 +0 -1: Some tests failed.")
        for name, green, red, why in [(case, python, failure, "1 != 2"),
                                      ("newest wins", flutter, error, "Expected: 1")]:
            acceptance.verify_exact({"change": name}, green)
            for bad in (red, green.replace(name, name + " suffix"), green + "\n" + green,
                        green + "\nModuleNotFoundError: tools", green.rsplit("\n", 1)[0],
                        green.replace("... ok", "... skipped 'offline'").replace("+1:", "+0 ~1:")):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    acceptance.verify_exact({"change": name}, bad)
            for verify in (acceptance.verify_failure_id,
                           lambda n, r, s: acceptance.verify_red(n, r, s, False)):
                verify(name, why, red)
                for bad in (red.replace(name, name + " suffix"), red + "\n" + red,
                            red.replace(why, "connection refused " + why),
                            red.replace(why, "different") + "\n" + why):
                    with self.subTest(bad=bad), self.assertRaises(ValueError):
                        verify(name, why, bad)
        # A diagnostic belonging to a second test cannot prove the first.
        crossed = error.replace("Expected: 1", "Expected: 3").replace(
            "00:00 +0 -1: Some tests failed.", "00:00 +0 -1: other\n00:00 +0 -2: other [E]\n"
            "  Expected: 1\n    Actual: 2\n00:00 +0 -2: Some tests failed.")
        with self.assertRaises(ValueError):
            acceptance.verify_failure_id("newest wins", "Expected: 1", crossed)
        for bad in ("Ran 0 tests in 0.00s\nOK", "00:00 +0: All tests passed!",
                    "00:00 +0: newest wins\n00:00 +1: newest wins\n00:00 +2: All tests passed!"):
            with self.assertRaises(ValueError):
                acceptance.verify_exact({"change":"newest wins"}, bad)

    def test_sequential_flutter_files(self):
        green = ("00:00 +0: loading /tmp/test/a.dart\n"
                 "00:00 +0: /tmp/test/a.dart: first case\n"
                 "00:00 +1: loading /tmp/test/b.dart\n"
                 "00:00 +1: /tmp/test/b.dart: second case\n"
                 "00:00 +2: All tests passed!")
        cases = {"change": "first case", "regression": "second case"}
        acceptance.verify_exact(cases, green)
        red = (green.rsplit("\n", 1)[0] + "\n"
               "00:00 +1 -1: /tmp/test/b.dart: second case [E]\n"
               "  Expected: 1\n    Actual: 2\n"
               "00:00 +1 -1: Some tests failed.")
        acceptance.verify_failure_id("second case", "Expected: 1", red)
        for bad in (green.replace("+1: loading", "+0: loading"),
                    green.replace("second case", "first case"),
                    green.replace("+1: loading", "+1 -1: loading")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                acceptance.verify_exact(cases,bad)
        with self.assertRaises(ValueError):
            acceptance.verify_failure_id("first case", "Expected: 1", red)
        # Parallel expanded output may repeat an unrelated active test name
        # while other tests finish; the summary then cannot identify cases.
        ambiguous = (green.rsplit("\n", 1)[0] + "\n"
                     "00:00 +2: /tmp/test/b.dart: second case\n"
                     "00:00 +3: All tests passed!")
        with self.assertRaises(ValueError):
            acceptance.verify_exact({"change": "first case"}, ambiguous)

    def test_report_placeholder_rejected_before_unstructured_gate_execution(self):
        import subprocess, sys
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            def run(*args, data=None):
                return subprocess.run(args, cwd=root, input=json.dumps(data), text=True, capture_output=True)
            self.assertEqual(run("git", "init").returncode, 0)
            self.assertEqual(run("git", "-c", "user.name=t", "-c", "user.email=t@example.org",
                                 "commit", "--allow-empty", "-m", "base").returncode, 0)
            def cli(feature, *args, data=None):
                return run(sys.executable, "-B", engineer.__file__, feature, *args, data=data)
            cases = {k: dict(test="test_" + k, expected=k)
                     for k in ("change", "negative", "regression", "invariant")}
            command = [sys.executable, "-c", "import pathlib,sys;pathlib.Path(sys.argv[1]).write_text('ran')",
                       "{report}"]
            plan = dict(complexity="medium", risk="low", symbols=["Api"], models=dict(engineer="e", reviewer="r"),
                        matrix=cases, gates={"independent": command})
            bad = cli("bad", "start", data=plan)
            self.assertNotEqual(bad.returncode, 0, "start accepted an unexpanded report placeholder")
            self.assertIn("report", bad.stderr)
            self.assertFalse((root / ".agent-managed/runtime/engineer/bad.json").exists())
            self.assertFalse((root / "{report}").exists())

            # An ordinary independent command without the reserved argument is valid.
            valid_command = [sys.executable, "-c", "print('test fixture')"]
            plan["gates"] = {"independent": valid_command}
            self.assertEqual(cli("old", "start", data=plan).returncode, 0)
            self.assertEqual(cli("old", "gate", "independent", *valid_command).returncode, 0)

            # Old v3 ledgers may already contain an invalid command. Refuse before running it.
            path = root / ".agent-managed/runtime/engineer/old.json"
            ledger = json.loads(path.read_text())
            ledger["gates"]["independent"] = command
            ledger["checks"] = {}
            path.write_text(json.dumps(ledger))
            bad_gate = cli("old", "gate", "independent", *command)
            self.assertNotEqual(bad_gate.returncode, 0)
            self.assertIn("report", bad_gate.stderr)
            self.assertFalse((root / "{report}").exists(), "invalid command wrote to the source tree")

            # A structured QA plan may use the placeholder only in its independent gate.
            plan["models"]["qa"] = "q"
            plan["qa"] = True
            plan.update(independentCount=1, independentIds=[["Fixture", "test_example"]],
                        decisions={"change": dict(state="fixture", input="valid", preserve="contract")})
            plan["gates"] = {"independent": command, "other": command}
            bad_other = cli("other", "start", data=plan)
            self.assertNotEqual(bad_other.returncode, 0)
            self.assertIn("report", bad_other.stderr)
            self.assertFalse((root / ".agent-managed/runtime/engineer/other.json").exists())
            plan["gates"].pop("other")
            self.assertEqual(cli("structured", "start", data=plan).returncode, 0)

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
            initial = json.loads(cli("start",data=plan))
            source = initial["source"]
            compact_status = json.loads(cli("status","compact",fail=True))
            self.assertEqual(compact_status, dict(initial, impact={
                key: {"count": value["count"]} for key, value in initial["impact"].items()}))
            self.assertEqual(json.loads(cli("status",fail=True)), initial)
            runtime = root/".agent-managed/runtime"
            suite = runtime/"frozen"
            suite.mkdir()
            (suite/"test").write_text('<testsuite><testcase name="x"/><testcase name="y"/></testsuite>')
            def record(stage, result="pass", fail=False, **kwargs):
                model = models["engineer" if stage=="tests" else "qa" if stage=="design" else stage]
                event = dict(stage=stage,result=result,source=source,tokens=1,cached=0,model=model,
                             session=kwargs.pop("session",model),verified=tests,findings=kwargs.pop("findings","checked"),**kwargs)
                if stage in ("design","qa"):
                    event.update(suite=acceptance.suite_hash(suite),suitePath=str(suite))
                if stage!="tests":
                    path = runtime/(stage+result)
                    path.write_text(json.dumps(event))
                    event.update(evidence=str(path))
                return cli("record",data=event,fail=fail)
            guidance = "PASS — Risk: explicit lot named legacy must not collide with omitted lot. " + "x"*700
            record("design",findings=guidance)
            # The writer needs the risk before editing, not the hidden acceptance cases.
            before = json.loads(cli("bundle","compact"))
            self.assertEqual(before["designGuidance"], guidance[:700])
            self.assertNotIn("designGuidance", json.loads(cli("status", "compact", fail=True)))
            (root/"app").write_text("ok")
            source = json.loads(cli("status",fail=True))["source"]
            red,green = runtime/"red",runtime/"green"
            red.write_text(json.dumps(dict(command=["run"],exit=1,output="FAIL test_change broken",source="old")))
            green.write_text(json.dumps(dict(command=["run"],exit=0,output="\n".join("✓ "+v for v in tests.values()),source=source)))
            record("tests",evidence=str(green),redOrMutation=str(red),failedCase="change",failure="broken")
            record("qa",fail=True)
            self.assertEqual(json.loads(cli("gate","independent",*cmd))["next"],"qa")
            record("reviewer",fail=True)
            record("qa",fail=True)
            info = json.loads(cli("handoff"))
            self.assertIn("app", info["changed"])
            self.assertEqual(info["designGuidance"], guidance[:700])
            self.assertEqual(json.loads(cli("bundle","compact"))["designGuidance"], guidance[:700])
            record("qa",execution=json.loads(green.read_text()),session="new",handoff="stale",fail=True)
            record("qa","decision_required",session="new",handoff=info["digest"],
                   findings="Retry must refresh, but concurrent calls must coalesce; clarify overlap.")
            blocked = json.loads(cli("status",fail=True))
            self.assertEqual(blocked["next"], "decision_required")
            self.assertFalse(blocked["passed"])
            self.assertEqual(blocked["source"], source)
            record("reviewer",fail=True)
            cli("supplement",data={"note":"Retry after a cached URL refreshes; repeat in-flight retry joins."})
            clarified = json.loads(cli("status",fail=True))
            self.assertEqual(clarified["source"], source)
            self.assertEqual(clarified["next"], "qa")
            self.assertFalse(clarified["passed"])
            record("reviewer",fail=True)
            clarified_handoff = json.loads(cli("handoff"))
            record("qa",execution=json.loads(green.read_text()),session="new",handoff=info["digest"],fail=True)
            record("qa",execution=json.loads(green.read_text()),session="new",handoff=clarified_handoff["digest"])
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
            full = json.loads(cli("bundle"))
            compact = json.loads(cli("bundle","compact"))
            full_qa = next(e for e in full["evidence"] if e["stage"]=="qa" and e["result"]=="pass")
            compact_qa = next(e for e in compact["evidence"] if e["stage"]=="qa" and e["result"]=="pass")
            execution = compact_qa["execution"]
            self.assertEqual(execution["command"], full_qa["execution"]["command"])
            self.assertEqual(execution["exit"], 0)
            self.assertNotIn("output", execution)
            self.assertEqual(execution["outputSha256"], hashlib.sha256(
                full_qa["execution"]["output"].encode()).hexdigest())
            self.assertEqual(Path(compact_qa["receipt"]).read_text(), (runtime/"qapass").read_text())
            self.assertEqual(compact["cases"], full["cases"])
            self.assertEqual(compact["gates"], full["gates"])
            self.assertIn("full independent log",json.dumps(compact))
            record("reviewer")
            self.assertTrue(json.loads(cli("status"))["passed"])
            (suite/"test").write_text("modified")
            cli("status",fail=True)
            cli("bundle","compact",fail=True)
            cli("handoff",fail=True)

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
        self.assertIsNone(row["nativeMessages"])
        self.assertIsNone(row["streamGap"])
        state["events"][0].update(meter="opencode", nativeMessages=2)
        row = engineer_runtime.metrics(state)[0]
        self.assertEqual((row["nativeMessages"], row["streamGap"]), (2, 5))
        del state["events"][0]["calls"][0]["reasoning"]
        self.assertIsNone(engineer_runtime.metrics(state)[0]["messages"])
        from contextlib import redirect_stdout
        from io import StringIO
        state["events"].extend([
            dict(stage="tests",role="engineer",result="pass",tokens=10,cached=20,source="a"),
            dict(stage="reviewer",role="reviewer",result="fail",tokens=3,cached=4,source="a"),
        ])
        with redirect_stdout(StringIO()) as output:
            engineer_runtime.report(state, "md")
        self.assertIn("Ledger tokens 124  / cache 224", output.getvalue())
        self.assertIn("qa uncached 111 / cache 200", output.getvalue())
        self.assertIn("Test revisions 1 / failed receipts 1 / repeated reads 2", output.getvalue())
