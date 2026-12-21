"""Local OpenCode receipts, bounded handoff and opt-in learning."""
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import shlex

if __package__:
    from .acceptance import verify_cases, verify_exact
else:
    from acceptance import verify_cases, verify_exact
import os
from contextlib import closing


def receipt(state, request, source, directory):
    stage = request["stage"]
    role = {"design": "qa", "tests": "engineer"}.get(stage, stage)
    model = state["models"][role]
    stream = Path(request["stream"])
    sessions = set()
    last = None
    v3 = state.get("version") == 3
    reads = set()
    prior = {key for e in state["events"] if e.get("source")==source and e.get("role")==role
             for key in e.get("readKeys", [])}
    calls = []
    repeats = 0
    start = None
    for line in stream.read_text().splitlines():
        row = json.loads(line)
        if row.get("type") == "error":
            raise ValueError("OpenCode error, account usage separately")
        sessions.add(row["sessionID"])
        start = start or row["timestamp"]
        part = row.get("part", {})
        if row["type"] == "text":
            last = part
        if row["type"]=="step_finish" and part.get("tokens"):
            t = part["tokens"]
            calls.append(dict(at=row["timestamp"],input=t.get("input"),output=t.get("output"),
                              reasoning=t.get("reasoning"),cache=t.get("cache")))
        if part.get("tool") in ("read", "grep", "glob"):
            key = json.dumps(part["state"]["input"], sort_keys=True)
            key = hashlib.sha256(json.dumps([part["tool"],key,part["state"].get("output")]).encode()).hexdigest()
            repeats += int(key in reads or key in prior)
            reads.add(key)
    if len(sessions) != 1 or not last:
        raise ValueError("one complete session required")
    session = sessions.pop()
    db = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "opencode/opencode.db"
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        found = conn.execute("""
            SELECT 1 FROM session_v2 s JOIN session_message m ON s.id=m.session_id
            JOIN session_part p ON p.session_id=s.id AND p.message_id=m.id
            WHERE s.id=? AND s.directory=? AND s.idle_outcome='succeeded'
            AND m.id=? AND m.type='assistant' AND p.type='text'
            AND m.seq=(SELECT max(seq) FROM session_message WHERE session_id=s.id AND type='assistant')
            AND json_extract(m.data,'$.model.providerID') || '/' || json_extract(m.data,'$.model.id')=?
            AND json_extract(m.data,'$.agent')=? AND json_extract(m.data,'$.finish')='stop'
            AND trim(json_extract(p.data,'$.text'))=trim(?)
        """,(session,str(Path.cwd()),last["messageID"],model,role,last["text"])).fetchone()
        if stage == "qa" and re.match(r"^\s*\**PASS\b", last["text"]):
            tests = next(e for e in reversed(state["events"]) if e["stage"] == "tests" and e["source"] == source)
            command = json.loads(Path(tests["evidence"]).read_text())["command"]
            runs = conn.execute("""
                SELECT json_extract(data,'$.state.input.command'),json_extract(data,'$.state.content'),
                       json_extract(data,'$.state.status'),json_extract(data,'$.state.metadata.exit')
                FROM session_part WHERE session_id=? AND time_created>=? AND type='tool'
                AND json_extract(data,'$.name') IN ('shell','bash')
                ORDER BY time_created DESC, ordinal DESC
            """, (session, start))
            for invocation, parts, status, code in runs:
                if invocation and shlex.split(invocation) == command:
                    if status != "completed" or code != 0:
                        raise ValueError("last independent execution did not pass")
                    output = "\n".join(p.get("text","") for p in json.loads(parts or "[]"))
                    (verify_exact if v3 else verify_cases)(state["cases"], output)
                    if re.search(r"(?<!\d)[1-9]\d* failed|\bFAIL(?:ED)?\b", output):
                        raise ValueError("QA run contains failures")
                    break
            else:
                raise ValueError("missing independent execution of focused command")
    if not found:
        raise ValueError("unverified OpenCode role/model or stale reply")
    if any(e.get("message") == last["messageID"] for e in state["events"]):
        raise ValueError("reply already accounted for")
    event = dict(message=last["messageID"],stage=stage, model=model, session=session, meter="opencode", startedMs=start,
                 source=source, verified=state["cases"], reads=len(reads), repeatedReads=repeats)
    if v3:
        event.update(calls=calls,readKeys=sorted(reads),endedMs=row["timestamp"])
        if stage == "qa" and re.match(r"^\s*\**PASS\b", last["text"]):
            event["execution"] = dict(command=command,output=output,exit=code)
    if stage == "tests":
        for key in ("evidence", "redOrMutation", "failure", "failedCase"):
            event[key] = request[key]
        if v3 and "mutation" in request:
            for key in ("mutation","mutatedCase","mutationReason"):
                event[key] = request[key]
        event["result"] = "pass"
    else:
        verdict = re.match(r"^\s*\**(PASS|FAIL|CHANGE_REQUIRED|EVIDENCE_REQUIRED|DECISION_REQUIRED)\b", last["text"])
        if not verdict or request.get("source") != source or source not in last["text"]:
            raise ValueError("independent verdict and source required")
        event["result"] = "fail" if verdict[1]=="CHANGE_REQUIRED" else verdict[1].lower()
        if stage in ("design","qa"):
            event.update(suite=request["suite"],suitePath=request["suitePath"])
            if request["suite"] not in last["text"]:
                raise ValueError("independent suite acknowledgment required")
        if v3 and stage=="qa" and request.get("handoff"):
            if request["handoff"] not in last["text"]:
                raise ValueError("acknowledge the QA handoff")
            event["handoff"] = request["handoff"]
        report = dict(event, findings=last["text"][:1500])
        content = json.dumps(report, sort_keys=True)
        path = directory / (hashlib.sha256(content.encode()).hexdigest() + ".json")
        if not path.exists():
            with path.open("x") as stream:
                stream.write(content)
        event["evidence"] = str(path)
    return event


def learn(state, data):
    scope = data["scope"]
    if scope not in ("project", "profile", "framework", "task"):
        raise ValueError("unknown learning scope")
    note = data["note"].strip()
    if not note or len(note) > 400 or "\n" in note:
        raise ValueError("use a short sanitized lesson")
    if not any(e["digest"] == data["evidence"] for e in state["events"]):
        raise ValueError("missing supporting receipt")
    # Candidates stay local to this task. Promotion requires explicit review.
    candidate = dict(scope=scope, note=note, evidence=data["evidence"])
    lessons = state.setdefault("candidates", [])
    if candidate not in lessons:
        lessons.append(candidate)
