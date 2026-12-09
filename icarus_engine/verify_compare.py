"""Compare supplied Verify test receipts without running tests or contacting services.

Usage::

    python -m icarus_engine.verify_compare baseline/ candidate/ --out comparison.json

Inputs are a chunk receipt or a directory of ``receipt-*.json`` files. The report
is scoped to those supplied receipts; it never certifies a full suite, a clean
checkout, or a release. Environments are grouped by exact platform and Python
metadata, so results from different environments are never merged into a winner.

Exit 0 means both inputs supply valid executed-file evidence and no claimed file
was lost within a shared environment; 1 means evidence/coverage is incomplete;
2 means an input could not be read or decoded. Receipt digests establish content
integrity, not the authenticity of the producer or independent revision proof.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from typing import Any, Sequence

from icarus_engine.verify import CHUNKS_BY_NAME, SCHEMA, digest_of
from icarus_engine.verify_evidence import COUNT_FIELDS, execution_problem, unrecorded_files

COMPARISON_SCHEMA = "icarus-verify-comparison/1"
MAX_RECEIPT_BYTES = 2 * 1024 * 1024
MAX_RECEIPTS = 64


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON number {value!r}")


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        _reject_constant(value)
    return number


def _load(path: Path) -> tuple[dict[str, Any], str]:
    with path.open("rb") as stream:
        raw = stream.read(MAX_RECEIPT_BYTES + 1)
    if len(raw) > MAX_RECEIPT_BYTES:
        raise ValueError(f"receipt exceeds {MAX_RECEIPT_BYTES} bytes")
    payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                         parse_constant=_reject_constant, parse_float=_finite_float)
    if not isinstance(payload, dict):
        raise ValueError("receipt must be a JSON object")
    return payload, hashlib.sha256(raw).hexdigest()


def _receipt(path: Path) -> dict[str, Any]:
    payload, raw_digest = _load(path)
    problems: list[str] = []
    chunk = payload.get("chunk")
    if not isinstance(chunk, str) or not chunk:
        problems.append("missing chunk identity")
    if payload.get("schema") != SCHEMA:
        problems.append(f"expected receipt schema {SCHEMA!r}")
    if payload.get("digest") != digest_of(payload):
        problems.append("receipt digest does not match its content")
    revision = payload.get("commit")
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", revision):
        problems.append("missing or malformed source revision")
    github_sha = payload.get("github_sha")
    if github_sha not in (None, ""):
        if not isinstance(github_sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", github_sha):
            problems.append("malformed CI event GITHUB_SHA")
        elif github_sha != revision:
            problems.append("CI event GITHUB_SHA disagrees with the verified source revision")
    for field in ("platform", "python"):
        if not isinstance(payload.get(field), str) or not payload[field].strip():
            problems.append(f"missing {field} identity")
    if type(payload.get("dirty")) is not bool:
        problems.append("working-tree cleanliness was not observed")
    files = payload.get("files")
    if not isinstance(files, list) or any(not isinstance(name, str) or not name for name in files):
        problems.append("claimed files must be a list of nonempty strings")
        files = []
    elif len(files) != len(set(files)):
        problems.append("a file is claimed more than once")
    status = payload.get("status")
    planned = CHUNKS_BY_NAME.get(chunk) if isinstance(chunk, str) else None
    non_pytest = planned is not None and planned.kind != "pytest" and not files
    if status == "skipped" and non_pytest and payload.get("skip_reason"):
        pass  # Report the skip; this comparison grants it no full-suite waiver.
    elif status != "passed" or type(payload.get("exit_code")) is not int or payload["exit_code"] != 0:
        problems.append(f"chunk did not pass (status={status!r}, exit_code={payload.get('exit_code')!r})")
    commands = payload.get("commands")
    commands_valid = isinstance(commands, list) and all(
        isinstance(command, dict) and isinstance(command.get("argv"), list)
        and all(isinstance(token, str) for token in command["argv"])
        and command.get("status") == "passed" and type(command.get("exit_code")) is int
        and command["exit_code"] == 0 for command in commands
    )
    if files and (not commands_valid or not commands):
        problems.append("claimed files lack successful recorded commands")
    elif files:
        unnamed = unrecorded_files(files, commands)
        if unnamed:
            problems.append("recorded commands omit claimed files: " + ", ".join(unnamed))
    executed = payload.get("executed")
    evidence_problem = None if non_pytest else execution_problem(files, executed)
    if evidence_problem:
        problems.append(evidence_problem)
    rows = executed.get("files", {}) if isinstance(executed, dict) else {}
    if not isinstance(rows, dict):
        rows = {}
    # Bad evidence contributes no coverage, even if another field claims a pass.
    covered = sorted(name for name in files if not problems and isinstance(rows.get(name), dict)
                     and type(rows[name].get("passed")) is int and rows[name]["passed"] > 0)
    counts = ({key: executed[key] for key in COUNT_FIELDS}
              if not problems and not non_pytest else None)
    return {
        "source": str(path), "input_sha256": raw_digest, "receipt_digest": payload.get("digest"),
        "chunk": chunk, "revision": revision, "github_sha": github_sha, "dirty": payload.get("dirty"),
        "platform": payload.get("platform"), "python": payload.get("python"),
        "status": status, "coverage_kind": "non_pytest" if non_pytest else "pytest",
        "claimed_files": sorted(set(files)), "covered_files": covered,
        "uncovered_files": sorted(set(files) - set(covered)), "counts": counts,
        "executed_file_counts": ({name: {key: rows[name][key] for key in COUNT_FIELDS}
                                  for name in sorted(rows)} if counts is not None else None),
        "problems": problems,
    }


def _run(path: Path, label: str) -> dict[str, Any]:
    if path.is_dir():
        sources = sorted(path.glob("receipt-*.json"))
    elif path.is_file():
        sources = [path]
    else:
        sources = []
    receipts: list[dict[str, Any]] = []
    input_errors: list[str] = []
    if not sources:
        input_errors.append(f"{path}: no chunk receipts found")
    elif len(sources) > MAX_RECEIPTS:
        input_errors.append(f"{path}: more than {MAX_RECEIPTS} chunk receipts")
    else:
        for source in sources:
            try:
                receipts.append(_receipt(source))
            except (OSError, UnicodeError, ValueError, RecursionError) as exc:
                input_errors.append(f"{source}: {exc}")
    problems = [f"{row['source']}: {problem}" for row in receipts for problem in row["problems"]]
    revisions = {row["revision"] for row in receipts if isinstance(row["revision"], str)}
    if len(revisions) > 1:
        problems.append("supplied run mixes source revisions")
    seen: set[tuple[str, str, str]] = set()
    for row in receipts:
        identity = (str(row["platform"]), str(row["python"]), str(row["chunk"]))
        if identity in seen:
            problems.append(f"duplicate chunk {row['chunk']!r} within the same environment")
        seen.add(identity)
    return {"label": label, "source": str(path), "receipts": receipts,
            "input_errors": input_errors, "problems": problems}


def _cohort(rows: list[dict[str, Any]]) -> dict[str, Any]:
    claimed = {name for row in rows for name in row["claimed_files"]}
    covered = {name for row in rows for name in row["covered_files"]}
    repeated = len(claimed) != sum(len(row["claimed_files"]) for row in rows)
    problems = [problem for row in rows for problem in row["problems"]]
    if repeated:
        problems.append("the same file is claimed by multiple chunks in this environment")
    if problems:
        covered.clear()
    counts = {key: sum(row["counts"][key] for row in rows if row["counts"] is not None)
              for key in COUNT_FIELDS} if not problems else None
    return {
        "revisions": sorted({row["revision"] for row in rows if isinstance(row["revision"], str)}),
        "dirty": any(row["dirty"] is True for row in rows),
        "chunks": sorted(str(row["chunk"]) for row in rows),
        "claimed_files": sorted(claimed), "covered_files": sorted(covered),
        "uncovered_files": sorted(claimed - covered), "counts": counts,
        "executed_file_counts": ({name: counts for row in rows
                                  for name, counts in (row["executed_file_counts"] or {}).items()}
                                 if not problems else None),
        "claimed_scope_fully_executed": bool(claimed) and not problems and claimed == covered,
        "problems": problems,
    }


def compare_runs(baseline: Path, candidate: Path) -> dict[str, Any]:
    """Join revision-bound chunk evidence while keeping environments separate."""
    runs = [_run(Path(baseline), "baseline"), _run(Path(candidate), "candidate")]
    keys = sorted({(row["platform"], row["python"]) for run in runs for row in run["receipts"]
                   if isinstance(row["platform"], str) and isinstance(row["python"], str)})
    cohorts: list[dict[str, Any]] = []
    for platform_name, python_version in keys:
        sides = []
        for run in runs:
            rows = [row for row in run["receipts"]
                    if (row["platform"], row["python"]) == (platform_name, python_version)]
            side = _cohort(rows) if rows else None
            if side is not None and (run["problems"] or run["input_errors"]):
                side["claimed_scope_fully_executed"] = False
            sides.append(side)
        left, right = sides
        changes = None
        if left is not None and right is not None:
            changes = {
                "added_claimed_files": sorted(set(right["claimed_files"]) - set(left["claimed_files"])),
                "removed_claimed_files": sorted(set(left["claimed_files"]) - set(right["claimed_files"])),
                "newly_covered_files": sorted(set(right["covered_files"]) - set(left["covered_files"])),
                "no_longer_covered_files": sorted(set(left["covered_files"]) - set(right["covered_files"])),
                "count_delta": ({key: right["counts"][key] - left["counts"][key]
                                 for key in COUNT_FIELDS}
                                if left["counts"] is not None and right["counts"] is not None else None),
            }
        cohorts.append({"platform": platform_name, "python": python_version,
                        "baseline": left, "candidate": right,
                        "comparison": "same_environment" if changes is not None else "separate_environment",
                        "changes": changes})
    input_errors = [problem for run in runs for problem in run["input_errors"]]
    problems = [problem for run in runs for problem in run["problems"]]
    for cohort in cohorts:
        for label in ("baseline", "candidate"):
            side = cohort[label]
            if side is not None and not side["claimed_scope_fully_executed"]:
                problems.append(f"{label} has incomplete executed-file coverage in "
                                f"{cohort['platform']} / Python {cohort['python']}")
        if cohort["changes"] and cohort["changes"]["removed_claimed_files"]:
            problems.append("candidate no longer claims baseline files in "
                            f"{cohort['platform']} / Python {cohort['python']}; review source changes")
    complete = bool(cohorts) and not problems and not input_errors
    return {
        "schema": COMPARISON_SCHEMA, "scope": "supplied_chunk_receipts",
        "full_suite_verified": False, "supplied_coverage_complete": complete,
        "cross_environment_comparison": False, "runs": runs, "cohorts": cohorts,
        "problems": problems, "input_errors": input_errors,
        "exit_code": 2 if input_errors else 0 if complete else 1,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--out", type=Path, help="write comparison JSON here; default is stdout")
    args = parser.parse_args(argv)
    report = compare_runs(args.baseline, args.candidate)
    rendered = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.out:
        # Refuse to destroy an input receipt while producing its comparison.
        inputs = {path.resolve() for source in (args.baseline, args.candidate)
                  for path in (source.glob("receipt-*.json") if source.is_dir() else [source])}
        if args.out.resolve() in inputs or args.out.resolve() in {args.baseline.resolve(), args.candidate.resolve()}:
            parser.error("--out must not overwrite an input receipt")
        try:
            if args.out.exists() and any(args.out.samefile(path) for path in inputs if path.exists()):
                parser.error("--out must not overwrite an input receipt through a hard link")
        except OSError as exc:
            parser.error(str(exc))
        if args.out.match("receipt-*.json") and any(
            source.is_dir() and args.out.parent.resolve() == source.resolve()
            for source in (args.baseline, args.candidate)
        ):
            parser.error("--out must not add a comparison to an input receipt collection")
        try:
            args.out.write_text(rendered, encoding="utf-8")
        except OSError as exc:
            parser.error(str(exc))
    else:
        sys.stdout.write(rendered)
    return report["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
