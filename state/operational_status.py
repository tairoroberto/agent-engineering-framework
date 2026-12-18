"""Read-only operational view of Git and existing project evidence (stdlib only)."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess


def git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True,
        timeout=10, check=False,
    )
    if result.returncode:
        raise ValueError(f"git {' '.join(args[:2])} unavailable at {root}")
    return result.stdout


def execution_mode(task: dict) -> str:
    """Display existing classification; never lower routing or verification floors."""
    if task.get("risk") in {"HIGH", "CRITICAL"}:
        return "CRITICAL"
    if task.get("complexity") not in {"LOW", "MEDIUM", "HIGH"} or task.get("risk") not in {"LOW", "MEDIUM"}:
        return "UNKNOWN"
    if task.get("complexity") == task.get("risk") == "LOW":
        return "FAST"
    return "STANDARD"


def evidence(root: Path, state_path: Path) -> dict:
    tasks, validations, errors = [], [], []
    if not (root / state_path).resolve().is_relative_to(root.resolve()):
        return {"tasks": [], "validations": [], "errors": ["State path resolves outside project"]}
    for path in sorted((root / state_path).glob("*/state.json")):
        try:
            if not path.resolve().is_relative_to(root.resolve()):
                raise ValueError("state resolves outside project")
            state = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(state, dict) or not isinstance(state.get("tasks"), dict):
                raise ValueError("invalid task state")
            for task_id, raw in state["tasks"].items():
                task = raw if isinstance(raw, dict) else {"status": raw}
                convergence = task.get("convergence") or {}
                review = state.get("gates", {}).get(f"reviewer-{task_id}", {})
                blocking = sum(item.get("severity") in {"BLOCKER", "MAJOR"}
                               for item in convergence.get("reviewFindings", []))
                tasks.append({"feature": path.parent.name, "task": task_id,
                              "status": task.get("status"), "mode": execution_mode(task),
                              "blockReason": task.get("blockReason"),
                              "recordedClosure": (convergence.get("developerClosure") or {}).get("status"),
                              "recordedReview": review.get("result"), "blockingFindings": blocking})
                for fingerprint, gate in convergence.get("gateLedger", {}).items():
                    validations.append({"feature": path.parent.name, "task": task_id,
                                        "kind": "gate", "fingerprint": fingerprint,
                                        "result": gate.get("result"), "at": gate.get("at"),
                                        "gateId": gate.get("gateId"), "current": "unverified"})
            review = state.get("featureReview")
            if isinstance(review, dict):
                validations.append({"feature": path.parent.name, "kind": "review",
                                    "result": review.get("status"), "current": "unverified"})
            # Preserve review receipts, without exposing prompts or free-form details.
            for task_id, task in state["tasks"].items():
                if isinstance(task, dict) and task.get("reviewIteration"):
                    validations.append({"feature": path.parent.name, "task": task_id,
                                        "kind": "review", "rounds": task["reviewIteration"],
                                        "current": "unverified"})
        except (OSError, UnicodeError, ValueError, TypeError, AttributeError):
            errors.append(f"Unreadable or invalid state: {path}")
    return {"tasks": tasks, "validations": validations, "errors": errors}


def processes() -> dict:
    """Names/PIDs only; command arguments may contain credentials."""
    try:
        result = subprocess.run(["ps", "-axo", "pid=,ppid=,comm="],
                                capture_output=True, text=True, timeout=5, check=False)
        if result.returncode:
            return {"availability": "unknown", "items": []}
        items = []
        for line in result.stdout.splitlines():
            fields = line.strip().split(None, 2)
            if len(fields) == 3 and Path(fields[2]).name.lower() in {"codex", "opencode", "agent-kit"}:
                items.append({"pid": int(fields[0]), "ppid": int(fields[1]),
                              "name": Path(fields[2]).name, "projectOwnership": "unknown"})
        return {"availability": "observed", "items": items}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"availability": "unknown", "items": []}


def collect(root: Path, settings: dict) -> dict:
    relative = Path(str(settings.get("path", ".specs/features")))
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("state.path must stay inside the project")
    report = {"schemaVersion": 1, "kind": "OperationalStatus", "worktrees": [],
              "branches": [], "errors": [], "processes": processes(),
              "tokens": {"availability": "unknown"}}
    try:
        records = git(root, "worktree", "list", "--porcelain", "-z").split("\0\0")
        for record in records:
            tree = {}
            for field in record.split("\0"):
                key, _, value = field.partition(" ")
                if key in {"worktree", "HEAD", "branch", "prunable", "locked"}:
                    tree[key] = value
            if "worktree" not in tree:
                continue
            location = Path(tree["worktree"])
            tree["available"] = location.is_dir()
            if tree["available"]:
                try:
                    # NUL records retain filenames containing spaces/newlines.
                    fields = iter(git(location, "status", "--porcelain=v1", "-z").split("\0")[:-1])
                    tree["changes"] = []
                    for field in fields:
                        change = {"status": field[:2], "path": field[3:]}
                        if "R" in field[:2] or "C" in field[:2]:
                            change["originalPath"] = next(fields, "")
                        tree["changes"].append(change)
                    tree.update(evidence(location, relative))
                except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                    tree["errors"] = [str(error)]
            report["worktrees"].append(tree)
        refs = git(root, "for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads").splitlines()
        branches = [ref.split()[0] for ref in refs]
        heads = dict(ref.split() for ref in refs)
        base = "main" if "main" in branches else None
        report["integrationTarget"] = base
        for branch in branches:
            pending = None if base is None else git(root, "rev-list", f"{base}..{branch}").splitlines()
            report["branches"].append({"name": branch, "head": heads[branch], "pendingCommits": pending})
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        report["errors"].append(str(error))
        if not report["worktrees"]:
            report["worktrees"].append({"worktree": str(root), "available": True,
                                        **evidence(root, relative)})
    tasks = [task for tree in report["worktrees"] for task in tree.get("tasks", [])]
    report["counts"] = {"completed": sum(t["status"] == "passed" for t in tasks),
                        "active": sum(t["status"] in {"implementing", "in_progress", "gates", "reviewing", "fixing", "qa"} for t in tasks),
                        "blocked": sum(t["status"] in {"blocked", "escalated", "failed"} for t in tasks),
                        "ready": sum(t["status"] in {"ready", "pending"} for t in tasks)}
    report["countScope"] = "per worktree; copies of a task are counted separately"
    report["nextAction"] = (
        "Resolve unavailable evidence before integration" if report["errors"] or any(t.get("errors") for t in report["worktrees"])
        else "Resolve blocked tasks; preserve dirty and unintegrated worktrees" if report["counts"]["blocked"]
        else "Review pending commits and obtain integration authorization" if any(b["pendingCommits"] for b in report["branches"])
        else "Continue ready tasks using current scoped evidence"
    )
    return report


def render(report: dict) -> str:
    counts = " ".join(f"{key}={value}" for key, value in report["counts"].items())
    lines = [f"TASKS (per worktree): {counts}"]
    for tree in report["worktrees"]:
        dirty = len(tree["changes"]) if "changes" in tree else "unknown"
        validations = len(tree["validations"]) if "validations" in tree else "unknown"
        lines.append(f"WORKTREE: {tree['worktree']} branch={tree.get('branch', 'detached')} "
                     f"available={tree['available']} dirty={dirty} "
                     f"validations={validations} (recorded; freshness unverified)")
        for task in tree.get("tasks", []):
            lines.append(f"  {task['feature']}/{task['task']}: {task['status']} {task['mode']}")
            if task.get("recordedClosure") or task.get("recordedReview") or task.get("blockingFindings"):
                lines.append(f"    Recorded: closure={task['recordedClosure'] or 'unknown'} "
                             f"review={task['recordedReview'] or 'unknown'} blocking={task['blockingFindings']}")
        results = {}
        for item in tree.get("validations", []):
            result = item.get("result", "review-recorded")
            results[result] = results.get(result, 0) + 1
        if results:
            lines.append("  EVIDENCE: " + json.dumps(results, sort_keys=True))
        lines.extend(f"  ERROR: {error}" for error in tree.get("errors", []))
    for branch in report["branches"]:
        pending = branch["pendingCommits"]
        lines.append(f"BRANCH: {branch['name']} pending={len(pending) if pending is not None else 'unknown'}")
    lines.append(f"PROCESSES: {report['processes']['availability']} "
                 f"candidates={len(report['processes']['items'])}; project ownership unknown")
    tokens = report["tokens"]
    lines.append("TOKENS: " + (json.dumps(tokens["models"], sort_keys=True) if "models" in tokens else "unknown"))
    if tokens.get("partial"):
        lines.append(f"TOKEN COVERAGE: partial/unknown; invalidEntries={tokens.get('invalidEntries', 0)}")
    lines.extend(f"ERROR: {error}" for error in report["errors"])
    lines.append(f"NEXT: {report['nextAction']}")
    return "\n".join(lines)
