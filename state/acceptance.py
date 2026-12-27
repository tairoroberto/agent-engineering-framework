"""Bounded planning and verification for Engineer deliveries."""
import hashlib
import xml.etree.ElementTree as ET
import json
from pathlib import Path
import re
import subprocess


def impact(symbols):
    if not isinstance(symbols, list) or not 1 <= len(symbols) <= 32 or not all(
            isinstance(s, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{1,99}", s) for s in symbols):
        raise ValueError("provide 1-32 source symbols")
    # Only emit file names, never lines or values from project configuration.
    run = subprocess.run(["git", "grep", "-Ilz", "-wE", "|".join(sorted(set(symbols))),
                          "--", "*.php", "*.dart", "*.py", "*.ts", "*.js", "*.kt", "*.go",
                          "*.swift", "*.java", "*.rs", "*.cs", "*.tsx"], capture_output=True)
    if run.returncode not in (0, 1):
        raise ValueError("impact scan failed")
    matches = set(run.stdout.decode().strip("\0").split("\0")) - {""}
    files = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    architecture = {p for p in files if re.search(r"(?i)(arch(itecture)?test|test_architecture|architecture_test)\.", p)}
    tests = {p for p in matches if re.search(r"(?i)(^|/)tests?/|test\.", p)}
    groups = {"architecture": architecture, "tests": tests - architecture, "consumers": matches - tests - architecture}
    return {key: {"count": len(paths), "paths": sorted(paths)[:30]} for key, paths in groups.items()}


def prepare(data, rank):
    matrix = data["matrix"]
    required = {"change"}
    if rank:
        required.update(("negative", "regression", "invariant"))
    if rank >= 2:
        required.update(("contract", "concurrency", "rollback"))
    if not isinstance(matrix, dict) or not required <= matrix.keys():
        raise ValueError(f"missing acceptance dimensions: {sorted(required)}")
    cases = {}
    for name, row in matrix.items():
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                                                for k in ("expected", "test")):
            raise ValueError(f"missing behavior or test: {name}")
        cases[name] = row["test"].strip()
    if len(set(cases.values())) != len(cases):
        raise ValueError("use distinguishable case names")
    gates = data.get("gates", {})
    if (not isinstance(gates, dict) or (rank >= 2 and not gates)
            or any(not re.fullmatch(r"[a-z][a-z0-9_-]*", key) or not isinstance(command, list)
                   or not command or not all(isinstance(arg, str) and arg for arg in command)
                   for key, command in gates.items())):
        raise ValueError("declare required gate names and exact argument arrays")
    return dict(matrix=matrix, cases=cases, impact=impact(data["symbols"]) if rank or data.get("symbols") else {},
                gates=gates, checks={}, version=2)


def suite_hash(path):
    folder = Path(path)
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError("missing frozen suite")
    digest = hashlib.sha256()
    count = 0
    for file in sorted(folder.rglob("*")):
        if file.is_symlink():
            raise ValueError("unexpected link in suite")
        if file.is_file():
            count += 1
            digest.update(file.relative_to(folder).as_posix().encode() + b"\0" + hashlib.sha256(file.read_bytes()).digest())
    if not count:
        raise ValueError("empty suite")
    return digest.hexdigest()


def verify_cases(cases, output):
    lines = re.sub(r"\x1b\[[0-9;]*m", "", output).splitlines()
    hits = set()
    for name in cases.values():
        matches = [i for i, line in enumerate(lines)
                   if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", line)
                   and re.search(r"^\s*(?:[✓✔]|PASS\s)|\b(?:PASSED|ok)\s*(?:\[.*\])?\s*$", line)
                   and not re.search(r"\b(?:skipped|pending|incomplete|failed)\b", line, re.I)]
        if not matches or hits.intersection(matches):
            raise ValueError(f"missing PASS for case in verbose test output: {name}")
        hits.update(matches)
    if re.search(r"Ran 0 tests|No tests (found|executed)|(?<!\d)0 passed\b", output):
        raise ValueError("empty suite")


def digest_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def next_step(pending, stop):
    if stop:
        return "stop"
    if pending:
        return pending[0]
    return "ready"


def summary(state):
    events = state["events"]
    by_role = {role: sum(e["tokens"] for e in events if e["role"] == role)
               for role in state["models"]}
    findings = [e.get("finding") for e in events if e.get("finding")]
    return dict(repeatedReads=sum(e.get("repeatedReads", 0) for e in events),
                byRole=by_role, findings=findings[-3:], attempts=len({e["source"] for e in events
                if e["stage"] == "tests"}), impact=state["impact"])


def verify_red(name, reason, output, filtered):
    text = re.sub(r"\x1b\[[0-9;]*m", "", output)
    pattern = r"(?<!\w)" + re.escape(name) + r"(?!\w)"
    # Pest prints the assertion below the case list. Associate only an
    # unambiguous single failure with its single diagnostic section.
    failed = re.findall(r"^\s*[⨯✗]\s+(.+)$", text, re.M)
    sections = re.split(r"^\s*FAILED\s+", text, flags=re.M)
    if (len(failed) == 1 and re.search(pattern, failed[0]) and len(sections) == 2
            and len(re.findall(r"^\s*Tests:", text, re.M)) == 1
            and re.search(r"^\s*Tests:\s+1 failed\b", sections[1], re.M)
            and reason in sections[1].split("Tests:", 1)[0]):
        return
    if failed and re.search(r"^\s*Tests:", text, re.M):
        raise ValueError("ambiguous Pest RED")
    for line in text.splitlines():
        if (re.search(pattern, line) and re.search(r"⨯|✗|\bFAIL(?:ED)?\b|AssertionError", line)
                and (reason in line or (filtered and reason in text and re.search(r"\b1 failed\b", text)))):
            return
    raise ValueError("unrelated RED")


def verify_exact(cases, output):
    """Match complete verbose IDs, including each declared parameter value."""
    rows = []
    for line in re.sub(r"\x1b\[[0-9;]*m", "", output).splitlines():
        line = re.sub(r"\s+[\d.]+m?s\s*$", "", line.strip())
        match = re.fullmatch(r"(✓|✔|PASS|⨯|✗|FAIL|[-↓])\s+(?:it )?(.+)", line)
        if match:
            name = match[2].strip()
            ok = match[1] in ("✓", "✔", "PASS")
            if not ok:
                name = re.sub(r"\s+(?:\.\.\. )?(?:skipped|pending|incomplete|failed)$", "", name, flags=re.I)
            rows.append((name, ok))
        else:
            match = re.fullmatch(r"(.+?)\s+(?:\.\.\. )?(ok|PASSED|FAILED|SKIPPED|skipped|ERROR)(?:\s+\[.*\])?", line)
            if match:
                rows.append((match[1], match[2] in ("ok", "PASSED")))
    for name in cases.values():
        if [ok for case, ok in rows if case == name] != [True]:
            raise ValueError(f"expected exactly one PASS for {name}")
    if re.search(r"Ran 0 tests|No tests (found|executed)|(?<!\d)0 passed\b", output):
        raise ValueError("empty suite")


def independent_result(path, count, inventory=None):
    try:
        root = ET.parse(path)
    except ET.ParseError as exc:
        raise ValueError("invalid JUnit evidence") from exc
    ids = []
    for case in root.iter("testcase"):
        name = case.get("name", "").strip()
        if (not name or any(case.find(tag) is not None for tag in ("failure","error","skipped"))
                or case.get("status", "passed") not in ("passed","run","success")):
            raise ValueError("independent case missing or unsuccessful")
        ids.append([case.get("classname", case.get("class","")), name])
    if len(ids) != count or len(set(map(tuple,ids))) != count:
        raise ValueError("independent suite requires the full distinct PASS count")
    if inventory is not None and sorted(ids) != inventory:
        raise ValueError("frozen test inventory changed")
    return dict(ids=sorted(ids), reportHash=digest_file(path))


def active_events(state):
    # Retain the original design and unresolved blockers, never inherit approvals.
    boundary = state.get("revalidateFrom", 0)
    events = state["events"]
    if not boundary:
        return events
    latest = {(e["source"], e["stage"]): i for i, e in enumerate(events)}
    return [e for i, e in enumerate(events)
            if i >= boundary or e["stage"] == "design" or e["result"] == "fail"
            or (e["result"] in ("decision_required", "evidence_required")
                and latest[e["source"], e["stage"]] == i)]


def bundle(state, source):
    items = []
    for event in active_events(state):
        if event["source"] != source or event["stage"] == "usage":
            continue
        item = {key:event[key] for key in ("stage","result","digest","suite","finding","mutationDigest","mutatedCase") if key in event}
        if event["stage"] == "tests":
            item["command"] = json.loads(Path(event["evidence"]).read_text())["command"]
        if event["stage"] == "qa":
            item["execution"] = event.get("execution", "manual receipt")
        if event["digest"] in state.get("supplements", {}):
            item["supplement"] = state["supplements"][event["digest"]]
        items.append(item)
    return dict(source=source, cases=state["cases"], decisions=state.get("decisions",{}), evidence=items,
                gates={k:{field:value for field,value in v.items() if field!="ids"} for k,v in state.get("gateResults",{}).items() if state["checks"][k]==source})


def decisions(data, required):
    rows = data.get("decisions", {})
    if not isinstance(rows,dict) or (required and "change" not in rows):
        raise ValueError("map at least the change transition for QA")
    for case, row in rows.items():
        if (case not in data["matrix"] or not isinstance(row,dict)
                or not all(isinstance(row.get(k),str) and row[k].strip() for k in ("state","input","preserve"))):
            raise ValueError("decisions require a matrix ID, state, input and preserve")
    return rows


def mutation(green, mutant, name, reason):
    if (not mutant.get("source") or green["source"] == mutant["source"] or mutant["exit"] == 0
            or green["exit"] != 0 or green["command"] != mutant["command"] or not reason.strip()
            or reason in green["output"]):
        raise ValueError("invalid mutation proof")
    verify_exact({"target":name},green["output"])
    verify_failure_id(name,reason,mutant["output"])
    verify_red(name,reason,mutant["output"],False)


def verify_failure_id(name, reason, output):
    if re.search(r"ModuleNotFoundError|command not found|connection refused|could not connect",output,re.I):
        raise ValueError("environment failure")
    text = re.sub(r"\x1b\[[0-9;]*m", "", output)
    if not re.search(r"^\s*(?:⨯|✗|FAIL|FAILED)\s+(?:it )?" + re.escape(name)
                     + r"(?:\s+" + re.escape(reason) + r"|\s+[\d.]+m?s)?[ \t]*$", text,re.M):
        raise ValueError("missing exact failed test ID")


def snapshot():
    def git(*args):
        return subprocess.check_output(["git",*args]).decode()
    names = set(git("diff","--no-renames","--name-only","-z","HEAD","--").split("\0"))
    index = {}
    for row in git("ls-files","--stage","-z").split("\0"):
        if row:
            entry, path = row.split("\t",1)
            index.setdefault(path,[]).append(entry)
    names.update(git("ls-files","-z","--others","--exclude-standard").split("\0"))
    files = {}
    for name in sorted(names):
        if not name or name.startswith(".agent-managed/"):
            continue
        path = Path(name)
        disk = [digest_file(path),path.stat().st_mode] if path.is_file() else None
        files[name] = [disk,index.get(name)]
    # Include the index side of an unstaged edit even if the disk is restored.
    local = subprocess.check_output(["git","diff","--binary","--no-ext-diff","--no-textconv","--"])
    return dict(head=git("rev-parse","HEAD").strip(), files=files,
                localDigest=hashlib.sha256(local).hexdigest())


def handoff(state,source):
    events = active_events(state)
    design = next((e for e in events if e["stage"]=="design" and e["result"]=="pass"),{})
    review = next((e for e in reversed(events) if e["stage"]=="reviewer"),{})
    current = snapshot()
    previous = review.get("snapshot",{}) if review in state["events"][state.get("revalidateFrom", 0):] else {}
    full = (previous.get("head") != current["head"]
            or previous.get("localDigest") != current["localDigest"])
    old = previous.get("files",{})
    files = current["files"]
    changed = sorted(k for k in old.keys() | files.keys()
                     if full or k not in old or k not in files or files[k] != old[k])
    info = dict(source=source, suite=design.get("suite"), design=design.get("digest"),
                model=state["models"].get("qa"), cases=state["cases"],decisions=state["decisions"],
                fullReview=full,changed=changed,previousReview=review.get("digest"),
                findings=summary(state)["findings"],evidence=[e["digest"] for e in events
                if e["source"]==source and e["stage"]!="usage"],supplements=state.get("supplements",{}))
    info["digest"] = hashlib.sha256(json.dumps(info,sort_keys=True).encode()).hexdigest()
    return info


def writer(state):
    transfers = state.get("transfers", [])
    if transfers:
        return transfers[-1]["successor"]
    return next((e["session"] for e in state["events"] if e["role"] == "engineer"), None)


def brief(state, source, role):
    """Keep the original evidence local. Bind the small view to the entire ledger."""
    events = state["events"]
    last = next((e for e in reversed(active_events(state)) if e["stage"] == "tests" and e["source"] == source and e["result"] == "pass"), None)
    data = dict(role=role, model=state["models"]["qa" if role=="design" else role], source=source,
                cases=state["cases"], decisions=state["decisions"],
                findings=summary(state)["findings"])
    if role in ("design","qa"):
        data.pop("findings")
        data["expected"] = {key:row["expected"] for key,row in state["matrix"].items()}
    if role in ("qa","reviewer"):
        info = handoff(state,source)
        data["suite"] = info["suite"]
        if role == "qa":
            data["handoff"] = info["digest"]
        else:
            data.update(fullReview=info["fullReview"], changed=info["changed"],
                        previousReview=info["previousReview"])
    if role == "engineer":
        data["writer"] = writer(state)
        data["remaining"] = state["budget"] - sum(e["tokens"] for e in events)
    if last:
        data["command"] = json.loads(Path(last["evidence"]).read_text())["command"]
    data["digest"] = hashlib.sha256(json.dumps([data,state],sort_keys=True).encode()).hexdigest()
    return data
