"""Focused tests for the strict L1/L2 quote-book contract."""
from datetime import datetime, timedelta, timezone
import math

import pytest

from icarus_engine.quote_book import (
    QUOTE_BOOK_SCHEMA,
    QuoteAction,
    QuoteBookBuilder,
    QuoteError,
    QuoteEvent,
    QuoteKind,
    QuoteSequenceError,
    QuoteSnapshotError,
    QuoteStaleError,
    QuoteSynchronizationError,
    QuoteValidationError,
    SequenceGap,
    Side,
)

T0 = datetime(2026, 12, 3, 14, 30, tzinfo=timezone.utc)


def event(
    *,
    side,
    level=0,
    price=100.0,
    size=1.0,
    sequence=2,
    kind="delta",
    action="set",
    venue="XNAS",
    symbol="TEST",
    source="fixture",
    source_event_id="evt-1",
    event_ts=T0,
    receipt_ts=None,
):
    return QuoteEvent(
        venue=venue,
        symbol=symbol,
        event_ts=event_ts,
        receipt_ts=receipt_ts or event_ts,
        sequence=sequence,
        side=side,
        level=level,
        price=price,
        size=size,
        kind=kind,
        action=action,
        source=source,
        source_event_id=source_event_id,
    )


def snapshot(builder, *, sequence=1, bid=100.0, ask=101.0, bid_size=5.0, ask_size=4.0,
             event_ts=T0, receipt_ts=None, extra_bids=(), extra_asks=()):
    receipt = receipt_ts or event_ts
    rows = [
        event(side="bid", level=0, price=bid, size=bid_size, sequence=sequence,
              kind="snapshot", event_ts=event_ts, receipt_ts=receipt,
              source_event_id="snap-bid"),
        event(side="ask", level=0, price=ask, size=ask_size, sequence=sequence,
              kind="snapshot", event_ts=event_ts, receipt_ts=receipt,
              source_event_id="snap-ask"),
    ]
    rows.extend(
        event(side="bid", level=level, price=price, size=size, sequence=sequence,
              kind="snapshot", event_ts=event_ts, receipt_ts=receipt,
              source_event_id=f"snap-bid-{level}")
        for level, price, size in extra_bids
    )
    rows.extend(
        event(side="ask", level=level, price=price, size=size, sequence=sequence,
              kind="snapshot", event_ts=event_ts, receipt_ts=receipt,
              source_event_id=f"snap-ask-{level}")
        for level, price, size in extra_asks
    )
    return builder.apply_snapshot(rows)


def test_event_is_immutable_and_carries_explicit_provenance():
    row = event(side="bid", source="databento-fixture", source_event_id="mbo-42",
                sequence=9)
    assert row.side is Side.BID
    assert row.kind is QuoteKind.DELTA
    assert row.provenance == {
        "venue": "XNAS",
        "symbol": "TEST",
        "source": "databento-fixture",
        "source_event_id": "mbo-42",
        "sequence": 9,
        "schema_version": "icarus.quote-event/1",
    }
    assert row.execution_authorized is False
    assert row.production_decision_authorized is False
    with pytest.raises(AttributeError):
        row.price = 200.0


def test_event_rejects_non_positive_price_size_and_bad_provenance():
    with pytest.raises(QuoteValidationError, match="price"):
        event(side="bid", price=0)
    with pytest.raises(QuoteValidationError, match="price"):
        event(side="bid", price=-1)
    with pytest.raises(QuoteValidationError, match="finite"):
        event(side="bid", price=math.nan)
    with pytest.raises(QuoteValidationError, match="size"):
        event(side="bid", size=0)
    with pytest.raises(QuoteValidationError, match="size"):
        event(side="bid", size=-2)
    with pytest.raises(QuoteValidationError, match="source"):
        event(side="bid", source="")
    with pytest.raises(QuoteValidationError, match="source_event_id"):
        event(side="bid", source_event_id=" ")
    with pytest.raises(QuoteValidationError, match="side"):
        event(side="buy")
    with pytest.raises(QuoteValidationError, match="sequence"):
        event(side="bid", sequence=0)
    with pytest.raises(QuoteValidationError, match="level"):
        event(side="bid", level=-1)


def test_delete_requires_zero_size_and_snapshot_cannot_delete():
    deleted = event(side="bid", action="delete", size=0)
    assert deleted.action is QuoteAction.DELETE
    with pytest.raises(QuoteValidationError, match="size must be 0"):
        event(side="bid", action="delete", size=1)
    with pytest.raises(QuoteValidationError, match="snapshot rows"):
        event(side="bid", kind="snapshot", action="delete", size=0)


def test_timestamp_contract_rejects_naive_and_event_after_receipt():
    with pytest.raises(QuoteValidationError, match="timezone-aware"):
        event(side="bid", event_ts=datetime(2026, 12, 3, 14, 30), receipt_ts=T0)
    with pytest.raises(QuoteValidationError, match="later than receipt"):
        event(side="bid", event_ts=T0, receipt_ts=T0 - timedelta(microseconds=1))


def test_snapshot_applies_top_of_book_and_l2_shape():
    book = QuoteBookBuilder()
    result = snapshot(
        book,
        extra_bids=((1, 99.5, 3.0),),
        extra_asks=((1, 101.5, 2.0),),
    )
    assert result == {
        "applied": True,
        "kind": "snapshot",
        "sequence": 1,
        "synchronized": True,
        "gap": None,
    }
    assert book.top_of_book("XNAS", "TEST") == {
        "bid": {"price": 100.0, "size": 5.0},
        "ask": {"price": 101.0, "size": 4.0},
        "synchronized": True,
    }
    assert book.depth("XNAS", "TEST", "bid") == [
        {"level": 0, "price": 100.0, "size": 5.0},
        {"level": 1, "price": 99.5, "size": 3.0},
    ]


def test_delta_updates_and_delete_are_transactional():
    book = QuoteBookBuilder()
    snapshot(book, extra_bids=((1, 99.0, 2.0),))
    result = book.apply(event(side="bid", price=100.5, size=7.0, sequence=2,
                              source_event_id="delta-2"))
    assert result["applied"] is True
    assert book.top_of_book("XNAS", "TEST")["bid"] == {"price": 100.5, "size": 7.0}

    book.apply(event(side="bid", level=1, action="delete", size=0, sequence=3,
                     source_event_id="delta-3"))
    assert book.depth("XNAS", "TEST", Side.BID) == [
        {"level": 0, "price": 100.5, "size": 7.0}
    ]
    with pytest.raises(QuoteValidationError, match="absent"):
        book.apply(event(side="bid", level=1, action="delete", size=0,
                         sequence=4, source_event_id="delta-4"))
    assert book.snapshot()["last_sequence"]["XNAS|TEST"] == 3


def test_inverted_snapshot_and_delta_ladders_are_rejected():
    book = QuoteBookBuilder()
    with pytest.raises(QuoteSnapshotError, match="bid levels must decrease"):
        snapshot(book, extra_bids=((1, 101.0, 1.0),))
    with pytest.raises(QuoteSnapshotError, match="ask levels must increase"):
        snapshot(book, extra_asks=((1, 100.5, 1.0),))
    assert book.snapshot()["books"] == {}

    snapshot(book, extra_bids=((1, 99.0, 1.0),))
    with pytest.raises(QuoteValidationError, match="bid levels must decrease"):
        book.apply(event(side="bid", level=1, price=100.5, sequence=2,
                         source_event_id="inverted-delta"))
    assert book.snapshot()["last_sequence"]["XNAS|TEST"] == 1


def test_crossed_and_locked_snapshots_and_deltas_are_rejected():
    book = QuoteBookBuilder()
    with pytest.raises(QuoteSnapshotError, match="crossed or locked"):
        snapshot(book, bid=101.0, ask=101.0)
    with pytest.raises(QuoteSnapshotError, match="crossed or locked"):
        snapshot(book, bid=102.0, ask=101.0)
    assert book.snapshot()["books"] == {}

    snapshot(book)
    with pytest.raises(QuoteError, match="crossed or locked"):
        book.apply(event(side="bid", price=101.0, sequence=2))
    assert book.top_of_book("XNAS", "TEST")["bid"] == {"price": 100.0, "size": 5.0}
    assert book.snapshot()["last_sequence"]["XNAS|TEST"] == 1


def test_delta_cannot_leave_an_invented_hole_in_the_ladder():
    book = QuoteBookBuilder()
    snapshot(book, extra_bids=((1, 99.0, 2.0), (2, 98.0, 1.0)))
    with pytest.raises(QuoteValidationError, match="non-contiguous"):
        book.apply(event(side="bid", level=4, price=97.0, sequence=2,
                         source_event_id="hole"))
    assert book.snapshot()["last_sequence"]["XNAS|TEST"] == 1
    with pytest.raises(QuoteValidationError, match="non-contiguous"):
        book.apply(event(side="bid", level=1, action="delete", size=0,
                         sequence=2, source_event_id="delete-middle"))
    assert book.depth("XNAS", "TEST", Side.BID)[1]["level"] == 1


def test_snapshot_requires_both_top_levels_and_contiguous_depth():
    book = QuoteBookBuilder()
    with pytest.raises(QuoteSnapshotError, match="bid level 0"):
        book.apply_snapshot([
            event(side="ask", kind="snapshot", sequence=1, price=101.0,
                  source_event_id="only-ask")
        ])
    with pytest.raises(QuoteSnapshotError, match="contiguous"):
        book.apply_snapshot([
            event(side="bid", level=0, price=100.0, kind="snapshot", sequence=1,
                  source_event_id="bid-0"),
            event(side="bid", level=2, price=98.0, kind="snapshot", sequence=1,
                  source_event_id="bid-2"),
            event(side="ask", level=0, price=101.0, kind="snapshot", sequence=1,
                  source_event_id="ask-0"),
        ])
    with pytest.raises(QuoteSnapshotError, match="duplicate"):
        book.apply_snapshot([
            event(side="bid", level=0, price=100.0, kind="snapshot", sequence=1,
                  source_event_id="bid-a"),
            event(side="bid", level=0, price=100.5, kind="snapshot", sequence=1,
                  source_event_id="bid-b"),
            event(side="ask", level=0, price=101.0, kind="snapshot", sequence=1,
                  source_event_id="ask-a"),
        ])
    with pytest.raises(QuoteSnapshotError, match="share one sequence"):
        book.apply_snapshot([
            event(side="bid", kind="snapshot", sequence=1, source_event_id="b1"),
            event(side="ask", kind="snapshot", sequence=2, price=101.0,
                  source_event_id="a2"),
        ])


def test_delta_before_snapshot_duplicate_and_out_of_order_are_rejected():
    book = QuoteBookBuilder()
    with pytest.raises(QuoteSynchronizationError, match="before a complete snapshot"):
        book.apply(event(side="bid", sequence=2))
    snapshot(book)
    book.apply(event(side="bid", price=100.5, sequence=2, source_event_id="d2"))
    with pytest.raises(QuoteSequenceError, match="duplicate"):
        book.apply(event(side="bid", price=100.6, sequence=2, source_event_id="d2b"))
    with pytest.raises(QuoteSequenceError, match="out-of-order"):
        book.apply(event(side="bid", price=100.6, sequence=1, source_event_id="d1"))
    assert book.top_of_book("XNAS", "TEST")["bid"]["price"] == 100.5


def test_sequence_gap_is_reported_not_filled_and_snapshot_resynchronizes():
    book = QuoteBookBuilder()
    snapshot(book)
    result = book.apply(event(side="ask", price=102.0, sequence=4,
                              source_event_id="gap-delta"))
    assert result["applied"] is False
    assert result["synchronized"] is False
    assert result["gap"] == {
        "venue": "XNAS",
        "symbol": "TEST",
        "expected": 2,
        "actual": 4,
        "missing": 2,
        "resolved_by_snapshot": False,
    }
    assert isinstance(book.snapshot()["gaps"][0], dict)
    assert book.top_of_book("XNAS", "TEST")["ask"]["price"] == 101.0
    assert book.snapshot()["synchronized"]["XNAS|TEST"] is False

    resync = snapshot(book, sequence=5, bid=100.2, ask=100.8,
                      event_ts=T0 + timedelta(seconds=2))
    assert resync["gap"]["resolved_by_snapshot"] is True
    assert book.snapshot()["synchronized"]["XNAS|TEST"] is True
    assert book.snapshot()["gaps"][-1]["actual"] == 5


def test_stale_event_and_receipt_timestamps_are_rejected():
    book = QuoteBookBuilder()
    snapshot(book, event_ts=T0, receipt_ts=T0 + timedelta(seconds=2))
    with pytest.raises(QuoteStaleError, match="event_ts"):
        book.apply(event(side="bid", sequence=2, event_ts=T0 - timedelta(seconds=1),
                         receipt_ts=T0 + timedelta(seconds=2)))
    with pytest.raises(QuoteStaleError, match="receipt_ts"):
        book.apply(event(side="bid", sequence=2, event_ts=T0 + timedelta(seconds=1),
                         receipt_ts=T0 + timedelta(seconds=1)))
    assert book.snapshot()["last_sequence"]["XNAS|TEST"] == 1


def test_builder_is_bounded_and_snapshot_method_is_explicit():
    book = QuoteBookBuilder(max_levels=2, max_streams=1)
    with pytest.raises(QuoteValidationError, match="outside max_levels"):
        book.apply(event(side="bid", level=2, sequence=1))
    with pytest.raises(QuoteValidationError, match="outside max_levels"):
        snapshot(QuoteBookBuilder(max_levels=2), extra_bids=((2, 98.0, 1.0),))
    snapshot(book)
    with pytest.raises(QuoteValidationError, match="max_streams"):
        book.apply(event(side="bid", symbol="OTHER", sequence=1))
    with pytest.raises(QuoteSnapshotError, match="use apply_snapshot"):
        book.apply(event(side="bid", kind="snapshot", sequence=2))


def test_contract_explicitly_exposes_no_trade_footprint_inference():
    book = QuoteBookBuilder()
    snapshot(book)
    state = book.snapshot()
    contract = state["contract"]
    assert state["schema"] == QUOTE_BOOK_SCHEMA
    assert contract["trade_footprint"] is False
    assert contract["aggressor_inference"] is False
    assert contract["queue_position_inference"] is False
    assert contract["order_flow_imbalance"] is False
    assert contract["execution_authorized"] is False
    assert state["execution_authorized"] is False
    assert state["production_decision_authorized"] is False
    assert not hasattr(book, "aggressor")
    assert not hasattr(book, "imbalance")
    assert "aggressor" not in state
    assert "imbalance" not in state


def test_sequence_gap_typed_record_is_explicit():
    gap = SequenceGap("XNAS", "TEST", 2, 5)
    assert gap.as_dict() == {
        "venue": "XNAS",
        "symbol": "TEST",
        "expected": 2,
        "actual": 5,
        "missing": 3,
        "resolved_by_snapshot": False,
    }
