"""Summarize OpenCode tool activity locally without retaining tool payloads."""

from __future__ import annotations

import json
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


def observe_output(output: str) -> tuple[dict[str, Any] | None, str]:
    parts: list[dict[str, Any]] = []
    started_at = None
    usage: dict[str, int] = {}
    incomplete = set()
    reply = ""
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if started_at is None and event.get("type") == "step_start":
            started_at = event.get("timestamp")
        part = event.get("part")
        if not isinstance(part, dict):
            continue
        if event.get("type") == "tool_use":
            parts.append(part)
            reply = ""
        elif event.get("type") == "text" and isinstance(part.get("text"), str):
            reply = part["text"]
        elif event.get("type") == "step_finish":
            counts = observed_tokens(part.get("tokens"))
            incomplete.update({"observedInputTokens", "observedOutputTokens", "observedCacheReadTokens"} - counts.keys())
            for key, value in counts.items():
                usage[key] = usage.get(key, 0) + value
    for key in incomplete:
        usage.pop(key, None)
    observation = {**summarize(parts, started_at), **usage} if parts or usage or started_at is not None else None
    return observation, reply
