#!/usr/bin/env python3
"""Measure the eight cash-flow breakers on a tree where the gate repair is applied.

For each PR: a detached worktree from the repair branch, then
``git merge -X ours refs/pr/<n>`` — the repaired gate wins that one file and the
PR's own test files are added — then every test file the PR adds is run with
``python -m unittest <module> -v`` from its own directory, in its own process.

Usage:
    python3 measure.py /tmp/cash-flow --branch codebuff/gate-discovery-repair-20261203 \
        --main 6601497 --json results.json

The clone must already have ``refs/pr/*`` (``git fetch origin '+refs/pull/*/head:refs/pr/*'``).
No PR state is touched: everything happens in temporary worktrees.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

PRS = (250, 255, 265, 270, 271, 272, 279, 280)


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True, capture_output=True,
        env={
            **os.environ,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_AUTHOR_NAME": "icarus-measure",
            "GIT_AUTHOR_EMAIL": "measure@example.invalid",
            "GIT_COMMITTER_NAME": "icarus-measure",
            "GIT_COMMITTER_EMAIL": "measure@example.invalid",
        },
    )


def added_tests(repo: Path, main_sha: str, pr: int) -> list[str]:
    out = git(repo, "diff", "--name-status", main_sha, f"refs/pr/{pr}").stdout
    files: list[str] = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0] == "A":
            path = parts[1]
            if path.endswith(".py") and Path(path).name.startswith("test_"):
                files.append(path)
    return files


def run_test(root: Path, relative: str) -> subprocess.CompletedProcess:
    path = root / relative
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([
            str(root / "products" / "revenue_recovery"),
            str(root / "products" / "revenue_recovery" / "backend"),
            str(path.parent),
        ]),
    }
    return subprocess.run(
        [sys.executable, "-m", "unittest", path.stem, "-v"],
        cwd=path.parent, text=True, capture_output=True, env=env,
    )


def summarise(proc: subprocess.CompletedProcess) -> dict:
    text = (proc.stdout or "") + (proc.stderr or "")
    lines = text.splitlines()
    verdict = [line for line in lines if line.startswith(("OK", "FAILED"))]
    reason = [line for line in lines if line.startswith(("FAIL:", "ERROR:", "AssertionError", "ValueError"))]
    return {"exit": proc.returncode, "verdict": verdict[-1] if verdict else "", "reason": reason[0] if reason else ""}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repo", type=Path)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--main", required=True, help="current main commit")
    parser.add_argument("--worktrees", default="/tmp/cash-flow-repair-wt")
    parser.add_argument("--prs", default=",".join(map(str, PRS)))
    parser.add_argument("--json", help="write the measurement table here")
    args = parser.parse_args(argv)

    repo = args.repo.resolve()
    worktrees = Path(args.worktrees)
    results = []
    for number in [int(value) for value in args.prs.split(",") if value.strip()]:
        worktree = worktrees / f"pr{number}"
        subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(worktree)],
                       capture_output=True)
        git(repo, "worktree", "prune")
        added = git(repo, "worktree", "add", "-q", "--detach", str(worktree), args.branch)
        if added.returncode != 0:
            results.append({"pr": number, "error": added.stderr.strip()})
            continue
        merge = git(worktree, "merge", "-q", "--no-edit", "-X", "ours", f"refs/pr/{number}")
        entry = {"pr": number, "merge_exit": merge.returncode, "tests": []}
        for relative in added_tests(repo, args.main, number):
            entry["tests"].append({"file": relative, **summarise(run_test(worktree, relative))})
        results.append(entry)
        print(f"PR #{number}: merge_exit={entry['merge_exit']}", file=sys.stderr)
        for test in entry["tests"]:
            print(f"  {Path(test['file']).name}: {test['verdict'] or 'NORESULT'}", file=sys.stderr)

    print(json.dumps(results, indent=1))
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
