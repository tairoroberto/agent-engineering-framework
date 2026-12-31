#!/usr/bin/env python3
"""Structural framework gate; stdlib only."""
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
IGNORED_POLICY_DIRS = {"__pycache__", ".cache", ".mypy_cache", ".pytest_cache", ".ruff_cache"}
IGNORED_POLICY_SUFFIXES = {".pyc", ".pyo", ".so", ".dylib", ".dll"}
IGNORED_POLICY_FILES = {".DS_Store"}
REQUIRED = {
    "core": ["communication.md", "exploration.md", "principles.md", "orchestration.md", "delegation.md", "handoff.md", "verification.md", "memory.md", "caveman.md", "security.md"],
    "agents": ["orchestrator.md", "explorer.md", "implementer.md", "reviewer.md", "verifier.md"],
    "harness": ["codex.md", "opencode.md", "copilot.md", "claude.md"],
    "scripts": ["validate_opencode.py"],
    "profiles": ["generic.md", "flutter.md", "laravel.md", "kotlin-multiplatform.md"],
    "templates": ["agent-framework.toml", "agents-managed-block.md", "ai-memory.toml"],
    "docs": ["model-routing-and-installation.md", "guia-de-uso.md", "opencode-compatibility.md"],
    "state": ["qa_checks.py", "README.md", "schema.json", "state.py", "routing.py", "catalog.py", "activity.py", "environment.py", "validate_state.py", "opencode_compat.py", "opencode_observation.py"],
    "workflows": ["manifest.toml", "continue.md", "feature.md", "review.md"],
    "skills/ponytail": ["SKILL.md"],
    "skills/diagrams": ["SKILL.md"],
    "skills/engineering-protocol": ["SKILL.md", "references/routing-policy.json"],
    "tests": [
        "test_agent_kit.py",
        "test_opencode_compat.py",
    ],
}


def validate_generic_policy_files() -> list[str]:
    """Check textual generic policy files without touching cache/binary files."""
    errors: list[str] = []
    generic_paths: list[Path] = []
    for scope in (ROOT / "core", ROOT / "skills" / "engineering-protocol", ROOT / "state"):
        if not scope.is_dir():
            continue
        generic_paths.extend(path for path in scope.rglob("*") if path.is_file())
    for path in generic_paths:
        relative_parts = path.relative_to(ROOT).parts
        if any(part in IGNORED_POLICY_DIRS for part in relative_parts) or path.name in IGNORED_POLICY_FILES:
            continue
        if path.suffix.lower() in IGNORED_POLICY_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        lowered = text.lower()
        if "/Users/" in text:
            errors.append(f"absolute user path in generic policy: {path.name}")
        if any(token in lowered for token in ("farm management system", "rfid", "weighing")):
            errors.append(f"Farm coupling in generic policy: {path.relative_to(ROOT)}")
    return errors


def main() -> int:
    errors: list[str] = []
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip() if (ROOT / "VERSION").is_file() else ""
    if not version.startswith("1."):
        errors.append("VERSION must be 1.x")
    for folder, names in REQUIRED.items():
        for name in names:
            if not (ROOT / folder / name).is_file():
                errors.append(f"missing {folder}/{name}")
    template = ROOT / "templates/agents-managed-block.md"
    text = template.read_text(encoding="utf-8") if template.is_file() else ""
    if text.count("<!-- agent-framework:start -->") != 1 or text.count("<!-- agent-framework:end -->") != 1:
        errors.append("managed block markers invalid")
    if "<!-- ai-memory:" in text:
        errors.append("managed block must not contain ai-memory markers")
    workflows = ROOT / "workflows" / "manifest.toml"
    if workflows.is_file():
        workflow_text = workflows.read_text(encoding="utf-8")
        for name in ("continue", "feature", "review"):
            if f'name = "{name}"' not in workflow_text:
                errors.append(f"workflow manifest missing {name}")
    template_text = (ROOT / "templates/agent-framework.toml").read_text(encoding="utf-8") if (ROOT / "templates/agent-framework.toml").is_file() else ""
    if "[decision" in template_text:
        errors.append("retired Decision Plane in manifest template")
    agent_kit = ROOT / "bin/agent-kit"
    agent_kit_text = agent_kit.read_text(encoding="utf-8") if agent_kit.is_file() else ""
    if '"docs"' not in agent_kit_text or "def copy_assets" not in agent_kit_text:
        errors.append("agent-kit sync missing managed docs capability")
    errors.extend(validate_generic_policy_files())
    if errors:
        print("validate_framework: FAIL")
        print("\n".join(errors))
        return 1
    print("validate_framework: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
