# CL (Claude, Anthropic) — 2026-10-04 — tests for icarus_futures: contracts, order state machine, journal, recovery, chaos
from datetime import date, datetime, timezone
import math
import multiprocessing
import os
import threading

import pytest

from icarus_futures import contracts
from icarus_futures import journal as journal_module
from icarus_futures.engine import ExecutionEngine
from icarus_futures.journal import Journal, JournalCorrupt, journal_lock
from icarus_futures.orders import Intent, OrderBook, S
from icarus_futures.risk import PortfolioState, RiskConfig, RiskGovernor
from icarus_futures.venue import SimVenue

NOW = datetime(2026, 10, 5, 14, 0, tzinfo=timezone.utc)
SYM = "MNQZ26"


def _engine(tmp_path, faults=None, mode="SIM", cfg=None):
    v = SimVenue(faults=dict(faults or {}))
    v.mark(SYM, 20000.0)
    e = ExecutionEngine(v, RiskGovernor(cfg or RiskConfig()), Journal(str(tmp_path / "j.jsonl")), mode=mode)
    e.state.marks[SYM] = 20000.0
    e.state.data_age_s[SYM] = 1.0
    return e, v


def _buy(qty=2, kind="MARKET", price=None, ts="2026-10-05T14:00:00Z", **kw):
    return Intent("t", SYM, "BUY", qty, kind, price, signal_ts=ts, **kw)


# ---------------- contracts ----------------
def test_continuous_identity_resolves_and_rolls():
    # CME: equity roll = Monday prior to the 3rd Friday (Sep 2026: Fri 18th -> roll Mon 14th)
    assert contracts.resolve("NQ1!", date(2026, 9, 13))["contract"] == "NQU26"
    assert contracts.resolve("NQ1!", date(2026, 9, 14))["contract"] == "NQZ26"
    jun = contracts.resolve("ES1!", date(2026, 6, 12))
    assert jun["contract"] == "ESM26" and jun["roll_date"] == "2026-06-15" and jun["last_date"] == "2026-06-18"
    assert contracts.resolve("CME_MINI:MNQ1!", date(2026, 12, 31))["contract"] == "MNQH27"
    assert contracts.resolve("NQ2!", date(2026, 9, 13))["contract"] == "NQZ26"
    g = contracts.resolve("GC1!", date(2026, 9, 1))
    assert g["contract"] == "GCV26" and g["roll_date"] < "2026-09-30"
    with pytest.raises(ValueError):
        contracts.parse_continuous("NQZ2026")   # expiring codes are never user-facing


def test_contract_economics():
    s = contracts.SPECS
    assert s["MNQ"].point_value == 2.0 and s["NQ"].point_value == 20.0 and s["ES"].point_value == 50.0
    assert s["MNQ"].full_equivalent(10) == pytest.approx(1.0)
    assert s["MGC"].notional(1, 2500.0) == pytest.approx(25_000.0)


# ---------------- state machine ----------------
def test_intent_id_is_deterministic_and_duplicates_are_suppressed(tmp_path):
    e, v = _engine(tmp_path)
    a = e.submit(_buy(), NOW)
    b = e.submit(_buy(), NOW)
    assert a["order_id"] == b["order_id"] and b["status"] == "DUPLICATE_SUPPRESSED"
    assert len([o for o in v._orders.values()]) == 1


def test_market_order_fills_and_tracks_average_price(tmp_path):
    e, v = _engine(tmp_path, faults={"partial_fill": 1})
    r = e.submit(_buy(qty=4), NOW)
    v.mark(SYM, 20001.0)
    e.pump()
    v.mark(SYM, 20003.0)
    e.pump()
    o = e.book.orders[r["order_id"]]
    assert o.state == S.FILLED and o.filled == 4 and e.book.positions[SYM] == 4
    assert o.avg_price == pytest.approx((2 * 20001.25 + 2 * 20003.25) / 4)


def test_duplicate_fill_reports_are_ignored(tmp_path):
    e, v = _engine(tmp_path, faults={"duplicate_fill": 1})
    r = e.submit(_buy(qty=2), NOW)
    v.mark(SYM, 20000.0)
    e.pump()
    assert e.book.positions[SYM] == 2 and e.book.orders[r["order_id"]].state == S.FILLED


def test_fill_during_cancel_wins_and_late_cancel_ack_is_ignored():
    b = OrderBook()
    o, _ = b.add(_buy(qty=2, kind="LIMIT", price=19990.0))
    b.on_sent(o.id); b.on_ack(o.id, "S1")
    assert b.on_cancel_requested(o.id)
    b.on_fill(o.id, "F1", 2, 19990.0)
    b.on_cancel_ack(o.id)
    assert o.state == S.FILLED and b.positions[SYM] == 2


def test_overfill_is_ambiguous_and_alarms():
    b = OrderBook()
    o, _ = b.add(_buy(qty=1))
    b.on_sent(o.id); b.on_ack(o.id, "S1")
    b.on_fill(o.id, "F1", 3, 20000.0)
    assert o.state == S.AMBIGUOUS and b.alarms


def test_reject_is_classified(tmp_path):
    e, _ = _engine(tmp_path, faults={"reject:INSUFFICIENT_MARGIN": 1})
    r = e.submit(_buy(), NOW)
    o = e.book.orders[r["order_id"]]
    assert o.state == S.REJECTED and o.reject == dict(code="INSUFFICIENT_MARGIN", retryable=False, raw="INSUFFICIENT_MARGIN")


# ---------------- replace lifecycle ----------------
def _working_limit(tmp_path):
    e, v = _engine(tmp_path)
    result = e.submit(_buy(qty=2, kind="LIMIT", price=19000.0), NOW)
    order = e.book.orders[result["order_id"]]
    assert order.state == S.WORKING and order.broker_id
    return e, v, order


def test_replace_working_limit_updates_working_price_and_venue(tmp_path):
    e, v, order = _working_limit(tmp_path)
    result = e.replace(order.id, 19010.0)
    assert result["status"] == "REPLACE_REQUESTED"
    assert result["state"] == "WORKING"
    assert order.state == S.WORKING
    assert order.working_price == pytest.approx(19010.0)
    assert v._orders[order.broker_id].price == pytest.approx(19010.0)


def test_replace_rejects_unknown_unacknowledged_and_invalid_prices(tmp_path):
    e, v, order = _working_limit(tmp_path)
    assert e.replace("unknown-order", 19010.0)["status"] == "UNKNOWN_ORDER"
    for price in (0, -1, math.nan, math.inf, True):
        result = e.replace(order.id, price)
        assert result["status"] == "INVALID_PRICE"
    assert order.state == S.WORKING and order.working_price == pytest.approx(19000.0)

    ambiguous, _ = _engine(tmp_path / "unacknowledged", faults={"drop_ack": 1})
    submitted = ambiguous.submit(_buy(kind="LIMIT", price=19000.0), NOW)
    result = ambiguous.replace(submitted["order_id"], 19010.0)
    assert result["status"] == "NOT_REPLACEABLE"
    assert "not acknowledged" in result["reason"]


def test_replace_rejects_terminal_and_unavailable_venue(tmp_path):
    e, v = _engine(tmp_path)
    result = e.submit(_buy(qty=1), NOW)
    v.mark(SYM, 20001.0)
    e.pump()
    terminal = e.replace(result["order_id"], 20002.0)
    assert terminal["status"] == "NOT_REPLACEABLE"
    assert "FILLED" in terminal["reason"]

    e2, v2, order = _working_limit(tmp_path / "no-replace")
    v2.replace = None
    unavailable = e2.replace(order.id, 19010.0)
    assert unavailable["status"] == "UNAVAILABLE"
    assert order.state == S.WORKING


def test_replace_venue_timeout_becomes_ambiguous_and_blocks_risk(tmp_path):
    e, v, order = _working_limit(tmp_path)
    v.replace = lambda broker_id, new_price, client_id=None: dict(status="timeout")
    result = e.replace(order.id, 19010.0)
    assert result["status"] == "AMBIGUOUS"
    assert order.state == S.AMBIGUOUS and e.needs_reconcile
    blocked = e.submit(_buy(qty=1, ts="replacement-blocked"), NOW)
    assert blocked["status"] == "VETOED" and "AMBIGUOUS_ORDERS" in blocked["codes"]


def test_replace_without_ack_or_malformed_response_becomes_ambiguous(tmp_path):
    e, v, order = _working_limit(tmp_path)
    v.replace = lambda broker_id, new_price, client_id=None: dict(status="ok")
    result = e.replace(order.id, 19010.0)
    assert result["status"] == "AMBIGUOUS" and result["reason"] == "ack_not_received"
    assert order.state == S.AMBIGUOUS and e.needs_reconcile

    e2, v2, order2 = _working_limit(tmp_path / "malformed")
    v2.replace = lambda broker_id, new_price, client_id=None: None
    result = e2.replace(order2.id, 19010.0)
    assert result["status"] == "AMBIGUOUS" and result["reason"] == "malformed_response"
    assert order2.state == S.AMBIGUOUS and e2.needs_reconcile


def test_duplicate_replace_ack_cannot_overwrite_newer_price():
    b = OrderBook()
    o, _ = b.add(_buy(qty=2, kind="LIMIT", price=19000.0))
    b.on_sent(o.id); b.on_ack(o.id, "S1")
    assert b.on_replace_requested(o.id)
    b.on_replace_ack(o.id, 19010.0)
    assert o.working_price == pytest.approx(19010.0)
    b.on_replace_ack(o.id, 19000.0)
    assert o.working_price == pytest.approx(19010.0)
    assert o.replace_unresolved is False


def test_replace_journal_failure_restores_order_and_does_not_send(tmp_path):
    e, v, order = _working_limit(tmp_path)
    original_price = order.working_price
    e.journal.append = lambda *args, **kwargs: (_ for _ in ()).throw(OSError("disk full"))
    result = e.replace(order.id, 19010.0)
    assert result["status"] == "UNAVAILABLE"
    assert result["reason"] == "journal_write_failed"
    assert order.state == S.WORKING
    assert order.working_price == pytest.approx(original_price)
    assert order.replace_unresolved is False
    assert v._orders[order.broker_id].price == pytest.approx(original_price)


def test_stale_replace_ack_cannot_overwrite_pending_price():
    b = OrderBook()
    o, _ = b.add(_buy(qty=2, kind="LIMIT", price=19000.0))
    b.on_sent(o.id); b.on_ack(o.id, "S1")
    assert b.on_replace_requested(o.id)
    o.pending_replace_price = 19010.0
    b.on_replace_ack(o.id, 19010.0)
    assert b.on_replace_requested(o.id)
    o.pending_replace_price = 19020.0
    b.on_replace_ack(o.id, 19010.0)  # stale ack for the previous request
    assert o.working_price == pytest.approx(19010.0)
    assert o.replace_unresolved is True
    b.on_replace_ack(o.id, 19020.0)
    assert o.working_price == pytest.approx(19020.0)
    assert o.replace_unresolved is False


def test_second_replace_is_rejected_while_recovery_is_unresolved(tmp_path):
    e, v, order = _working_limit(tmp_path)
    e.journal.append("replace_requested", dict(
        order_id=order.id, new_price=19010.0, broker_id=order.broker_id,
        at="2026-10-05T14:10:00+00:00",
    ))
    restarted = ExecutionEngine(v, RiskGovernor(), Journal(str(tmp_path / "j.jsonl")), mode="SIM")
    replayed = restarted.book.orders[order.id]
    assert replayed.replace_unresolved is True
    result = restarted.replace(order.id, 19020.0)
    assert result["status"] == "NOT_REPLACEABLE"
    assert "unresolved" in result["reason"]
    assert restarted.needs_reconcile is True


def test_replace_journal_replay_and_restart_reconcile(tmp_path):
    e, v, order = _working_limit(tmp_path)
    assert e.replace(order.id, 19010.0)["status"] == "REPLACE_REQUESTED"
    restarted = ExecutionEngine(v, RiskGovernor(), Journal(str(tmp_path / "j.jsonl")), mode="SIM")
    replayed = restarted.book.orders[order.id]
    assert replayed.state == S.WORKING
    assert replayed.working_price == pytest.approx(19010.0)
    assert restarted.reconcile()["position_mismatch"] == {}
    assert not restarted.needs_reconcile


def test_replace_recovery_keeps_ambiguity_through_partial_fill(tmp_path):
    e, v, order = _working_limit(tmp_path)
    e.journal.append("replace_requested", dict(
        order_id=order.id, new_price=19010.0, broker_id=order.broker_id,
        at="2026-10-05T14:10:00+00:00",
    ))
    # The venue applied the replace and filled one unit, but the acknowledgement
    # was lost before it could be journaled.
    v._orders[order.broker_id].price = 19010.0
    v._orders[order.broker_id].filled = 1
    v._pos[SYM] = 1
    e._apply(dict(type="fill", client_id=order.id, broker_id=order.broker_id,
                  fill_id="F-replace-partial", qty=1, price=19010.0))

    restarted = ExecutionEngine(v, RiskGovernor(), Journal(str(tmp_path / "j.jsonl")), mode="SIM")
    replayed = restarted.book.orders[order.id]
    assert replayed.state == S.PARTIALLY_FILLED
    assert replayed.replace_unresolved is True
    assert restarted.needs_reconcile
    rep = restarted.reconcile()
    assert rep["mismatched_orders"] == {}
    assert replayed.working_price == pytest.approx(19010.0)
    assert replayed.replace_unresolved is False
    assert restarted.needs_reconcile is False


def test_unacknowledged_replace_replay_is_ambiguous_until_reconcile(tmp_path):
    e, v, order = _working_limit(tmp_path)
    e.journal.append("replace_requested", dict(
        order_id=order.id, new_price=19010.0, broker_id=order.broker_id,
        at="2026-10-05T14:10:00+00:00",
    ))
    restarted = ExecutionEngine(v, RiskGovernor(), Journal(str(tmp_path / "j.jsonl")), mode="SIM")
    replayed = restarted.book.orders[order.id]
    assert replayed.state == S.AMBIGUOUS
    assert restarted.needs_reconcile
    rep = restarted.reconcile()
    assert order.id in rep["resolved"]
    assert replayed.state == S.WORKING
    assert not restarted.needs_reconcile


def test_oco_sibling_cancelled_when_one_leg_fills():
    b = OrderBook()
    tp, _ = b.add(Intent("t", SYM, "SELL", 1, "LIMIT", 20100.0, "x", oco_group="g1"))
    sl, _ = b.add(Intent("t", SYM, "SELL", 1, "STOP", 19900.0, "x", oco_group="g1"))
    for o, bid in ((tp, "S1"), (sl, "S2")):
        b.on_sent(o.id); b.on_ack(o.id, bid)
    b.on_fill(tp.id, "F1", 1, 20100.0)
    assert tp.state == S.FILLED and sl.state == S.PENDING_CANCEL


# ---------------- ambiguity, reconciliation, recovery ----------------
def test_lost_ack_is_ambiguous_blocks_risk_then_reconciles(tmp_path):
    e, v = _engine(tmp_path, faults={"drop_ack": 1})
    r = e.submit(_buy(kind="LIMIT", price=19000.0), NOW)
    assert r["status"] == "AMBIGUOUS"
    blocked = e.submit(_buy(ts="2026-10-05T14:01:00Z"), NOW)
    assert blocked["status"] == "VETOED" and "AMBIGUOUS_ORDERS" in blocked["codes"]
    rep = e.reconcile()
    assert r["order_id"] in rep["resolved"] and e.book.orders[r["order_id"]].state == S.WORKING
    assert e.submit(_buy(ts="2026-10-05T14:02:00Z"), NOW)["status"] in ("FILLED", "WORKING")


def test_legacy_open_order_without_full_terms_stays_ambiguous(tmp_path):
    e, v = _engine(tmp_path, faults={"drop_ack": 1})
    r = e.submit(_buy(kind="LIMIT", price=19000.0), NOW)
    assert r["status"] == "AMBIGUOUS"
    v.open_orders = lambda: [{
        "broker_id": "S1", "client_id": r["order_id"], "symbol": SYM,
        "side": "BUY", "remaining": 1, "price": 19000.0,
    }]

    rep = e.reconcile()

    assert r["order_id"] not in rep["resolved"]
    assert rep["mismatched_orders"][r["order_id"]] == ["incomplete_order_identity"]
    assert e.book.orders[r["order_id"]].state is S.AMBIGUOUS
    assert e.snapshot()["health"] == "BLOCKED"


def test_disconnect_mid_submit_is_ambiguous_not_retried(tmp_path):
    e, v = _engine(tmp_path, faults={"disconnect": 1})
    r = e.submit(_buy(), NOW)
    assert r["status"] == "AMBIGUOUS" and len(v._orders) == 0
    v.connected = True
    rep = e.reconcile()
    assert rep["not_at_venue"] == [r["order_id"]]


def test_restart_rebuilds_from_journal_without_replaying_orders(tmp_path):
    e, v = _engine(tmp_path)
    r = e.submit(_buy(qty=3), NOW)
    v.mark(SYM, 20002.0)
    e.pump()
    w = e.submit(_buy(qty=1, kind="LIMIT", price=19000.0, ts="2026-10-05T14:05:00Z"), NOW)
    sent_before = len(v._orders)
    e2 = ExecutionEngine(v, RiskGovernor(), Journal(str(tmp_path / "j.jsonl")), mode="SIM")
    assert len(v._orders) == sent_before                       # nothing resubmitted
    assert e2.book.positions[SYM] == 3 and e2.book.orders[r["order_id"]].state == S.FILLED
    assert e2.book.orders[w["order_id"]].state == S.WORKING and e2.needs_reconcile
    assert e2.submit(_buy(qty=3), NOW)["status"] == "DUPLICATE_SUPPRESSED"     # same intent: never re-sent
    assert "AMBIGUOUS_ORDERS" in e2.submit(_buy(qty=1), NOW)["codes"]           # new risk waits for reconcile
    e2.reconcile()
    assert not e2.needs_reconcile and not e2.state.broker_mismatch


def test_position_mismatch_blocks_new_risk_but_allows_reduction(tmp_path):
    e, v = _engine(tmp_path)
    e.submit(_buy(qty=2), NOW)
    v.mark(SYM, 20000.0)
    e.pump()
    v._pos[SYM] = 5                          # venue truth diverges (e.g. a manual trade)
    assert e.reconcile()["position_mismatch"][SYM] == dict(engine=2, venue=5)
    assert "BROKER_MISMATCH" in e.submit(_buy(qty=1, ts="t2"), NOW)["codes"]
    out = e.flatten_all(NOW)
    assert out and out[0]["status"] in ("FILLED", "WORKING", "SUBMITTED")


def test_two_journal_instances_extend_one_chain(tmp_path):
    p = tmp_path / "j.jsonl"
    first = Journal(str(p))
    second = Journal(str(p))
    first.append("a", {"x": 1})
    second.append("b", {"x": 2})
    first.append("c", {"x": 3})

    records = first.replay()
    assert [record["kind"] for record in records] == ["a", "b", "c"]
    assert [record["prev"] for record in records[1:]] == [records[0]["hash"], records[1]["hash"]]


def test_journal_terminates_valid_unterminated_tail_before_append(tmp_path):
    p = tmp_path / "j.jsonl"
    j = Journal(str(p))
    j.append("a", {"x": 1})
    p.write_text(p.read_text().rstrip("\n"), encoding="utf-8")

    restarted = Journal(str(p))
    restarted.append("b", {"x": 2})
    records = restarted.replay()
    assert [record["kind"] for record in records] == ["a", "b"]
    assert p.read_text(encoding="utf-8").endswith("\n")


def test_journal_rejects_valid_json_malformed_final_record(tmp_path):
    p = tmp_path / "j.jsonl"
    j = Journal(str(p))
    j.append("a", {"x": 1})
    with open(p, "a") as f:
        f.write('{"kind":"b"}\n')

    with pytest.raises(JournalCorrupt, match="malformed record"):
        Journal(str(p))


def test_journal_repairs_uncommitted_tail_before_next_append(tmp_path):
    p = tmp_path / "j.jsonl"
    j = Journal(str(p))
    j.append("a", {"x": 1})
    with open(p, "a") as f:
        f.write('{"kind":"b","pay')

    restarted = Journal(str(p))
    assert restarted.torn_tail and len(restarted.replay()) == 1
    restarted.append("c", {"x": 3})

    assert not restarted.torn_tail
    assert [record["kind"] for record in restarted.replay()] == ["a", "c"]


def test_journal_repairs_trailing_blank_line_before_next_append(tmp_path):
    p = tmp_path / "j.jsonl"
    j = Journal(str(p))
    j.append("a", {"x": 1})
    with open(p, "a") as f:
        f.write("\n")

    restarted = Journal(str(p))
    assert restarted.torn_tail
    restarted.append("b", {"x": 2})

    assert [record["kind"] for record in restarted.replay()] == ["a", "b"]


def test_journal_repairs_newline_terminated_partial_record(tmp_path):
    p = tmp_path / "j.jsonl"
    j = Journal(str(p))
    j.append("a", {"x": 1})
    with open(p, "a") as f:
        f.write('{"kind":"b","pay\n')

    restarted = Journal(str(p))
    restarted.append("c", {"x": 3})

    assert [record["kind"] for record in restarted.replay()] == ["a", "c"]


def test_journal_recovers_when_only_a_partial_record_was_ever_written(tmp_path):
    p = tmp_path / "j.jsonl"
    p.write_text('{"kind":"b","pay\n', encoding="utf-8")

    restarted = Journal(str(p))
    assert restarted.torn_tail
    restarted.append("a", {"x": 1})

    assert [record["kind"] for record in restarted.replay()] == ["a"]


def test_journal_torn_tail_tolerated_but_mid_file_corruption_fails_closed(tmp_path):
    p = tmp_path / "j.jsonl"
    j = Journal(str(p))
    j.append("a", {"x": 1}); j.append("b", {"x": 2})
    with open(p, "a") as f:
        f.write('{"kind":"c","pay')                 # process died mid-write
    j2 = Journal(str(p))
    assert j2.torn_tail and len(j2.replay()) == 2
    lines = p.read_text().split("\n")
    lines[0] = lines[0].replace('"x":1', '"x":9')
    p.write_text("\n".join(lines))
    with pytest.raises(JournalCorrupt):
        Journal(str(p))


# ---------------- cross-process append lock ----------------
def _append_in_process(path, count, start):
    if not start.wait(60):
        raise RuntimeError("journal append barrier timed out")
    journal = Journal(path)
    for index in range(count):
        journal.append("order", {"pid": os.getpid(), "index": index})


def _hold_journal_lock(path, ready, release):
    with journal_lock(path):
        ready.set()
        release.wait(120)


def test_concurrent_process_appends_keep_one_chain(tmp_path):
    path = str(tmp_path / "j.jsonl")
    Journal(path)                                    # create the journal file and directory
    workers, per_worker = 3, 15
    context = multiprocessing.get_context("spawn")
    start = context.Event()
    processes = [context.Process(target=_append_in_process, args=(path, per_worker, start))
                 for _ in range(workers)]
    try:
        for process in processes:
            process.start()
        start.set()
        for process in processes:
            process.join(120)
            assert process.exitcode == 0
    finally:
        for process in processes:
            if process.is_alive():
                process.terminate()
                process.join(10)

    records = Journal(path).replay()                 # replay recomputes every hash
    assert len(records) == workers * per_worker
    assert [record["prev"] for record in records[1:]] == [record["hash"] for record in records[:-1]]
    written = {(record["payload"]["pid"], record["payload"]["index"]) for record in records}
    assert len(written) == workers * per_worker      # nothing lost or duplicated
    assert len({pid for pid, _index in written}) == workers
    assert {index for _pid, index in written} == set(range(per_worker))
    # End-state invariant only: the signature recheck self-heals most races, so
    # the exclusion itself is proven by the blocking test below.
    assert (tmp_path / "j.jsonl.lock").exists()


def test_append_blocks_while_another_process_holds_the_journal_lock(tmp_path):
    path = str(tmp_path / "j.jsonl")
    journal = Journal(path)
    journal.append("seed", {"x": 1})
    context = multiprocessing.get_context("spawn")
    ready, release, finished = context.Event(), context.Event(), threading.Event()

    def append_when_unblocked():
        journal.append("after", {"x": 2})
        finished.set()

    holder = context.Process(target=_hold_journal_lock, args=(path, ready, release))
    appender = threading.Thread(target=append_when_unblocked, daemon=True)
    try:
        holder.start()
        assert ready.wait(60)
        appender.start()
        # A working OS lock cannot be taken while another process holds it, so
        # this append cannot finish. Without one it appends within milliseconds.
        assert not finished.wait(0.25), "append completed under another process's lock"
        release.set()
        appender.join(60)
        assert finished.is_set()
    finally:
        release.set()
        if appender.ident is not None:
            appender.join(60)
        holder.join(60)
        if holder.is_alive():
            holder.terminate()
            holder.join(10)
    assert holder.exitcode == 0
    assert (tmp_path / "j.jsonl.lock").exists()
    assert [record["kind"] for record in journal.replay()] == ["seed", "after"]


def test_journal_lock_rejects_a_symlinked_sidecar(tmp_path):
    path = str(tmp_path / "j.jsonl")
    Journal(path).append("a", {"x": 1})
    (tmp_path / "j.jsonl.lock").unlink()
    try:
        os.symlink(tmp_path / "outside.lock", tmp_path / "j.jsonl.lock")
    except (OSError, NotImplementedError):
        pytest.skip("this host cannot create symlinks")
    with pytest.raises(ValueError, match="symlink"):
        Journal(path)


def test_journal_lock_rejects_a_hardlinked_sidecar(tmp_path):
    path = os.path.join(str(tmp_path), "j.jsonl")
    target = os.path.join(str(tmp_path), "target.txt")
    with open(target, "w", encoding="utf-8") as stream:
        stream.write("must not be chmodded")
    try:
        os.link(target, path + ".lock")
    except (OSError, NotImplementedError, AttributeError):
        pytest.skip("this filesystem cannot create hard links")
    before = os.stat(target)
    with pytest.raises(ValueError, match="hard link"):
        with journal_lock(path):
            pass
    after = os.stat(target)
    assert (before.st_mode, before.st_size) == (after.st_mode, after.st_size)


def test_journal_refuses_a_hardlinked_journal_file(tmp_path):
    original = os.path.join(str(tmp_path), "a.jsonl")
    alias = os.path.join(str(tmp_path), "b.jsonl")
    journal = Journal(original)
    journal.append("seed", {"x": 1})
    try:
        os.link(original, alias)
    except (OSError, NotImplementedError, AttributeError):
        pytest.skip("this filesystem cannot create hard links")
    # A second instance on the alias would take a different path lock and fork
    # the chain, so both entry points fail closed until the extra link is gone.
    with pytest.raises(ValueError, match="hard links"):
        Journal(alias)
    with pytest.raises(ValueError, match="hard links"):
        journal.append("blocked", {"x": 9})
    os.unlink(alias)
    journal.append("next", {"x": 2})
    assert [record["kind"] for record in journal.replay()] == ["seed", "next"]


def test_journal_refuses_a_symlinked_journal_file(tmp_path):
    original = os.path.join(str(tmp_path), "a.jsonl")
    link = os.path.join(str(tmp_path), "link.jsonl")
    Journal(original).append("seed", {"x": 1})
    try:
        os.symlink(original, link)
    except (OSError, NotImplementedError):
        pytest.skip("this host cannot create symlinks")
    with pytest.raises(ValueError, match="symlink"):
        Journal(link)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFOs on this platform")
def test_journal_lock_rejects_a_fifo_sidecar(tmp_path):
    path = os.path.join(str(tmp_path), "j.jsonl")
    os.mkfifo(path + ".lock")
    with pytest.raises(ValueError, match="regular file"):
        with journal_lock(path):
            pass


def test_journal_lock_times_out_while_another_process_holds_it(tmp_path, monkeypatch):
    path = str(tmp_path / "j.jsonl")
    Journal(path)
    context = multiprocessing.get_context("spawn")
    ready, release = context.Event(), context.Event()
    holder = context.Process(target=_hold_journal_lock, args=(path, ready, release))
    try:
        holder.start()
        assert ready.wait(60)
        monkeypatch.setattr(journal_module, "_LOCK_TIMEOUT_SECONDS", 0.05)
        with pytest.raises(TimeoutError):
            with journal_lock(path):
                pass
    finally:
        release.set()
        holder.join(60)
        if holder.is_alive():
            holder.terminate()
            holder.join(10)
    assert holder.exitcode == 0
    # A timed-out acquisition must not wedge the lock: the same instance still
    # works once the other process lets go.
    restarted = Journal(path)
    restarted.append("after", {"x": 1})
    assert [record["kind"] for record in restarted.replay()] == ["after"]


# ---------------- mode identity ----------------
def test_live_mode_fails_closed_without_governance(tmp_path):
    v = SimVenue()
    with pytest.raises(PermissionError):
        ExecutionEngine(v, RiskGovernor(), Journal(str(tmp_path / "j.jsonl")), mode="LIVE",
                        governance_path=str(tmp_path / "missing.json"))


def test_shadow_records_without_venue_and_snapshot_states(tmp_path):
    e = ExecutionEngine(None, RiskGovernor(), Journal(str(tmp_path / "j.jsonl")), mode="SHADOW")
    e.state.marks[SYM] = 20000.0
    e.state.data_age_s[SYM] = 1.0
    assert e.submit(_buy(), NOW)["status"] == "SHADOW_RECORDED"
    snap = e.snapshot()
    assert snap["ui_state"] == "SHADOW" and snap["execution_authorized"] is False and snap["health"] == "GREEN"
