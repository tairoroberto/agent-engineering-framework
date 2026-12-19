"""Opt-in deterministic gates and source-bound recovery in canonical state."""

from __future__ import annotations

import fcntl
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
try:
    import tomllib
except ImportError:  # Python 3.10 keeps checkpoint validation available.
    tomllib = None
from pathlib import Path

try:
    from . import state as state_tool
except ImportError:
    import state as state_tool


def git(root: Path, *args: str, pass_fds: tuple[int, ...] = ()) -> str:
    result = subprocess.run(["git", "--no-optional-locks", *args], cwd=root,
                            capture_output=True, text=True, timeout=15, check=False, pass_fds=pass_fds)
    if result.returncode:
        raise ValueError(f"GIT_FAILED: {' '.join(args[:2])}")
    return result.stdout.strip()


def identity(root: Path) -> dict:
    return {"repository": git(root, "rev-parse", "--show-toplevel"),
            "worktree": str(root.resolve()), "branch": git(root, "rev-parse", "--abbrev-ref", "HEAD"),
            "commit": git(root, "rev-parse", "HEAD")}


def checkpoint(root: Path, feature: str, task_id: str, scope: list[str], pending: list[str]) -> dict:
    state = state_tool.load(feature)
    state_tool.task_record(state, task_id)
    scope = state_tool.normalized_scope(scope)
    directory = state_tool.feature_dir(feature)
    references = [str((directory / name).relative_to(root))
                  for name in ("spec.md", "tasks.md", "design.md") if (directory / name).is_file()]
    value = {**identity(root), "task": task_id, "at": state_tool.now(),
             "scope": scope, "sourceFingerprint": state_tool.source_fingerprint(scope),
             "references": references,
             "artifactFingerprint": state_tool.source_fingerprint(references) if references else None,
             "gates": list(state.get("gates", {})), "pendingActions": pending,
             "model": state.get("lastModel"), "status": state["tasks"][task_id]["status"],
             "handoff": state.get("handoff")}
    value["stateFingerprint"] = recovery_state_fingerprint(state, task_id)
    state["checkpoint"] = value
    state_tool.save(feature, state)
    return value


def recover(root: Path, feature: str) -> dict:
    state = state_tool.load(feature)
    value = state.get("checkpoint")
    if not isinstance(value, dict):
        raise ValueError("CHECKPOINT_REQUIRED")
    errors = checkpoint_errors(value)
    if errors:
        raise ValueError("INVALID_CHECKPOINT: " + "; ".join(errors))
    state_tool.normalized_scope(value["scope"])
    if value["references"]:
        state_tool.normalized_scope(value["references"])
    current = identity(root)
    same = all(current[key] == value.get(key) for key in current)
    same = same and state_tool.source_fingerprint(value["scope"]) == value["sourceFingerprint"]
    if value.get("references"):
        same = same and state_tool.source_fingerprint(value["references"]) == value["artifactFingerprint"]
    state_changed = value["stateFingerprint"] != recovery_state_fingerprint(state, value["task"])
    status = "SOURCE_CHANGED" if not same else "STATE_CHANGED" if state_changed else "READY"
    return {"status": status, "checkpoint": value,
            "action": "Reconcile canonical state/source and rerun invalidated gates; preserve local changes" if status != "READY"
            else "Resume pending actions from canonical artifacts"}


def recovery_state_fingerprint(state: dict, task: str) -> str:
    return state_tool.canonical_fingerprint({"task": state.get("tasks", {}).get(task),
                                             "gates": state.get("gates"), "blocker": state.get("blocker"),
                                             "phase": state.get("phase"), "handoff": state.get("handoff")})


def checkpoint_errors(value: object) -> list[str]:
    if not isinstance(value, dict):
        return ["checkpoint must be object"]
    errors = []
    for key in ("repository", "worktree", "branch", "commit", "task", "at", "status"):
        if not isinstance(value.get(key), str) or not value[key].strip():
            errors.append(f"checkpoint requires {key}")
    if not state_tool.WORK_ITEM_RE.fullmatch(str(value.get("task", ""))):
        errors.append("checkpoint invalid task")
    for key in ("sourceFingerprint", "stateFingerprint"):
        if not state_tool.FINGERPRINT_RE.fullmatch(str(value.get(key, ""))):
            errors.append(f"checkpoint invalid {key}")
    for key in ("scope", "references", "pendingActions", "gates"):
        values = value.get(key)
        if not isinstance(values, list) or any(not isinstance(item, str) for item in values):
            errors.append(f"checkpoint invalid {key}")
        elif key in {"scope", "references"}:
            if key == "scope" and not values:
                errors.append("checkpoint empty scope")
            if any(not item.strip() or Path(item).is_absolute() or ".." in Path(item).parts for item in values):
                errors.append(f"checkpoint unsafe {key}")
    if value.get("references") and not state_tool.FINGERPRINT_RE.fullmatch(str(value.get("artifactFingerprint", ""))):
        errors.append("checkpoint invalid artifactFingerprint")
    return errors


def gate_configuration(root: Path, name: str) -> tuple[dict, dict[str, str], Path]:
    if tomllib is None:
        raise ValueError("GATE_CONFIGURATION_UNSUPPORTED: Python 3.11+ required for TOML gates")
    with (root / ".agent-framework.toml").open("rb") as stream:
        settings = tomllib.load(stream).get("quality", {}).get("gates", {}).get(name)
    if not isinstance(settings, dict):
        raise ValueError("GATE_NOT_CONFIGURED")
    if settings.get("environment") != "isolated-local":
        raise ValueError("UNSAFE_ENVIRONMENT: explicit isolated-local gate required")
    argv = settings.get("argv")
    if not isinstance(argv, list) or not argv or any(not isinstance(item, str) or not item or "\0" in item for item in argv):
        raise ValueError("gate argv must be a non-empty string array")
    if settings.get("kind") not in state_tool.GATE_KINDS:
        raise ValueError("invalid gate kind")
    criteria = settings.get("criteria", [])
    if not isinstance(criteria, list) or any(
            not isinstance(c, str) or not state_tool.CRITERION_RE.fullmatch(c) for c in criteria):
        raise ValueError("gate criteria must be an array of ac-<number> identifiers")
    timeout = settings.get("timeout", 120)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 3600:
        raise ValueError("gate timeout must be 0..3600 seconds")
    scope = settings.get("scope")
    if not isinstance(scope, list) or any(not isinstance(path, str) for path in scope):
        raise ValueError("gate scope must be a path array")
    state_tool.normalized_scope(scope)
    workdir = settings.get("workdir", ".")
    if not isinstance(workdir, str) or Path(workdir).is_absolute() or ".." in Path(workdir).parts:
        raise ValueError("invalid gate workdir")
    cwd = (root / workdir).resolve()
    if not cwd.is_relative_to(root.resolve()) or not cwd.is_dir():
        raise ValueError("invalid gate workdir")
    # Do not let a test runner silently load an ambient deployment configuration.
    for parent in (cwd, *cwd.parents):
        if not parent.is_relative_to(root.resolve()):
            break
        if any(path.is_file() for path in parent.glob(".env*")):
            raise ValueError("UNSAFE_ENVIRONMENT: ambient .env configuration requires an isolated test checkout")
    configured_env = settings.get("env", {})
    if not isinstance(configured_env, dict):
        raise ValueError("invalid gate env")
    env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL", "SYSTEMROOT") if key in os.environ}
    for key, value in configured_env.items():
        if not isinstance(value, str) or not isinstance(key, str):
            raise ValueError("invalid gate env")
        if key in {"APP_ENV", "ENVIRONMENT", "NODE_ENV", "RAILS_ENV"}:
            if value not in {"test", "testing"}:
                raise ValueError("UNSAFE_ENVIRONMENT: non-test environment")
        elif key in {"DB_CONNECTION", "DB_DATABASE", "DB_HOST", "DATABASE_URL"}:
            allowed = (key == "DB_CONNECTION" and value == "sqlite") or (key == "DB_DATABASE" and value == ":memory:")
            if not allowed:
                raise ValueError("UNSAFE_ENVIRONMENT: only in-memory database configuration is supported")
        else:
            raise ValueError("UNSAFE_ENVIRONMENT: unsupported environment override")
        env[key] = value
    env.update({"APP_ENV": "test", "NODE_ENV": "test", "ENVIRONMENT": "test", "AGENT_FRAMEWORK_GATE_ACTIVE": "1"})
    return settings, env, cwd


def run_gate(root: Path, feature: str, task_id: str, name: str) -> dict:
    if os.environ.get("AGENT_FRAMEWORK_GATE_ACTIVE"):
        raise ValueError("REENTRANT_GATE: nested execution blocked")
    if not state_tool.TASK_RE.fullmatch(name):
        raise ValueError("invalid gate name")
    manifest_before = state_tool.source_fingerprint([".agent-framework.toml"])
    settings, env, cwd = gate_configuration(root, name)
    state = state_tool.load(feature)
    state_tool.task_record(state, task_id)
    if state.get("phase") == "ready_for_pr":
        raise ValueError("closed feature must be reopened")
    scope = state_tool.normalized_scope(settings["scope"])
    before = state_tool.source_fingerprint(scope)
    source_identity = identity(root)
    command = shlex.join(settings["argv"])
    if state_tool.contains_credential(command):
        raise ValueError("sensitive command forbidden")
    common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    sandbox = shutil.which("sandbox-exec") if sys.platform == "darwin" else None
    if not sandbox:
        raise ValueError("UNSAFE_ENVIRONMENT: supported network-isolation sandbox unavailable")
    with (common / "agent-framework-gate.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("GATE_BUSY: another deterministic gate is running") from error
        fingerprint = state_tool.gate_fingerprint(task_id, settings["kind"], command, scope, before, role="developer")
        configuration = state_tool.canonical_fingerprint({"settings": settings, "environment": env})
        previous = state_tool.convergence_record(state_tool.task_record(state, task_id)).get("gateLedger", {}).get(fingerprint)
        if isinstance(previous, dict) and previous.get("result") == "PASS":
            receipt = state.get("gates", {}).get(previous.get("gateId"), {})
            at = state_tool.evidence_time(receipt.get("at"))
            cutoffs = [state_tool.evidence_time(value) for value in (
                state.get("created"), state_tool.task_record(state, task_id).get("evidenceSince")) if value]
            if (receipt.get("result") == "PASS" and receipt.get("sourceFingerprint") == before
                    and receipt.get("gateFingerprint") == fingerprint
                    and receipt.get("configurationFingerprint") == configuration
                    and receipt.get("manifestFingerprint") == manifest_before
                    and receipt.get("commit") == source_identity["commit"]
                    and receipt.get("worktree") == source_identity["worktree"]
                    and receipt.get("exitCode") == 0 and receipt.get("outcome") == "EXITED"
                    and at is not None and all(cutoff is not None and at >= cutoff for cutoff in cutoffs)):
                return receipt
        if isinstance(previous, dict) and previous.get("result") == "FAIL":
            state_tool.command_gate_decision(feature, task_id, settings["kind"],
                                            ["--command", command, *[item for path in scope for item in ("--scope", path)]])
            raise ValueError("NO_PROGRESS: change source before repeating a failed gate")
        start = time.monotonic()
        outcome = "EXITED"
        exit_code = None
        # Output is intentionally not persisted: tests may print personal data or credentials.
        with tempfile.TemporaryDirectory(prefix="agent-gate-") as home:
            env.update({"HOME": home, "TMPDIR": home})
            profile = (
                '(version 1)(allow default)(deny network*)(deny file-write*)'
                f'(allow file-write* (subpath {json.dumps(str(Path(home).resolve()))}) (literal "/dev/null"))'
                f'(deny file-write* (subpath {json.dumps(str(common.resolve()))}) '
                f'(subpath {json.dumps(str((root / ".specs").resolve()))}))'
            )
            try:
                process = subprocess.Popen([sandbox, "-p", profile, *settings["argv"]], cwd=cwd, env=env,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           start_new_session=True)
                try:
                    exit_code = process.wait(timeout=settings.get("timeout", 120))
                except subprocess.TimeoutExpired:
                    outcome = "TIMEOUT"
                finally:
                    # A runner must not leave descendants racing the next gate.
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
            except OSError:
                outcome = "TOOL_UNAVAILABLE"
        if (state_tool.source_fingerprint(scope) != before or identity(root) != source_identity
                or state_tool.source_fingerprint([".agent-framework.toml"]) != manifest_before):
            outcome = "SOURCE_CHANGED"
        result = "EXTERNAL" if outcome == "SOURCE_CHANGED" else "PASS" if exit_code == 0 and outcome == "EXITED" else "FAIL"
        duration = round((time.monotonic() - start) * 1000)
        gate_id = f"{task_id}-{name}-{time.time_ns()}"
        details = ["--command", command, "--evidence", f"{outcome}; exit code {exit_code}; duration {duration} ms",
                   "--task", task_id, "--kind", settings["kind"], "--role", "developer"]
        for path in scope:
            details.extend(["--scope", path])
        if result == "EXTERNAL":
            details.extend(["--classification", "SOURCE_CHANGED"])
        metadata = {"id": gate_id, "exitCode": exit_code, "durationMs": duration,
                    "environment": "isolated-local", "network": "denied",
                    "manifestFingerprint": manifest_before,
                    "configurationFingerprint": configuration, "outcome": outcome, **source_identity}
        if settings.get("criteria"):
            metadata["criteria"] = settings["criteria"]
        state_tool.command_gate(feature, gate_id, result, details,
                                execution_source=before, execution_metadata=metadata)
        return state_tool.load(feature)["gates"][gate_id]


def run_task_checkpoint(root: Path, feature: str, task_id: str, name: str) -> dict:
    """Run an explicit gate sequence, then hand technical closure to independent review."""
    if not state_tool.TASK_RE.fullmatch(name):
        raise ValueError("invalid checkpoint name")
    if tomllib is None:
        raise ValueError("GATE_CONFIGURATION_UNSUPPORTED: Python 3.11+ required for TOML gates")
    with (root / ".agent-framework.toml").open("rb") as stream:
        value = tomllib.load(stream).get("quality", {}).get("checkpoints", {}).get(name)
    names = value.get("gates") if isinstance(value, dict) else None
    if (not isinstance(names, list) or not names
            or any(not isinstance(item, str) or not state_tool.TASK_RE.fullmatch(item) for item in names)
            or len(names) != len(set(names))):
        raise ValueError("CHECKPOINT_NOT_CONFIGURED: declare a non-empty unique gates array")
    state = state_tool.load(feature)
    task = state_tool.task_record(state, task_id)
    if task.get("status") in {"passed", "reviewing", "qa"}:
        raise ValueError("CHECKPOINT_NOT_READY: reconcile task before replacing reviewed evidence")
    definitions = [gate_configuration(root, gate)[0] for gate in names]
    scopes = [state_tool.normalized_scope(item["scope"]) for item in definitions]
    if any(scope != scopes[0] for scope in scopes[1:]):
        raise ValueError("CHECKPOINT_SCOPE_MISMATCH: all gates must cover the same task boundary")
    kinds = [item["kind"] for item in definitions]
    if state_tool.single_agent(task) and not state_tool.TEST_GATE_KINDS.intersection(kinds):
        raise ValueError("TEST_GATE_REQUIRED: include focused-tests or required-tests")
    if len(set(kinds)) != len(kinds):
        raise ValueError("CHECKPOINT_KIND_DUPLICATE: one command per required gate kind")
    common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    with (common / "agent-framework-checkpoint.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("CHECKPOINT_BUSY") from error
        gate_ids = []
        state = state_tool.load(feature)
        state_tool.convergence_record(state_tool.task_record(state, task_id))["developerClosure"] = None
        state_tool.save(feature, state)
        for gate in names:
            try:
                receipt = run_gate(root, feature, task_id, gate)
            except ValueError:
                checkpoint(root, feature, task_id, scopes[0], [f"reconcile-gate:{gate}"])
                raise
            gate_ids.append(receipt["id"])
            if receipt["result"] != "PASS":
                state = state_tool.load(feature)
                state_tool.convergence_record(state_tool.task_record(state, task_id))["developerClosure"] = None
                state_tool.save(feature, state)
                checkpoint(root, feature, task_id, scopes[0], [f"fix-gate:{gate}"])
                return {"result": receipt["result"], "failedGate": gate, "gateIds": gate_ids}
        details = ["--require", ",".join(kinds)]
        for path in scopes[0]:
            details.extend(["--scope", path])
        state_tool.command_developer_close(feature, task_id, details)
        if state_tool.load(feature)["tasks"][task_id]["status"] == "passed":
            checkpoint(root, feature, task_id, scopes[0], [])
            return {"result": "PASS", "gateIds": gate_ids, "next": "complete"}
        checkpoint(root, feature, task_id, scopes[0], ["independent-review"])
        return {"result": "PASS", "gateIds": gate_ids, "next": "independent-review"}


if __name__ == "__main__":
    raise SystemExit("Use state.py gate-run, checkpoint or recover")
