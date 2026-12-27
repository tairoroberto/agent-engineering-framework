"""Explicit, local Engineer snapshots shared by worktrees of one repository."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

if __package__:
    from .acceptance import suite_hash
else:
    from acceptance import suite_hash


RECEIPTS = (("evidence", "digest"), ("redOrMutation", "redDigest"), ("mutation", "mutationDigest"))


def git(*args):
    return subprocess.check_output(["git", *args])


def store(feature):
    common = Path(os.fsdecode(git("rev-parse", "--git-common-dir").rstrip())).resolve()
    root = common / "agent-kit-checkpoints" / feature
    if root.resolve() != root:
        raise ValueError("unsafe checkpoint directory")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root


def local_inputs():
    """Consumer configuration is recreated by sync, never copied as delivery code."""
    names = git("ls-files", "-z", "--modified", "--others", "--exclude-standard")
    inputs = {}
    for name in sorted(set(names.split(b"\0")) - {b""}):
        file = Path(os.fsdecode(name))
        if file.parts[0] == ".agent-managed":
            continue
        if (str(file) not in ("AGENTS.md", ".agent-framework.toml", ".ai-memory.toml")
                and file.parts[0] not in (".opencode", ".codex", ".agents")):
            raise ValueError("stage all delivery files in an isolated worktree first")
        if not file.is_file() or file.is_symlink():
            raise ValueError("invalid consumer configuration")
        inputs[str(file)] = hashlib.sha256(file.read_bytes()).hexdigest()
    return inputs


def save(feature, state, source, fingerprint):
    if state.get("version") != 3:
        raise ValueError("need a v3 delivery")
    if git("ls-files", "-u"):
        raise ValueError("stage all tracked changes in an isolated worktree first")
    for name in git("diff", "--cached", "--name-only", "--no-renames", "-z", "HEAD").split(b"\0"):
        if name and (Path(os.fsdecode(name)).name.startswith(".env") or name.startswith(b".agent-managed/")):
            raise ValueError("exclude credentials and managed state from the index")
    local = local_inputs()
    root = store(feature)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp)
        head = git("rev-parse", "HEAD").decode().strip()
        branch = git("branch", "--show-current").decode().strip()
        patch = git("diff", "--cached", "--binary", "--no-ext-diff", "--no-textconv", "HEAD", "--")
        (folder / "index.patch").write_bytes(patch)
        manifest = dict(head=head, branch=branch, source=source, feature=feature, ledger=state, local=local)
        design = next((e for e in reversed(state["events"]) if e["stage"] == "design"), None)
        for event in state["events"]:
            for key, digest in RECEIPTS:
                if digest not in event:
                    continue
                file = Path(event[key])
                if file.is_symlink() or not file.is_file():
                    raise ValueError("missing or unsafe receipt")
                data = file.read_bytes()
                if hashlib.sha256(data).hexdigest() != event[digest]:
                    raise ValueError("stale receipt")
                (folder / event[digest]).write_bytes(data)
            if event["stage"] in ("design", "qa"):
                event["suitePath"] = str(Path(event["suitePath"]).absolute())
            if event is design:
                suite = Path(event["suitePath"])
                if suite.resolve() in folder.parents or suite_hash(suite) != event["suite"]:
                    raise ValueError("invalid frozen suite")
                shutil.copytree(suite, folder / "suite", symlinks=True)
                if suite_hash(folder / "suite") != event["suite"]:
                    raise ValueError("suite changed during checkpoint")
        (folder / "manifest.json").write_text(json.dumps(manifest))
        if fingerprint() != source:
            raise ValueError("source changed during checkpoint")
        key = suite_hash(folder)
        target = root / key
        if target.exists():
            if suite_hash(target) != key:
                raise ValueError("damaged checkpoint")
        else:
            folder.rename(target)
        return dict(checkpoint=key, head=head, branch=branch, source=source, path=str(target))


def recover(feature, args, path, fingerprint):
    if len(args) != 1 or not re.fullmatch("[a-f0-9]{64}", args[0]):
        raise ValueError("expected checkpoint digest")
    folder = store(feature) / args[0]
    if suite_hash(folder) != args[0]:
        raise ValueError("damaged checkpoint")
    manifest = json.loads((folder / "manifest.json").read_text())
    if manifest["feature"] != feature or git("rev-parse", "HEAD").decode().strip() != manifest["head"]:
        raise ValueError("wrong feature or base")
    if path.exists() or path.is_symlink() or git("diff", "--cached", "--name-only", "HEAD") or git("ls-files", "-u"):
        raise ValueError("use a fresh worktree and delivery")
    if local_inputs() != manifest["local"]:
        raise ValueError("recreate matching consumer configuration first")
    state = manifest["ledger"]
    for event in state["events"]:
        for key, digest in RECEIPTS:
            if digest in event:
                event[key] = str(folder / event[digest])
        if event["stage"] in ("design", "qa") and (folder / "suite").is_dir():
            old = str(Path(event["suitePath"]).resolve())
            event["suitePath"] = str(folder / "suite")
            command = state["gates"]["independent"]
            state["gates"]["independent"] = [event["suitePath"] if arg == old else arg for arg in command]
    state.update(checks={}, gateResults={}, recoveredFrom=args[0],
                 revalidateFrom=len(state["events"]))
    patch = folder / "index.patch"
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w") as stream:
        json.dump(state, stream)
        stream.flush()
        if patch.stat().st_size:
            git("apply", "--index", "--check", str(patch))
            git("apply", "--index", str(patch))
        if fingerprint() != manifest["source"]:
            raise ValueError("restored source differs, inspect staged patch before retrying")
        os.link(stream.name, path)
