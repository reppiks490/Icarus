"""Compare test-file coverage from two local Verify chunk receipts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

from .verify import SCHEMA, digest_of, read_receipt


COUNT_FIELDS = ("tests", "passed", "failed", "skipped")
COMPARE_SCHEMA = "icarus-verify-comparison/1"


def _counts(row):
    if not isinstance(row, dict) or any(
        type(row.get(field)) is not int or row[field] < 0 for field in COUNT_FIELDS
    ):
        raise ValueError("execution counts must be nonnegative integers")
    if row["tests"] != row["passed"] + row["failed"] + row["skipped"]:
        raise ValueError("execution counts do not agree")
    return {field: row[field] for field in COUNT_FIELDS}


def coverage(receipt):
    """Read bounded, revision-specific coverage without including command output."""
    if receipt.get("schema") != SCHEMA or receipt.get("digest") != digest_of(receipt):
        raise ValueError("Verify schema or receipt digest does not match")
    for field in ("chunk", "platform", "python"):
        if not isinstance(receipt.get(field), str) or not receipt[field]:
            raise ValueError(f"Verify receipt requires {field}")
    if (not isinstance(receipt.get("commit"), str)
            or not re.fullmatch(r"[0-9a-f]{40}", receipt["commit"])
            or type(receipt.get("dirty")) is not bool):
        raise ValueError("Verify receipt requires commit and working-tree identity")
    if receipt.get("status") not in ("passed", "failed", "timeout", "skipped"):
        raise ValueError("Verify receipt requires a recognized status")

    routed = receipt.get("files")
    if not isinstance(routed, list) or any(not isinstance(path, str) or not path for path in routed):
        raise ValueError("Verify receipt requires routed test files")
    if len(set(routed)) != len(routed):
        raise ValueError("Verify receipt contains duplicate routes")

    execution = receipt.get("executed")
    if execution is None:
        executed = {}
    elif not isinstance(execution, dict) or not isinstance(execution.get("files"), dict):
        raise ValueError("Verify receipt contains invalid JUnit evidence")
    else:
        executed = {path: _counts(counts) for path, counts in execution["files"].items()}
        totals = {field: sum(row[field] for row in executed.values()) for field in COUNT_FIELDS}
        if _counts(execution) != totals:
            raise ValueError("aggregate and per-file execution counts differ")

    covered = sorted(path for path in routed if executed.get(path, {}).get("passed", 0)
                     or executed.get(path, {}).get("failed", 0))
    covered_set = set(covered)
    missing = sorted(path for path in routed if not executed.get(path, {}).get("tests", 0))
    skipped_only = sorted(set(routed) - covered_set - set(missing))
    unexpected = sorted(executed.keys() - set(routed))
    return {
        "source": {key: receipt[key] for key in ("chunk", "platform", "python", "commit",
                                                 "dirty", "status", "digest")},
        "coverage": {
            "complete": bool(routed) and len(covered) == len(routed) and not unexpected,
            "routed": sorted(routed),
            "covered": covered,
            "missing": missing,
            "skipped_only": skipped_only,
            "unexpected": unexpected,
            "junit_available": execution is not None,
        },
    }


def compare(baseline_receipt, candidate_receipt):
    baseline, candidate = coverage(baseline_receipt), coverage(candidate_receipt)
    before, after = baseline["source"], candidate["source"]
    differences = [field for field in ("chunk", "platform", "python") if before[field] != after[field]]
    if before["dirty"] or after["dirty"]:
        differences.append("dirty_working_tree")
    delta = None
    if not differences:
        old, new = baseline["coverage"], candidate["coverage"]
        delta = {
            "newly_routed": sorted(set(new["routed"]) - set(old["routed"])),
            "no_longer_routed": sorted(set(old["routed"]) - set(new["routed"])),
            "newly_covered": None,
            "no_longer_covered": None,
        }
        if old["junit_available"] and new["junit_available"]:
            delta["newly_covered"] = sorted(set(new["covered"]) - set(old["covered"]))
            delta["no_longer_covered"] = sorted(set(old["covered"]) - set(new["covered"]))
    return {"schema": COMPARE_SCHEMA, "baseline": baseline, "candidate": candidate,
            "cohort_differences": differences, "delta": delta}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args(argv)
    try:
        result = compare(read_receipt(args.baseline), read_receipt(args.candidate))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"coverage comparison failed: {exc}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
