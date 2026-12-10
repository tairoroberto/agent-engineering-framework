"""Launch at most two approved Developer plans in explicitly leased worktrees."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys

try:
    from . import activity, routing, worktrees
    from .execution import git
except ImportError:
    import activity, routing, worktrees
    from execution import git


def run_batch(jobs: list[dict]) -> list[dict]:
    if not isinstance(jobs, list) or not 1 <= len(jobs) <= 2:
        raise ValueError("PARALLEL_CAPACITY: one or two explicit jobs required")
    prepared = []
    for job in jobs:
        root = Path(job["root"]).resolve()
        plan = activity.load_plan(root, job["plan"], allow_state_change=True)
        if not any(role.get("role") == "developer" for role in plan.get("roles", [])):
            raise ValueError("DEVELOPER_PLAN_REQUIRED")
        common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
        records = worktrees.inspect(root)
        lease = next((record for record in records if Path(record["path"]).resolve() == root), None)
        if (lease is None or lease["feature"] != plan.get("feature") or lease["task"] != plan.get("task")
                or lease["owner"] != job.get("owner") or lease["run"] != job.get("run")
                or lease.get("lifecycle") != "active"
                or git(root, "branch", "--show-current") != lease["branch"]):
            raise ValueError("WORKTREE_LEASE_REQUIRED")
        path = root / ".specs/features" / str(plan["feature"]) / "tasks.md"
        tasks, _ = routing.parse_tasks(path)
        task = tasks[plan["task"]]
        state = activity.read_json(path.with_name("state.json"), "feature state")
        if routing.state_tool.validate_state(state, expected_feature=plan["feature"]):
            raise ValueError("INVALID_TASK_STATE")
        if (not task.parallelizable or state["tasks"][task.task_id]["status"] not in {"ready", "pending"}
                or any(state["tasks"].get(dep, {}).get("status") != "passed" for dep in task.dependencies)):
            raise ValueError("TASK_NOT_PARALLEL_READY")
        boundaries = sorted(value[5:].rstrip("/") for value in task.conflicts if value.startswith("file:"))
        if not boundaries or boundaries != sorted(value.rstrip("/") for value in lease["scope"]):
            raise ValueError("LEASE_SCOPE_MISMATCH")
        prepared.append((root, common, task, job))
    if len(prepared) == 2:
        left, right = prepared
        if left[1] != right[1] or left[0] == right[0]:
            raise ValueError("DISTINCT_SAME_REPOSITORY_WORKTREES_REQUIRED")
        if routing.tasks_conflict(left[2], right[2]):
            raise ValueError("PARALLEL_TASK_CONFLICT")

    def launch(item):
        root, _common, _task, job = item
        env = dict(os.environ, AGENT_FRAMEWORK_CONSUMER_ROOT=str(root))
        completed = subprocess.run([sys.executable, str(Path(__file__)), "worker", json.dumps(job)],
                                   cwd=root, env=env, text=True, capture_output=True, check=False)
        try:
            value = json.loads(completed.stdout)
        except ValueError:
            value = {"result": "BLOCKED", "reason": "WORKER_FAILED"}
        return {"root": str(root), "plan": job["plan"], "execution": value}

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(launch, prepared))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "worker"))
    parser.add_argument("value", help="JSON job-list path for run, approved plan ID for worker")
    args = parser.parse_args()
    if args.command == "worker":
        job = json.loads(args.value)
        root = Path.cwd().resolve()
        plan = activity.load_plan(root, job["plan"], allow_state_change=True)
        with worktrees.execution_lease(root, plan["feature"], plan["task"], job["owner"], job["run"]):
            value = activity.run_dispatch(root, job["plan"], "developer")
    else:
        value = run_batch(json.loads(Path(args.value).read_text()))
    print(json.dumps(value))


if __name__ == "__main__":
    main()
