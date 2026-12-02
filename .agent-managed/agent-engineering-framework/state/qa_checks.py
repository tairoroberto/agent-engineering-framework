"""Restricted, non-mutating QA checks. Python stdlib only."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess


def scoped_paths(root: Path, paths: list[str]) -> list[str]:
    if not paths:
        raise ValueError("at least one explicit relative path is required")
    result = []
    for raw in paths:
        path = Path(raw)
        if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] == ".git":
            raise ValueError(f"invalid scoped path: {raw}")
        resolved = (root / path).resolve()
        if not resolved.is_relative_to(root) or ".git" in resolved.relative_to(root).parts:
            raise ValueError(f"path escapes QA boundary: {raw}")
        result.append(path.as_posix())
    return result


def check(root: Path, kind: str, paths: list[str]) -> dict:
    root = root.resolve()
    paths = scoped_paths(root, paths)
    if kind == "json":
        for path in paths:
            json.loads((root / path).read_text(encoding="utf-8"))
        return {"result": "PASS", "kind": kind, "paths": paths}
    if kind != "diff":
        raise ValueError("unsupported QA check")
    command = ["git", "--no-pager", "--literal-pathspecs", "diff", "--no-ext-diff", "--no-textconv", "--", *paths]
    result = subprocess.run(command, cwd=root, text=True, capture_output=True, check=True)
    limit = 24000
    return {"result": "PASS", "kind": kind, "paths": paths,
            "diff": result.stdout[:limit], "truncated": len(result.stdout) > limit}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("diff", "json"))
    parser.add_argument("paths", nargs="+")
    args = parser.parse_args()
    try:
        result = check(Path.cwd(), args.kind, args.paths)
    except json.JSONDecodeError as exc:
        print(json.dumps({"result": "FAIL", "kind": args.kind, "error": str(exc)}))
        return 1
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({"result": "BLOCKED", "error": str(exc)}))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
