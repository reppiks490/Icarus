"""Tests for ``icarus_engine.verify_evidence``.

The module answers questions the chunk runner used to answer from pytest's exit
code alone, so its tests are written against real JUnit XML shapes: a file whose
tests all skipped, a file that collected nothing, and a class-scoped case whose
``classname`` carries the module.
"""
from __future__ import annotations

from pathlib import Path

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
    path = tmp_path / "junit.xml"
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


def test_merging_reports_keeps_each_commands_files():
    first = {
        "tests": 1,
        "passed": 1,
        "skipped": 0,
        "failed": 0,
        "files": {
            "tests_engine/test_a.py": {"tests": 1, "passed": 1, "skipped": 0, "failed": 0}
        },
    }
    second = {
        "tests": 2,
        "passed": 1,
        "skipped": 1,
        "failed": 0,
        "files": {
            "tests_engine/test_b.py": {"tests": 2, "passed": 1, "skipped": 1, "failed": 0}
        },
    }
    merged = evidence.merge_executed([first, None, second])
    assert merged is not None
    assert merged["tests"] == 3
    assert merged["passed"] == 2
    assert merged["skipped"] == 1
    assert set(merged["files"]) == {"tests_engine/test_a.py", "tests_engine/test_b.py"}
    assert evidence.merge_executed([None, None]) is None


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
    assert "did not execute a passing test" in problem
    assert "2 skipped" in problem


def test_a_skipped_file_is_a_problem_even_when_a_sibling_passed():
    executed = {
        "tests": 2,
        "passed": 1,
        "skipped": 1,
        "failed": 0,
        "files": {
            "tests_engine/test_runs.py": {"tests": 1, "passed": 1, "skipped": 0, "failed": 0},
            "tests_engine/test_skips.py": {"tests": 1, "passed": 0, "skipped": 1, "failed": 0},
        },
    }
    problem = evidence.execution_problem(
        ["tests_engine/test_runs.py", "tests_engine/test_skips.py"], executed
    )
    assert problem is not None
    assert "tests_engine/test_skips.py" in problem
    assert "0 passed" in problem


def test_a_report_with_a_failed_test_is_a_problem():
    executed = {
        "tests": 2,
        "passed": 1,
        "skipped": 0,
        "failed": 1,
        "files": {
            "tests_engine/test_runs.py": {"tests": 2, "passed": 1, "skipped": 0, "failed": 1}
        },
    }
    problem = evidence.execution_problem(["tests_engine/test_runs.py"], executed)
    assert problem is not None
    assert "1 failed" in problem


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
