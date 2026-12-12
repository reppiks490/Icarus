"""Synthetic receipt controls for the shadow emulator."""
from dataclasses import replace

import pytest

from icarus_engine.assets import parse_spec
from icarus_engine.bar_receipts import (
    ShadowBarBatch, ShadowBarMember, make_bar_batch_receipt, shadow_bar_matches,
)
from icarus_engine.emulator import Emulator
from icarus_engine.pine.timeframe import Aggregator, Bar
from icarus_engine.runtime import AssetRunner, Journal, RunnerConfig
from icarus_engine.shadow_twin import MirroredEmulator
from icarus_engine.strategy.inputs import Inputs


SESSION = ("fixture-calendar", "regular", "session-1")
ROWS = (Bar(120, 10, 13, 9, 12, 4), Bar(180, 12, 14, 11, 13, 5))
AGGREGATED = Bar(120, 10, 14, 9, 13, 9)
CONTEXT = dict(instrument_id="fixture:index:X", provider="fixture", symbol="X", session=SESSION, end_ts=240)


def receipt_for(rows=ROWS, **overrides):
    fields = dict(instrument_id="fixture:index:X", provider="fixture",
                  expected_provider_symbol="X", observed_provider_symbol="X",
                  interval_seconds=60, requested_start_ts=120, requested_end_ts=240,
                  fetched_at_ns=1, received_at_ns=2, entitlement_status="VERIFIED",
                  session_validation_status="VERIFIED", bar_close_status="VERIFIED",
                  session_scope=SESSION, expected_bar_timestamps=(120, 180),
                  alignment_validator=lambda ts: ts % 60 == 0)
    return make_bar_batch_receipt(bars=rows, **(fields | overrides))[1]


def batch_members():
    batch = ShadowBarBatch(receipt_for(), ROWS)
    return tuple(ShadowBarMember(batch, i) for i in range(len(ROWS)))


def test_qualified_lineage_survives_aggregation():
    first, second = batch_members()
    agg = Aggregator(2, track_members=True)
    assert agg.push(ROWS[0], member=first) == []
    assert agg.push(ROWS[1], member=second) == [AGGREGATED]
    assert agg.closed_members[120] == (first, second)
    twin = MirroredEmulator(Emulator())
    twin.process_bar(AGGREGATED, 0, real_bar=AGGREGATED, members=agg.closed_members[120], **CONTEXT)
    assert twin.shadow.last_bar == twin.primary.last_bar == AGGREGATED
    assert twin.summary()["execution_authorized"] is False


@pytest.mark.parametrize("start", [180, 240])
def test_next_verified_bar_must_start_at_or_after_previous_end(start):
    twin = MirroredEmulator(Emulator())
    twin.process_bar(AGGREGATED, 0, real_bar=AGGREGATED, members=batch_members(), **CONTEXT)
    row = replace(ROWS[1], ts=start)
    receipt = receipt_for((row,), requested_start_ts=start, requested_end_ts=start + 60,
                          expected_bar_timestamps=(start,))
    member = ShadowBarMember(ShadowBarBatch(receipt, (row,)), 0)
    context = CONTEXT | {"end_ts": start + 60}
    assert shadow_bar_matches(row, (member,), **context)
    twin.process_bar(row, 1, real_bar=row, members=(member,), **context)
    assert twin.primary.last_bar == row
    if start == 180:
        assert twin.status == "INVALID"
        assert twin.shadow.last_bar == AGGREGATED
        assert twin.summary()["last_verified_source"]["end_ts"] == 240
    else:
        assert twin.enabled
        assert twin.shadow.last_bar == row
        assert twin.summary()["last_verified_source"]["end_ts"] == 300


def test_backtest_chart_hook_preserves_receipt_during_rewarm(monkeypatch):
    spec = parse_spec("NQ@1")
    runner = AssetRunner(RunnerConfig(spec=spec, inputs=Inputs(), shadow_real_fills=True),
                         Journal(":memory:"), feeds={})
    row = replace(ROWS[0], ts=1_704_207_600)
    receipt = receipt_for(
        (row,), instrument_id=f"icarus:{spec.kind}:{runner.symbol.upper()}", provider=spec.feed,
        expected_provider_symbol=spec.ticker, observed_provider_symbol=spec.ticker,
        requested_start_ts=row.ts, requested_end_ts=row.ts + 60, expected_bar_timestamps=(row.ts,),
        session_scope=(runner.cal.name, runner.cal.session, runner.cal.session_id(row.ts)),
    )
    member = ShadowBarMember(ShadowBarBatch(receipt, (row,)), 0)
    original = runner._on_chart_bar
    calls = []

    def hooked(real, live):
        calls.append((real, live))
        original(real, live)

    monkeypatch.setattr(runner, "_on_chart_bar", hooked)
    runner.on_sub_bar(row, 1, live=False, member=member)
    assert runner.em.shadow.last_bar == row
    runner.warm = True
    runner.rewarm(Inputs())
    assert calls == [(row, False), (row, False)]
    assert runner.subbars == [(row, 1)]
    assert runner.em.shadow.last_bar == row
    assert runner.em.summary()["last_verified_source"]["receipt_id"] == receipt.receipt_id


@pytest.mark.parametrize("override", [
    {"entitlement_status": "UNKNOWN"}, {"session_validation_status": "UNKNOWN"},
    {"bar_close_status": "UNKNOWN"}, {"provider_mapping_status": "UNKNOWN"},
    {"alignment_validator": None}, {"expected_bar_timestamps": None}, {"session_scope": None},
])
def test_missing_evidence_cannot_create_members(override):
    with pytest.raises(ValueError):
        ShadowBarBatch(receipt_for(**override), ROWS)


def test_tampering_with_rows_or_scope_breaks_binding():
    receipt = receipt_for()
    with pytest.raises(ValueError):
        ShadowBarBatch(receipt, (replace(ROWS[0], v=40), ROWS[1]))
    with pytest.raises(ValueError):
        ShadowBarBatch(replace(receipt, session_scope=("fixture-calendar", "regular", "other")), ROWS)


@pytest.mark.parametrize("override", [
    {"instrument_id": "fixture:index:Y"}, {"provider": "other"}, {"symbol": "Y"},
    {"session": ("fixture-calendar", "overnight", "session-1")},
    {"session": ("fixture-calendar", "regular", "session-2")}, {"end_ts": 300},
])
def test_wrong_context_degrades_only_shadow(override):
    twin = MirroredEmulator(Emulator())
    twin.process_bar(AGGREGATED, 0, real_bar=AGGREGATED, members=batch_members(), **(CONTEXT | override))
    assert twin.primary.last_bar == AGGREGATED
    assert twin.shadow.last_bar is None
    assert twin.status == "DEGRADED"
    assert twin.summary()["execution_authorized"] is False


@pytest.mark.parametrize(("field", "value"), [
    ("ts", 121), ("o", 12), ("h", 15), ("l", 8), ("c", 12), ("v", 8),
])
def test_changed_aggregate_cannot_borrow_receipt(field, value):
    assert not shadow_bar_matches(replace(AGGREGATED, **{field: value}), batch_members(), **CONTEXT)


def test_rejects_missing_reordered_out_of_range_and_mixed_members():
    first, second = batch_members()
    other = ShadowBarBatch(receipt_for(provider="another-source"), ROWS)
    for members in ((), (first,), (second, first), (first, first),
                    (first, ShadowBarMember(first.batch, 9)), (first, ShadowBarMember(other, 1))):
        assert not shadow_bar_matches(AGGREGATED, members, **CONTEXT)


def test_aggregation_withholds_lineage_for_transformed_plain_and_wrong_interval_inputs():
    first, second = batch_members()
    for row, member in ((ROWS[0], None), (replace(ROWS[0], v=9), first), (ROWS[0], second)):
        agg = Aggregator(2, track_members=True)
        assert not agg.push(row, member=member)
        closed, = agg.push(ROWS[1], member=second)
        assert closed.c == AGGREGATED.c
        assert agg.closed_members == {}
    agg = Aggregator(2, track_members=True)
    assert agg.push(ROWS[0], sub_minutes=2, member=first) == [ROWS[0]]
    assert agg.closed_members == {}


def test_partial_stale_bucket_does_not_claim_complete_receipt():
    first, _ = batch_members()
    agg = Aggregator(2, track_members=True)
    assert not agg.push(ROWS[0], member=first)
    partial = agg.flush_if_stale(250)
    assert partial == ROWS[0]
    assert not shadow_bar_matches(partial, agg.closed_members[120], **CONTEXT)
