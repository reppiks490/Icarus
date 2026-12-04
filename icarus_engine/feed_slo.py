"""Deterministic feed freshness/gap/latency SLOs over recorded receipts.

This module evaluates evidence that was already recorded. It never contacts a
provider, never fills a missing observation, and never proves that a feed is
currently live. A passing result means the supplied receipt window satisfied the
configured thresholds; it is not execution or production authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Iterable, Optional

FEED_SLO_SCHEMA = "icarus.feed-slo/1"


class FeedSLOError(ValueError):
    """A receipt or configuration violates the recorded-feed contract."""


def _nonempty(value, name: str) -> str:
    if type(value) is not str or not value.strip():
        raise FeedSLOError(f"{name} must be a non-empty string")
    return value


def _finite(value, name: str, *, minimum: Optional[float] = None) -> float:
    if isinstance(value, bool) or type(value) not in (int, float):
        raise FeedSLOError(f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise FeedSLOError(f"{name} must be a finite number")
    if minimum is not None and number < minimum:
        raise FeedSLOError(f"{name} must be >= {minimum}")
    return number


def _positive_int(value, name: str, *, minimum: int = 1) -> int:
    if type(value) is not int or value < minimum:
        raise FeedSLOError(f"{name} must be an integer >= {minimum}")
    return value


def _aware(value, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise FeedSLOError(f"{name} must be a timezone-aware datetime")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class FeedReceipt:
    """One recorded receipt/batch from a named stream.

    ``sequence`` is the upstream stream sequence and must be strictly increasing
    in the supplied evaluation window. ``received_events`` is the number of
    observations actually delivered by this receipt. ``gap_events`` is an
    explicitly reported missing count and must be *additional* to any missing
    sequence numbers already implied by the sequence discontinuity; it must not
    repeat the same missing range. Sequence discontinuities are counted
    separately and never turned into synthetic observations.
    """

    stream: str
    sequence: int
    event_ts: datetime
    receipt_ts: datetime
    source: str
    received_events: int = 1
    gap_events: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "stream", _nonempty(self.stream, "stream"))
        object.__setattr__(self, "source", _nonempty(self.source, "source"))
        object.__setattr__(self, "sequence", _positive_int(self.sequence, "sequence"))
        object.__setattr__(
            self, "received_events", _positive_int(self.received_events, "received_events")
        )
        object.__setattr__(
            self,
            "gap_events",
            _positive_int(self.gap_events, "gap_events", minimum=0),
        )
        event_ts = _aware(self.event_ts, "event_ts")
        receipt_ts = _aware(self.receipt_ts, "receipt_ts")
        if event_ts > receipt_ts:
            raise FeedSLOError("event_ts cannot be later than receipt_ts")
        object.__setattr__(self, "event_ts", event_ts)
        object.__setattr__(self, "receipt_ts", receipt_ts)


@dataclass(frozen=True)
class FeedSLOConfig:
    """Thresholds for one recorded-window evaluation.

    ``max_samples`` is a hard bound rather than a silent truncation. A caller
    with a larger window must narrow it explicitly so a partial denominator can
    never masquerade as a complete SLO sample.
    """

    max_staleness_s: float = 5.0
    max_gap_rate: float = 0.01
    min_completeness: float = 0.99
    max_latency_p95_s: float = 2.0
    max_latency_p99_s: Optional[float] = None
    max_samples: int = 10_000
    # A stream whose first observed sequence is not 1 has no proven baseline:
    # earlier data may be missing, or the stream may legitimately start later.
    # Do not call that healthy unless the caller explicitly accepts the risk.
    allow_unknown_initial_sequence: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "max_staleness_s",
            _finite(self.max_staleness_s, "max_staleness_s", minimum=0.0),
        )
        object.__setattr__(
            self, "max_gap_rate", _finite(self.max_gap_rate, "max_gap_rate", minimum=0.0)
        )
        object.__setattr__(
            self,
            "min_completeness",
            _finite(self.min_completeness, "min_completeness", minimum=0.0),
        )
        object.__setattr__(
            self,
            "max_latency_p95_s",
            _finite(self.max_latency_p95_s, "max_latency_p95_s", minimum=0.0),
        )
        if self.max_gap_rate > 1.0:
            raise FeedSLOError("max_gap_rate must be between 0 and 1")
        if self.min_completeness > 1.0:
            raise FeedSLOError("min_completeness must be between 0 and 1")
        if self.max_latency_p99_s is not None:
            object.__setattr__(
                self,
                "max_latency_p99_s",
                _finite(self.max_latency_p99_s, "max_latency_p99_s", minimum=0.0),
            )
        object.__setattr__(
            self, "max_samples", _positive_int(self.max_samples, "max_samples")
        )
        if type(self.allow_unknown_initial_sequence) is not bool:
            raise FeedSLOError("allow_unknown_initial_sequence must be a boolean")


def _percentile(values: list[float], fraction: float) -> float:
    """Nearest-rank percentile, deterministic for tied values and small samples."""
    ordered = sorted(values)
    rank = math.ceil(fraction * len(ordered)) - 1
    return ordered[max(0, min(rank, len(ordered) - 1))]


def _check(checks: dict, name: str, value: float, threshold: float, *, at_least: bool) -> None:
    passes = value >= threshold if at_least else value <= threshold
    checks[name] = dict(
        value=value,
        threshold=threshold,
        comparison=">=" if at_least else "<=",
        passes=passes,
    )


def evaluate_feed_slo(
    receipts: Iterable[FeedReceipt],
    *,
    config: Optional[FeedSLOConfig] = None,
    now: Optional[datetime] = None,
    stream: Optional[str] = None,
) -> dict:
    """Project freshness, gap, completeness and latency SLOs from receipts.

    The input window is bounded by ``config.max_samples``. Duplicate or
    out-of-order sequences, future receipts, and mixed stream identities when a
    single ``stream`` is requested are rejected rather than repaired. Sequence
    discontinuities are counted as missing sequence numbers; no rows are
    invented and the book/data is not modified.
    """
    cfg = config or FeedSLOConfig()
    evaluated_at = _aware(now, "now") if now is not None else datetime.now(timezone.utc)
    if stream is not None:
        selected_stream = _nonempty(stream, "stream")
    else:
        selected_stream = None

    try:
        rows = list(receipts)
    except TypeError:
        raise FeedSLOError("receipts must be an iterable of FeedReceipt instances") from None
    if not rows:
        raise FeedSLOError("receipts must not be empty")
    if len(rows) > cfg.max_samples:
        raise FeedSLOError(
            f"receipts exceed max_samples={cfg.max_samples}; narrow the evaluation window"
        )
    if any(not isinstance(row, FeedReceipt) for row in rows):
        raise FeedSLOError("receipts must contain only FeedReceipt instances")
    if selected_stream is not None and any(row.stream != selected_stream for row in rows):
        raise FeedSLOError("receipt stream identities do not match the requested stream")

    grouped: dict[str, list[FeedReceipt]] = {}
    for row in rows:
        grouped.setdefault(row.stream, []).append(row)

    stream_results = {}
    for name, stream_rows in grouped.items():
        previous_sequence = None
        initial_sequence = stream_rows[0].sequence
        sequence_gap_events = 0
        sequence_discontinuities = 0
        reported_gap_events = 0
        received_events = 0
        latencies = []
        for row in stream_rows:
            if row.receipt_ts > evaluated_at:
                raise FeedSLOError(
                    f"receipt_ts for {name!r} cannot be later than the evaluation time"
                )
            if previous_sequence is not None:
                if row.sequence == previous_sequence:
                    raise FeedSLOError(f"duplicate sequence {row.sequence} for {name!r}")
                if row.sequence < previous_sequence:
                    raise FeedSLOError(
                        f"out-of-order sequence {row.sequence} after {previous_sequence} for {name!r}"
                    )
                missing = row.sequence - previous_sequence - 1
                if missing:
                    sequence_gap_events += missing
                    sequence_discontinuities += 1
            previous_sequence = row.sequence
            reported_gap_events += row.gap_events
            received_events += row.received_events
            latencies.append((row.receipt_ts - row.event_ts).total_seconds())

        gap_events = sequence_gap_events + reported_gap_events
        expected_events = received_events + gap_events
        completeness = received_events / expected_events
        gap_rate = gap_events / expected_events
        latest = max(stream_rows, key=lambda row: row.receipt_ts)
        staleness_s = max(0.0, (evaluated_at - latest.receipt_ts).total_seconds())
        p50 = _percentile(latencies, 0.50)
        p95 = _percentile(latencies, 0.95)
        p99 = _percentile(latencies, 0.99)

        checks = {}
        _check(checks, "staleness", staleness_s, cfg.max_staleness_s, at_least=False)
        _check(checks, "gap_rate", gap_rate, cfg.max_gap_rate, at_least=False)
        _check(checks, "completeness", completeness, cfg.min_completeness, at_least=True)
        _check(checks, "latency_p95", p95, cfg.max_latency_p95_s, at_least=False)
        if cfg.max_latency_p99_s is not None:
            _check(checks, "latency_p99", p99, cfg.max_latency_p99_s, at_least=False)
        if initial_sequence > 1:
            checks["initial_sequence_baseline"] = dict(
                value=initial_sequence,
                expected=1,
                comparison="==",
                passes=cfg.allow_unknown_initial_sequence,
                policy="unknown_baseline_accepted" if cfg.allow_unknown_initial_sequence
                else "unknown_baseline_unproven",
            )
        stream_results[name] = {
            "stream": name,
            "receipts": len(stream_rows),
            "received_events": received_events,
            "reported_gap_events": reported_gap_events,
            "sequence_gap_events": sequence_gap_events,
            "sequence_discontinuities": sequence_discontinuities,
            "gap_events": gap_events,
            "gap_accounting": {
                "basis": "reported_gap_events_are_additional",
                "denominator_basis": "conservative_union_upper_bound",
                "reported_gap_overlap_possible": bool(
                    reported_gap_events and sequence_gap_events
                ),
                "initial_sequence": initial_sequence,
                "initial_sequence_gap_unknown": initial_sequence > 1,
            },
            "expected_events": expected_events,
            "completeness": completeness,
            "gap_rate": gap_rate,
            "staleness_s": staleness_s,
            "latest_event_ts": latest.event_ts.isoformat().replace("+00:00", "Z"),
            "latest_receipt_ts": latest.receipt_ts.isoformat().replace("+00:00", "Z"),
            "latency_s": {"p50": p50, "p95": p95, "p99": p99},
            "checks": checks,
            "passes": all(check["passes"] for check in checks.values()),
        }

    overall = all(result["passes"] for result in stream_results.values())
    return {
        "schema": FEED_SLO_SCHEMA,
        "evaluated_at": evaluated_at.isoformat().replace("+00:00", "Z"),
        "stream_filter": selected_stream,
        "samples_seen": len(rows),
        "samples_used": len(rows),
        "max_samples": cfg.max_samples,
        "streams": stream_results,
        "overall_passes": overall,
        "contract": {
            "source": "recorded_feed_receipts",
            "liveness_proof": False,
            "missing_data_inferred": False,
            "execution_authorized": False,
            "production_decision_authorized": False,
        },
        "execution_authorized": False,
        "production_decision_authorized": False,
    }
