"""Run the installed TLC content validators; routing remains a separate contract."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def skill_directory() -> Path:
    roots = (Path.home() / ".agents/skills", Path.home() / ".codex/skills",
             Path.home() / ".config/opencode/skills")
    return next((root / "tlc-spec-driven" for root in roots
                 if (root / "tlc-spec-driven/SKILL.md").is_file()),
                roots[0] / "tlc-spec-driven")


def validate_artifacts(feature: Path, *, tasks_only: bool = False) -> list[str]:
    errors = []
    for artifact in (("tasks",) if tasks_only else ("spec", "tasks")):
        script = skill_directory() / "scripts" / f"validate_{artifact}.py"
        if not script.is_file():
            errors.append(f"TLC_UNAVAILABLE: install tlc-spec-driven with validate_{artifact}.py")
            continue
        try:
            result = subprocess.run([sys.executable, str(script), str(feature / f"{artifact}.md")],
                                    capture_output=True, text=True, timeout=15, check=False)
        except (OSError, subprocess.SubprocessError) as error:
            errors.append(f"TLC_VALIDATION_BLOCKED: {type(error).__name__}")
            continue
        if result.returncode:
            errors.append(f"TLC_INVALID_{artifact.upper()}: {(result.stdout + result.stderr).strip()}")
    return errors
