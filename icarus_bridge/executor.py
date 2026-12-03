"""Execution engine.

MIRROR mode (default): TradingView's strategy is the brain. Every order-fill
alert tells us the strategy's position AFTER the fill; we reconcile the paper
account to that position (scaled contracts → shares) and keep a protective stop
resting on the broker so a dead tunnel/PC can't leave a naked position. Stop
moves the strategy makes (net-BE, BE, trail) arrive as `stop_update` alerts
and are mirrored too.

BRACKET mode: on an entry fill we place the strategy's own TP1/TP2/SL geometry
as two bracket orders on the broker and let the broker manage exits; TV alerts
are then used only to flatten/reverse. Closer to how a live futures broker
would run it; less faithful to TV's own exit accounting.

SHADOW mode: identical logic against the in-memory ShadowBroker — nothing
leaves the machine.

The planner (`plan_mirror`) is a pure function so the sequencing rules can be
unit-tested without any broker.
"""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .brokers import Broker, BrokerOrder
from .config import Settings
from .journal import Journal
from .mapping import (apply_pct, levels_from_alert, map_symbol, pct_from_prices, round_price,
                      shares_per_contract, target_shares)
from .models import Alert


@dataclass
class Action:
    kind: str                       # cancel_orders | close | market | stop | bracket | replace_stop | noop
    side: str = ""                  # buy | sell
    qty: int = 0
    price: Optional[float] = None   # stop / limit price
    take_profit: Optional[float] = None
    purpose: str = ""               # close | reverse | entry | reduce | mirror | stop | bracket
    note: str = ""


@dataclass
class Result:
    status: str                     # executed | partial | skipped_* | error | duplicate
    note: str = ""
    actions: List[Action] = field(default_factory=list)
    orders: List[Dict[str, Any]] = field(default_factory=list)
    symbol: Optional[str] = None
    target_shares: Optional[int] = None


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


# ──────────────────────────────────────────────────────────────────────
# Pure planner
# ──────────────────────────────────────────────────────────────────────
def plan_mirror(current: int, target: int, *, protective_stop_price: Optional[float] = None,
                has_open_orders: bool = False) -> List[Action]:
    """Sequence of broker actions that takes a signed share position from `current`
    to `target`, then (optionally) leaves a protective stop for the whole target."""
    acts: List[Action] = []
    changing = current != target
    # A close/flip is delegated to the broker's close_position(), which
    # cancels its own held exits. Cancelling here first would leave a failed
    # close naked. Same-direction size changes still need their exits
    # cleared before the new order.
    reverse = changing and current != 0 and target != 0 and _sign(current) != _sign(target)
    if changing:
        if current != 0 and target != 0 and _sign(current) != _sign(target):
            acts.append(Action("close", side="sell" if current > 0 else "buy", qty=abs(current), purpose="reverse",
                               note="equities can't flip in one order: close first"))
            acts.append(Action("market", side="buy" if target > 0 else "sell", qty=abs(target), purpose="reverse"))
        elif target == 0:
            acts.append(Action("close", side="sell" if current > 0 else "buy", qty=abs(current), purpose="close"))
        else:
            delta = target - current
            purpose = "entry" if current == 0 else ("reduce" if abs(target) < abs(current) else "add")
            acts.append(Action("market", side="buy" if delta > 0 else "sell", qty=abs(delta), purpose=purpose))
    # Clear the old exit only after the resizing order is confirmed. If the
    # order fails, the existing stop stays in place instead of being
    # canceled around an unchanged position.
    if has_open_orders and target != 0 and not reverse and (changing or protective_stop_price is not None):
        acts.append(Action("cancel_orders", purpose="housekeeping", note="clear resting exits after resizing"))
    if target != 0 and protective_stop_price is not None:
        acts.append(Action("stop", side="sell" if target > 0 else "buy", qty=abs(target), price=protective_stop_price,
                           purpose="stop"))
    if not acts:
        acts.append(Action("noop", note="already in sync"))
    return acts


def split_bracket_qty(total: int, q1: float, q2: float) -> tuple[int, int]:
    """Split `total` shares into the strategy's TP1/TP2 legs by the contract ratio q1:q2."""
    if total <= 0:
        return 0, 0
    if q1 <= 0 and q2 <= 0:
        q1, q2 = 1.0, 1.0
    n1 = int(math.floor(total * q1 / (q1 + q2)))
    n1 = max(1, min(n1, total - 1)) if total >= 2 else total
    return n1, total - n1


# ──────────────────────────────────────────────────────────────────────
# Engine
# ──────────────────────────────────────────────────────────────────────
class ExecutionEngine:
    def __init__(self, cfg: Settings, broker: Broker, journal: Journal):
        self.cfg = cfg
        self.broker = broker
        self.journal = journal
        self._lock = threading.RLock()
        self.started_at = time.time()
        self.last_alert_at: Optional[float] = None
        self.last_error: Optional[str] = None
        self._quote_cache: Dict[str, tuple] = {}     # symbol -> (ts, price)

    def quote(self, symbol: str, max_age: float = 4.0) -> Optional[float]:
        """Latest proxy price with a short cache so the dashboard poll doesn't hammer the data API."""
        now = time.time()
        hit = self._quote_cache.get(symbol)
        if hit and now - hit[0] < max_age:
            return hit[1]
        try:
            px = self.broker.latest_price(symbol)
        except Exception:
            px = None
        if px is not None:
            self._quote_cache[symbol] = (now, px)
        return px if px is not None else (hit[1] if hit else None)

    # ── state helpers (per symbol, persisted) ──
    def _sym_state(self, symbol: str) -> Dict[str, Any]:
        return self.journal.get_state(f"sym:{symbol}", {}) or {}

    def _set_sym_state(self, symbol: str, st: Dict[str, Any]) -> None:
        self.journal.set_state(f"sym:{symbol}", st)

    def paused(self) -> bool:
        return bool(self.journal.get_state("paused", False))

    def pause(self, reason: str = "") -> None:
        self.journal.set_state("paused", True)
        self.journal.set_state("pause_reason", reason)
        self.journal.log("WARN", f"PAUSED: {reason}")

    def resume(self) -> None:
        self.journal.set_state("paused", False)
        self.journal.set_state("pause_reason", "")
        self.journal.log("INFO", "RESUMED")

    def _log(self, level: str, msg: str) -> None:
        self.journal.log(level, msg)

    # ── daily loss breaker ──
    def _daily_loss_check(self) -> Optional[str]:
        try:
            acct = self.broker.account()
        except Exception as ex:  # broker down → do not trade
            return f"broker account unavailable: {ex}"
        equity = float(acct.get("equity") or 0.0)
        today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
        day = self.journal.get_state("day_start", {}) or {}
        if day.get("date") != today:
            self.journal.set_state("day_start", {"date": today, "equity": equity})
            return None
        start = float(day.get("equity") or equity)
        if self.cfg.daily_loss_limit_usd > 0 and (equity - start) <= -abs(self.cfg.daily_loss_limit_usd):
            self.pause(f"daily loss limit hit: {equity - start:.2f} vs -{self.cfg.daily_loss_limit_usd:.2f}")
            return "daily loss limit"
        return None

    # ── entry point ──
    def handle_alert(self, alert: Alert, *, simulated: bool = False) -> Result:
        with self._lock:
            # The parser rejects unknown events, but callers can construct an
            # Alert directly (admin/test/recovery paths). Never let one reach
            # fill handling merely because it bypassed parse_alert.
            if alert.event not in ("order_fill", "stop_update", "text"):
                note = (f"unsupported event {alert.event!r}; expected order_fill, stop_update, or text")
                try:
                    rejected = alert.to_dict()
                    rejected["raw"] = {"_rejected_event": repr(alert.event)[:120]}
                    self.journal.add_alert(rejected, None, "skipped_unsupported_event", note)
                except Exception:
                    try:
                        self._log("ERROR", f"rejected unsupported alert could not be journaled: {note}")
                    except Exception:
                        pass
                try:
                    self._log("WARN", note)
                except Exception:
                    pass
                return Result("skipped_unsupported_event", note)
            self.last_alert_at = time.time()
            symbol = map_symbol(alert.ticker, self.cfg.symbol_map) if alert.ticker else None
            if alert.event == "stop_update" and not symbol and not alert.ticker:
                # The stop template carries no ticker. Only resolve when exactly
                # one symbol is open: falling back to the *last* mapped symbol
                # can move the stop on a different position entirely.
                symbol = self._only_open_symbol()
            a = alert.to_dict()
            key = alert.dedup_key(symbol or "")
            a["raw"] = dict(alert.raw, _dedup_key=key, _simulated=simulated)

            # de-dup (TradingView can re-fire on reconnects)
            if key in self.journal.recent_dedup_keys(self.cfg.dedup_window_sec) and not simulated:
                aid = self.journal.add_alert(a, symbol, "duplicate", "same alert seen within dedup window")
                return Result("duplicate", "duplicate alert ignored", symbol=symbol)

            if alert.event == "text":
                self.journal.add_alert(a, symbol, "journaled", "plain alert() text — no order info")
                return Result("journaled", "text alert journaled", symbol=symbol)

            if not symbol:
                why = (f"no proxy for ticker '{alert.ticker}' — add it to SYMBOL_MAP" if alert.ticker
                       else "stop_update has no ticker and more than one symbol is open")
                self.journal.add_alert(a, None, "skipped_unmapped", why)
                return Result("skipped_unmapped", why)

            if self.paused():
                self.journal.add_alert(a, symbol, "skipped_paused", str(self.journal.get_state("pause_reason", "")))
                return Result("skipped_paused", "bridge is paused", symbol=symbol)

            if self.cfg.execution_mode != "shadow":
                why = self._daily_loss_check()
                if why:
                    self.journal.add_alert(a, symbol, "skipped_risk", why)
                    return Result("skipped_risk", why, symbol=symbol)

            aid = self.journal.add_alert(a, symbol, "processing", proxy_quote=self.quote(symbol, 0.0))
            self.journal.set_state("last_symbol", symbol)
            try:
                if alert.event == "stop_update":
                    res = self._handle_stop_update(alert, symbol, aid)
                elif self.cfg.execution_mode == "bracket":
                    res = self._handle_fill_bracket(alert, symbol, aid)
                else:
                    res = self._handle_fill_mirror(alert, symbol, aid)
            except Exception as ex:
                self.last_error = f"{type(ex).__name__}: {ex}"
                self._log("ERROR", f"alert {aid}: {self.last_error}")
                note = self.last_error
                status = "error"
                if alert.event == "order_fill" and symbol:
                    recovered, recovery_note = self._recover_unprotected(symbol, aid, note)
                    if recovery_note:
                        note = f"{note}; {recovery_note}"
                    if recovered:
                        status = "partial"
                self.journal.update_alert(aid, status, note)
                return Result(status, note, symbol=symbol)
            self.journal.update_alert(aid, res.status, res.note)
            return res

    def _only_open_symbol(self) -> Optional[str]:
        """A sole open sym state, or None when ambiguous/empty."""
        open_symbols = []
        for key, value in self.journal.all_state().items():
            if not str(key).startswith("sym:") or not isinstance(value, dict):
                continue
            if value.get("shares") not in (None, 0, 0.0):
                open_symbols.append(str(key)[4:])
        return open_symbols[0] if len(open_symbols) == 1 else None

    # ── market-hours guard ──
    def _market_ok(self) -> tuple[bool, str]:
        try:
            c = self.broker.clock()
        except Exception as ex:
            return False, f"clock unavailable: {ex}"
        if c.is_open:
            return True, ""
        if self.cfg.allow_extended_hours:
            return True, "extended-hours (marketable limit)"
        return False, f"market closed (next open {c.next_open})"

    # ── order helpers ──
    def _run_action(self, act: Action, symbol: str, aid: int, extended: bool) -> Optional[BrokerOrder]:
        b = self.broker
        if act.kind == "cancel_orders":
            n = b.cancel_orders(symbol)
            self.journal.add_order(aid, symbol, "", 0, "cancel", act.purpose, status="done", note=f"cancelled {n} open order(s)")
            return None
        if act.kind == "close":
            o = b.close_position(symbol)
            if o is None:
                return None
            row = self.journal.add_order(aid, symbol, act.side, act.qty, "market", act.purpose, broker_order_id=o.id, status=o.status)
            o = b.wait_filled(o.id, 15.0)
            self.journal.update_order(row, status=o.status, filled_qty=o.filled_qty, fill_price=o.fill_price)
            return o
        if act.kind == "market":
            o = b.submit_market(symbol, act.side, act.qty, extended=extended)
            row = self.journal.add_order(aid, symbol, act.side, act.qty, "market", act.purpose, broker_order_id=o.id, status=o.status)
            o = b.wait_filled(o.id, 15.0)
            self.journal.update_order(row, status=o.status, filled_qty=o.filled_qty, fill_price=o.fill_price)
            return o
        if act.kind == "stop":
            o = b.submit_stop(symbol, act.side, act.qty, act.price or 0.0)
            self.journal.add_order(aid, symbol, act.side, act.qty, "stop", act.purpose, stop_price=act.price,
                                   broker_order_id=o.id, status=o.status)
            return o
        if act.kind == "bracket":
            o = b.submit_bracket(symbol, act.side, act.qty, act.take_profit or 0.0, act.price or 0.0)
            self.journal.add_order(aid, symbol, act.side, act.qty, "bracket", act.purpose, limit_price=act.take_profit,
                                   stop_price=act.price, broker_order_id=o.id, status=o.status)
            return o
        return None

    def _cancel_after_flat(self, symbol: str) -> tuple[bool, str]:
        """Cancel any orders remaining after a confirmed flat position.

        A residual stop could otherwise open a new position while the bridge
        has already cleared its state. Returning False keeps that state intact.
        """
        try:
            self.broker.cancel_orders(symbol)
            residual = self.broker.open_orders(symbol)
        except Exception as ex:
            return False, str(ex)
        if residual:
            return False, f"{len(residual)} residual order(s) still open"
        return True, ""

    def _recover_unprotected(self, symbol: str, aid: int, original: str) -> tuple[bool, str]:
        """Flatten a symbol after an unexpected fill-path exception.

        The engine cannot prove which orders were accepted when an adapter
        raises mid-sequence. Closing the symbol is the risk-reducing recovery;
        state is cleared only after the broker confirms flat.
        """
        try:
            before = float(self.broker.position(symbol))
            if abs(before) < 1e-9:
                return False, ""
            close = self.broker.close_position(symbol)
            if close is not None:
                close = self.broker.wait_filled(close.id, 15.0)
            remaining = float(self.broker.position(symbol))
            self.journal.add_order(aid or None, symbol, "sell" if before > 0 else "buy", abs(before),
                                   "market", "recovery", broker_order_id=close.id if close else "",
                                   status=close.status if close else "n/a",
                                   note=f"recovery after error: {original[:160]}")
            if abs(remaining) < 1e-9:
                cleared, error = self._cancel_after_flat(symbol)
                if cleared:
                    self._set_sym_state(symbol, {})
                    self._log("WARN", f"[{symbol}] recovery flattened after error: {original}")
                    return True, "flattened after an unconfirmed execution error"
                self._log("ERROR", f"[{symbol}] recovery flat but orders remain: {error}")
                return False, f"recovery flat but orders remain: {error}"
            last_stop = self._sym_state(symbol).get("stop_price")
            _protected, protection = self._ensure_protection(symbol, last_stop, aid, "recovery close")
            self._log("ERROR", f"[{symbol}] recovery left {remaining} shares after error: {original}")
            return False, f"recovery left {remaining} shares open; {protection}"
        except Exception as ex:
            last_stop = self._sym_state(symbol).get("stop_price")
            _protected, protection = self._ensure_protection(symbol, last_stop, aid, "recovery close exception")
            self._log("ERROR", f"[{symbol}] recovery failed after {original}: {type(ex).__name__}: {ex}")
            return False, f"recovery failed: {type(ex).__name__}: {ex}; {protection}"

    def _restore_stop(self, symbol: str, current: int, old_stop: Any, aid: int, note: str) -> bool:
        """Best-effort restore of a known old stop after a failed replacement."""
        if old_stop is None:
            return False
        try:
            if not math.isfinite(float(old_stop)) or float(old_stop) <= 0:
                return False
            quote = self.broker.latest_price(symbol)
            if quote is not None:
                if current > 0 and float(old_stop) >= float(quote):
                    return False
                if current < 0 and float(old_stop) <= float(quote):
                    return False
            restored = self.broker.submit_stop(symbol, "sell" if current > 0 else "buy",
                                               abs(current), float(old_stop))
        except Exception:
            return False
        if restored is None or restored.status in ("rejected", "canceled", "expired"):
            return False
        if not self._stop_visible(symbol, float(old_stop), abs(current)):
            return False
        self.journal.add_order(aid or None, symbol, restored.side, abs(current), "stop", "stop",
                               stop_price=old_stop, broker_order_id=restored.id,
                               status=restored.status, note=note)
        return True

    def _ensure_protection(self, symbol: str, last_stop: Any, aid: int, reason: str) -> tuple[bool, str]:
        """Verify a position has a stop, restoring the known last stop if not."""
        try:
            current = int(round(self.broker.position(symbol)))
            if current == 0:
                return True, ""
            orders = self.broker.open_orders(symbol)
            quote = self.broker.latest_price(symbol)
        except Exception as ex:
            return False, f"could not inspect protection: {type(ex).__name__}: {ex}"
        invalid = []
        for order in orders:
            if order.status not in ("new", "accepted"):
                continue
            stop_legs = [order] if order.kind == "stop" else (
                [leg for leg in order.legs if leg.kind == "stop"] if order.kind == "bracket" else [])
            for leg in stop_legs:
                if leg.status in ("new", "accepted") and not self._protective_stop_valid(symbol, leg, current, quote):
                    invalid.append(leg)
        for leg in invalid:
            try:
                self.broker.cancel_order(leg.id)
            except Exception:
                return False, "invalid stop could not be canceled"
        if invalid:
            orders = self.broker.open_orders(symbol)
        covered = 0.0
        for order in orders:
            if order.status not in ("new", "accepted"):
                continue
            stop_legs = [order] if order.kind == "stop" else (
                [leg for leg in order.legs if leg.kind == "stop"] if order.kind == "bracket" else [])
            for leg in stop_legs:
                if self._protective_stop_valid(symbol, leg, current, quote):
                    covered += float(leg.qty)
        if covered > abs(current) + 1e-9:
            # A stop for more shares than remain can open a reverse position
            # when triggered. Replace the oversized exits with a right-sized
            # stop, or report that protection could not be made safe.
            for order in orders:
                targets = [order] if order.kind == "stop" else (
                    [l for l in order.legs if l.kind == "stop"] if order.kind == "bracket" else [])
                for leg in targets:
                    try:
                        self.broker.cancel_order(leg.id)
                    except Exception:
                        pass
            residual = [o for o in self.broker.open_orders(symbol)
                        if o.kind == "stop" or any(l.kind == "stop" for l in o.legs)]
            if residual:
                return False, "oversized protection remains; could not cancel it"
            if self._restore_stop(symbol, current, last_stop, aid, f"right-sized after {reason}"):
                return True, f"right-sized stop {last_stop} restored"
            return False, "oversized protection removed but no right-sized stop could be restored"
        if covered >= abs(current) - 1e-9:
            return True, "existing protection remains"
        if covered > 0 and last_stop is not None:
            missing = abs(current) - covered
            try:
                if not math.isfinite(float(last_stop)) or float(last_stop) <= 0:
                    return False, "partial protection with an invalid last stop"
                extra = self.broker.submit_stop(symbol, "sell" if current > 0 else "buy", missing, float(last_stop))
                if (extra.status not in ("rejected", "canceled", "expired")
                        and self._stop_visible(symbol, float(last_stop), missing)):
                    self.journal.add_order(aid or None, symbol, extra.side, missing, "stop", "cover",
                                           stop_price=last_stop, broker_order_id=extra.id,
                                           status=extra.status, note=f"cover missing protection after {reason}")
                    return True, f"restored {missing} shares of protection"
            except Exception:
                pass
            return False, "partial protection remains; topping it up failed"
        if self._restore_stop(symbol, current, last_stop, aid, f"restored after {reason}"):
            return True, f"restored stop {last_stop}"
        return False, f"no live stop after {reason}; restore was not possible"

    def _clear_if_flat(self, symbol: str) -> bool:
        try:
            flat = abs(float(self.broker.position(symbol))) < 1e-9
        except Exception:
            return False
        if not flat:
            return False
        cleared, error = self._cancel_after_flat(symbol)
        if cleared:
            self._set_sym_state(symbol, {})
        else:
            self._log("ERROR", f"[{symbol}] flat but state retained: {error}")
        return cleared

    def _stop_visible(self, symbol: str, price: float, qty: float) -> bool:
        """Confirm an accepted stop is actually resting at the requested level."""
        try:
            orders = self.broker.open_orders(symbol)
        except Exception:
            return False
        try:
            current = int(round(self.broker.position(symbol)))
            quote = self.broker.latest_price(symbol)
        except Exception:
            current, quote = 0, None
        for order in orders:
            legs = [order] if order.kind == "stop" else (
                [leg for leg in order.legs if leg.kind == "stop"]
                if order.kind == "bracket" else [])
            for leg in legs:
                if (self._protective_stop_valid(symbol, leg, current, quote)
                        and leg.stop_price is not None
                        and abs(float(leg.stop_price) - float(price)) <= 1e-6
                        and abs(float(leg.qty) - float(qty)) <= 1e-6):
                    return True
        return False

    def _protective_stop_valid(self, symbol: str, leg, current: int, quote: Optional[float]) -> bool:
        """A stop protects only if it reduces the current side at a non-marketable level."""
        if leg is None or leg.stop_price is None or leg.status not in ("new", "accepted"):
            return False
        expected_side = "sell" if current > 0 else "buy"
        if str(leg.side) != expected_side:
            return False
        if quote is not None:
            stop = float(leg.stop_price)
            if current > 0 and stop >= float(quote):
                return False
            if current < 0 and stop <= float(quote):
                return False
        return True

    def _fail_stop_update(self, symbol: str, current: int, old_stop: Any, aid: int, note: str) -> Result:
        """Do not leave a failed stop update advertising protection it lacks."""
        try:
            if abs(float(self.broker.position(symbol))) < 1e-9:
                cleared, _flat_error = self._cancel_after_flat(symbol)
                if cleared:
                    self._set_sym_state(symbol, {})
                return Result("error", f"{note}; position is flat", symbol=symbol)
        except Exception:
            pass
        protected, protection = self._ensure_protection(symbol, old_stop, aid, "failed stop update")
        if protected:
            return Result("error", f"{note}; {protection}", symbol=symbol)
        recovered, recovery = self._recover_unprotected(symbol, aid, note)
        if recovered:
            return Result("partial", f"{note}; {recovery}", symbol=symbol)
        try:
            remaining = int(round(self.broker.position(symbol)))
        except Exception:
            remaining = current
        st = self._sym_state(symbol)
        if remaining == 0:
            cleared, _flat_error = self._cancel_after_flat(symbol)
            if cleared:
                self._set_sym_state(symbol, {})
        else:
            st["shares"] = remaining
            st["stop_price"] = None
            st["updated"] = time.time()
            self._set_sym_state(symbol, st)
        return Result("error", f"{note}; {protection}; {recovery}", symbol=symbol)

    def _bracket_legs_valid(self, symbol: str, order, qty: float, take_profit: float, stop_price: float) -> bool:
        """A filled parent is not protection unless both live legs exist."""
        try:
            legs = list(order.legs or [])
        except Exception:
            return False
        expected_side = "sell" if str(order.side) == "buy" else "buy"
        try:
            live_ids = {o.id for o in self.broker.open_orders(symbol)}
        except Exception:
            return False
        stops = [leg for leg in legs if leg.kind == "stop" and leg.status in ("new", "accepted")
                 and str(leg.side) == expected_side]
        limits = [leg for leg in legs if leg.kind == "limit" and leg.status in ("new", "accepted")
                  and str(leg.side) == expected_side]
        return any(leg.id in live_ids and abs(float(leg.qty) - float(qty)) <= 1e-6
                   and leg.stop_price is not None
                   and abs(float(leg.stop_price) - float(stop_price)) <= 1e-6 for leg in stops) and any(
                   leg.id in live_ids and abs(float(leg.qty) - float(qty)) <= 1e-6
                   and leg.limit_price is not None
                   and abs(float(leg.limit_price) - float(take_profit)) <= 1e-6 for leg in limits)

    # ── MIRROR ──
    def _handle_fill_mirror(self, alert: Alert, symbol: str, aid: int) -> Result:
        ok, why = self._market_ok()
        if not ok:
            return Result("skipped_market_closed", why, symbol=symbol)
        extended = bool(why)  # non-empty why == extended-hours note

        price = self.broker.latest_price(symbol)
        levels = levels_from_alert(alert, self.cfg)
        spc = shares_per_contract(self.cfg, price or 0.0, levels.sl_pct)
        target = target_shares(alert.position_size, spc, self.cfg.max_position_shares)
        current = int(round(self.broker.position(symbol)))
        st = self._sym_state(symbol)
        has_open = len(self.broker.open_orders(symbol)) > 0

        # protective stop: new geometry on an entry/reversal, inherited on a reduction
        stop_price: Optional[float] = None
        if self.cfg.protective_stop and target != 0:
            entering = current == 0 or _sign(current) != _sign(target) or alert.is_entry
            if entering or not st.get("stop_price"):
                ref = price or (levels.ref_price or 0.0)
                stop_price = round_price(apply_pct(ref, -levels.sl_pct if target > 0 else levels.sl_pct))
            else:
                stop_price = float(st["stop_price"])

        actions = plan_mirror(current, target, protective_stop_price=stop_price, has_open_orders=has_open)
        orders: List[Dict[str, Any]] = []
        fill_px: Optional[float] = None
        stop_seen = False
        stop_placed = False
        stop_move_failed = False
        for act in actions:
            if act.kind == "noop":
                continue
            if act.kind == "stop":
                stop_seen = True
                # A rejected/failed entry must not leave a stop for shares the
                # broker never filled: that would open a new position when hit.
                live = int(round(self.broker.position(symbol)))
                if target == 0 or live == 0 or _sign(live) != _sign(target):
                    continue
                if abs(live) != act.qty:
                    act = Action("stop", side=act.side, qty=abs(live), price=act.price,
                                 purpose=act.purpose, note=act.note)
            if act.kind == "cancel_orders":
                try:
                    n = self.broker.cancel_orders(symbol)
                except Exception as ex:
                    _protected, protection = self._ensure_protection(symbol, st.get("stop_price"), aid,
                                                                     "cancel old exits")
                    return Result("partial", f"could not clear old exits: {ex}; {protection}",
                                  actions, orders, symbol, target)
                self.journal.add_order(aid, symbol, "", 0, "cancel", act.purpose, status="done",
                                       note=f"cancelled {n} open order(s)")
                residual = [oo for oo in self.broker.open_orders(symbol)
                            if oo.kind in ("stop", "bracket") or any(l.kind == "stop" for l in oo.legs)]
                if residual:
                    _protected, protection = self._ensure_protection(symbol, st.get("stop_price"), aid,
                                                                     "residual old exits")
                    return Result("partial", f"old protective orders remain; new stop not submitted; {protection}",
                                  actions, orders, symbol, target)
                continue
            o = self._run_action(act, symbol, aid, extended)
            if o is not None:
                if act.kind == "stop" and o.status not in ("rejected", "canceled", "expired"):
                    stop_placed = self._stop_visible(symbol, float(act.price or 0.0), float(act.qty))
                orders.append({"id": o.id, "kind": act.kind, "side": act.side, "qty": act.qty, "status": o.status,
                               "fill_price": o.fill_price, "price": act.price})
                if act.kind == "close" and o.status in ("rejected", "canceled", "expired", "unknown", "accepted", "new", "partially_filled"):
                    protected, protection = self._ensure_protection(symbol, st.get("stop_price"), aid,
                                                                    f"close {o.status}")
                    self._clear_if_flat(symbol)
                    note = f"close did not fill ({o.status}); {protection}"
                    return Result("partial", note, actions, orders, symbol, target)
                if act.kind == "market" and o.status in ("rejected", "canceled", "expired", "unknown", "accepted", "new", "partially_filled"):
                    protected, protection = self._ensure_protection(symbol, st.get("stop_price"), aid,
                                                                    f"market {o.status}")
                    self._clear_if_flat(symbol)
                    note = f"market did not fill ({o.status}); {protection}"
                    return Result("partial", note, actions, orders, symbol, target)
                if act.kind in ("market", "close") and o.fill_price and act.purpose in ("entry", "reverse", "add"):
                    fill_px = o.fill_price
        # re-anchor the stop to the actual fill on entries (tighter fidelity than the pre-trade quote)
        live_now = int(round(self.broker.position(symbol)))
        if stop_seen and not stop_placed:
            stop_price = None
        if stop_seen and not stop_placed and live_now != 0:
            # The resizing order filled but no protective stop exists.
            # Flatten rather than report a protected position that is not.
            try:
                close = self.broker.close_position(symbol)
                if close is not None:
                    close = self.broker.wait_filled(close.id, 15.0)
                if abs(float(self.broker.position(symbol))) < 1e-9:
                    if self._clear_if_flat(symbol):
                        return Result("partial", "protective stop failed; flattened the unprotected position",
                                      actions, orders, symbol, 0)
                    return Result("partial", "protective stop failed; flat but residual orders remain",
                                  actions, orders, symbol, 0)
            except Exception:
                pass
            if abs(float(self.broker.position(symbol))) > 1e-9:
                protected, protection = self._ensure_protection(symbol, st.get("stop_price"), aid,
                                                                 "protective stop failure")
                if protected and st.get("stop_price") is not None:
                    stop_price = float(st["stop_price"])
                if not protected:
                    self._log("ERROR", f"[{symbol}] {protection}")
        if stop_price is not None and fill_px and target != 0 and _sign(live_now) == _sign(target) and (current == 0 or _sign(current) != _sign(target) or alert.is_entry):
            new_stop = round_price(apply_pct(fill_px, -levels.sl_pct if target > 0 else levels.sl_pct))
            if abs(new_stop - stop_price) / max(stop_price, 1e-9) > 0.0005:
                old_stops = []
                for oo in self.broker.open_orders(symbol):
                    if oo.kind == "stop":
                        old_stops.append(oo.id)
                    elif oo.kind == "bracket":
                        old_stops.extend(l.id for l in oo.legs if l.kind == "stop")
                # Submit the tighter stop before removing the old one. A
                # rejected replacement must leave the existing stop intact.
                o = self.broker.submit_stop(symbol, "sell" if target > 0 else "buy", abs(live_now), new_stop)
                self.journal.add_order(aid, symbol, o.side, abs(live_now), "stop", "stop", stop_price=new_stop,
                                       broker_order_id=o.id, status=o.status, note="re-anchored to fill")
                if o.status in ("rejected", "canceled", "expired"):
                    stop_price = float(st.get("stop_price") or stop_price)
                    stop_move_failed = True
                else:
                    if not self._stop_visible(symbol, new_stop, abs(live_now)):
                        # An accepted receipt is not enough: if the tighter
                        # stop is not resting, keep the old one.
                        try:
                            self.broker.cancel_order(o.id)
                        except Exception:
                            pass
                        stop_price = float(st.get("stop_price") or stop_price)
                        stop_move_failed = True
                        _protected, protection = self._ensure_protection(symbol, stop_price, aid,
                                                                         "re-anchor visibility")
                        if not _protected:
                            self._log("ERROR", f"[{symbol}] {protection}")
                    else:
                        cancel_failed = False
                        for order_id in old_stops:
                            try:
                                if not self.broker.cancel_order(order_id):
                                    cancel_failed = True
                            except Exception:
                                cancel_failed = True
                        if not cancel_failed:
                            residual_stops = [oo for oo in self.broker.open_orders(symbol)
                                              if oo.id != o.id
                                              and (oo.kind == "stop" or any(l.kind == "stop" for l in oo.legs))]
                            if residual_stops:
                                cancel_failed = True
                        if cancel_failed:
                            # Do not keep two stops; prefer the known old one.
                            try:
                                self.broker.cancel_order(o.id)
                            except Exception:
                                pass
                            stop_price = float(st.get("stop_price") or stop_price)
                            stop_move_failed = True
                            _protected, protection = self._ensure_protection(symbol, stop_price, aid,
                                                                             "re-anchor cancellation")
                            if not _protected:
                                self._log("ERROR", f"[{symbol}] {protection}")
                        else:
                            stop_price = new_stop
        final = int(round(self.broker.position(symbol)))
        # Persist per-symbol state only when the broker agrees with what we
        # believe happened. A failed flat must not erase the state that keeps
        # the bridge from re-entering or losing risk controls.
        flat_cleared = True
        flat_error = ""
        if target == 0:
            if final == 0:
                flat_cleared, flat_error = self._cancel_after_flat(symbol)
                if flat_cleared:
                    self._set_sym_state(symbol, {})
        elif final == 0:
            # The broker is flat even though TV expected an open target (for
            # example a submitted protective stop filled immediately). Never
            # leave an old open-position state behind.
            flat_cleared, flat_error = self._cancel_after_flat(symbol)
            if flat_cleared:
                self._set_sym_state(symbol, {})
        elif final != 0:
            self._set_sym_state(symbol, {
                "side": "long" if final > 0 else "short", "shares": final, "stop_price": stop_price,
                "sl_pct": levels.sl_pct, "tp1_pct": levels.tp1_pct, "tp2_pct": levels.tp2_pct,
                "entry_fill": fill_px or st.get("entry_fill") or price, "tv_ref": levels.ref_price,
                "system": alert.system, "updated": time.time(),
            })
        status = "executed" if (final == target and flat_cleared and not stop_move_failed
                                and (not stop_seen or stop_placed)) else "partial"
        note = f"{current}→{target} shares ({alert.position_size:+g} contracts × {spc:.2f}); stop={stop_price}; levels={levels.source}"
        if flat_error:
            note += f"; flat but orders remain: {flat_error}"
        if status == "partial":
            note += f"; broker shows {final}"
        self._log("INFO", f"[{symbol}] {alert.system} {alert.order_id}/{alert.comment} {note}")
        return Result(status, note, actions, orders, symbol, target)

    # ── BRACKET ──
    def _handle_fill_bracket(self, alert: Alert, symbol: str, aid: int) -> Result:
        ok, why = self._market_ok()
        if not ok:
            return Result("skipped_market_closed", why, symbol=symbol)
        extended = bool(why)
        price = self.broker.latest_price(symbol)
        levels = levels_from_alert(alert, self.cfg)
        spc = shares_per_contract(self.cfg, price or 0.0, levels.sl_pct)
        target = target_shares(alert.position_size, spc, self.cfg.max_position_shares)
        current = int(round(self.broker.position(symbol)))
        st = self._sym_state(symbol)
        orders: List[Dict[str, Any]] = []

        if target == 0:
            # TV flat (EOD / flip / stop) → flatten here too
            acts = plan_mirror(current, 0, has_open_orders=True)
            for act in acts:
                if act.kind != "noop":
                    o = self._run_action(act, symbol, aid, extended)
                    if o: orders.append({"id": o.id, "kind": act.kind, "status": o.status, "fill_price": o.fill_price})
            final = int(round(self.broker.position(symbol)))
            flat_cleared = True
            flat_error = ""
            if final == 0:
                flat_cleared, flat_error = self._cancel_after_flat(symbol)
                if flat_cleared:
                    self._set_sym_state(symbol, {})
            note = f"flattened ({current}→{final})"
            if flat_error:
                note += f"; flat but orders remain: {flat_error}"
            if final != 0:
                _protected, protection = self._ensure_protection(symbol, st.get("stop_price"), aid,
                                                                 "bracket flatten")
                note += f"; {protection}"
            return Result("executed" if final == 0 and flat_cleared else "partial",
                          note, acts, orders, symbol, 0)

        reversing = current != 0 and _sign(current) != _sign(target)
        if current == target:
            # A duplicate entry alert must not close and re-open an already
            # matched position just to place another pair of brackets. It must
            # also not claim safety while the matched position has no stop.
            if self.cfg.protective_stop:
                protected, protection = self._ensure_protection(symbol, st.get("stop_price"), aid,
                                                                 "duplicate bracket entry")
                if protected:
                    return Result("journaled",
                                  f"broker already at target {target}; existing protection remains",
                                  [], [], symbol, target)
                ref = price or (levels.ref_price or 0.0)
                sl = round_price(apply_pct(ref, -levels.sl_pct if target > 0 else levels.sl_pct))
                if (ref > 0 and math.isfinite(sl) and sl > 0
                        and self._restore_stop(symbol, current, sl, aid, "duplicate bracket protection")):
                    st.update({"side": "long" if current > 0 else "short", "shares": current,
                               "stop_price": sl, "sl_pct": levels.sl_pct, "tp1_pct": levels.tp1_pct,
                               "tp2_pct": levels.tp2_pct, "entry_fill": price or st.get("entry_fill"),
                               "tv_ref": levels.ref_price, "system": alert.system,
                               "updated": time.time(), "mode": "bracket"})
                    self._set_sym_state(symbol, st)
                    return Result("journaled",
                                  f"broker already at target {target}; restored protective stop {sl}",
                                  [], [], symbol, target)
                return Result("error", f"broker already at target {target} but is unprotected; {protection}",
                              [], [], symbol, target)
            return Result("journaled", f"broker already at target {target}; no new brackets",
                          [], [], symbol, target)
        if alert.is_entry or reversing or current == 0:
            if current != 0:
                for act in plan_mirror(current, 0, has_open_orders=True):
                    if act.kind != "noop":
                        o = self._run_action(act, symbol, aid, extended)
                        if o: orders.append({"id": o.id, "kind": act.kind, "status": o.status, "fill_price": o.fill_price})
                    if act.kind == "close" and o and o.status in ("rejected", "canceled", "expired", "unknown", "accepted", "new", "partially_filled"):
                        _protected, protection = self._ensure_protection(symbol, st.get("stop_price"), aid,
                                                                         f"reverse close {o.status}")
                        self._clear_if_flat(symbol)
                        return Result("partial", f"reverse close did not fill ({o.status}); {protection}",
                                      [], orders, symbol, target)
                    if act.kind == "close" and abs(float(self.broker.position(symbol))) > 1e-9:
                        _protected, protection = self._ensure_protection(symbol, st.get("stop_price"), aid,
                                                                         "reverse close left position")
                        self._clear_if_flat(symbol)
                        return Result("partial", f"reverse close left an open position; {protection}",
                                      [], orders, symbol, target)
            ref = price or (levels.ref_price or 0.0)
            side = "buy" if target > 0 else "sell"
            sgn = 1 if target > 0 else -1
            q1, q2 = split_bracket_qty(abs(target), float(alert.meta.get("q1", 2) or 2), float(alert.meta.get("q2", 3) or 3))
            sl = round_price(apply_pct(ref, -sgn * levels.sl_pct))
            legs = [(q1, round_price(apply_pct(ref, sgn * levels.tp1_pct))), (q2, round_price(apply_pct(ref, sgn * levels.tp2_pct)))]
            acts = []
            for q, tp in legs:
                if q <= 0:
                    continue
                act = Action("bracket", side=side, qty=q, price=sl, take_profit=tp, purpose="bracket")
                acts.append(act)
                o = self._run_action(act, symbol, aid, extended)
                if o:
                    legs_ok = self._bracket_legs_valid(symbol, o, q, tp, sl)
                    if not legs_ok:
                        # Do not leave a wrong-side or invisible exit resting
                        # while a replacement cover is being arranged.
                        for leg in (o.legs or []):
                            if leg.status in ("new", "accepted"):
                                try:
                                    self.broker.cancel_order(leg.id)
                                except Exception:
                                    pass
                    orders.append({"id": o.id, "kind": "bracket", "qty": q, "tp": tp, "sl": sl,
                                   "status": o.status if legs_ok else "bad_legs",
                                   "legs": [{"id": leg.id, "kind": leg.kind, "status": leg.status, "qty": leg.qty}
                                            for leg in (o.legs or [])]})
            final = int(round(self.broker.position(symbol)))
            bad_status = any(
                str(o.get("status")) in ("rejected", "canceled", "expired", "unknown", "partially_filled", "held", "bad_legs")
                or any(str(leg.get("status")) in ("rejected", "canceled", "expired", "unknown", "partially_filled", "held")
                       for leg in o.get("legs", []))
                for o in orders)
            if final == target and not bad_status:
                self._set_sym_state(symbol, {"side": "long" if target > 0 else "short", "shares": target, "stop_price": sl,
                                             "sl_pct": levels.sl_pct, "tp1_pct": levels.tp1_pct, "tp2_pct": levels.tp2_pct,
                                             "entry_fill": ref, "tv_ref": levels.ref_price, "system": alert.system,
                                             "updated": time.time(), "mode": "bracket"})
                return Result("executed", f"brackets placed: {legs} sl={sl}", acts, orders, symbol, target)
            if final == 0:
                flat_cleared, _flat_error = self._cancel_after_flat(symbol)
                if flat_cleared:
                    self._set_sym_state(symbol, {})
            if final != 0 and _sign(final) == _sign(target):
                cover_price = sl
                if bad_status:
                    covered = sum(float(leg.get("qty") or 0) for o in orders for leg in o.get("legs", [])
                                  if leg.get("kind") == "stop"
                                  and str(leg.get("status")) in ("accepted", "new"))
                    if covered > abs(final) + 1e-9:
                        # A resting stop larger than the actual position can
                        # open a reverse position when hit. Flatten rather than
                        # leave an over-hedged exit.
                        cover_price = None
                        try:
                            close = self.broker.close_position(symbol)
                            if close is not None:
                                close = self.broker.wait_filled(close.id, 15.0)
                            if abs(float(self.broker.position(symbol))) < 1e-9:
                                if self._clear_if_flat(symbol):
                                    return Result("partial", f"bracket leg failed; flattened over-covered {final} shares",
                                                  acts, orders, symbol, 0)
                                return Result("partial", "bracket leg failed; flat but residual orders remain",
                                              acts, orders, symbol, 0)
                        except Exception:
                            pass
                    uncovered = max(0.0, abs(final) - covered)
                    cover = None
                    try:
                        if uncovered:
                            cover = self.broker.submit_stop(symbol, "sell" if final > 0 else "buy", uncovered, sl)
                    except Exception:
                        cover = None
                    if uncovered and (cover is None or cover.status in ("rejected", "canceled", "expired", "unknown")):
                        # A partial bracket fill without a live stop is naked;
                        # flatten the actual shares instead of recording a
                        # stop that does not exist.
                        cover_price = None
                        try:
                            close = self.broker.close_position(symbol)
                            if close is not None:
                                close = self.broker.wait_filled(close.id, 15.0)
                            if abs(float(self.broker.position(symbol))) < 1e-9:
                                if self._clear_if_flat(symbol):
                                    return Result("partial", f"bracket leg failed; flattened {final} unprotected shares",
                                                  acts, orders, symbol, 0)
                                return Result("partial", "bracket leg failed; flat but residual orders remain",
                                              acts, orders, symbol, 0)
                        except Exception:
                            pass
                    elif uncovered:
                        self.journal.add_order(aid, symbol, cover.side, uncovered, "stop", "cover",
                                               stop_price=sl, broker_order_id=cover.id, status=cover.status,
                                               note="cover for partial bracket fill")
                self._set_sym_state(symbol, {"side": "long" if final > 0 else "short", "shares": final,
                                             "stop_price": cover_price,
                                             "sl_pct": levels.sl_pct, "tp1_pct": levels.tp1_pct, "tp2_pct": levels.tp2_pct,
                                             "entry_fill": ref, "tv_ref": levels.ref_price, "system": alert.system,
                                             "updated": time.time(), "mode": "bracket"})
            return Result("partial", f"brackets incomplete: broker {final} vs TV {target}; legs={legs}",
                          acts, orders, symbol, target)

        # A reduction fill from TV (TP1 etc.) — the broker's own brackets
        # handle it, so this bridge did not place an order. Report that
        # truthfully instead of claiming an execution it never performed.
        return Result("journaled", f"bracket mode: TV reduction {alert.comment} noted; broker legs manage exits", [], [], symbol, target)

    # ── STOP UPDATE (net-BE / BE / trail moves from the strategy) ──
    def _handle_stop_update(self, alert: Alert, symbol: str, aid: int) -> Result:
        st = self._sym_state(symbol)
        current = int(round(self.broker.position(symbol)))
        if current == 0:
            return Result("skipped_flat", "stop update with no open position", symbol=symbol)
        stop_fut = alert.meta.get("stop"); ref_fut = alert.meta.get("ref")
        if (not isinstance(stop_fut, (int, float)) or isinstance(stop_fut, bool)
                or not isinstance(ref_fut, (int, float)) or isinstance(ref_fut, bool)
                or not math.isfinite(float(stop_fut)) or not math.isfinite(float(ref_fut)) or ref_fut <= 0):
            return Result("skipped_bad_payload", "stop_update needs finite numeric 'stop' and 'ref'", symbol=symbol)
        price = self.broker.latest_price(symbol) or float(st.get("entry_fill") or 0.0)
        if price <= 0:
            return Result("skipped_no_quote", "no proxy quote", symbol=symbol)
        pct = pct_from_prices(float(stop_fut), float(ref_fut), self.cfg.leverage_factor)   # signed, relative to NOW
        new_stop = round_price(price * (1.0 + pct))
        if not math.isfinite(new_stop) or new_stop <= 0:
            return Result("skipped_bad_payload", f"stop geometry produced an invalid price {new_stop}", symbol=symbol)
        # A sell stop at/above the current price (or a buy stop at/below it)
        # would execute immediately instead of protecting the position.
        if current > 0 and new_stop >= price:
            return Result("skipped_bad_payload",
                          f"long stop {new_stop} is not below current {price}", symbol=symbol)
        if current < 0 and new_stop <= price:
            return Result("skipped_bad_payload",
                          f"short stop {new_stop} is not above current {price}", symbol=symbol)
        old_stop = st.get("stop_price")
        # never loosen
        if old_stop:
            if current > 0 and new_stop < float(old_stop) - 1e-9:
                return Result("skipped_loosen", f"refused to loosen long stop {old_stop}→{new_stop}", symbol=symbol)
            if current < 0 and new_stop > float(old_stop) + 1e-9:
                return Result("skipped_loosen", f"refused to loosen short stop {old_stop}→{new_stop}", symbol=symbol)
        # replace: prefer in-place replace on resting stop legs, else cancel+resubmit
        open_orders = self.broker.open_orders(symbol)
        has_limit_exit = any(o.kind in ("limit", "bracket") or any(l.kind == "limit" for l in o.legs)
                             for o in open_orders)
        has_stop_target = any(o.kind == "stop" or (o.kind == "bracket" and o.legs) for o in open_orders)
        replace_failed = False
        replace_ok = False
        for o in open_orders:
            if o.kind == "stop" or (o.kind == "bracket" and o.legs):
                targets = [o] if o.kind == "stop" else [l for l in o.legs if l.kind == "stop"]
                for leg in targets:
                    try:
                        res = self.broker.replace_stop(leg.id, new_stop)
                        # A broker may accept the call but reject the replacement.
                        # Treating that as success leaves the old stop resting.
                        if res is None or res.status in ("rejected", "canceled", "expired",
                                                         "filled", "partially_filled", "unknown"):
                            replace_failed = True
                        else:
                            replace_ok = True
                    except Exception:
                        replace_failed = True
        after_replace = int(round(self.broker.position(symbol)))
        if after_replace != current:
            if after_replace == 0:
                cleared, _flat_error = self._cancel_after_flat(symbol)
                if cleared:
                    self._set_sym_state(symbol, {})
            else:
                _protected, protection = self._ensure_protection(symbol, old_stop, aid,
                                                                 "stop replacement position change")
                if not _protected:
                    self._log("ERROR", f"[{symbol}] {protection}")
                    return self._fail_stop_update(symbol, after_replace, old_stop, aid,
                                                  "stop replacement changed position without protection")
            return Result("partial",
                          f"stop replacement changed position {current}->{after_replace}; state not advanced",
                          symbol=symbol)
        replaced = replace_ok and not replace_failed
        if not replaced:
            if has_limit_exit and has_stop_target:
                return Result("error", "stop replacement failed; preserving bracket/take-profit exits", symbol=symbol)
            # Cancel only the old stop legs. Cancelling every open order
            # would also remove an unrelated take-profit leg.
            cancel_failed = False
            for o in open_orders:
                targets = [o] if o.kind == "stop" else (
                    [l for l in o.legs if l.kind == "stop"] if o.kind == "bracket" else [])
                for leg in targets:
                    try:
                        if not self.broker.cancel_order(leg.id):
                            cancel_failed = True
                    except Exception:
                        cancel_failed = True
            if not cancel_failed:
                remaining = [o for o in self.broker.open_orders(symbol)
                             if o.kind == "stop" or any(l.kind == "stop" for l in o.legs)]
                if remaining:
                    return Result("error", "old stop still visible after cancellation; refusing a duplicate stop",
                                  symbol=symbol)
            if cancel_failed:
                remaining = [o for o in self.broker.open_orders(symbol)
                             if o.kind == "stop" or any(l.kind == "stop" for l in o.legs)]
                if not remaining and self._restore_stop(symbol, current, old_stop, aid, "restored old stop"):
                    return Result("error", f"old stop cancellation failed; restored {old_stop}", symbol=symbol)
                if not remaining:
                    return self._fail_stop_update(symbol, current, old_stop, aid,
                                                  "could not cancel the old stop")
                return Result("error", "could not cancel the old stop; refusing to leave duplicate stops", symbol=symbol)
            try:
                o = self.broker.submit_stop(symbol, "sell" if current > 0 else "buy", abs(current), new_stop)
            except Exception as ex:
                restored = self._restore_stop(symbol, current, old_stop, aid, "restored old stop after submit error")
                if not restored:
                    return self._fail_stop_update(symbol, current, old_stop, aid,
                                                  f"new stop submission failed ({type(ex).__name__})")
                return Result("error",
                              f"new stop submission failed ({type(ex).__name__}); "
                              + (f"restored {old_stop}" if restored else "old stop could not be restored"),
                              symbol=symbol)
            self.journal.add_order(aid, symbol, o.side, abs(current), "stop", "stop", stop_price=new_stop,
                                   broker_order_id=o.id, status=o.status, note=f"stop_update {alert.meta.get('tag','')}")
            if o.status in ("rejected", "canceled", "expired"):
                if self._restore_stop(symbol, current, old_stop, aid, "restored old stop"):
                    return Result("error", f"new stop rejected ({o.status}); restored {old_stop}", symbol=symbol)
                return self._fail_stop_update(symbol, current, old_stop, aid,
                                              f"stop replacement failed ({o.status})")
            if not self._stop_visible(symbol, new_stop, abs(current)):
                _protected, protection = self._ensure_protection(symbol, old_stop, aid, "stop visibility")
                if not _protected:
                    return self._fail_stop_update(symbol, current, old_stop, aid,
                                                  "broker accepted but did not expose the new stop")
                return Result("error", f"broker accepted but did not expose the new stop; {protection}", symbol=symbol)
        else:
            if not self._stop_visible(symbol, new_stop, abs(current)):
                _protected, protection = self._ensure_protection(symbol, old_stop, aid, "replacement visibility")
                if not _protected:
                    return self._fail_stop_update(symbol, current, old_stop, aid,
                                                  "broker accepted but did not expose the replacement")
                return Result("error", f"broker accepted but did not expose the replacement; {protection}", symbol=symbol)
            self.journal.add_order(aid, symbol, "sell" if current > 0 else "buy", abs(current), "replace_stop", "stop",
                                   stop_price=new_stop, status="done", note=f"stop_update {alert.meta.get('tag','')}")
        after_submit = int(round(self.broker.position(symbol)))
        if after_submit != current:
            if after_submit == 0:
                cleared, _flat_error = self._cancel_after_flat(symbol)
                if cleared:
                    self._set_sym_state(symbol, {})
            else:
                _protected, protection = self._ensure_protection(symbol, old_stop or new_stop, aid,
                                                                 "stop submission position change")
                if not _protected:
                    self._log("ERROR", f"[{symbol}] {protection}")
                    return self._fail_stop_update(symbol, after_submit, old_stop or new_stop, aid,
                                                  "stop submission changed position without protection")
            return Result("partial",
                          f"stop submission changed position {current}->{after_submit}; state not advanced",
                          symbol=symbol)
        st["stop_price"] = new_stop
        st["stop_tag"] = alert.meta.get("tag", "")
        st["updated"] = time.time()
        self._set_sym_state(symbol, st)
        self._log("INFO", f"[{symbol}] stop → {new_stop} ({alert.meta.get('tag','')})")
        return Result("executed", f"stop moved {old_stop}→{new_stop} ({alert.meta.get('tag','')})", symbol=symbol)

    # ── admin ──
    def flatten_all(self, reason: str = "manual") -> Dict[str, Any]:
        with self._lock:
            out: Dict[str, Any] = {"cancelled": 0, "closed": [], "failed": []}
            failed_symbols = set()
            for p in self.broker.positions():
                symbol = p["symbol"]
                last_stop = self._sym_state(symbol).get("stop_price")
                try:
                    o = self.broker.close_position(symbol)
                    status = o.status if o else "n/a"
                    if o is not None and status in ("new", "accepted", "partially_filled"):
                        try:
                            o = self.broker.wait_filled(o.id, 15.0)
                            status = o.status
                        except Exception:
                            status = "unknown"
                    remaining = float(self.broker.position(symbol))
                    confirmed_flat = abs(remaining) < 1e-9
                    cancel_ok = True
                    if confirmed_flat:
                        try:
                            out["cancelled"] += self.broker.cancel_orders(symbol)
                            residual = self.broker.open_orders(symbol)
                            if residual:
                                out["cancel_error"] = f"{len(residual)} residual order(s) still open"
                                cancel_ok = False
                        except Exception as ex:
                            out["cancel_error"] = str(ex)
                            cancel_ok = False
                    out["closed"].append({"symbol": symbol, "qty": p["qty"], "order": o.id if o else None,
                                          "remaining": remaining, "confirmed_flat": confirmed_flat,
                                          "protection_cleared": cancel_ok})
                    if not confirmed_flat:
                        _protected, protection = self._ensure_protection(symbol, last_stop, 0, "flatten close")
                        out["closed"][-1]["protection"] = protection
                    self.journal.add_order(None, symbol, "sell" if p["qty"] > 0 else "buy", abs(p["qty"]), "market",
                                           "flatten", broker_order_id=o.id if o else "", status=status, note=reason)
                    if not confirmed_flat or not cancel_ok or status in ("rejected", "canceled", "expired", "unknown"):
                        failed_symbols.add(symbol)
                except Exception as ex:
                    _protected, protection = self._ensure_protection(symbol, last_stop, 0, "flatten exception")
                    out["closed"].append({"symbol": symbol, "error": str(ex), "protection": protection})
                    failed_symbols.add(symbol)
            # A stale stop on a symbol that is already flat is still dangerous:
            # it can open a new position after flatten has cleared state.
            try:
                orphan_symbols = {o.symbol for o in self.broker.open_orders(None) if o.symbol}
            except Exception as ex:
                orphan_symbols = set()
                out["cancel_error"] = f"could not inspect open orders: {ex}"
                # State cannot be safely cleared while order visibility is lost.
                failed_symbols.update(str(k)[4:] for k in self.journal.all_state() if str(k).startswith("sym:"))
            for orphan in sorted(orphan_symbols - failed_symbols):
                try:
                    out["cancelled"] += self.broker.cancel_orders(orphan)
                    residual = self.broker.open_orders(orphan)
                    if residual:
                        failed_symbols.add(orphan)
                        out["cancel_error"] = f"{len(residual)} residual order(s) still open on {orphan}"
                except Exception as ex:
                    failed_symbols.add(orphan)
                    out["cancel_error"] = f"cancel failed on {orphan}: {ex}"
            for k in list(self.journal.all_state().keys()):
                if k.startswith("sym:") and str(k)[4:] not in failed_symbols:
                    self.journal.set_state(k, {})
            out["failed"] = sorted(failed_symbols)
            self._log("WARN", f"FLATTEN ALL ({reason}): {out}")
            return out

    def status(self) -> Dict[str, Any]:
        st = {
            "mode": self.cfg.execution_mode, "broker": getattr(self.broker, "name", "?"),
            "paused": self.paused(), "pause_reason": self.journal.get_state("pause_reason", ""),
            "uptime_sec": time.time() - self.started_at,
            "last_alert_age_sec": (time.time() - self.last_alert_at) if self.last_alert_at else None,
            "last_error": self.last_error,
            "symbol_state": {k[4:]: v for k, v in self.journal.all_state().items() if k.startswith("sym:")},
        }
        try:
            syms = {s for s in self.cfg.symbol_map.values()} | {k[4:] for k in self.journal.all_state() if k.startswith("sym:")}
            st["quotes"] = {s: self.quote(s) for s in sorted(syms) if s}
            st["account"] = self.broker.account()
            c = self.broker.clock()
            st["market"] = {"is_open": c.is_open, "next_open": c.next_open, "next_close": c.next_close}
            st["positions"] = self.broker.positions()
            st["open_orders"] = [o.__dict__ | {"legs": [l.__dict__ for l in o.legs]} for o in self.broker.open_orders(None)]
        except Exception as ex:
            st["broker_error"] = str(ex)
        return st
