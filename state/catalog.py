#!/usr/bin/env python3
"""Project-local model catalog discovery and locking; Python stdlib only."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from . import opencode_compat
    from .model_router import ModelDescriptor
except ImportError:
    import opencode_compat
    from model_router import ModelDescriptor


LOCK_PATH = Path(".agent-managed/model-catalog.lock.json")
HARNESS_ROOTS = {
    "opencode": Path(".opencode"),
    "codex": Path(".codex"),
    "copilot": Path(".github"),
    "claude": Path(".claude"),
}
EXECUTABLES = {"opencode": "opencode", "codex": "codex", "copilot": "copilot", "claude": "claude"}
# Framework provider vocabulary vs native harness provider IDs.
# OpenCode identifies GitHub Copilot as `github-copilot` (models.dev and
# `opencode models <provider>`); the framework normalizes it to `copilot`
# so harness=copilot, provider=copilot, and harness=opencode+provider=copilot
# share one vocabulary. Auth stays with OpenCode; only IDs are mapped.
PROVIDER_ALIASES = {
    "github-copilot": "copilot",
}
# Native provider IDs probed per framework provider (first match wins).
NATIVE_PROVIDER_IDS = {
    "copilot": ("github-copilot", "copilot"),
}
HARNESS_CAPABILITIES = {
    "opencode": {"modelDiscovery": True, "perInvocationModel": False, "reasoningEffort": True, "effectiveModelReceipt": True},
    "codex": {"modelDiscovery": False, "perInvocationModel": True, "reasoningEffort": True, "effectiveModelReceipt": True},
    "copilot": {"modelDiscovery": False, "perInvocationModel": True, "reasoningEffort": False, "effectiveModelReceipt": True},
    "claude": {"modelDiscovery": False, "perInvocationModel": True, "reasoningEffort": True, "effectiveModelReceipt": True},
}
CLASS_ORDER = ("cost-efficient-coding", "balanced-coding", "strong-coding", "strongest-appropriate")
MODEL_LINE = re.compile(r"(?<![A-Za-z0-9._/-])([A-Za-z0-9._-]+/[A-Za-z0-9._:@+/-]+)(?![A-Za-z0-9._/-])")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fingerprint(harnesses: dict[str, Any]) -> str:
    canonical = json.dumps({"schemaVersion": 1, "harnesses": harnesses}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def consumer_root(start: Path | None = None) -> Path:
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / ".agent-framework.toml").is_file():
            return candidate
    return current


def normalize_provider(provider: str, harness: str) -> str:
    """Map a native harness provider ID to the framework provider vocabulary."""
    return PROVIDER_ALIASES.get(provider, provider or harness)


def classify_model(model: str) -> str:
    """Legacy compatibility class, never a model-name quality heuristic.

    Unknown discovered models remain balanced until provider metadata or a
    project override classifies them. Routing itself uses descriptors.
    """
    return CLASS_ORDER[1]


def descriptor_fields(*, classes: list[str], capabilities: list[str], source: str) -> dict[str, Any]:
    """Normalize legacy class data into provider-neutral descriptor metadata."""
    rank = max((CLASS_ORDER.index(value) for value in classes if value in CLASS_ORDER), default=1)
    tier = ("ECONOMY", "STANDARD", "PREMIUM", "PREMIUM")[rank]
    level = ("low", "medium", "high", "high")[rank]
    return {
        "displayName": None,
        "inputCostPer1MTokens": None,
        "outputCostPer1MTokens": None,
        "reasoningCostPer1MTokens": None,
        "costTier": tier,
        "reasoningCapability": level if "reasoning" in capabilities or rank >= 2 else "unknown",
        "codingCapability": level,
        "reviewCapability": level,
        "toolCapability": level if "toolcall" in capabilities else "medium",
        "maxOutputTokens": None,
        "supportsTools": True,
        "supportsReasoning": "reasoning" in capabilities or (True if rank >= 2 else None),
        "supportsStructuredOutput": None,
        "speedTier": None,
        "metadataSource": source,
    }


def descriptor_from_entry(entry: dict[str, Any]) -> ModelDescriptor:
    """Read v1 catalog entries and v2 descriptor fields without name inference."""
    return ModelDescriptor(
        provider=str(entry.get("provider", "unknown")), model_id=str(entry.get("id", "unknown")),
        display_name=entry.get("displayName"),
        input_cost_per_1m_tokens=entry.get("inputCostPer1MTokens"),
        output_cost_per_1m_tokens=entry.get("outputCostPer1MTokens"),
        reasoning_cost_per_1m_tokens=entry.get("reasoningCostPer1MTokens"),
        cost_tier=str(entry.get("costTier", "STANDARD")),
        reasoning_capability=str(entry.get("reasoningCapability", "unknown")),
        coding_capability=str(entry.get("codingCapability", "medium")),
        review_capability=str(entry.get("reviewCapability", "medium")),
        tool_capability=str(entry.get("toolCapability", "medium")),
        context_window=entry.get("contextWindow"), max_output_tokens=entry.get("maxOutputTokens"),
        supports_tools=entry.get("supportsTools", True), supports_reasoning=entry.get("supportsReasoning"),
        supports_structured_output=entry.get("supportsStructuredOutput"), speed_tier=entry.get("speedTier"),
        availability=bool(entry.get("available", True)), metadata_source=str(entry.get("metadataSource", entry.get("source", "harness"))),
    )


DESCRIPTOR_OVERRIDE_FIELDS = frozenset({
    "displayName", "inputCostPer1MTokens", "outputCostPer1MTokens", "reasoningCostPer1MTokens",
    "costTier", "reasoningCapability", "codingCapability", "reviewCapability", "toolCapability",
    "contextWindow", "maxOutputTokens", "supportsTools", "supportsReasoning", "supportsStructuredOutput",
    "speedTier", "availability",
})


def apply_metadata_overrides(entries: list[dict[str, Any]], overrides: Any) -> list[dict[str, Any]]:
    """Apply project-owned catalog metadata in one place.

    Keys are ``provider/model`` and values use descriptor camelCase fields.
    Unknown keys are retained only when they are recognized descriptor fields.
    """
    if not isinstance(overrides, dict):
        return entries
    allowed = DESCRIPTOR_OVERRIDE_FIELDS
    result: list[dict[str, Any]] = []
    for entry in entries:
        updated = dict(entry)
        # Accept framework `provider/model` keys and native harness model IDs
        # (e.g. OpenCode `github-copilot/<model>` under provider `copilot`).
        override = overrides.get(f"{entry.get('provider')}/{entry.get('id')}")
        if not isinstance(override, dict):
            override = overrides.get(str(entry.get("id")))
        if isinstance(override, dict):
            updated.update({name: value for name, value in override.items() if name in allowed})
            updated["metadataSource"] = "project-override"
            updated["costUnknown"] = not (
                isinstance(updated.get("inputCostPer1MTokens"), (int, float))
                and isinstance(updated.get("outputCostPer1MTokens"), (int, float))
            )
        result.append(updated)
    return result


def configured_models(root: Path, harness: str) -> list[dict[str, Any]]:
    path = root / HARNESS_ROOTS[harness] / "routing.json"
    try:
        mapping = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for family in ("modelClasses", "reviewClasses", "qaClasses"):
        entries = mapping.get(family, {}) if isinstance(mapping, dict) else {}
        if not isinstance(entries, dict):
            continue
        for class_name, value in entries.items():
            if not isinstance(value, dict):
                continue
            candidates = value.get("candidates")
            options = candidates if isinstance(candidates, list) else [value]
            for option in options:
                if not isinstance(option, dict) or not isinstance(option.get("model"), str):
                    continue
                model = option["model"]
                provider = normalize_provider(str(option.get("provider", harness)), harness)
                key = (provider, model)
                entry = found.setdefault(key, {
                    "id": model,
                    "provider": provider,
                    "classes": [],
                    "capabilities": ["coding"],
                    "contextWindow": None,
                    "reasoningEfforts": [],
                    "source": "configured",
                    "available": True,
                    "price": None,
                    "costUnknown": True,
                })
                portable_class = class_name if class_name in CLASS_ORDER else classify_model(model)
                if portable_class not in entry["classes"]:
                    entry["classes"].append(portable_class)
                effort = option.get("reasoningEffort")
                if isinstance(effort, str) and effort not in entry["reasoningEfforts"]:
                    entry["reasoningEfforts"].append(effort)
                entry.update(descriptor_fields(
                    classes=entry["classes"], capabilities=entry["capabilities"], source="configured",
                ))
    return list(found.values())


def discovery_command(harness: str) -> list[str] | None:
    if harness == "opencode":
        return ["opencode", "models"]
    override = os.environ.get(f"AGENT_KIT_{harness.upper()}_MODELS_COMMAND")
    return override.split() if override else None


def discovery_verbose_command(harness: str) -> list[str] | None:
    """Officially supported rich discovery; one JSON document per model."""
    if harness == "opencode":
        return ["opencode", "models", "--verbose"]
    return None


VERBOSE_HEADER = re.compile(r"([A-Za-z0-9._~-]+)/(\S+)")


def parse_verbose_models(output: str, harness: str) -> list[dict[str, Any]]:
    """Parse `opencode models --verbose`: `<provider>/<id>` + JSON document.

    Returns normalized entries with harness, provider, model_id, availability,
    capabilities, context, effort support, and source. Never raises on
    malformed blocks; they are skipped.
    """
    entries: list[dict[str, Any]] = []
    lines = output.splitlines()
    index = 0
    while index < len(lines):
        header = lines[index].strip()
        match = VERBOSE_HEADER.fullmatch(header)
        if not match:
            index += 1
            continue
        index += 1
        start = None
        depth = 0
        end = None
        cursor = index
        while cursor < len(lines):
            for character in lines[cursor]:
                if character == "{":
                    if start is None:
                        start = cursor
                    depth += 1
                elif character == "}":
                    depth -= 1
                    if start is not None and depth == 0:
                        end = cursor
                        break
            if end is not None:
                break
            cursor += 1
        if start is None or end is None:
            continue
        try:
            document = json.loads("\n".join(lines[start:end + 1]))
        except json.JSONDecodeError:
            index = end + 1
            continue
        if not isinstance(document, dict):
            index = end + 1
            continue
        native_provider = str(document.get("providerID") or match.group(1))
        provider = normalize_provider(native_provider, harness)
        model_id = str(document.get("id") or match.group(2))
        full_id = f"{native_provider}/{model_id}"
        limit = document.get("limit") if isinstance(document.get("limit"), dict) else {}
        context = limit.get("context")
        raw_capabilities = document.get("capabilities") if isinstance(document.get("capabilities"), dict) else {}
        capabilities = ["coding"]
        if raw_capabilities.get("reasoning") is True:
            capabilities.append("reasoning")
        if raw_capabilities.get("toolcall") is True:
            capabilities.append("toolcall")
        inputs = raw_capabilities.get("input") if isinstance(raw_capabilities.get("input"), dict) else {}
        for modality in ("image", "audio", "video", "pdf"):
            if inputs.get(modality) is True and modality not in capabilities:
                capabilities.append(modality)
        efforts: list[str] = []
        if HARNESS_CAPABILITIES.get(harness, {}).get("reasoningEffort") and "reasoning" in capabilities:
            efforts = ["low", "medium"]
        entries.append({
            "id": full_id,
            "provider": provider,
            "classes": [classify_model(full_id)],
            "capabilities": capabilities,
            "contextWindow": context if isinstance(context, int) else None,
            "reasoningEfforts": efforts,
            "source": "harness",
            "available": document.get("status", "active") == "active",
            "price": None,
            "costUnknown": True,
            **descriptor_fields(classes=[classify_model(full_id)], capabilities=capabilities, source="harness"),
        })
        index = end + 1
    return entries


def run_discovery(command: list[str] | None, executable: str, root: Path, *, timeout: float = 10, diagnostics: dict | None = None) -> tuple[int | None, str]:
    """Run a bounded probe; optional diagnostics contain categories, never logs."""
    if command is not None and executable == "opencode" and len(command) > 1 and command[1] == "models" and os.environ.get("AGENT_KIT_OPENCODE_DISCOVERY_PURE") == "1":
        # Explicit opt-in for metadata queries only. Never change dispatch,
        # plugin configuration, or silently disable plugins after a failure.
        command = [command[0], "--pure", *command[1:]]
    if diagnostics is not None:
        diagnostics.update(command=command, failure=None, exitCode=None)
    if command is None or shutil.which(executable) is None:
        if diagnostics is not None:
            diagnostics["failure"] = "harness-missing"
        return None, ""
    try:
        result = subprocess.run(command, cwd=root, text=True, capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        if diagnostics is not None:
            diagnostics["failure"] = "timeout"
        return None, ""
    except OSError:
        if diagnostics is not None:
            diagnostics["failure"] = "launch-failed"
        return None, ""
    if diagnostics is not None:
        diagnostics["exitCode"] = result.returncode
        if result.returncode != 0:
            text = (result.stderr + "\n" + result.stdout).lower()
            if any(token in text for token in ("authentication required", "not authenticated", "not logged in", "unauthorized", "invalid api key")):
                diagnostics["failure"] = "auth-required"
            elif any(token in text for token in ("unknown flag", "unrecognized flag", "unknown argument", "too many arguments")):
                diagnostics["failure"] = "unsupported-arguments"
            elif any(token in text for token in ("configinvalid", "invalid configuration", "configuration is invalid")):
                diagnostics["failure"] = "configuration-error"
            else:
                diagnostics["failure"] = "command-failed"
    return result.returncode, result.stdout


def probe_native_providers(root: Path, harness: str, providers: list[str]) -> list[dict[str, Any]]:
    """Filtered per-provider discovery (`opencode models <provider>`).

    Fallback for environments where the full model list comes back empty or
    fails but a provider-filtered probe works. Only IDs are probed — models
    are still discovered dynamically, never hardcoded. Prefers the rich
    verbose document per provider, falling back to the plain filtered list.
    """
    if harness != "opencode":
        return []
    executable = EXECUTABLES[harness]
    if opencode_compat.installed_major(root) == 2:
        code, output = run_discovery([executable, "models", "--standalone"], executable, root, timeout=30)
        if code != 0:
            return []
        return [
            {"id": model, "provider": normalize_provider(model.split("/", 1)[0], harness)}
            for model in dict.fromkeys(MODEL_LINE.findall(output))
            if normalize_provider(model.split("/", 1)[0], harness) in providers
        ]
    merged: list[dict[str, Any]] = []
    for provider in providers:
        for native in NATIVE_PROVIDER_IDS.get(provider, (provider,)):
            items: list[dict[str, Any]] = []
            returncode, stdout = run_discovery([executable, "models", native, "--verbose"], executable, root, timeout=30)
            if returncode == 0 and stdout.strip():
                items = [
                    entry for entry in parse_verbose_models(stdout, harness)
                    if entry.get("provider") == provider
                ]
            if not items:
                returncode, stdout = run_discovery([executable, "models", native], executable, root, timeout=30)
                if returncode == 0:
                    items = [
                        {
                            "id": model if "/" in model else f"{native}/{model}",
                            "provider": normalize_provider(model.split("/", 1)[0] if "/" in model else native, harness),
                        }
                        for model in dict.fromkeys(MODEL_LINE.findall(stdout))
                    ]
                    items = [entry for entry in items if entry.get("provider") == provider]
            if items:
                merged.extend(items)
                break
    return merged


def discover_models(root: Path, harness: str, *, providers_hint: list[str] | None = None, diagnostics: dict | None = None) -> tuple[list[dict[str, Any]], str | None]:
    injected = os.environ.get(f"AGENT_KIT_{harness.upper()}_MODELS")
    if injected is not None:
        entries: list[dict[str, Any]] = []
        for value in (item.strip() for item in injected.split(",") if item.strip()):
            native = value.split("/", 1)[0] if "/" in value else harness
            entries.append({"id": value, "provider": normalize_provider(native, harness)})
        return entries, "environment"
    executable = EXECUTABLES[harness]
    found: list[dict[str, Any]] = []
    v2 = harness == "opencode" and opencode_compat.installed_major(root) == 2
    verbose = None if v2 else discovery_verbose_command(harness)
    details = diagnostics if diagnostics is not None else {}
    terminal_failures = {"timeout", "auth-required", "configuration-error", "launch-failed", "harness-missing"}
    if harness == "opencode" and os.environ.get("AGENT_KIT_OPENCODE_DISCOVERY_PURE") == "1":
        # Use the small provider-specific query verified by the operator,
        # rather than enumerate every provider with verbose metadata.
        commands = [["opencode", "models", NATIVE_PROVIDER_IDS.get(provider, (provider,))[0]] for provider in providers_hint] if providers_hint else [["opencode", "models"]]
        for command in commands:
            code, output = run_discovery(command, executable, root, timeout=30, diagnostics=details)
            if code != 0:
                return [], None
            for model in dict.fromkeys(MODEL_LINE.findall(output)):
                provider = normalize_provider(model.split("/", 1)[0], harness)
                if not providers_hint or provider in providers_hint:
                    found.append({"id": model, "provider": provider})
        return found, "harness" if found else None
    if verbose is not None:
        returncode, stdout = run_discovery(verbose, executable, root, timeout=30, diagnostics=details)
        if details.get("failure") in terminal_failures:
            return [], None
        if returncode == 0 and stdout.strip():
            found = parse_verbose_models(stdout, harness)
    if not found:
        command = ["opencode", "models", "--standalone"] if v2 else discovery_command(harness)
        returncode, stdout = run_discovery(command, executable, root, timeout=30, diagnostics=details)
        if details.get("failure") in terminal_failures:
            return [], None
        if returncode is not None and returncode == 0:
            models = list(dict.fromkeys(MODEL_LINE.findall(stdout)))
            found = [
                {"id": model, "provider": normalize_provider(model.split("/", 1)[0] if "/" in model else harness, harness)}
                for model in models
            ]
    if not found and providers_hint and not v2:
        found = probe_native_providers(root, harness, providers_hint)
    if not found:
        return [], None
    return found, "harness"


def provider_discovery_status(root: Path, harness: str, provider: str) -> dict[str, Any]:
    """Secret-free availability probe for one harness+provider pair.

    States: available | no-models | provider-unavailable | harness-missing.
    Authentication stays with the harness (e.g. `opencode auth login`);
    this only classifies outcomes, never reads or persists credentials.
    """
    if shutil.which(EXECUTABLES[harness]) is None:
        return {"harness": harness, "provider": provider, "state": "harness-missing", "models": []}
    injected = os.environ.get(f"AGENT_KIT_{harness.upper()}_MODELS")
    if injected is not None:
        models = [value.strip() for value in injected.split(",") if value.strip()]
        wanted = {
            model for model in models
            if normalize_provider(model.split("/", 1)[0] if "/" in model else harness, harness) == provider
        }
        state = "available" if wanted else "no-models"
        return {"harness": harness, "provider": provider, "state": state, "models": sorted(wanted)}
    native_ids = NATIVE_PROVIDER_IDS.get(provider, (provider,))
    probed = False
    found: set[str] = set()
    if harness == "opencode" and opencode_compat.installed_major(root) == 2:
        diagnostics: dict = {}
        code, output = run_discovery(["opencode", "models", "--standalone"], EXECUTABLES[harness], root, timeout=30, diagnostics=diagnostics)
        found = {
            model for model in MODEL_LINE.findall(output)
            if normalize_provider(model.split("/", 1)[0], harness) == provider
        } if code == 0 else set()
        return {"harness": harness, "provider": provider,
                "state": "available" if found else "no-models" if code == 0 else "provider-unavailable",
                "models": sorted(found), **diagnostics}
    if harness == "opencode":
        first_failure: dict = {}
        for native in native_ids:
            diagnostics = {}
            returncode, stdout = run_discovery(["opencode", "models", native], EXECUTABLES[harness], root, timeout=30, diagnostics=diagnostics)
            if returncode is None or returncode != 0:
                if not first_failure:
                    first_failure = diagnostics
                if diagnostics.get("failure") in {"timeout", "auth-required", "configuration-error", "launch-failed"}:
                    break
                continue
            probed = True
            for model in dict.fromkeys(MODEL_LINE.findall(stdout)):
                full = model if "/" in model else f"{native}/{model}"
                if normalize_provider(full.split("/", 1)[0], harness) == provider:
                    found.add(full)
        if found:
            return {"harness": harness, "provider": provider, "state": "available", "models": sorted(found)}
        if probed:
            return {"harness": harness, "provider": provider, "state": "no-models", "models": []}
        return {"harness": harness, "provider": provider, "state": "provider-unavailable", "models": [], **first_failure}
    models, source = discover_models(root, harness)
    wanted = {entry["id"] for entry in models if entry.get("provider") == provider}
    if wanted:
        return {"harness": harness, "provider": provider, "state": "available", "models": sorted(wanted)}
    return {"harness": harness, "provider": provider, "state": "no-models" if source else "provider-unavailable", "models": []}


def build_catalog(root: Path, harnesses: list[str], *, discover: bool = True, providers_hint: list[str] | None = None, discovery_root: Path | None = None) -> dict[str, Any]:
    catalog_harnesses: dict[str, Any] = {}
    for harness in harnesses:
        configured = configured_models(root, harness)
        by_key = {(entry["provider"], entry["id"]): entry for entry in configured}
        discovery_diagnostics: dict = {}
        discovered, discovery_source = discover_models(discovery_root or root, harness, providers_hint=providers_hint, diagnostics=discovery_diagnostics) if discover else ([], None)
        discovered_by_key: dict[tuple[str, str], dict[str, Any]] = {}
        for item in discovered:
            model = item["id"] if isinstance(item, dict) else str(item)
            provider = item.get("provider", harness) if isinstance(item, dict) else harness
            provider = normalize_provider(provider, harness)
            discovered_by_key[(provider, model)] = item if isinstance(item, dict) else {"id": model, "provider": provider}
        # Discovery confirms only the providers it actually observed. A failed,
        # empty, or differently filtered probe must not disable unrelated
        # configured providers.
        if discovered_by_key and discovery_source:
            probed_providers = {provider for provider, _model in discovered_by_key}
            if providers_hint:
                probed_providers &= {normalize_provider(value, harness) for value in providers_hint}
            for key, entry in by_key.items():
                if key in discovered_by_key:
                    available = discovered_by_key[key].get("available", True)
                    if isinstance(available, bool):
                        entry["available"] = available
                elif key[0] in probed_providers:
                    entry["available"] = False
        for (provider, model), item in discovered_by_key.items():
            if (provider, model) in by_key:
                continue
            by_key[(provider, model)] = {
                "id": model,
                "provider": provider,
                "classes": item.get("classes", [classify_model(model)]),
                "capabilities": item.get("capabilities", ["coding"]),
                "contextWindow": item.get("contextWindow"),
                "reasoningEfforts": item.get("reasoningEfforts", []),
                "source": discovery_source or "harness",
                "available": item.get("available", True),
                "price": None,
                "costUnknown": True,
                **descriptor_fields(
                    classes=item.get("classes", [classify_model(model)]),
                    capabilities=item.get("capabilities", ["coding"]),
                    source=discovery_source or "harness",
                ),
            }
        models = sorted(by_key.values(), key=lambda item: (item["provider"], item["id"]))
        catalog_harnesses[harness] = {
            **({"discoveryFailure": discovery_diagnostics} if discovery_diagnostics.get("failure") and not discovered else {}),
            "executable": EXECUTABLES[harness],
            "discovery": discovery_source or ("configured" if configured else "unavailable"),
            "capabilities": HARNESS_CAPABILITIES[harness],
            "models": models,
        }
    content = {"schemaVersion": 1, "generatedAt": now(), "harnesses": catalog_harnesses}
    content["fingerprint"] = fingerprint(catalog_harnesses)
    return content


def validate_catalog(value: Any, harnesses: list[str] | None = None) -> list[str]:
    if not isinstance(value, dict) or value.get("schemaVersion") != 1:
        return ["model catalog schemaVersion must be 1"]
    errors: list[str] = []
    catalog_harnesses = value.get("harnesses")
    if not isinstance(catalog_harnesses, dict):
        return ["model catalog harnesses must be object"]
    if value.get("fingerprint") != fingerprint(catalog_harnesses):
        errors.append("model catalog fingerprint mismatch")
    for harness in harnesses or list(catalog_harnesses):
        if harness not in HARNESS_CAPABILITIES:
            errors.append(f"model catalog has unsupported harness {harness}")
            continue
        entry = catalog_harnesses.get(harness)
        if not isinstance(entry, dict):
            errors.append(f"model catalog missing harness {harness}")
            continue
        models = entry.get("models")
        capabilities = entry.get("capabilities")
        if not isinstance(capabilities, dict) or not all(isinstance(capabilities.get(key), bool) for key in HARNESS_CAPABILITIES[harness]):
            errors.append(f"model catalog has invalid harness capabilities for {harness}")
        if not isinstance(models, list) or not models:
            errors.append(f"model catalog has no configured models for {harness}")
            continue
        for model in models:
            if not isinstance(model, dict) or not isinstance(model.get("id"), str) or not isinstance(model.get("provider"), str):
                errors.append(f"model catalog has invalid model for {harness}")
                continue
            if harness == "opencode" and "/" in model["id"] and normalize_provider(model["id"].split("/", 1)[0], harness) != model["provider"]:
                errors.append(f"model catalog provider disagrees with native endpoint: {model['id']}")
            if not isinstance(model.get("classes"), list) or not isinstance(model.get("capabilities"), list):
                errors.append(f"model catalog lacks capabilities/classes for {harness}:{model.get('id')}")
            if not isinstance(model.get("available"), bool) or not isinstance(model.get("costUnknown"), bool):
                errors.append(f"model catalog lacks availability/cost status for {harness}:{model.get('id')}")
    return errors


def write_catalog(root: Path, value: dict[str, Any]) -> Path:
    path = root / LOCK_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return path


def load_catalog(root: Path) -> dict[str, Any]:
    path = root / LOCK_PATH
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"invalid model catalog lock: {error}") from error
    errors = validate_catalog(value)
    if errors:
        raise ValueError("; ".join(errors))
    return value


def refresh(root: Path, harnesses: list[str], *, discover: bool = True, merge: bool = False, providers_hint: list[str] | None = None) -> dict[str, Any]:
    value = build_catalog(root, harnesses, discover=discover, providers_hint=providers_hint)
    if merge and (root / LOCK_PATH).is_file():
        try:
            current = load_catalog(root)
        except ValueError:
            current = None
        if current is not None:
            combined = dict(current.get("harnesses", {}))
            combined.update(value["harnesses"])
            value["harnesses"] = combined
            value["fingerprint"] = fingerprint(combined)
            value["generatedAt"] = now()
    errors = validate_catalog(value, harnesses)
    if errors:
        raise ValueError("; ".join(errors))
    write_catalog(root, value)
    return value


def main() -> None:
    parser = argparse.ArgumentParser(prog="catalog.py")
    sub = parser.add_subparsers(dest="command", required=True)
    refresh_parser = sub.add_parser("refresh")
    refresh_parser.add_argument("--harness", action="append", choices=tuple(HARNESS_ROOTS))
    refresh_parser.add_argument("--configured-only", action="store_true")
    show_parser = sub.add_parser("show")
    show_parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    root = consumer_root()
    if args.command == "refresh":
        value = refresh(root, args.harness or list(HARNESS_ROOTS), discover=not args.configured_only, merge=bool(args.harness))
    else:
        value = load_catalog(root)
    print(json.dumps(value, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
