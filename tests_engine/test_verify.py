"""Tests for ``icarus_engine.verify`` - the chunked verification runner and its receipts."""

from __future__ import annotations

import json
import subprocess
import time
from datetime import date
from pathlib import Path

import pytest

from icarus_engine import verify

ROOT = Path(__file__).resolve().parents[1]


def _run_git(path: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(path), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return done.stdout.strip()


def _git_repo(path: Path) -> str:
    _run_git(path, "init", "-q")
    _run_git(path, "config", "user.email", "verify@example.invalid")
    _run_git(path, "config", "user.name", "verify tests")
    (path / "tracked.txt").write_text("tracked\n", encoding="utf-8")
    _run_git(path, "add", "tracked.txt")
    _run_git(path, "commit", "-q", "-m", "base")
    return _run_git(path, "rev-parse", "HEAD")


def _part(name: str, status: str = "passed", **extra: object) -> dict:
    payload = {
        "schema": verify.SCHEMA,
        "chunk": name,
        "status": status,
        "exit_code": 0,
        "commit": "a" * 40,
        "ref": "main",
        "dirty": False,
        "duration_s": 1.5,
        "budget_s": 60,
        "files": [],
        "commands": [
            {"label": "probe", "status": "passed", "exit_code": 0, "output_lines": 1}
        ],
    }
    payload.update(extra)
    return payload


def _chunks(*specs: tuple[str, bool] | tuple[str, bool, str]) -> tuple[verify.Chunk, ...]:
    return tuple(
        verify.Chunk(
            name=spec[0],
            description=spec[0],
            timeout_s=60,
            optional=spec[1],
            kind=spec[2] if len(spec) == 3 else "commands",
        )
        for spec in specs
    )


# --------------------------------------------------------------------------- plan


def test_plan_covers_every_test_file():
    files = verify.discover_test_files(ROOT)
    assert files, "the plan must route a non-empty test tree"
    assert verify.audit_routing(verify.CHUNKS, files) == []


def test_chunks_have_unique_names_and_deadlines():
    names = [chunk.name for chunk in verify.CHUNKS]
    assert len(names) == len(set(names))
    for chunk in verify.CHUNKS:
        assert chunk.timeout_s >= 60, chunk.name
        if chunk.kind == "pytest":
            assert chunk.patterns, f"{chunk.name} claims no test files"
        else:
            assert chunk.commands, f"{chunk.name} runs no command"


def test_matrix_matches_the_plan():
    matrix = verify.matrix(verify.CHUNKS, ROOT)
    entries = matrix["include"]
    assert [entry["name"] for entry in entries] == [chunk.name for chunk in verify.CHUNKS]
    for entry in entries:
        assert isinstance(entry["timeout_minutes"], int) and entry["timeout_minutes"] >= 1
        assert entry["job_timeout_minutes"] > entry["timeout_minutes"]
        assert entry["fetch_depth"] in (0, 1)
    assert sum(entry["file_count"] for entry in entries) == len(verify.discover_test_files(ROOT))


def test_route_is_first_match_wins(tmp_path):
    chunks = (
        verify.Chunk(name="first", description="", timeout_s=60, patterns=("tests_engine/test_a*.py",)),
        verify.Chunk(name="rest", description="", timeout_s=60, patterns=("tests_engine/test_*.py",)),
    )
    routed = verify.route(chunks, ["tests_engine/test_alpha.py", "tests_engine/test_beta.py"])
    assert routed == {"first": ["tests_engine/test_alpha.py"], "rest": ["tests_engine/test_beta.py"]}


def test_audit_flags_a_pattern_that_matches_nothing(tmp_path):
    chunks = (verify.Chunk(name="ghost", description="", timeout_s=60, patterns=("tests_engine/test_ghost_*.py",)),)
    problems = verify.audit_routing(chunks, ["tests_engine/test_real.py"])
    assert any("matches no file" in problem for problem in problems)


def test_catch_all_budget_is_reported_but_not_fatal(tmp_path):
    chunks = (verify.Chunk(name=verify.CATCH_ALL, description="", timeout_s=60, patterns=("tests_engine/test_*.py",)),)
    files = ["tests_engine/test_one.py", "tests_engine/test_two.py"]
    assert verify.audit_routing(chunks, files) == []
    note = verify.catch_all_note(chunks, files, budget=1)
    assert note is not None and "above its 1-file budget" in note
    assert verify.catch_all_note(chunks, files, budget=5) is None


def test_audit_reports_excluded_files(tmp_path, capsys):
    code = verify.main(["--coverage-audit", "--root", str(ROOT)])
    output = capsys.readouterr().out
    assert code == 0
    assert "claimed exactly once" in output
    for name in verify.EXCLUDED_TEST_FILES:
        assert f"excluded {name}" in output


# ------------------------------------------------------------------------ chunks


def test_chunk_budget_is_enforced_and_recorded(tmp_path):
    chunk = verify.Chunk(
        name="probe-timeout",
        description="sleep past its budget",
        timeout_s=1,
        kind="commands",
        commands=(verify.Command("sleep", (verify.PYTHON, "-c", "import time; time.sleep(30)")),),
    )
    receipt = verify.run_chunk(chunk, ROOT, tmp_path)
    assert receipt["status"] == "timeout"
    assert receipt["exit_code"] is None
    assert receipt["duration_s"] < 25
    assert (tmp_path / "receipt-probe-timeout.json").is_file()


def test_chunk_failure_keeps_the_exit_code_and_output_tail(tmp_path):
    chunk = verify.Chunk(
        name="probe-fail",
        description="fail loudly",
        timeout_s=60,
        kind="commands",
        commands=(
            verify.Command(
                "boom",
                (verify.PYTHON, "-c", "import sys; print('boom-marker'); sys.exit(3)"),
            ),
        ),
    )
    receipt = verify.run_chunk(chunk, ROOT, tmp_path)
    assert receipt["status"] == "failed"
    assert receipt["exit_code"] == 3
    assert "boom-marker" in receipt["commands"][0]["output_tail"]
    assert receipt["commands"][0]["status"] == "failed"


def test_chunk_stops_after_the_first_failure(tmp_path):
    chunk = verify.Chunk(
        name="probe-stop",
        description="do not run the rest",
        timeout_s=60,
        kind="commands",
        commands=(
            verify.Command("first", (verify.PYTHON, "-c", "raise SystemExit(4)")),
            verify.Command("second", (verify.PYTHON, "-c", "print('should-not-run')")),
        ),
    )
    receipt = verify.run_chunk(chunk, ROOT, tmp_path)
    assert [command["label"] for command in receipt["commands"]] == ["first"]
    assert receipt["exit_code"] == 4


def test_the_integrity_skip_expires(tmp_path):
    chunk = verify.CHUNKS_BY_NAME["integrity"]
    before = verify.run_chunk(chunk, tmp_path, tmp_path / "r", echo=False, today=date(2026, 12, 30))
    assert before["status"] == "skipped"
    assert "expires on 2026-12-31" in before["skip_reason"]
    # The deadline date itself is already red: "expires on X" means X is not optional.
    boundary = verify.run_chunk(chunk, tmp_path, tmp_path / "r", echo=False, today=date(2026, 12, 31))
    assert boundary["status"] == "failed"
    after = verify.run_chunk(chunk, tmp_path, tmp_path / "r", echo=False, today=date(2027, 1, 1))
    assert after["status"] == "failed"
    assert after["exit_code"] == 1
    assert "cannot be skipped any more" in after["failure_reason"]


def test_every_optional_chunk_has_a_deadline():
    optional = [chunk for chunk in verify.CHUNKS if chunk.optional]
    assert optional, "the plan should exercise the deadline path"
    assert all(chunk.optional_until for chunk in optional), (
        "an optional chunk without a deadline can disappear forever and leave the gate green"
    )


def test_a_pytest_chunk_with_no_files_fails_instead_of_running_everything(tmp_path):
    chunk = verify.Chunk(name="apex", description="apex", timeout_s=60, kind="pytest")
    assert chunk.test_commands([]) == ()
    receipt = verify.run_chunk(chunk, tmp_path, tmp_path / "r", echo=False, files=[])
    assert receipt["status"] == "failed"
    assert receipt["commands"] == []
    assert "nothing to verify" in receipt["failure_reason"]


def test_the_catch_all_chunk_fails_when_it_claims_nothing(tmp_path):
    chunk = verify.CHUNKS_BY_NAME[verify.CATCH_ALL]
    receipt = verify.run_chunk(chunk, tmp_path, tmp_path / "r", echo=False, files=[])
    assert receipt["status"] == "failed"
    assert receipt["exit_code"] == 1
    assert receipt["commands"] == []
    assert "nothing to verify" in receipt["failure_reason"]


def test_a_command_chunk_with_no_commands_fails(tmp_path):
    chunk = verify.Chunk(
        name="probe-empty", description="", timeout_s=60, kind="commands", commands=()
    )
    receipt = verify.run_chunk(chunk, tmp_path, tmp_path / "r", echo=False)
    assert receipt["status"] == "failed"
    assert receipt["exit_code"] == 1
    assert "configured no command" in receipt["failure_reason"]


def test_a_command_that_exits_zero_without_output_fails(tmp_path):
    chunk = verify.Chunk(
        name="probe-silent",
        description="",
        timeout_s=60,
        kind="commands",
        commands=(verify.Command("silent", (verify.PYTHON, "-c", "pass")),),
    )
    receipt = verify.run_chunk(chunk, ROOT, tmp_path, echo=False)
    assert receipt["status"] == "failed"
    assert receipt["exit_code"] == 1
    assert "without output" in receipt["failure_reason"]


def test_a_budget_exhausted_chunk_is_not_a_zero_exit(tmp_path, monkeypatch):
    chunk = verify.Chunk(
        name="probe-budget",
        description="",
        timeout_s=0.1,
        kind="commands",
        commands=(
            verify.Command("first", (verify.PYTHON, "-c", "pass")),
            verify.Command("second", (verify.PYTHON, "-c", "print('second')")),
        ),
    )

    def slow_execute(argv, cwd, timeout_s, echo=True):
        time.sleep(0.2)
        return verify.ExecResult(0, False, 0.2, "first output", "sha", 1)

    monkeypatch.setattr(verify, "execute", slow_execute)
    receipt = verify.run_chunk(chunk, ROOT, tmp_path, echo=False)
    assert receipt["status"] == "timeout"
    assert receipt["exit_code"] is None
    assert [command["label"] for command in receipt["commands"]] == ["first", "second"]
    assert receipt["commands"][1]["status"] == "skipped"


def test_a_pytest_chunk_without_a_junit_report_fails(tmp_path, monkeypatch):
    chunk = verify.Chunk(name="probe-pytest", description="", timeout_s=60, kind="pytest")

    def passing_execute(argv, cwd, timeout_s, echo=True):
        return verify.ExecResult(0, False, 0.01, "1 passed", "sha", 1)

    monkeypatch.setattr(verify, "execute", passing_execute)
    receipt = verify.run_chunk(
        chunk,
        ROOT,
        tmp_path,
        echo=False,
        files=["tests_engine/test_verify.py"],
    )
    assert receipt["status"] == "failed"
    assert receipt["exit_code"] == 1
    assert "no readable JUnit report" in receipt["failure_reason"]


def test_a_pytest_chunk_where_every_test_skips_fails(tmp_path, monkeypatch):
    chunk = verify.Chunk(name="probe-skips", description="", timeout_s=60, kind="pytest")

    def skipping_execute(argv, cwd, timeout_s, echo=True):
        report = next(arg.split("=", 1)[1] for arg in argv if arg.startswith("--junitxml="))
        Path(report).write_text(
            '<testsuites><testsuite tests="1">'
            '<testcase classname="tests_engine.test_verify" name="test_x">'
            "<skipped /></testcase></testsuite></testsuites>",
            encoding="utf-8",
        )
        return verify.ExecResult(0, False, 0.01, "1 skipped", "sha", 1)

    monkeypatch.setattr(verify, "execute", skipping_execute)
    receipt = verify.run_chunk(
        chunk,
        ROOT,
        tmp_path,
        echo=False,
        files=["tests_engine/test_verify.py"],
    )
    assert receipt["status"] == "failed"
    assert receipt["exit_code"] == 1
    assert "did not execute a passing test" in receipt["failure_reason"]


def test_pytest_commands_keep_separate_junit_reports(tmp_path, monkeypatch):
    class TwoCommands(verify.Chunk):
        def test_commands(self, files):
            return (
                verify.Command("pytest-a", (verify.PYTHON, "-m", "pytest", files[0])),
                verify.Command("pytest-b", (verify.PYTHON, "-m", "pytest", files[1])),
            )

    chunk = TwoCommands(name="probe-multi", description="", timeout_s=60, kind="pytest")
    files = ["tests_engine/test_a.py", "tests_engine/test_b.py"]

    def per_command_execute(argv, cwd, timeout_s, echo=True):
        report = next((arg.split("=", 1)[1] for arg in argv if arg.startswith("--junitxml=")), None)
        target = next((arg for arg in argv if arg.startswith("tests_engine/test_")), "")
        if report:
            module = target[:-3].replace("/", ".")
            Path(report).write_text(
                '<testsuites><testsuite tests="1">'
                f'<testcase classname="{module}" name="test_ok" />'
                "</testsuite></testsuites>",
                encoding="utf-8",
            )
        return verify.ExecResult(0, False, 0.01, "1 passed", "sha", 1)

    monkeypatch.setattr(verify, "execute", per_command_execute)
    receipt = verify.run_chunk(chunk, ROOT, tmp_path, echo=False, files=files)
    assert receipt["status"] == "passed"
    assert set(receipt["executed"]["files"]) == set(files)
    assert receipt["executed"]["passed"] == 2


def test_receipt_digest_covers_content(tmp_path):
    path = tmp_path / "receipt-probe.json"
    verify.write_receipt(path, _part("probe"))
    stored = verify.read_receipt(path)
    assert stored["digest"] == verify.digest_of(stored)
    stored["status"] = "skipped"
    assert verify.digest_of(stored) != stored["digest"]


def test_write_receipt_keeps_the_previous_receipt_when_replace_fails(tmp_path, monkeypatch):
    path = tmp_path / "receipt-probe.json"
    verify.write_receipt(path, _part("probe"))
    before = path.read_text(encoding="utf-8")

    def fail_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(verify.os, "replace", fail_replace)
    with pytest.raises(OSError):
        verify.write_receipt(path, _part("probe", status="failed"))
    assert path.read_text(encoding="utf-8") == before
    assert list(tmp_path.glob("*.tmp")) == []


def test_read_receipt_names_a_truncated_file(tmp_path):
    chunks = _chunks(("probe", False),)
    (tmp_path / "receipt-probe.json").write_text('{"chunk": "probe"', encoding="utf-8")
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any(
        "receipt-probe.json is not valid JSON" in problem
        for problem in assembled["verdict"]["problems"]
    )


def test_read_receipt_names_invalid_utf8(tmp_path):
    chunks = _chunks(("probe", False),)
    (tmp_path / "receipt-probe.json").write_bytes(b"\xff\xfe")
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any(
        "receipt-probe.json is not valid JSON" in problem
        for problem in assembled["verdict"]["problems"]
    )


def test_git_state_records_the_checked_out_commit():
    state = verify.git_state(ROOT)
    assert state["commit"] and len(state["commit"]) == 40


def test_git_state_reports_unknown_when_status_fails(monkeypatch):
    def fake_git(root, *args):
        if args[:2] == ("status", "--porcelain"):
            return None
        if args[:2] == ("rev-parse", "HEAD"):
            return "a" * 40
        if args[:2] == ("rev-parse", "--abbrev-ref"):
            return "main"
        return None

    monkeypatch.setattr(verify, "_git", fake_git)
    state = verify.git_state(ROOT)
    assert state["commit"] == "a" * 40
    assert state["dirty"] is None


# ---------------------------------------------------------------------- assembly


def test_assemble_passes_when_every_chunk_passed(tmp_path):
    chunks = _chunks(("a", False), ("b", False))
    verify.write_receipt(tmp_path / "receipt-a.json", _part("a"))
    verify.write_receipt(tmp_path / "receipt-b.json", _part("b"))
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 0
    assert assembled["verdict"] == {
        "passed": True,
        "failed_chunks": [],
        "skipped_chunks": [],
        "problems": [],
    }
    assert assembled["digest"] == verify.digest_of(assembled)


def test_assemble_refuses_a_missing_chunk(tmp_path):
    chunks = _chunks(("a", False), ("b", False))
    verify.write_receipt(tmp_path / "receipt-a.json", _part("a"))
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert assembled["verdict"]["passed"] is False
    assert any("'b' produced no receipt" in problem for problem in assembled["verdict"]["problems"])


def test_assemble_refuses_a_tampered_part(tmp_path):
    chunks = _chunks(("a", False),)
    path = tmp_path / "receipt-a.json"
    verify.write_receipt(path, _part("a"))
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["status"] = "skipped"
    path.write_text(json.dumps(payload), encoding="utf-8")
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any("digest does not match" in problem for problem in assembled["verdict"]["problems"])


def test_assemble_refuses_an_unknown_receipt(tmp_path):
    chunks = _chunks(("a", False),)
    verify.write_receipt(tmp_path / "receipt-a.json", _part("a"))
    verify.write_receipt(tmp_path / "receipt-intruder.json", _part("intruder"))
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any("unknown chunk 'intruder'" in problem for problem in assembled["verdict"]["problems"])


def test_assemble_allows_a_declared_optional_skip_only(tmp_path):
    chunks = _chunks(("gate", True), ("must", False))
    verify.write_receipt(
        tmp_path / "receipt-gate.json", _part("gate", "skipped", skip_reason="prerequisite absent")
    )
    verify.write_receipt(tmp_path / "receipt-must.json", _part("must"))
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 0
    assert assembled["verdict"]["skipped_chunks"] == ["gate"]

    verify.write_receipt(
        tmp_path / "receipt-must.json", _part("must", "skipped", skip_reason="not allowed here")
    )
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any("non-optional chunk 'must' skipped" in problem for problem in assembled["verdict"]["problems"])


def test_assemble_refuses_an_expired_optional_skip(tmp_path):
    chunk = verify.Chunk(
        name="gate",
        description="gate",
        timeout_s=60,
        optional=True,
        optional_until="2026-12-31",
    )
    verify.write_receipt(
        tmp_path / "receipt-gate.json", _part("gate", "skipped", skip_reason="not yet")
    )
    code, _ = verify.assemble(tmp_path, None, chunks=(chunk,), today=date(2026, 12, 30))
    assert code == 0
    code, assembled = verify.assemble(tmp_path, None, chunks=(chunk,), today=date(2026, 12, 31))
    assert code == 1
    assert any(
        "non-optional chunk 'gate' skipped" in problem
        for problem in assembled["verdict"]["problems"]
    )


def test_assemble_refuses_a_pass_with_a_nonzero_exit(tmp_path):
    chunks = _chunks(("a", False),)
    verify.write_receipt(tmp_path / "receipt-a.json", _part("a", exit_code=7))
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any(
        "passed but exited 7" in problem for problem in assembled["verdict"]["problems"]
    )


def test_assemble_refuses_a_skip_without_a_reason(tmp_path):
    chunks = _chunks(("a", True),)
    verify.write_receipt(tmp_path / "receipt-a.json", _part("a", "skipped"))
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any(
        "skipped without a reason" in problem for problem in assembled["verdict"]["problems"]
    )


def test_assemble_requires_a_clean_commit_in_ci(tmp_path):
    chunks = _chunks(("a", False), ("b", False))
    verify.write_receipt(tmp_path / "receipt-a.json", _part("a", dirty=True))
    verify.write_receipt(tmp_path / "receipt-b.json", _part("b", commit=None))
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks, require_commit=True)
    assert code == 1
    problems = " ".join(assembled["verdict"]["problems"])
    assert "uncommitted changes" in problems
    assert "records no commit" in problems
    assert "none for b" in problems


def test_assemble_labels_a_dirty_local_run(tmp_path):
    chunks = _chunks(("a", False),)
    verify.write_receipt(tmp_path / "receipt-a.json", _part("a", dirty=True, commit=None))
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks, require_commit=False)
    assert code == 0
    assert assembled["dirty"] is True
    assert assembled["dirty_chunks"] == ["a"]
    assert assembled["verdict"]["passed"] is True


def test_assemble_refuses_a_receipt_that_is_not_an_object(tmp_path):
    chunks = _chunks(("a", False),)
    (tmp_path / "receipt-a.json").write_text("[1, 2, 3]", encoding="utf-8")
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any(
        "not a receipt object" in problem for problem in assembled["verdict"]["problems"]
    )


def test_assemble_refuses_a_pass_with_no_command_for_claimed_files(tmp_path):
    chunks = _chunks(("a", False),)
    verify.write_receipt(
        tmp_path / "receipt-a.json",
        _part("a", files=["tests_engine/test_apex_x.py"], commands=[]),
    )
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any(
        "no command ran and exited 0" in problem
        for problem in assembled["verdict"]["problems"]
    )

    # A recorded command that never ran is not evidence either.
    verify.write_receipt(
        tmp_path / "receipt-a.json",
        _part(
            "a",
            files=["tests_engine/test_apex_x.py"],
            commands=[{"status": "skipped", "exit_code": None}],
        ),
    )
    code, _ = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1

    # A command that exited 0 but printed nothing is not evidence.
    verify.write_receipt(
        tmp_path / "receipt-a.json",
        _part(
            "a",
            files=["tests_engine/test_apex_x.py"],
            commands=[{"status": "passed", "exit_code": 0, "output_lines": 0}],
        ),
    )
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any(
        "without output" in problem for problem in assembled["verdict"]["problems"]
    )

    # A command chunk with claimed files needs a command, not JUnit evidence.
    verify.write_receipt(
        tmp_path / "receipt-a.json",
        _part(
            "a",
            files=["tests_engine/test_apex_x.py"],
            commands=[{"status": "passed", "exit_code": 0, "output_lines": 5}],
        ),
    )
    code, _ = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 0


def test_a_command_chunk_with_claimed_files_assembles(tmp_path):
    chunk = verify.Chunk(
        name="probe-command-files",
        description="",
        timeout_s=60,
        kind="commands",
        commands=(verify.Command("probe", (verify.PYTHON, "-c", "print('ok')")),),
    )
    receipts = tmp_path / "receipts"
    receipt = verify.run_chunk(
        chunk,
        ROOT,
        receipts,
        echo=False,
        files=["tests_engine/test_verify.py"],
    )
    assert receipt["status"] == "passed"
    assert receipt["files"] == ["tests_engine/test_verify.py"]
    code, _ = verify.assemble(
        receipts, None, chunks=(chunk,), require_commit=False
    )
    assert code == 0


def test_real_multi_chunk_plan_closes_skip_and_command_file_cases(tmp_path):
    root = tmp_path / "root"
    package = root / "tests_engine"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "test_skipped.py").write_text(
        "import pytest\n\n"
        "@pytest.mark.skip(reason='deliberate all-skip')\n"
        "def test_never_runs():\n"
        "    assert False\n",
        encoding="utf-8",
    )
    (package / "test_passing.py").write_text(
        "def test_passes():\n    assert True\n", encoding="utf-8"
    )

    skip_chunk = verify.Chunk(name="skip-only", description="", timeout_s=60, kind="pytest")
    pass_chunk = verify.Chunk(name="pass-only", description="", timeout_s=60, kind="pytest")
    command_chunk = verify.Chunk(
        name="command-with-files",
        description="",
        timeout_s=60,
        kind="commands",
        commands=(verify.Command("probe", (verify.PYTHON, "-c", "print('command-ok')")),),
    )
    receipts = tmp_path / "receipts"
    skip_receipt = verify.run_chunk(
        skip_chunk, root, receipts, echo=False, files=["tests_engine/test_skipped.py"]
    )
    pass_receipt = verify.run_chunk(
        pass_chunk, root, receipts, echo=False, files=["tests_engine/test_passing.py"]
    )
    command_receipt = verify.run_chunk(
        command_chunk, root, receipts, echo=False, files=["tests_engine/test_passing.py"]
    )

    assert skip_receipt["status"] == "failed"
    assert "did not execute a passing test" in skip_receipt["failure_reason"]
    assert pass_receipt["status"] == "passed"
    assert command_receipt["status"] == "passed"
    assert command_receipt["executed"] is None

    code, assembled = verify.assemble(
        receipts,
        None,
        chunks=(skip_chunk, pass_chunk, command_chunk),
        require_commit=False,
    )
    assert code == 1
    problems = assembled["verdict"]["problems"]
    assert any("chunk 'skip-only' ended failed" in problem for problem in problems)
    assert not any("command-with-files" in problem for problem in problems)

    # The command chunk with files assembles cleanly when no sibling chunk fails.
    clean_receipts = tmp_path / "clean-receipts"
    verify.run_chunk(
        pass_chunk, root, clean_receipts, echo=False, files=["tests_engine/test_passing.py"]
    )
    verify.run_chunk(
        command_chunk, root, clean_receipts, echo=False, files=["tests_engine/test_passing.py"]
    )
    code, assembled = verify.assemble(
        clean_receipts, None, chunks=(pass_chunk, command_chunk), require_commit=False
    )
    assert code == 0
    assert assembled["verdict"]["problems"] == []


def test_assemble_refuses_a_pytest_pass_without_execution_evidence(tmp_path):
    chunks = _chunks(("a", False, "pytest"),)
    verify.write_receipt(
        tmp_path / "receipt-a.json",
        _part(
            "a",
            files=["tests_engine/test_apex_x.py"],
            commands=[{"status": "passed", "exit_code": 0, "output_lines": 5}],
            executed=None,
        ),
    )
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any(
        "no readable JUnit report" in problem for problem in assembled["verdict"]["problems"]
    )


def test_assemble_refuses_a_pytest_chunk_without_files(tmp_path):
    chunks = _chunks(("a", False, "pytest"),)
    verify.write_receipt(
        tmp_path / "receipt-a.json",
        _part(
            "a",
            files=[],
            commands=[{"status": "passed", "exit_code": 0, "output_lines": 5}],
        ),
    )
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any(
        "pytest chunk but claims no test files" in problem
        for problem in assembled["verdict"]["problems"]
    )


def test_assemble_refuses_a_passed_receipt_with_a_failed_command(tmp_path):
    chunks = _chunks(("a", False),)
    verify.write_receipt(
        tmp_path / "receipt-a.json",
        _part(
            "a",
            commands=[
                {"label": "ok", "status": "passed", "exit_code": 0, "output_lines": 1},
                {"label": "bad", "status": "failed", "exit_code": 1, "output_lines": 1},
            ],
        ),
    )
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any(
        "did not run and pass" in problem and "bad" in problem
        for problem in assembled["verdict"]["problems"]
    )


def test_assemble_labels_unobserved_cleanliness_and_refuses_it_in_ci(tmp_path):
    chunks = _chunks(("a", False),)
    verify.write_receipt(tmp_path / "receipt-a.json", _part("a", dirty=None))
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks, require_commit=False)
    assert code == 0
    assert assembled["dirty"] is None
    assert assembled["unknown_dirty_chunks"] == ["a"]
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks, require_commit=True)
    assert code == 1
    assert any(
        "could not observe working-tree cleanliness" in problem
        for problem in assembled["verdict"]["problems"]
    )


def test_assemble_refuses_a_part_with_another_schema(tmp_path):
    chunks = _chunks(("a", False),)
    verify.write_receipt(tmp_path / "receipt-a.json", _part("a", schema="icarus-verify/0"))
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any("schema" in problem for problem in assembled["verdict"]["problems"])


def test_assemble_refuses_parts_from_different_commits(tmp_path):
    chunks = _chunks(("a", False), ("b", False))
    verify.write_receipt(tmp_path / "receipt-a.json", _part("a"))
    verify.write_receipt(tmp_path / "receipt-b.json", _part("b", commit="b" * 40))
    code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 1
    assert any("disagree on the commit" in problem for problem in assembled["verdict"]["problems"])


def test_assemble_writes_a_receipt_and_a_summary(tmp_path):
    chunks = _chunks(("a", False),)
    verify.write_receipt(tmp_path / "receipt-a.json", _part("a"))
    out = tmp_path / "verify-receipt.json"
    summary = tmp_path / "summary.md"
    code, _ = verify.assemble(tmp_path, out, chunks=chunks, summary_path=summary)
    assert code == 0
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["digest"] == verify.digest_of(written)
    assert "| a | passed |" in summary.read_text(encoding="utf-8")


# ---------------------------------------------------------------------- main tip


def _run(sha: str, status: str, conclusion: str | None) -> dict:
    return {"head_sha": sha, "status": status, "conclusion": conclusion}


def test_main_tip_is_verified_by_a_successful_run():
    state, problems = verify.check_main_tip("A" * 40, [_run("a" * 40, "completed", "success")])
    assert (state, problems) == ("verified", [])


def test_main_tip_does_not_alarm_while_a_run_is_pending():
    state, problems = verify.check_main_tip("a" * 40, [_run("a" * 40, "in_progress", None)])
    assert (state, problems) == ("pending", [])


def test_main_tip_is_missing_when_no_run_touches_it():
    state, problems = verify.check_main_tip("a" * 40, [_run("b" * 40, "completed", "success")])
    assert state == "missing"
    assert "has no verify run at all" in problems[0]


def test_main_tip_is_failed_when_the_run_failed():
    state, problems = verify.check_main_tip("a" * 40, [_run("a" * 40, "completed", "failure")])
    assert state == "failed"
    assert "did not succeed" in problems[0]


def test_data_only_tips_are_exempt_but_code_tips_are_not():
    runs = [_run("b" * 40, "completed", "success")]
    data_only = [
        "research/packets/one.json",
        "data/provider/x.json",
        "docs/README.md",
        "automation_intelligence/federation/icarus_engine_acceptance.json",
    ]
    state, note = verify.check_main_tip("a" * 40, runs, data_only)
    assert state == "exempt"
    assert "data or documentation" in note[0]
    assert verify.check_main_tip("a" * 40, runs, ["icarus_engine/verify.py"])[0] == "missing"
    # A pinned data file inside a code package is not exempt.
    assert verify.check_main_tip("a" * 40, runs, ["icarus_engine/provider-corpus.json"])[0] == "missing"
    # A code file inside a documentation prefix is not exempt either.
    assert verify.check_main_tip("a" * 40, runs, ["docs/conf.py"])[0] == "missing"
    assert verify.check_main_tip("a" * 40, runs, None)[0] == "missing"


def test_an_executed_failure_is_never_excused_by_a_data_tip():
    data_only = ["research/packets/one.json"]
    failed = [_run("a" * 40, "completed", "failure")]
    state, problems = verify.check_main_tip("a" * 40, failed, data_only)
    assert state == "failed"
    assert "did not succeed" in problems[0]


def test_a_truncated_change_list_fails_closed():
    truncated = ["data/x.json"] * verify.COMMIT_FILE_LIMIT
    assert verify.tip_exemption(truncated) is None
    assert verify.tip_exemption([]) is None


def test_main_tip_reads_the_api_wrapper_and_requires_a_sha():
    payload = {"workflow_runs": [_run("a" * 40, "completed", "success")]}
    assert verify.check_main_tip("a" * 40, payload)[0] == "verified"
    assert verify.check_main_tip("", payload)[0] == "failed"


# ------------------------------------------------------------------ handoff docs


def test_verify_docs_flags_an_unknown_commit_and_accepts_a_real_one(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    sha = _git_repo(repo)
    docs = repo / "docs"
    docs.mkdir()
    (docs / "handoff.md").write_text(
        f"# handoff\n\nverified head `{sha[:8]}` and also `deadbeef`\n", encoding="utf-8"
    )
    code, problems = verify.verify_docs(repo, ["docs"])
    assert code == 1
    assert len(problems) == 1
    assert "deadbeef" in problems[0]
    assert sha[:8] not in problems[0]


def test_verify_docs_honours_historical_markers(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    sha = _git_repo(repo)
    docs = repo / "docs"
    docs.mkdir()
    (docs / "headline.md").write_text("historical head `deadbeef`\n", encoding="utf-8")
    (docs / "archived.md").write_text(
        "<!-- verify-docs: historical -->\n\nold head `deadbeef`\n", encoding="utf-8"
    )
    code, problems = verify.verify_docs(repo, ["docs"])
    assert (code, problems) == (0, [])


def test_verify_docs_skips_other_repositories_and_prose_numbers(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git_repo(repo)
    docs = repo / "docs"
    docs.mkdir()
    (docs / "claims.md").write_text(
        "peer repo reppiks490/Icarus-engine at `deadbeef`\n"
        "a receipt counter of 10495915 is not a commit\n",
        encoding="utf-8",
    )
    code, problems = verify.verify_docs(repo, ["docs"])
    assert (code, problems) == (0, [])


def test_verify_docs_keeps_a_wrapped_claim_with_its_repository(tmp_path):
    # The #516 handoff names a sibling repository on the bullet's first line and
    # the commit it merged on a later one; that commit is not in this repository.
    repo = tmp_path / "repo"
    repo.mkdir()
    _git_repo(repo)
    docs = repo / "docs"
    docs.mkdir()
    (docs / "claims.md").write_text(
        "- `reppiks490/icarus-owner-actions#112` - checklist steps now use\n"
        "  `-pc.json`, with the stale-file warning. Merged as\n"
        "  `1a8d58e648546fde9941c0c6eccd1d725d24f6bc` at 2026-12-04T04:20:26Z.\n",
        encoding="utf-8",
    )
    code, problems = verify.verify_docs(repo, ["docs"])
    assert (code, problems) == (0, [])


def test_backticked_branch_names_are_not_commit_claims():
    # The #525 handoff names its branch in a code span; the date is not a commit.
    assert verify._claimed_shas("Branch: `codebuff/source-integrity-20261204`") == []
    assert verify._claimed_shas("session `codebuff-20261204-source-integrity`") == []
    assert verify._claimed_shas("head `6ae69e7e`") == ["6ae69e7e"]
    assert verify._claimed_shas("also `deadbeef`") == ["deadbeef"]


def test_verify_docs_refuses_a_path_it_did_not_check(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git_repo(repo)
    (repo / "docs").mkdir()
    code, problems = verify.verify_docs(repo, ["docs/missing"])
    assert code == 1
    assert any("does not exist" in problem for problem in problems)
    empty = repo / "empty"
    empty.mkdir()
    code, problems = verify.verify_docs(repo, ["empty"])
    assert code == 1
    assert any("no markdown files" in problem for problem in problems)


def test_verify_docs_checks_full_shas_in_prose(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git_repo(repo)
    docs = repo / "docs"
    docs.mkdir()
    (docs / "claims.md").write_text(f"see {'c' * 40} for details\n", encoding="utf-8")
    code, problems = verify.verify_docs(repo, ["docs"])
    assert code == 1
    assert "c" * 40 in problems[0]


# ------------------------------------------------------------------------ entry


def test_github_matrix_output_is_one_assignable_line(capsys):
    code = verify.main(["--github-matrix", "--root", str(ROOT)])
    assert code == 0
    line = capsys.readouterr().out.strip()
    assert line.startswith("chunks=")
    payload = json.loads(line[len("chunks="):])
    assert payload["include"]


def test_unknown_chunk_is_a_usage_error(capsys):
    code = verify.main(["--chunk", "not-a-chunk", "--root", str(ROOT)])
    assert code == 2
    assert "unknown chunk" in capsys.readouterr().err


def test_a_non_checkout_is_a_usage_error(tmp_path, capsys):
    code = verify.main(["--root", str(tmp_path)])
    assert code == 2
    assert "not an Icarus checkout" in capsys.readouterr().err
