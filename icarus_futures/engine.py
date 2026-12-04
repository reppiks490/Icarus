# CL (Claude, Anthropic) — 2026-10-04 — icarus_futures.engine: execution coordinator (risk before venue, recovery, flatten)
"""Flow for every intent: duplicate suppression -> risk governor -> journal -> venue.
Restart rebuilds the book from the journal and never resubmits; any order that was live
at the crash blocks new risk until reconcile() has compared the book with the venue's
authoritative open orders and positions. Modes are explicit identities: SIM and PAPER
run against SimVenue; SHADOW records decisions without a venue; LIVE requires a venue
of kind LIVE AND a separate production-governance record that authorizes it (none
exists, so LIVE construction fails closed)."""
from __future__ import annotations

import json
import inspect
import math
import os
from dataclasses import asdict
from datetime import datetime, timezone

from . import EXECUTION_AUTHORIZED
from .journal import Journal
from .orders import LIVE_STATES, TERMINAL, Intent, OrderBook, S
from .risk import PortfolioState, RiskGovernor

MODES = ("SIM", "PAPER", "SHADOW", "LIVE")


class ExecutionEngine:
    def __init__(self, venue, governor: RiskGovernor, journal: Journal, mode: str = "SIM",
                 governance_path: str = "config/production_governance.json",
                 trace=None, trace_context=None):
        if mode not in MODES:
            raise ValueError(mode)
        self.live_authorized = False
        if mode == "LIVE":
            gov = {}
            if os.path.exists(governance_path):
                with open(governance_path, encoding="utf-8") as f:
                    gov = json.load(f)
            if venue is None or getattr(venue, "kind", "") != "LIVE" or gov.get("production_authorized") is not True:
                raise PermissionError("LIVE mode requires a LIVE venue and a production-governance authorization")
            self.live_authorized = True
        if mode in ("SIM", "PAPER") and (venue is None or venue.kind not in ("SIM", "PAPER")):
            raise ValueError(f"{mode} mode needs a SIM/PAPER venue")
        self.mode, self.venue, self.gov, self.journal = mode, venue, governor, journal
        self.trace = trace
        self.trace_context = dict(trace_context or {})
        self.trace_errors = []
        self.book = OrderBook()
        self.state = PortfolioState()
        self.vetoes = []
        self.needs_reconcile = False
        self._by_client = {}
        self._recover()

    # ---------- recovery ----------
    def _recover(self):
        recs = self.journal.replay() if os.path.exists(self.journal.path) else []
        for r in recs:
            k, p = r["kind"], r["payload"]
            if k == "intent":
                o, _ = self.book.add(Intent(**p["intent"]))
                if not p["decision"]["allowed"]:
                    o.state = S.REJECTED
            elif k == "sent":
                self.book.on_sent(p["order_id"])
            elif k == "timeout":
                self.book.on_timeout(p["order_id"])
            elif k == "replace_requested":
                order = self.book.orders.get(p.get("order_id"))
                if order is not None and order.state not in TERMINAL:
                    # The request may have reached the venue before the crash,
                    # but no acknowledgement was durably recorded. Keep a
                    # durable marker through later fills so reconciliation
                    # cannot silently accept the stale working price.
                    order.replace_unresolved = True
                    order.pending_replace_price = p.get("new_price")
                    if order.state in (S.WORKING, S.PARTIALLY_FILLED):
                        order._to(S.AMBIGUOUS, "replace request outcome unknown after restart")
                    self.book.alarms.append(
                        f"{order.id}: replace outcome unknown after restart"
                    )
            elif k == "venue_event":
                self._apply(p, journal=False)
            elif k == "reconciled":
                for oid, broker_id in p.get("resolved", {}).items():
                    self.book.on_ack(oid, broker_id)
                for oid in p.get("not_at_venue", []):
                    self.book.orders[oid].state = S.REJECTED
        self.needs_reconcile = any(
            o.state in LIVE_STATES
            or o.state == S.AMBIGUOUS
            or (o.replace_unresolved and o.state not in TERMINAL)
            for o in self.book.orders.values()
        )

    # ---------- state ----------
    def portfolio(self) -> PortfolioState:
        self.state.positions = dict(self.book.positions)
        self.state.ambiguous_orders = len(self.book.ambiguous()) + (1 if self.needs_reconcile else 0)
        return self.state

    # ---------- intents ----------
    def submit(self, intent: Intent, now: datetime = None) -> dict:
        now = now or datetime.now(timezone.utc)
        existing = self.book.orders.get(intent.intent_id)
        if existing is not None:
            return dict(status="DUPLICATE_SUPPRESSED", order_id=existing.id,
                        state=existing.state.value)
        d = self.gov.evaluate(intent, self.portfolio(), now)
        # Record the decision before the book or journal changes. If the trace
        # sink fails, no order exists and the same intent can be retried; a
        # pre-send audit failure must not create a PENDING_SUBMIT dead end.
        self._trace_decision(intent, d, intent.intent_id, now)
        # Journal before the book insert: a journal failure must not leave a
        # PENDING_SUBMIT order that suppresses a retry of the same intent.
        self.journal.append("intent", dict(intent=asdict(intent), decision=asdict(d), at=now.isoformat()))
        o, created = self.book.add(intent)
        if not created:  # defensive only: single-threaded duplicate was handled above
            return dict(status="DUPLICATE_SUPPRESSED", order_id=o.id, state=o.state.value)
        if not d.allowed:
            o.state = S.REJECTED
            o.reject = dict(code="RISK_VETO", reasons=d.codes)
            self.vetoes = (self.vetoes + [dict(at=now.isoformat(), order_id=o.id, codes=d.codes)])[-50:]
            return self._trace_execution(o.id, dict(
                status="VETOED", order_id=o.id, codes=d.codes, reasons=d.reasons), now)
        if self.mode == "SHADOW":
            return self._trace_execution(o.id, dict(status="SHADOW_RECORDED", order_id=o.id), now)
        self.book.on_sent(o.id)
        self.journal.append("sent", dict(order_id=o.id))
        try:
            r = self.venue.submit(o.id, intent.symbol, intent.side, intent.qty, intent.kind, intent.price)
        except (ConnectionError, TimeoutError):
            self.book.on_timeout(o.id)
            self.journal.append("timeout", dict(order_id=o.id))
            return self._trace_execution(o.id, dict(status="AMBIGUOUS", order_id=o.id), now)
        if r.get("status") == "timeout":
            self.book.on_timeout(o.id)
            self.journal.append("timeout", dict(order_id=o.id))
            return self._trace_execution(o.id, dict(status="AMBIGUOUS", order_id=o.id), now)
        self.pump()
        return self._trace_execution(o.id, dict(
            status=self.book.orders[o.id].state.value, order_id=o.id), now)

    def _trace_decision(self, intent, decision, order_id: str, now: datetime) -> None:
        """Record the pre-send research/risk/intent evidence before a venue call.

        A trace write failure here is fail-closed: no order has been sent yet,
        so the caller can safely retry the whole decision. The post-send
        receipt is appended separately by `_trace_execution`.
        """
        if self.trace is None:
            return
        research = self.trace_context.get("research", {})
        feed = self.trace_context.get("feed")
        recorder = getattr(self.trace, "record_decision", None)
        if callable(recorder):
            recorder(
                research=research, feed=feed, risk=asdict(decision),
                intent=asdict(intent),
                execution={"status": "PENDING", "order_id": order_id},
                at=now.isoformat(),
            )
        else:
            payload = {
                "research": research,
                "risk": asdict(decision),
                "intent": asdict(intent),
                "execution": {"status": "PENDING", "order_id": order_id},
            }
            if feed is not None:
                payload["feed"] = feed
            self.trace.append("decision", payload, at=now.isoformat())

    def _trace_execution(self, order_id: str, result: dict, now: datetime) -> dict:
        """Append the durable post-send result; a failure is visible, not silent."""
        if self.trace is not None:
            try:
                self.trace.append("execution", {
                    "order_id": order_id,
                    "status": result.get("status"),
                    "journal_hash": self.journal.last_hash,
                    "journal_linkage": "current_journal_tail",
                }, at=now.isoformat())
            except Exception as exc:
                self.trace_errors = (self.trace_errors + [str(exc)])[-10:]
                self.book.alarms.append(f"decision trace write failed: {exc}")
                result = dict(result, trace_error=str(exc))
        return result

    def cancel(self, order_id: str) -> bool:
        o = self.book.orders[order_id]
        if not o.broker_id or not self.book.on_cancel_requested(order_id):
            return False
        self._call_venue_with_client_id(self.venue.cancel, o.broker_id, client_id=o.id)
        self.pump()
        return True

    def _call_venue_with_client_id(self, method, broker_id, *args, client_id):
        """Call old one-argument adapters and newer client-id-aware adapters."""
        try:
            parameters = inspect.signature(method).parameters.values()
            supports_client_id = any(
                parameter.name == "client_id" or parameter.kind is inspect.Parameter.VAR_KEYWORD
                for parameter in parameters
            )
        except (TypeError, ValueError):
            supports_client_id = False
        if supports_client_id:
            return method(broker_id, *args, client_id=client_id)
        # Keep adapters written to the original one-argument protocol usable;
        # the broker ID remains the scoped target for those implementations.
        return method(broker_id, *args)

    def replace(self, order_id: str, new_price: float) -> dict:
        """Replace an acknowledged working order's price with an explicit result.

        A replace is only attempted for a known, broker-acknowledged
        WORKING/PARTIALLY_FILLED order at a finite positive price. The request
        is journaled before the venue call; a timeout, disconnect or unknown
        venue result becomes AMBIGUOUS and blocks new risk until reconciliation.
        """
        order = self.book.orders.get(order_id)
        if order is None:
            return dict(status="UNKNOWN_ORDER", order_id=order_id)
        if (type(new_price) not in (int, float)
                or not math.isfinite(new_price) or new_price <= 0):
            return dict(status="INVALID_PRICE", order_id=order_id)
        if not order.broker_id:
            return dict(status="NOT_REPLACEABLE", order_id=order_id,
                        reason="order is not acknowledged")
        if order.replace_unresolved:
            # A second request would make an acknowledgement ambiguous: a late
            # ack for the first request could overwrite the newer price. Require
            # reconciliation (or a proven ack) first.
            return dict(status="NOT_REPLACEABLE", order_id=order_id,
                        reason="previous replace outcome is unresolved; reconcile first")
        if order.state not in (S.WORKING, S.PARTIALLY_FILLED):
            return dict(status="NOT_REPLACEABLE", order_id=order_id,
                        reason=f"order is {order.state.value}")
        venue_replace = getattr(self.venue, "replace", None)
        if not callable(venue_replace):
            return dict(status="UNAVAILABLE", order_id=order_id,
                        reason="venue does not support replace")
        if not self.book.on_replace_requested(order_id):
            return dict(status="NOT_REPLACEABLE", order_id=order_id,
                        reason="order state changed")
        price = float(new_price)
        order.replace_unresolved = True
        order.pending_replace_price = price
        try:
            self.journal.append("replace_requested", dict(
                order_id=order_id, new_price=price, broker_id=order.broker_id,
                at=datetime.now(timezone.utc).isoformat(),
            ))
        except Exception:
            # The request never became durable, so do not leave a live pending
            # replace marker or state behind. Restore the pre-request state.
            order._to(S.PARTIALLY_FILLED if order.filled else S.WORKING,
                      "replace journal write failed; request not sent")
            order.replace_unresolved = False
            order.pending_replace_price = None
            self.book.alarms.append(f"{order.id}: replace journal write failed")
            return dict(status="UNAVAILABLE", order_id=order_id,
                        reason="journal_write_failed")
        try:
            result = self._call_venue_with_client_id(
                venue_replace, order.broker_id, price, client_id=order.id
            )
        except (ConnectionError, TimeoutError, OSError):
            order._to(S.AMBIGUOUS, "replace request transport outcome unknown")
            self.book.alarms.append(f"{order.id}: replace outcome unknown")
            self.needs_reconcile = True
            return dict(status="AMBIGUOUS", order_id=order_id, price=price,
                        state=order.state.value, reason="transport_error")
        if not isinstance(result, dict):
            order._to(S.AMBIGUOUS, "malformed replace response")
            self.book.alarms.append(f"{order.id}: malformed replace response")
            self.needs_reconcile = True
            return dict(status="AMBIGUOUS", order_id=order_id, price=price,
                        state=order.state.value, reason="malformed_response")
        if result.get("status") in ("timeout", "not_found", "rejected"):
            # A rejected replace leaves the engine unable to prove whether the
            # venue kept the old order or applied a partial change. Fail closed
            # rather than silently keeping PENDING_REPLACE as a live state.
            order._to(S.AMBIGUOUS, f"replace result {result.get('status')}")
            self.book.alarms.append(f"{order.id}: replace result {result.get('status')}")
            self.needs_reconcile = True
            return dict(status="AMBIGUOUS", order_id=order_id, price=price,
                        state=order.state.value, reason=result.get("status"))
        self.pump()
        if order.state == S.PENDING_REPLACE:
            # Some adapters return an acknowledgement even when no replace event
            # is delivered. The request may have reached the venue, so do not
            # leave a live order in an unverified pending state.
            order._to(S.AMBIGUOUS, "replace acknowledgement not received")
            self.book.alarms.append(f"{order.id}: replace acknowledgement not received")
            self.needs_reconcile = True
            return dict(status="AMBIGUOUS", order_id=order_id, price=price,
                        state=order.state.value, reason="ack_not_received")
        return dict(status=("REPLACE_REQUESTED" if order.state in (S.WORKING, S.PARTIALLY_FILLED)
                            else order.state.value),
                    order_id=order_id, price=price, state=order.state.value,
                    venue_status=result.get("status"))

    # ---------- venue events ----------
    def pump(self) -> int:
        evs = self.venue.poll() if self.venue else []
        for ev in evs:
            self._apply(ev)
        return len(evs)

    def _apply(self, ev: dict, journal: bool = True):
        oid = ev.get("client_id")
        if oid not in self.book.orders:
            self.book.alarms.append(f"venue event for unknown order {oid}")
            return
        if journal:
            self.journal.append("venue_event", ev)
        t = ev["type"]
        if t == "ack":
            self.book.on_ack(oid, ev["broker_id"])
        elif t == "fill":
            if ev.get("broker_id") and not self.book.orders[oid].broker_id:
                self.book.on_ack(oid, ev["broker_id"])
            self.book.on_fill(oid, ev["fill_id"], int(ev["qty"]), float(ev["price"]))
        elif t == "cancel_ack":
            self.book.on_cancel_ack(oid)
        elif t == "replace_ack":
            self.book.on_replace_ack(oid, float(ev["price"]))
        elif t == "reject":
            self.book.on_reject(oid, ev.get("code", "UNKNOWN"))
        elif t == "expire":
            self.book.on_expire(oid)

    # ---------- reconciliation ----------
    def reconcile(self) -> dict:
        """Authoritative venue truth vs the engine book. Mismatches block new risk."""
        self.pump()
        readback_order = getattr(self.venue, "reconcile_order", None)
        readback_resolved = {}
        if callable(readback_order):
            for order in list(self.book.orders.values()):
                if order.state == S.AMBIGUOUS or (order.state in LIVE_STATES and not order.broker_id):
                    result = readback_order(order.id, order.intent.symbol, order.intent.side,
                                            order.intent.qty, order.intent.kind, order.intent.price)
                    if result.get("status") == "ack" and result.get("broker_id") is not None:
                        readback_resolved[order.id] = str(result["broker_id"])
            # A readback can validate the broker identity and release callbacks
            # that arrived before that identity was trusted. Apply those events
            # before comparing positions or deciding whether ambiguity remains.
            self.pump()
        venue_open = {}
        duplicate_refs = set()
        invalid_snapshot = False
        try:
            open_order_rows = self.venue.open_orders()
        except (OSError, TimeoutError, ValueError, TypeError):
            self.needs_reconcile = True
            rep = dict(resolved={}, not_at_venue=[], mismatched_orders={},
                       incomplete_open_order_snapshot=True,
                       open_order_readback_error="UNAVAILABLE_OR_INVALID",
                       position_mismatch={}, ambiguous=[o.id for o in self.book.ambiguous()])
            self.journal.append("reconciled", rep)
            return rep
        for row in open_order_rows:
            if not isinstance(row, dict):
                invalid_snapshot = True
                continue
            client_id = row.get("client_id")
            if not isinstance(client_id, str) or not client_id:
                invalid_snapshot = True
                continue
            if client_id in venue_open:
                duplicate_refs.add(client_id)
            else:
                venue_open[client_id] = row
        venue_pos = self.venue.positions()
        resolved, not_at_venue, mismatched = dict(readback_resolved), [], {}
        for o in list(self.book.orders.values()):
            if o.replace_unresolved and o.state in TERMINAL:
                o.replace_unresolved = False
                o.pending_replace_price = None
                continue
            if (o.state == S.AMBIGUOUS or (o.state in LIVE_STATES and not o.broker_id)
                    or o.replace_unresolved):
                if o.id in venue_open:
                    venue_order = venue_open[o.id]
                    # An unresolved replace may have landed at the new price or
                    # never left the old one. Accept either while requiring the
                    # rest of the venue identity to match; otherwise stay blocked.
                    expected_price = None
                    if o.replace_unresolved:
                        actual_price = venue_order.get("price")
                        candidates = [value for value in
                                      (o.pending_replace_price, o.working_price, o.intent.price)
                                      if value is not None]
                        if actual_price is not None:
                            try:
                                if any(math.isclose(float(actual_price), float(value),
                                                    rel_tol=0.0, abs_tol=1e-9)
                                       for value in candidates):
                                    expected_price = float(actual_price)
                            except (TypeError, ValueError, OverflowError):
                                expected_price = None
                    mismatch = self._reconcile_order_mismatch(
                        o, venue_order, expected_price=expected_price
                    )
                    if o.id in duplicate_refs:
                        mismatch.append("duplicate_client_reference")
                    if mismatch:
                        mismatched[o.id] = mismatch
                        continue
                    broker_id = venue_order.get("broker_id")
                    if not broker_id:
                        mismatched[o.id] = ["missing_broker_id"]
                        continue
                    accept_reconciled = getattr(self.venue, "accept_reconciled_order", None)
                    if callable(accept_reconciled):
                        accept_reconciled(o.id, str(broker_id))
                    if o.replace_unresolved:
                        if expected_price is not None:
                            o.working_price = expected_price
                        o.replace_unresolved = False
                        o.pending_replace_price = None
                    resolved[o.id] = broker_id
                    self.book.on_ack(o.id, broker_id)
                elif invalid_snapshot:
                    mismatched[o.id] = ["incomplete_open_order_snapshot"]
                elif o.replace_unresolved:
                    # No open order proves the replace outcome. Never guess;
                    # keep the order blocked for a later snapshot/readback.
                    mismatched[o.id] = ["replace_outcome_unknown"]
                elif o.filled == 0 and venue_pos.get(o.intent.symbol, 0) == self.book.positions.get(o.intent.symbol, 0):
                    not_at_venue.append(o.id)
                    o.state = S.REJECTED
                    o.reject = dict(code="NOT_AT_VENUE_AFTER_TIMEOUT")
        book_pos = {k: v for k, v in self.book.positions.items() if v}
        mismatch = {k: dict(engine=book_pos.get(k, 0), venue=venue_pos.get(k, 0))
                    for k in set(book_pos) | set(venue_pos) if book_pos.get(k, 0) != venue_pos.get(k, 0)}
        self.state.broker_mismatch = bool(mismatch)
        self.needs_reconcile = (bool(self.book.ambiguous()) or bool(mismatched)
                                or invalid_snapshot
                                or any(o.replace_unresolved and o.state not in TERMINAL
                                       for o in self.book.orders.values()))
        rep = dict(resolved=resolved, not_at_venue=not_at_venue, mismatched_orders=mismatched,
                   incomplete_open_order_snapshot=invalid_snapshot, position_mismatch=mismatch,
                   ambiguous=[o.id for o in self.book.ambiguous()])
        self.journal.append("reconciled", rep)
        return rep

    @staticmethod
    def _reconcile_order_mismatch(order, venue_order: dict,
                                  expected_price=None) -> list[str]:
        """Require complete normalized terms before matching an open order to an intent."""
        intent = order.intent
        required = ("symbol", "side", "quantity", "kind", "price", "remaining", "broker_id")
        if any(key not in venue_order for key in required):
            return ["incomplete_order_identity"]
        mismatches = []
        if venue_order["symbol"] != intent.symbol:
            mismatches.append("symbol")
        if str(venue_order["side"]).upper() != intent.side.upper():
            mismatches.append("side")
        if type(venue_order["quantity"]) is not int or venue_order["quantity"] != intent.qty:
            mismatches.append("quantity")
        if str(venue_order["kind"]).upper() != intent.kind.upper():
            mismatches.append("kind")
        if venue_order["remaining"] != order.remaining:
            mismatches.append("remaining")
        # A replace changes working_price while the immutable intent keeps the
        # original price. Reconcile against the caller's resolved price, then
        # the last acknowledged working price.
        if expected_price is None:
            expected_price = order.working_price if order.working_price is not None else intent.price
        actual_price = venue_order["price"]
        if expected_price is None or actual_price is None:
            if expected_price is not actual_price:
                mismatches.append("price")
        else:
            try:
                if not math.isclose(float(expected_price), float(actual_price), rel_tol=0.0, abs_tol=1e-9):
                    mismatches.append("price")
            except (TypeError, ValueError, OverflowError):
                mismatches.append("price")
        return mismatches

    # ---------- controls ----------
    def pause(self, on: bool = True) -> None:
        self.state.paused = on
        self.journal.append("pause", dict(on=on))

    def flatten_all(self, now: datetime = None) -> list:
        """Cancel working orders, then market out of every position with reduce-only intents."""
        now = now or datetime.now(timezone.utc)
        for o in list(self.book.orders.values()):
            if o.state in (S.WORKING, S.PARTIALLY_FILLED) and o.broker_id:
                self.cancel(o.id)
        out = []
        for sym, q in list(self.book.positions.items()):
            if q:
                it = Intent("FLATTEN", sym, "SELL" if q > 0 else "BUY", abs(q), "MARKET",
                            signal_ts=now.isoformat(), reduce_only=True, tag="flatten")
                out.append(self.submit(it, now))
        return out

    def snapshot(self) -> dict:
        st = self.portfolio()
        by = {}
        for o in self.book.orders.values():
            by[o.state.value] = by.get(o.state.value, 0) + 1
        blocked = st.broker_mismatch or st.ambiguous_orders or st.paused
        return dict(schema="icarus_futures.snapshot/1", mode=self.mode,
                    venue=getattr(self.venue, "name", None), venue_kind=getattr(self.venue, "kind", None),
                    health="BLOCKED" if blocked else ("DEGRADED" if self.book.alarms else "GREEN"),
                    ui_state={"SIM": "PAPER", "PAPER": "PAPER", "SHADOW": "SHADOW", "LIVE": "LIVE"}[self.mode],
                    orders=by, positions={k: v for k, v in st.positions.items() if v},
                    alarms=self.book.alarms[-20:], last_vetoes=self.vetoes[-10:],
                    broker_mismatch=st.broker_mismatch, needs_reconcile=self.needs_reconcile, paused=st.paused,
                    execution_authorized=bool(EXECUTION_AUTHORIZED or self.live_authorized))
