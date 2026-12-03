#!/usr/bin/env python3
"""Nine-repo ICARUS PR census: live count, merge test, check measurement, drift.

Reproduces the method used for the 2026-12-03 census pass:

* live count  - every open PR in every federation-matrix repo, paginated.
* merge test  - a blobless, no-checkout clone per repo, `git fetch` of
                `main` plus `refs/pull/*/head`, then
                `git merge-tree --write-tree --name-only <main> <pr-head>`
                per PR. Exit 1 means conflict; the "Merge conflict in <path>"
                lines name the conflicting files even for binary/large trees.
* checks      - `GET /repos/<o>/<r>/actions/runs?head_sha=<head>` for each PR.
                A run conclusion of failure/timed_out/startup_failure is RED.
                cancelled/skipped/neutral are not red signals (concurrency
                cancellations are normal). Zero runs is NO-RUNS.

The verdict vocabulary is deliberately the union of the two axes:
`green`, `stale-red` (red on the head but the merged tree is green / flake),
`reproducing-red` (red with named failing tests), `no-checks`.

Usage:
    python3 coordination/tools/pr_census.py --out coordination/pr-census.json
    python3 coordination/tools/pr_census.py --previous coordination/old.json
    python3 coordination/tools/pr_census.py --repos builds,Icarus --skip-merge
    python3 coordination/tools/pr_census.py --limit 5 --skip-checks

GITHUB_TOKEN is optional (60 requests/hour unauthenticated, 5000 with a token).
No repository is modified: clones live under --workdir and are deleted unless
--keep is given.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

OWNER = "reppiks490"
REPOS = (
    "Icarus",
    "Icarus-engine",
    "icarus-owner-actions",
    "more-instructions-for-sol-and-astra-effort-swapping",
    "cash-flow-",
    "umbra-sovereign-worlds",
    "builds",
    "ideas-reality",
    "divine-providence",
)
RED_CONCLUSIONS = {"failure", "timed_out", "startup_failure"}


def api(path: str, token: str | None) -> tuple[object, dict[str, str]]:
    url = path if path.startswith("http") else f"https://api.github.com{path}"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "icarus-pr-census"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(6):
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response), dict(response.headers)
        except urllib.error.HTTPError as error:
            if error.code in (403, 429) and attempt < 5:
                reset = error.headers.get("X-RateLimit-Reset")
                wait = 60
                if reset and reset.isdigit():
                    wait = max(5, int(reset) - int(time.time()) + 5)
                wait = min(wait, 300)
                print(f"  rate limited ({error.code}); sleeping {wait}s", file=sys.stderr)
                time.sleep(wait)
                continue
            raise
    raise RuntimeError(f"unreachable: {path}")


def paged(path: str, token: str | None) -> list[dict]:
    items: list[dict] = []
    page = 1
    separator = "&" if "?" in path else "?"
    while True:
        data, _ = api(f"{path}{separator}per_page=100&page={page}", token)
        assert isinstance(data, list), data
        items.extend(data)
        if len(data) < 100:
            return items
        page += 1


def git(*args: str, cwd: Path | None = None, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=cwd, text=True, capture_output=True, check=check,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )


def list_open(repo: str, token: str | None) -> list[dict]:
    pulls = paged(f"/repos/{OWNER}/{repo}/pulls?state=open", token)
    return [
        {
            "repo": repo,
            "number": pull["number"],
            "title": pull["title"],
            "draft": pull["draft"],
            "head": pull["head"]["sha"],
            "branch": pull["head"]["ref"],
            "base": pull["base"]["ref"],
            "updated": pull["updated_at"],
        }
        for pull in pulls
    ]


def ensure_clone(repo: str, workdir: Path) -> Path:
    path = workdir / repo
    if not (path / "HEAD").exists():
        path.mkdir(parents=True, exist_ok=True)
        git("init", "-q", "--bare", cwd=path, check=True)
        git("remote", "add", "origin", f"https://github.com/{OWNER}/{repo}.git", cwd=path, check=True)
        git("config", "remote.origin.partialclonefilter", "blob:none", cwd=path)
    return path


def merge_measure(repo: str, numbers: list[int], workdir: Path) -> dict[int, dict]:
    """Measure mergeability against current main without checking anything out."""
    path = ensure_clone(repo, workdir)
    results: dict[int, dict] = {}
    fetch = git(
        "fetch", "-q", "--filter=blob:none", "origin",
        "+refs/heads/main:refs/heads/main",
        *[f"+refs/pull/{number}/head:refs/pull/{number}/head" for number in numbers],
        cwd=path,
    )
    if fetch.returncode != 0:
        raise RuntimeError(f"{repo}: fetch failed: {fetch.stderr.strip()[:400]}")
    main = git("rev-parse", "main", cwd=path).stdout.strip()
    for number in numbers:
        head = git("rev-parse", f"refs/pull/{number}/head", cwd=path).stdout.strip()
        merge = git("merge-tree", "--write-tree", "--name-only", main, head, cwd=path)
        conflicts: list[str] = []
        for line in (merge.stdout or "").splitlines():
            match = re.search(r"^Merge conflict in (.+)$", line.strip())
            if match:
                conflicts.append(match.group(1))
            elif merge.returncode == 1 and line.strip() and not re.match(r"^[A-Za-z][A-Za-z ]+: ", line):
                # Fallback for conflict listings that omit the prefix.
                if "/" in line and " " not in line.strip():
                    conflicts.append(line.strip())
        results[number] = {
            "merge_exit": merge.returncode,
            "merge": "conflict" if merge.returncode == 1 else "clean",
            "conflict_files": conflicts,
        }
    return results


def check_measure(repo: str, head: str, token: str | None) -> dict:
    try:
        data, _ = api(f"/repos/{OWNER}/{repo}/actions/runs?head_sha={head}&per_page=100", token)
    except urllib.error.HTTPError as error:
        return {"check_verdict": "unknown", "runs": None, "check_error": f"HTTP {error.code}"}
    runs = [(run["name"], run["status"], run["conclusion"]) for run in data.get("workflow_runs", [])]
    if not runs:
        return {"check_verdict": "no-checks", "runs": [], "check_evidence": "no workflow runs on this head SHA"}
    red = [(name, status, conclusion) for name, status, conclusion in runs if conclusion in RED_CONCLUSIONS]
    pending = [(name, status) for name, status, _ in runs if status != "completed"]
    if red:
        evidence = "; ".join(f"{name}: {status}/{conclusion}" for name, status, conclusion in red)
        return {"check_verdict": "red", "runs": runs, "red_runs": red, "pending_runs": pending,
                "check_evidence": evidence + ("; pending: " + ", ".join(n for n, _ in pending) if pending else "")}
    if pending:
        return {"check_verdict": "pending", "runs": runs, "pending_runs": pending}
    return {"check_verdict": "green", "runs": runs,
            "check_evidence": "all runs completed success/skipped/cancelled (not red signals)"}


def distribution(records: list[dict], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        counts[record[key]] = counts.get(record[key], 0) + 1
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repos", default=",".join(REPOS), help="comma-separated repo names")
    parser.add_argument("--out", default="coordination/pr-census.json")
    parser.add_argument("--previous", help="earlier census JSON for drift")
    parser.add_argument("--workdir", default="/tmp/icarus-pr-census", help="clone directory")
    parser.add_argument("--limit", type=int, help="only the first N PRs per repo (smoke runs)")
    parser.add_argument("--skip-merge", action="store_true")
    parser.add_argument("--skip-checks", action="store_true")
    parser.add_argument("--keep", action="store_true", help="keep the clones")
    parser.add_argument(
        "--verdicts",
        help=("verified verdicts to apply over the raw check axis: a census JSON, or "
              "{'repo#number': {'check_verdict': ..., 'check_evidence': ...}}; the "
              "stale-red/reproducing-red split needs merged-tree reproduction, which is a "
              "separate manual step, so the raw axis alone cannot produce it"),
    )
    args = parser.parse_args(argv)

    token = os.environ.get("GITHUB_TOKEN")
    verified: dict[str, dict] = {}
    if args.verdicts:
        payload = json.loads(Path(args.verdicts).read_text())
        if isinstance(payload, dict) and "records" in payload:
            verified = {f"{record['repo']}#{record['number']}": record for record in payload["records"]}
        else:
            verified = payload
    repos = [repo.strip() for repo in args.repos.split(",") if repo.strip()]
    workdir = Path(args.workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    live: dict[str, list[dict]] = {}
    for repo in repos:
        pulls = list_open(repo, token)
        if args.limit:
            pulls = pulls[: args.limit]
        live[repo] = pulls
        print(f"{repo:58s} {len(pulls):3d} open", file=sys.stderr)

    records: list[dict] = []
    for repo, pulls in live.items():
        numbers = [pull["number"] for pull in pulls]
        merges: dict[int, dict] = {}
        if not args.skip_merge and numbers:
            try:
                merges = merge_measure(repo, numbers, workdir)
            except RuntimeError as error:
                print(f"  merge measurement failed for {repo}: {error}", file=sys.stderr)
        for pull in pulls:
            record = dict(pull)
            merge = merges.get(pull["number"], {"merge": "unknown", "conflict_files": []})
            record["merge"] = merge["merge"]
            record["conflict_files"] = merge["conflict_files"]
            if not args.skip_checks:
                record.update(check_measure(repo, pull["head"], token))
            else:
                record.setdefault("check_verdict", "unknown")
            key = f"{repo}#{pull['number']}"
            if key in verified and verified[key].get("head") == pull["head"]:
                record["raw_check_verdict"] = record.get("check_verdict")
                record["check_verdict"] = verified[key].get("check_verdict", record["check_verdict"])
                if verified[key].get("check_evidence"):
                    record["check_evidence"] = verified[key]["check_evidence"]
            records.append(record)

    records.sort(key=lambda item: (item["repo"], -item["number"]))
    previous: dict | None = None
    drift = {"added": [], "closed": [], "changed": []}
    if args.previous and Path(args.previous).is_file():
        previous = json.loads(Path(args.previous).read_text())
        old = {
            (old["repo"], old["number"]): old
            for old in previous["records"]
            if old["repo"] in live
        }
        new = {(record["repo"], record["number"]): record for record in records}
        drift = {
            "added": sorted([f"{repo}#{number}" for repo, number in set(new) - set(old)]),
            "closed": sorted([f"{repo}#{number}" for repo, number in set(old) - set(new)]),
            "changed": sorted([
                f"{repo}#{number}" for repo, number in set(new) & set(old)
                if (new[(repo, number)]["head"], new[(repo, number)]["draft"])
                != (old[(repo, number)]["head"], old[(repo, number)]["draft"])
            ]),
        }

    census = {
        "schema": "icarus-pr-census-v7",
        "taken_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "method": {
            "merge": "git merge-tree --write-tree --name-only main refs/pull/<n>/head in blobless no-checkout clones",
            "checks": "actions runs keyed by head SHA; failure/timed_out/startup_failure = red, cancelled/skipped not red",
        },
        "live_count": {
            "repos": {repo: len(pulls) for repo, pulls in live.items()},
            "total": len(records),
        },
        "merge": distribution(records, "merge"),
        "checks": distribution(records, "check_verdict"),
        "combined": {
            f"{merge}+{check}": sum(
                1 for record in records if record["merge"] == merge and record.get("check_verdict") == check
            )
            for merge in ("clean", "conflict", "unknown")
            for check in ("green", "red", "pending", "no-checks", "unknown")
            if any(record["merge"] == merge and record.get("check_verdict") == check for record in records)
        },
        "drift": drift,
        "records": records,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(census, indent=1) + "\n")
    print(f"wrote {out} ({len(records)} records, merge={census['merge']}, checks={census['checks']})", file=sys.stderr)
    if any(drift.values()):
        print(f"drift: {drift}", file=sys.stderr)
    if not args.keep:
        for repo in live:
            shutil.rmtree(workdir / repo, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
