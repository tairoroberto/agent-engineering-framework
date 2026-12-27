"""Single-writer delivery ledger. Run in the consumer Git root."""
import argparse
import hashlib
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if __package__:
    from . import acceptance, checkpoints, engineer_runtime
else:
    import acceptance, checkpoints, engineer_runtime

LEVELS = ("low", "medium", "high", "critical")
BUDGETS = (30000, 150000, 650000, 1000000)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fingerprint():
    def git(*args):
        return subprocess.check_output(["git", *args])

    require(not git("rev-parse", "--show-prefix").strip(), "run at Git root")
    digest = hashlib.sha256(git("rev-parse", "HEAD"))
    digest.update(git("diff", "--cached", "--binary", "--no-ext-diff", "HEAD", "--"))
    paths = git("ls-files", "-z", "--modified", "--others", "--exclude-standard")
    digest.update(git("diff", "--binary", "--no-ext-diff", "HEAD", "--"))
    for name in sorted(set(paths.split(b"\0")) - {b""}):
        path = Path(os.fsdecode(name))
        if path.parts[0] == ".agent-managed":
            continue
        require(not path.is_symlink(), f"unsupported changed symlink {path}")
        if path.is_file():
            digest.update(name + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def field(data, name):
    value = data.get(name)
    require(isinstance(value, str) and value.strip(), f"missing {name}")
    return value.strip()


def plan(data, source):
    rank = max(LEVELS.index(field(data, name)) for name in ("complexity", "risk"))
    extra = acceptance.prepare(data, rank) if "matrix" in data else {}
    cases = extra.get("cases", data.get("cases"))
    require(isinstance(cases, dict) and cases, "map case IDs to test names")
    for key in cases:
        require(key.strip(), "empty case")
        field(cases, key)
    if rank:
        require({"negative", "regression"} <= cases.keys() and len(cases) >= 3, "missing scenarios")
    qa = rank >= 2 or data.get("qa") is True
    roles = ["engineer"]
    if rank or qa or data.get("review") is True:
        roles.append("reviewer")
    if qa:
        roles.append("qa")
    models = {role: field(data["models"], role) for role in roles}
    require(len(set(models.values())) == len(models), "independent models required")
    budget = data.get("budget", BUDGETS[rank])
    require(type(budget) is int and budget > 0, "invalid token budget")
    state = dict(base=source, cases=cases, models=models, budget=budget, events=[])
    state.update(extra)
    return state


def status(state, source):
    events = state["events"]
    total = sum(e["tokens"] for e in events)
    active = acceptance.active_events(state)
    current = {e["stage"]: e for e in active if e["source"] == source}
    required = ["tests"] + [r for r in state["models"] if r != "engineer"]
    pending = [r for r in required if current.get(r, {}).get("result") != "pass"]
    if state.get("version") == 3 and "qa" in pending and "reviewer" in pending:
        pending.remove("reviewer")
        pending.append("reviewer")
    if "qa" in required and not any(e["stage"] == "design" and e["result"] == "pass" for e in events):
        pending.insert(0, "design")
    extra = {}
    if state.get("version", 1) >= 2:
        for e in active:
            if e["result"] != "pass" or (e["source"] != source and e["stage"] != "design"):
                continue
            try:
                valid = acceptance.digest_file(e["evidence"]) == e["digest"]
                if "mutationDigest" in e:
                    valid &= acceptance.digest_file(e["mutation"]) == e["mutationDigest"]
                if "redDigest" in e:
                    valid &= acceptance.digest_file(e["redOrMutation"]) == e["redDigest"]
                if e["stage"] in ("design", "qa"):
                    valid &= acceptance.suite_hash(e["suitePath"]) == e["suite"]
            except (OSError, ValueError):
                valid = False
            if not valid:
                pending.insert(0, "stale:" + e["stage"])
        missing = [key for key in state["gates"] if state["checks"].get(key) != source]
        pending = ([s for s in pending if s not in ("reviewer", "qa")] +
                   ["gate:" + key for key in missing] +
                   [s for s in pending if s in ("reviewer", "qa")])
        if state.get("version") == 3:
            for role in ("qa", "reviewer"):
                last = current.get(role, {})
                result = last.get("result")
                if result in ("decision_required","evidence_required") and last["digest"] not in state.get("supplements", {}):
                    pending.insert(0,result)
                if result == "fail":
                    pending.insert(0,"revision")
        extra = acceptance.summary(state)
    failures = len({e["source"] for e in events if e["result"] == "fail" and e["stage"] in ("qa", "reviewer")})
    stop = total >= state["budget"] or failures >= 3
    return dict(source=source, pending=pending, tokens=total, cached=sum(e["cached"] for e in events),
                budget=state["budget"], stop=stop, passed=not pending and not stop,
                models=state["models"], cases=state["cases"],
                next=acceptance.next_step(pending, stop), **extra)


def meter(state, event):
    if __package__:
        from .activity import dispatch_tokens
        from .opencode_observation import native_usage
    else:
        from activity import dispatch_tokens
        from opencode_observation import native_usage
    harness = field(event, "meter")
    session = field(event, "session")
    if harness == "opencode":
        usage = native_usage(Path.cwd(), None, session, int(event["startedMs"]))
        require(usage, "missing idle OpenCode counters")
        incoming, outgoing, cached = dispatch_tokens(harness, "", usage)
        outgoing += usage["observedReasoningTokens"]
        cached += usage["observedCacheWriteTokens"]
    elif harness == "codex":
        incoming, outgoing, cached = dispatch_tokens(harness, Path(field(event, "jsonl")).read_text(), None)
        require(incoming is not None, "missing Codex counters")
    else:
        raise ValueError("unsupported meter")
    previous = [e for e in state["events"] if e["session"] == session]
    event["tokens"] = incoming + outgoing - sum(e["tokens"] for e in previous)
    event["cached"] = cached - sum(e["cached"] for e in previous)


def record(state, event, source):
    before = status(state, source)
    stage = field(event, "stage")
    require(stage in ("design", "tests", "reviewer", "qa", "usage"), "unknown stage")
    role = {"design": "qa", "tests": "engineer", "usage": event.get("role")}.get(stage, stage)
    require(field(event, "model") == state["models"].get(role), "wrong model")
    session = field(event, "session")
    if role == "engineer":
        late = stage == "usage" and any(t["writer"] == session for t in state.get("transfers", []))
        require(late or acceptance.writer(state) in (None,session), "writer changed")
    else:
        require(all(t["successor"] != session for t in state.get("transfers", [])), "reserved writer session")
    require(all(e["role"] == role for e in state["events"] if e["session"] == session), "shared session")
    if "meter" in event:
        meter(state, event)
    for key in ("tokens", "cached"):
        require(type(event.get(key)) is int and event[key] >= 0, f"invalid {key}")
    v3 = state.get("version") == 3
    allowed = {"pass", "fail"}
    if v3 and stage in ("reviewer","qa"):
        allowed.update(("evidence_required","decision_required"))
        if stage == "reviewer":
            require("qa" not in before["pending"], "independent QA required before review")
    require(event.get("result") in allowed, "result required")
    evidence = Path(field(event, "evidence"))
    require(evidence.is_file() and evidence.stat().st_size > 0, "empty or missing receipt")
    digest = hashlib.sha256(evidence.read_bytes()).hexdigest()
    require(all(e["digest"] != digest for e in state["events"]), "duplicate receipt")
    require(event.get("source") == source, "stale receipt")
    if v3 and stage != "usage":
        require(before["next"] == stage, "expected " + before["next"])
    if stage != "usage":
        require(not any(s.startswith("stale:") for s in before["pending"]), "restore evidence first")
        require(not before["stop"], "budget or repair limit reached")
        if event["result"] == "pass":
            require(not any(e["source"] == source and e["stage"] in ("reviewer", "qa")
                            and e["result"] == "fail" for e in state["events"]), "revision required")
        if stage == "design":
            require("design" in before["pending"] and state["base"] == source, "design must precede changes")
            require(re.fullmatch("[a-f0-9]{64}", field(event, "suite")), "suite SHA256 required")
        else:
            require("design" not in before["pending"], "QA design required")
        if stage in ("reviewer", "qa"):
            require("tests" not in before["pending"], "tests required first")
            require(not any(s.startswith("gate:") for s in before["pending"]), "project gates required first")
        if stage == "qa":
            require(event.get("suite") == next(e["suite"] for e in state["events"]
                    if e["stage"] == "design" and e["result"] == "pass"), "suite changed")
        if stage in ("tests", "qa") and event["result"] == "pass":
            require(event.get("verified") == state["cases"], "incomplete test mapping")
            if stage == "tests":
                red = json.loads(Path(field(event, "redOrMutation")).read_text())
                require(red["exit"] != 0 and red["output"].strip() and red["command"], "missing RED")
                green = json.loads(evidence.read_text())
                if "recoveredFrom" in state:
                    require(green.get("checkpoint") == state["recoveredFrom"], "capture GREEN after recovery")
                require(green["source"] == source and green["exit"] == 0 and green["output"].strip()
                        and (green["command"] == red["command"] or (state.get("version", 1) >= 2 and
                             red["command"] == green["command"] + ["--filter", state["cases"][field(event, "failedCase")]])),
                        "invalid GREEN")
                require(field(event, "failure") in red["output"] and event["failure"] not in green["output"],
                        "expected failure not demonstrated")
                verify = acceptance.verify_exact if v3 else acceptance.verify_cases
                verify(state["cases"], green["output"])
                if state.get("version", 1) >= 2:
                    require(red.get("source") and red["source"] != source, "RED must precede fix")
                    failed = state["cases"][field(event, "failedCase")]
                    if v3:
                        acceptance.verify_failure_id(failed,event["failure"],red["output"])
                    acceptance.verify_red(failed, event["failure"], red["output"],
                                          red["command"] != green["command"])
                    require(not re.search(r"ModuleNotFoundError|command not found|connection refused", red["output"], re.I),
                            "invalid environment RED")
                    if v3 and "mutation" in event:
                        path = Path(field(event,"mutation"))
                        acceptance.mutation(green,json.loads(path.read_text()),
                                            state["cases"][field(event,"mutatedCase")],field(event,"mutationReason"))
                        event["mutationDigest"] = acceptance.digest_file(path)
                    event["redDigest"] = acceptance.digest_file(event["redOrMutation"])
        if stage in ("reviewer", "qa", "design"):
            report = json.loads(evidence.read_text())
            keys = ["session", "model", "source", "result", "stage"]
            if stage in ("design", "qa"):
                keys.append("suite")
            for key in keys:
                require(field(report, key) == field(event, key), "independent receipt mismatch")
            finding = field(report, "findings")
            if event["result"] != "pass":
                event["finding"] = finding[:700]
            if state.get("version", 1) >= 2 and stage in ("design", "qa"):
                require(acceptance.suite_hash(field(event, "suitePath")) == event["suite"], "suite content changed")
                if stage == "qa":
                    design = next(e for e in state["events"] if e["stage"] == "design" and e["result"] == "pass")
                    if session != design["session"]:
                        require(v3 and report.get("handoff")==acceptance.handoff(state,source)["digest"],
                                "resume independent QA or acknowledge current handoff")
                    require(report.get("verified") == state["cases"], "QA mapping mismatch")
                    if v3 and event["result"] == "pass":
                        execution = report["execution"]
                        test = next(e for e in reversed(state["events"]) if e["stage"]=="tests" and e["source"]==source)
                        expected = json.loads(Path(test["evidence"]).read_text())["command"]
                        require(execution["command"] == expected and execution["exit"] == 0, "wrong QA execution")
                        acceptance.verify_exact(state["cases"],field(execution,"output"))
                        event["execution"] = execution
    if v3 and stage=="reviewer":
        event["snapshot"] = acceptance.snapshot()
    state["events"].append(dict(event, role=role, session=session, digest=digest))
    return status(state, source)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("feature")
    parser.add_argument("action", choices=("checkpoint", "recover", "start","brief","resume","report","handoff", "supplement", "bundle", "plan", "record", "status", "capture", "gate", "prepare", "ingest", "learn"))
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.feature), "invalid feature")
    folder = Path(".agent-managed/runtime/engineer")
    require(folder.resolve() == Path.cwd() / folder, "unsafe runtime directory")
    path = folder / (args.feature + ".json")
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / (args.feature + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        execute(args, path)


def execute(args, path):
    source = fingerprint()
    if args.action == "checkpoint":
        print(json.dumps(checkpoints.save(args.feature, json.loads(path.read_text()), source, fingerprint)))
        return
    if args.action == "recover":
        checkpoints.recover(args.feature, args.command, path, fingerprint)
        source = fingerprint()
    if args.action == "capture":
        state = {}
        if path.is_file():
            state = json.loads(path.read_text())
            before = status(state, source)
            require(not before["stop"] and "design" not in before["pending"]
                    and not any(s.startswith("stale:") for s in before["pending"]), "blocked")
        require(args.command, "test command required")
        run = subprocess.run(args.command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        require(source == fingerprint(), "test command changed source")
        capture = dict(command=args.command, source=source, exit=run.returncode,
                       output=run.stdout.decode(errors="replace"))
        if "recoveredFrom" in state:
            capture["checkpoint"] = state["recoveredFrom"]
        print(json.dumps(capture))
        sys.exit(run.returncode)
    if args.action in ("plan", "prepare", "start"):
        data = json.load(sys.stdin)
        if args.action != "plan":
            require("matrix" in data, "TLC acceptance matrix required")
        state = plan(data, source)
        if args.action == "start":
            state["version"] = 3
            state["complexity"] = data["complexity"]
            state["decisions"] = acceptance.decisions(data,"qa" in state["models"])
            if "qa" in state["models"]:
                count = data.get("independentCount")
                require("{report}" in state["gates"].get("independent", []) and type(count) is int and count > 0,
                        "declare the independent gate and independentCount")
                inventory = data["independentIds"]
                require(isinstance(inventory,list) and len(inventory)==count
                        and all(isinstance(pair,list) and len(pair)==2 and all(isinstance(x,str) for x in pair)
                                and pair[1].strip() for pair in inventory)
                        and len(set(map(tuple,inventory)))==count,"freeze distinct [class, name] pairs")
                state["independentIds"] = sorted(inventory)
                state["independentCount"] = count
        with path.open("x") as stream:
            json.dump(state, stream)
    else:
        state = json.loads(path.read_text())
        if args.action in ("brief","resume"):
            before = status(state,source)
            require(state.get("version")==3 and not before["stop"] and
                    not any(k.startswith("stale:") for k in before["pending"]), "need current v3 evidence")
            if args.action == "brief":
                roles = set(state["models"])
                if "qa" in roles:
                    roles.add("design")
                require(len(args.command)==1 and args.command[0] in roles, "expected a planned role")
                print(json.dumps(acceptance.brief(state,source,args.command[0])))
                return
            require(not before["passed"], "already approved")
            data = json.load(sys.stdin)
            current = acceptance.brief(state,source,"engineer")
            require(field(data,"writer")==current["writer"] and field(data,"digest")==current["digest"],
                    "stale writer handoff")
            successor = field(data,"successor")
            used = {e["session"] for e in state["events"]}
            used.update(t["successor"] for t in state.get("transfers",[]))
            require(successor not in used, "successor must be a fresh session")
            state.setdefault("transfers",[]).append(dict(writer=current["writer"],successor=successor,
                                                        digest=current["digest"],source=source))
        if args.action == "supplement":
            reason = status(state,source)["next"]
            require(reason in ("evidence_required","decision_required"), "no open request")
            last = next(e for e in reversed(state["events"]) if e["source"] == source and e["result"] == reason)
            note = field(json.load(sys.stdin), "note")
            require(len(note) <= 2000, "use a concise decision or evidence reference")
            state.setdefault("supplements", {})[last["digest"]] = note
        if args.action == "report":
            require(len(args.command)==1,"report requires md or csv")
            engineer_runtime.report(state,args.command[0])
            return
        if args.action == "handoff":
            require(state.get("version")==3 and not any(k.startswith("stale:") for k in status(state,source)["pending"]), "need current v3 evidence")
            print(json.dumps(acceptance.handoff(state,source)))
            return
        if args.action == "bundle":
            require(not any(k.startswith("stale:") for k in status(state,source)["pending"]), "stale evidence")
            print(json.dumps(acceptance.bundle(state,source)))
            return
        if args.action == "gate":
            require(args.command and args.command[0] in state["gates"], "unknown gate")
            name, *command = args.command
            require(command == state["gates"][name], "gate command mismatch")
            before = status(state, source)
            require(not before["stop"] and "design" not in before["pending"]
                    and not any(s.startswith("stale:") for s in before["pending"]), "blocked")
            if name == "independent" and "independentCount" in state:
                design = next(e for e in state["events"] if e["stage"]=="design" and e["result"]=="pass")
                require(str(Path(design["suitePath"]).resolve()) in command, "pass frozen suite directory as an argument")
            if state["checks"].get(name) != source:
                independent = name == "independent" and "independentCount" in state
                with tempfile.TemporaryDirectory() as tmp:
                    report = Path(tmp)/"junit.xml"
                    argv = [str(report) if independent and arg == "{report}" else arg for arg in command]
                    run = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                    if independent and run.returncode == 0:
                        details = acceptance.independent_result(report, state["independentCount"], state["independentIds"])
                require(source == fingerprint(), "gate changed source")
                if run.returncode:
                    print(run.stdout.decode(errors="replace")[-1800:], file=sys.stderr)
                    sys.exit(run.returncode)
                if name == "independent" and "independentCount" in state:
                    require(not any(k.startswith("stale:") for k in status(state,source)["pending"]), "suite changed")
                state["checks"][name] = source
                state.setdefault("gateResults", {})[name] = dict(
                    command=command, source=source, sha256=hashlib.sha256(run.stdout).hexdigest(),
                    tail=run.stdout.decode(errors="replace")[-400:])
                if name == "independent" and "independentCount" in state:
                    state["gateResults"][name].update(suite=design["suite"], **details)
        if args.action == "record":
            record(state, json.load(sys.stdin), source)
        if args.action == "ingest":
            record(state, engineer_runtime.receipt(state, json.load(sys.stdin), source, path.parent), source)
        if args.action == "learn":
            require(status(state, source)["passed"], "learn only from verified delivery")
            engineer_runtime.learn(state, json.load(sys.stdin))
        if args.action in ("record", "gate", "ingest", "learn", "supplement", "resume"):
            with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as stream:
                json.dump(state, stream)
            os.replace(stream.name, path)
    result = status(state, source)
    print(json.dumps(result))
    if args.action == "status" and not result["passed"]:
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
