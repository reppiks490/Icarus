"""Cross-layer decision trace: real research/feed/risk/execution evidence."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from icarus_engine.decision_trace import DecisionTrace, DecisionTraceError
from icarus_engine.feed_slo import FeedReceipt, FeedSLOConfig, evaluate_feed_slo
from icarus_engine.statistical_validity import qualification_gate
from icarus_futures.engine import ExecutionEngine
from icarus_futures.journal import Journal
from icarus_futures.orders import Intent
from icarus_futures.risk import PortfolioState, RiskGovernor
from icarus_futures.venue import SimVenue

NOW = datetime(2026, 10, 5, 14, 0, tzinfo=timezone.utc)
SYM = "MNQZ26"


def _evidence():
    research = qualification_gate(
        {"deflated_sharpe": 1.4, "confidence": 0.95},
        {"pbo": 0.10, "pbo_defined": True},
    )
    feed = evaluate_feed_slo(
        [
            FeedReceipt("nq", 1, NOW - timedelta(seconds=1), NOW, "fixture"),
            FeedReceipt("nq", 2, NOW - timedelta(seconds=1), NOW, "fixture"),
        ],
        config=FeedSLOConfig(max_staleness_s=30, min_completeness=0.9, max_gap_rate=0.2),
        now=NOW,
    )
    return research, feed


def _sim_execution(tmp_path):
    venue = SimVenue()
    journal = Journal(str(tmp_path / "execution.jsonl"))
    engine = ExecutionEngine(venue, RiskGovernor(), journal, mode="SIM")
    engine.state.marks[SYM] = 20000.0
    engine.state.data_age_s[SYM] = 1.0
    intent = Intent("trace-1", SYM, "BUY", 1, "MARKET", signal_ts=NOW.isoformat())
    state = PortfolioState(marks={SYM: 20000.0}, data_age_s={SYM: 1.0})
    decision = RiskGovernor().evaluate(intent, state, NOW)
    receipt = engine.submit(intent, NOW)
    venue.mark(SYM, 20000.0)
    engine.pump()
    order = engine.book.orders[receipt["order_id"]]
    records = journal.replay()
    execution = {
        "order_id": receipt["order_id"],
        "status": order.state.value,
        "filled": order.filled,
        "journal_hash": records[-1]["hash"],
    }
    return decision, intent, execution, records


def test_real_cross_layer_trace_replays_and_summarizes(tmp_path):
    research, feed = _evidence()
    decision, intent, execution, records = _sim_execution(tmp_path)
    trace = DecisionTrace(tmp_path / "trace", "decision-a")
    record = trace.record_decision(
        research=research,
        feed=feed,
        risk=asdict(decision),
        intent=asdict(intent),
        execution=execution,
        journal_hash=execution["journal_hash"],
        at=NOW.isoformat(),
    )

    assert record["kind"] == "decision"
    assert record["trace_id"] == "decision-a"
    assert research["passed"] is True
    assert execution["status"] == "FILLED"
    assert records[-1]["kind"] == "venue_event"

    verification = trace.verify()
    assert verification["ok"] is True
    assert verification["event_count"] == 1
    assert verification["kinds"] == ["decision"]
    assert verification["execution_authorized"] is False
    assert verification["production_decision_authorized"] is False

    restarted = DecisionTrace(tmp_path / "trace", "decision-a")
    replay = restarted.replay()
    assert replay == [record]
    assert restarted.summary()["has_decision"] is True

    payload = record["payload"]
    assert payload["research"]["schema"] == "icarus.statistical-validity-gate/1"
    assert payload["feed"]["schema"] == "icarus.feed-slo/1"
    assert payload["risk"]["allowed"] is True
    assert payload["execution"]["journal_hash"] == records[-1]["hash"]
    assert payload["journal_linkage"] == "unverified_correlation"
    assert payload["execution_authorized"] is False


def test_execution_engine_emits_the_trace_at_the_boundary(tmp_path):
    research, feed = _evidence()
    venue = SimVenue()
    journal = Journal(str(tmp_path / "execution.jsonl"))
    trace = DecisionTrace(tmp_path / "trace", "boundary")
    engine = ExecutionEngine(
        venue, RiskGovernor(), journal, mode="SIM", trace=trace,
        trace_context={"research": research, "feed": feed},
    )
    engine.state.marks[SYM] = 20000.0
    engine.state.data_age_s[SYM] = 1.0
    intent = Intent("trace-boundary", SYM, "BUY", 1, "MARKET", signal_ts=NOW.isoformat())
    receipt = engine.submit(intent, NOW)

    result = trace.verify()
    assert result["ok"] is True
    assert result["kinds"] == ["decision", "execution"]
    assert trace.replay()[1]["payload"]["journal_hash"] == journal.last_hash
    assert trace.replay()[1]["payload"]["journal_linkage"] == "current_journal_tail"
    assert trace.replay()[0]["payload"]["research"]["schema"] == "icarus.statistical-validity-gate/1"
    assert trace.replay()[0]["payload"]["feed"]["schema"] == "icarus.feed-slo/1"
    assert receipt["status"] in {"SUBMITTED", "WORKING", "FILLED"}


class _FlakySink:
    def __init__(self):
        self.fail_pre = True
        self.fail_post = False
        self.decisions = []

    def record_decision(self, **payload):
        if self.fail_pre:
            raise RuntimeError("pre-send trace unavailable")
        self.decisions.append(payload)
        return payload

    def append(self, kind, payload, *, at=None):
        if self.fail_post:
            raise RuntimeError("post-send trace unavailable")
        return dict(kind=kind, payload=payload, at=at)


def test_pre_send_trace_failure_leaves_no_order_and_allows_retry(tmp_path):
    venue = SimVenue()
    journal = Journal(str(tmp_path / "execution.jsonl"))
    sink = _FlakySink()
    engine = ExecutionEngine(venue, RiskGovernor(), journal, mode="SIM", trace=sink)
    engine.state.marks[SYM] = 20000.0
    engine.state.data_age_s[SYM] = 1.0
    intent = Intent("pre-send", SYM, "BUY", 1, "MARKET", signal_ts=NOW.isoformat())

    with pytest.raises(RuntimeError, match="pre-send trace unavailable"):
        engine.submit(intent, NOW)
    assert engine.book.orders == {}
    assert not Path(journal.path).exists() or journal.replay() == []
    assert venue._orders == {}

    sink.fail_pre = False
    receipt = engine.submit(intent, NOW)
    assert receipt["order_id"] == intent.intent_id
    assert receipt["status"] in {"SUBMITTED", "WORKING", "FILLED"}
    assert len(venue._orders) == 1
    assert len(sink.decisions) == 1


def test_post_send_trace_failure_is_visible_and_does_not_undo_the_order(tmp_path):
    venue = SimVenue()
    journal = Journal(str(tmp_path / "execution.jsonl"))
    sink = _FlakySink()
    sink.fail_pre = False
    sink.fail_post = True
    engine = ExecutionEngine(venue, RiskGovernor(), journal, mode="SIM", trace=sink)
    engine.state.marks[SYM] = 20000.0
    engine.state.data_age_s[SYM] = 1.0
    intent = Intent("post-send", SYM, "BUY", 1, "MARKET", signal_ts=NOW.isoformat())
    receipt = engine.submit(intent, NOW)

    assert receipt["order_id"] == intent.intent_id
    assert "post-send trace unavailable" in receipt["trace_error"]
    assert engine.book.orders[receipt["order_id"]].state.value in {"SUBMITTED", "WORKING", "FILLED"}
    assert len(venue._orders) == 1
    assert any("decision trace write failed" in alarm for alarm in engine.book.alarms)


def test_concurrent_appends_keep_one_valid_chain(tmp_path):
    trace = DecisionTrace(tmp_path / "trace", "concurrent")
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda index: trace.append("research", {"index": index}), range(8)))

    result = trace.verify()
    assert result["ok"] is True
    assert result["event_count"] == 8
    assert [event["sequence"] for event in trace.replay()] == list(range(1, 9))


def test_journal_failure_leaves_no_order_and_allows_retry(tmp_path, monkeypatch):
    venue = SimVenue()
    journal = Journal(str(tmp_path / "execution.jsonl"))
    trace = DecisionTrace(tmp_path / "trace", "journal-failure")
    original_append = journal.append
    failed = [False]

    def flaky_append(kind, payload):
        if kind == "intent" and not failed[0]:
            failed[0] = True
            raise OSError("journal unavailable")
        return original_append(kind, payload)

    monkeypatch.setattr(journal, "append", flaky_append)
    engine = ExecutionEngine(venue, RiskGovernor(), journal, mode="SIM", trace=trace)
    engine.state.marks[SYM] = 20000.0
    engine.state.data_age_s[SYM] = 1.0
    intent = Intent("journal-failure", SYM, "BUY", 1, "MARKET", signal_ts=NOW.isoformat())

    with pytest.raises(OSError, match="journal unavailable"):
        engine.submit(intent, NOW)
    assert engine.book.orders == {}
    assert venue._orders == {}

    receipt = engine.submit(intent, NOW)
    assert receipt["order_id"] == intent.intent_id
    assert len(venue._orders) == 1
    assert trace.verify()["ok"] is True


def test_trace_terminates_valid_unterminated_tail_before_append(tmp_path):
    trace = DecisionTrace(tmp_path / "trace", "unterminated")
    trace.append("research", {"passed": True})
    trace.path.write_text(trace.path.read_text(encoding="utf-8").rstrip("\n"), encoding="utf-8")

    trace.append("feed", {"overall_passes": True})
    assert trace.verify()["ok"] is True
    assert trace.verify()["event_count"] == 2
    assert trace.path.read_text(encoding="utf-8").endswith("\n")


def test_tampered_payload_fails_closed(tmp_path):
    trace = DecisionTrace(tmp_path / "trace", "tamper")
    trace.append("research", {"passed": True})

    path = trace.path
    line = json.loads(path.read_text(encoding="utf-8"))
    line["payload"]["passed"] = False
    path.write_text(json.dumps(line, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")

    result = trace.verify()
    assert result["ok"] is False
    assert "digest" in result["errors"][0] or "hash" in result["errors"][0]


def test_append_refuses_authority_escalation_and_non_finite_values(tmp_path):
    trace = DecisionTrace(tmp_path / "trace", "guards")
    with pytest.raises(DecisionTraceError):
        trace.append("risk", {"execution_authorized": True})
    with pytest.raises(DecisionTraceError):
        trace.append("risk", {"nested": {"production_decision_authorized": True}})
    with pytest.raises(DecisionTraceError):
        trace.append("risk", {"value": float("nan")})
    with pytest.raises(DecisionTraceError):
        trace.append("risk", {"nested": ({"execution_authorized": True},)})
    with pytest.raises(DecisionTraceError):
        trace.append("not-a-layer", {"value": 1})


def test_torn_tail_is_not_silently_ignored(tmp_path):
    trace = DecisionTrace(tmp_path / "trace", "torn")
    trace.append("research", {"passed": True})
    with trace.path.open("a", encoding="utf-8") as handle:
        handle.write("{")

    result = trace.verify()
    assert result["ok"] is False
    assert "invalid JSON" in result["errors"][0]
    with pytest.raises(DecisionTraceError):
        trace.append("feed", {"overall_passes": True})


def test_record_decision_requires_the_core_layers(tmp_path):
    trace = DecisionTrace(tmp_path / "trace", "incomplete")
    with pytest.raises(DecisionTraceError):
        trace.record_decision(
            research={}, risk={}, intent={}, execution={}
        )
