"""Tests for ``icarus_engine.verify_evidence``.

The module answers questions the chunk runner used to answer from pytest's exit
code alone, so its tests are written against real JUnit XML shapes: a file whose
tests all skipped, a file that collected nothing, and a class-scoped case whose
``classname`` carries the module.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from icarus_engine import verify_evidence as evidence

JUNIT = """<?xml version="1.0" encoding="utf-8"?><testsuites name="pytest tests">
<testsuite name="pytest" errors="0" failures="0" skipped="1" tests="2">
<testcase classname="tests_engine.test_runs" name="test_ok" time="0.000" />
<testcase classname="tests_engine.test_runs" name="test_skipped" time="0.000">
<skipped type="pytest.skip" message="not today" /></testcase>
</testsuite></testsuites>"""

CLASS_SCOPED = """<?xml version="1.0" encoding="utf-8"?><testsuites>
<testsuite name="pytest" tests="1">
<testcase classname="tests_engine.test_grouped.TestThing" name="test_in_class" />
</testsuite></testsuites>"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / evidence.JUNIT_NAME
    path.write_text(text, encoding="utf-8")
    return path


def test_it_counts_what_ran_per_file(tmp_path):
    known = ["tests_engine/test_runs.py"]
    executed = evidence.executed_from_junit(_write(tmp_path, JUNIT), known)
    assert executed is not None
    assert executed["tests"] == 2
    assert executed["passed"] == 1
    assert executed["skipped"] == 1
    assert executed["files"]["tests_engine/test_runs.py"] == {
        "tests": 2,
        "passed": 1,
        "skipped": 1,
        "failed": 0,
    }


def test_a_class_scoped_case_lands_on_its_module(tmp_path):
    known = ["tests_engine/test_grouped.py"]
    executed = evidence.executed_from_junit(_write(tmp_path, CLASS_SCOPED), known)
    assert executed is not None
    assert list(executed["files"]) == ["tests_engine/test_grouped.py"]
    assert executed["passed"] == 1


def test_a_file_attribute_wins_and_is_normalised(tmp_path):
    assert evidence.file_for("whatever", "tests_engine\\test_x.py", []) == "tests_engine/test_x.py"
    assert evidence.file_for("tests_engine.test_x.TestY", None, ["tests_engine/test_x.py"]) == "tests_engine/test_x.py"
    assert evidence.file_for("", None, []) == ""


def test_no_report_is_not_evidence(tmp_path):
    assert evidence.executed_from_junit(tmp_path / "missing.xml", []) is None
    broken = tmp_path / "broken.xml"
    broken.write_text("<not-xml", encoding="utf-8")
    assert evidence.executed_from_junit(broken, []) is None


def test_a_claimed_file_that_executed_nothing_is_a_problem():
    executed = {
        "tests": 1,
        "passed": 1,
        "skipped": 0,
        "failed": 0,
        "files": {"tests_engine/test_runs.py": {"tests": 1, "passed": 1, "skipped": 0, "failed": 0}},
    }
    problem = evidence.execution_problem(
        ["tests_engine/test_empty.py", "tests_engine/test_runs.py"], executed
    )
    assert problem is not None and "tests_engine/test_empty.py" in problem


def test_a_chunk_where_every_test_skips_is_a_problem():
    executed = {
        "tests": 2,
        "passed": 0,
        "skipped": 2,
        "failed": 0,
        "files": {"tests_engine/test_skips.py": {"tests": 2, "passed": 0, "skipped": 2, "failed": 0}},
    }
    problem = evidence.execution_problem(["tests_engine/test_skips.py"], executed)
    assert problem is not None
    assert "no test executed" in problem
    assert "2 skipped" in problem


def test_a_chunk_that_really_ran_has_no_problem():
    executed = {
        "tests": 3,
        "passed": 2,
        "skipped": 1,
        "failed": 0,
        "files": {"tests_engine/test_runs.py": {"tests": 3, "passed": 2, "skipped": 1, "failed": 0}},
    }
    assert evidence.execution_problem(["tests_engine/test_runs.py"], executed) is None


def test_a_missing_report_refuses_to_book_a_pass():
    problem = evidence.execution_problem(["tests_engine/test_runs.py"], None)
    assert problem is not None and "JUnit report" in problem


def test_a_command_must_name_every_claimed_file():
    files = ["tests_engine/test_a.py", "tests_engine/test_b.py"]
    partial = [{"argv": ["python", "-m", "pytest", "tests_engine/test_a.py"]}]
    assert evidence.unrecorded_files(files, partial) == ["tests_engine/test_b.py"]
    complete = [{"argv": ["python", "-m", "pytest", *files]}]
    assert evidence.unrecorded_files(files, complete) == []
    # A command with no argv names nothing, so it backs nothing.
    assert evidence.unrecorded_files(files, [{"status": "passed"}]) == sorted(files)


def _execution(*, passed=1, skipped=0, failed=0):
    row = {"tests": passed + skipped + failed, "passed": passed, "skipped": skipped, "failed": failed}
    return {**row, "files": {"tests_engine/test_runs.py": dict(row)}}


def test_a_passing_case_does_not_hide_a_recorded_failure():
    problem = evidence.execution_problem(
        ["tests_engine/test_runs.py"], _execution(passed=1, failed=1)
    )
    assert problem is not None and "failed" in problem


@pytest.mark.parametrize("bad_count", [True, -1, 1.0, "1", None])
@pytest.mark.parametrize("location", ["total", "file"])
def test_execution_counts_must_be_nonnegative_integers(bad_count, location):
    executed = _execution()
    target = executed if location == "total" else executed["files"]["tests_engine/test_runs.py"]
    target["passed"] = bad_count

    problem = evidence.execution_problem(["tests_engine/test_runs.py"], executed)

    assert problem is not None and "count" in problem


def test_execution_counts_must_balance_within_each_file():
    executed = _execution()
    executed["tests"] = 2
    executed["files"]["tests_engine/test_runs.py"]["tests"] = 2

    problem = evidence.execution_problem(["tests_engine/test_runs.py"], executed)

    assert problem is not None and "count" in problem


def test_execution_totals_must_equal_the_file_counts():
    executed = _execution()
    executed.update(tests=2, passed=2)

    problem = evidence.execution_problem(["tests_engine/test_runs.py"], executed)

    assert problem is not None and "count" in problem


@pytest.mark.parametrize("files", [None, [], {"tests_engine/test_runs.py": None}])
def test_malformed_file_evidence_cannot_pass(files):
    executed = _execution()
    executed["files"] = files

    assert evidence.execution_problem(["tests_engine/test_runs.py"], executed) is not None


def test_a_zero_case_file_cannot_claim_execution():
    executed = _execution()
    executed["files"]["tests_engine/test_empty.py"] = dict(tests=0, passed=0, skipped=0, failed=0)

    problem = evidence.execution_problem(
        ["tests_engine/test_runs.py", "tests_engine/test_empty.py"], executed
    )

    assert problem is not None and "test_empty.py" in problem


def test_a_junit_error_takes_precedence_over_a_skip(tmp_path):
    report = '<testsuite><testcase classname="tests_engine.test_runs" name="test_teardown">' \
        '<skipped/><error message="teardown failed"/></testcase></testsuite>'

    executed = evidence.executed_from_junit(_write(tmp_path, report), ["tests_engine/test_runs.py"])

    assert executed is not None
    assert executed["failed"] == 1
    assert executed["skipped"] == 0


def test_an_unmapped_junit_case_cannot_disappear_from_the_evidence(tmp_path):
    report = '<testsuite><testcase classname="tests_engine.test_runs" name="test_ok"/>' \
        '<testcase name="unmapped"><failure/></testcase></testsuite>'
    executed = evidence.executed_from_junit(_write(tmp_path, report), ["tests_engine/test_runs.py"])

    assert executed is not None
    assert executed["tests"] == 2
    assert evidence.execution_problem(["tests_engine/test_runs.py"], executed) is not None


def test_a_pass_in_an_unclaimed_file_cannot_cover_an_all_skipped_claim():
    executed = _execution(passed=0, skipped=1)
    executed["files"]["tests_engine/test_other.py"] = dict(tests=1, passed=1, skipped=0, failed=0)
    executed.update(tests=2, passed=1)

    problem = evidence.execution_problem(["tests_engine/test_runs.py"], executed)

    assert problem is not None and "unclaimed" in problem
