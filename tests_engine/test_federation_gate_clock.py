"""The clock only defers to real canonical work and trusted automatic successes."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re

import pytest

from tools.federation_gate_clock import CLOCK_TITLE, gate_needs_refresh

REPO = "reppiks490/Icarus"
NOW = datetime(2026, 12, 9, 13, tzinfo=timezone.utc)


def run(*, age=1, event="schedule", title="manual", actor=1, status="completed", conclusion="success", repo=REPO):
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
    assert "github.ref == 'refs/heads/main'" in clock
    assert 'cancel-in-progress: false' in clock
    assert 'gh workflow run federation-gate-clock.yml' in clock
    assert 'python -m tools.federation_gate_clock' in clock
    assert 'sleep 3600' in clock
    assert f"inputs.origin == 'gate-clock' && '{CLOCK_TITLE}'" in gate


def test_each_native_gate_slot_has_its_own_daily_trigger():
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/live-engine-federation-gate.yml"
    triggers = re.findall(r"""^\s*- cron:\s*["']?([^"'\n#]+)""", workflow.read_text(), re.MULTILINE)
    times = []
    for expression in triggers:
        minute, hour, *calendar = expression.split()
        assert calendar == ["*", "*", "*"]
        assert hour.isdigit() and minute.isdigit(), "each trigger must cover one daily slot"
        times.append((int(hour), int(minute)))
    assert sorted(times) == [(0, 17), (6, 17), (12, 17), (18, 17)]
