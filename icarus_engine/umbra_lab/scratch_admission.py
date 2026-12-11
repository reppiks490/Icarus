"""Reserve scratch storage for cooperating local research jobs."""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager, suppress
import json
from pathlib import Path
import re
import shutil
import sqlite3
import stat
from uuid import uuid4


STATE_FILE = ".icarus-scratch.sqlite"
STAGE_PREFIX = "icarus-scratch-"
MAX_BYTES = (1 << 63) - 1


def _workspace(path):
    root = Path(path).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("scratch root must be a directory")
    return root


@contextmanager
def _locked(root):
    with closing(sqlite3.connect(root / STATE_FILE, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS reservations("
            "id TEXT PRIMARY KEY, bytes INTEGER NOT NULL CHECK(bytes > 0))"
        )
        yield db


def _validate_bytes(value, minimum):
    if type(value) is not int or not minimum <= value <= MAX_BYTES:
        raise ValueError(f"byte count must be between {minimum} and {MAX_BYTES}")


def reserve(root, requested_bytes, *, keep_free_bytes=0):
    """Budget a job and create its private staging directory under the same lock."""
    _validate_bytes(requested_bytes, 1)
    _validate_bytes(keep_free_bytes, 0)
    root = _workspace(root)
    staging = None
    try:
        with _locked(root) as db:
            reserved = sum(row[0] for row in db.execute("SELECT bytes FROM reservations"))
            free = shutil.disk_usage(root).free
            available = max(0, free - reserved - keep_free_bytes)
            result = {
                "status": "deferred",
                "requested_bytes": requested_bytes,
                "free_bytes": free,
                "keep_free_bytes": keep_free_bytes,
                "previously_reserved_bytes": reserved,
                "available_bytes": available,
            }
            if requested_bytes <= available:
                token = uuid4().hex
                directory = root / (STAGE_PREFIX + token)
                db.execute("INSERT INTO reservations VALUES (?, ?)", (token, requested_bytes))
                directory.mkdir(mode=0o700)
                staging = directory
                result.update(status="reserved", id=token, directory=str(directory))
    except BaseException:
        if staging is not None:
            with suppress(OSError):
                staging.rmdir()
        raise
    return result


def reservations(root):
    """Return reservations in stable order without inspecting their payloads."""
    with _locked(_workspace(root)) as db:
        rows = db.execute("SELECT id, bytes FROM reservations ORDER BY id").fetchall()
    return [{"id": token, "reserved_bytes": size} for token, size in rows]


def reconcile(root):
    """Report staging metadata under the queue lock, without touching payloads."""
    root = _workspace(root)
    with _locked(root) as db:
        rows = db.execute("SELECT id, bytes FROM reservations ORDER BY id").fetchall()
        tracked = {token for token, _ in rows}
        observed = set()
        for entry in root.iterdir():
            name = entry.name
            if not re.fullmatch(STAGE_PREFIX + r"[0-9a-f]{32}", name):
                continue
            try:
                info = entry.lstat()
            except FileNotFoundError:
                continue
            reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            if stat.S_ISDIR(info.st_mode) and not reparse:
                observed.add(name[len(STAGE_PREFIX):])
    return {
        "reservations": [{"id": token, "reserved_bytes": size} for token, size in rows],
        "tracked_without_stage": sorted(tracked - observed),
        "untracked_stages": sorted(observed - tracked),
    }


def release(root, token):
    """Return a reservation after its owner moves or removes its staged payloads."""
    if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token):
        raise ValueError("invalid reservation identifier")
    root = _workspace(root)
    with _locked(root) as db:
        if db.execute("SELECT 1 FROM reservations WHERE id = ?", (token,)).fetchone() is None:
            return False
        # A crash between removing an empty directory and committing its row
        # leaves an accounted reservation. A retry can safely finish the release.
        with suppress(FileNotFoundError):
            (root / (STAGE_PREFIX + token)).rmdir()
        db.execute("DELETE FROM reservations WHERE id = ?", (token,))
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    commands = parser.add_subparsers(dest="operation", required=True)
    claim = commands.add_parser("reserve")
    claim.add_argument("bytes", type=int)
    claim.add_argument("--keep-free-bytes", type=int, default=0)
    drop = commands.add_parser("release")
    drop.add_argument("id")
    listing = commands.add_parser("list")
    listing.add_argument("--reconcile", action="store_true")
    args = parser.parse_args(argv)

    try:
        if args.operation == "reserve":
            result = reserve(args.root, args.bytes, keep_free_bytes=args.keep_free_bytes)
        elif args.operation == "release":
            result = {"released": release(args.root, args.id)}
        elif args.reconcile:
            result = reconcile(args.root)
        else:
            result = {"reservations": reservations(args.root)}
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"scratch admission failed: {exc}\n")
    print(json.dumps(result, sort_keys=True))
    return 2 if result.get("status") == "deferred" else 0


if __name__ == "__main__":
    raise SystemExit(main())
