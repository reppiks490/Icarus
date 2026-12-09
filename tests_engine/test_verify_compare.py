"""B19/I47: supplied execution coverage stays revision- and environment-qualified."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from icarus_engine import verify_compare
from icarus_engine.verify import SCHEMA, write_receipt

ROOT = Path(__file__).resolve().parents[1]
A = "tests_engine/test_a.py"
B = "tests_engine/test_b.py"


def _part(directory, *, files=(A,), chunk="engine", revision="a" * 40,
          platform="Linux-fixture", python="3.12.0", filename=None, **overrides):
    rows = {name: dict(tests=1, passed=1, skipped=0, failed=0) for name in files}
    payload = {
        "schema": SCHEMA, "chunk": chunk, "commit": revision, "dirty": False,
        "platform": platform, "python": python, "files": list(files),
        "status": "passed", "exit_code": 0,
        "commands": [{"label": "pytest", "argv": ["python", "-m", "pytest", *files],
                      "status": "passed", "exit_code": 0}],
        "executed": dict(tests=len(rows), passed=len(rows), skipped=0, failed=0, files=rows),
    }
    payload.update(overrides)
    path = directory / (filename or f"receipt-{chunk}.json")
    write_receipt(path, payload)
    return path


def _runs(tmp_path, **candidate):
    left, right = tmp_path / "baseline", tmp_path / "candidate"
    _part(left)
    _part(right, **candidate)
    return left, right


def test_comparison_joins_source_revisions_without_claiming_full_verification(tmp_path):
    left, right = _runs(tmp_path, revision="b" * 40)

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 0
    assert report["scope"] == "supplied_chunk_receipts"
    assert report["full_suite_verified"] is False
    cohort = report["cohorts"][0]
    assert cohort["baseline"]["revisions"] == ["a" * 40]
    assert cohort["candidate"]["revisions"] == ["b" * 40]
    assert cohort["candidate"]["counts"]["passed"] == 1
    assert cohort["candidate"]["executed_file_counts"][A]["passed"] == 1
    assert cohort["changes"]["no_longer_covered_files"] == []
    assert cohort["changes"]["count_delta"] == dict(tests=0, passed=0, skipped=0, failed=0)
    assert verify_compare.compare_runs(left, right) == report


def test_an_omitted_execution_file_cannot_appear_covered(tmp_path):
    left, right = _runs(tmp_path)
    _part(left, files=(A, B))
    _part(right, files=(A, B), executed=dict(
        tests=1, passed=1, skipped=0, failed=0,
        files={A: dict(tests=1, passed=1, skipped=0, failed=0)},
    ))

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 1
    assert report["supplied_coverage_complete"] is False
    candidate = report["cohorts"][0]["candidate"]
    assert not candidate["claimed_scope_fully_executed"]
    assert B in candidate["uncovered_files"]
    assert candidate["counts"] is None


def test_a_file_removed_from_the_claims_requires_review(tmp_path):
    left, right = _runs(tmp_path)
    _part(left, files=(A, B))

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 1
    assert report["cohorts"][0]["changes"]["removed_claimed_files"] == [B]
    assert not report["supplied_coverage_complete"]


def test_count_changes_remain_visible_even_when_the_same_file_is_covered(tmp_path):
    left, right = _runs(tmp_path, executed=dict(
        tests=2, passed=2, skipped=0, failed=0,
        files={A: dict(tests=2, passed=2, skipped=0, failed=0)},
    ))

    report = verify_compare.compare_runs(left, right)

    assert report["cohorts"][0]["changes"]["count_delta"] == dict(tests=1, passed=1, skipped=0, failed=0)
    assert report["full_suite_verified"] is False


@pytest.mark.parametrize("difference", [{"platform": "Windows-fixture"}, {"python": "3.13.0"}])
def test_different_environments_remain_separate_cohorts(tmp_path, difference):
    left, right = _runs(tmp_path, **difference)

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 0
    assert len(report["cohorts"]) == 2
    assert report["cross_environment_comparison"] is False
    for cohort in report["cohorts"]:
        assert cohort["comparison"] == "separate_environment"
        assert cohort["changes"] is None
        assert (cohort["baseline"] is None) != (cohort["candidate"] is None)


def test_changed_receipt_bytes_cannot_keep_the_old_digest(tmp_path):
    left, right = _runs(tmp_path)
    path = right / "receipt-engine.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["commit"] = "b" * 40
    path.write_text(json.dumps(payload), encoding="utf-8")

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 1
    assert any("digest" in problem for problem in report["problems"])
    assert report["cohorts"][0]["candidate"]["covered_files"] == []


@pytest.mark.parametrize("bad_count", [True, -1, "1"])
def test_digest_valid_but_invalid_counts_do_not_pass(tmp_path, bad_count):
    left, right = _runs(tmp_path, executed=dict(
        tests=1, passed=bad_count, skipped=0, failed=0,
        files={A: dict(tests=1, passed=1, skipped=0, failed=0)},
    ))

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 1
    assert not report["supplied_coverage_complete"]


def test_passed_status_cannot_hide_a_failed_recorded_command(tmp_path):
    left, right = _runs(tmp_path, commands=[{
        "argv": ["python", "-m", "pytest", A], "status": "failed", "exit_code": 1,
    }])

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 1
    assert any("commands" in problem for problem in report["problems"])


def test_a_skipped_only_file_stays_visible_as_unexecuted(tmp_path):
    left, right = _runs(tmp_path)
    _part(left, files=(A, B))
    _part(right, files=(A, B), executed=dict(
        tests=2, passed=1, skipped=1, failed=0,
        files={A: dict(tests=1, passed=1, skipped=0, failed=0),
               B: dict(tests=1, passed=0, skipped=1, failed=0)},
    ))

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 1
    candidate = report["cohorts"][0]["candidate"]
    assert candidate["covered_files"] == [A]
    assert candidate["uncovered_files"] == [B]
    assert candidate["counts"]["skipped"] == 1


def test_mixed_revisions_cannot_form_a_single_verified_run(tmp_path):
    left, right = _runs(tmp_path)
    _part(right, files=(B,), chunk="workspace", revision="b" * 40)

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 1
    assert any("mixes source revisions" in problem for problem in report["problems"])
    assert not report["cohorts"][0]["candidate"]["claimed_scope_fully_executed"]


def test_duplicate_chunk_receipts_are_not_summed_as_extra_evidence(tmp_path):
    left, right = _runs(tmp_path)
    _part(right, filename="receipt-duplicate.json")

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 1
    assert any("duplicate chunk" in problem for problem in report["problems"])
    assert report["cohorts"][0]["candidate"]["counts"] is None


def test_dirty_revision_is_explicit_and_never_becomes_release_evidence(tmp_path):
    left, right = _runs(tmp_path, dirty=True)

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 0
    assert report["cohorts"][0]["candidate"]["dirty"] is True
    assert report["full_suite_verified"] is False


@pytest.mark.parametrize("github_sha", ["b" * 40, "a" * 7, True])
def test_contradictory_or_malformed_ci_revision_cannot_qualify_coverage(tmp_path, github_sha):
    left, right = _runs(tmp_path, github_sha=github_sha)

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 1
    assert report["supplied_coverage_complete"] is False
    assert any("GITHUB_SHA" in problem for problem in report["problems"])


@pytest.mark.parametrize("github_sha", [None, "", "a" * 40])
def test_matching_or_absent_ci_revision_is_preserved_without_invention(tmp_path, github_sha):
    left, right = _runs(tmp_path, github_sha=github_sha)

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 0
    assert report["runs"][1]["receipts"][0]["github_sha"] == github_sha


def test_non_pytest_skips_are_reported_without_becoming_test_coverage(tmp_path):
    left, right = _runs(tmp_path)
    _part(right, files=(), chunk="integrity", status="skipped", skip_reason="optional prerequisite absent",
          commands=[], executed=None)

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 0
    records = report["runs"][1]["receipts"]
    skipped = next(row for row in records if row["chunk"] == "integrity")
    assert skipped["status"] == "skipped"
    assert skipped["coverage_kind"] == "non_pytest"
    assert skipped["counts"] is None


@pytest.mark.parametrize("bad_json", ["{", "[]", '{"chunk":"engine","chunk":"core"}',
                                      '{"n":NaN}', '{"nested":{"unused":1e9999}}'])
def test_malformed_or_ambiguous_json_is_an_input_error(tmp_path, bad_json):
    left, right = _runs(tmp_path)
    (right / "receipt-engine.json").write_text(bad_json, encoding="utf-8")

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 2
    assert report["input_errors"]
    assert not report["supplied_coverage_complete"]


def test_a_missing_directory_is_an_input_error(tmp_path):
    left, right = _runs(tmp_path)

    report = verify_compare.compare_runs(left, right / "missing")

    assert report["exit_code"] == 2
    assert report["input_errors"]


def test_oversized_receipts_are_rejected_before_decoding(tmp_path, monkeypatch):
    left, right = _runs(tmp_path)
    monkeypatch.setattr(verify_compare, "MAX_RECEIPT_BYTES", 10)

    report = verify_compare.compare_runs(left, right)

    assert report["exit_code"] == 2
    assert all("exceeds" in problem for problem in report["input_errors"])


def test_cli_writes_the_actual_comparison_and_propagates_incomplete_coverage(tmp_path):
    left, right = _runs(tmp_path, executed=None)
    out = tmp_path / "comparison.json"

    done = subprocess.run(
        [sys.executable, "-m", "icarus_engine.verify_compare", str(left), str(right), "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )

    assert done.returncode == 1, done.stderr
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["schema"] == verify_compare.COMPARISON_SCHEMA
    assert report["exit_code"] == 1
    assert report["full_suite_verified"] is False


@pytest.mark.parametrize("malformed", [False, True])
def test_cli_never_overwrites_an_input_receipt(tmp_path, malformed):
    left, right = _runs(tmp_path)
    out = right / "receipt-engine.json"
    if malformed:
        out.write_text("{broken", encoding="utf-8")
    original = out.read_bytes()

    done = subprocess.run(
        [sys.executable, "-m", "icarus_engine.verify_compare", str(left), str(right), "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )

    assert done.returncode == 2
    assert out.read_bytes() == original
    assert "overwrite" in done.stderr


def test_cli_never_overwrites_an_input_through_a_hard_link(tmp_path):
    left, right = _runs(tmp_path)
    source = right / "receipt-engine.json"
    out = tmp_path / "comparison.json"
    try:
        out.hardlink_to(source)
    except OSError as exc:
        pytest.skip(f"hard links unavailable in this temporary filesystem: {exc}")
    original = source.read_bytes()

    done = subprocess.run(
        [sys.executable, "-m", "icarus_engine.verify_compare", str(left), str(right), "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )

    assert done.returncode == 2
    assert source.read_bytes() == original
    assert out.read_bytes() == original
    assert "overwrite" in done.stderr
