"""Strict L1/L2 quote-event contract and bounded quote-book builder.

This module is research/simulation infrastructure only. It ingests explicit
quote events; it does not call a venue, authorize execution, infer an aggressor,
infer queue position, or derive order-flow imbalance from trade-only data.
Every event carries its own provenance so downstream users can distinguish an
exchange snapshot/delta from a locally fabricated or trade-derived value.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import math
from typing import Iterable, Optional

QUOTE_EVENT_SCHEMA = "icarus.quote-event/1"
QUOTE_BOOK_SCHEMA = "icarus.quote-book/1"


class QuoteError(ValueError):
    """Base class for malformed or unusable quote data."""


class QuoteValidationError(QuoteError):
    """An event field is missing, malformed, or outside the contract."""


class QuoteSequenceError(QuoteError):
    """A sequence is duplicated or older than the accepted stream."""


class QuoteStaleError(QuoteError):
    """An event is older than the last accepted event or receipt."""


class QuoteSynchronizationError(QuoteError):
    """A delta arrived before a complete snapshot established the book."""


class QuoteSnapshotError(QuoteError):
    """A snapshot is incomplete, inconsistent, or supplied through the wrong API."""


class Side(str, Enum):
    BID = "bid"
    ASK = "ask"


class QuoteKind(str, Enum):
    SNAPSHOT = "snapshot"
    DELTA = "delta"


class QuoteAction(str, Enum):
    SET = "set"
    DELETE = "delete"


def _nonempty(value, name: str) -> str:
    if type(value) is not str or not value.strip():
        raise QuoteValidationError(f"{name} must be a non-empty string")
    return value


def _finite(value, name: str) -> float:
    if isinstance(value, bool) or type(value) not in (int, float):
        raise QuoteValidationError(f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise QuoteValidationError(f"{name} must be a finite number")
    return number


def _positive_int(value, name: str, *, minimum: int = 1) -> int:
    if type(value) is not int or value < minimum:
        raise QuoteValidationError(f"{name} must be an integer >= {minimum}")
    return value


def _aware(value, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise QuoteValidationError(f"{name} must be a timezone-aware datetime")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class QuoteEvent:
    """One immutable quote snapshot/delta row.

    ``source`` and ``source_event_id`` are required provenance. ``sequence`` is
    the upstream sequence for the (venue, symbol) stream; equal timestamps are
    allowed, but sequence must be strictly increasing once a stream is accepted.
    A ``set`` row carries a strictly positive size; a ``delete`` row carries a
    positive price and size ``0``. Snapshots may only use ``set`` rows.
    """

    venue: str
    symbol: str
    event_ts: datetime
    receipt_ts: datetime
    sequence: int
    side: Side
    level: int
    price: float
    size: float
    source: str
    source_event_id: str
    kind: QuoteKind = QuoteKind.DELTA
    action: QuoteAction = QuoteAction.SET
    schema_version: str = QUOTE_EVENT_SCHEMA

    def __post_init__(self) -> None:
        object.__setattr__(self, "venue", _nonempty(self.venue, "venue"))
        object.__setattr__(self, "symbol", _nonempty(self.symbol, "symbol"))
        object.__setattr__(self, "source", _nonempty(self.source, "source"))
        object.__setattr__(
            self, "source_event_id", _nonempty(self.source_event_id, "source_event_id")
        )
        if self.schema_version != QUOTE_EVENT_SCHEMA:
            raise QuoteValidationError(
                f"schema_version must be {QUOTE_EVENT_SCHEMA!r}"
            )
        object.__setattr__(self, "sequence", _positive_int(self.sequence, "sequence"))
        object.__setattr__(self, "level", _positive_int(self.level, "level", minimum=0))
        object.__setattr__(self, "price", _finite(self.price, "price"))
        object.__setattr__(self, "size", _finite(self.size, "size"))
        if self.price <= 0:
            raise QuoteValidationError("price must be > 0")
        try:
            side = self.side if isinstance(self.side, Side) else Side(self.side)
        except (TypeError, ValueError):
            raise QuoteValidationError("side must be 'bid' or 'ask'") from None
        object.__setattr__(self, "side", side)
        try:
            kind = self.kind if isinstance(self.kind, QuoteKind) else QuoteKind(self.kind)
        except (TypeError, ValueError):
            raise QuoteValidationError("kind must be 'snapshot' or 'delta'") from None
        object.__setattr__(self, "kind", kind)
        try:
            action = (
                self.action if isinstance(self.action, QuoteAction) else QuoteAction(self.action)
            )
        except (TypeError, ValueError):
            raise QuoteValidationError("action must be 'set' or 'delete'") from None
        object.__setattr__(self, "action", action)
        if kind is QuoteKind.SNAPSHOT and action is not QuoteAction.SET:
            raise QuoteValidationError("snapshot rows must use action='set'")
        if action is QuoteAction.SET and self.size <= 0:
            raise QuoteValidationError("size must be > 0 for a set row")
        if action is QuoteAction.DELETE and self.size != 0:
            raise QuoteValidationError("size must be 0 for a delete row")
        event_ts = _aware(self.event_ts, "event_ts")
        receipt_ts = _aware(self.receipt_ts, "receipt_ts")
        if event_ts > receipt_ts:
            raise QuoteValidationError("event_ts cannot be later than receipt_ts")
        object.__setattr__(self, "event_ts", event_ts)
        object.__setattr__(self, "receipt_ts", receipt_ts)

    @property
    def is_snapshot(self) -> bool:
        return self.kind is QuoteKind.SNAPSHOT

    @property
    def provenance(self) -> dict:
        """Explicit upstream identity; never a trade-footprint inference."""
        return {
            "venue": self.venue,
            "symbol": self.symbol,
            "source": self.source,
            "source_event_id": self.source_event_id,
            "sequence": self.sequence,
            "schema_version": self.schema_version,
        }

    @property
    def execution_authorized(self) -> bool:
        return False

    @property
    def production_decision_authorized(self) -> bool:
        return False


@dataclass(frozen=True)
class SequenceGap:
    """A missing upstream sequence range that was not filled locally."""

    venue: str
    symbol: str
    expected: int
    actual: int
    resolved_by_snapshot: bool = False

    def as_dict(self) -> dict:
        return {
            "venue": self.venue,
            "symbol": self.symbol,
            "expected": self.expected,
            "actual": self.actual,
            "missing": self.actual - self.expected,
            "resolved_by_snapshot": self.resolved_by_snapshot,
        }


class QuoteBookBuilder:
    """Bounded L1/L2 book built only from explicit snapshot and delta events.

    Depth per side and the number of tracked streams are bounded. A delta with
    a sequence gap is reported and *not* applied; the book is marked
    unsynchronized until an explicit snapshot resynchronizes it. Missing levels
    are never invented and a crossed book is rejected transactionally.
    """

    CONTRACT = {
        "schema": QUOTE_BOOK_SCHEMA,
        "source": "explicit_quote_events",
        "trade_footprint": False,
        "aggressor_inference": False,
        "queue_position_inference": False,
        "order_flow_imbalance": False,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }

    def __init__(self, *, max_levels: int = 10, max_streams: int = 256):
        self.max_levels = _positive_int(max_levels, "max_levels")
        self.max_streams = _positive_int(max_streams, "max_streams")
        if self.max_levels > 100:
            raise QuoteValidationError("max_levels must be <= 100")
        if self.max_streams > 10_000:
            raise QuoteValidationError("max_streams must be <= 10000")
        self._books: dict[tuple[str, str], dict[Side, dict[int, tuple[float, float]]]] = {}
        self._last_sequence: dict[tuple[str, str], int] = {}
        self._last_event_ts: dict[tuple[str, str], datetime] = {}
        self._last_receipt_ts: dict[tuple[str, str], datetime] = {}
        self._gaps: list[SequenceGap] = []
        self._synchronized: set[tuple[str, str]] = set()

    # ---------- validation ----------
    @staticmethod
    def _stream(event: QuoteEvent) -> tuple[str, str]:
        return event.venue, event.symbol

    def _check_limits(self, event: QuoteEvent) -> None:
        if event.level >= self.max_levels:
            raise QuoteValidationError(
                f"level {event.level} is outside max_levels={self.max_levels}"
            )
        stream = self._stream(event)
        if stream not in self._books and len(self._books) >= self.max_streams:
            raise QuoteValidationError(f"max_streams={self.max_streams} exceeded")

    def _check_timestamps(self, event: QuoteEvent) -> None:
        stream = self._stream(event)
        last_event = self._last_event_ts.get(stream)
        last_receipt = self._last_receipt_ts.get(stream)
        if last_event is not None and event.event_ts < last_event:
            raise QuoteStaleError("event_ts is older than the last accepted event")
        if last_receipt is not None and event.receipt_ts < last_receipt:
            raise QuoteStaleError("receipt_ts is older than the last accepted receipt")

    def _check_sequence(self, event: QuoteEvent) -> Optional[SequenceGap]:
        stream = self._stream(event)
        last = self._last_sequence.get(stream)
        if last is not None and event.sequence <= last:
            if event.sequence == last:
                raise QuoteSequenceError("duplicate sequence")
            raise QuoteSequenceError("out-of-order sequence")
        if last is not None and event.sequence > last + 1:
            return SequenceGap(
                venue=event.venue,
                symbol=event.symbol,
                expected=last + 1,
                actual=event.sequence,
            )
        if event.kind is QuoteKind.DELTA and last is None:
            raise QuoteSynchronizationError(
                "delta arrived before a complete snapshot; resynchronize first"
            )
        return None

    @staticmethod
    def _check_ladder(levels: dict, error_type) -> None:
        """Require bids to decrease and asks to increase with depth."""
        for side, direction in ((Side.BID, -1), (Side.ASK, 1)):
            priced = [levels[side][level][0] for level in sorted(levels[side])]
            for left, right in zip(priced, priced[1:]):
                if direction < 0 and right >= left:
                    raise error_type("bid levels must decrease with depth")
                if direction > 0 and right <= left:
                    raise error_type("ask levels must increase with depth")

    # ---------- snapshot ----------
    def apply_snapshot(self, events: Iterable[QuoteEvent]) -> dict:
        """Atomically install a complete snapshot (both top levels required)."""
        rows = list(events)
        if not rows:
            raise QuoteSnapshotError("snapshot must contain at least one row")
        if any(not isinstance(row, QuoteEvent) for row in rows):
            raise QuoteSnapshotError("snapshot rows must be QuoteEvent instances")
        if any(row.kind is not QuoteKind.SNAPSHOT for row in rows):
            raise QuoteSnapshotError("snapshot rows must have kind='snapshot'")
        stream = self._stream(rows[0])
        if any(self._stream(row) != stream for row in rows):
            raise QuoteSnapshotError("snapshot rows must share one venue and symbol")
        if len({row.sequence for row in rows}) != 1:
            raise QuoteSnapshotError("snapshot rows must share one sequence")
        if len({(row.event_ts, row.receipt_ts) for row in rows}) != 1:
            raise QuoteSnapshotError("snapshot rows must share event/receipt timestamps")
        first = rows[0]
        for row in rows:
            self._check_limits(row)
        self._check_timestamps(first)
        gap = self._check_sequence(first)

        levels: dict[Side, dict[int, tuple[float, float]]] = {
            Side.BID: {},
            Side.ASK: {},
        }
        for row in rows:
            side_levels = levels[row.side]
            if row.level in side_levels:
                raise QuoteSnapshotError(
                    f"duplicate {row.side.value} level {row.level} in snapshot"
                )
            side_levels[row.level] = (row.price, row.size)
        for side in (Side.BID, Side.ASK):
            side_levels = levels[side]
            if 0 not in side_levels:
                raise QuoteSnapshotError(f"snapshot requires a {side.value} level 0")
            if sorted(side_levels) != list(range(len(side_levels))):
                raise QuoteSnapshotError(
                    f"{side.value} snapshot levels must be contiguous from 0"
                )
        self._check_ladder(levels, QuoteSnapshotError)
        if levels[Side.BID][0][0] >= levels[Side.ASK][0][0]:
            raise QuoteSnapshotError("snapshot would create a crossed or locked book")

        self._books[stream] = levels
        self._last_sequence[stream] = first.sequence
        self._last_event_ts[stream] = first.event_ts
        self._last_receipt_ts[stream] = first.receipt_ts
        self._synchronized.add(stream)
        if gap is not None:
            # A snapshot explicitly resynchronizes the stream; record the gap
            # rather than pretending the missing deltas were received.
            gap = SequenceGap(
                gap.venue, gap.symbol, gap.expected, gap.actual,
                resolved_by_snapshot=True,
            )
            self._gaps.append(gap)
        return {
            "applied": True,
            "kind": "snapshot",
            "sequence": first.sequence,
            "synchronized": True,
            "gap": gap.as_dict() if gap else None,
        }

    # ---------- deltas ----------
    def apply(self, event: QuoteEvent) -> dict:
        """Apply one delta; snapshots must use ``apply_snapshot``."""
        if not isinstance(event, QuoteEvent):
            raise QuoteValidationError("event must be a QuoteEvent")
        if event.kind is QuoteKind.SNAPSHOT:
            raise QuoteSnapshotError("use apply_snapshot for snapshot rows")
        self._check_limits(event)
        self._check_timestamps(event)
        gap = self._check_sequence(event)
        if gap is not None:
            self._gaps.append(gap)
            self._synchronized.discard(self._stream(event))
            return {
                "applied": False,
                "kind": "delta",
                "sequence": event.sequence,
                "synchronized": False,
                "gap": gap.as_dict(),
            }

        stream = self._stream(event)
        if stream not in self._synchronized:
            raise QuoteSynchronizationError("stream is not synchronized")
        # Copy before mutation so a crossed-book rejection is transactional.
        next_book = {
            side: dict(levels) for side, levels in self._books[stream].items()
        }
        levels = next_book[event.side]
        if event.action is QuoteAction.SET:
            levels[event.level] = (event.price, event.size)
        else:
            if event.level not in levels:
                raise QuoteValidationError(
                    f"cannot delete absent {event.side.value} level {event.level}"
                )
            del levels[event.level]

        # A level set must not leave an invented hole in the ladder. Deletes
        # that would make the remaining levels non-contiguous are rejected
        # transactionally; a later snapshot can establish a new ladder.
        for side_levels in next_book.values():
            levels_present = sorted(side_levels)
            if levels_present != list(range(len(levels_present))):
                raise QuoteValidationError(
                    "delta would create non-contiguous levels; resynchronize with a snapshot"
                )

        self._check_ladder(next_book, QuoteValidationError)
        bid = next_book[Side.BID].get(0)
        ask = next_book[Side.ASK].get(0)
        if bid is not None and ask is not None and bid[0] >= ask[0]:
            raise QuoteError("delta would create a crossed or locked book")

        self._books[stream] = next_book
        self._last_sequence[stream] = event.sequence
        self._last_event_ts[stream] = event.event_ts
        self._last_receipt_ts[stream] = event.receipt_ts
        return {
            "applied": True,
            "kind": "delta",
            "sequence": event.sequence,
            "synchronized": True,
            "gap": None,
        }

    # ---------- inspection ----------
    def top_of_book(self, venue: str, symbol: str) -> Optional[dict]:
        stream = (venue, symbol)
        levels = self._books.get(stream)
        if levels is None:
            return None
        bid = levels[Side.BID].get(0)
        ask = levels[Side.ASK].get(0)
        return {
            "bid": {"price": bid[0], "size": bid[1]} if bid else None,
            "ask": {"price": ask[0], "size": ask[1]} if ask else None,
            "synchronized": stream in self._synchronized,
        }

    def depth(self, venue: str, symbol: str, side: Side) -> list[dict]:
        stream = (venue, symbol)
        levels = self._books.get(stream)
        if levels is None:
            return []
        target = side if isinstance(side, Side) else Side(side)
        return [
            {"level": level, "price": price, "size": size}
            for level, (price, size) in sorted(levels[target].items())
        ]

    def snapshot(self) -> dict:
        books = {}
        for (venue, symbol), levels in sorted(self._books.items()):
            books[f"{venue}|{symbol}"] = {
                side.value: [
                    {"level": level, "price": price, "size": size}
                    for level, (price, size) in sorted(side_levels.items())
                ]
                for side, side_levels in levels.items()
            }
        return {
            "schema": QUOTE_BOOK_SCHEMA,
            "contract": dict(self.CONTRACT),
            "books": books,
            "last_sequence": {
                f"{venue}|{symbol}": sequence
                for (venue, symbol), sequence in sorted(self._last_sequence.items())
            },
            "synchronized": {
                f"{venue}|{symbol}": stream in self._synchronized
                for stream in sorted(self._books)
            },
            "gaps": [gap.as_dict() for gap in self._gaps],
            "max_levels": self.max_levels,
            "max_streams": self.max_streams,
            "execution_authorized": False,
            "production_decision_authorized": False,
        }
