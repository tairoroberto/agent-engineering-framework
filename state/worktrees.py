"""Explicit worktree lifecycle with common-directory ownership/resource leases."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import uuid

try:
    from .execution import git
except ImportError:
    from execution import git


@contextmanager
def registry(root: Path):
    common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    with (common / "agent-framework-worktrees.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = common / "agent-framework-worktrees.json"
        records = json.loads(path.read_text()) if path.exists() else {}
        if not isinstance(records, dict):
            raise ValueError("invalid worktree registry")
        def persist():
            temporary = path.with_suffix(f".{os.getpid()}.tmp")
            temporary.write_text(json.dumps(records, indent=2) + "\n")
            os.replace(temporary, path)
        # A surviving Git child must keep reservations locked if its parent dies.
        yield common, records, persist, lock.fileno()


def key_for(feature: str, task: str) -> str:
    if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,80}", value) for value in (feature, task)):
        raise ValueError("invalid feature/task identity")
    return f"{feature}/{task}"


def create(root: Path, feature: str, task: str, *, owner: str, run_id: str,
           scope: list[str], resources: list[str] | None = None, capacity: int = 2) -> dict:
    key = key_for(feature, task)
    if not owner or not run_id:
        raise ValueError("owner and run identity required")
    if isinstance(capacity, bool) or not isinstance(capacity, int) or not 1 <= capacity <= 2:
        raise ValueError("capacity must be 1..2")
    if not scope or any(not isinstance(path, str) or not path.strip() or Path(path).is_absolute()
                        or ".." in Path(path).parts or Path(path) == Path(".") for path in scope):
        raise ValueError("invalid owned scope")
    scope = sorted(set(str(Path(path)) for path in scope))
    resources = sorted(set(resources or []))
    if any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,100}", value) for value in resources):
        raise ValueError("invalid resource")
    with registry(root) as (common, records, persist, lock_fd):
        if key in records:
            value = records[key]
            if any(value[field] != expected for field, expected in (
                ("owner", owner), ("run", run_id), ("scope", scope), ("resources", resources)
            )):
                raise ValueError("IDENTITY_MISMATCH: worktree already leased")
            if not Path(value["path"]).is_dir():
                raise ValueError("WORKTREE_MISSING: preserve lease for manual recovery")
            if value.get("lifecycle") != "active":
                raise ValueError("WORKTREE_RECOVERY_REQUIRED: interrupted lifecycle")
            return value
        for value in records.values():
            if set(resources) & set(value["resources"]):
                raise ValueError("RESOURCE_BUSY")
            if any(Path(a) == Path(b) or Path(a) in Path(b).parents or Path(b) in Path(a).parents
                   for a in scope for b in value["scope"]):
                raise ValueError("SCOPE_CONFLICT")
        if len(records) >= capacity:
            raise ValueError("CAPACITY_EXHAUSTED")
        base = git(root, "rev-parse", "HEAD")
        branch = f"agent/{key}-{uuid.uuid4().hex[:8]}"
        path = common / "agent-workspaces" / feature / task
        path.parent.mkdir(parents=True, exist_ok=True)
        value = {"feature": feature, "task": task, "owner": owner, "run": run_id,
                 "path": str(path), "branch": branch, "base": base,
                 "scope": scope, "resources": resources, "lifecycle": "creating"}
        records[key] = value
        # Reserve resources durably before Git creates any independently writable checkout.
        persist()
        git(root, "worktree", "add", "-b", branch, str(path), base, pass_fds=(lock_fd,))
        value["lifecycle"] = "active"
        persist()
        return value


def inspect(root: Path) -> list[dict]:
    with registry(root) as (_common, records, _persist, _fd):
        values = []
        for value in records.values():
            path = Path(value["path"])
            health = "MISSING"
            if path.is_dir():
                health = "DIRTY" if git(path, "status", "--porcelain", "--untracked-files=all", "--ignored") else "CLEAN"
            if value.get("lifecycle") != "active":
                health = "RECOVERY_REQUIRED"
            values.append({**value, "health": health})
        return values


def release(root: Path, feature: str, task: str, *, owner: str, run_id: str) -> None:
    key = key_for(feature, task)
    with registry(root) as (_common, records, persist, lock_fd):
        value = records.get(key)
        if value is None:
            return
        if value.get("owner") != owner or value.get("run") != run_id:
            raise ValueError("IDENTITY_MISMATCH: release requires matching lease")
        path = Path(value["path"])
        guard_path = _common / f"agent-execution-{feature}-{task}.lock"
        with guard_path.open("a+") as guard:
            try:
                fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise ValueError("WORKTREE_EXECUTING: cannot release live worker") from error
        if value.get("lifecycle") in {"creating", "releasing"}:
            # A crash may precede Git add or follow Git remove. Never prune Git
            # metadata, checkout files or branches when reconciling a lease.
            try:
                path.lstat()
            except FileNotFoundError:
                fields = git(root, "worktree", "list", "--porcelain", "-z").split("\0")
                if (path == _common / "agent-workspaces" / feature / task
                        and f"worktree {path}" not in fields
                        and f"branch refs/heads/{value['branch']}" not in fields):
                    del records[key]
                    persist()
                    return
        if not path.is_dir():
            raise ValueError("WORKTREE_MISSING: recover explicitly before releasing")
        if (git(path, "rev-parse", "--show-toplevel") != str(path.resolve())
                or git(path, "branch", "--show-current") != value["branch"]):
            raise ValueError("IDENTITY_MISMATCH: worktree branch changed")
        if git(path, "status", "--porcelain", "--untracked-files=all", "--ignored"):
            raise ValueError("DIRTY_WORKTREE: preserve pending and ignored files")
        if git(path, "rev-parse", "HEAD") != value["base"]:
            raise ValueError("UNINTEGRATED_WORK: preserve committed implementation")
        value["lifecycle"] = "releasing"
        persist()
        git(root, "worktree", "remove", str(path), pass_fds=(lock_fd,))
        del records[key]
        persist()


@contextmanager
def execution_lease(root: Path, feature: str, task: str, owner: str, run_id: str):
    with registry(root) as (common, records, _persist, _fd):
        value = records.get(key_for(feature, task))
        if (not value or value.get("lifecycle") != "active" or value["owner"] != owner or value["run"] != run_id
                or Path(value["path"]).resolve() != root.resolve()
                or git(root, "branch", "--show-current") != value["branch"]):
            raise ValueError("WORKTREE_LEASE_MISMATCH")
        guard = (common / f"agent-execution-{feature}-{task}.lock").open("a+")
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            guard.close()
            raise ValueError("WORKTREE_EXECUTING")
    try:
        yield
    finally:
        guard.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("inspect")
    for command in ("create", "release"):
        item = sub.add_parser(command)
        item.add_argument("feature")
        item.add_argument("task")
        item.add_argument("--owner", required=True)
        item.add_argument("--run-id", required=True)
        if command == "create":
            item.add_argument("--scope", action="append", required=True)
            item.add_argument("--resource", action="append", default=[])
            item.add_argument("--capacity", type=int, default=2)
    args = parser.parse_args()
    if args.command == "inspect":
        print(json.dumps(inspect(args.root), indent=2))
    elif args.command == "release":
        release(args.root, args.feature, args.task, owner=args.owner, run_id=args.run_id)
    else:
        print(json.dumps(create(args.root, args.feature, args.task, owner=args.owner,
                                run_id=args.run_id, scope=args.scope, resources=args.resource,
                                capacity=args.capacity), indent=2))


if __name__ == "__main__":
    main()
