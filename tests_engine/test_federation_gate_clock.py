"""The clock only defers to real canonical work and trusted automatic successes."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import tools.federation_gate_clock as gate_clock
from tools.federation_gate_clock import CLOCK_TITLE, gate_needs_refresh

REPO = "reppiks490/Icarus"
NOW = datetime(2026, 12, 9, 13, tzinfo=timezone.utc)


def run(*, age=1, event="schedule", title="manual", actor=1, status="completed",
        conclusion: str | None = "success", repo=REPO):
    return {"event": event, "display_title": title, "actor": {"id": actor},
            "head_branch": "main", "head_repository": {"full_name": repo},
            "status": status, "conclusion": conclusion,
            "updated_at": (NOW - timedelta(hours=age)).isoformat()}


def test_only_a_fresh_scheduled_or_authenticated_automatic_success_is_enough():
    assert not gate_needs_refresh([run()], REPO, NOW)
    assert not gate_needs_refresh([run(event="workflow_dispatch", title=CLOCK_TITLE, actor=41898282)], REPO, NOW)
    assert gate_needs_refresh([run(event="workflow_dispatch", title=CLOCK_TITLE)], REPO, NOW)
    assert gate_needs_refresh([run(event="workflow_dispatch", actor=41898282)], REPO, NOW)
    assert gate_needs_refresh([run(event="push"), run(repo="fork/Icarus"), run(age=5)], REPO, NOW)


def test_pending_work_is_left_to_finish_and_failed_work_is_eligible_for_retry():
    assert not gate_needs_refresh([run(status="queued", conclusion=None)], REPO, NOW)
    assert gate_needs_refresh([run(conclusion="failure"), run(age=5)], REPO, NOW)
    with pytest.raises(ValueError, match="completion time"):
        gate_needs_refresh([run(age=-1)], REPO, NOW)


def test_clock_is_main_only_queues_its_successor_and_uses_the_existing_gate():
    root = Path(__file__).resolve().parents[1] / ".github/workflows"
    clock = (root / "federation-gate-clock.yml").read_text()
    gate = (root / "live-engine-federation-gate.yml").read_text()
    source = Path(gate_clock.__file__).read_text()
    assert "github.ref == 'refs/heads/main'" in clock
    assert 'cancel-in-progress: false' in clock
    assert 'gh workflow run federation-gate-clock.yml' in clock
    assert 'python -m tools.federation_gate_clock' in clock
    assert 'sleep 3600' in clock
    assert f"inputs.origin == 'gate-clock' && '{CLOCK_TITLE}'" in gate
    assert "clock_parent_run_id:" in gate
    assert "clock_parent_run_attempt:" in gate
    assert "clock_parent_run_id=" in source
    assert "clock_parent_run_attempt=" in source
    assert '17 */6 * * *' in gate


def test_live_diagnostics_are_separate_and_require_a_completed_comparison():
    gate = (Path(__file__).resolve().parents[1] / ".github/workflows/live-engine-federation-gate.yml").read_text()
    before, comparison = gate.split("id: compare_live_packet")
    assert "name: federation-acceptance-candidate-" in before
    assert "path: .federation-review/" in before
    assert "--check-published" in before
    comparator, upload = comparison.split('exit "$validation_status"')
    assert "> live-review-status.json" in comparator
    assert "steps.compare_live_packet.outcome == 'success' || steps.compare_live_packet.outcome == 'failure'" in upload
    assert "name: federation-live-review-status-" in upload
    assert "path: live-review-status.json\n" in upload
    assert "stderr" not in upload


def test_fallback_dispatch_reports_the_exact_clock_parent_run(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("GITHUB_RUN_ID", "987654321")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "3")
    monkeypatch.setattr(gate_clock.subprocess, "check_output",
                        lambda *args, **kwargs: json.dumps({"workflow_runs": []}).encode())
    dispatched = []
    monkeypatch.setattr(gate_clock.subprocess, "run", lambda args, **kwargs: dispatched.append(args))

    gate_clock.main()

    assert len(dispatched) == 1
    command = dispatched[0]
    assert ["-f", "origin=gate-clock"] == command[command.index("-f"):command.index("-f") + 2]
    assert "clock_parent_run_id=987654321" in command
    assert "clock_parent_run_attempt=3" in command
