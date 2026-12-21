"""Bounded planning and verification for Engineer deliveries."""
import hashlib
from pathlib import Path
import re
import subprocess


def impact(symbols):
    if not isinstance(symbols, list) or not 1 <= len(symbols) <= 32 or not all(
            isinstance(s, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{1,99}", s) for s in symbols):
        raise ValueError("provide 1-32 source symbols")
    # Only emit file names, never lines or values from project configuration.
    run = subprocess.run(["git", "grep", "-Ilz", "-wE", "|".join(sorted(set(symbols))),
                          "--", "*.php", "*.dart", "*.py", "*.ts", "*.js", "*.kt", "*.go",
                          "*.swift", "*.java", "*.rs", "*.cs", "*.tsx"], capture_output=True)
    if run.returncode not in (0, 1):
        raise ValueError("impact scan failed")
    matches = set(run.stdout.decode().strip("\0").split("\0")) - {""}
    files = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    architecture = {p for p in files if re.search(r"(?i)(arch(itecture)?test|test_architecture|architecture_test)\.", p)}
    tests = {p for p in matches if re.search(r"(?i)(^|/)tests?/|test\.", p)}
    groups = {"architecture": architecture, "tests": tests - architecture, "consumers": matches - tests - architecture}
    return {key: {"count": len(paths), "paths": sorted(paths)[:30]} for key, paths in groups.items()}


def prepare(data, rank):
    matrix = data["matrix"]
    required = {"change"}
    if rank:
        required.update(("negative", "regression", "invariant"))
    if rank >= 2:
        required.update(("contract", "concurrency", "rollback"))
    if not isinstance(matrix, dict) or not required <= matrix.keys():
        raise ValueError(f"missing acceptance dimensions: {sorted(required)}")
    cases = {}
    for name, row in matrix.items():
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                                                for k in ("expected", "test")):
            raise ValueError(f"missing behavior or test: {name}")
        cases[name] = row["test"].strip()
    if len(set(cases.values())) != len(cases):
        raise ValueError("use distinguishable case names")
    gates = data.get("gates", {})
    if (not isinstance(gates, dict) or (rank >= 2 and not gates)
            or any(not re.fullmatch(r"[a-z][a-z0-9_-]*", key) or not isinstance(command, list)
                   or not command or not all(isinstance(arg, str) and arg for arg in command)
                   for key, command in gates.items())):
        raise ValueError("declare required gate names and exact argument arrays")
    return dict(matrix=matrix, cases=cases, impact=impact(data["symbols"]) if rank or data.get("symbols") else {},
                gates=gates, checks={}, version=2)


def suite_hash(path):
    folder = Path(path)
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError("missing frozen suite")
    digest = hashlib.sha256()
    count = 0
    for file in sorted(folder.rglob("*")):
        if file.is_symlink():
            raise ValueError("unexpected link in suite")
        if file.is_file():
            count += 1
            digest.update(file.relative_to(folder).as_posix().encode() + b"\0" + hashlib.sha256(file.read_bytes()).digest())
    if not count:
        raise ValueError("empty suite")
    return digest.hexdigest()


def verify_cases(cases, output):
    lines = re.sub(r"\x1b\[[0-9;]*m", "", output).splitlines()
    hits = set()
    for name in cases.values():
        matches = [i for i, line in enumerate(lines)
                   if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", line)
                   and re.search(r"^\s*(?:[✓✔]|PASS\s)|\b(?:PASSED|ok)\s*(?:\[.*\])?\s*$", line)
                   and not re.search(r"\b(?:skipped|pending|incomplete|failed)\b", line, re.I)]
        if not matches or hits.intersection(matches):
            raise ValueError(f"missing PASS for case in verbose test output: {name}")
        hits.update(matches)
    if re.search(r"Ran 0 tests|No tests (found|executed)|(?<!\d)0 passed\b", output):
        raise ValueError("empty suite")


def digest_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def next_step(pending, stop):
    if stop:
        return "stop"
    if pending:
        return pending[0]
    return "ready"


def summary(state):
    events = state["events"]
    by_role = {role: sum(e["tokens"] for e in events if e["role"] == role)
               for role in state["models"]}
    findings = [e.get("finding") for e in events if e.get("finding")]
    return dict(repeatedReads=sum(e.get("repeatedReads", 0) for e in events),
                byRole=by_role, findings=findings[-3:], attempts=len({e["source"] for e in events
                if e["stage"] == "tests"}), impact=state["impact"])


def verify_red(name, reason, output, filtered):
    text = re.sub(r"\x1b\[[0-9;]*m", "", output)
    pattern = r"(?<!\w)" + re.escape(name) + r"(?!\w)"
    # Pest prints the assertion below the case list. Associate only an
    # unambiguous single failure with its single diagnostic section.
    failed = re.findall(r"^\s*[⨯✗]\s+(.+)$", text, re.M)
    sections = re.split(r"^\s*FAILED\s+", text, flags=re.M)
    if (len(failed) == 1 and re.search(pattern, failed[0]) and len(sections) == 2
            and len(re.findall(r"^\s*Tests:", text, re.M)) == 1
            and re.search(r"^\s*Tests:\s+1 failed\b", sections[1], re.M)
            and reason in sections[1].split("Tests:", 1)[0]):
        return
    if failed and re.search(r"^\s*Tests:", text, re.M):
        raise ValueError("ambiguous Pest RED")
    for line in text.splitlines():
        if (re.search(pattern, line) and re.search(r"⨯|✗|\bFAIL(?:ED)?\b|AssertionError", line)
                and (reason in line or (filtered and reason in text and re.search(r"\b1 failed\b", text)))):
            return
    raise ValueError("unrelated RED")
