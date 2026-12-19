#!/usr/bin/env python3
"""Per-activity model proposal, approval, receipts, and usage reporting.

The durable project configuration contains availability, not activity overrides.
Proposals and plans are short-lived execution contracts bound to current inputs.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
try:
    import tomllib
except ImportError:  # Python 3.10 compatibility
    tomllib = None
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from . import catalog, routing, environment, opencode_compat, opencode_observation, child_process
    from .environment import EnvironmentContext, preflight_task
    from .model_router import ModelRouter, NoCapableModel, ROLE_BUDGETS, CAPABILITY_LEVELS, compress_tool_output, review_pair, explicit_review_level
except ImportError:
    import child_process
    import environment
    import opencode_compat
    import opencode_observation
    import catalog
    import routing
    from environment import EnvironmentContext, preflight_task
    from model_router import ModelRouter, NoCapableModel, ROLE_BUDGETS, CAPABILITY_LEVELS, compress_tool_output, review_pair, explicit_review_level
try:
    from .decision_shadow import DecisionConfig, observe_post, observe_pre
    from .decision_audit import DecisionAudit
except ImportError:
    from decision_shadow import DecisionConfig, observe_post, observe_pre
    from decision_audit import DecisionAudit


RUNTIME = Path(".agent-managed/runtime")
PROPOSALS = RUNTIME / "proposals"
PLANS = RUNTIME / "plans"
RECEIPTS = RUNTIME / "dispatch-receipts.jsonl"
CIRCUITS = RUNTIME / "circuits"
WAITS = RUNTIME / "capacity-waits"
DECISION_CORRELATIONS = RUNTIME / "decision-correlations.json"
ROLE_ORDER = ("orchestrator", "developer", "reviewer", "qa")
CLASS_ORDER = tuple(routing.MODEL_CLASS_ORDER)
TASK_HEADER_TEMPLATE = r"^###\s+{task}:"
SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,120}$")
SAFE_RESULT = {"PASS", "FAIL", "DONE", "BLOCKED", "ESCALATED", "CANCELLED"}
AVAILABILITY_KINDS = {"quota", "rate_limit", "model_unavailable", "context_window", "authentication", "credits_exhausted"}
DEVELOPER_RETURN_FIELDS = ("STATUS", "CHANGE", "GATES", "COMMIT", "OPEN")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def canonical_hash(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def file_hash(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"invalid {label}: {error}") from error
    if not isinstance(value, dict):
        raise ValueError(f"invalid {label}: root must be object")
    return value


def load_project_manifest(root: Path) -> dict[str, Any]:
    """Load the canonical project manifest for calls that lack an override."""
    path = root / ".agent-framework.toml"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    if tomllib is not None:
        try:
            return tomllib.loads(text)
        except (tomllib.TOMLDecodeError, TypeError):
            return {}
    # The supported runtimes normally provide tomllib; retain a bounded
    # compatibility parser for the test/runtime Python 3.9 image.
    result: dict[str, Any] = {}
    table: dict[str, Any] = result
    for line in text.splitlines():
        stripped = line.split("#", 1)[0].strip()
        if not stripped:
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            table = result
            for part in stripped[1:-1].split("."):
                table = table.setdefault(part, {})
            continue
        if "=" not in stripped:
            continue
        key, raw = (part.strip() for part in stripped.split("=", 1))
        if table is result.get("review_pairs") and key.startswith('"'):
            # Model IDs contain "/", so canonical review-pair keys are quoted.
            try:
                key = json.loads(key)
            except json.JSONDecodeError:
                continue
        if raw.lower() in {"true", "false"}:
            value: Any = raw.lower() == "true"
        elif raw.startswith(("[", "{")):
            try:
                value = json.loads(raw.replace("'", '"'))
            except json.JSONDecodeError:
                value = raw.strip('"')
        else:
            try:
                value = int(raw)
            except ValueError:
                value = raw.strip('"')
        table[key] = value
    return result


def _decision_correlation_key(plan: dict[str, Any]) -> str:
    return canonical_hash({"feature": plan.get("feature"), "task": plan.get("task"), "proposalId": plan.get("proposalId")})


def _decision_task_id(task_id: str | None, target: str) -> str:
    return task_id or f"intent-{canonical_hash(target)[:12]}"


def _remember_decision_correlation(root: Path, plan_context: dict[str, Any], correlation_id: str) -> None:
    values = read_json(root / DECISION_CORRELATIONS, "decision correlation lookup") if (root / DECISION_CORRELATIONS).is_file() else {}
    values[_decision_correlation_key(plan_context)] = {"correlationId": correlation_id, "snapshot": {"feature": plan_context.get("feature"), "task": plan_context.get("task"), "proposalId": plan_context.get("proposalId")}}
    safe_write_json(root / DECISION_CORRELATIONS, values)


def _find_decision_correlation(root: Path, plan: dict[str, Any]) -> str | None:
    path = root / DECISION_CORRELATIONS
    if not path.is_file():
        return None
    try:
        values = read_json(path, "decision correlation lookup")
        entry = values.get(_decision_correlation_key(plan))
        if isinstance(entry, dict) and entry.get("snapshot") == {"feature": plan.get("feature"), "task": plan.get("task"), "proposalId": plan.get("proposalId")}:
            correlation = entry.get("correlationId")
            return correlation if isinstance(correlation, str) else None
    except ValueError:
        return None
    return None


def manifest_provider_policy(manifest: dict[str, Any]) -> dict[str, Any]:
    """Normalized project provider policy with safe legacy defaults."""
    settings = manifest.get("provider") or {}
    if not isinstance(settings, dict):
        settings = {}
    default = settings.get("default")
    allowed = settings.get("allowed")
    strict = settings.get("strict", default is not None or allowed is not None)
    order = settings.get("order", [])
    if order and (
        not isinstance(order, list) or not isinstance(allowed, list)
        or any(not isinstance(value, str) for value in order)
        or len(order) != len(set(order)) or set(order) != set(allowed)
    ):
        raise ValueError("provider.order must list every authorized provider exactly once")
    if "order" in settings and not order:
        raise ValueError("provider.order must be a non-empty list of authorized providers")
    return {
        "default": default if isinstance(default, str) else None,
        "allowed": list(allowed) if isinstance(allowed, list) else None,
        "strict": bool(strict),
        "order": list(order),
    }


def resolve_provider_scope(manifest: dict[str, Any], requested: str | None) -> tuple[str, str | set[str]]:
    """Resolve omitted/explicit provider against the manifest policy.

    Returns (identity_provider, candidate_scope). An omitted provider uses
    the project default when configured — never silent cross-provider `auto`.
    An explicit non-auto provider is strict and must be allowed, otherwise
    PROVIDER_MISMATCH. Only `auto` (explicit, or legacy without a default)
    may span providers, and a strict allowed list still constrains it.
    """
    policy = manifest_provider_policy(manifest)
    allowed = policy["allowed"]
    if allowed == []:
        raise ValueError("PROVIDER_MISMATCH: no providers are authorized")
    if requested is not None and requested != "auto":
        if allowed is not None and requested not in allowed:
            raise ValueError(f"PROVIDER_MISMATCH: provider {requested!r} is not allowed (allowed={allowed})")
        return requested, requested
    if requested is None and policy["default"] not in {None, "auto"}:
        default = policy["default"]
        if allowed is not None and default not in allowed:
            raise ValueError(f"PROVIDER_MISMATCH: default provider {default!r} is not allowed (allowed={allowed})")
        return default, default
    if (policy["strict"] or policy["order"]) and allowed is not None:
        scope: str | set[str] = set(allowed) if len(allowed) > 1 else allowed[0]
        identity = "auto" if len(allowed) > 1 else allowed[0]
        return identity, scope
    return "auto", "auto"


def provider_match(candidate: Any, scope: str | set[str]) -> bool:
    if scope == "auto":
        return True
    if isinstance(scope, str):
        return candidate == scope
    return candidate in scope


def select_harness(manifest: dict[str, Any], requested: str | None) -> str:
    harnesses = manifest.get("harnesses", [])
    selected = requested or os.environ.get("AGENT_KIT_HARNESS")
    if selected:
        if selected not in harnesses:
            raise ValueError(f"harness {selected!r} is not enabled in the manifest")
        return selected
    if not harnesses:
        raise ValueError("manifest has no enabled harness")
    return str(harnesses[0])


def locate_task(root: Path, target: str) -> tuple[Path | None, str | None, str]:
    """Resolve a task ID or feature without reading unrelated feature content."""
    if routing.WORK_ITEM_RE.fullmatch(target):
        matches: list[tuple[Path, str]] = []
        feature_root = root / ".specs" / "features"
        if feature_root.is_dir():
            pattern = re.compile(TASK_HEADER_TEMPLATE.format(task=re.escape(target)), re.MULTILINE)
            for path in sorted(feature_root.glob("*/tasks.md")):
                try:
                    if pattern.search(path.read_text(encoding="utf-8")):
                        matches.append((path, path.parent.name))
                except (OSError, UnicodeError):
                    continue
        if len(matches) > 1:
            raise ValueError(f"task {target} is ambiguous across features")
        if matches:
            return matches[0][0], target, matches[0][1]
        raise ValueError(f"task {target} was not found under .specs/features/*/tasks.md")
    raw_feature = target.strip().strip("/")
    feature = raw_feature if SAFE_ID.fullmatch(raw_feature) and ".." not in raw_feature else f"activity-{canonical_hash(raw_feature)[:12]}"
    path = root / ".specs" / "features" / feature / "tasks.md"
    if path.is_file():
        tasks, _execution = routing.parse_tasks(path)
        unfinished = next(iter(tasks), None)
        return path, unfinished, feature
    return None, None, feature or "activity"


def _validated_preflight_config(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict) or value.get("enabled") is not True:
        raise ValueError("invalid task preflight metadata")
    required = value.get("requiredExecutables", [])
    if not isinstance(required, list) or any(
        not isinstance(item, str) or environment._structured_executable(item) is None
        for item in required
    ):
        raise ValueError("invalid task preflight metadata")
    return {"enabled": True, "requiredExecutables": list(required)}


def task_preflight_metadata(tasks_path: Path, task_id: str) -> dict[str, Any] | None:
    """Read only approved preflight fields from the explicitly selected task."""
    text = tasks_path.read_text(encoding="utf-8")
    headers = list(routing.TASK_HEADER.finditer(text))
    header = next((item for item in headers if item.group(1) == task_id), None)
    if header is None:
        raise ValueError("selected task was not found")
    next_section = re.search(r"^###\s+", text[header.end():], re.MULTILINE)
    end = header.end() + next_section.start() if next_section else len(text)
    body = text[header.end():end]
    fields = {name.strip().lower(): value.strip() for name, value in routing.FIELD.findall(body)}
    setting = fields.get("preflight")
    required_raw = fields.get("required executables")
    if setting is None and required_raw is None:
        return None
    if setting is None or setting.lower() not in {"enabled", "true", "yes"}:
        raise ValueError("invalid task preflight metadata")
    required = [] if required_raw is None else [
        item.strip() for item in required_raw.split(",") if item.strip()
    ]
    return _validated_preflight_config({"enabled": True, "requiredExecutables": required})


def load_mapping(root: Path, harness: str) -> dict[str, Any]:
    relative = routing.HARNESS_MAPPINGS[harness]
    value = read_json(root / relative, f"{harness} routing mapping")
    return value


def mapping_options(mapping: dict[str, Any], family: str, class_name: str, provider: str | set[str]) -> list[dict[str, Any]]:
    entry = mapping.get(family, {}).get(class_name)
    if not isinstance(entry, dict):
        return []
    candidates = entry.get("candidates")
    values = candidates if isinstance(candidates, list) else [entry]
    return [
        dict(value) for value in values
        if isinstance(value, dict)
        and isinstance(value.get("model"), str)
        and provider_match(value.get("provider"), provider)
    ]


def family_model_routes(mapping: dict[str, Any], family: str, provider: str | set[str]) -> dict[str, dict[str, Any]]:
    routes: dict[str, dict[str, Any]] = {}
    entries = mapping.get(family, {})
    if not isinstance(entries, dict):
        return routes
    for class_name in entries:
        for option in mapping_options(mapping, family, class_name, provider):
            routes.setdefault(str(option["model"]), option)
    return routes


def class_rank(name: str) -> int:
    try:
        return CLASS_ORDER.index(name)
    except ValueError:
        return 0


def model_class(model: dict[str, Any]) -> str:
    classes = [value for value in model.get("classes", []) if value in CLASS_ORDER]
    return max(classes, key=class_rank) if classes else catalog.classify_model(str(model.get("id", "")))


def catalog_models(lock: dict[str, Any], harness: str, provider: str | set[str]) -> list[dict[str, Any]]:
    entry = lock.get("harnesses", {}).get(harness, {})
    values = entry.get("models", []) if isinstance(entry, dict) else []
    return [
        value for value in values
        if isinstance(value, dict)
        and value.get("available", True)
        and provider_match(value.get("provider"), provider)
    ]


def role_contracts(workflow: str, route: dict[str, Any]) -> list[tuple[str, str, str]]:
    # Complexity/risk change verification and capabilities, not default cost tier.
    if workflow != "review" and routing.state_tool.single_agent(route["class"], route["verify"]):
        return [("developer", "modelClasses", "cost-first")]
    contracts: list[tuple[str, str, str]] = [("orchestrator", "modelClasses", "capability-first")]
    if workflow != "review":
        contracts.append(("developer", "modelClasses", "cost-first"))
    contracts.append(("reviewer", "reviewClasses", "cost-first"))
    if any(value.startswith("qa-") for value in route.get("verify", [])):
        contracts.append(("qa", "qaClasses", "cost-first"))
    return contracts


def estimate_for(root: Path, harness: str, model: str, model_class_name: str, role: str) -> dict[str, Any]:
    history = routing.metric_history(root, harness, model_class_name, role=role)
    stats = history.get(model)
    if not stats or not stats["attempts"]:
        return {"tokens": None, "costMicrounits": None, "costUnknown": True, "samples": 0}
    samples = int(stats["tokenSamples"])
    tokens = int(stats["tokens"] / samples) if samples else None
    cost = int(stats["cost"] / stats["costSamples"]) if stats["costSamples"] else None
    return {"tokens": tokens, "costMicrounits": cost, "costUnknown": cost is None, "samples": samples}


def candidate_key(candidate: dict[str, Any], estimate: dict[str, Any], index: int) -> tuple[int, float, int]:
    cost = estimate.get("costMicrounits")
    tokens = estimate.get("tokens")
    if isinstance(cost, int):
        return (0, float(cost), index)
    if isinstance(tokens, int):
        return (1, float(tokens), index)
    declared = candidate.get("price")
    if isinstance(declared, dict) and isinstance(declared.get("estimatedMicrounits"), int):
        return (0, float(declared["estimatedMicrounits"]), index)
    return (2, float(index), index)


def proposal_role(
    root: Path,
    lock: dict[str, Any],
    mapping: dict[str, Any],
    harness: str,
    provider: str | set[str],
    role: str,
    family: str,
    floor: str,
    orchestrator_model: str | None,
    required_capabilities: tuple[str, ...] = (),
    provider_order: tuple[str, ...] = (),
) -> dict[str, Any]:
    models = [catalog.descriptor_from_entry(value) for value in catalog_models(lock, harness, provider)]
    mapped = family_model_routes(mapping, family, provider)
    # Per-invocation harnesses do not need a generated model-specific adapter.
    if harness == "opencode":
        models = [model for model in models if model.model_id in mapped or role == "orchestrator"]
    if orchestrator_model and role == "orchestrator":
        models = [model for model in models if model.model_id == orchestrator_model]
    floor_rank = class_rank(floor) if floor in CLASS_ORDER else 0
    entries = {value["id"]: value for value in catalog_models(lock, harness, provider)}
    models = [model for model in models if class_rank(model_class(entries[model.model_id])) >= floor_rank]
    router = ModelRouter(models)
    try:
        decision = router.route(role, provider if isinstance(provider, str) else "auto", required_capabilities=required_capabilities, context_required=2000, provider_order=provider_order)
    except NoCapableModel as error:
        prefix = "ORCHESTRATOR_UNAVAILABLE: " if role == "orchestrator" else ""
        raise ValueError(prefix + str(error)) from error
    alternatives: list[dict[str, Any]] = []
    for model in models:
        eligible = model in decision.eligible
        route_entry = mapped.get(model.model_id, {})
        estimate = estimate_for(root, harness, model.model_id, model_class({"classes": []}), role)
        alternatives.append({
            "model": model.model_id,
            "provider": model.provider,
            "class": model.cost_tier.lower(),
            "costTier": model.cost_tier,
            "eligible": eligible,
            "reviewCapability": model.review_capability,
            "reviewCapabilitySource": model.metadata_source,
            "disabledReason": None if eligible else "capability, context, or availability constraint",
            "agent": "orchestrator" if role == "orchestrator" else route_entry.get("agent", role),
            "reasoningEffort": "high" if role == "orchestrator" else "low",
            "estimate": {
                **estimate,
                "cost": model.expected_cost(decision.estimated_input_tokens, decision.estimated_output_tokens),
            },
        })
    chosen = next(value for value in alternatives if value["model"] == decision.selected.model_id)
    if provider_order:
        alternatives.sort(key=lambda value: provider_order.index(value["provider"]) if value["provider"] in provider_order else len(provider_order))
    return {
        "role": role,
        "family": family,
        "floor": floor,
        "locked": role == "orchestrator" and orchestrator_model is not None,
        "recommended": chosen,
        "alternatives": alternatives,
        "routing": decision.to_dict(),
        "justification": decision.rationale,
    }


def build_role_contract(
    root: Path,
    lock: dict[str, Any],
    mapping: dict[str, Any],
    harness: str,
    provider: str | set[str],
    role: str,
    family: str,
    floor: str,
    effective_floor: str,
    orchestrator_model: str | None,
) -> dict[str, Any]:
    floor_rank = class_rank(effective_floor) if family == "modelClasses" else {
        "independent-reviewer": 1,
        "specialist-review": 2,
        "qa-basic": 0,
        "qa-targeted": 1,
        "qa-adversarial": 2,
    }.get(effective_floor, 1)
    mapped = mapping_options(mapping, family, floor, provider)
    mapped_by_model = family_model_routes(mapping, family, provider)
    preferred_models = {str(item["model"]) for item in mapped}
    alternatives: list[dict[str, Any]] = []
    for index, item in enumerate(catalog_models(lock, harness, provider)):
        identifier = str(item["id"])
        candidate_class = model_class(item)
        meets_floor = class_rank(candidate_class) >= floor_rank
        dispatchable = (
            role == "orchestrator"
            or identifier in mapped_by_model
            or harness in {"codex", "copilot", "claude"}
        )
        eligible = meets_floor and dispatchable
        reason = None
        if not meets_floor:
            reason = f"below {effective_floor} floor"
        elif not dispatchable:
            reason = "no generated adapter or per-invocation route"
        estimate = estimate_for(
            root, harness, identifier,
            effective_floor if family == "modelClasses" else candidate_class,
            role,
        )
        route_entry = mapped_by_model.get(identifier, {})
        alternatives.append({
            "model": identifier,
            "provider": item.get("provider", harness),
            "class": candidate_class,
            "eligible": eligible,
            "disabledReason": reason,
            "agent": "orchestrator" if role == "orchestrator" else route_entry.get("agent", role),
            "reasoningEffort": route_entry.get("reasoningEffort") or routing.default_reasoning_effort(family, effective_floor),
            "estimate": estimate,
            "_index": index,
        })
    eligible_values = [value for value in alternatives if value["eligible"]]
    if orchestrator_model and role == "orchestrator":
        chosen = next((value for value in eligible_values if value["model"] == orchestrator_model), None)
        if chosen is None:
            raise ValueError("ORCHESTRATOR_UNAVAILABLE: configured orchestrator model is unavailable or below its floor")
    else:
        configured_models = [value for value in eligible_values if value["model"] in preferred_models]
        pool = configured_models or eligible_values
        if not pool:
            prefix = "ORCHESTRATOR_UNAVAILABLE: " if role == "orchestrator" else ""
            scope_label = provider if isinstance(provider, str) else f"one of {sorted(provider)}"
            raise ValueError(f"{prefix}no eligible {scope_label} model for {role} at {effective_floor}")
        if role == "orchestrator":
            ordered = [str(value["model"]) for value in mapped]
            chosen = min(pool, key=lambda value: ordered.index(value["model"]) if value["model"] in ordered else len(ordered))
        else:
            chosen = min(pool, key=lambda value: candidate_key(value, value["estimate"], value["_index"]))
    chosen = dict(chosen)
    chosen.pop("_index", None)
    for value in alternatives:
        value.pop("_index", None)
    return {
        "role": role,
        "family": family,
        "floor": effective_floor,
        "locked": role == "orchestrator",
        "recommended": chosen,
        "alternatives": alternatives,
        "justification": f"{role} requires {effective_floor}; cheapest eligible candidate uses verified cost/tokens when available",
    }


def activity_inputs(root: Path, tasks_path: Path | None, catalog_lock: dict[str, Any]) -> dict[str, Any]:
    state_path = tasks_path.with_name("state.json") if tasks_path else None
    return {
        "tasks": file_hash(tasks_path) if tasks_path else None,
        "state": file_hash(state_path) if state_path else None,
        "catalog": catalog_lock.get("fingerprint"),
        "configuration": canonical_hash({
            "artifacts": {name: file_hash(tasks_path.with_name(name)) if tasks_path else None
                          for name in ("spec.md", "design.md", "context.md")},
            "manifest": file_hash(root / ".agent-framework.toml"),
            "opencode": [file_hash(root / name) for name in ("opencode.json", "opencode.jsonc")],
            "rules": file_hash(root / "AGENTS.md"),
            "policy": file_hash(routing.REFERENCE_DIR / "routing-policy.json"),
            "harnesses": {
                path.relative_to(root).as_posix(): file_hash(path)
                for directory in catalog.HARNESS_ROOTS.values()
                for path in sorted((root / directory).rglob("*"))
                if path.is_file() and path.suffix in {".md", ".toml", ".json", ".jsonc", ".ts", ".js"}
                and "node_modules" not in path.parts
            },
        }),
    }


def retain_review_pair(roles: list[dict[str, Any]], pairs: dict[str, Any], developer_model: str | None = None) -> None:
    developer = next((value for value in roles if value["role"] == "developer"), None)
    reviewer = next((value for value in roles if value["role"] == "reviewer"), None)
    if reviewer and not developer:
        if developer_model:
            author = {"model": developer_model}
            for candidate in reviewer["alternatives"]:
                if candidate.get("eligible") and not review_pair(author, candidate, pairs):
                    candidate["eligible"] = False
                    candidate["disabledReason"] = "not an approved review pair for the actual Developer"
            eligible = [candidate for candidate in reviewer["alternatives"] if candidate.get("eligible")]
            if not eligible:
                raise ValueError("REVIEW_PAIR_REQUIRED: no independent Reviewer for the actual Developer")
            reviewer["recommended"] = eligible[0]
            reviewer["crossHarnessAlternatives"] = [candidate for candidate in reviewer.get("crossHarnessAlternatives", [])
                                                     if review_pair(author, candidate, pairs)]
            return
        retain_standalone_reviewer(reviewer, pairs)
        return
    if not developer or not reviewer:
        return
    reviewers = [reviewer["recommended"], *reviewer["alternatives"]]
    # Keep the router's Developer when it has a pair; otherwise use the next
    # eligible Developer that does. Never weaken the pair to keep a Developer.
    developers = [developer["recommended"], *(value for value in developer["alternatives"] if value.get("eligible"))]
    for selected in developers:
        compatible = next((value for value in reviewers if value.get("eligible") and review_pair(selected, value, pairs)), None)
        if compatible is not None:
            developer["recommended"] = selected
            reviewer["recommended"] = compatible
            return
    raise ValueError("REVIEW_PAIR_REQUIRED: declare a stronger independent reviewer in review_pairs or catalog metadata")


def retain_standalone_reviewer(reviewer: dict[str, Any], pairs: dict[str, Any]) -> None:
    """Review-only activity: there is no Developer to pair against, so the
    cheapest reviewer would review work produced by stronger models. Prefer a
    declared review-pair target, then explicitly stronger reviewCapability.
    Without any explicit pair/metadata the router's choice is kept (legacy)."""
    candidates = [reviewer["recommended"], *(value for value in reviewer["alternatives"] if value.get("eligible"))]

    def strength(value: dict[str, Any]) -> tuple[int, int]:
        return standalone_review_strength(value, pairs)

    best = max(enumerate(candidates), key=lambda pair: (strength(pair[1]), -pair[0]))[1]
    if strength(best) > strength(reviewer["recommended"]):
        reviewer["recommended"] = best


def standalone_review_strength(value: dict[str, Any], pairs: dict[str, Any]) -> tuple[int, int]:
    """(declared pair target, explicit reviewCapability) for review-only plans."""
    targets = {model for values in pairs.values() if isinstance(values, list) for model in values}
    return (int(value["model"] in targets), explicit_review_level(value))


# Workflows that write production code. `review` stays usable on any diff.
SPEC_GATED_WORKFLOWS = frozenset({"feature", "continue"})
TASKS_REQUIRED_HINT = (
    "write spec.md/tasks.md under .specs/features/<feature>/ (tlc-spec-driven Specify -> Tasks, "
    "tasks as '### T<n>:' with **Complexity**/**Risk**), then run state.py new <feature> and "
    "routing.py validate/sync <feature>"
)


def require_spec_tasks(root: Path, workflow: str, target: str, tasks_path: Path | None,
                       task_id: str | None, feature: str, trivial: bool) -> None:
    """Block code-writing proposals that skip the spec/tasks/state contract.

    Only an explicitly declared trivial change (`--trivial`, no feature folder)
    may run without tasks. The text of the request never grants the exemption.
    Anything else needs parseable T<n> tasks synchronized into state, so every
    task gets Developer Closure, gates and its Reviewer.
    """
    if workflow not in SPEC_GATED_WORKFLOWS:
        return
    if trivial:
        if tasks_path is not None or (root / ".specs" / "features" / feature).is_dir():
            raise ValueError("TRIVIAL_NOT_ALLOWED: --trivial applies only to a change with no feature folder or tracked task")
        return
    if tasks_path is None:
        raise ValueError(f"TASKS_REQUIRED: {target!r} has no tasks.md; {TASKS_REQUIRED_HINT}")
    if task_id is None:
        raise ValueError(
            f"TASKS_REQUIRED: {tasks_path.relative_to(root)} has no '### T<n>:' tasks the framework can track; {TASKS_REQUIRED_HINT}"
        )
    state_path = tasks_path.with_name("state.json")
    if not state_path.is_file():
        raise ValueError(f"TASKS_NOT_SYNCED: {feature} has no state.json; run state.py new {feature} and routing.py sync {feature}")
    tasks, _execution = routing.parse_tasks(tasks_path)
    state_tasks = read_json(state_path, "adjacent feature state").get("tasks", {})
    missing = sorted(set(tasks) - set(state_tasks if isinstance(state_tasks, dict) else {}))
    if missing:
        raise ValueError(f"TASKS_NOT_SYNCED: {', '.join(missing)} not in {feature} state; run routing.py sync {feature}")
    # Legacy routing-only consumers remain readable; a TLC spec opts into its full contract.
    if tasks_path.with_name("spec.md").is_file():
        try:
            from . import spec_contract
        except ImportError:
            import spec_contract
        errors = spec_contract.validate_artifacts(tasks_path.parent)
        if errors:
            raise ValueError("SPEC_CONTRACT_INVALID: " + "\n".join(errors))


def generic_route(target: str, trivial: bool = False) -> dict[str, Any]:
    policy = routing.load_policy()
    if trivial:
        # Declared by the operator, so the request text is not classified.
        task = routing.TaskDefinition(
            task_id="T000", title=target, dependencies=(), complexity="LOW", risk="LOW",
            domains=("unknown",), capabilities=("coding",), parallelizable=False,
            conflicts=("unknown-boundary",), verification=(), gates=(),
            classification_source="declared", classification_confidence="HIGH",
            classification_reasons=("explicit --trivial",),
        )
        return routing.route_task(task, policy["defaults"]["executionPolicy"], policy)
    complexity, risk, source, confidence, reasons = routing.infer_classification(target, target, {}, policy["defaults"])
    task = routing.TaskDefinition(
        task_id="T000", title=target, dependencies=(), complexity=complexity, risk=risk,
        domains=("unknown",), capabilities=("coding",), parallelizable=False,
        conflicts=("unknown-boundary",), verification=(), gates=(),
        classification_source=source, classification_confidence=confidence,
        classification_reasons=reasons,
    )
    return routing.route_task(task, policy["defaults"]["executionPolicy"], policy)


def create_proposal(
    root: Path,
    manifest: dict[str, Any],
    workflow: str,
    target: str,
    provider: str | None,
    requested_harness: str | None,
    trivial: bool = False,
    developer_model: str | None = None,
) -> dict[str, Any]:
    if developer_model is not None and (
        workflow != "review" or not isinstance(developer_model, str) or not developer_model
        or len(developer_model) > 200 or any(char.isspace() for char in developer_model)
    ):
        raise ValueError("developer model may only bind a review to a non-empty model ID")
    harness = select_harness(manifest, requested_harness)
    if workflow == "review" and harness == "codex" and developer_model is None:
        raise ValueError("DEVELOPER_MODEL_REQUIRED: bind Codex review to the actual author")
    effective_provider, scope = resolve_provider_scope(manifest, provider)
    provider_order = tuple(manifest_provider_policy(manifest)["order"]) if effective_provider == "auto" else ()
    lock = catalog.load_catalog(root)
    errors = catalog.validate_catalog(lock, [harness])
    if errors:
        raise ValueError("; ".join(errors))
    # Project overrides enrich the canonical catalog; routing never contains
    # provider/model-specific policy itself.
    overrides = manifest.get("model_metadata")
    if isinstance(overrides, dict):
        lock = json.loads(json.dumps(lock))
        for harness_entry in lock.get("harnesses", {}).values():
            if isinstance(harness_entry, dict) and isinstance(harness_entry.get("models"), list):
                harness_entry["models"] = catalog.apply_metadata_overrides(harness_entry["models"], overrides)
    tasks_path, task_id, feature = locate_task(root, target)
    preflight: dict[str, Any] | None = None
    if tasks_path and task_id:
        tasks, execution = routing.parse_tasks(tasks_path)
        errors = routing.validate_definitions(tasks, execution, routing.load_policy())
        if errors:
            raise ValueError("routing validation failed: " + "; ".join(errors))
        selected_task = tasks[task_id]
        preflight = task_preflight_metadata(tasks_path, task_id)
        current: dict[str, Any] = {}
        state_path = tasks_path.with_name("state.json")
        if state_path.is_file():
            state = read_json(state_path, "adjacent feature state")
            state_errors = routing.state_tool.validate_state(state, expected_feature=feature)
            if state_errors:
                raise ValueError("invalid adjacent state: " + "; ".join(state_errors))
            candidate = state.get("tasks", {}).get(task_id)
            if isinstance(candidate, dict):
                current = candidate
        complexity, risk, _reasons = routing.effective_classification(selected_task, current)
        route = routing.route_task(selected_task, execution, routing.load_policy(), complexity=complexity, risk=risk)
        route["verify"] = routing.preserve_verification(route["verify"], current)
        if current.get("classificationConfidence") in {"MEDIUM", "HIGH"} and selected_task.classification_source != "declared":
            route["classification"] = {
                "source": "persisted",
                "confidence": current["classificationConfidence"],
                "reasons": current.get("classificationReasons", []),
            }
        convergence = current.get("convergence") if isinstance(current.get("convergence"), dict) else {}
        closure = convergence.get("developerClosure") if isinstance(convergence, dict) else None
        capsule = {
            "objective": selected_task.title,
            "acceptanceCriteria": list(selected_task.verification),
            "decisions": [],
            "paths": [value.removeprefix("file:") for value in selected_task.conflicts if value.startswith("file:")],
            "dependencies": list(selected_task.dependencies),
            "knownFailures": closure.get("knownFailures", []) if isinstance(closure, dict) else [],
            "gates": route.get("verify", []),
            "developerClosure": closure,
        }
        if not closure and not convergence.get("reviewFindings") and (first_gate := first_gate_context(selected_task)):
            capsule["firstGate"] = first_gate
    else:
        route = generic_route(target, trivial)
        capsule = {
            "objective": target,
            "acceptanceCriteria": [],
            "decisions": [],
            "paths": [],
            "dependencies": [],
            "knownFailures": [],
            "gates": route.get("verify", []),
            "developerClosure": None,
        }
    require_spec_tasks(root, workflow, target, tasks_path, task_id, feature, trivial)
    if route.get("classification", {}).get("confidence") == "LOW":
        raise ValueError("CLASSIFICATION_REQUIRED: deterministic inference confidence is low; declare task Complexity and Risk")
    # Invalid enabled decision configuration is a proposal error, not a
    # best-effort runtime/audit failure.
    decision_config = DecisionConfig.from_manifest(manifest)
    decision_pre: dict[str, Any] | None = None
    if decision_config.enabled:
        decision_pre = observe_pre(
            decision_config,
            {
                "id": _decision_task_id(task_id, target),
                "feature": feature or "decision-plane",
                "objective": capsule["objective"],
                "requirements": capsule["acceptanceCriteria"],
            },
            route, {**(current if tasks_path else {}), "executionPolicy": execution, "history": (current.get("history", []) if isinstance(current, dict) else [])}, capsule,
            audit=DecisionAudit(root, decision_config.audit_path),
        )
    mapping = load_mapping(root, harness)
    configured_orchestrator = manifest.get("orchestrator_model")
    orchestrator_model = configured_orchestrator if configured_orchestrator not in {None, "auto"} else None
    if harness == "codex" and isinstance(orchestrator_model, str) and orchestrator_model.startswith("openai/"):
        native_id = orchestrator_model.removeprefix("openai/")
        if any(value["id"] == native_id and value.get("provider") == "openai"
               for value in catalog_models(lock, harness, scope)):
            orchestrator_model = native_id
    contracts = role_contracts(workflow, route)
    if len(contracts) > 1 and orchestrator_model and orchestrator_model not in {value["id"] for value in catalog_models(lock, harness, scope)}:
        raise ValueError("ORCHESTRATOR_UNAVAILABLE: configured model is outside the available authorized provider scope")
    roles = [
        proposal_role(
            root, lock, mapping, harness, scope,
            role, family, route["exec"]["modelClass"] if role == "developer" else floor, orchestrator_model,
            tuple(value for value in route.get("capabilities", []) if value in {"coding", "tools", "reasoning", "structured_output"}) if role == "developer" else (),
            provider_order,
        )
        for role, family, floor in contracts
    ]
    for role in roles:
        if role["role"] == "orchestrator":
            effort = "medium" if route["class"]["risk"] in {"HIGH", "CRITICAL"} else "low"
        elif role["role"] in {"developer", "qa"}:
            effort = "low"
        else:
            effort = "medium"
        role["recommended"]["reasoningEffort"] = effort
        for alternative in role["alternatives"]:
            alternative["reasoningEffort"] = effort
        role["crossHarnessAlternatives"] = []
        if effective_provider == "auto" and role["role"] != "orchestrator":
            for alternate_harness in manifest.get("harnesses", []):
                if alternate_harness == harness:
                    continue
                try:
                    alternate = proposal_role(
                        root, lock, load_mapping(root, alternate_harness), alternate_harness, scope,
                        role["role"], role["family"], role["floor"], None,
                        provider_order=provider_order,
                    )
                except ValueError:
                    continue
                for candidate in alternate["alternatives"]:
                    if candidate.get("eligible"):
                        role["crossHarnessAlternatives"].append({**candidate, "harness": alternate_harness})
    pairs = {**mapping.get("reviewPairs", {}), **manifest.get("review_pairs", {})}
    if any(not isinstance(key, str) or not isinstance(values, list) or any(not isinstance(value, str) for value in values) for key, values in pairs.items()):
        raise ValueError("review_pairs must map developer model IDs to reviewer model ID lists")
    retain_review_pair(roles, pairs, developer_model)
    inputs = activity_inputs(root, tasks_path, lock)
    identity = {
        "schemaVersion": 1,
        "workflow": workflow,
        "target": target,
        "feature": feature,
        "task": task_id,
        "harness": harness,
        "provider": effective_provider,
        "providerOrder": list(provider_order),
        "availableHarnesses": list(manifest.get("harnesses", [])),
        "inputs": inputs,
        "roles": roles,
        "reviewPairs": pairs,
        "preflight": preflight,
    }
    if developer_model is not None:
        identity["developerModel"] = developer_model
    proposal_id = canonical_hash(identity)[:20]
    proposal = {
        **identity,
        "kind": "ModelProposal",
        "proposalId": proposal_id,
        "createdAt": now(),
        "classification": route.get("classification"),
        "taskClass": route.get("class"),
        "verification": route.get("verify", []),
        "contextCapsule": capsule,
        "roles": roles,
        "status": "PROPOSED",
        "preflight": preflight,
    }
    proposal["contractHash"] = canonical_hash(proposal)
    try:
        correlation = decision_pre.get("correlation_id") if isinstance(decision_pre, dict) else None
        if isinstance(correlation, str):
            _remember_decision_correlation(root, proposal, correlation)
    except Exception:
        pass
    safe_write_json(root / PROPOSALS / f"{proposal_id}.json", proposal)
    return proposal


def load_proposal(root: Path, proposal_id: str) -> dict[str, Any]:
    if not SAFE_ID.fullmatch(proposal_id):
        raise ValueError("invalid proposal id")
    proposal = read_json(root / PROPOSALS / f"{proposal_id}.json", "model proposal")
    if proposal.get("kind") != "ModelProposal" or proposal.get("proposalId") != proposal_id:
        raise ValueError("invalid model proposal")
    if proposal.get("contractHash") != canonical_hash({key: value for key, value in proposal.items() if key != "contractHash"}):
        raise ValueError("PROPOSAL_INTEGRITY: regenerate the proposal instead of editing its contract")
    return proposal


def current_inputs(root: Path, proposal: dict[str, Any]) -> dict[str, Any]:
    feature = proposal.get("feature")
    tasks_path = root / ".specs" / "features" / str(feature) / "tasks.md"
    lock = catalog.load_catalog(root)
    return activity_inputs(root, tasks_path if tasks_path.is_file() else None, lock)


def parse_overrides(raw_values: list[str]) -> dict[str, str]:
    overrides: dict[str, str] = {}
    for raw in raw_values:
        if "=" not in raw:
            raise ValueError("--model must use role=model-id")
        role, model = raw.split("=", 1)
        if role not in ROLE_ORDER or not model.strip():
            raise ValueError(f"invalid model override: {raw}")
        overrides[role] = model.strip()
    return overrides


def bounded_context_capsule(capsule: dict[str, Any], role: str) -> dict[str, Any]:
    """Pass only role-relevant, bounded evidence; canonical artifacts remain references."""
    budget = ROLE_BUDGETS.get(role, ROLE_BUDGETS["mechanical"])
    compact = dict(capsule)
    compact["budget"] = budget
    compact["artifactReferences"] = [".specs/features/<feature>/state.json", "Developer Closure", "GateReceipt"]
    if role == "reviewer":
        compact["role"] = "reviewer"
        compact["reviewContract"] = {
            "mode": "fresh-independent-read-only",
            "roleReference": "agents/reviewer.md",
            "execution": "Inspect the task boundary and acceptance; reuse current gate evidence. Do not implement, edit files, repeat the suite, or write canonical state.",
            "output": "Return raw JSON only, no Markdown. Keys: verdict (PASS or CHANGES_REQUESTED), findings (array of objects with severity BLOCKER/MAJOR/MINOR, file and issue), evidence (nonempty array of file:line strings). Do not self-attest model or human identity.",
        }
    if role == "developer":
        compact["canonicalStateOwner"] = "orchestrator"
        compact["developerReturn"] = list(DEVELOPER_RETURN_FIELDS)
    else:
        compact.pop("firstGate", None)
    failures = compact.get("knownFailures")
    if isinstance(failures, list):
        compact["knownFailures"] = [compress_tool_output(str(value), limit=600) for value in failures[:3]]
    # Requirements, decisions and ownership cannot be silently truncated to fit a budget.
    return compact


def first_gate_context(task: routing.TaskDefinition) -> dict[str, str]:
    """Carry declared evidence without inventing or executing a command."""
    fields = {
        "command": task.first_gate, "workdir": task.gate_workdir,
        "expectedEvidence": task.expected_evidence, "reference": task.reference,
    }
    return {key: value for key, value in fields.items() if value}


def current_context_capsule(root: Path, plan: dict[str, Any], role: str) -> dict[str, Any]:
    """Rebuild a small, fact-only capsule immediately before a fresh run."""
    tasks_path, task_id, feature = locate_task(root, str(plan["target"]))
    capsule: dict[str, Any] = {
        "objective": plan["target"], "acceptanceCriteria": [], "decisions": [],
        "paths": [], "dependencies": [], "knownFailures": [], "gates": [],
        "developerClosure": None,
    }
    if role == "reviewer" and plan.get("developerModel"):
        capsule["developerModel"] = plan["developerModel"]
    if tasks_path and task_id:
        tasks, execution = routing.parse_tasks(tasks_path)
        task = tasks[task_id]
        state_path = tasks_path.with_name("state.json")
        current: dict[str, Any] = {}
        state: dict[str, Any] = {}
        if state_path.is_file():
            state = read_json(state_path, "adjacent feature state")
            candidate = state.get("tasks", {}).get(task_id)
            if isinstance(candidate, dict):
                current = candidate
        complexity, risk, _ = routing.effective_classification(task, current)
        route = routing.route_task(task, execution, routing.load_policy(), complexity=complexity, risk=risk)
        route["verify"] = routing.preserve_verification(route["verify"], current)
        convergence = current.get("convergence") if isinstance(current.get("convergence"), dict) else {}
        closure = convergence.get("developerClosure") if isinstance(convergence, dict) else None
        capsule.update({
            "objective": task.title,
            "acceptanceCriteria": list(task.verification),
            "paths": [item.removeprefix("file:") for item in task.conflicts if item.startswith("file:")],
            "dependencies": list(task.dependencies), "gates": route.get("verify", []),
            "developerClosure": closure,
            "knownFailures": closure.get("knownFailures", []) if isinstance(closure, dict) else [],
        })
        if role == "reviewer" and isinstance(closure, dict) and isinstance(closure.get("scope"), list):
            capsule["paths"] = closure["scope"]
        findings = convergence.get("reviewFindings", []) if isinstance(convergence, dict) else []
        if role == "developer" and isinstance(findings, list):
            capsule["reviewFindings"] = findings[:12]
        failures = [receipt for receipt in state.get("gates", {}).values()
                    if isinstance(receipt, dict) and receipt.get("task") == task_id and receipt.get("result") == "FAIL"]
        if role == "developer" and failures:
            latest = max(failures, key=lambda receipt: str(receipt.get("at", "")))
            capsule["knownFailures"] = [{key: latest.get(key) for key in ("kind", "command", "evidence", "sourceFingerprint")}]
        if role == "developer" and not closure and not findings and (first_gate := first_gate_context(task)):
            capsule["firstGate"] = first_gate
        handoff = state.get("handoff") if isinstance(state.get("handoff"), dict) else {}
        if handoff:
            capsule["decisions"] = [str(handoff.get("ads", ""))] if handoff.get("ads") else []
    if capsule["paths"]:
        try:
            diff = subprocess.run(
                ["git", "diff", "--no-ext-diff", "--", *capsule["paths"]], cwd=root,
                text=True, capture_output=True, timeout=10, check=False,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            diff = ""
        if diff:
            capsule["partialChanges"] = compress_tool_output(diff, limit=1200)
    return bounded_context_capsule(capsule, role)


def classify_availability_failure(output: str) -> dict[str, str] | None:
    """Normalize known provider failures without retaining their raw output."""
    text = output.lower()
    if any(token in text for token in (
        "insufficient credits", "credits exhausted", "credit balance exhausted",
        "insufficient_quota", "billing hard limit", "budget exceeded",
        "monthly budget exhausted", "premium requests exhausted",
        "http 402", "payment required",
    )):
        return {"kind": "credits_exhausted", "scope": "provider"}
    if any(token in text for token in ("authentication required", "invalid api key", "unauthorized", "http 401")):
        return {"kind": "authentication", "scope": "provider"}
    if any(token in text for token in ("free usage exceeded", "quota exceeded", "usage limit", "insufficient quota")):
        kind = "quota"
    elif any(token in text for token in ("rate limit", "too many requests", "http 429")):
        kind = "rate_limit"
    elif any(token in text for token in ("model unavailable", "model_not_found", "unavailable model")):
        kind = "model_unavailable"
    elif any(token in text for token in ("context window", "context length", "too many tokens")):
        kind = "context_window"
    else:
        return None
    retry = re.search(r"(?:retry(?: after| in)?|wait)\s*(\d+)\s*(seconds?|minutes?|hours?)", text)
    result = {"kind": kind, "scope": "model"}
    if retry:
        result["retryAfterSeconds"] = str(int(retry.group(1)) * {"second": 1, "seconds": 1, "minute": 60, "minutes": 60, "hour": 3600, "hours": 3600}[retry.group(2)])
    return result


def reported_effective_model(output: str) -> str | None:
    """Read an explicit model receipt when a harness emits structured output."""
    for line in reversed(output.splitlines()):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            value = event.get("effectiveModel") or event.get("model")
            if isinstance(value, str) and value:
                return value
    return None


def reduce_context_capsule(capsule: dict[str, Any]) -> dict[str, Any]:
    """Keep the task boundary when a provider rejects the normal context size."""
    compact = dict(capsule)
    compact.pop("partialChanges", None)
    compact["contextReduced"] = True
    return compact


def approve_proposal(root: Path, proposal_id: str, override_values: list[str]) -> dict[str, Any]:
    proposal = load_proposal(root, proposal_id)
    if current_inputs(root, proposal) != proposal.get("inputs"):
        raise ValueError("PROPOSAL_STALE: task, state, or catalog changed; generate a new proposal")
    overrides = parse_overrides(override_values)
    preflight = _validated_preflight_config(proposal.get("preflight"))
    if set(overrides) - {value["role"] for value in proposal["roles"]}:
        raise ValueError("model override names a role outside this activity")
    plan_roles: list[dict[str, Any]] = []
    for contract in proposal["roles"]:
        role = contract["role"]
        requested = overrides.get(role, contract["recommended"]["model"])
        candidate = next((value for value in contract["alternatives"] if value["model"] == requested), None)
        if candidate is None:
            raise ValueError(f"model {requested!r} was not discovered for {role} and provider {proposal['provider']}")
        if not candidate.get("eligible"):
            raise ValueError(f"model {requested!r} refused for {role}: {candidate.get('disabledReason')}")
        if contract.get("locked") and requested != contract["recommended"]["model"]:
            raise ValueError("orchestrator model is locked for this installation; use init --force --orchestrator-model")
        eligible_fallback_routes = [
            {
                "model": value["model"], "provider": value["provider"],
                "agent": value.get("agent", role), "reasoningEffort": value["reasoningEffort"],
                "modelClass": value["class"], "harness": proposal["harness"],
                "reviewCapability": value.get("reviewCapability"),
                "reviewCapabilitySource": value.get("reviewCapabilitySource"),
            }
            for value in contract["alternatives"]
            if value.get("eligible") and value["model"] != requested
        ]
        eligible_fallback_routes.extend(
            {
                "model": value["model"], "provider": value["provider"],
                "agent": value.get("agent", role), "reasoningEffort": value["reasoningEffort"],
                "modelClass": value["class"], "harness": value["harness"],
                "reviewCapability": value.get("reviewCapability"),
                "reviewCapabilitySource": value.get("reviewCapabilitySource"),
            }
            for value in contract.get("crossHarnessAlternatives", [])
            if value.get("model") != requested
        )
        if contract.get("locked"):
            eligible_fallback_routes = []
        order = proposal.get("providerOrder", [])
        if order:
            eligible_fallback_routes.sort(key=lambda value: (value["provider"] != candidate["provider"], order.index(value["provider"])))
        plan_roles.append({
            "role": role,
            "agent": candidate.get("agent", role),
            "model": requested,
            "provider": candidate["provider"],
            "reasoningEffort": candidate["reasoningEffort"],
            "modelClass": candidate["class"],
            "harness": proposal["harness"],
            "requiredFloor": contract["floor"],
            "reviewCapability": candidate.get("reviewCapability"),
            "reviewCapabilitySource": candidate.get("reviewCapabilitySource"),
            "approvedFallbacks": [value["model"] for value in eligible_fallback_routes],
            "fallbackOrder": eligible_fallback_routes,
            "estimate": candidate["estimate"],
            "contextCapsule": bounded_context_capsule(proposal["contextCapsule"], role),
            "routing": contract.get("routing"),
            **({"sandboxMode": "read-only"} if role == "reviewer" and proposal["harness"] == "codex" else {}),
        })
    pairs = proposal.get("reviewPairs", {})
    developer = next((value for value in plan_roles if value["role"] == "developer"), None)
    reviewer = next((value for value in plan_roles if value["role"] == "reviewer"), None)
    if developer and reviewer:
        if not review_pair(developer, reviewer, pairs):
            raise ValueError("REVIEW_PAIR_REQUIRED: selected reviewer must be different and stronger than the developer")
        developer["fallbackOrder"] = [value for value in developer["fallbackOrder"] if review_pair(value, reviewer, pairs)]
        reviewer["fallbackOrder"] = [value for value in reviewer["fallbackOrder"] if all(
            review_pair(worker, value, pairs) for worker in [developer, *developer["fallbackOrder"]]
        )]
        for contract in (developer, reviewer):
            contract["approvedFallbacks"] = [value["model"] for value in contract["fallbackOrder"]]
    elif reviewer:
        author_model = proposal.get("developerModel")
        if author_model and not review_pair({"model": author_model}, reviewer, pairs):
            raise ValueError("REVIEW_PAIR_REQUIRED: selected Reviewer cannot review the actual Developer")
        floor = standalone_review_strength(reviewer, pairs)
        reviewer["fallbackOrder"] = [value for value in reviewer["fallbackOrder"]
                                     if standalone_review_strength(value, pairs) >= floor
                                     and (not author_model or review_pair({"model": author_model}, value, pairs))]
        reviewer["approvedFallbacks"] = [value["model"] for value in reviewer["fallbackOrder"]]
    plan_id = canonical_hash({
        "proposalId": proposal_id, "approval": uuid.uuid4().hex, "roles": plan_roles,
        "inputs": proposal["inputs"], "preflight": preflight,
    })[:20]
    plan = {
        "schemaVersion": 1,
        "kind": "DispatchPlan",
        "planId": plan_id,
        "proposalId": proposal_id,
        "approvedAt": now(),
        "workflow": proposal["workflow"],
        "target": proposal["target"],
        "feature": proposal.get("feature"),
        "task": proposal.get("task"),
        "harness": proposal["harness"],
        "availableHarnesses": proposal.get("availableHarnesses", [proposal["harness"]]),
        "provider": proposal["provider"],
        "providerOrder": proposal.get("providerOrder", []),
        "taskClass": proposal.get("taskClass"),
        "verification": proposal.get("verification", []),
        "inputs": proposal["inputs"],
        "roles": plan_roles,
        "overrides": overrides,
        "status": "APPROVED",
        "executionPolicy": {"session": "fresh", "resume": False, "fork": False},
        "preflight": preflight,
        **({"developerModel": proposal["developerModel"]} if proposal.get("developerModel") else {}),
    }
    plan["contractHash"] = canonical_hash(plan)
    safe_write_json(root / PLANS / f"{plan_id}.json", plan)
    return plan


def load_plan(root: Path, plan_id: str, *, allow_state_change: bool = False) -> dict[str, Any]:
    if not SAFE_ID.fullmatch(plan_id):
        raise ValueError("invalid plan id")
    plan = read_json(root / PLANS / f"{plan_id}.json", "dispatch plan")
    if plan.get("kind") != "DispatchPlan" or plan.get("planId") != plan_id:
        raise ValueError("invalid dispatch plan")
    if plan.get("contractHash") != canonical_hash({key: value for key, value in plan.items() if key != "contractHash"}):
        raise ValueError("PLAN_INTEGRITY: legacy or modified plan requires a new approved proposal")
    current = current_inputs(root, plan)
    expected = plan.get("inputs", {})
    compatible = current == expected or (
        allow_state_change
        and current.get("tasks") == expected.get("tasks")
        and current.get("catalog") == expected.get("catalog")
        and current.get("configuration") == expected.get("configuration")
    )
    if not compatible:
        raise ValueError("PLAN_STALE: task, state, or catalog changed; approve a new proposal")
    if allow_state_change and plan.get("task"):
        state_path = root / ".specs/features" / str(plan["feature"]) / "state.json"
        if state_path.is_file():
            task = read_json(state_path, "feature state").get("tasks", {}).get(plan["task"], {})
            if (routing.state_tool.single_agent(plan.get("taskClass") or {}, plan.get("verification", []))
                    and any(task.get(key) not in {None, "LOW"} for key in ("complexity", "risk"))):
                raise ValueError("PLAN_STALE: single-agent classification changed")
            required = routing.preserve_verification([], task)
            if set(required) - set(plan.get("verification", [])):
                raise ValueError("PLAN_STALE: required acceptance changed; approve a new proposal")
    return plan


def next_fallback(
    root: Path, plan_id: str, role: str, failed_model: str,
    *, failure: dict[str, str] | None = None, failed_harness: str | None = None,
) -> dict[str, Any]:
    plan = load_plan(root, plan_id, allow_state_change=True)
    contract = next((value for value in plan["roles"] if value["role"] == role), None)
    if contract is None:
        raise ValueError(f"role {role!r} is not approved by plan {plan_id}")
    approved = [contract["model"], *contract.get("approvedFallbacks", [])]
    if failed_model not in approved:
        raise ValueError("MODEL_MISMATCH: failed model was not approved")
    path = root / CIRCUITS / f"{plan_id}.json"
    state = read_json(path, "circuit state") if path.is_file() else {"schemaVersion": 1, "planId": plan_id, "failures": {}}
    failures = state.setdefault("failures", {}).setdefault(role, [])
    routes = [contract, *contract.get("fallbackOrder", [])]
    failed_route = next((value for value in routes if value["model"] == failed_model and (failed_harness is None or value["harness"] == failed_harness)), None)
    if failed_route is None:
        raise ValueError("MODEL_MISMATCH: failed harness/model route was not approved")
    failed = next((item for item in failures if item.get("model") == failed_model and item.get("harness", contract["harness"]) == failed_route["harness"]), None)
    if failed is None:
        failed = {"model": failed_model, "provider": failed_route["provider"], "harness": failed_route["harness"], "at": now()}
        if failure:
            failed.update({key: value for key, value in failure.items() if key in {"kind", "scope", "retryAfterSeconds"}})
        failures.append(failed)
    elif failure:
        failed.update({key: value for key, value in failure.items() if key in {"kind", "scope", "retryAfterSeconds"}})
    if failed.get("scope") == "provider":
        provider_failures = state.setdefault("providerFailures", [])
        if not any(value.get("provider") == failed_route["provider"] and value.get("harness") == failed_route["harness"] for value in provider_failures):
            provider_failures.append(dict(failed))
    failed_models = {item.get("model") for item in failures if isinstance(item, dict)}
    route = available_route(contract, [*failures, *state.get("providerFailures", [])])
    replacement = route["model"] if route else None
    state["updatedAt"] = now()
    safe_write_json(path, state)
    if replacement is None:
        wait = {
            "schemaVersion": 1, "kind": "CapacityWait", "planId": plan_id,
            "role": role, "failedModels": sorted(str(value) for value in failed_models),
            "retryAfterSeconds": failure.get("retryAfterSeconds") if failure else None,
            "at": now(),
        }
        safe_write_json(root / WAITS / f"{plan_id}-{role}.json", {key: value for key, value in wait.items() if value is not None})
        return {key: value for key, value in wait.items() if value is not None}
    return {
        "schemaVersion": 1,
        "kind": "ApprovedFallback",
        "planId": plan_id,
        "role": role,
        "failedModels": [item["model"] for item in failures],
        "model": replacement,
        "provider": route.get("provider", plan["provider"]),
        "agent": route.get("agent", role),
        "reasoningEffort": route.get("reasoningEffort"),
        "harness": route.get("harness", plan["harness"]),
    }


def available_route(contract: dict[str, Any], failures: list[dict[str, Any]]) -> dict[str, Any] | None:
    for route in [contract, *contract.get("fallbackOrder", [])]:
        if not any(
            (item.get("kind") == "credits_exhausted" or item.get("harness", contract["harness"]) == route["harness"]) and (
                item.get("model") == route["model"]
                or item.get("scope") == "provider" and item.get("provider") == route["provider"]
            ) for item in failures
        ):
            return route
    return None


def execution_command(root: Path, route: dict[str, Any], capsule: dict[str, Any]) -> list[str]:
    """Build only fresh-session commands. Resume and fork never appear here."""
    harness = route["harness"]
    optional = {"dependencies", "paths", "decisions", "knownFailures", "reviewFindings", "developerClosure"}
    compact = {k: v for k, v in capsule.items() if k not in optional or v not in (None, [])}
    separator = "\n\n" if harness == "opencode" else "\n"
    payload = f'PROVIDER: {route["provider"]}{separator}' + json.dumps(
        {"dispatch": "fresh", "capsule": compact}, ensure_ascii=False, separators=(",", ":"))
    binary = shutil.which(harness if harness != "codex" else "codex")
    if not binary:
        raise ValueError(f"HARNESS_UNAVAILABLE: {harness} executable was not found")
    if harness == "opencode":
        standalone = ["--standalone"] if opencode_compat.installed_major(root) == 2 else []
        return [binary, "run", *standalone, "--format", "json", "--agent", route["agent"], "--model", route["model"], payload]
    if harness == "codex":
        permission_args: list[str] = []
        if route.get("role") == "reviewer":
            if route.get("sandboxMode") not in {None, "read-only"}:
                raise ValueError("REVIEW_READ_ONLY_REQUIRED: conflicting Reviewer sandbox")
            permission_args = ["--sandbox", "read-only"]
        return [binary, "exec", "--json", "--model", route["model"], *permission_args,
                "-c", f'model_reasoning_effort="{route["reasoningEffort"]}"', payload]
    if harness == "claude":
        return [binary, "--print", "--output-format", "json", "--agent", route["agent"], "--model", route["model"], payload]
    if harness == "copilot":
        return [binary, "--prompt", payload, "--agent", route["agent"], "--model", route["model"], "--output-format", "json"]
    raise ValueError(f"HARNESS_UNSUPPORTED: {harness}")


def require_read_only_review_command(role: str, route: dict[str, Any], command: list[str]) -> None:
    if role != "reviewer" or route["harness"] != "codex":
        return
    flags = command[:-1]
    if (flags.count("--sandbox") != 1 or flags.index("--sandbox") + 1 >= len(flags)
            or flags[flags.index("--sandbox") + 1] != "read-only"
            or any(value in flags for value in ("--dangerously-bypass-approvals-and-sandbox", "--approve-for-me", "--full-auto"))):
        raise ValueError("REVIEW_READ_ONLY_REQUIRED: refusing to launch a writable Reviewer")


def codex_reviewer_report(output: str) -> str | None:
    """Return the actual final agent message, separately from runtime model evidence."""
    report = None
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "item.completed":
            item = event.get("item")
            if isinstance(item, dict) and item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                report = item["text"]
    return report


def validate_review_report(report: str | None) -> None:
    try:
        value = json.loads(report or "")
        if not isinstance(value, dict) or value.get("verdict") not in {"PASS", "CHANGES_REQUESTED"}:
            raise ValueError("missing review verdict")
        findings = routing.state_tool.normalize_findings(value.get("findings"))
        evidence = value.get("evidence")
        if not isinstance(evidence, list) or not evidence or any(not isinstance(item, str) or not item.strip() for item in evidence):
            raise ValueError("missing grounded evidence")
        blocking = any(item["severity"] in {"MAJOR", "BLOCKER"} for item in findings)
        if blocking != (value["verdict"] == "CHANGES_REQUESTED"):
            raise ValueError("verdict contradicts findings")
    except (ValueError, TypeError, SystemExit) as error:
        raise ValueError("INVALID_REVIEWER_REPORT: structured verdict, findings and evidence required") from error


def codex_native_model_observation(output: str, root: Path, *, native_home: Path | None = None, reviewer: bool = True) -> dict[str, Any] | None:
    """Correlate native completed-turn metadata without exporting session data."""
    try:
        events = [json.loads(line) for line in output.splitlines() if line.strip()]
        ids = {event.get("thread_id") for event in events if isinstance(event, dict) and event.get("type") == "thread.started"}
        if len(ids) != 1:
            return None
        thread = ids.pop()
        if not isinstance(thread, str) or str(uuid.UUID(thread)) != thread:
            return None
        home = native_home or Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
        paths = list((home / "sessions").glob(f"*/*/*/*{thread}.jsonl"))
        if len(paths) != 1 or paths[0].is_symlink() or not paths[0].is_file():
            return None
        session, contexts, completions = None, {}, []
        token_totals = set()
        compactions = {}
        active_turn = None
        with paths[0].open(encoding="utf-8") as handle:
            for line in handle:
                event = json.loads(line)
                payload = event.get("payload", {})
                if event.get("type") == "compacted":
                    if active_turn is not None:
                        compactions[active_turn] += 1
                elif event.get("type") == "session_meta":
                    session = payload
                elif event.get("type") == "turn_context":
                    active_turn = payload.get("turn_id")
                    contexts[active_turn] = payload
                    compactions.setdefault(active_turn, 0)
                elif event.get("type") == "event_msg" and payload.get("type") == "token_count":
                    total = ((payload.get("info") or {}).get("total_token_usage") or {}).get("total_tokens")
                    if type(total) is int and total > 0:
                        token_totals.add(total)
                elif event.get("type") == "event_msg" and payload.get("type") == "task_complete":
                    completions.append(payload)
                    active_turn = None
        if not session or session.get("id") != thread or session.get("source") != "exec" or session.get("model_provider") != "openai" or Path(session.get("cwd", "")).resolve() != root.resolve():
            return None
        report = codex_reviewer_report(output)
        matches = [contexts[item.get("turn_id")] for item in completions
                   if item.get("turn_id") in contexts and report and item.get("last_agent_message", "").strip() == report.strip()]
        if len(matches) != 1:
            return None
        context = matches[0]
        if (reviewer and context.get("sandbox_policy") != {"type": "read-only"}) or Path(context.get("cwd", "")).resolve() != root.resolve():
            return None
        if not isinstance(context.get("model"), str) or not isinstance(context.get("effort"), str):
            return None
        return {"model": context["model"], "reasoningEffort": context["effort"], "compactions": compactions[context["turn_id"]],
                **({"observedModelCalls": len(token_totals)} if token_totals else {}),
                "sandboxMode": context.get("sandbox_policy", {}).get("type"), "source": "codex-native-completed-turn"}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def route_preflight(
    root: Path,
    route: dict[str, Any],
    *,
    required_executables: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Return serialized blockers for an opted-in route, without launching."""
    base_context = EnvironmentContext.current(root)
    result = preflight_task(
        EnvironmentContext(
            root=root.resolve(),
            home=Path.home(),
            runner=base_context.runner,
            system=base_context.system,
            architecture=base_context.architecture,
            executable_finder=shutil.which,
        ),
        harness=str(route["harness"]),
        agent=str(route["agent"]),
        required_executables=required_executables,
    )
    return result.to_dict()


def developer_report(reply: str) -> dict[str, str]:
    """Expose only compact report fields to the caller, never to the receipt."""
    report = {}
    for line in reply.splitlines():
        label, _, value = line.strip().partition(":")
        value = value.strip()
        if (label in DEVELOPER_RETURN_FIELDS and 0 < len(value) <= 600
                and not routing.state_tool.contains_credential(value)):
            report[label] = value
    return report


def run_dispatch(root: Path, plan_id: str, role: str, *, dry_run: bool = False, timeout: int = 600) -> dict[str, Any]:
    """Serialize CLI dispatches per consumer, including across different plans."""
    if dry_run:
        return _run_dispatch(root, plan_id, role, dry_run=True, timeout=timeout)
    try:
        import fcntl
    except ImportError as error:
        raise ValueError("DISPATCH_UNSUPPORTED: safe process locking requires a POSIX runtime") from error
    path = root / RUNTIME / "dispatch.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("DISPATCH_BUSY: another CLI child is active in this consumer; confirm cancellation before retrying") from error
        if timeout <= 0:
            raise ValueError("dispatch timeout must be positive")
        quality = load_project_manifest(root).get("quality", {}) if (root / ".agent-framework.toml").is_file() else {}
        auto = quality.get("autocorrect", {}) if isinstance(quality, dict) else {}
        enabled = isinstance(auto, dict) and auto.get("enabled") is True and role == "developer"
        limit = auto.get("max_attempts", 3) if isinstance(auto, dict) else 3
        if enabled and (isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 3
                        or not quality.get("dispatch_checkpoint")):
            raise ValueError("AUTOCORRECTION_INVALID: checkpoint and limit 1..3 required")
        if enabled:
            try:
                from . import automation
            except ImportError:
                import automation
            plan = load_plan(root, plan_id, allow_state_change=True)
            if not automation.eligibility(root, str(plan.get("feature")), str(plan.get("task")), limit):
                return {"kind": "AutocorrectionBlocked", "result": "BLOCKED", "reason": "FIX_BUDGET_OR_TASK_STATE"}
            marker = root / RUNTIME / "automatic-launches" / f"{plan_id}-developer.json"
            if marker.exists():
                return {"kind": "AutocorrectionBlocked", "result": "BLOCKED", "reason": "PRIOR_LAUNCH_REQUIRES_RECONCILIATION"}
            safe_write_json(marker, {"planId": plan_id, "status": "started", "at": now()})
        result = _run_dispatch(root, plan_id, role, timeout=timeout)
        while enabled and result.get("kind") == "TaskCheckpointFailed" and result.get("result") == "FAIL":
            try:
                from . import automation
            except ImportError:
                import automation
            plan = load_plan(root, plan_id, allow_state_change=True)
            reservation = automation.reserve(root, str(plan.get("feature")), str(plan.get("task")), plan_id, limit)
            if reservation.get("result") != "RESERVED":
                result.update({"result": "BLOCKED", "autocorrection": reservation})
                return result
            result = _run_dispatch(root, plan_id, role, timeout=timeout)
            result["automaticFixAttempt"] = reservation["attempt"]
        return result


def run_dispatch_checkpoint(root: Path, plan: dict[str, Any], name: str) -> dict[str, Any]:
    """Use the owning repository's CLI boundary; never mutate process-wide cwd."""
    feature, task = plan.get("feature"), plan.get("task")
    if not isinstance(feature, str) or not SAFE_ID.fullmatch(feature) or not routing.WORK_ITEM_RE.fullmatch(str(task)):
        return {"result": "BLOCKED", "reason": "CHECKPOINT_TASK_REQUIRED"}
    try:
        completed = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("state.py")), "task-checkpoint", feature, task, name],
            # Each gate owns its bounded timeout and process-group cleanup.
            cwd=root, text=True, capture_output=True, check=False,
        )
        output = completed.stdout.strip()
        start = output.rfind("\n{")
        value = json.loads(output[start + 1:] if start >= 0 else output)
        if not isinstance(value, dict) or value.get("result") not in {"PASS", "FAIL", "EXTERNAL"}:
            raise ValueError("invalid checkpoint result")
        if completed.returncode and value["result"] == "PASS":
            raise ValueError("invalid successful checkpoint")
        return value
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"result": "BLOCKED", "reason": "CHECKPOINT_EXECUTION_BLOCKED"}


def dispatch_tokens(harness: str, stdout: str, observation: dict | None):
    """Report uncached input, output and cache reads separately."""
    unknown = (None, None, None)
    if harness == "opencode" and observation:
        return tuple(observation.get(k) for k in (
            "observedInputTokens", "observedOutputTokens", "observedCacheReadTokens"))
    if harness != "codex":
        return unknown
    turns = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict) or event.get("type") != "turn.completed":
            continue
        usage = event.get("usage")
        if not isinstance(usage, dict):
            return unknown
        incoming, outgoing, cached = (usage.get(k) for k in (
            "input_tokens", "output_tokens", "cached_input_tokens"))
        if any(type(n) is not int or n < 0 for n in (incoming, outgoing, cached)) or cached > incoming:
            return unknown
        turns.append((incoming - cached, outgoing, cached))
    return tuple(map(sum, zip(*turns))) if turns else unknown


def _run_dispatch(root: Path, plan_id: str, role: str, *, dry_run: bool = False, timeout: int = 600) -> dict[str, Any]:
    """Run a role in a new CLI process and advance only approved fallbacks."""
    plan = load_plan(root, plan_id, allow_state_change=True)
    contract = next((item for item in plan["roles"] if item["role"] == role), None)
    if contract is None:
        raise ValueError(f"role {role!r} is not approved by plan {plan_id}")
    quality = load_project_manifest(root).get("quality", {}) if (root / ".agent-framework.toml").is_file() else {}
    checkpoint_name = quality.get("dispatch_checkpoint") if isinstance(quality, dict) else None
    checkpoints = quality.get("checkpoints", {}) if isinstance(quality, dict) else {}
    definition = checkpoints.get(checkpoint_name) if isinstance(checkpoints, dict) and isinstance(checkpoint_name, str) else None
    gate_names = definition.get("gates") if isinstance(definition, dict) else None
    if checkpoint_name is not None and (
        not isinstance(checkpoint_name, str) or not routing.state_tool.TASK_RE.fullmatch(checkpoint_name)
        or not isinstance(gate_names, list) or not gate_names
        or any(not isinstance(item, str) or not routing.state_tool.TASK_RE.fullmatch(item) for item in gate_names)
        or len(set(gate_names)) != len(gate_names)
        or not plan.get("task")
    ):
        raise ValueError("DISPATCH_CHECKPOINT_INVALID: configure a named checkpoint for a tracked task")
    circuit_path = root / CIRCUITS / f"{plan_id}.json"
    circuits = read_json(circuit_path, "circuit state") if circuit_path.is_file() else {}
    route = available_route(contract, [*circuits.get("failures", {}).get(role, []), *circuits.get("providerFailures", [])])
    if route is None:
        wait_path = root / WAITS / f"{plan_id}-{role}.json"
        wait = read_json(wait_path, "capacity wait") if wait_path.is_file() else {"planId": plan_id, "role": role}
        return {"schemaVersion": 1, "kind": "WaitingForCapacity", "planId": plan_id, "role": role, "wait": wait, "attempts": []}
    route = dict(route)
    attempts: list[dict[str, Any]] = []
    reduce_context = False
    preflight_config = _validated_preflight_config(plan.get("preflight"))
    while True:
        route["role"] = role
        capsule = current_context_capsule(root, plan, role)
        if reduce_context:
            capsule = reduce_context_capsule(capsule)
        if dry_run:
            command = execution_command(root, route, capsule)
            require_read_only_review_command(role, route, command)
            launch = {"harness": route["harness"], "agent": route["agent"], "model": route["model"], "freshSession": True, "command": command[:-1]}
            return {"schemaVersion": 1, "kind": "FreshDispatch", "planId": plan_id, "role": role, "capsule": capsule, "launch": launch, "attempts": attempts}
        if preflight_config is not None:
            preflight = route_preflight(
                root, route,
                required_executables=tuple(preflight_config["requiredExecutables"]),
            )
            if not preflight["ready"]:
                return {
                    "schemaVersion": 1,
                    "kind": "PREFLIGHT_BLOCKED",
                    "planId": plan_id,
                    "role": role,
                    "preflight": preflight,
                    "result": "BLOCKED",
                }
        command = execution_command(root, route, capsule)
        require_read_only_review_command(role, route, command)
        launch = {"harness": route["harness"], "agent": route["agent"], "model": route["model"], "freshSession": True, "command": command[:-1]}
        started_at = datetime.now(timezone.utc).isoformat()
        cpu_start = os.times()
        started = time.monotonic()
        try:
            completed = child_process.supervise(command, root, timeout)
            output = (completed.stdout + "\n" + completed.stderr).strip()
        except subprocess.TimeoutExpired:
            output = "execution timeout"
            completed = None
        cpu_end = os.times()
        cpu_seconds = (cpu_end.children_user - cpu_start.children_user
                       + cpu_end.children_system - cpu_start.children_system)
        timing = {"child_cpu_ms": round(1000 * cpu_seconds), "started_at": started_at, "process_ms": round((time.monotonic() - started) * 1000)}
        failure = classify_availability_failure(output) if completed is not None and completed.returncode else None
        attempt = {"model": route["model"], "harness": route["harness"], "result": "availability_failure" if failure else "completed"}
        observation, reply = opencode_observation.observe_output(completed.stdout, root=root, agent=route["agent"]) if completed is not None and route["harness"] == "opencode" else (None, "")
        if observation is not None:
            attempt["observation"] = observation
        attempts.append(attempt)
        incoming, outgoing, cached = dispatch_tokens(route["harness"], completed.stdout if completed else "", observation)
        if completed is None or completed.returncode:
            record_receipt(root, plan_id, role, "FAIL", route["model"], incoming, outgoing,
                           None, cached, [], effective_harness=route["harness"], model_verified=False,
                           observation=observation, **timing)
        if failure:
            fallback = next_fallback(root, plan_id, role, route["model"], failure=failure, failed_harness=route["harness"])
            if fallback["kind"] == "ApprovedFallback":
                if any(item["model"] == fallback["model"] and item["harness"] == fallback["harness"] for item in attempts):
                    raise ValueError("CIRCUIT_NO_PROGRESS: fallback repeated a failed route")
                route = {**contract, **fallback}
                reduce_context = failure["kind"] == "context_window"
                continue
            return {"schemaVersion": 1, "kind": "WaitingForCapacity", "planId": plan_id, "role": role, "wait": fallback, "attempts": attempts}
        if completed is None or completed.returncode:
            return {"schemaVersion": 1, "kind": "DispatchFailure", "planId": plan_id, "role": role, "launch": launch, "attempts": attempts, "result": "FAIL"}
        native_review = role == "reviewer" and route["harness"] in {"codex", "opencode"}
        effective_model = (observation or {}).get("effectiveModel")
        if not native_review and not effective_model:
            effective_model = reported_effective_model(output)
        if role in {"developer", "reviewer"} and route["harness"] == "codex":
            native = codex_native_model_observation(completed.stdout, root, reviewer=native_review)
            if native is not None:
                if native["reasoningEffort"] != route["reasoningEffort"] or effective_model and effective_model != native["model"]:
                    return {"kind": "MODEL_MISMATCH", "result": "FAIL", "planId": plan_id, "role": role}
                effective_model = native["model"]
                attempt["modelObservation"] = native
                observation = native
        if effective_model and effective_model != route["model"]:
            return {"schemaVersion": 1, "kind": "MODEL_MISMATCH", "planId": plan_id, "role": role, "launch": launch, "attempts": attempts, "requestedModel": route["model"], "effectiveModel": effective_model, "result": "FAIL"}
        if role == "developer" and checkpoint_name:
            load_plan(root, plan_id, allow_state_change=True)
        task_checkpoint = run_dispatch_checkpoint(root, plan, checkpoint_name) if role == "developer" and checkpoint_name else None
        if role == "developer" and not task_checkpoint and routing.state_tool.single_agent(
                plan.get("taskClass") or {}, plan.get("verification", [])):
            task_checkpoint = {"result": "BLOCKED", "reason": "TEST_GATE_REQUIRED"}
        checkpoint_passed = task_checkpoint is None or task_checkpoint.get("result") == "PASS"
        dispatch_result = "DONE" if checkpoint_passed else "FAIL" if task_checkpoint.get("result") == "FAIL" else "BLOCKED"
        review_kind = None
        if native_review:
            report = codex_reviewer_report(completed.stdout) if route["harness"] == "codex" else reply
            try:
                validate_review_report(report)
            except ValueError:
                dispatch_result, review_kind = "FAIL", "InvalidReviewerReport"
            else:
                if effective_model is None:
                    dispatch_result, review_kind = "BLOCKED", "UnverifiedReviewerModel"
        receipt = record_receipt(
            root, plan_id, role, dispatch_result, effective_model or route["model"],
            incoming, outgoing, None, cached, task_checkpoint.get("gateIds", []) if task_checkpoint else [], effective_harness=route["harness"],
            observation=observation,
            model_verified=effective_model is not None, **timing,
        )
        wait_path = root / WAITS / f"{plan_id}-{role}.json"
        if wait_path.exists():
            wait_path.unlink()
        result = {"schemaVersion": 1, "kind": "DispatchCompleted", "planId": plan_id, "role": role, "launch": launch, "attempts": attempts, "effectiveModel": effective_model, "receipt": receipt, "result": "DONE"}
        if native_review:
            result["reviewerReport"] = report
            result["result"] = dispatch_result
            if review_kind:
                result["kind"] = review_kind
        if task_checkpoint is not None:
            result.update({"checkpoint": task_checkpoint, "result": dispatch_result,
                           "kind": "DispatchCompleted" if checkpoint_passed else "TaskCheckpointFailed",
                           "next": task_checkpoint.get("next", "independent-review") if checkpoint_passed else "reconcile-checkpoint"})
        if role == "developer" and (report := developer_report(reply)):
            result["developerReport"] = report
        return result


def pending_capacity(root: Path, target: str) -> dict[str, Any] | None:
    """Find a recoverable capacity wait for a later `continue` invocation."""
    for path in sorted((root / WAITS).glob("*.json")):
        try:
            wait = read_json(path, "capacity wait")
            plan = load_plan(root, str(wait["planId"]), allow_state_change=True)
        except (KeyError, ValueError):
            continue
        if plan.get("target") == target:
            return wait
    return None


def record_receipt(
    root: Path,
    plan_id: str,
    role: str,
    result: str,
    effective_model: str,
    input_tokens: int | None,
    output_tokens: int | None,
    cost_microunits: int | None,
    cache_tokens: int | None,
    gates: list[str],
    effective_harness: str | None = None,
    manifest: dict[str, Any] | None = None,
    correlation_id: str | None = None,
    observation: dict[str, Any] | None = None,
    model_verified: bool = True,
    started_at: str | None = None,
    process_ms: int | None = None,
    child_cpu_ms: int | None = None,
) -> dict[str, Any]:
    plan = load_plan(root, plan_id, allow_state_change=True)
    manifest = manifest if manifest is not None else load_project_manifest(root)
    contract = next((value for value in plan["roles"] if value["role"] == role), None)
    if contract is None:
        raise ValueError(f"role {role!r} is not approved by plan {plan_id}")
    approved_models = [contract["model"], *contract.get("approvedFallbacks", [])]
    if effective_model not in approved_models:
        raise ValueError("MODEL_MISMATCH: effective model was not approved")
    if result not in SAFE_RESULT:
        raise ValueError(f"invalid dispatch result: {result}")
    for name, value in (("input tokens", input_tokens), ("output tokens", output_tokens), ("cache tokens", cache_tokens), ("cost", cost_microunits)):
        if value is not None and (isinstance(value, bool) or value < 0):
            raise ValueError(f"{name} must be a non-negative integer")
    if len(gates) > 20 or any(
        not isinstance(value, str) or not value.strip() or len(value) > 500
        or routing.METRIC_FORBIDDEN.search(value) or routing.state_tool.contains_credential(value)
        for value in gates
    ):
        raise ValueError("gates must be compact fact-only strings without sensitive data")
    actual_class = contract["modelClass"]
    if role == "developer":
        actual_class = next(
            (name for name in CLASS_ORDER if effective_model in routing.mapped_models(effective_harness or plan["harness"], name, root=root)),
            catalog.classify_model(effective_model),
        )
    effective_route = next(
        (value for value in contract.get("fallbackOrder", []) if value.get("model") == effective_model),
        contract,
    )
    receipt_harness = effective_harness or effective_route.get("harness", plan["harness"])
    receipt = {
        "schemaVersion": 1,
        "kind": "DispatchReceipt",
        "startedAt": started_at,
        "processMs": process_ms,
        "childCpuMs": child_cpu_ms,
        "observedModelCalls": (observation or {}).get("observedModelCalls"),
        "planId": plan_id,
        "proposalId": plan["proposalId"],
        "task": plan.get("task") or "T000",
        "feature": plan.get("feature"),
        "role": role,
        "harness": receipt_harness,
        "provider": effective_route["provider"],
        "model": effective_model if model_verified else None,
        "requestedModel": effective_model,
        "modelVerification": "verified" if model_verified else "unverified",
        "modelClass": actual_class,
        "requiredFloor": contract["requiredFloor"],
        "selectionStrategy": (contract.get("routing") or {}).get("selectionStrategy"),
        "requiredCapabilities": (contract.get("routing") or {}).get("requiredCapabilities", []),
        "costTier": next((value.get("costTier") for value in contract.get("fallbackOrder", []) if value.get("model") == effective_model), None),
        "estimatedInputTokens": (contract.get("routing") or {}).get("estimatedInputTokens"),
        "estimatedOutputTokens": (contract.get("routing") or {}).get("estimatedOutputTokens"),
        "estimatedCost": (contract.get("routing") or {}).get("estimatedCost"),
        "actualCost": cost_microunits,
        "escalationCount": 0,
        "escalationReason": None,
        "reasoningEffort": effective_route["reasoningEffort"],
        "effortVerification": "verified" if observation and observation.get("source") == "codex-native-completed-turn" else "requested" if receipt_harness == "codex" else "unverified",
        "inputTokens": input_tokens,
        "outputTokens": output_tokens,
        "cacheTokens": cache_tokens,
        "reasoningTokens": (observation or {}).get("observedReasoningTokens"),
        "cacheWriteTokens": (observation or {}).get("observedCacheWriteTokens"),
        "costMicrounits": cost_microunits,
        "result": result,
        "gates": gates,
        "modelMismatch": effective_model != contract["model"],
        "observation": observation,
        "at": now(),
    }
    compact = {key: value for key, value in receipt.items() if value is not None}
    metric: dict[str, Any] | None = None
    feature = plan.get("feature")
    if model_verified and role == "developer" and feature and SAFE_ID.fullmatch(str(feature)) and routing.WORK_ITEM_RE.fullmatch(str(receipt["task"])):
        metric = routing.validate_metric_event({
            "task": receipt["task"], "harness": receipt["harness"], "agent": role,
            "model": effective_model, "modelClass": actual_class, "result": result,
            "inputTokens": input_tokens, "outputTokens": output_tokens,
            "costMicrounits": cost_microunits, "at": receipt["at"],
        }, root=root)
    path = root / RECEIPTS
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(compact, ensure_ascii=False, separators=(",", ":")) + "\n")
    if metric is not None:
        metric_path = root / ".specs" / "features" / str(feature) / "metrics.jsonl"
        metric_path.parent.mkdir(parents=True, exist_ok=True)
        with metric_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(metric, ensure_ascii=False, separators=(",", ":")) + "\n")
    try:
        config = DecisionConfig.from_manifest(manifest)
        if config.enabled:
            correlation_id = correlation_id or _find_decision_correlation(root, plan)
            decision_task_id = _decision_task_id(plan.get("task"), str(plan.get("target") or ""))
            observe_post(
                config,
                {"eventualResult": result, "comparison": {}, "usage": {
                    "inputTokens": input_tokens, "outputTokens": output_tokens,
                    "cacheTokens": cache_tokens, "costMicrounits": cost_microunits,
                }, "model": effective_model, "role": role, "gates": gates,
                 "feature": feature or "decision-plane", "task": decision_task_id,
                 "taskId": decision_task_id, "taskContext": contract.get("contextCapsule", {}),
                 "authoritativePreDecision": {"planId": plan_id, "proposalId": plan.get("proposalId"),
                                               "model": contract.get("model"), "provider": contract.get("provider")}},
                root=root, correlation_id=correlation_id,
            )
    except Exception:
        pass
    return compact


def processed_tokens(event: dict) -> int | None:
    """Codex includes reasoning in output. OpenCode counts it separately."""
    fields = ["inputTokens", "outputTokens", "cacheTokens"]
    if event.get("harness") == "opencode":
        fields.extend(["reasoningTokens", "cacheWriteTokens"])
    elif event.get("harness") != "codex":
        return None
    if all(type(event.get(k)) is int and event[k] >= 0 for k in fields):
        return sum(event[k] for k in fields)
    return None


def measured_test_quality(state: dict, task_id: str, ids: set, accepted: datetime) -> dict:
    """Compare measured test exits only within the same configuration."""
    tool = routing.state_tool
    closure = state["tasks"][task_id]["convergence"]["developerClosure"]
    required = {c for c in closure.get("requiredCriteria", [])
                if isinstance(c, str) and tool.CRITERION_RE.fullmatch(c)}
    verified, samples = set(), []
    for key, gate in state["gates"].items():
        if (not isinstance(gate, dict) or gate.get("task") != task_id or gate.get("role") != "developer"
                or gate.get("kind") not in tool.TEST_GATE_KINDS or gate.get("outcome") != "EXITED"):
            continue
        at = tool.evidence_time(gate.get("at"))
        config, source, code = (gate.get(k) for k in ("configurationFingerprint", "sourceFingerprint", "exitCode"))
        if (not at or at > accepted or type(code) is not int or code < 0
                or not all(isinstance(v, str) and tool.FINGERPRINT_RE.fullmatch(v) for v in (config, source))
                or gate.get("result") != ("PASS" if code == 0 else "FAIL")):
            continue
        samples.append((at, config, source, code))
        if key in ids and code == 0 and isinstance(gate.get("criteria"), list):
            verified.update(c for c in gate["criteria"] if isinstance(c, str) and c in required)
    prior = {}
    baselines = failures = 0
    for _, config, source, code in sorted(samples, key=lambda item: item[0]):
        previous = prior.get(config)
        if previous and previous[0] != source and previous[1] == 0:
            baselines += 1
            failures += int(code != 0)
        prior[config] = (source, code)
    return {"testRegressions": failures if baselines else None, "passingBaselines": baselines,
            "verifiedCriteria": len(verified) if required else None, "requiredCriteria": len(required) or None}


def report_label(value: object) -> str:
    if (not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/:+-]{0,159}", value)
            or routing.METRIC_FORBIDDEN.search(value) or routing.state_tool.contains_credential(value)
            or any(routing.state_tool.contains_credential(value[i+1:]) for i, c in enumerate(value) if c == "_")
            or re.search(r"ses_|[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}", value, re.I)):
        return "unknown"
    return value


def observed_work(attempts: list[dict], counters: dict) -> dict:
    observations = [e["observation"] for e in attempts if isinstance(e.get("observation"), dict)]
    result = {}
    for name, rows in (("childCpuMs", attempts), ("repeatedLookups", observations),
                       ("compactions", observations)):
        values = [n for row in rows if type(n := row.get(name)) is int and n >= 0]
        result[name] = sum(values) if values else None
        result[name + "Samples"] = len(values)
    for name in ("humanInterventions", "resumptions", "conflicts"):
        value = counters.get(name)
        result[name] = value if type(value) is int and value >= 0 else None
    return result


def accepted_delivery(state: dict, task_id: str, events: list[dict]) -> dict | None:
    """Attribute attempts to the latest recorded acceptance, never to DONE alone."""
    task = state["tasks"][task_id]
    closure = task["convergence"]["developerClosure"]
    if task.get("status") != "passed" or closure.get("status") != "VERIFIED":
        return None
    fingerprint = closure["sourceFingerprint"]
    if not isinstance(fingerprint, str) or not routing.state_tool.FINGERPRINT_RE.fullmatch(fingerprint):
        return None
    gates = state["gates"]
    ids = set(closure["gateIds"])
    if not ids or any(gates[k].get("task") != task_id or gates[k].get("role") != "developer"
                      or gates[k].get("sourceFingerprint") != fingerprint
                      or gates[k].get("result") not in {"PASS", "SKIP"} for k in ids):
        return None
    direct = routing.state_tool.single_agent(task)
    if direct:
        if not any(gates[k].get("kind") in routing.state_tool.TEST_GATE_KINDS
                   and gates[k]["result"] == "PASS" and closure.get("manifestFingerprint")
                   and gates[k].get("manifestFingerprint") == closure["manifestFingerprint"] for k in ids):
            return None
        end = closure["at"]
    else:
        review = gates[f"reviewer-{task_id}"]
        if (review.get("result") != "PASS" or review.get("task") != task_id
                or review.get("role") != "reviewer" or review.get("sourceFingerprint") != fingerprint):
            return None
        end = review["at"]
    timestamp = routing.state_tool.evidence_time
    start, closed, accepted = timestamp(state["created"]), timestamp(closure["at"]), timestamp(end)
    if not start or not closed or not accepted or not start <= closed <= accepted:
        return None
    # A direct checkpoint writes its receipt just after closing the task.
    # Its gate IDs bind that final receipt even across a second boundary.
    bound = [i for i, e in enumerate(events) if e.get("role") == "developer"
             and e.get("result") == "DONE" and ids.issubset(e.get("gates", []))
             and timestamp(e.get("at")) and timestamp(e["at"]) >= start.replace(microsecond=0)]
    if not bound:
        return None
    last = bound[0]
    attempts = [e for i, e in enumerate(events)
                if (at := timestamp(e.get("at"))) and at >= start.replace(microsecond=0)
                and ((at < accepted.replace(microsecond=0) or i <= last) if direct else at <= accepted)]
    if not direct and (events[last] not in attempts or not any(
            e.get("role") == "reviewer" and e.get("result") == "DONE"
            and closed.replace(microsecond=0) <= timestamp(e["at"]) <= accepted for e in attempts)):
        return None
    counts = {}
    for event in attempts:
        role = report_label(event.get("role") or event.get("agent"))
        counts[role] = counts.get(role, 0) + 1
    measured = [n for e in attempts if (n := processed_tokens(e)) is not None]
    costs = [e["costMicrounits"] for e in attempts if type(e.get("costMicrounits")) is int and e["costMicrounits"] >= 0]
    gate_ids = {g for event in attempts for g in event.get("gates", []) if isinstance(g, str)}
    durations = [gates.get(g, {}).get("durationMs") for g in gate_ids]
    durations = [n for n in durations if type(n) is int and n >= 0]
    calls = [e["observedModelCalls"] for e in attempts if type(e.get("observedModelCalls")) is int and e["observedModelCalls"] >= 0]
    processes = [e["processMs"] for e in attempts if type(e.get("processMs")) is int and e["processMs"] >= 0]
    starts = [timestamp(e.get("startedAt")) for e in attempts]
    elapsed = None
    if all(starts) and max(starts) <= accepted:
        elapsed = round((accepted - min(starts)).total_seconds() * 1000)
    counters = state.get("metrics", {}).get("tasks", {}).get(task_id, {})
    reopened = counters.get("reopenings")
    rounds = counters.get("reviewRounds")
    fixes = counters.get("fixRounds", 0 if rounds == 1 else None)
    reviewed = not direct and type(rounds) is int and rounds > 0
    required = closure.get("requiredGates")
    verified = checks = None
    if isinstance(required, list) and required and all(isinstance(k, str) for k in required):
        passed = {gates[k].get("kind") for k in ids if gates[k]["result"] == "PASS"}
        verified = len(set(required) & passed) + int(not direct)
        checks = len(set(required)) + int(not direct)
    return {"sourceFingerprint": fingerprint, "acceptedAt": end, "runs": len(attempts),
            **measured_test_quality(state, task_id, ids, accepted),
            **observed_work(attempts, counters),
            "reopenings": reopened if type(reopened) is int and reopened >= 0 else None,
            "firstReviewPassed": rounds == 1 if reviewed else None,
            "fixRounds": fixes if reviewed and type(fixes) is int and 0 <= fixes < rounds else None,
            "verifiedChecks": verified, "requiredChecks": checks,
            "elapsedMs": elapsed, "processMs": sum(processes) if processes else None,
            "processSamples": len(processes), "validationMs": sum(durations) if durations else None,
            "validationSamples": len(durations), "validationGates": len(gate_ids),
            "observedModelCalls": sum(calls) if calls else None, "modelCallSamples": len(calls),
            "costSamples": len(costs), "attemptsByRole": counts, "processedTokens": sum(measured), "processedSamples": len(measured),
            "costMicrounits": sum(costs) if len(costs) == len(attempts) else None}


def usage_report(root: Path) -> dict[str, Any]:
    totals: dict[str, dict[str, int]] = {}
    roles: dict[str, dict[str, int]] = {}
    providers: dict[str, dict[str, int]] = {}
    paths = [root / RECEIPTS]
    feature_root = root / ".specs" / "features"
    if feature_root.is_dir():
        paths.extend(sorted(feature_root.glob("*/metrics.jsonl")))
    tasks = {}
    projections = {}
    attempts = {}
    invalid_entries = 0
    for path in paths:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            continue
        except (OSError, UnicodeError):
            invalid_entries += 1
            continue
        for line in lines:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                invalid_entries += 1
                continue
            if not isinstance(event, dict):
                invalid_entries += 1
                continue
            receipt = path == paths[0]
            feature = event.get("feature") if receipt else path.parent.name
            role = event.get("role") or event.get("agent")
            key = (feature, role, *(event.get(k) for k in (
                "at", "task", "model", "result", "inputTokens", "outputTokens", "costMicrounits")))
            try:
                hash(key)
            except TypeError:
                invalid_entries += 1
                continue
            if receipt and role == "developer":
                projections[key] = projections.get(key, 0) + 1
            elif not receipt and projections.get(key):
                projections[key] -= 1
                continue
            model = report_label(event.get("model"))
            task = f"{report_label(feature)}/{report_label(event.get('task'))}"
            if (isinstance(feature, str) and feature == report_label(feature) and SAFE_ID.fullmatch(feature)
                    and isinstance(event.get("task"), str) and routing.WORK_ITEM_RE.fullmatch(event["task"])):
                attempts.setdefault((feature, event["task"]), []).append(event)
            processed = processed_tokens(event)
            for groups, name in ((totals, model), (tasks, task)):
                total = groups.setdefault(name, dict.fromkeys((
                    "runs", "inputTokens", "outputTokens", "cacheTokens", "reasoningTokens", "cacheWriteTokens",
                    "costMicrounits", "costSamples", "tokenSamples", "processedTokens", "processedSamples"), 0))
                total["runs"] += 1
                if processed is not None:
                    total["processedTokens"] += processed
                    total["processedSamples"] += 1
                if all(type(event.get(k)) is int and event[k] >= 0 for k in ("inputTokens", "outputTokens")):
                    total["tokenSamples"] += 1
                for field in ("inputTokens", "outputTokens", "cacheTokens", "reasoningTokens", "cacheWriteTokens", "costMicrounits"):
                    if type(event.get(field)) is int and event[field] >= 0:
                        total[field] += event[field]
                        if field == "costMicrounits":
                            total["costSamples"] += 1
            for group, key_name in ((roles, report_label(role)), (providers, report_label(event.get("provider")))):
                grouped = group.setdefault(key_name, {"runs": 0, "inputTokens": 0, "outputTokens": 0, "costMicrounits": 0, "escalations": 0})
                grouped["runs"] += 1
                for field in ("inputTokens", "outputTokens", "costMicrounits"):
                    if isinstance(event.get(field), int):
                        grouped[field] += event[field]
                if isinstance(event.get("escalationCount"), int):
                    grouped["escalations"] += event["escalationCount"]
    deliveries = {}
    states = {}
    for (feature, task_id), rows in attempts.items():
        try:
            if feature not in states:
                path = feature_root / feature / "state.json"
                if not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
                    continue
                states[feature] = json.loads(path.read_text(encoding="utf-8"))
            delivery = accepted_delivery(states[feature], task_id, rows)
            if delivery:
                deliveries[f"{feature}/{task_id}"] = delivery
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
            continue  # Missing or invalid state cannot establish acceptance.
    return {"schemaVersion": 1, "models": totals, "acceptedDeliveries": deliveries, "tasks": tasks, "roles": roles, "providers": providers,
            "invalidEntries": invalid_entries,
            "tokensUnknown": bool(invalid_entries) or any(value["tokenSamples"] < value["runs"] for value in totals.values()),
            "costUnknown": bool(invalid_entries) or any(value["costSamples"] < value["runs"] for value in totals.values())}
