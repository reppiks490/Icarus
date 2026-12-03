"""Regression coverage for bridge actions that can silently misstate risk."""
from __future__ import annotations

from icarus_bridge.brokers import BrokerOrder
from icarus_bridge.brokers.shadow import ShadowBroker
from icarus_bridge.config import Settings
from icarus_bridge.executor import ExecutionEngine
from icarus_bridge.journal import Journal
from icarus_bridge.models import Alert


def _engine(tmp_path, broker=None, **overrides):
    kwargs = dict(execution_mode="shadow", db_path=str(tmp_path / "bridge.db"),
                  log_path=str(tmp_path / "bridge.log"))
    kwargs.update(overrides)
    cfg = Settings(**kwargs)
    journal = Journal(cfg.db_path)
    return cfg, journal, ExecutionEngine(cfg, broker or ShadowBroker({"QQQ": 100.0}), journal)


def _stop_alert(**meta):
    return Alert(event="stop_update", meta={"sys": "RATE", "side": "long", "stop": 95.0,
                                            "ref": 100.0, **meta})


def test_direct_unsupported_event_is_rejected_before_broker_or_position_state(tmp_path):
    """A constructed Alert must not bypass the parser's event allowlist."""
    broker = ShadowBroker({"QQQ": 100.0})
    cfg, journal, engine = _engine(tmp_path, broker)

    res = engine.handle_alert(Alert(event="oder_fill", ticker="QQQ", action="buy", contracts=1,
                                    position_size=1, market_position="long",
                                    prev_market_position="flat"))

    assert res.status == "skipped_unsupported_event"
    assert "unsupported event" in res.note
    assert broker.position("QQQ") == 0
    assert broker.open_orders("QQQ") == []
    assert broker.fills == []
    assert journal.get_state("sym:QQQ", {}) == {}
    row = journal.recent_alerts(1)[0]
    assert row["event"] == "oder_fill"
    assert row["status"] == "skipped_unsupported_event"


def test_stop_update_without_ticker_refuses_ambiguous_open_symbols(tmp_path):
    cfg, journal, engine = _engine(tmp_path, ShadowBroker({"QQQ": 100.0, "SPY": 100.0}))
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})
    journal.set_state("sym:SPY", {"shares": 10, "stop_price": 90.0})
    journal.set_state("last_symbol", "SPY")

    res = engine.handle_alert(_stop_alert())

    assert res.status == "skipped_unmapped"
    assert "more than one symbol" in res.note
    assert journal.get_state("sym:QQQ")["stop_price"] == 90.0
    assert journal.get_state("sym:SPY")["stop_price"] == 90.0


def test_stop_update_without_ticker_uses_a_sole_open_symbol(tmp_path):
    broker = ShadowBroker({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(_stop_alert())

    assert res.status == "executed", res.note
    assert res.symbol == "QQQ"
    assert journal.get_state("sym:QQQ")["stop_price"] == 95.0


def test_stop_update_with_unknown_explicit_ticker_does_not_fall_back(tmp_path):
    broker = ShadowBroker({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})
    journal.set_state("last_symbol", "QQQ")

    res = engine.handle_alert(Alert(event="stop_update", ticker="NOPE",
                                    meta={"sys": "RATE", "side": "long", "stop": 95.0, "ref": 100.0}))

    assert res.status == "skipped_unmapped"
    assert journal.get_state("sym:QQQ")["stop_price"] == 90.0


def test_rejected_stop_replacement_falls_back_to_a_fresh_stop(tmp_path):
    class RejectingReplace(ShadowBroker):
        def replace_stop(self, order_id, stop_price):
            return BrokerOrder(id=order_id, symbol="QQQ", side="sell", qty=10,
                               kind="stop", status="rejected", stop_price=stop_price)

        def cancel_orders(self, symbol=None):
            raise AssertionError("fallback must cancel only the old stop leg")

    broker = RejectingReplace({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 10, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(_stop_alert())

    assert res.status == "executed", res.note
    stops = [o for o in broker.open_orders("QQQ") if o.kind == "stop"]
    assert len(stops) == 1
    assert stops[0].status in ("accepted", "new")
    assert stops[0].stop_price == 95.0


def test_flatten_all_does_not_clear_state_for_an_unconfirmed_close(tmp_path):
    class AcceptedClose(ShadowBroker):
        def close_position(self, symbol):
            q = self.position(symbol)
            return BrokerOrder(id="pending-close", symbol=symbol, side="sell", qty=abs(q),
                               kind="market", status="accepted")

        def wait_filled(self, order_id, timeout=10.0):
            return BrokerOrder(id=order_id, symbol="QQQ", side="sell", qty=10,
                               kind="market", status="accepted")

    broker = AcceptedClose({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    out = engine.flatten_all("test")

    assert out["failed"] == ["QQQ"]
    assert out["closed"][0]["confirmed_flat"] is False
    assert journal.get_state("sym:QQQ")["shares"] == 10


def test_flatten_all_keeps_state_for_a_failed_close(tmp_path):
    class FailingClose(ShadowBroker):
        def close_position(self, symbol):
            raise RuntimeError("broker unavailable")

    broker = FailingClose({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 10, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    out = engine.flatten_all("test")

    assert out["failed"] == ["QQQ"]
    assert [o.stop_price for o in broker.open_orders("QQQ")] == [90.0]
    assert journal.get_state("sym:QQQ")["shares"] == 10


def test_failed_mirror_flat_does_not_clear_position_state(tmp_path):
    class RejectedClose(ShadowBroker):
        def close_position(self, symbol):
            q = self.position(symbol)
            return BrokerOrder(id="rejected-close", symbol=symbol, side="sell", qty=abs(q),
                               kind="market", status="rejected")

        def wait_filled(self, order_id, timeout=10.0):
            return self._orders.get(order_id) or BrokerOrder(
                id=order_id, symbol="QQQ", side="sell", qty=10, kind="market", status="rejected")

    broker = RejectedClose({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(Alert(event="order_fill", ticker="QQQ", action="sell", contracts=10,
                                    position_size=0, market_position="flat",
                                    prev_market_position="long", order_id="Long"))

    assert res.status == "partial"
    assert journal.get_state("sym:QQQ")["shares"] == 10


def test_rejected_entry_does_not_leave_a_protective_stop_for_unfilled_shares(tmp_path):
    class RejectingEntry(ShadowBroker):
        def submit_market(self, symbol, side, qty, *, extended=False):
            return BrokerOrder(id="rejected-entry", symbol=symbol, side=side, qty=qty,
                               kind="market", status="rejected")

        def wait_filled(self, order_id, timeout=10.0):
            return BrokerOrder(id=order_id, symbol="QQQ", side="buy", qty=10,
                               kind="market", status="rejected")

    broker = RejectingEntry({"QQQ": 100.0})
    cfg, journal, engine = _engine(tmp_path, broker)
    res = engine.handle_alert(Alert(event="order_fill", ticker="QQQ", action="buy", contracts=10,
                                    position_size=10, market_position="long",
                                    prev_market_position="flat", order_id="Long"))

    assert res.status == "partial"
    assert broker.open_orders("QQQ") == []
    assert journal.get_state("sym:QQQ", {}) == {}


def test_rejected_bracket_stop_replacement_preserves_take_profit(tmp_path):
    class RejectingBracketReplace(ShadowBroker):
        def replace_stop(self, order_id, stop_price):
            return BrokerOrder(id=order_id, symbol="QQQ", side="sell", qty=10,
                               kind="stop", status="rejected", stop_price=stop_price)

    broker = RejectingBracketReplace({"QQQ": 100.0})
    broker.submit_bracket("QQQ", "buy", 10, take_profit=110.0, stop_loss=90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(_stop_alert())

    assert res.status == "error"
    kinds = sorted(o.kind for o in broker.open_orders("QQQ"))
    assert kinds == ["limit", "stop"]
    assert journal.get_state("sym:QQQ")["stop_price"] == 90.0


def test_rejected_new_stop_restores_the_old_stop(tmp_path):
    class RejectNewStop(ShadowBroker):
        def replace_stop(self, order_id, stop_price):
            return BrokerOrder(id=order_id, symbol="QQQ", side="sell", qty=10,
                               kind="stop", status="rejected", stop_price=stop_price)

        def submit_stop(self, symbol, side, qty, stop_price):
            if stop_price == 95.0:
                return BrokerOrder(id="rejected-new", symbol=symbol, side=side, qty=qty,
                                   kind="stop", status="rejected", stop_price=stop_price)
            return super().submit_stop(symbol, side, qty, stop_price)

    broker = RejectNewStop({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 10, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(_stop_alert())

    assert res.status == "error" and "restored" in res.note
    assert [o.stop_price for o in broker.open_orders("QQQ")] == [90.0]


def test_accepted_but_invisible_stop_replacement_does_not_advance_state(tmp_path):
    class InvisibleReplace(ShadowBroker):
        def replace_stop(self, order_id, stop_price):
            return BrokerOrder(id=order_id, symbol="QQQ", side="sell", qty=10,
                               kind="stop", status="accepted", stop_price=stop_price)

    broker = InvisibleReplace({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 10, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(_stop_alert())

    assert res.status == "error"
    assert [o.stop_price for o in broker.open_orders("QQQ")] == [90.0]
    assert journal.get_state("sym:QQQ")["stop_price"] == 90.0


def test_bracket_reduction_is_not_reported_as_an_executed_order(tmp_path):
    cfg, journal, engine = _engine(
        tmp_path,
        ShadowBroker({"QQQ": 100.0}),
        execution_mode="bracket",
        sizing_mode="fixed_shares",
        fixed_shares_per_contract=20,
        max_position_shares=400,
    )
    engine.broker.submit_market("QQQ", "buy", 400)
    alert = Alert(event="order_fill", ticker="QQQ", action="sell", contracts=5,
                  position_size=5, market_position="long", prev_market_position="long",
                  order_id="Long", meta={"ref": 100.0})

    res = engine.handle_alert(alert)

    assert res.status == "journaled", res.note
    assert res.orders == []


def test_duplicate_bracket_entry_restores_protection_for_an_unprotected_position(tmp_path):
    broker = ShadowBroker({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    cfg, journal, engine = _engine(tmp_path, broker, execution_mode="bracket",
                                   sizing_mode="fixed_shares", fixed_shares_per_contract=1,
                                   max_position_shares=100)
    alert = Alert(event="order_fill", ticker="QQQ", action="buy", contracts=10,
                  position_size=10, market_position="long", prev_market_position="flat",
                  order_id="Long", meta={"ref": 100.0, "sl": 5, "tp1": 10, "tp2": 20})

    res = engine.handle_alert(alert)

    assert res.status == "journaled"
    stops = [o for o in broker.open_orders("QQQ") if o.kind == "stop"]
    assert [o.stop_price for o in stops] == [95.0]
    assert journal.get_state("sym:QQQ")["stop_price"] == 95.0


def test_filled_bracket_without_live_legs_is_not_reported_as_executed(tmp_path):
    class LeglessBracket(ShadowBroker):
        def submit_bracket(self, symbol, side, qty, take_profit, stop_loss):
            order = super().submit_bracket(symbol, side, qty, take_profit, stop_loss)
            for leg in order.legs:
                self._orders.pop(leg.id, None)
            order.legs = []
            return order

    broker = LeglessBracket({"QQQ": 100.0})
    cfg, journal, engine = _engine(tmp_path, broker, execution_mode="bracket",
                                   sizing_mode="fixed_shares", fixed_shares_per_contract=1,
                                   max_position_shares=100)
    alert = Alert(event="order_fill", ticker="QQQ", action="buy", contracts=10,
                  position_size=10, market_position="long", prev_market_position="flat",
                  order_id="Long", meta={"ref": 100.0, "sl": 5, "tp1": 10, "tp2": 20})

    res = engine.handle_alert(alert)

    assert res.status == "partial"
    stops = [o for o in broker.open_orders("QQQ") if o.kind == "stop"]
    assert sum(o.qty for o in stops) == 10
    assert journal.get_state("sym:QQQ")["stop_price"] == 95.0


def test_failed_stop_restore_flattens_instead_of_advertising_the_old_stop(tmp_path):
    class FailAfterSetUp(ShadowBroker):
        def __init__(self, prices):
            super().__init__(prices)
            self.fail_stops = False

        def replace_stop(self, order_id, stop_price):
            return BrokerOrder(id=order_id, symbol="QQQ", side="sell", qty=10,
                               kind="stop", status="rejected", stop_price=stop_price)

        def submit_stop(self, symbol, side, qty, stop_price):
            if self.fail_stops:
                raise RuntimeError("stop endpoint unavailable")
            return super().submit_stop(symbol, side, qty, stop_price)

    broker = FailAfterSetUp({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 10, 90.0)
    broker.fail_stops = True
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(_stop_alert())

    assert res.status == "partial"
    assert broker.position("QQQ") == 0
    assert journal.get_state("sym:QQQ", {}) == {}


def test_wrong_side_stop_is_not_counted_as_protection(tmp_path):
    broker = ShadowBroker({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "buy", 10, 110.0)
    cfg, journal, engine = _engine(tmp_path, broker, execution_mode="bracket",
                                   sizing_mode="fixed_shares", fixed_shares_per_contract=1,
                                   max_position_shares=100)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 110.0})
    alert = Alert(event="order_fill", ticker="QQQ", action="buy", contracts=10,
                  position_size=10, market_position="long", prev_market_position="flat",
                  order_id="Long", meta={"ref": 100.0, "sl": 5, "tp1": 10, "tp2": 20})

    res = engine.handle_alert(alert)

    assert res.status in ("journaled", "partial")
    stops = [o for o in broker.open_orders("QQQ") if o.kind == "stop"]
    assert all(o.side == "sell" for o in stops)
    assert [o.stop_price for o in stops] == [95.0]


def test_wrong_side_bracket_stop_is_not_reported_as_protected(tmp_path):
    class WrongStopSide(ShadowBroker):
        def submit_bracket(self, symbol, side, qty, take_profit, stop_loss):
            order = super().submit_bracket(symbol, side, qty, take_profit, stop_loss)
            order.legs[1].side = "buy"
            return order

    broker = WrongStopSide({"QQQ": 100.0})
    cfg, journal, engine = _engine(tmp_path, broker, execution_mode="bracket",
                                   sizing_mode="fixed_shares", fixed_shares_per_contract=1,
                                   max_position_shares=100)
    alert = Alert(event="order_fill", ticker="QQQ", action="buy", contracts=10,
                  position_size=10, market_position="long", prev_market_position="flat",
                  order_id="Long", meta={"ref": 100.0, "sl": 5, "tp1": 10, "tp2": 20})

    res = engine.handle_alert(alert)

    assert res.status == "partial"
    stops = [o for o in broker.open_orders("QQQ") if o.kind == "stop"]
    assert any(o.side == "sell" and o.stop_price == 95.0 for o in stops)



def test_re_anchor_rejection_keeps_the_existing_stop(tmp_path):
    class RejectTighter(ShadowBroker):
        def submit_market(self, symbol, side, qty, *, extended=False):
            # Quote 100, fill 102 so the fill-based re-anchor differs from the
            # initial quote-based stop.
            o = self._new(symbol, side, qty, "market")
            self._fill(o, 102.0)
            self.prices[symbol] = 102.0
            return o

        def submit_stop(self, symbol, side, qty, stop_price):
            if stop_price > 95.0:
                return BrokerOrder(id="rejected-tighter", symbol=symbol, side=side, qty=qty,
                                   kind="stop", status="rejected", stop_price=stop_price)
            return super().submit_stop(symbol, side, qty, stop_price)

    broker = RejectTighter({"QQQ": 100.0})
    cfg, journal, engine = _engine(tmp_path, broker)
    alert = Alert(event="order_fill", ticker="QQQ", action="buy", contracts=10,
                  position_size=10, market_position="long", prev_market_position="flat",
                  order_id="Long", meta={"ref": 100.0, "sl": 5, "tp1": 10, "tp2": 20})

    res = engine.handle_alert(alert)

    assert res.status == "partial"
    stops = [o for o in broker.open_orders("QQQ") if o.kind == "stop"]
    assert [o.stop_price for o in stops] == [95.0]
    assert journal.get_state("sym:QQQ")["stop_price"] == 95.0


def test_partial_bracket_leg_failure_places_a_cover_stop(tmp_path):
    class RejectSecondStopLeg(ShadowBroker):
        def submit_bracket(self, symbol, side, qty, take_profit, stop_loss):
            order = super().submit_bracket(symbol, side, qty, take_profit, stop_loss)
            if len([o for o in self._orders.values() if o.kind == "bracket"]) == 2:
                order.legs[1].status = "rejected"
            return order

    broker = RejectSecondStopLeg({"QQQ": 100.0})
    cfg, journal, engine = _engine(tmp_path, broker, execution_mode="bracket",
                                   sizing_mode="fixed_shares", fixed_shares_per_contract=10,
                                   max_position_shares=40)
    alert = Alert(event="order_fill", ticker="QQQ", action="buy", contracts=4,
                  position_size=4, market_position="long", prev_market_position="flat",
                  order_id="Long", meta={"ref": 100.0, "sl": 5, "tp1": 10, "tp2": 20})

    res = engine.handle_alert(alert)

    assert res.status == "partial"
    stops = [o for o in broker.open_orders("QQQ") if o.kind == "stop"]
    assert sum(o.qty for o in stops) == 40
    assert journal.get_state("sym:QQQ")["stop_price"] == 95.0



def test_flatten_all_keeps_state_when_residual_orders_cannot_be_canceled(tmp_path):
    class CancelRefused(ShadowBroker):
        def close_position(self, symbol):
            q = self.position(symbol)
            if abs(q) < 1e-9:
                return None
            order = self._new(symbol, "sell" if q > 0 else "buy", abs(q), "market")
            self._fill(order, self.prices.get(symbol, 100.0))
            return order

        def cancel_orders(self, symbol=None):
            raise RuntimeError("cancel endpoint unavailable")

    broker = CancelRefused({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    out = engine.flatten_all("test")

    assert out["failed"] == ["QQQ"]
    assert out["closed"][0]["protection_cleared"] is False
    assert journal.get_state("sym:QQQ")["shares"] == 10



def test_failed_resize_keeps_the_existing_stop(tmp_path):
    class RejectResize(ShadowBroker):
        def submit_market(self, symbol, side, qty, *, extended=False):
            if side == "sell" and qty == 5:
                return BrokerOrder(id="rejected-resize", symbol=symbol, side=side, qty=qty,
                                   kind="market", status="rejected")
            return super().submit_market(symbol, side, qty, extended=extended)

        def wait_filled(self, order_id, timeout=10.0):
            if order_id == "rejected-resize":
                return BrokerOrder(id=order_id, symbol="QQQ", side="sell", qty=5,
                                   kind="market", status="rejected")
            return super().wait_filled(order_id, timeout)

    broker = RejectResize({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 10, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker, sizing_mode="fixed_shares",
                                   fixed_shares_per_contract=1, max_position_shares=100)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})
    alert = Alert(event="order_fill", ticker="QQQ", action="sell", contracts=5,
                  position_size=5, market_position="long", prev_market_position="long",
                  order_id="Long", meta={"ref": 100.0, "sl": 10, "tp1": 10, "tp2": 20})

    res = engine.handle_alert(alert)

    assert res.status == "partial"
    assert [o.stop_price for o in broker.open_orders("QQQ")] == [90.0]
    assert journal.get_state("sym:QQQ")["shares"] == 10


def test_failed_entry_stop_flattens_instead_of_leaving_a_naked_position(tmp_path):
    class RejectStop(ShadowBroker):
        def submit_stop(self, symbol, side, qty, stop_price):
            return BrokerOrder(id="rejected-stop", symbol=symbol, side=side, qty=qty,
                               kind="stop", status="rejected", stop_price=stop_price)

    broker = RejectStop({"QQQ": 100.0})
    cfg, journal, engine = _engine(tmp_path, broker, sizing_mode="fixed_shares",
                                   fixed_shares_per_contract=1, max_position_shares=100)
    alert = Alert(event="order_fill", ticker="QQQ", action="buy", contracts=10,
                  position_size=10, market_position="long", prev_market_position="flat",
                  order_id="Long", meta={"ref": 100.0, "sl": 10, "tp1": 10, "tp2": 20})

    res = engine.handle_alert(alert)

    assert res.status == "partial"
    assert broker.position("QQQ") == 0
    assert journal.get_state("sym:QQQ", {}) == {}



def test_bracket_flat_with_unavailable_cancel_preserves_state_and_orders(tmp_path):
    class NoCancelClose(ShadowBroker):
        def close_position(self, symbol):
            q = self.position(symbol)
            if abs(q) < 1e-9:
                return None
            order = self._new(symbol, "sell" if q > 0 else "buy", abs(q), "market")
            self._fill(order, self.prices.get(symbol, 100.0))
            return order

        def cancel_orders(self, symbol=None):
            return 0

    broker = NoCancelClose({"QQQ": 100.0})
    broker.submit_bracket("QQQ", "buy", 10, take_profit=110.0, stop_loss=90.0)
    cfg, journal, engine = _engine(tmp_path, broker, execution_mode="bracket",
                                   sizing_mode="fixed_shares", fixed_shares_per_contract=1,
                                   max_position_shares=100)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(Alert(event="order_fill", ticker="QQQ", action="sell", contracts=10,
                                    position_size=0, market_position="flat",
                                    prev_market_position="long", order_id="Long"))

    assert res.status == "partial"
    assert broker.position("QQQ") == 0
    assert broker.open_orders("QQQ")
    assert journal.get_state("sym:QQQ")["shares"] == 10


def test_partial_reverse_close_does_not_place_brackets(tmp_path):
    class PartialClose(ShadowBroker):
        def close_position(self, symbol):
            return BrokerOrder(id="partial-close", symbol=symbol, side="sell", qty=10,
                               kind="market", status="partially_filled")

        def wait_filled(self, order_id, timeout=10.0):
            return BrokerOrder(id=order_id, symbol="QQQ", side="sell", qty=10,
                               kind="market", status="partially_filled")

    broker = PartialClose({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    cfg, journal, engine = _engine(tmp_path, broker, execution_mode="bracket")
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(Alert(event="order_fill", ticker="QQQ", action="sell", contracts=10,
                                    position_size=-10, market_position="short",
                                    prev_market_position="long", order_id="Long"))

    assert res.status == "partial"
    assert broker.position("QQQ") == 10
    assert not [o for o in broker.open_orders("QQQ") if o.kind == "bracket"]


def test_stop_update_above_market_is_refused_without_closing_the_position(tmp_path):
    broker = ShadowBroker({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 10, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(Alert(event="stop_update", ticker="QQQ",
                                    meta={"sys": "RATE", "side": "long", "stop": 110.0, "ref": 100.0}))

    assert res.status == "skipped_bad_payload"
    assert broker.position("QQQ") == 10
    assert [o.stop_price for o in broker.open_orders("QQQ")] == [90.0]
    assert journal.get_state("sym:QQQ")["stop_price"] == 90.0


def test_adapter_exception_after_entry_flattens_the_unprotected_position(tmp_path):
    class RaisingStop(ShadowBroker):
        def submit_stop(self, symbol, side, qty, stop_price):
            raise RuntimeError("stop endpoint down")

    broker = RaisingStop({"QQQ": 100.0})
    cfg, journal, engine = _engine(tmp_path, broker, sizing_mode="fixed_shares",
                                   fixed_shares_per_contract=1, max_position_shares=100)
    alert = Alert(event="order_fill", ticker="QQQ", action="buy", contracts=10,
                  position_size=10, market_position="long", prev_market_position="flat",
                  order_id="Long", meta={"ref": 100.0, "sl": 10, "tp1": 10, "tp2": 20})

    res = engine.handle_alert(alert)

    assert res.status == "partial"
    assert broker.position("QQQ") == 0
    assert journal.get_state("sym:QQQ", {}) == {}


def test_same_position_entry_does_not_stack_a_second_stop(tmp_path):
    broker = ShadowBroker({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 10, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})
    alert = Alert(event="order_fill", ticker="QQQ", action="buy", contracts=10,
                  position_size=10, market_position="long", prev_market_position="flat",
                  order_id="Long", meta={"ref": 100.0, "sl": 5, "tp1": 10, "tp2": 20})

    res = engine.handle_alert(alert)

    assert res.status == "executed", res.note
    stops = [o for o in broker.open_orders("QQQ") if o.kind == "stop"]
    assert len(stops) == 1
    assert journal.get_state("sym:QQQ")["stop_price"] == stops[0].stop_price



def test_duplicate_bracket_entry_does_not_close_and_reopen(tmp_path):
    broker = ShadowBroker({"QQQ": 100.0})
    broker.submit_bracket("QQQ", "buy", 10, take_profit=110.0, stop_loss=90.0)
    cfg, journal, engine = _engine(tmp_path, broker, execution_mode="bracket",
                                   sizing_mode="fixed_shares", fixed_shares_per_contract=1,
                                   max_position_shares=100)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})
    before = [(o.id, o.status) for o in broker.open_orders("QQQ")]

    res = engine.handle_alert(Alert(event="order_fill", ticker="QQQ", action="buy", contracts=10,
                                    position_size=10, market_position="long",
                                    prev_market_position="flat", order_id="Long"))

    assert res.status == "journaled"
    assert broker.position("QQQ") == 10
    assert [(o.id, o.status) for o in broker.open_orders("QQQ")] == before


def test_flatten_all_cancels_orphan_orders_on_an_already_flat_symbol(tmp_path):
    broker = ShadowBroker({"QQQ": 100.0})
    broker.submit_stop("QQQ", "sell", 10, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    out = engine.flatten_all("test")

    assert out["failed"] == []
    assert out["cancelled"] == 1
    assert broker.open_orders("QQQ") == []
    assert journal.get_state("sym:QQQ", {}) == {}


def test_failed_close_that_cancels_exits_restores_protection(tmp_path):
    class CancelThenReject(ShadowBroker):
        def close_position(self, symbol):
            q = self.position(symbol)
            if abs(q) < 1e-9:
                return None
            self.cancel_orders(symbol)
            return BrokerOrder(id="rejected-close", symbol=symbol, side="sell", qty=abs(q),
                               kind="market", status="rejected")

        def wait_filled(self, order_id, timeout=10.0):
            return BrokerOrder(id=order_id, symbol="QQQ", side="sell", qty=10,
                               kind="market", status="rejected")

    broker = CancelThenReject({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 10, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(Alert(event="order_fill", ticker="QQQ", action="sell", contracts=10,
                                    position_size=0, market_position="flat",
                                    prev_market_position="long", order_id="Long"))

    assert res.status == "partial"
    assert broker.position("QQQ") == 10
    assert [o.stop_price for o in broker.open_orders("QQQ")] == [90.0]


def test_flatten_all_failed_close_that_cancels_exits_restores_protection(tmp_path):
    class CancelThenReject(ShadowBroker):
        def close_position(self, symbol):
            q = self.position(symbol)
            if abs(q) < 1e-9:
                return None
            self.cancel_orders(symbol)
            return BrokerOrder(id="rejected-close", symbol=symbol, side="sell", qty=abs(q),
                               kind="market", status="rejected")

        def wait_filled(self, order_id, timeout=10.0):
            return BrokerOrder(id=order_id, symbol="QQQ", side="sell", qty=10,
                               kind="market", status="rejected")

    broker = CancelThenReject({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 10, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    out = engine.flatten_all("test")

    assert out["failed"] == ["QQQ"]
    assert [o.stop_price for o in broker.open_orders("QQQ")] == [90.0]
    assert journal.get_state("sym:QQQ")["shares"] == 10


def test_stop_submit_exception_restores_the_old_stop(tmp_path):
    class RaisingNewStop(ShadowBroker):
        def replace_stop(self, order_id, stop_price):
            return BrokerOrder(id=order_id, symbol="QQQ", side="sell", qty=10,
                               kind="stop", status="rejected", stop_price=stop_price)

        def submit_stop(self, symbol, side, qty, stop_price):
            if stop_price == 95.0:
                raise RuntimeError("submit endpoint down")
            return super().submit_stop(symbol, side, qty, stop_price)

    broker = RaisingNewStop({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 10, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(_stop_alert())

    assert res.status == "error"
    assert [o.stop_price for o in broker.open_orders("QQQ")] == [90.0]
    assert journal.get_state("sym:QQQ")["stop_price"] == 90.0



def test_flatten_all_keeps_state_when_open_orders_cannot_be_inspected(tmp_path):
    class BlindOrders(ShadowBroker):
        def open_orders(self, symbol=None):
            raise RuntimeError("order endpoint down")

    broker = BlindOrders({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    out = engine.flatten_all("test")

    assert out["failed"] == ["QQQ"]
    assert journal.get_state("sym:QQQ")["shares"] == 10


def test_stop_that_fills_during_same_target_entry_clears_stale_state(tmp_path):
    class FillStop(ShadowBroker):
        armed = False

        def submit_stop(self, symbol, side, qty, stop_price):
            order = super().submit_stop(symbol, side, qty, stop_price)
            if self.armed:
                self.prices[symbol] = 80.0
                self.tick(symbol)
            return order

    broker = FillStop({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 10, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})
    broker.armed = True
    alert = Alert(event="order_fill", ticker="QQQ", action="buy", contracts=10,
                  position_size=10, market_position="long", prev_market_position="flat",
                  order_id="Long", meta={"ref": 100.0, "sl": 5, "tp1": 10, "tp2": 20})

    res = engine.handle_alert(alert)

    assert res.status == "partial"
    assert broker.position("QQQ") == 0
    assert journal.get_state("sym:QQQ", {}) == {}



def test_stop_update_adds_a_missing_stop_without_removing_take_profit(tmp_path):
    broker = ShadowBroker({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker._new("QQQ", "sell", 10, "limit", limit_price=110.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(_stop_alert())

    assert res.status == "executed", res.note
    stops = [o for o in broker.open_orders("QQQ") if o.kind == "stop"]
    assert [o.stop_price for o in stops] == [95.0]
    assert any(o.kind == "limit" for o in broker.open_orders("QQQ"))


def test_failed_close_tops_up_a_partial_stop(tmp_path):
    class RejectClose(ShadowBroker):
        def close_position(self, symbol):
            return BrokerOrder(id="rejected-close", symbol=symbol, side="sell", qty=10,
                               kind="market", status="rejected")

        def wait_filled(self, order_id, timeout=10.0):
            return BrokerOrder(id=order_id, symbol="QQQ", side="sell", qty=10,
                               kind="market", status="rejected")

    broker = RejectClose({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 4, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(Alert(event="order_fill", ticker="QQQ", action="sell", contracts=10,
                                    position_size=0, market_position="flat",
                                    prev_market_position="long", order_id="Long"))

    assert res.status == "partial"
    stops = [o for o in broker.open_orders("QQQ") if o.kind == "stop"]
    assert sum(o.qty for o in stops) == 10


def test_failed_close_right_sizes_an_oversized_stop(tmp_path):
    class RejectClose(ShadowBroker):
        def close_position(self, symbol):
            return BrokerOrder(id="rejected-close", symbol=symbol, side="sell", qty=10,
                               kind="market", status="rejected")

        def wait_filled(self, order_id, timeout=10.0):
            return BrokerOrder(id=order_id, symbol="QQQ", side="sell", qty=10,
                               kind="market", status="rejected")

    broker = RejectClose({"QQQ": 100.0})
    broker.submit_market("QQQ", "buy", 10)
    broker.submit_stop("QQQ", "sell", 20, 90.0)
    cfg, journal, engine = _engine(tmp_path, broker)
    journal.set_state("sym:QQQ", {"shares": 10, "stop_price": 90.0})

    res = engine.handle_alert(Alert(event="order_fill", ticker="QQQ", action="sell", contracts=10,
                                    position_size=0, market_position="flat",
                                    prev_market_position="long", order_id="Long"))

    assert res.status == "partial"
    stops = [o for o in broker.open_orders("QQQ") if o.kind == "stop"]
    assert [o.qty for o in stops] == [10.0]
