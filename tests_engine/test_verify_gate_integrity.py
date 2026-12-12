"""Tests for the ways the verifier could report a pass it did not observe.

Three separate lies the gate could tell, each pinned by a test:

* a chunk claiming a file whose tests never ran, or where every test skipped,
  reported ``passed`` because the status came from pytest's exit code alone;
* an assembled receipt whose recorded command names fewer files than the chunk
  claims, so coverage is asserted by a field nothing cross-checked;
* a test file nested one directory down, invisible to routing and to the audit
  that exists to make unrouted tests visible.
"""
from __future__ import annotations

from datetime import date

import pytest

from icarus_engine import verify
from icarus_engine.verify import (
    CHUNKS,
    SCHEMA,
    Chunk,
    _preflight,
    assemble,
    audit_routing,
    discover_test_files,
    receipt_path,
    run_chunk,
    write_receipt,
)

DOCSTRING = '"""a module."""\n'


def _write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _probe_chunk(name="probe"):
    return Chunk(name=name, description="probe", timeout_s=180, kind="pytest", patterns=("tests_engine/test_*.py",))


def _run(root, files, tmp_path, name="probe"):
    return run_chunk(_probe_chunk(name), root, tmp_path / "receipts", files=files, echo=False)


# --------------------------------------------------------------------------- #552


def test_a_claimed_file_that_collects_nothing_does_not_pass(tmp_path):
    """pytest exits 0 when one claimed file has tests and another has none."""
    root = tmp_path / "tree"
    _write(root, "tests_engine/test_runs.py", DOCSTRING + "def test_ok():\n    assert True\n")
    _write(root, "tests_engine/test_empty.py", DOCSTRING + "# no test functions here\n")
    files = ["tests_engine/test_empty.py", "tests_engine/test_runs.py"]

    receipt = _run(root, files, tmp_path)

    assert receipt["status"] == "failed", receipt.get("failure_reason")
    assert "tests_engine/test_empty.py" in (receipt["failure_reason"] or "")


def test_a_chunk_where_every_test_skips_does_not_pass(tmp_path):
    root = tmp_path / "tree"
    _write(
        root,
        "tests_engine/test_skips.py",
        DOCSTRING
        + "import pytest\n\n"
        + "@pytest.mark.skip(reason='not today')\ndef test_a():\n    assert True\n\n"
        + "@pytest.mark.xfail(reason='known')\ndef test_b():\n    assert False\n",
    )
    files = ["tests_engine/test_skips.py"]

    receipt = _run(root, files, tmp_path)

    assert receipt["status"] == "failed", receipt.get("failure_reason")
    assert "executed" in (receipt["failure_reason"] or "") or "skipped" in (receipt["failure_reason"] or "")


def test_a_chunk_that_really_runs_its_tests_still_passes(tmp_path):
    """The guard must not turn an honest chunk red."""
    root = tmp_path / "tree"
    _write(root, "tests_engine/test_real.py", DOCSTRING + "def test_ok():\n    assert True\n")
    files = ["tests_engine/test_real.py"]

    receipt = _run(root, files, tmp_path)

    assert receipt["status"] == "passed", receipt.get("failure_reason")
    assert receipt["executed"]["passed"] == 1
    assert receipt["executed"]["files"]["tests_engine/test_real.py"]["tests"] == 1


def test_a_mixed_chunk_rejects_a_claimed_file_with_only_skips(tmp_path):
    root = tmp_path / "tree"
    skipped_file = "tests_engine/test_skipped.py"
    passed_file = "tests_engine/test_passed.py"
    _write(
        root,
        skipped_file,
        DOCSTRING
        + "import pytest\n\n"
        + "@pytest.mark.skip(reason='not today')\ndef test_skipped():\n    assert True\n",
    )
    _write(root, passed_file, DOCSTRING + "def test_passed():\n    assert True\n")

    receipt = _run(root, [skipped_file, passed_file], tmp_path)

    assert receipt["status"] == "failed", receipt.get("failure_reason")
    assert skipped_file in (receipt["failure_reason"] or "")
    assert "no passing tests" in (receipt["failure_reason"] or "")


# --------------------------------------------------------------------------- #553
# --------------------------------------------------------------------------- #551


def _part(directory, name, **overrides):
    payload = {
        "schema": SCHEMA,
        "chunk": name,
        "description": "probe",
        "optional": False,
        "commit": "a" * 40,
        "ref": "main",
        "dirty": False,
        "github_sha": None,
        "python": "3.11.0",
        "platform": "linux",
        "started_at": "2026-01-01T00:00:00Z",
        "finished_at": "2026-01-01T00:00:01Z",
        "budget_s": 60,
        "files": [],
        "commands": [],
        "status": "passed",
        "exit_code": 0,
        "duration_s": 0.1,
        "skip_reason": None,
        "failure_reason": None,
        "optional_until": None,
        "tmp_dir": None,
    }
    payload.update(overrides)
    write_receipt(receipt_path(directory, name), payload)


def _assembled(tmp_path, **overrides):
    directory = tmp_path / "receipts"
    _part(directory, "probe", **overrides)
    return assemble(directory, None, chunks=(_probe_chunk(),), require_commit=True)


@pytest.mark.parametrize("files", [None, False, 1, [], [1], "test.py"])
def test_invalid_or_empty_pytest_claim_fails_with_a_structured_summary(tmp_path, files):
    code, assembled = _assembled(tmp_path, files=files)
    assert code == 1
    assert assembled["chunks"][0]["files"] == 0
    assert any("file" in problem for problem in assembled["verdict"]["problems"])


@pytest.mark.parametrize("name", ["probe", verify.CATCH_ALL])
def test_missing_pytest_file_list_is_never_a_valid_empty_claim(tmp_path, name):
    directory = tmp_path / "receipts"
    _part(directory, name)
    path = receipt_path(directory, name)
    payload = verify.read_receipt(path)
    del payload["files"]
    write_receipt(path, payload)
    code, assembled = assemble(directory, None, chunks=(_probe_chunk(name),), require_commit=True)
    assert code == 1
    assert any("malformed claimed file list" in p for p in assembled["verdict"]["problems"])


def test_empty_catch_all_list_can_pass(tmp_path):
    directory = tmp_path / "receipts"
    _part(directory, verify.CATCH_ALL, files=[])
    code, assembled = assemble(directory, None, chunks=(_probe_chunk(verify.CATCH_ALL),), require_commit=True)
    assert code == 0, assembled["verdict"]["problems"]


def test_all_clean_receipts_aggregate_dirty_to_false(tmp_path):
    directory = tmp_path / "receipts"
    chunk = Chunk(name="probe", description="probe", timeout_s=180, kind="commands")
    _part(directory, "probe", dirty=False)

    code, assembled = assemble(directory, None, chunks=(chunk,), require_commit=True)

    assert code == 0, assembled["verdict"]["problems"]
    assert assembled["dirty"] is False


def test_a_pass_whose_command_omits_a_claimed_file_is_rejected(tmp_path):
    files = ["tests_engine/test_a.py", "tests_engine/test_b.py"]
    argv = ["python", "-m", "pytest", "tests_engine/test_a.py"]

    code, assembled = _assembled(
        tmp_path,
        files=files,
        commands=[{"label": "pytest", "argv": argv, "status": "passed", "exit_code": 0}],
    )

    assert code == 1
    assert any("test_b.py" in problem for problem in assembled["verdict"]["problems"]), assembled["verdict"]["problems"]


def test_a_pass_with_command_coverage_but_no_executed_evidence_is_rejected(tmp_path):
    files = ["tests_engine/test_a.py", "tests_engine/test_b.py"]
    argv = ["python", "-m", "pytest", *files]

    code, assembled = _assembled(
        tmp_path,
        files=files,
        commands=[{"label": "pytest", "argv": argv, "status": "passed", "exit_code": 0}],
    )

    assert code == 1
    assert any("no JUnit report" in problem for problem in assembled["verdict"]["problems"])


def test_a_pass_whose_command_names_every_claimed_file_is_accepted(tmp_path):
    files = ["tests_engine/test_a.py", "tests_engine/test_b.py"]
    argv = ["python", "-m", "pytest", *files]
    executed = {
        "tests": 2,
        "passed": 2,
        "skipped": 0,
        "failed": 0,
        "files": {
            name: {"tests": 1, "passed": 1, "skipped": 0, "failed": 0}
            for name in files
        },
    }

    code, assembled = _assembled(
        tmp_path,
        files=files,
        commands=[{"label": "pytest", "argv": argv, "status": "passed", "exit_code": 0}],
        executed=executed,
    )

    assert code == 0, assembled["verdict"]["problems"]


def test_inconsistent_junit_aggregate_counts_are_rejected(tmp_path):
    files = ["tests_engine/test_a.py", "tests_engine/test_b.py"]
    argv = ["python", "-m", "pytest", *files]
    executed = {
        "tests": 3,
        "passed": 2,
        "skipped": 0,
        "failed": 0,
        "files": {
            name: {"tests": 1, "passed": 1, "skipped": 0, "failed": 0}
            for name in files
        },
    }

    code, assembled = _assembled(
        tmp_path,
        files=files,
        commands=[{"label": "pytest", "argv": argv, "status": "passed", "exit_code": 0}],
        executed=executed,
    )

    assert code == 1
    assert any("aggregate counts disagree" in problem for problem in assembled["verdict"]["problems"])


def test_a_command_with_no_argv_cannot_back_a_claim(tmp_path):
    """A receipt that names no argv backs nothing, even when it says it passed."""
    files = ["tests_engine/test_a.py"]

    code, assembled = _assembled(
        tmp_path,
        files=files,
        commands=[{"label": "pytest", "status": "passed", "exit_code": 0}],
    )

    assert code == 1
    assert any("never named" in problem for problem in assembled["verdict"]["problems"]), (
        assembled["verdict"]["problems"]
    )


def test_a_part_whose_github_sha_disagrees_with_its_commit_is_rejected(tmp_path):
    code, assembled = _assembled(tmp_path, commit="a" * 40, github_sha="b" * 40)

    assert code == 1
    assert any("github" in problem.lower() or "sha" in problem.lower() for problem in assembled["verdict"]["problems"]), (
        assembled["verdict"]["problems"]
    )


def test_a_part_whose_github_sha_matches_its_commit_is_accepted(tmp_path):
    directory = tmp_path / "receipts"
    _part(directory, "probe", commit="a" * 40, github_sha="a" * 40)
    chunk = Chunk(name="probe", description="probe", timeout_s=180, kind="commands")
    code, assembled = assemble(directory, None, chunks=(chunk,), require_commit=True)

    assert code == 0, assembled["verdict"]["problems"]


# --------------------------------------------------------------------------- #554


def test_a_nested_test_file_is_discovered(tmp_path):
    root = tmp_path / "tree"
    _write(root, "tests_engine/test_top.py", DOCSTRING)
    _write(root, "tests_engine/regressions/test_nested_probe.py", DOCSTRING)

    found = discover_test_files(root)

    assert "tests_engine/test_top.py" in found
    assert "tests_engine/regressions/test_nested_probe.py" in found, found


def test_a_nested_test_file_is_reported_as_unclaimed(tmp_path):
    root = tmp_path / "tree"
    _write(root, "tests_engine/test_top.py", DOCSTRING)
    _write(root, "tests_engine/regressions/test_nested_probe.py", DOCSTRING)

    problems = audit_routing(CHUNKS, discover_test_files(root))

    assert any("test_nested_probe.py" in problem for problem in problems), problems


# --------------------------------------------------------------------------- #550


def test_the_expired_skip_message_names_the_run_date(monkeypatch, tmp_path):
    """The old message pinned 2026-12-31 forever, so it read as stale from January."""
    monkeypatch.setattr(
        verify, "_git", lambda *args: "true" if "--is-shallow-repository" in args else None
    )
    chunk = next(c for c in CHUNKS if c.name == "handoffs")

    _, failure = _preflight(chunk, tmp_path, today=date(2027, 1, 14))

    assert "2027-01-14" in failure
    assert "2026-12-31" not in failure
