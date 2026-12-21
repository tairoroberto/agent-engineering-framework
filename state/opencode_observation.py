"""Summarize OpenCode tool activity locally without retaining tool payloads."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
import posixpath
import re
import shlex
from typing import Any, Iterable

TEST_COMMAND = re.compile(r"^(?:(?:flutter|dart|npm|pnpm|yarn|cargo|go) test|pytest|python3? -m (?:pytest|unittest))(?:\s|$)")


def object_fields(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def shell_command(command: str) -> str:
    prefix = re.match(r"^rtk\s+(?:proxy\s+)?", command)
    return command[prefix.end():] if prefix else command


def lookup_target(tool: str, inputs: dict[str, Any], command: str) -> tuple[str, str] | None:
    if tool in {"glob", "grep", "read", "list"}:
        pattern = inputs.get("filePath") or inputs.get("path") or inputs.get("pattern")
        if isinstance(pattern, str) and pattern:
            if tool == "glob" and not any(char in pattern for char in "*?[]{}"):
                return "filename", posixpath.basename(pattern)
            path = inputs.get("path") if tool in {"glob", "grep"} else None
            return tool, repr((path, pattern, inputs.get("offset"), inputs.get("limit")))
    if tool in {"bash", "shell"} and command.startswith("find "):
        try:
            args = shlex.split(command)
            name = args[args.index("-name") + 1]
        except (ValueError, IndexError):
            return None
        root = args[1] if len(args) > 1 else ""
        if root == ".":
            return "filename", name
        return "find", repr((root, name))
    return None


def summarize(parts: Iterable[dict[str, Any]], started_at: int | None) -> dict[str, int | str]:
    counts: dict[str, int | str] = {
        "mode": "shadow", "toolCalls": 0, "discoveryCalls": 0,
        "repeatedLookups": 0, "observedPermissionDenials": 0,
    }
    recent: list[tuple[str, str]] = []
    for part in parts:
        if part.get("type") != "tool":
            continue
        counts["toolCalls"] += 1
        state = object_fields(part.get("state"))
        inputs = object_fields(state.get("input"))
        error = state.get("error")
        if ((isinstance(error, dict) and error.get("type") == "permission.rejected")
                or (isinstance(error, str) and error.lower().startswith("permission denied"))):
            counts["observedPermissionDenials"] += 1
        tool = part.get("tool") or part.get("name")
        command = shell_command(str(inputs.get("command", "")))
        if tool in {"shell", "bash"} and TEST_COMMAND.match(command):
            state_time = object_fields(state.get("time"))
            part_time = object_fields(part.get("time"))
            timestamp = state_time.get("start") or part_time.get("created")
            if "timeToFirstTestMs" not in counts and isinstance(timestamp, int) and isinstance(started_at, int) and timestamp >= started_at:
                counts["timeToFirstTestMs"] = timestamp - started_at
        target = lookup_target(tool, inputs, command)
        if target:
            counts["discoveryCalls"] += 1
            if target in recent:
                counts["repeatedLookups"] += 1
            recent = [*recent[-4:], target]
        elif tool not in {"skill"}:
            recent.clear()
    return counts


def observed_tokens(tokens: Any) -> dict[str, int]:
    if not isinstance(tokens, dict):
        return {}
    cache = tokens.get("cache")
    fields = {
        "observedInputTokens": tokens.get("input"),
        "observedOutputTokens": tokens.get("output"),
        "observedReasoningTokens": tokens.get("reasoning"),
        "observedCacheWriteTokens": cache.get("write") if isinstance(cache, dict) else None,
        "observedCacheReadTokens": cache.get("read") if isinstance(cache, dict) else None,
    }
    return {key: value for key, value in fields.items() if type(value) is int and value >= 0}


def assistant_parts(messages: list[Any]) -> Iterable[dict[str, Any]]:
    for message in messages:
        if not isinstance(message, dict):
            continue
        if message.get("type") == "assistant":
            parts = message.get("content")
        elif object_fields(message.get("info")).get("role") == "assistant":
            parts = message.get("parts")
        else:
            continue
        if isinstance(parts, list):
            yield from (part for part in parts if isinstance(part, dict))


def observe_export(data: dict[str, Any]) -> dict[str, Any]:
    messages = data.get("messages")
    info = data.get("info")
    if not isinstance(info, dict) or not isinstance(messages, list):
        raise ValueError("expected an OpenCode session export with info and messages")
    started_at = object_fields(info.get("time")).get("created")
    summary = summarize(assistant_parts(messages), started_at)
    return {**summary, **observed_tokens(info.get("tokens"))}


def native_usage(root: Path, database: Path | None, session: str, started: int, *,
                 agent: str | None = None, message: str | None = None, reply: str = "") -> dict:
    """OpenCode v2 may omit the last step_finish. Read counters only."""
    if not re.fullmatch(r"ses_[a-zA-Z0-9_-]{10,100}", session):
        return {}
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    db = database or data / "opencode/opencode.db"
    try:
        if not db.is_absolute() or db.is_symlink() or not db.is_file():
            return {}
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.25)) as conn:
            row = conn.execute(
                "SELECT tokens_input,tokens_output,tokens_reasoning,tokens_cache_read,tokens_cache_write "
                "FROM session_v2 WHERE id=? AND directory=? AND (time_busy IS NULL OR time_busy < time_idle) "
                "AND ? BETWEEN time_created AND time_idle",
                (session, str(root.resolve()), started)).fetchone()
            identity = {}
            if row and agent and isinstance(message, str) and message and reply:
                # Only the final assistant message qualifies. A model chosen
                # in session settings does not prove who produced the reply.
                try:
                    match = conn.execute("""
                        SELECT json_extract(m.data,'$.model.providerID'), json_extract(m.data,'$.model.id'),
                               (SELECT count(*) FROM session_message WHERE session_id=s.id AND type='assistant')
                        FROM session_message m JOIN session_v2 s ON s.id=m.session_id
                        WHERE m.session_id=? AND m.id=? AND m.type='assistant'
                        AND s.idle_outcome='succeeded' AND json_extract(m.data,'$.agent')=?
                        AND json_extract(m.data,'$.finish')='stop'
                        AND m.seq=(SELECT max(seq) FROM session_message WHERE session_id=s.id AND type='assistant')
                        AND EXISTS (SELECT 1 FROM json_each(m.data,'$.content') part
                                    WHERE json_extract(part.value,'$.type')='text'
                                    AND trim(json_extract(part.value,'$.text'))=trim(?))
                    """, (session, message, agent, reply)).fetchone()
                    if match and all(isinstance(x, str) and x for x in match[:2]):
                        identity = {"effectiveModel": "/".join(match[:2]), "observedModelCalls": match[2]}
                except sqlite3.Error:
                    pass  # Older schemas can still supply usage.
    except (OSError, sqlite3.Error, OverflowError):
        return {}
    if not row or any(type(n) is not int or n < 0 for n in row):
        return {}
    return {**identity, "observedInputTokens": row[0], "observedOutputTokens": row[1],
            "observedReasoningTokens": row[2], "observedCacheReadTokens": row[3],
            "observedCacheWriteTokens": row[4], "usageSource": "opencode-session-v2"}


def observe_output(output: str, *, root: Path | None = None, database: Path | None = None, agent: str | None = None) -> tuple[dict[str, Any] | None, str]:
    parts: list[dict[str, Any]] = []
    started_at = None
    usage: dict[str, int] = {}
    incomplete = set()
    sessions = set()
    starts = finishes = 0
    seen_steps = set()
    reply = ""
    message = None
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if isinstance(event.get("sessionID"), str):
            sessions.add(event["sessionID"])
        if event.get("type") == "step_start":
            starts += 1
            if started_at is None:
                started_at = event.get("timestamp")
        part = event.get("part")
        if not isinstance(part, dict):
            continue
        if event.get("type") == "tool_use":
            parts.append(part)
            reply = ""
        elif event.get("type") == "text" and isinstance(part.get("text"), str):
            reply = part["text"]
            message = part.get("messageID") if event.get("sessionID") in sessions else None
        elif event.get("type") == "step_finish":
            step_id = part.get("id")
            if isinstance(step_id, str):
                if step_id in seen_steps:
                    continue
                seen_steps.add(step_id)
            finishes += 1
            counts = observed_tokens(part.get("tokens"))
            incomplete.update({"observedInputTokens", "observedOutputTokens", "observedCacheReadTokens",
                               "observedCacheWriteTokens", "observedReasoningTokens"} - counts.keys())
            for key, value in counts.items():
                usage[key] = usage.get(key, 0) + value
    for key in incomplete:
        usage.pop(key, None)
    if starts > finishes or len(sessions) > 1:
        usage = {}
    if root and len(sessions) == 1 and type(started_at) is int:
        usage = native_usage(root, database, sessions.pop(), started_at,
                             agent=agent, message=message, reply=reply) or usage
    observation = {**summarize(parts, started_at), **usage} if parts or usage or started_at is not None else None
    return observation, reply
