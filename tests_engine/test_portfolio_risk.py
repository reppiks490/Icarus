# CL (Claude, Anthropic) — 2026-10-04 — tests for icarus_futures.risk (portfolio risk governor)
from datetime import datetime, timezone

from icarus_futures.engine import ExecutionEngine
from icarus_futures.journal import Journal
from icarus_futures.orders import Intent
from icarus_futures.risk import PortfolioState, RiskConfig, RiskGovernor
from icarus_futures.venue import SimVenue

NOW = datetime(2026, 10, 5, 14, 0, tzinfo=timezone.utc)


def _st(**kw):
    st = PortfolioState(marks={"MNQZ26": 20000.0, "NQZ26": 20000.0, "ESZ26": 6000.0, "MGCZ26": 2500.0},
                        data_age_s={"MNQZ26": 1, "NQZ26": 1, "ESZ26": 1, "MGCZ26": 1})
    for k, v in kw.items():
        setattr(st, k, v)
    return st


def _it(sym, side, qty, **kw):
    return Intent("t", sym, side, qty, "MARKET", signal_ts="x", **kw)


def test_micro_and_full_size_share_one_economic_budget():
    g = RiskGovernor(RiskConfig(max_full_equiv={"NQ": 1.0}))
    st = _st(positions={"NQZ26": 1})
    d = g.evaluate(_it("MNQZ26", "BUY", 1), st, NOW)
    assert not d.allowed and "ASSET_LIMIT" in d.codes            # 1 NQ + 0.1 = 1.1 > 1.0
    assert g.evaluate(_it("MNQZ26", "BUY", 1), _st(), NOW).allowed


def test_cluster_notional_counts_nq_and_es_together():
    g = RiskGovernor(RiskConfig(max_cluster_notional={"equity_index": 700_000.0}))
    st = _st(positions={"NQZ26": 1})                              # 400k notional
    d = g.evaluate(_it("ESZ26", "BUY", 1), st, NOW)                # +300k = 700k: at the limit
    assert d.allowed
    d = g.evaluate(_it("ESZ26", "BUY", 2), st, NOW)                # +600k = 1.0M
    assert not d.allowed and "CLUSTER_LIMIT" in d.codes


def test_state_gates_each_veto_with_reason_codes():
    g = RiskGovernor(RiskConfig(event_blackouts=[("2026-10-05T13:55:00+00:00", "2026-10-05T14:05:00+00:00", "CPI")]))
    d = g.evaluate(_it("MNQZ26", "BUY", 1), _st(paused=True, broker_mismatch=True,
                                                data_age_s={"MNQZ26": 99}, vol_ratio={"MNQZ26": 5.0}), NOW)
    assert set(d.codes) >= {"GLOBAL_PAUSE", "BROKER_MISMATCH", "STALE_DATA", "VOL_SHOCK", "EVENT_BLACKOUT"}
    assert len(d.reasons) == len(d.codes)


def test_loss_limits():
    g = RiskGovernor(RiskConfig(daily_loss_limit=1000, rolling_loss_limit=2000, rolling_days=3, max_drawdown=3000))
    assert "DAILY_LOSS" in g.evaluate(_it("MNQZ26", "BUY", 1), _st(pnl_today=-1000), NOW).codes
    assert "ROLLING_LOSS" in g.evaluate(_it("MNQZ26", "BUY", 1), _st(pnl_history=[-900, -900], pnl_today=-300), NOW).codes
    assert "DRAWDOWN" in g.evaluate(_it("MNQZ26", "BUY", 1), _st(equity=7000, equity_peak=10000), NOW).codes


def test_reducing_is_always_allowed_and_reduce_only_cannot_add():
    g = RiskGovernor()
    st = _st(positions={"MNQZ26": 3}, paused=True, broker_mismatch=True, pnl_today=-99999)
    assert g.evaluate(_it("MNQZ26", "SELL", 2), st, NOW).allowed
    assert not g.evaluate(_it("MNQZ26", "SELL", 5), st, NOW).allowed            # would flip short
    d = g.evaluate(_it("MNQZ26", "BUY", 1, reduce_only=True), st, NOW)
    assert not d.allowed and d.codes == ["REDUCE_ONLY_WOULD_ADD"]


def test_session_window():
    g = RiskGovernor(RiskConfig(session_windows=[("13:30", "20:00")]))
    assert g.evaluate(_it("MNQZ26", "BUY", 1), _st(), NOW).allowed
    late = datetime(2026, 10, 5, 21, 0, tzinfo=timezone.utc)
    assert "SESSION_CLOSED" in g.evaluate(_it("MNQZ26", "BUY", 1), _st(), late).codes


def _engine(tmp_path, *, cfg, faults=None, journal_name="j.jsonl"):
    venue = SimVenue(faults=dict(faults or {}))
    venue.mark("MNQZ26", 20000.0)
    engine = ExecutionEngine(venue, RiskGovernor(cfg), Journal(str(tmp_path / journal_name)))
    engine.state.marks["MNQZ26"] = 20000.0
    engine.state.data_age_s["MNQZ26"] = 1.0
    return engine, venue


def _limit(side="BUY", qty=1, price=19000.0, ts="order-1", **kw):
    return Intent("t", "MNQZ26", side, qty, "LIMIT", price, signal_ts=ts, **kw)


def test_unfilled_working_orders_reserve_full_equivalent_capacity(tmp_path):
    engine, venue = _engine(tmp_path, cfg=RiskConfig(max_full_equiv={"NQ": 0.1}))

    first = engine.submit(_limit(ts="first"), NOW)
    second = engine.submit(_limit(ts="second"), NOW)

    assert first["status"] == "WORKING"
    assert second["status"] == "VETOED"
    assert "ASSET_LIMIT" in second["codes"]
    assert len(venue.open_orders()) == 1


def test_partial_fill_counts_filled_and_remaining_once(tmp_path):
    engine, venue = _engine(tmp_path, cfg=RiskConfig(max_full_equiv={"NQ": 0.3}),
                             faults={"partial_fill": 1})

    first = engine.submit(_limit(qty=2, ts="partial"), NOW)
    venue.mark("MNQZ26", 19000.0)
    engine.pump()
    order = engine.book.orders[first["order_id"]]
    assert order.filled == 1 and order.remaining == 1

    next_order = engine.submit(_limit(price=18000.0, ts="after-partial"), NOW)

    assert next_order["status"] == "WORKING"  # 0.1 filled + 0.1 remaining + 0.1 candidate
    assert len(venue.open_orders()) == 2


def test_cancel_pending_reserves_until_cancel_ack_is_observed(tmp_path):
    engine, venue = _engine(tmp_path, cfg=RiskConfig(max_full_equiv={"NQ": 0.1}))
    first = engine.submit(_limit(ts="cancel"), NOW)
    order = engine.book.orders[first["order_id"]]

    assert engine.book.on_cancel_requested(order.id)
    venue.cancel(order.broker_id, client_id=order.id)  # Ack is queued but not yet consumed.
    blocked = engine.submit(_limit(ts="before-cancel-ack"), NOW)
    assert blocked["status"] == "VETOED" and "ASSET_LIMIT" in blocked["codes"]

    engine.pump()
    assert engine.book.orders[order.id].state.value == "CANCELLED"
    after_ack = engine.submit(_limit(ts="after-cancel-ack"), NOW)
    assert after_ack["status"] == "WORKING"


def test_opposite_working_orders_do_not_net_against_gross_root_limit():
    g = RiskGovernor(RiskConfig(max_full_equiv={"NQ": 0.2}))
    st = _st(pending_orders=[
        dict(order_id="buy", symbol="MNQZ26", side="BUY", remaining=1, price=19000.0),
        dict(order_id="sell", symbol="MNQZ26", side="SELL", remaining=1, price=21000.0),
    ])

    decision = g.evaluate(_limit(ts="candidate"), st, NOW)

    assert not decision.allowed and "ASSET_LIMIT" in decision.codes


def test_huge_pending_integer_price_fails_closed():
    g = RiskGovernor()
    st = _st(pending_orders=[
        dict(order_id="overflow-price", symbol="MNQZ26", side="BUY", remaining=1, price=10**1000),
    ])

    decision = g.evaluate(_limit(ts="candidate"), st, NOW)

    assert not decision.allowed
    assert decision.codes == ["PENDING_ORDER_STATE_UNKNOWN"]


def test_custom_integer_price_subclass_fails_closed_without_conversion():
    class ExplodingInt(int):
        def __float__(self):
            raise RuntimeError("custom conversion must not run")

    g = RiskGovernor()
    st = _st(pending_orders=[
        dict(order_id="custom-price", symbol="MNQZ26", side="BUY", remaining=1, price=ExplodingInt(20000)),
    ])

    decision = g.evaluate(_limit(ts="candidate"), st, NOW)

    assert not decision.allowed
    assert decision.codes == ["PENDING_ORDER_STATE_UNKNOWN"]


def test_reduce_only_does_not_overclose_after_existing_reduction():
    g = RiskGovernor()
    st = _st(positions={"MNQZ26": 1}, pending_orders=[
        dict(order_id="working-exit", symbol="MNQZ26", side="SELL", remaining=1, price=19000.0),
    ])

    decision = g.evaluate(_limit(side="SELL", ts="second-exit", reduce_only=True), st, NOW)

    assert not decision.allowed and decision.codes == ["REDUCE_ONLY_WOULD_ADD"]


def test_reduce_only_cannot_reduce_unfilled_opposite_pending_order():
    g = RiskGovernor()
    st = _st(pending_orders=[
        dict(order_id="working-entry", symbol="MNQZ26", side="BUY", remaining=1, price=19000.0),
    ])

    decision = g.evaluate(_limit(side="SELL", ts="exit-without-position", reduce_only=True), st, NOW)

    assert not decision.allowed and decision.codes == ["REDUCE_ONLY_WOULD_ADD"]


def test_working_order_reservation_survives_recovery_and_reconciliation(tmp_path):
    cfg = RiskConfig(max_full_equiv={"NQ": 0.1})
    engine, venue = _engine(tmp_path, cfg=cfg)
    first = engine.submit(_limit(ts="persisted"), NOW)
    recovered, _ = _engine(tmp_path, cfg=cfg, journal_name="j.jsonl")
    recovered.venue = venue

    assert recovered.portfolio().pending_orders[0]["remaining"] == 1
    assert recovered.reconcile()["position_mismatch"] == {}
    blocked = recovered.submit(_limit(ts="after-recovery"), NOW)

    assert blocked["status"] == "VETOED" and "ASSET_LIMIT" in blocked["codes"]
    assert len(venue.open_orders()) == 1
