"""Tests for ``icarus_engine.verify`` - the chunked verification runner and its receipts."""

from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path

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
    }
    payload.update(extra)
    return payload


def _chunks(*specs: tuple[str, bool]) -> tuple[verify.Chunk, ...]:
    return tuple(
        verify.Chunk(name=name, description=name, timeout_s=60, optional=optional, kind="commands")
        for name, optional in specs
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


def test_browser_chunk_owns_the_real_chromium_modules():
    files = verify.discover_test_files(ROOT)
    routed = verify.route(verify.CHUNKS, files)
    assert routed["browser"] == [
        "tests_engine/test_connections_layout_browser.py",
        "tests_engine/test_runtime_layout_browser.py",
        "tests_engine/test_subsystem_connections_browser.py",
        "tests_engine/test_workspace_dashboard_browser.py",
        "tests_engine/test_workspace_performance_browser.py",
        "tests_engine/test_workspace_power_browser.py",
    ]
    entry = next(row for row in verify.matrix(verify.CHUNKS, ROOT)["include"] if row["name"] == "browser")
    assert entry["runner"] == "ubuntu-latest"
    assert entry["needs_install"] is True


def test_browser_workflow_provisions_both_playwright_clients_outside_checkout():
    workflow = (ROOT / ".github/workflows/verify.yml").read_text(encoding="utf-8")
    setup = workflow.split("      - name: Run the ${{ matrix.name }} chunk")[0]
    assert "actions/setup-node@v4" in setup
    assert setup.count("if: matrix.name == 'browser'") == 2
    assert "python -m pip install playwright" in setup
    assert 'prefix="$RUNNER_TEMP/verify-browser"' in setup
    assert 'npm install --prefix "$prefix" --no-save playwright' in setup
    assert 'export NODE_PATH="$prefix/node_modules"' in setup
    assert '"$NODE_PATH/.bin/playwright" install --with-deps chromium' in setup
    assert "require('playwright').chromium.executablePath()" in setup
    for setting in ("NODE_PATH=$NODE_PATH", "ICARUS_BROWSER_BINARY=$binary", "ICARUS_REQUIRE_WORKSPACE_BROWSER=1"):
        assert f'echo "{setting}" >> "$GITHUB_ENV"' in setup


def test_mffu_and_umbra_suites_have_explicit_owners():
    files = verify.discover_test_files(ROOT)
    routed = verify.route(verify.CHUNKS, files)
    sdk = "tests_engine/test_mffu_sdk_preflight.py"
    assert routed["mffu-sdk"] == [sdk]
    runners = {row["name"]: row["runner"] for row in verify.matrix(verify.CHUNKS, ROOT)["include"]}
    assert runners["mffu-sdk"] == "windows-latest"
    assert runners["mffu"] == "ubuntu-latest"
    assert "runs-on: ${{ matrix.runner }}" in (ROOT / ".github/workflows/verify.yml").read_text(encoding="utf-8")
    for prefix, owner in (("tests_engine/test_mffu_", "mffu"), ("tests_engine/test_umbra_", "research")):
        family = {name for name in files if name.startswith(prefix) and name != sdk}
        assert family
        assert family.issubset(routed[owner])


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


def test_pinned_peer_and_native_modules_have_dedicated_workflow_owners():
    owners = {
        "tests_engine/test_engine_evidence_catalog_real.py": "engine-evidence-catalog-real.yml",
        "tests_engine/test_engine_evidence_gauges_real.py": "engine-evidence-gauges-real.yml",
        "tests_engine/test_external_nautilus_causal_audit.py": "external-nautilus-causal-audit.yml",
    }
    files = verify.discover_test_files(ROOT)
    for module, owner in owners.items():
        assert (ROOT / module).is_file()
        assert module not in files
        assert verify.EXCLUDED_TEST_FILES[module] == owner
        workflow = (ROOT / ".github/workflows" / owner).read_text(encoding="utf-8")
        assert f'- "{module}"' in workflow
        assert f'python -m unittest discover -s tests_engine -p "{Path(module).name}"' in workflow
        if owner == "external-nautilus-causal-audit.yml":
            assert 'python-version: "3.11"' in workflow
            assert '--only-binary=:all: "nautilus_trader==1.221.0"' in workflow
        else:
            assert "repository: reppiks490/Icarus-engine" in workflow
            assert 'git -C "$ICARUS_ENGINE_REAL_ROOT" rev-parse HEAD' in workflow
            assert ' = "$ICARUS_ENGINE_REAL_COMMIT"' in workflow


def test_audit_reports_excluded_files(tmp_path, capsys):
    code = verify.main(["--coverage-audit", "--root", str(ROOT)])
    output = capsys.readouterr().out
    assert code == 0
    assert "claimed exactly once" in output
    assert "mffu-sdk on windows-latest owns tests_engine/test_mffu_sdk_preflight.py" in output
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


def test_the_catch_all_chunk_runs_nothing_when_everything_is_claimed(tmp_path):
    chunk = verify.CHUNKS_BY_NAME[verify.CATCH_ALL]
    receipt = verify.run_chunk(chunk, tmp_path, tmp_path / "r", echo=False, files=[])
    assert receipt["status"] == "passed"
    assert receipt["commands"] == []


def test_receipt_digest_covers_content(tmp_path):
    path = tmp_path / "receipt-probe.json"
    verify.write_receipt(path, _part("probe"))
    stored = verify.read_receipt(path)
    assert stored["digest"] == verify.digest_of(stored)
    stored["status"] = "skipped"
    assert verify.digest_of(stored) != stored["digest"]


def test_git_state_records_the_checked_out_commit():
    state = verify.git_state(ROOT)
    assert state["commit"] and len(state["commit"]) == 40


# ---------------------------------------------------------------------- assembly


def test_clean_fixture_in_local_and_ci_modes(tmp_path, monkeypatch):
    chunks = _chunks(("a", False))
    for in_ci in ("false", "true"):
        monkeypatch.setenv("GITHUB_ACTIONS", in_ci)
        verify.write_receipt(tmp_path / "receipt-a.json", _part("a"))
        code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
        assert code == 0 and assembled["dirty"] is False
        missing = _part("a")
        del missing["dirty"]
        verify.write_receipt(tmp_path / "receipt-a.json", missing)
        code, assembled = verify.assemble(tmp_path, None, chunks=chunks)
        assert code == int(in_ci == "true")
        assert assembled["dirty"] is None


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
        "records no command" in problem for problem in assembled["verdict"]["problems"]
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

    # One command that ran and passed is enough.
    verify.write_receipt(
        tmp_path / "receipt-a.json",
        _part(
            "a",
            files=["tests_engine/test_apex_x.py"],
            commands=[
                {
                    "status": "passed",
                    "exit_code": 0,
                    "argv": ["python", "-m", "pytest", "tests_engine/test_apex_x.py"],
                }
            ],
        ),
    )
    code, _ = verify.assemble(tmp_path, None, chunks=chunks)
    assert code == 0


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
    mffu = next(chunk for chunk in payload["include"] if chunk["name"] == "mffu")
    assert mffu["fetch_depth"] == 0


def test_unknown_chunk_is_a_usage_error(capsys):
    code = verify.main(["--chunk", "not-a-chunk", "--root", str(ROOT)])
    assert code == 2
    assert "unknown chunk" in capsys.readouterr().err


def test_a_non_checkout_is_a_usage_error(tmp_path, capsys):
    code = verify.main(["--root", str(tmp_path)])
    assert code == 2
    assert "not an Icarus checkout" in capsys.readouterr().err

def test_coverage_audit_rejects_catch_all_overflow(tmp_path, monkeypatch, capsys):
    chunks = (verify.Chunk(name=verify.CATCH_ALL, description="", timeout_s=60, patterns=("tests_engine/test_*.py",)),)
    monkeypatch.setattr(verify, "CHUNKS", chunks)
    (tmp_path / "icarus_engine").mkdir()
    directory = tmp_path / "tests_engine"
    directory.mkdir()
    for index in range(verify.CATCH_ALL_BUDGET + 1):
        (directory / f"test_{index}.py").touch()
    assert verify.main(["--coverage-audit", "--root", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    assert "above its" in captured.err
    assert "claimed exactly once" not in captured.out
    (directory / "test_0.py").unlink()
    assert verify.main(["--coverage-audit", "--root", str(tmp_path)]) == 0
