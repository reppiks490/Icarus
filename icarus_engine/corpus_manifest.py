"""Append-only corpus manifest with per-file hashes and a snapshot chain.

The historical multi-level CSV corpus had per-run vault manifests but no single
corpus-level record.  This module builds one **where the corpus exists**: it scans
real files, hashes them, and appends a snapshot line that chains to the previous
snapshot.  It never invents entries, and it never rewrites history.

A snapshot records relative paths, sizes, mtimes and SHA-256 hashes, then a
canonical ``files_sha256`` and a ``snapshot_sha256``.  ``verify_manifest`` checks
the hash chain and, when given the corpus root, whether any file is missing or has
changed since the snapshot was written.

The manifest contains hashes and metadata only, never corpus rows.

Limits stated plainly: the chain is tamper-evident against edits that do not
recompute hashes, but anyone can rewrite and recompute it, and **removing trailing
snapshots leaves a valid prefix**.  Pin the terminal ``snapshot_sha256`` in an
external record (a commit, a receipt, another repository) if truncation must be
detectable.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

__all__ = ["CorpusManifestError", "build_snapshot", "append_snapshot", "verify_manifest"]

SCHEMA_VERSION = "icarus-corpus-manifest-v1"
_CHUNK = 1 << 20


class CorpusManifestError(ValueError):
    """Raised when a manifest is malformed, non-monotonic, or cannot be trusted."""


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _patterns(patterns) -> tuple[str, ...]:
    if isinstance(patterns, str):
        patterns = (patterns,)
    values = tuple(str(p).strip() for p in patterns if str(p).strip())
    if not values:
        raise CorpusManifestError("at least one file pattern is required")
    for pattern in values:
        if Path(pattern).is_absolute() or ".." in Path(pattern).parts:
            raise CorpusManifestError(f"pattern must stay inside the corpus root: {pattern!r}")
    return values


def build_snapshot(
    root,
    *,
    patterns=("*.csv",),
    source_repo: str | None = None,
    lineage: dict | None = None,
    previous_snapshot_sha256: str | None = None,
    built_at: datetime | None = None,
) -> dict:
    """Hash the corpus under ``root`` and return one snapshot document."""
    base = Path(root)
    if not base.is_dir():
        raise CorpusManifestError(f"corpus root is not a directory: {root}")
    pattern_values = _patterns(patterns)
    if source_repo is not None and (not isinstance(source_repo, str) or "/" not in source_repo):
        raise CorpusManifestError("source_repo must be owner/repository")
    moment = built_at or datetime.now(timezone.utc)
    if not isinstance(moment, datetime) or moment.tzinfo is None or moment.utcoffset() is None:
        raise CorpusManifestError("built_at must be a timezone-aware datetime")

    seen: dict[str, dict] = {}
    skipped_links = 0
    for pattern in pattern_values:
        for path in sorted(base.rglob(pattern)):
            if path.is_symlink():
                # Never hash through a link: it can point outside the corpus root.
                skipped_links += 1
                continue
            if not path.is_file():
                continue
            relative = path.relative_to(base).as_posix()
            if relative in seen:
                continue
            stat = path.stat()
            seen[relative] = {
                "path": relative,
                "sha256": _sha256_file(path),
                "size": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
            }
    files = [seen[key] for key in sorted(seen)]
    lineage_doc: dict[str, dict] = {}
    if lineage is not None:
        if not isinstance(lineage, dict):
            raise CorpusManifestError("lineage must be a mapping of file path to metadata")
        unknown = sorted(set(lineage) - set(seen))
        if unknown:
            raise CorpusManifestError(f"lineage names files not in the corpus: {unknown[:3]}")
        for path, metadata in lineage.items():
            if not isinstance(metadata, dict):
                raise CorpusManifestError(f"lineage for {path!r} must be an object")
            try:
                json.dumps(metadata, sort_keys=True, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise CorpusManifestError(f"lineage for {path!r} is not JSON-serializable") from exc
            lineage_doc[path] = metadata
    snapshot = {
        "schema_version": SCHEMA_VERSION,
        "built_at": moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        # Only a directory name is recorded: absolute local paths do not belong in
        # a shareable manifest, and verification is rooted by the caller.  A root of
        # "." has no name, so the field is omitted rather than left empty.
        **(({"root_name": base.name}) if base.name else {}),
        "source_repo": source_repo,
        "patterns": list(pattern_values),
        "symlinks_skipped": skipped_links,
        "file_count": len(files),
        "total_bytes": sum(entry["size"] for entry in files),
        "files_sha256": _sha256_bytes(_canonical(files).encode("utf-8")),
        "lineage": lineage_doc,
        "files": files,
        "prev_snapshot_sha256": previous_snapshot_sha256,
    }
    snapshot["snapshot_sha256"] = _sha256_bytes(_canonical(snapshot).encode("utf-8"))
    return snapshot


def _last_snapshot(path: Path) -> dict | None:
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    if text and not text.endswith("\n"):
        raise CorpusManifestError("manifest has an unterminated tail; append blocked")
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return None
    try:
        last = json.loads(lines[-1])
    except json.JSONDecodeError as exc:
        raise CorpusManifestError("manifest tail is not valid JSON") from exc
    if not isinstance(last, dict) or not isinstance(last.get("snapshot_sha256"), str):
        raise CorpusManifestError("manifest tail is not a snapshot")
    return last


def append_snapshot(
    root,
    out_path,
    *,
    patterns=("*.csv",),
    source_repo: str | None = None,
    lineage: dict | None = None,
    built_at: datetime | None = None,
) -> dict:
    """Append one snapshot that chains to the manifest's previous snapshot."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    previous = _last_snapshot(target)
    if previous is not None:
        report = verify_manifest(target)
        if not report["ok"]:
            raise CorpusManifestError(
                "existing manifest failed verification; refusing to append: "
                + "; ".join(report["problems"][:3])
            )
    snapshot = build_snapshot(
        root,
        patterns=patterns,
        source_repo=source_repo,
        lineage=lineage,
        previous_snapshot_sha256=previous["snapshot_sha256"] if previous else None,
        built_at=built_at,
    )
    with open(target, "a", encoding="utf-8") as fh:
        fh.write(_canonical(snapshot) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    return snapshot


def verify_manifest(path, *, root=None) -> dict:
    """Verify the snapshot chain, and file identities when ``root`` is given."""
    manifest = Path(path)
    if not manifest.is_file():
        raise CorpusManifestError(f"manifest not found: {path}")
    text = manifest.read_text(encoding="utf-8")
    if text and not text.endswith("\n"):
        raise CorpusManifestError("manifest has an unterminated tail")
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise CorpusManifestError("manifest is empty")

    problems: list[str] = []
    previous_digest: str | None = None
    snapshots = 0
    for index, line in enumerate(lines):
        try:
            snapshot = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"line {index + 1}: not valid JSON")
            continue
        if not isinstance(snapshot, dict) or snapshot.get("schema_version") != SCHEMA_VERSION:
            problems.append(f"line {index + 1}: unsupported snapshot")
            continue
        claimed = snapshot.pop("snapshot_sha256", None)
        if not isinstance(claimed, str) or _sha256_bytes(_canonical(snapshot).encode("utf-8")) != claimed:
            problems.append(f"line {index + 1}: snapshot hash mismatch")
            continue
        if snapshot.get("prev_snapshot_sha256") != previous_digest:
            problems.append(f"line {index + 1}: broken snapshot chain")
            continue
        previous_digest = claimed
        snapshots += 1

    file_report = {"checked": 0, "missing": [], "changed": []}
    if root is not None and previous_digest is not None and not problems:
        last = json.loads(lines[-1])
        base = Path(root)
        for entry in last.get("files", []):
            target = base / entry["path"]
            file_report["checked"] += 1
            if not target.is_file():
                file_report["missing"].append(entry["path"])
            elif _sha256_file(target) != entry["sha256"]:
                file_report["changed"].append(entry["path"])
    ok = not problems and not file_report["missing"] and not file_report["changed"]
    return {
        "ok": ok,
        "snapshots": snapshots,
        "problems": problems,
        "files": file_report,
        "terminal_snapshot_sha256": previous_digest,
    }
