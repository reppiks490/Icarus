"""Create a standalone SQLite snapshot of an Icarus runtime journal.

Run on the machine that owns the journal:
    python tools/runtime_journal_snapshot.py path/to/journal.db path/to/new-snapshot.db

The source is opened read-only with SQLite's normal WAL locking; its directory
may need SQLite's existing WAL/SHM sidecars. Do not use immutable mode on a
live journal or copy only the main file. The destination must be a new filename
on a volume that supports hard links (including ordinary NTFS and ext4). A
verified snapshot may contain private data; keep it in owner-controlled storage.
This tool never starts the runtime, restores a journal, or sends data anywhere.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

REQUIRED_TABLES = frozenset({"trades", "fills", "equity", "log"})


def _check_schema(connection: sqlite3.Connection) -> None:
    tables = {
        name for (name,) in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    if not REQUIRED_TABLES <= tables:
        raise ValueError("not an Icarus runtime journal: required tables are missing")


def _new_destination(path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        if os.path.lexists(f"{path}{suffix}"):
            raise FileExistsError("destination or SQLite sidecar already exists")


def _verify(stage: Path) -> str:
    # Verify the closed standalone file independently and without a runtime
    # Journal constructor (which migrates, deduplicates, and prunes on open).
    with closing(sqlite3.connect(stage.as_uri() + "?mode=ro", uri=True)) as check:
        _check_schema(check)
        if check.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite quick_check failed")
    digest = hashlib.sha256()
    with stage.open("r+b") as fp:
        for block in iter(lambda: fp.read(1024 * 1024), b""):
            digest.update(block)
        os.fsync(fp.fileno())
    return digest.hexdigest()


def snapshot(source: Path, destination: Path) -> dict:
    source = source.resolve(strict=True)
    if not source.is_file():
        raise ValueError("source must be a regular file")
    destination = destination.absolute()
    _new_destination(destination)
    fd, name = tempfile.mkstemp(prefix=".icarus-journal-", dir=destination.parent)
    os.close(fd)
    stage = Path(name)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=5)) as reader:
            reader.execute("PRAGMA query_only=ON")
            reader.execute("BEGIN")
            _check_schema(reader)  # First read pins the WAL snapshot.
            deadline = time.monotonic() + 30

            def progress(_status: int, _remaining: int, _total: int) -> None:
                if time.monotonic() > deadline:
                    raise TimeoutError("SQLite backup did not finish within 30 seconds")

            with closing(sqlite3.connect(stage)) as writer:
                reader.backup(writer, pages=256, progress=progress, sleep=0.05)
                if writer.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                    raise ValueError("could not create a standalone snapshot")
        digest = _verify(stage)
        size = stage.stat().st_size
        _new_destination(destination)
        # Publish atomically without replacing an existing destination. File
        # systems without hard links fail closed rather than racing a replace.
        os.link(stage, destination)
        return {"status": "verified", "sha256": digest, "size_bytes": size}
    finally:
        for suffix in ("", "-wal", "-shm", "-journal"):
            Path(f"{stage}{suffix}").unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        receipt = snapshot(args.source, args.destination)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"snapshot refused: {error}\n")
    print(json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
