"""Hermetic, fail-closed and content-addressed ICARUS Git composition rehearsal.

This package intentionally never imports, executes, checks out, or deploys source
from a candidate repository. It reads only pinned local Git objects in a fresh
throwaway bare clone and emits a source-structural receipt, not release authority.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any

__all__ = ["ConfigError", "validate_manifest", "rehearse"]

SCHEMA = "icarus-merge-rehearsal-v1"
RECEIPT_SCHEMA = "icarus-merge-rehearsal-receipt-v1"
_COMMIT = re.compile(r"[0-9a-f]{40}\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,63}\Z")
_PATH = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\Z")
_KINDS = frozenset({"exists", "missing", "contains", "not_contains", "python_ast", "sha256"})
_FIXED_IDENTITY = {"GIT_AUTHOR_NAME": "ICARUS Merge Rehearsal",
                   "GIT_AUTHOR_EMAIL": "rehearsal@invalid.example",
                   "GIT_COMMITTER_NAME": "ICARUS Merge Rehearsal",
                   "GIT_COMMITTER_EMAIL": "rehearsal@invalid.example",
                   "GIT_AUTHOR_DATE": "2001-01-01T00:00:00 +0000",
                   "GIT_COMMITTER_DATE": "2001-01-01T00:00:00 +0000"}


class ConfigError(ValueError):
    """Unqualified input or local Git object; no source modifications made."""


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _valid_commit(value: Any) -> bool:
    return isinstance(value, str) and _COMMIT.fullmatch(value) is not None and value != "0" * 40


def _valid_path(path: Any) -> bool:
    return (isinstance(path, str) and 1 <= len(path) <= 256
            and _PATH.fullmatch(path) is not None
            and all(component not in (".", "..", ".git") for component in path.split("/")))


def validate_manifest(value: Any, *, require_assertions: bool = False) -> dict:
    """Return a deep, validated JSON-only manifest with no executable directives."""
    required_keys = {"schema_version", "base", "candidates", "assertions"}
    allowed_keys = required_keys | {"allowed_changed_paths"}
    if not isinstance(value, dict) or not required_keys.issubset(value) or not set(value).issubset(allowed_keys):
        raise ConfigError("manifest requires schema_version, base, candidates and assertions, with optional allowed_changed_paths")
    if value["schema_version"] != SCHEMA:
        raise ConfigError("unknown manifest schema")
    if not _valid_commit(value["base"]):
        raise ConfigError("base must be an exact, lowercase, nonzero 40-character SHA-1 commit")
    candidates = value["candidates"]
    if not isinstance(candidates, list) or not 1 <= len(candidates) <= 8:
        raise ConfigError("candidate count must be in [1, 8]")
    if not all(isinstance(c, dict) and set(c) == {"id", "commit"} for c in candidates):
        raise ConfigError("candidates require id and commit only")
    if not all(isinstance(c["id"], str) and _NAME.fullmatch(c["id"]) and _valid_commit(c["commit"])
               for c in candidates):
        raise ConfigError("candidate id or commit is invalid")
    ids = [c["id"] for c in candidates]
    shas = [c["commit"] for c in candidates]
    if len(ids) != len(set(ids)) or len(shas) != len(set(shas)) or value["base"] in shas:
        raise ConfigError("duplicate candidate ids or commits, or candidate equals base")
    assertions = value["assertions"]
    if not isinstance(assertions, list) or len(assertions) > 64 or (require_assertions and not assertions):
        raise ConfigError("assertions must be a list with 1-64 items for qualified CLI runs")
    for check in assertions:
        if not isinstance(check, dict) or set(check) not in ({"kind", "path"}, {"kind", "path", "value"}):
            raise ConfigError("assertion keys must be kind/path and optional value")
        kind, path = check["kind"], check["path"]
        if kind not in _KINDS or not _valid_path(path):
            raise ConfigError("invalid assertion kind or Git path")
        has_value = "value" in check
        if has_value != (kind in {"contains", "not_contains", "sha256"}):
            raise ConfigError("assertion value presence does not match kind")
        if has_value:
            item = check["value"]
            if kind == "sha256":
                if not isinstance(item, str) or not _DIGEST.fullmatch(item):
                    raise ConfigError("sha256 assertion requires lowercase 64-character hexadecimal digest")
            elif not isinstance(item, str) or not 1 <= len(item.encode("utf-8")) <= 2048:
                raise ConfigError("literal assertion must have nonempty UTF-8 value <= 2048 bytes")
    if "allowed_changed_paths" in value:
        paths = value["allowed_changed_paths"]
        if (not isinstance(paths, list) or len(paths) > 256 or
                not all(_valid_path(path) for path in paths) or len(paths) != len(set(paths))):
            raise ConfigError("allowed_changed_paths must be a unique list of up to 256 safe paths")
    try:
        if len(_canonical(value)) > 65536:
            raise ConfigError("manifest exceeds 64 KiB")
    except (TypeError, ValueError, UnicodeError, OverflowError) as error:
        raise ConfigError("manifest contains unrepresentable JSON") from error
    # Canonical JSON round-trip prevents mutation and ensures only JSON types survive.
    return json.loads(_canonical(value))


def _git_env() -> dict[str, str]:
    """Disallow inherited Git config, replacement objects, prompts, and protocols."""
    return {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_NO_REPLACE_OBJECTS": "1", "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "file", "GIT_OPTIONAL_LOCKS": "0",
            "GIT_LFS_SKIP_SMUDGE": "1", "LC_ALL": "C",
            **_FIXED_IDENTITY}


def _git(args: list[str], *, env: dict[str, str], timeout: int = 90,
         allowed: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[bytes]:
    try:
        proc = subprocess.run(["git", *args], capture_output=True, env=env,
                              timeout=timeout, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as error:
        raise ConfigError("local Git operation is unavailable or exceeded its time limit") from error
    if proc.returncode not in allowed:
        # Never propagate stderr/stdout verbatim: conflicts may carry private paths/content.
        raise ConfigError(f"local Git operation failed (exit {proc.returncode})")
    return proc


def _object_exists(bare: Path, sha: str, env: dict[str, str]) -> bool:
    proc = _git(["--git-dir", str(bare), "cat-file", "-e", sha + "^{commit}"],
                env=env, allowed=(0, 1, 128))
    return proc.returncode == 0


def _blob_entry(bare: Path, tree: str, path: str, env: dict[str, str]) -> tuple[str, str] | None:
    proc = _git(["--git-dir", str(bare), "ls-tree", "-z", tree, "--", path], env=env)
    entries = [entry for entry in proc.stdout.split(b"\x00") if entry]
    if len(entries) != 1:
        return None
    try:
        prefix, filename = entries[0].split(b"\t", 1)
        mode, kind, sha = prefix.decode("ascii").split()
    except (ValueError, UnicodeError):
        return None
    if filename.decode("utf-8", errors="replace") != path or kind != "blob" or not _valid_commit(sha):
        return None
    return mode, sha


def _check_one(bare: Path, tree: str, item: dict,
               env: dict[str, str], max_blob_bytes: int) -> dict:
    kind, path = item["kind"], item["path"]
    entry = _blob_entry(bare, tree, path, env)
    result: dict[str, Any] = {"kind": kind, "path": path, "passed": False}
    if kind == "missing":
        result["passed"] = entry is None
        result["reason"] = "ok" if result["passed"] else "unexpected_path"
        return result
    if entry is None:
        result["reason"] = "missing_regular_file"
        return result
    mode, sha = entry
    if mode not in ("100644", "100755"):
        result["reason"] = "not_regular_file"
        return result
    if kind == "exists":
        result["passed"] = True
        result["reason"] = "ok"
        return result
    size_proc = _git(["--git-dir", str(bare), "cat-file", "-s", sha], env=env)
    try:
        size = int(size_proc.stdout)
    except ValueError as error:
        raise ConfigError("Git reported an invalid blob size") from error
    if size > max_blob_bytes:
        result["reason"] = "blob_too_large"
        return result
    payload = _git(["--git-dir", str(bare), "cat-file", "blob", sha], env=env).stdout
    if len(payload) != size:
        result["reason"] = "blob_size_mismatch"
        return result
    if kind == "sha256":
        result["passed"] = _sha(payload) == item["value"]
        result["reason"] = "ok" if result["passed"] else "sha256_mismatch"
        result["observed_sha256"] = _sha(payload)
        return result
    try:
        content = payload.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        result["reason"] = "not_utf8_text"
        return result
    if kind == "python_ast":
        try:
            ast.parse(content, filename=path)
        except SyntaxError:
            result["reason"] = "python_syntax_error"
            return result
        result["passed"] = True
        result["reason"] = "ok"
        return result
    present = item["value"] in content
    result["passed"] = present if kind == "contains" else not present
    result["reason"] = "ok" if result["passed"] else "literal_mismatch"
    return result


def rehearse(source_repo: str | Path, manifest: dict, *, max_blob_bytes: int = 1048576,
             require_assertions: bool = False) -> dict:
    """Compose pinned local commits and return a deterministic structural receipt.

    Source repository refs, Git index, worktrees, and configuration are never changed.
    Nonzero result blocks downstream integration; a PASS does NOT authorize release.
    """
    m = validate_manifest(manifest, require_assertions=require_assertions)
    if type(max_blob_bytes) is not int or not 1 <= max_blob_bytes <= 4194304:
        raise ConfigError("max_blob_bytes must be an integer between 1 and 4 MiB")
    src = Path(source_repo).expanduser()
    if src.is_symlink() or not src.is_dir():
        raise ConfigError("source_repo must be an existing local Git directory, not a symlink")
    src = src.resolve()
    env = _git_env()
    result: dict[str, Any] = {
        "schema_version": RECEIPT_SCHEMA, "qualification": "SOURCE_STRUCTURAL_ONLY",
        "execution_authorized": False, "manifest_sha256": _sha(_canonical(m)),
        "base": m["base"], "candidates": m["candidates"],
        "steps": [], "checks": [], "final_tree": None,
        "changed_paths": [], "unexpected_paths": [], "status": "BLOCKED",
    }
    with tempfile.TemporaryDirectory(prefix="icarus-merge-rehearsal-") as temp:
        bare = Path(temp) / "objects.git"
        # A local --mirror preserves remote-tracking refs present in CI's checkout;
        # --no-local ensures an independent object store, not hardlinks/alternates.
        _git(["clone", "--quiet", "--mirror", "--no-local", "--no-hardlinks", "--",
              str(src), str(bare)], env=env, timeout=180)
        for sha in [m["base"], *(c["commit"] for c in m["candidates"])]:
            if not _object_exists(bare, sha, env):
                raise ConfigError("one or more pinned commits are unavailable in the local clone")
        current = m["base"]
        for index, candidate in enumerate(m["candidates"], 1):
            theirs = candidate["commit"]
            proc = _git(["--git-dir", str(bare), "merge-tree", "--write-tree", current, theirs],
                        env=env, allowed=(0, 1))
            if proc.returncode != 0:
                result["steps"].append({"index": index, "id": candidate["id"],
                                         "commit": theirs, "status": "conflict",
                                         "diagnostic_sha256": _sha(proc.stdout + b"\x00" + proc.stderr)})
                result["status"] = "BLOCKED_CONFLICT"
                break
            tree = proc.stdout.decode("ascii", errors="replace").strip().splitlines()[0]
            if not _valid_commit(tree):
                raise ConfigError("merge-tree did not return a valid tree object")
            message = f"ICARUS rehearsal {index}: {candidate['id']}\n"
            merged = _git(["--git-dir", str(bare), "commit-tree", tree,
                           "-p", current, "-p", theirs, "-m", message],
                          env=env, allowed=(0,)).stdout.decode("ascii").strip()
            if not _valid_commit(merged):
                raise ConfigError("synthetic commit was not returned by Git")
            result["steps"].append({"index": index, "id": candidate["id"], "commit": theirs,
                                     "status": "clean", "result_tree": tree,
                                     "synthetic_commit": merged})
            current = merged
        else:
            result["final_tree"] = result["steps"][-1]["result_tree"]
            diff = _git(["--git-dir", str(bare), "diff-tree", "--no-commit-id", "--name-only",
                         "-r", "-z", m["base"], current], env=env).stdout
            raw_paths = [path for path in diff.split(b"\x00") if path]
            if len(raw_paths) > 2000:
                raise ConfigError("integration changed more than 2000 files; this review bound is exceeded")
            try:
                result["changed_paths"] = sorted(path.decode("utf-8", errors="strict") for path in raw_paths)
            except UnicodeDecodeError as error:
                raise ConfigError("integration contains non-UTF-8 file names") from error
            if "allowed_changed_paths" in m:
                permitted = set(m["allowed_changed_paths"])
                result["unexpected_paths"] = sorted(p for p in result["changed_paths"] if p not in permitted)
            result["checks"] = [_check_one(bare, result["final_tree"], item, env, max_blob_bytes)
                                for item in m["assertions"]]
            result["status"] = ("BLOCKED_UNEXPECTED_PATHS" if result["unexpected_paths"] else
                                "PASS" if result["checks"] and all(x["passed"] for x in result["checks"])
                                else "BLOCKED_ASSERTIONS")
    result["receipt_sha256"] = _sha(_canonical(result))
    return result
