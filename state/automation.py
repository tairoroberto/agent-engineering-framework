"""Persist bounded fix reservations through the existing canonical state runtime."""

import json
from pathlib import Path
import subprocess
import sys

try:
    from . import state as state_tool
except ImportError:
    import state as state_tool


def reserve_fix(feature: str, task_id: str, plan_id: str, limit: int) -> dict:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 3:
        raise ValueError("autocorrection limit must be 1..3")
    state = state_tool.load(feature)
    task = state_tool.task_record(state, task_id)
    counters = state.setdefault("metrics", {}).setdefault("tasks", {}).setdefault(task_id, {})
    attempts = counters.get("automaticFixAttempts", 0)
    if isinstance(attempts, bool) or not isinstance(attempts, int) or attempts < 0:
        return {"result": "BLOCKED", "reason": "INVALID_FIX_COUNTER"}
    if task.get("status") in {"passed", "reviewing", "qa", "escalated"} or state.get("phase") == "human_escalation":
        return {"result": "BLOCKED", "reason": "TASK_NOT_FIXABLE"}
    if attempts >= limit:
        state_tool.block_for_convergence(state, task_id, "automatic_fix_budget", detail="automatic correction budget exhausted")
        state_tool.save(feature, state)
        return {"result": "BLOCKED", "reason": "AUTOCORRECTION_EXHAUSTED"}
    dispatch = state.get("dispatch")
    if isinstance(dispatch, dict) and dispatch.get("planId") != plan_id:
        return {"result": "BLOCKED", "reason": "PLAN_MISMATCH"}
    counters["automaticFixAttempts"] = attempts + 1
    task["convergence"]["developerClosure"] = None
    state_tool.save(feature, state)
    return {"result": "RESERVED", "attempt": attempts + 1}


def reserve(root: Path, feature: str, task: str, plan: str, limit: int) -> dict:
    completed = subprocess.run([sys.executable, str(Path(__file__)), feature, task, plan, str(limit)],
                               cwd=root, capture_output=True, text=True, check=False, timeout=15)
    try:
        value = json.loads(completed.stdout)
        if completed.returncode or not isinstance(value, dict):
            raise ValueError("invalid reservation")
        return value
    except ValueError:
        return {"result": "BLOCKED", "reason": "FIX_RESERVATION_FAILED"}


def eligibility(root: Path, feature: str, task: str, limit: int) -> bool:
    try:
        value = json.loads((root / ".specs/features" / feature / "state.json").read_text())
        record = value["tasks"][task]
        counter = value.get("metrics", {}).get("tasks", {}).get(task, {}).get("automaticFixAttempts", 0)
        return (isinstance(counter, int) and not isinstance(counter, bool) and 0 <= counter < limit
                and value.get("phase") != "human_escalation"
                and not record.get("convergence", {}).get("developerClosure")
                and record.get("status") not in {"passed", "reviewing", "qa", "escalated", "blocked"})
    except (OSError, ValueError, KeyError, TypeError):
        return False


if __name__ == "__main__":
    print(json.dumps(reserve_fix(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]))))
