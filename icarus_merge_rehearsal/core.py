"""Hermetic, deterministic Git merge-tree rehearsal without checkout or code execution.

This performs no remote fetches, ref updates, checkout, CI trigger, or runtime
operations. A disposable bare object store reads the original repository's
objects as alternates and stores synthetic merges only in temporary storage.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
from typing import Any

SCHEMA = "icarus-merge-rehearsal-v1"
RECEIPT_SCHEMA = "icarus-merge-rehearsal-receipt-v1"
MAX_GATE_BYTES = 1024 * 1024
MAX_DIAGNOSTIC_CHARS = 1600
SHA_PATTERN = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
LABEL_PATTERN = re.compile(r"[a-z][a-z0-9_-]{0,39}\Z")


class ManifestError(ValueError):
    """The manifest or pinned Git input cannot be qualified safely."""


def _fields(value: Any, expected: set[str], required: set[str], kind: str) -> dict[str, Any]:
    if not isinstance(value, dict) or any(not isinstance(k, str) for k in value):
        raise ManifestError(f"{kind} must be a JSON object")
    extra = set(value) - expected
    missing = required - set(value)
    if extra or missing:
        raise ManifestError(f"{kind}: unknown fields={sorted(extra)}, missing={sorted(missing)}")
    return value


def _sha(value: Any, kind: str) -> str:
    if not isinstance(value, str) or not SHA_PATTERN.fullmatch(value):
        raise ManifestError(f"{kind} must be a full lowercase 40- or 64-digit commit id")
    return value


def _path(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > 500:
        raise ManifestError("gate path must be a bounded relative POSIX path")
    if "\\" in value or any(ord(c) < 32 or ord(c) == 127 for c in value) or ":" in value:
        raise ManifestError("gate path cannot contain backslash, NUL or colon")
    parts = value.split("/")
    if value.startswith("/") or any(part in ("", ".", "..") for part in parts):
        raise ManifestError("gate path must not be absolute or contain traversal")
    if any(part == ".git" for part in parts):
        raise ManifestError(".git paths are forbidden")
    if str(PurePosixPath(value)) != value:
        raise ManifestError("gate path must be normalized")
    return value


def load_manifest(source: Path | str | dict[str, Any]) -> dict[str, Any]:
    """Validate a strict, bounded JSON contract; never run embedded instructions."""
    if isinstance(source, (str, Path)):
        try:
            path = Path(source)
            if path.stat().st_size > 65536:
                raise ManifestError("manifest exceeds 64 KiB")
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            if isinstance(exc, ManifestError):
                raise
            raise ManifestError(f"unable to read manifest: {exc}") from exc
    else:
        raw = source
    data = _fields(raw, {"schema_version", "base", "candidates", "gates"},
                   {"schema_version", "base", "candidates", "gates"}, "manifest")
    if data["schema_version"] != SCHEMA:
        raise ManifestError("unsupported manifest schema_version")
    base = _sha(data["base"], "base")
    candidates = data["candidates"]
    if not isinstance(candidates, list) or not 1 <= len(candidates) <= 8:
        raise ManifestError("candidates must contain 1-8 exact-head commits")
    clean_candidates: list[dict[str, str]] = []
    labels: set[str] = set()
    commits: set[str] = {base}
    for candidate in candidates:
        item = _fields(candidate, {"label", "commit"}, {"label", "commit"}, "candidate")
        label = item["label"]
        if not isinstance(label, str) or not LABEL_PATTERN.fullmatch(label) or label in labels:
            raise ManifestError("candidate labels must be unique short lowercase tokens")
        sha = _sha(item["commit"], "candidate commit")
        if sha in commits:
            raise ManifestError("duplicate base/candidate commit")
        labels.add(label)
        commits.add(sha)
        clean_candidates.append({"label": label, "commit": sha})
    gates = data["gates"]
    if not isinstance(gates, list) or len(gates) > 80:
        raise ManifestError("gates must be a list of at most 80 structural checks")
    clean_gates = []
    for gate in gates:
        entry = _fields(gate, {"kind", "path", "text"}, {"kind", "path"}, "gate")
        kind = entry["kind"]
        if kind not in ("exists", "absent", "contains", "not_contains", "python_ast"):
            raise ManifestError(f"unsupported gate kind {kind!r}")
        item: dict[str, str] = {"kind": kind, "path": _path(entry["path"])}
        if kind in ("contains", "not_contains"):
            text = entry.get("text")
            if not isinstance(text, str) or not text or len(text) > 4096:
                raise ManifestError("text gate requires nonempty <=4096-char literal")
            item["text"] = text
        elif "text" in entry:
            raise ManifestError("text is only valid for text gates")
        clean_gates.append(item)
    return {"schema_version": SCHEMA, "base": base, "candidates": clean_candidates, "gates": clean_gates}


def _run(args: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[bytes]:
    safe_env = os.environ.copy()
    # Git environment overrides -C/--git-dir and may carry caller-specific
    # config or replacement object maps. Neutralize it before explicit pins.
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
                "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_CONFIG_PARAMETERS",
                "GIT_CONFIG_SYSTEM", "GIT_CONFIG_GLOBAL", "GIT_TEMPLATE_DIR",
                "GIT_CEILING_DIRECTORIES", "GIT_COMMON_DIR"):
        safe_env.pop(key, None)
    safe_env.update({
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_NO_REPLACE_OBJECTS": "1", "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C", "GIT_LFS_SKIP_SMUDGE": "1",
        "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "core.hooksPath",
        "GIT_CONFIG_VALUE_0": os.devnull,
        "GIT_CONFIG_KEY_1": "commit.gpgsign", "GIT_CONFIG_VALUE_1": "false",
    })
    if env:
        safe_env.update(env)
    try:
        return subprocess.run(["git", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=safe_env, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ManifestError(f"Git offline object operation failed: {type(exc).__name__}") from exc


def _checked(args: list[str], env: dict[str, str] | None = None) -> bytes:
    proc = _run(args, env=env)
    if proc.returncode:
        reason = proc.stderr.decode("utf-8", "replace").strip()[:400]
        raise ManifestError(f"offline git operation failed ({proc.returncode}): {reason}")
    return proc.stdout


def _blob(gitdir: str, env: dict[str, str], tree: str, path: str) -> tuple[str | None, str]:
    listing = _checked(["--git-dir", gitdir, "ls-tree", tree, "--", path], env).decode("utf-8", "replace")
    lines = listing.splitlines()
    matching = [line for line in lines if line.partition("\t")[2] == path]
    if len(matching) != 1:
        return None, "missing regular file"
    mode_kind = matching[0].split("\t", 1)[0].split(" ", 2)
    if len(mode_kind) < 3 or mode_kind[0] not in ("100644", "100755") or mode_kind[1] != "blob":
        return None, "file is not a regular Git blob (symlink or submodule denied)"
    size = int(_checked(["--git-dir", gitdir, "cat-file", "-s", f"{tree}:{path}"], env))
    if size > MAX_GATE_BYTES:
        return None, f"file size exceeds {MAX_GATE_BYTES} bytes"
    raw = _checked(["--git-dir", gitdir, "cat-file", "blob", f"{tree}:{path}"], env)
    try:
        return raw.decode("utf-8"), ""
    except UnicodeDecodeError:
        return None, "file is not UTF-8 encoded"


def _gate(gitdir: str, env: dict[str, str], tree: str, rule: dict[str, str]) -> dict[str, str]:
    kind, path = rule["kind"], rule["path"]
    data, reason = _blob(gitdir, env, tree, path)
    if kind == "absent":
        passed = reason == "missing regular file"
        detail = "file absent" if passed else "path exists or cannot be verified absent"
    elif kind == "exists":
        passed = data is not None
        detail = "regular UTF-8 file exists" if passed else reason
    elif data is None:
        passed, detail = False, reason
    elif kind == "contains":
        passed = rule["text"] in data
        detail = "literal observed" if passed else "required literal absent"
    elif kind == "not_contains":
        passed = rule["text"] not in data
        detail = "forbidden literal absent" if passed else "forbidden literal present"
    else:
        try:
            ast.parse(data, filename=path)
            passed, detail = True, "Python syntax parsed without execution"
        except SyntaxError:
            passed, detail = False, "Python syntax rejected"
    record = {"kind": kind, "path": path, "result": "PASS" if passed else "FAIL", "detail": detail}
    if "text" in rule:
        record["text"] = rule["text"]
    return record


def _receipt(payload: dict[str, Any]) -> dict[str, Any]:
    content = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return {**payload, "receipt_sha256": hashlib.sha256(content).hexdigest()}


def run_rehearsal(repo: Path | str, manifest: Path | str | dict[str, Any]) -> dict[str, Any]:
    """Model pinned merges and structural gates. Original repo is read-only."""
    plan = load_manifest(manifest)
    source = Path(repo).expanduser().resolve()
    if not source.is_dir():
        raise ManifestError("repository path must be an existing local directory")
    source_gitdir = _checked(["-C", str(source), "rev-parse", "--absolute-git-dir"]).decode("utf-8").strip()
    object_dir = Path(source_gitdir).resolve() / "objects"
    if not object_dir.is_dir():
        raise ManifestError("local repository Git object directory missing")
    object_format = _checked(["-C", str(source), "rev-parse", "--show-object-format=storage"]).decode("ascii").strip()
    if object_format not in ("sha1", "sha256"):
        raise ManifestError("unsupported Git object format")
    expected_len = 40 if object_format == "sha1" else 64
    pins = [plan["base"], *(x["commit"] for x in plan["candidates"])]
    if any(len(pin) != expected_len for pin in pins):
        raise ManifestError("pinned object id length mismatches repository object format")
    with tempfile.TemporaryDirectory(prefix="icarus-merge-rehearsal-") as temporary:
        scratch = Path(temporary) / "objects.git"
        _checked(["init", "-q", "--bare", f"--object-format={object_format}", str(scratch)])
        env = {"GIT_ALTERNATE_OBJECT_DIRECTORIES": str(object_dir),
               "GIT_AUTHOR_NAME": "ICARUS Offline Rehearsal", "GIT_AUTHOR_EMAIL": "offline@invalid",
               "GIT_COMMITTER_NAME": "ICARUS Offline Rehearsal", "GIT_COMMITTER_EMAIL": "offline@invalid",
               "GIT_AUTHOR_DATE": "2000-01-01T00:00:00 +0000", "GIT_COMMITTER_DATE": "2000-01-01T00:00:00 +0000"}
        g = ["--git-dir", str(scratch)]
        for pin in pins:
            check = _run([*g, "cat-file", "-t", pin], env=env)
            if check.returncode or check.stdout.strip() != b"commit":
                raise ManifestError(f"pin is absent or not a commit: {pin}")
        # Compare each pinned head against its own common ancestor with base.
        # Filename overlap is a *risk*, not proof of an actual content conflict.
        candidate_changes: list[dict[str, Any]] = []
        owners: dict[str, list[str]] = {}
        for candidate in plan["candidates"]:
            ancestor = _checked([*g, "merge-base", plan["base"], candidate["commit"]], env=env).decode("ascii").strip()
            paths = _checked([*g, "diff", "--name-only", "-z", ancestor, candidate["commit"]], env=env)
            changed = sorted(x.decode("utf-8", "replace") for x in paths.split(b"\x00") if x)
            if len(changed) > 3000:
                raise ManifestError("candidate diff exceeds 3000 paths; narrow the rehearsal")
            candidate_changes.append({"label": candidate["label"], "commit": candidate["commit"],
                                      "merge_base": ancestor, "changed_paths": changed})
            for filename in changed:
                owners.setdefault(filename, []).append(candidate["label"])
        overlap_risks = [{"path": path, "labels": labels} for path, labels in sorted(owners.items())
                         if len(labels) > 1]
        current = plan["base"]
        steps: list[dict[str, Any]] = []
        for index, candidate in enumerate(plan["candidates"], start=1):
            merged = _run([*g, "merge-tree", "--write-tree", "--name-only", "--messages",
                           current, candidate["commit"]], env=env)
            output = merged.stdout.decode("utf-8", "replace")
            lines = output.splitlines()
            step: dict[str, Any] = {"label": candidate["label"], "commit": candidate["commit"]}
            if merged.returncode == 1:
                step["status"] = "CONFLICT"
                step["diagnostics"] = "\n".join(lines[1:])[:MAX_DIAGNOSTIC_CHARS]
                steps.append(step)
                return _receipt({"schema_version": RECEIPT_SCHEMA, "inputs": plan,
                                 "object_format": object_format, "admission": "CONFLICT",
                                 "combined_tree": None, "steps": steps, "gates": [],
                                 "candidate_changes": candidate_changes, "overlap_risks": overlap_risks})
            if merged.returncode or not lines or not re.fullmatch(r"[0-9a-f]+", lines[0]) or len(lines[0]) != expected_len:
                raise ManifestError("Git merge-tree failed or emitted invalid tree object")
            tree = lines[0]
            commit = _checked([*g, "commit-tree", tree, "-p", current, "-p", candidate["commit"],
                               "-m", f"ICARUS offline rehearsal step {index}"], env=env)
            # commit-tree requires a message from stdin; provide deterministic one via -m.
            current = commit.decode("ascii").strip()
            step.update({"status": "MERGED", "tree": tree})
            steps.append(step)
        final_tree = _checked([*g, "rev-parse", f"{current}^{{tree}}"], env=env).decode("ascii").strip()
        gates = [_gate(str(scratch), env, final_tree, rule) for rule in plan["gates"]]
        admission = "PASS" if all(gate["result"] == "PASS" for gate in gates) else "GATE_FAILURE"
        return _receipt({"schema_version": RECEIPT_SCHEMA, "inputs": plan,
                         "object_format": object_format, "admission": admission,
                         "combined_tree": final_tree, "steps": steps, "gates": gates,
                         "candidate_changes": candidate_changes, "overlap_risks": overlap_risks})
