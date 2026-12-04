#!/usr/bin/env python3
"""Run every test file in bounded shards with per-shard temporary cleanup.

A single local pytest process over the whole tree can exhaust a nearly full
system drive through pytest's temporary directories. This runner covers each
``test_*.py`` under ``tests`` and ``tests_engine`` exactly once, gives each
shard its own base temp directory, disables pytest's failure-retention copies,
and records one log per shard when ``--logdir`` is supplied.

The caller supplies a parent directory, never the directory that is deleted:
the runner uses and removes only its own marked child
``icarus-sharded-tests`` and refuses an unmarked non-empty child.

It does not change test selection or add retries: a failing shard is reported
and the process exits non-zero.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TREES = ("tests", "tests_engine")
_RUN_DIR_NAME = "icarus-sharded-tests"
_MARKER_NAME = ".icarus-sharded-runner"
_MARKER_TEXT = "icarus sharded test runner; safe to delete\n"


def discover(root: Path) -> list[Path]:
    files = []
    for tree in TREES:
        files.extend(
            path for path in sorted((root / tree).rglob("test_*.py"))
            if path.is_file() and "__pycache__" not in path.parts
        )
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chunk-size", type=int, default=14)
    parser.add_argument("--timeout", type=int, default=900, help="seconds per shard")
    parser.add_argument(
        "--basetemp",
        type=Path,
        default=Path(os.environ.get("TEMP", ".")),
        help="parent directory for the runner-owned temp subdirectory",
    )
    parser.add_argument("--logdir", type=Path, default=None)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--max-shards", type=int, default=None,
                        help="run only the first N shards (smoke test)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    chunk_size = max(1, args.chunk_size)
    files = discover(ROOT)
    if not files:
        print("no test files found", file=sys.stderr)
        return 2
    shards = [
        files[index:index + chunk_size]
        for index in range(0, len(files), chunk_size)
    ]
    print(
        f"files={len(files)} shards={len(shards)} chunk_size={chunk_size}",
        flush=True,
    )
    if args.dry_run:
        for number, shard in enumerate(shards, 1):
            relative = [path.relative_to(ROOT).as_posix() for path in shard]
            print(
                f"shard {number}/{len(shards)}: " + " ".join(relative),
                flush=True,
            )
        return 0
    if args.logdir is not None:
        args.logdir.mkdir(parents=True, exist_ok=True)

    parent = args.basetemp.resolve()
    if parent == Path(parent.anchor):
        print("refusing a filesystem root as --basetemp", file=sys.stderr)
        return 2
    run_base = parent / _RUN_DIR_NAME
    if run_base.is_symlink() or getattr(run_base, "is_junction", lambda: False)():
        print(
            f"refusing symlinked or junction basetemp: {run_base}",
            file=sys.stderr,
        )
        return 2
    marker = run_base / _MARKER_NAME
    if run_base.exists() and not marker.exists() and any(run_base.iterdir()):
        print(
            f"refusing unmarked non-empty basetemp: {run_base}",
            file=sys.stderr,
        )
        return 2
    print(f"basetemp={run_base}", flush=True)

    selected = len(shards)
    if args.max_shards is not None:
        selected = max(1, min(args.max_shards, len(shards)))
    failed: list[tuple[int, int]] = []
    for number, shard in enumerate(shards[:selected], 1):
        relative = [path.relative_to(ROOT).as_posix() for path in shard]
        shutil.rmtree(run_base, ignore_errors=True)
        run_base.mkdir(parents=True, exist_ok=True)
        marker.write_text(_MARKER_TEXT, encoding="utf-8")
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        command = [
            args.python, "-m", "pytest", *relative,
            "-o", "addopts=", "-o", "tmp_path_retention_policy=none",
            "-q", "-p", "no:cacheprovider", "--basetemp", str(run_base),
        ]
        print(
            f"=== shard {number}/{len(shards)} files={len(relative)} ===",
            flush=True,
        )
        started = time.time()
        try:
            result = subprocess.run(
                command,
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=args.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            print(f"TIMEOUT after {args.timeout}s", flush=True)
            failed.append((number, -1))
            continue
        finally:
            shutil.rmtree(run_base, ignore_errors=True)
        output = result.stdout + result.stderr
        if args.logdir is not None:
            log = args.logdir / f"shard-{number:02d}.log"
            log.write_text(output, encoding="utf-8")
        tail = "\n".join(output.strip().splitlines()[-3:])
        print(
            f"exit={result.returncode} seconds={time.time() - started:.0f}\n{tail}",
            flush=True,
        )
        if result.returncode != 0:
            failed.append((number, result.returncode))

    if failed:
        print("=== FAILED SHARDS ===", flush=True)
        for number, code in failed:
            print(f"shard {number}: exit={code}", flush=True)
        return 1
    if selected == len(shards):
        print("all shards passed", flush=True)
    else:
        print(f"all {selected} selected shards passed", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
