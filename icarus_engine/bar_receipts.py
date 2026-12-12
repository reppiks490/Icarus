"""Validated provenance receipts for historical OHLCV batches entering Pulse."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .pine.timeframe import Bar


@dataclass(frozen=True)
class BarBatchReceipt:
    schema_version: str
    receipt_id: str
    instrument_id: str
    provider: str
    expected_provider_symbol: str
    observed_provider_symbol: str | None
    provider_symbol_match_status: str
    provider_mapping_status: str
    identity_status: str
    entitlement_status: str
    interval_seconds: int
    requested_start_ts: int
    requested_end_ts: int
    received_start_ts: int | None
    received_end_ts: int | None
    row_count: int
    expected_bar_count: int | None
    dropped_count: int
    duplicate_count: int
    interval_gap_count: int
    gap_validation_status: str
    timestamp_alignment_status: str
    timestamp_normalization: str
    session_validation_status: str
    bar_close_status: str
    checksum_sha256: str
    fetched_at_ns: int
    received_at_ns: int
    historical_bars_qualified: bool
    execution_authorized: bool = False
    calendar_timezone: str | None = None
    corporate_action_policy: str = "UNKNOWN"
    corporate_action_witness: Mapping[str, Any] | None = None
    corporate_action_witness_sha256: str | None = None
    # Calendar name, session mode and trading-session ID supplied by the source.
    session_scope: tuple[str, str, str] | None = None

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        if self.session_scope is None:
            del result["session_scope"]
        return result


def make_bar_batch_receipt(
    *, instrument_id: str, provider: str, expected_provider_symbol: str,
    observed_provider_symbol: str | None, interval_seconds: int,
    requested_start_ts: int, requested_end_ts: int, bars: Iterable[Bar],
    fetched_at_ns: int, received_at_ns: int, entitlement_status: str = "UNKNOWN",
    session_validation_status: str = "UNKNOWN", provider_mapping_status: str = "VERIFIED",
    alignment_validator: Callable[[int], bool] | None = None,
    expected_bar_timestamps: Iterable[int] | None = None,
    calendar_timezone: str | None = None,
    bar_close_status: str = "UNKNOWN",
    timestamp_normalization: str = "NONE",
    corporate_action_policy: str = "UNKNOWN",
    corporate_action_witness: Mapping[str, Any] | None = None,
    session_scope: tuple[str, str, str] | None = None,
) -> tuple[list[Bar], BarBatchReceipt]:
    """Validate exact response identity and OHLCV before returning bars to runtime.

    Missing provider identity or entitlement does not turn into a positive claim;
    it is recorded as unverified and keeps the receipt unqualified.
    A qualifying receipt also needs the complete expected bar-start schedule,
    generated from the instrument's authoritative exchange calendar for the
    requested session window; a pairwise gap callback cannot prove edge coverage.
    When that calendar has a DST-shortened interval, calendar_timezone must be
    the same authoritative calendar's timezone, not an ad hoc caller selection.
    """
    if not instrument_id or not provider or not expected_provider_symbol:
        raise ValueError("bar receipt requires instrument, provider, and expected symbol")
    if session_scope is not None and (
        type(session_scope) is not tuple or len(session_scope) != 3
        or not all(isinstance(part, str) and part.strip() for part in session_scope)
    ):
        raise ValueError("invalid bar receipt session scope")
    if type(interval_seconds) is not int or interval_seconds <= 0:
        raise ValueError("bar receipt interval must be a positive integer")
    if provider_mapping_status not in ("VERIFIED", "UNVERIFIED", "UNKNOWN"):
        raise ValueError("invalid provider mapping status")
    if entitlement_status not in ("UNKNOWN", "VERIFIED", "FAILED"):
        raise ValueError("invalid entitlement status")
    if session_validation_status not in ("UNKNOWN", "VERIFIED", "FAILED"):
        raise ValueError("invalid session validation status")
    if bar_close_status not in ("UNKNOWN", "VERIFIED", "FAILED"):
        raise ValueError("invalid bar close status")
    if corporate_action_policy not in ("UNKNOWN", "SPLIT_ADJUSTED", "RAW_WITH_ACTIONS"):
        raise ValueError("invalid corporate action policy")
    if corporate_action_witness is not None and not isinstance(corporate_action_witness, Mapping):
        raise ValueError("corporate_action_witness must be a mapping")
    if timestamp_normalization not in ("NONE", "YAHOO_SESSION_CLOSE_TO_SESSION_OPEN"):
        raise ValueError("invalid bar timestamp normalization")
    for name, value in (("requested_start_ts", requested_start_ts), ("requested_end_ts", requested_end_ts),
                        ("fetched_at_ns", fetched_at_ns), ("received_at_ns", received_at_ns)):
        if type(value) is not int:
            raise ValueError(f"{name} must be an integer")
    start, end = requested_start_ts, requested_end_ts
    if end < start:
        raise ValueError("bar receipt requested window is reversed")
    if fetched_at_ns < 0 or received_at_ns < fetched_at_ns:
        raise ValueError("bar receipt fetch/receive times are invalid or reversed")
    rows = list(bars)
    expected = None if expected_bar_timestamps is None else list(expected_bar_timestamps)
    if expected is not None:
        if any(type(ts) is not int or not start <= ts < end for ts in expected):
            raise ValueError("expected bar timestamps must be integer starts inside the requested window")
        if expected != sorted(set(expected)):
            raise ValueError("expected bar timestamps must be strictly increasing and unique")
        try:
            calendar_zone = ZoneInfo(calendar_timezone) if calendar_timezone else None
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("calendar_timezone must name a valid IANA timezone") from exc

        def is_dst_shortened_calendar_interval(earlier: int, later: int) -> bool:
            if calendar_zone is None or interval_seconds < 86400 or interval_seconds % 86400:
                return False
            earlier_local = datetime.fromtimestamp(earlier, timezone.utc).astimezone(calendar_zone)
            later_local = datetime.fromtimestamp(later, timezone.utc).astimezone(calendar_zone)
            wall_delta = later_local.replace(tzinfo=None) - earlier_local.replace(tzinfo=None)
            offset_delta = later_local.utcoffset() - earlier_local.utcoffset()
            return (offset_delta > timedelta(0)
                    and later - earlier == interval_seconds - int(offset_delta.total_seconds())
                    and wall_delta == timedelta(seconds=interval_seconds))

        if any(later - earlier < interval_seconds and not is_dst_shortened_calendar_interval(earlier, later)
               for earlier, later in zip(expected, expected[1:])):
            raise ValueError("expected bar timestamps cannot be closer than the declared interval")
    observed = str(observed_provider_symbol) if observed_provider_symbol else None
    if observed is not None and observed.upper() != expected_provider_symbol.upper():
        raise ValueError(
            f"provider symbol mismatch: expected {expected_provider_symbol!r}, received {observed!r}"
        )
    previous = None
    gap_count = 0
    gaps_validated = expected is not None
    aligned = bool(rows) and alignment_validator is not None
    observed_timestamps = []
    for row in rows:
        if not isinstance(row, Bar):
            raise ValueError("bar batch contains a non-Bar row")
        if type(row.ts) is not int:
            raise ValueError("bar timestamp must be an integer")
        ts = row.ts
        if not start <= ts < end:
            raise ValueError(f"bar timestamp {ts} is outside requested [{start}, {end}) window")
        if previous is not None and ts <= previous:
            raise ValueError("bar batch timestamps must be strictly increasing without duplicates")
        observed_timestamps.append(ts)
        if alignment_validator is not None:
            try:
                if alignment_validator(ts) is not True:
                    aligned = False
            except Exception as exc:
                raise ValueError("bar timestamp alignment validation failed") from exc
        if previous is not None and ts - previous > interval_seconds:
            gap_count += max(0, (ts - previous) // interval_seconds - 1)
        previous = ts
        values = (row.o, row.h, row.l, row.c, row.v)
        if not all(math.isfinite(float(value)) for value in values):
            raise ValueError(f"bar at {ts} contains non-finite OHLCV")
        if row.v < 0 or row.l > min(row.o, row.c) or row.h < max(row.o, row.c):
            raise ValueError(f"bar at {ts} has malformed OHLCV")

    if expected is not None:
        unexpected = set(observed_timestamps) - set(expected)
        if unexpected:
            raise ValueError(f"bar timestamp {min(unexpected)} is outside the expected market-session schedule")
        gap_count = len(set(expected) - set(observed_timestamps))

    encoded = json.dumps(
        [[int(row.ts), float(row.o), float(row.h), float(row.l), float(row.c), float(row.v)] for row in rows],
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    checksum = hashlib.sha256(encoded).hexdigest()
    witness_bytes = (json.dumps(dict(corporate_action_witness), sort_keys=True, separators=(",", ":"),
                                allow_nan=False).encode("utf-8")
                     if corporate_action_witness is not None else None)
    witness_sha256 = hashlib.sha256(witness_bytes).hexdigest() if witness_bytes is not None else None
    provider_symbol_match_status = "MATCHED" if observed is not None else "UNKNOWN"
    identity_status = ("VERIFIED" if provider_symbol_match_status == "MATCHED" and provider_mapping_status == "VERIFIED"
                       else "PROVISIONAL" if provider_symbol_match_status == "MATCHED" else "UNKNOWN")
    qualified = (identity_status == "VERIFIED" and entitlement_status == "VERIFIED"
                 and session_validation_status == "VERIFIED" and bar_close_status == "VERIFIED"
                 and aligned and gaps_validated and gap_count == 0 and bool(rows))
    validation_evidence = {
        "provider_symbol_match_status": provider_symbol_match_status,
        "provider_mapping_status": provider_mapping_status,
        "identity_status": identity_status,
        "entitlement_status": entitlement_status,
        "expected_schedule_sha256": hashlib.sha256(
            json.dumps(expected, separators=(",", ":")).encode("utf-8")
        ).hexdigest() if expected is not None else None,
        "calendar_timezone": calendar_timezone,
        "interval_gap_count": gap_count,
        "gap_validation_status": "VERIFIED" if gaps_validated else "UNKNOWN",
        "timestamp_alignment_status": "UNKNOWN" if alignment_validator is None else "VERIFIED" if aligned else "FAILED",
        "timestamp_normalization": timestamp_normalization,
        "session_validation_status": session_validation_status,
        "bar_close_status": bar_close_status,
        "corporate_action_policy": corporate_action_policy,
        "corporate_action_witness_sha256": witness_sha256,
        "checksum_sha256": checksum,
    }
    if session_scope is not None:
        validation_evidence["session_scope"] = session_scope
    receipt_identity = json.dumps(
        [instrument_id, provider, expected_provider_symbol, interval_seconds, start, end, validation_evidence],
        separators=(",", ":"),
    ).encode("utf-8")
    receipt = BarBatchReceipt(
        schema_version="icarus.bar-batch-receipt.v1",
        receipt_id=hashlib.sha256(receipt_identity).hexdigest(),
        instrument_id=instrument_id,
        provider=provider,
        expected_provider_symbol=expected_provider_symbol,
        observed_provider_symbol=observed,
        provider_symbol_match_status=provider_symbol_match_status,
        provider_mapping_status=provider_mapping_status,
        identity_status=identity_status,
        entitlement_status=entitlement_status,
        interval_seconds=interval_seconds,
        requested_start_ts=start,
        requested_end_ts=end,
        received_start_ts=rows[0].ts if rows else None,
        received_end_ts=rows[-1].ts if rows else None,
        row_count=len(rows),
        expected_bar_count=len(expected) if expected is not None else None,
        dropped_count=0,
        duplicate_count=0,
        interval_gap_count=gap_count,
        gap_validation_status="UNKNOWN" if expected is None else "VERIFIED",
        timestamp_alignment_status=("UNKNOWN" if alignment_validator is None else "VERIFIED" if aligned else "FAILED"),
        timestamp_normalization=timestamp_normalization,
        session_validation_status=session_validation_status,
        bar_close_status=bar_close_status,
        checksum_sha256=checksum,
        fetched_at_ns=fetched_at_ns,
        received_at_ns=received_at_ns,
        historical_bars_qualified=qualified,
        session_scope=session_scope,
        calendar_timezone=calendar_timezone,
        corporate_action_policy=corporate_action_policy,
        corporate_action_witness=(dict(corporate_action_witness) if corporate_action_witness is not None else None),
        corporate_action_witness_sha256=witness_sha256,
    )
    return rows, receipt


@dataclass(frozen=True)
class ShadowBarBatch:
    """Exact members of one source-qualified batch, verified once at ingestion."""

    receipt: BarBatchReceipt
    rows: tuple[Bar, ...]

    def __post_init__(self) -> None:
        r = self.receipt
        if (type(self.rows) is not tuple or not self.rows or not r.session_scope
                or r.historical_bars_qualified is not True or r.execution_authorized is not False):
            raise ValueError("shadow requires qualified source bars with a session identity")
        # A qualified receipt already committed to the complete observed schedule.
        # Rebuild it to check the supplied rows AND every qualification field against that ID.
        _, rebuilt = make_bar_batch_receipt(
            instrument_id=r.instrument_id, provider=r.provider,
            expected_provider_symbol=r.expected_provider_symbol, observed_provider_symbol=r.observed_provider_symbol,
            interval_seconds=r.interval_seconds, requested_start_ts=r.requested_start_ts,
            requested_end_ts=r.requested_end_ts, bars=self.rows, fetched_at_ns=r.fetched_at_ns,
            received_at_ns=r.received_at_ns, entitlement_status=r.entitlement_status,
            session_validation_status=r.session_validation_status, provider_mapping_status=r.provider_mapping_status,
            alignment_validator=lambda _: r.timestamp_alignment_status == "VERIFIED",
            expected_bar_timestamps=(row.ts for row in self.rows), calendar_timezone=r.calendar_timezone,
            bar_close_status=r.bar_close_status, timestamp_normalization=r.timestamp_normalization,
            corporate_action_policy=r.corporate_action_policy, corporate_action_witness=r.corporate_action_witness,
            session_scope=r.session_scope,
        )
        if rebuilt != r:
            raise ValueError("shadow batch does not match its receipt")


@dataclass(frozen=True)
class ShadowBarMember:
    batch: ShadowBarBatch
    index: int

    def matches(self, bar: Bar, seconds: int) -> bool:
        return (isinstance(self.batch, ShadowBarBatch) and type(self.index) is int
                and 0 <= self.index < len(self.batch.rows)
                and self.batch.receipt.interval_seconds == seconds
                and self.batch.rows[self.index] == bar)


def shadow_bar_matches(bar: Bar, members: tuple[ShadowBarMember, ...], *, instrument_id: str,
                       provider: str, symbol: str, session: tuple[str, str, str], end_ts: int) -> bool:
    """Require ordered, gapless coverage of the whole chart window and its exact OHLCV."""
    if (type(members) is not tuple or not members or type(end_ts) is not int
            or not all(isinstance(m, ShadowBarMember) for m in members)
            or not isinstance(members[0].batch, ShadowBarBatch)):
        return False
    batch = members[0].batch
    r = batch.receipt
    if (r.instrument_id != instrument_id or r.provider != provider or r.expected_provider_symbol != symbol
            or r.session_scope != session or end_ts - bar.ts != len(members) * r.interval_seconds):
        return False
    first = members[0].index
    if type(first) is not int or first < 0 or first + len(members) > len(batch.rows):
        return False
    rows = batch.rows[first:first + len(members)]
    for offset, (member, row) in enumerate(zip(members, rows)):
        if (member.batch is not batch or type(member.index) is not int or member.index != first + offset
                or row.ts != bar.ts + offset * r.interval_seconds):
            return False
    volume = rows[0].v
    for row in rows[1:]:
        volume += row.v
    return bar == Bar(rows[0].ts, rows[0].o, max(row.h for row in rows), min(row.l for row in rows),
                      rows[-1].c, volume)
