"""Five more ways the verifier's report could disagree with what happened.

Each test pins one defect from the #568-#572 family: a shared JUnit path that
lets one command's evidence replace another's, a budget-exhausted chunk that
records ``exit_code: 0``, a catch-all that books a pass having run nothing, a
receipt written non-atomically and read back as a traceback, and a tree
reported clean when git itself never answered.
"""
from __future__ import annotations

import json

import pytest

from icarus_engine import verify
from icarus_engine.verify import (
    CATCH_ALL,
    SCHEMA,
    Chunk,
    Command,
    assemble,
    git_state,
    read_receipt,
    receipt_path,
    run_chunk,
    write_receipt,
)

DOCSTRING = '"""a module."""\n'


def _write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _probe(timeout_s=180, name="probe"):
    return Chunk(
        name=name,
        description="probe",
        timeout_s=timeout_s,
        kind="pytest",
        patterns=("tests_engine/test_*.py",),
    )


def _run(root, chunk, files, tmp_path):
    return run_chunk(chunk, root, tmp_path / "receipts", files=files, echo=False)


# --------------------------------------------------------------------------- #569


def test_a_chunk_that_runs_out_of_budget_does_not_record_exit_code_zero(tmp_path):
    root = tmp_path / "tree"
    _write(root, "tests_engine/test_ok.py", DOCSTRING + "def test_ok():\n    assert True\n")

    receipt = _run(root, _probe(timeout_s=0), ["tests_engine/test_ok.py"], tmp_path)

    assert receipt["status"] == "timeout", receipt
    assert receipt["exit_code"] is None, receipt["exit_code"]
    assert "budget" in (receipt["failure_reason"] or "").lower(), receipt["failure_reason"]


# --------------------------------------------------------------------------- #568


def test_two_pytest_commands_do_not_replace_each_others_evidence(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    _write(root, "tests_engine/test_a.py", DOCSTRING + "def test_a():\n    assert True\n")
    _write(root, "tests_engine/test_b.py", DOCSTRING + "def test_b():\n    assert True\n")
    files = ["tests_engine/test_a.py", "tests_engine/test_b.py"]

    def two_commands(self, routed):
        return tuple(
            Command(
                "pytest",
                (verify.PYTHON, "-m", "pytest", f"--junitxml={{tmp}}/{verify.JUNIT_NAME}", name),
            )
            for name in files
        )

    monkeypatch.setattr(Chunk, "test_commands", two_commands)

    receipt = _run(root, _probe(), files, tmp_path)

    assert receipt["status"] == "passed", receipt.get("failure_reason")
    assert set(receipt["executed"]["files"]) == set(files), receipt["executed"]["files"]


# --------------------------------------------------------------------------- #571


def test_a_truncated_receipt_names_the_file_instead_of_a_traceback(tmp_path):
    path = tmp_path / "probe.json"
    path.write_text('{"chunk": "probe",', encoding="utf-8")

    with pytest.raises(ValueError) as caught:
        read_receipt(path)

    assert "probe.json" in str(caught.value)
    assert not isinstance(caught.value, json.JSONDecodeError)


def test_a_receipt_is_written_atomically(tmp_path):
    path = tmp_path / "probe.json"

    write_receipt(path, {"chunk": "probe"})

    assert json.loads(path.read_text(encoding="utf-8"))["chunk"] == "probe"
    assert list(tmp_path.glob("*.tmp")) == []
    assert list(tmp_path.glob(".*probe.json*")) == []


# --------------------------------------------------------------------------- #572


def test_git_state_does_not_call_an_unobserved_tree_clean(tmp_path, monkeypatch):
    monkeypatch.setattr(verify, "_git", lambda *args: None)

    state = git_state(tmp_path)

    assert state["dirty"] is None, state


def test_a_receipt_that_never_observed_cleanliness_is_rejected(tmp_path):
    directory = tmp_path / "receipts"
    payload = {
        "schema": SCHEMA,
        "chunk": "probe",
        "description": "probe",
        "optional": False,
        "commit": "a" * 40,
        "ref": "main",
        "dirty": None,
        "github_sha": "a" * 40,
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
    write_receipt(receipt_path(directory, "probe"), payload)

    code, assembled = assemble(directory, None, chunks=(_probe(),), require_commit=True)

    assert code == 1
    assert assembled["dirty"] is None
    assert any("clean" in problem or "observed" in problem for problem in assembled["verdict"]["problems"]), (
        assembled["verdict"]["problems"]
    )


def test_an_empty_chunk_plan_cannot_pass_with_unknown_cleanliness(tmp_path):
    code, assembled = assemble(
        tmp_path / "receipts",
        None,
        chunks=(),
        require_commit=True,
    )

    assert code == 1
    assert assembled["verdict"]["passed"] is False
    assert assembled["dirty"] is None
    assert any("plan contains no chunks" in problem for problem in assembled["verdict"]["problems"])


def test_unknown_cleanliness_survives_chunk_receipt_and_aggregate_summary(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    receipts = tmp_path / "receipts"
    chunk = _probe()
    _write(root, "tests_engine/test_ok.py", DOCSTRING + "def test_ok():\n    assert True\n")

    def git_with_unavailable_status(_root, *args):
        if args == ("rev-parse", "HEAD"):
            return "a" * 40
        if args == ("rev-parse", "--abbrev-ref", "HEAD"):
            return "main"
        if args == ("status", "--porcelain"):
            return None
        return None

    monkeypatch.setattr(verify, "_git", git_with_unavailable_status)

    returned = run_chunk(
        chunk,
        root,
        receipts,
        files=["tests_engine/test_ok.py"],
        echo=False,
    )
    persisted = read_receipt(receipt_path(receipts, chunk.name))
    summary_path = tmp_path / "summary.md"
    code, assembled = assemble(
        receipts,
        None,
        summary_path=summary_path,
        chunks=(chunk,),
        require_commit=True,
    )

    assert returned["dirty"] is None
    assert persisted["dirty"] is None
    assert persisted["commit"] == "a" * 40
    assert persisted["ref"] == "main"
    assert code == 1
    assert assembled["dirty"] is None
    assert assembled["dirty_chunks"] == []
    assert any("never observed" in problem for problem in assembled["verdict"]["problems"])
    summary = summary_path.read_text(encoding="utf-8")
    assert "Working-tree cleanliness: unknown" in summary
    assert "Uncommitted working tree:" not in summary
