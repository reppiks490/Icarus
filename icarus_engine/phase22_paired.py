"""Compare the frozen Oracle ON and PRIOR policies on their common population.

From the Oracle checkout, write `python code/phase22_benchmark.py` stdout to
a local JSON file. From Icarus, run `python -m icarus_engine.phase22_paired FILE`.
The bounds describe these retrospective opportunities only.
"""

import argparse
import json
from fractions import Fraction
from pathlib import Path

from .blackbox_horizon import digest, paired_bounds


ORACLE_COMMIT = "cb897e02072a94ff6a847f1d84d229b33d190585"
# Canonical full rows from phase22_benchmark.evaluate(load()) at ORACLE_COMMIT.
# A partial export can omit registered dates without changing any retained row.
ROW_PINS = {
    "2026-09-22": "e9fcc2731078402c78377958723ced247062fb38f6d317659372120a035b808a",
    "2026-09-23": "e058fbf977acc1d66a9464299633a7c8155a004a8e3f736d5d4157bd89bdc7d5",
    "2026-09-24": "852a795796a768e2b3a079aa17a1ded26908c18d297ae9dc3dd0e32f05d2ac9a",
    "2026-09-25": "4c8bed3cb0d9260eb275fa64c8e3f55d946f8c179d00ec465e7d372f85e74888",
    "2026-10-06": "d71c038e9941ac9efb7f77bc7067399ea55f3728b0bb033460d7652ab47d766b",
    "2026-10-07": "95d13cb84e8261207a710f8b040b5a38c4655e227fc06d8c2a9dea309d452f71",
    "2026-10-08": "62afbff844bea50feb59127c6da124f32a12e459552218081750a6db16b925b4",
    "2026-10-09": "743d38c613caf7b6784533d1847a452bf7c5b5573ef25e0dee8e51d2af094d44",
}
POLICIES = ("ON", "PRIOR")
SIDES = ("high", "low")
THRESHOLD_POINTS = 4


def date_set(report, field):
    dates = report.get(field)
    if not isinstance(dates, list) or not all(isinstance(date, str) for date in dates):
        raise ValueError(f"{field} must be a list of dates")
    if len(dates) != len(set(dates)):
        raise ValueError(f"duplicate entry in {field}")
    return set(dates)


def verified_rows(report):
    if not isinstance(report, dict) or report.get("status") != "retrospective_aggregate_falsification":
        raise ValueError("expected the Phase XXII retrospective detail export")
    scored = date_set(report, "scored_dates")
    missing = date_set(report, "missing_dates")
    if scored & missing or scored | missing != set(ROW_PINS):
        raise ValueError("scored and missing dates must partition the frozen population")
    details = report.get("details")
    if not isinstance(details, list) or len(details) != len(scored):
        raise ValueError("one detail row is required per scored date")
    rows = {}
    for row in details:
        date = row.get("date") if isinstance(row, dict) else None
        if not isinstance(date, str) or date not in scored or date in rows:
            raise ValueError("unexpected or duplicate detail date")
        if digest(row) != ROW_PINS[date]:
            raise ValueError(f"{date} differs from the pinned Oracle fixture")
        rows[date] = row
    return rows


def compare(report):
    rows = verified_rows(report)
    outcomes = []
    total_errors = {policy: Fraction(0) for policy in POLICIES}
    for date in ROW_PINS:
        for index, side in enumerate(SIDES):
            key = f"{date}-{side}"
            if date not in rows:
                outcomes.append([key, None, None])
                continue
            row = rows[date]
            actual = Fraction(str(row["actual"][index]))
            correct = []
            for policy in POLICIES:
                prediction = Fraction(str(row["predictions"][policy][index]))
                error = abs(prediction - actual)
                total_errors[policy] += error
                correct.append(int(error <= THRESHOLD_POINTS))
            outcomes.append([key, *correct])
    bounds = paired_bounds(outcomes, digest(outcomes))
    observed = bounds["paired"]
    return {
        "schema": "icarus-phase22-paired-v1",
        "evidence_grade": "FROZEN_RETROSPECTIVE_BENCHMARK",
        "source_commit": ORACLE_COMMIT,
        "candidate": POLICIES[0], "rival": POLICIES[1],
        "absolute_error_threshold_points_inclusive": THRESHOLD_POINTS,
        "rows_id_candidate_rival": outcomes,
        "missing_dates": [date for date in ROW_PINS if date not in rows],
        "paired_correctness_advantage": bounds,
        "observed_mae_points": {
            policy: str(total / observed) if observed else None
            for policy, total in total_errors.items()
        },
        "forecast_issue_time_authenticated": False,
        "execution_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark", type=Path)
    args = parser.parse_args()
    try:
        with args.benchmark.open("rb") as source:
            raw = source.read(65_537)
        if len(raw) > 65_536:
            raise ValueError("input exceeds 64 KiB")
        result = compare(json.loads(raw))
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"invalid benchmark: {exc}\n")
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
