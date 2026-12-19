"""Deterministic lifecycle events; task identity comes from explicit project config."""

import argparse
import json
import os
from pathlib import Path

try:
    from . import execution
except ImportError:
    import execution


def handle(root: Path, event: str) -> dict:
    if os.environ.get("AGENT_FRAMEWORK_GATE_ACTIVE"):
        raise ValueError("REENTRANT_LIFECYCLE")
    if execution.tomllib is None:
        raise ValueError("LIFECYCLE_UNSUPPORTED: Python 3.11+ required")
    with (root / ".agent-framework.toml").open("rb") as stream:
        settings = execution.tomllib.load(stream).get("lifecycle", {})
    if not isinstance(settings, dict) or settings.get("enabled") is not True:
        return {"result": "DISABLED"}
    if event == "enabled":
        return {"result": "ENABLED"}
    feature, task, scope = settings.get("feature"), settings.get("task"), settings.get("scope")
    tool = execution.state_tool
    if (not isinstance(feature, str) or not tool.FEATURE_RE.fullmatch(feature) or ".." in feature
            or not tool.WORK_ITEM_RE.fullmatch(str(task)) or not isinstance(scope, list)
            or any(not isinstance(item, str) for item in scope)):
        raise ValueError("LIFECYCLE_TASK_REQUIRED")
    state = tool.load(feature)
    saved = state.get("checkpoint")
    if saved is not None:
        previous = state["tasks"].get(saved["task"], {})
        completed = (previous.get("status") == saved["status"] == "passed"
                     and not saved["pendingActions"])
        matches = saved["task"] == task and tool.normalized_scope(saved["scope"]) == tool.normalized_scope(scope)
        if not matches:
            if event == "resume" or not completed:
                raise ValueError("LIFECYCLE_CHECKPOINT_MISMATCH")
            saved = None
    if event == "resume":
        return execution.recover(root, feature)
    if event in {"before-compact", "before-stop"}:
        if saved is not None:
            recovered = execution.recover(root, feature)
            if recovered["status"] != "READY":
                return recovered
            value = recovered["checkpoint"]
        else:
            passed = tool.task_record(state, task).get("status") == "passed"
            pending = [] if passed else ["resume-from-canonical-state"]
            value = execution.checkpoint(root, feature, task, scope, pending)
        return {"result": "CHECKPOINTED", "references": value["references"],
                "state": f".specs/features/{feature}/state.json"}
    if event == "checkpoint":
        name = settings.get("checkpoint")
        if not isinstance(name, str):
            raise ValueError("LIFECYCLE_CHECKPOINT_REQUIRED")
        return execution.run_task_checkpoint(root, feature, task, name)
    raise ValueError("unsupported lifecycle event")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event", choices=("enabled", "before-compact", "before-stop", "resume", "checkpoint"))
    args = parser.parse_args()
    value = handle(Path.cwd(), args.event)
    print(json.dumps(value))
    if value.get("result") in {"FAIL", "EXTERNAL"} or value.get("status") in {"SOURCE_CHANGED", "STATE_CHANGED"}:
        raise SystemExit(1)
