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


def _labelled_digests(text, label):
    return {digest.lower() for digest in re.findall(
        r"(?<!\w)" + label + r"(?:[ \t]*[:=][ \t]*|[ \t]+)`?([0-9a-f]{64})(?![0-9a-f])", text, re.IGNORECASE)}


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
        if row["type"]=="step_finish":
            t = part.get("tokens") or {}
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
            SELECT m.seq, (SELECT count(*) FROM session_message
                            WHERE session_id=s.id AND type='assistant')
            FROM session_v2 s JOIN session_message m ON s.id=m.session_id
            JOIN session_part p ON p.session_id=s.id AND p.message_id=m.id
            WHERE s.id=? AND s.directory=? AND s.idle_outcome='succeeded'
            AND m.id=? AND m.type='assistant' AND p.type='text'
            AND m.seq=(SELECT max(seq) FROM session_message WHERE session_id=s.id AND type='assistant')
            AND json_extract(m.data,'$.model.providerID') || '/' || json_extract(m.data,'$.model.id')=?
            AND json_extract(m.data,'$.agent')=? AND json_extract(m.data,'$.finish')='stop'
            AND trim(json_extract(p.data,'$.text'))=trim(?)
        """,(session,str(Path.cwd()),last["messageID"],model,role,last["text"])).fetchone()
        prompt = None
        if found and v3:
            prompt = conn.execute("""
                SELECT id,seq,json_extract(data,'$.text') FROM session_message
                WHERE session_id=? AND type='user' ORDER BY seq DESC LIMIT 1
            """, (session,)).fetchone()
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
        previous = [e for e in state["events"] if e.get("session") == session]
        prior_count = previous[-1].get("nativeMessageTotal") if previous else 0
        event.update(calls=calls,readKeys=sorted(reads),endedMs=row["timestamp"],
                     nativeMessageTotal=found[1],
                     nativeMessages=found[1] - prior_count if type(prior_count) is int
                     and 0 <= prior_count <= found[1] else None)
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
        if not verdict or request.get("source") != source:
            raise ValueError("independent verdict and source required")
        expected = {"source": source}
        if stage in ("design", "qa"):
            expected["suite"] = request["suite"]
        if v3:
            for label, digest in expected.items():
                if _labelled_digests(last["text"], label) - {digest}:
                    raise ValueError("conflicting independent digest")
        if any(digest not in last["text"] for digest in expected.values()):
            # Native prompt is evidence of the exact challenge; do not make the
            # model transcribe cryptographic identifiers. Never use older prompts.
            if not (v3 and prompt and prompt[1] < found[0] and isinstance(prompt[2], str)
                    and all(_labelled_digests(prompt[2], label) == {digest}
                            for label, digest in expected.items())):
                raise ValueError("independent source/suite acknowledgment required")
            event["promptBinding"] = dict(message=prompt[0], sha256=hashlib.sha256(prompt[2].encode()).hexdigest())
        event["result"] = "fail" if verdict[1]=="CHANGE_REQUIRED" else verdict[1].lower()
        if stage in ("design","qa"):
            event.update(suite=request["suite"],suitePath=request["suitePath"])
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


def metrics(state):
    rows = []
    for e in state["events"]:
        calls = e.get("calls",[])
        first = calls[0] if calls else {}
        values = [c.get(k) for c in calls for k in ("input","output","reasoning")]
        stream_tokens = sum(values) if values and all(type(x) is int for x in values) else None
        elapsed = None
        if e.get("startedMs") is not None and e.get("endedMs") is not None:
            elapsed = e["endedMs"] - e["startedMs"]
        rows.append(dict(size=state.get("complexity"), role=e["role"], stage=e["stage"], result=e["result"],
                         uncached=e["tokens"],cached=e["cached"],ms=elapsed,
                         messages=stream_tokens,
                         firstCold=first.get("input") if (first.get("cache") or {}).get("read")==0 else None,
                         repeats=e.get("repeatedReads"), calls=len(calls) or None,
                         interventions=int(e.get("digest") in state.get("supplements",{})),
                         nativeMessages=e.get("nativeMessages"),
                         streamGap=e["tokens"] - stream_tokens
                         if e.get("meter") == "opencode" and stream_tokens is not None else None))
    return rows


def report(state, fmt):
    import csv
    import sys
    rows = metrics(state)
    if not rows:
        raise ValueError("no measurements")
    if fmt == "csv":
        writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    elif fmt == "md":
        print("| " + " | ".join(rows[0]) + " |")
        print("|" + "---|" * len(rows[0]))
        for row in rows:
            print("| " + " | ".join(str(x) if x is not None else "?" for x in row.values()) + " |")
        print("\nLedger tokens",sum(r["uncached"] for r in rows)," / cache",sum(r["cached"] for r in rows))
        for role in sorted({r["role"] for r in rows}):
            measured = [r for r in rows if r["role"] == role]
            print(role, "uncached", sum(r["uncached"] for r in measured),
                  "/ cache", sum(r["cached"] for r in measured))
        print("Test revisions", len({e["source"] for e in state["events"] if e["stage"] == "tests"}),
              "/ failed receipts", sum(e["result"] == "fail" for e in state["events"]),
              "/ repeated reads", sum(r["repeats"] or 0 for r in rows))
    else:
        raise ValueError("report requires csv or md")
