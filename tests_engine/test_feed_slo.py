"""Focused tests for recorded feed freshness/gap/latency SLO evaluation."""
from datetime import datetime, timedelta, timezone

import pytest

from icarus_engine.feed_slo import (
    FEED_SLO_SCHEMA,
    FeedReceipt,
    FeedSLOConfig,
    FeedSLOError,
    evaluate_feed_slo,
)

T0 = datetime(2026, 12, 3, 14, 30, tzinfo=timezone.utc)
NOW = T0 + timedelta(seconds=10)


def receipt(
    *,
    stream="feed",
    sequence=1,
    event_ts=T0,
    receipt_ts=None,
    source="fixture",
    received_events=10,
    gap_events=0,
):
    return FeedReceipt(
        stream=stream,
        sequence=sequence,
        event_ts=event_ts,
        receipt_ts=receipt_ts or event_ts + timedelta(seconds=1),
        source=source,
        received_events=received_events,
        gap_events=gap_events,
    )


def config(**kw):
    defaults = dict(
        max_staleness_s=10.0,
        max_gap_rate=0.01,
        min_completeness=0.99,
        max_latency_p95_s=2.0,
        max_samples=100,
    )
    defaults.update(kw)
    return FeedSLOConfig(**defaults)


def test_healthy_stream_passes_all_thresholds():
    result = evaluate_feed_slo(
        [receipt(sequence=1), receipt(sequence=2, event_ts=T0 + timedelta(seconds=1))],
        config=config(),
        now=NOW,
    )
    assert result["schema"] == FEED_SLO_SCHEMA
    assert result["overall_passes"] is True
    entry = result["streams"]["feed"]
    assert entry["receipts"] == 2
    assert entry["received_events"] == 20
    assert entry["gap_events"] == 0
    assert entry["completeness"] == 1.0
    assert entry["gap_rate"] == 0.0
    assert entry["staleness_s"] == pytest.approx(8.0)
    assert entry["checks"]["staleness"]["passes"] is True
    assert result["contract"]["liveness_proof"] is False
    assert result["execution_authorized"] is False
    assert result["production_decision_authorized"] is False


def test_stale_and_late_stream_fails_with_explicit_values():
    result = evaluate_feed_slo(
        [receipt(receipt_ts=T0 + timedelta(seconds=1), event_ts=T0)],
        config=config(max_staleness_s=5.0, max_latency_p95_s=0.5),
        now=NOW,
    )
    entry = result["streams"]["feed"]
    assert result["overall_passes"] is False
    assert entry["checks"]["staleness"] == dict(
        value=9.0, threshold=5.0, comparison="<=", passes=False
    )
    assert entry["checks"]["latency_p95"]["passes"] is False
    assert "staleness" in {name for name, check in entry["checks"].items() if not check["passes"]}


def test_sequence_and_reported_gaps_are_counted_without_inventing_rows():
    result = evaluate_feed_slo(
        [
            receipt(sequence=1),
            receipt(sequence=4, event_ts=T0 + timedelta(seconds=1), gap_events=1),
        ],
        config=config(max_gap_rate=0.20, min_completeness=0.80),
        now=NOW,
    )
    entry = result["streams"]["feed"]
    assert entry["sequence_gap_events"] == 2
    assert entry["reported_gap_events"] == 1
    assert entry["sequence_discontinuities"] == 1
    assert entry["gap_events"] == 3
    assert entry["received_events"] == 20
    assert entry["expected_events"] == 23
    assert entry["completeness"] == pytest.approx(20 / 23)
    assert entry["gap_rate"] == pytest.approx(3 / 23)
    assert entry["checks"]["gap_rate"]["passes"] is True
    assert entry["checks"]["completeness"]["passes"] is True
    assert entry["gap_accounting"] == {
        "basis": "reported_gap_events_are_additional",
        "denominator_basis": "conservative_union_upper_bound",
        "reported_gap_overlap_possible": True,
        "initial_sequence": 1,
        "initial_sequence_gap_unknown": False,
    }
    assert result["contract"]["missing_data_inferred"] is False


def test_unknown_initial_sequence_is_flagged_and_does_not_pass_by_default():
    result = evaluate_feed_slo(
        [receipt(sequence=100)], config=config(), now=NOW
    )
    entry = result["streams"]["feed"]
    assert entry["gap_events"] == 0
    assert entry["gap_accounting"]["initial_sequence"] == 100
    assert entry["gap_accounting"]["initial_sequence_gap_unknown"] is True
    assert entry["checks"]["initial_sequence_baseline"]["passes"] is False
    assert entry["passes"] is False
    assert result["overall_passes"] is False


def test_unknown_initial_sequence_can_be_explicitly_accepted():
    result = evaluate_feed_slo(
        [receipt(sequence=100)],
        config=config(allow_unknown_initial_sequence=True),
        now=NOW,
    )
    entry = result["streams"]["feed"]
    assert entry["checks"]["initial_sequence_baseline"]["passes"] is True
    assert result["overall_passes"] is True


def test_duplicate_and_out_of_order_sequences_are_rejected():
    with pytest.raises(FeedSLOError, match="duplicate sequence"):
        evaluate_feed_slo([receipt(sequence=1), receipt(sequence=1)], config=config(), now=NOW)
    with pytest.raises(FeedSLOError, match="out-of-order"):
        evaluate_feed_slo([receipt(sequence=2), receipt(sequence=1)], config=config(), now=NOW)


def test_latency_percentiles_are_deterministic():
    event = T0
    rows = [
        receipt(
            sequence=index + 1,
            event_ts=event,
            receipt_ts=event + timedelta(seconds=index),
        )
        for index in range(5)
    ]
    result = evaluate_feed_slo(rows, config=config(max_staleness_s=20.0), now=NOW)
    latency = result["streams"]["feed"]["latency_s"]
    assert latency == {"p50": 2.0, "p95": 4.0, "p99": 4.0}
    again = evaluate_feed_slo(rows, config=config(max_staleness_s=20.0), now=NOW)
    assert again == result


def test_threshold_boundaries_are_inclusive():
    result = evaluate_feed_slo(
        [receipt(event_ts=NOW - timedelta(seconds=7), receipt_ts=NOW - timedelta(seconds=5))],
        config=config(
            max_staleness_s=5.0,
            max_gap_rate=0.0,
            min_completeness=1.0,
            max_latency_p95_s=2.0,
        ),
        now=NOW,
    )
    entry = result["streams"]["feed"]
    assert entry["staleness_s"] == 5.0
    assert entry["latency_s"]["p95"] == 2.0
    assert entry["checks"]["staleness"]["passes"] is True
    assert entry["checks"]["latency_p95"]["passes"] is True
    assert result["overall_passes"] is True


def test_p99_check_is_only_present_when_configured():
    rows = [receipt()]
    without = evaluate_feed_slo(rows, config=config(), now=NOW)
    assert "latency_p99" not in without["streams"]["feed"]["checks"]
    with_p99 = evaluate_feed_slo(rows, config=config(max_latency_p99_s=1.0), now=NOW)
    assert "latency_p99" in with_p99["streams"]["feed"]["checks"]
    assert with_p99["streams"]["feed"]["checks"]["latency_p99"]["passes"] is True


def test_multiple_streams_are_kept_separate_and_one_failure_breaks_overall():
    result = evaluate_feed_slo(
        [
            receipt(
                stream="a",
                sequence=1,
                event_ts=T0 + timedelta(seconds=7),
                receipt_ts=T0 + timedelta(seconds=8),
            ),
            receipt(
                stream="b",
                sequence=1,
                event_ts=T0 - timedelta(seconds=10),
                receipt_ts=T0 - timedelta(seconds=10),
            ),
        ],
        config=config(max_staleness_s=5.0),
        now=NOW,
    )
    assert set(result["streams"]) == {"a", "b"}
    assert result["streams"]["a"]["passes"] is True
    assert result["streams"]["b"]["passes"] is False
    assert result["overall_passes"] is False


def test_stream_filter_rejects_mixed_identities_and_selects_one_stream():
    rows = [receipt(stream="a"), receipt(stream="b")]
    with pytest.raises(FeedSLOError, match="identities"):
        evaluate_feed_slo(rows, config=config(), now=NOW, stream="a")
    selected = evaluate_feed_slo(
        [receipt(stream="a")], config=config(), now=NOW, stream="a"
    )
    assert selected["stream_filter"] == "a"
    assert set(selected["streams"]) == {"a"}


def test_bounded_sample_limit_is_explicit_not_silent():
    rows = [receipt(sequence=1), receipt(sequence=2)]
    with pytest.raises(FeedSLOError, match="max_samples"):
        evaluate_feed_slo(rows, config=config(max_samples=1), now=NOW)


def test_receipt_contract_rejects_malformed_values():
    with pytest.raises(FeedSLOError, match="stream"):
        receipt(stream=" ")
    with pytest.raises(FeedSLOError, match="source"):
        receipt(source="")
    with pytest.raises(FeedSLOError, match="sequence"):
        receipt(sequence=0)
    with pytest.raises(FeedSLOError, match="received_events"):
        receipt(received_events=0)
    with pytest.raises(FeedSLOError, match="gap_events"):
        receipt(gap_events=-1)
    with pytest.raises(FeedSLOError, match="timezone-aware"):
        receipt(event_ts=datetime(2026, 12, 3, 14, 30))
    with pytest.raises(FeedSLOError, match="later than receipt_ts"):
        receipt(event_ts=T0, receipt_ts=T0 - timedelta(seconds=1))


def test_evaluator_rejects_empty_bad_types_future_receipts_and_bad_now():
    with pytest.raises(FeedSLOError, match="not be empty"):
        evaluate_feed_slo([], config=config(), now=NOW)
    with pytest.raises(FeedSLOError, match="FeedReceipt"):
        evaluate_feed_slo([object()], config=config(), now=NOW)
    with pytest.raises(FeedSLOError, match="later than the evaluation time"):
        evaluate_feed_slo([receipt(receipt_ts=NOW + timedelta(seconds=1))], config=config(), now=NOW)
    with pytest.raises(FeedSLOError, match="timezone-aware"):
        evaluate_feed_slo([receipt()], config=config(), now=datetime(2026, 12, 3, 14, 30))


def test_config_rejects_invalid_thresholds():
    with pytest.raises(FeedSLOError, match="max_staleness_s"):
        FeedSLOConfig(max_staleness_s=-1)
    with pytest.raises(FeedSLOError, match="max_gap_rate"):
        FeedSLOConfig(max_gap_rate=1.1)
    with pytest.raises(FeedSLOError, match="min_completeness"):
        FeedSLOConfig(min_completeness=1.1)
    with pytest.raises(FeedSLOError, match="max_latency_p95_s"):
        FeedSLOConfig(max_latency_p95_s=-1)
    with pytest.raises(FeedSLOError, match="max_samples"):
        FeedSLOConfig(max_samples=0)
