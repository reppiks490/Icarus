# Grok (xAI) — 2026-09-20. Whole file. TV Supercharts ingest / FileFeed / HistoryHub.
# Do not scrape TradingView. Do not invent ticks.
"""Local OHLCV store. No network, no interpolated ticks.

Drop a TradingView Supercharts → Export chart data CSV into ``history/``
and the engine will warm up from those bars instead of Yahoo.

Canonical on-disk format (UTC epoch seconds of the bar OPEN)::

    ts,open,high,low,close,volume

Accepted on ingest: unix seconds, unix milliseconds, ISO-8601 (with or
without timezone), or ``YYYY-MM-DD HH:MM``. Naive timestamps are read in
``tz`` (default America/New_York — CME RTH charts). Empty / zero-volume
placeholder rows are kept: they are real minutes, unlike Yahoo's drops.

``ICARUS_FEED=file`` swaps Yahoo for :class:`HistoryHub` (plant offline mode).
"""
from __future__ import annotations

import csv
import io
import math
import os
import re
import statistics
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Tuple

from ..pine.timeframe import Bar
from ..evidence.timestamps import normalize_timestamp

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None  # type: ignore

_NY = ZoneInfo("America/New_York") if ZoneInfo is not None else timezone.utc

_TIME_KEYS = ("ts", "time", "datetime", "date", "timestamp", "<date>")
_OPEN_KEYS = ("open", "o", "<open>")
_HIGH_KEYS = ("high", "h", "<high>")
_LOW_KEYS = ("low", "l", "<low>")
_CLOSE_KEYS = ("close", "c", "<close>")
_VOL_KEYS = ("volume", "vol", "v", "<vol>")
_COMMON_TF = (60, 120, 180, 240, 300, 600, 900, 1200, 1800, 3600, 14400, 86400)


def read_text_csv(path: str) -> str:
    """Read a chart export. Handles UTF-8, BOM, UTF-16 (Excel), latin-1.

    Grok (xAI) — 2026-09-20. Does not scrape; only reads a file the owner already has.
    """
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


_HIST_NAME = re.compile(r"^(?P<symbol>.+)_(?:(?P<minutes>\d+)m|(?P<hours>\d+)h)\.csv$", re.I)


def file_feed_mode() -> bool:
    """True when the engine must not contact Yahoo/Coinbase.

    Grok (xAI) — 2026-09-20. Set by ``icarus-plant start --offline`` or
    ``ICARUS_FEED=file``.
    """
    return os.environ.get("ICARUS_FEED", "").strip().lower() in ("file", "history", "csv", "offline")


def _col(cols: Dict[str, str], names: Tuple[str, ...]) -> Optional[str]:
    for n in names:
        if n in cols:
            return cols[n]
    return None


def parse_timestamp(raw: str, tz) -> Optional[int]:
    """Integer-second compatibility helper; CSV admission separately rejects subsecond clocks."""
    record = normalize_timestamp(raw, naive_timezone=tz)
    exact = Decimal(record.epoch_seconds_exact) if record else None
    return int(exact) if exact is not None and exact >= 946684800 else None


def parse_ohlcv_csv(text: str, *, tz=None) -> List[Bar]:
    """Parse whole-second OHLCV bars; reject conflicting or impossible evidence."""
    tz = tz or _NY
    raw = text.lstrip("\ufeff")
    sample = raw[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        class _D(csv.excel):
            delimiter = ";" if raw.count(";") > raw.count(",") else ","
        dialect = _D
    reader = csv.DictReader(io.StringIO(raw), dialect=dialect)
    if not reader.fieldnames:
        return []
    if len(reader.fieldnames) == 1 and (";" in reader.fieldnames[0] or "\t" in reader.fieldnames[0]):
        delim = ";" if ";" in reader.fieldnames[0] else "\t"
        class _D2(csv.excel):
            delimiter = delim
        reader = csv.DictReader(io.StringIO(raw), dialect=_D2)
        if not reader.fieldnames:
            return []
    for names in (_TIME_KEYS, _OPEN_KEYS, _HIGH_KEYS, _LOW_KEYS, _CLOSE_KEYS, _VOL_KEYS):
        if sum(c.strip().lower() in names for c in reader.fieldnames) > 1:
            raise ValueError("ambiguous OHLC columns: " + '/'.join(names))
    cols = {c.strip().lower(): c for c in reader.fieldnames}
    ct = _col(cols, _TIME_KEYS) or reader.fieldnames[0]
    co = _col(cols, _OPEN_KEYS)
    ch = _col(cols, _HIGH_KEYS)
    cl = _col(cols, _LOW_KEYS)
    cc = _col(cols, _CLOSE_KEYS)
    cv = _col(cols, _VOL_KEYS)
    if not all((co, ch, cl, cc)):
        raise ValueError("CSV needs open/high/low/close columns (TradingView chart export)")
    out: Dict[int, Bar] = {}
    for row in reader:
        record = normalize_timestamp(row.get(ct, ""), naive_timezone=tz)
        if record is None or Decimal(record.epoch_seconds_exact) < 946684800:
            continue
        if not record.whole_second:
            raise ValueError("subsecond bar clocks are unsupported by the integer-second feed")
        ts = int(record.epoch_seconds)
        try:
            o, h, l, c = float(row[co]), float(row[ch]), float(row[cl]), float(row[cc])
        except (TypeError, ValueError, KeyError) as ex:
            raise ValueError("OHLC row contains missing or invalid prices") from ex
        if not all(math.isfinite(x) and abs(x) < 1e15 for x in (o, h, l, c)) or h < l or max(o, c) > h or min(o, c) < l:
            raise ValueError("OHLC row has nonfinite or impossible prices")
        try:
            v = float(row[cv] or 0.0) if cv else 0.0
        except (TypeError, ValueError) as ex:
            raise ValueError("OHLC row has invalid volume") from ex
        if not math.isfinite(v) or v < 0:
            raise ValueError("OHLC row has invalid volume")
        bar = Bar(ts, o, h, l, c, v)
        if ts in out and out[ts] != bar:
            raise ValueError(f"conflicting OHLC rows at timestamp {ts}")
        out[ts] = bar
    return [out[k] for k in sorted(out)]


def detect_granularity(bars: List[Bar]) -> int:
    """Median positive delta, snapped to a common bar size (seconds)."""
    if len(bars) < 2:
        return 60
    deltas = [b.ts - a.ts for a, b in zip(bars, bars[1:]) if b.ts > a.ts]
    if not deltas:
        return 60
    med = int(statistics.median(deltas))
    near = min(_COMMON_TF, key=lambda t: abs(t - med))
    # Claude (Opus 5.5) 2026-09-27: snap only clock jitter (within 1%). 61m is not 60m, and weekly or monthly
    # bars used to snap to daily and merge into the daily file.
    return near if abs(near - med) <= 0.01 * near else med


def merge_bars(existing: Iterable[Bar], incoming: Iterable[Bar]) -> List[Bar]:
    """Union by bar-open timestamp. Incoming wins on a collision. No invented rows.

    Grok (xAI) — 2026-09-20. Plus's chart export is a sliding window;
    merging successive Supercharts dumps accumulates history the owner already paid for.
    """
    by = _index_bars(existing)
    by.update(_index_bars(incoming))
    return [by[k] for k in sorted(by)]


def _index_bars(rows: Iterable[Bar]) -> Dict[int, Bar]:
    """Validate one source's duplicate timestamps before indexing it."""
    out: Dict[int, Bar] = {}
    for b in rows:
        prior = out.get(b.ts)
        # A duplicate inside one dump is ambiguous; silently keeping the
        # last row makes the result depend on file order. Cross-dump
        # collisions are revisions and intentionally keep incoming-wins.
        if prior is not None and prior != b:
            raise ValueError(f"conflicting duplicate bars at timestamp {b.ts}")
        out[b.ts] = b
    return out


def _normalized_bars(rows: Iterable[Bar]) -> List[Bar]:
    """Sorted, duplicate-safe copy for feeds constructed directly in memory."""
    by = _index_bars(rows)
    return [by[k] for k in sorted(by)]


def write_canonical(path: str, bars: Iterable[Bar]) -> int:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    rows = list(bars)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["ts", "open", "high", "low", "close", "volume"])
        for b in rows:
            w.writerow([b.ts, b.o, b.h, b.l, b.c, b.v])
    os.replace(tmp, path)
    return len(rows)


def history_path(base_dir: str, symbol: str, minutes: int) -> str:
    return os.path.join(base_dir, "history", f"{symbol.upper()}_{int(minutes)}m.csv")


def find_history(base_dir: str, symbol: str, chart_minutes: int) -> Tuple[Optional[str], Optional[int]]:
    """Prefer 1-minute dumps (HTF chains aggregate cleanly); else the chart-TF export.

    Grok (xAI) — 2026-09-20: if neither 1m nor chart-TF exists, pick the finest
    ``history/{SYM}_{N}m.csv`` still on disk. Never invent a finer bar.
    """
    one = history_path(base_dir, symbol, 1)
    chart = history_path(base_dir, symbol, chart_minutes)
    if os.path.isfile(one):
        return one, 1
    if os.path.isfile(chart):
        return chart, chart_minutes
    hist = os.path.join(base_dir, "history")
    if not os.path.isdir(hist):
        return None, None
    want = symbol.upper() + "_"
    found: List[Tuple[int, str]] = []
    for name in os.listdir(hist):
        m = _HIST_NAME.match(name)
        if not m or m.group("symbol").upper() != symbol.upper():
            continue
        path = os.path.join(hist, name)
        if os.path.isfile(path):
            minutes = int(m.group("minutes") or int(m.group("hours")) * 60)
            found.append((minutes, path))
    if not found:
        return None, None
    found.sort()
    return found[0][1], found[0][0]


class FileFeed:
    """Yahoo-shaped interface over canonical CSVs. Used for tests and offline replay.

    Grok (xAI) — 2026-09-20: reloads when the on-disk mtime advances (drop ingest).
    Does not split a coarser bar into minutes (that would invent ticks).
    """

    GRANULARITIES = (60, 120, 300, 900, 1800, 3600, 86400)

    def __init__(self, bars: Optional[List[Bar]] = None, mintick: float = 0.25, path: Optional[str] = None, *,
                 tz=None, calendar=None):
        self._bars = _normalized_bars(bars or [])
        self._mintick = float(mintick)
        self._path = path
        self._tz = tz or _NY
        self._calendar = calendar
        self._mtime = os.path.getmtime(path) if path and os.path.isfile(path) else 0.0
        self._size = os.path.getsize(path) if path and os.path.isfile(path) else None
        self._granularity = detect_granularity(self._bars) if len(self._bars) >= 2 else 60

    @classmethod
    def from_csv(cls, path: str, *, tz=None, mintick: float = 0.25, calendar=None) -> "FileFeed":
        return cls(parse_ohlcv_csv(read_text_csv(path), tz=tz), mintick=mintick, path=path, tz=tz,
                   calendar=calendar)

    def _maybe_reload(self) -> None:
        if not self._path:
            return
        if not os.path.isfile(self._path):
            # A deleted source is not evidence of an unchanged market. Keeping
            # the last parsed rows would serve stale prices as if still live.
            self._bars = []
            self._granularity = 60
            self._mtime = 0.0
            self._size = None
            return
        mt = os.path.getmtime(self._path)
        size = os.path.getsize(self._path)
        if mt == self._mtime and size == self._size:
            return
        self._bars = parse_ohlcv_csv(read_text_csv(self._path), tz=self._tz)
        self._mtime = mt
        self._size = size
        self._granularity = detect_granularity(self._bars) if len(self._bars) >= 2 else 60

    def mintick(self, symbol: str) -> float:
        return self._mintick

    def ticker(self, symbol: str) -> Optional[float]:
        self._maybe_reload()
        return self._bars[-1].c if self._bars else None

    def candles(self, symbol: str, granularity: int, start_ts: int, end_ts: int) -> List[Bar]:
        self._maybe_reload()
        src = int(self._granularity or 60)
        g = int(granularity)
        if g < src:
            return []  # cannot invent a finer bar from a coarser dump
        if g == src:
            return [b for b in self._bars if start_ts <= b.ts < end_ts and self._session_ok(b.ts, g)]
        buckets: Dict[int, Bar] = {}
        span = g
        for b in self._bars:
            if not (start_ts <= b.ts < end_ts):
                continue
            bk = (b.ts // span) * span
            if not self._session_ok(b.ts, g):
                continue
            if self._calendar is not None:
                # Align to the asset's session clock (CME 18:00 ET, RTH 09:30),
                # not UTC midnight; otherwise a daily/intraday bucket mixes two
                # trading sessions and attributes volume to the wrong day.
                try:
                    bk = int(self._calendar.bucket_start(int(b.ts), max(1, g // 60)))
                except (ValueError, AttributeError):
                    # The calendar refused this bar as outside its session.
                    # Falling back to a UTC bucket would silently mix an
                    # out-of-session print into a real trading session.
                    continue
            prev = buckets.get(bk)
            if prev is None:
                buckets[bk] = Bar(bk, b.o, b.h, b.l, b.c, b.v)
            else:
                buckets[bk] = Bar(bk, prev.o, max(prev.h, b.h), min(prev.l, b.l), b.c, prev.v + b.v)
        # A calendar bucket can begin before the requested window (for example
        # a 5m bucket at 09:30 when the caller asked from 09:31). Returning it
        # would violate the half-open [start_ts, end_ts) candles contract.
        return [buckets[k] for k in sorted(buckets) if start_ts <= k < end_ts]

    def _session_ok(self, ts: int, granularity: int) -> bool:
        """Apply the same session policy to native and aggregated reads."""
        if self._calendar is None:
            return True
        # CME's daily bucket maps a weekend print onto the last trade date
        # even though the exchange was closed. Drop bars whose trade date has
        # no session before aligning or returning them.
        if hasattr(self._calendar, "trade_date") and hasattr(self._calendar, "is_trade_date"):
            try:
                if not self._calendar.is_trade_date(self._calendar.trade_date(int(ts))):
                    return False
            except (AttributeError, TypeError, ValueError):
                return False
        try:
            self._calendar.bucket_start(int(ts), max(1, int(granularity) // 60))
        except (ValueError, AttributeError):
            return False
        return True

    def recent_ex(self, symbol: str, granularity: int = 60, since_ts: Optional[int] = None):
        bars = self.candles(symbol, granularity, since_ts or 0, 2**31 - 1)
        if bars:
            ft = bars[-1].ts + int(granularity)
            px = bars[-1].c
            return bars, ft, px
        # Coarser dump (e.g. 20m only): do not claim 1m bars, but still report a clock + last price
        # so poll() does not treat an honest gap as a feed failure.
        self._maybe_reload()
        if self._bars:
            g = int(self._granularity or 60)
            last = self._bars[-1]
            return [], last.ts + g, last.c
        return [], 0, None

    def recent(self, symbol: str, granularity: int = 60) -> List[Bar]:
        return self.recent_ex(symbol, granularity)[0]

    def daily_volume(self, symbol: str, days: int = 5) -> List[Tuple[int, float, float]]:
        daily = self.candles(symbol, 86400, 0, 2**31 - 1)
        tail = daily[-max(days, 2):]
        return [(b.ts, b.c, b.v) for b in tail]


def _hub_symbol(ticker: str) -> str:
    """Map a continuous provider/chart ticker (NQ=F, CME_MINI:NQ1!, MNQ=F, etc.) onto a registry symbol."""
    from ..assets import REGISTRY
    raw = (ticker or "").upper().split(":")[-1]
    for spec in REGISTRY.values():
        if spec.ticker.upper() == raw or spec.symbol == raw:
            return spec.symbol
    stem = raw.split(".")[0]
    if stem.endswith("=F"):
        stem = stem[:-2]
    prefixes = sorted((s.symbol for s in REGISTRY.values()), key=len, reverse=True)
    for sym in prefixes:
        if stem == sym or stem.startswith(sym):
            return sym
    return stem


class HistoryHub:
    """Yahoo-shaped multiplex over ``history/{SYM}_*m.csv``. Grok (xAI) — 2026-09-20.

    Used when ``ICARUS_FEED=file``. Does not call Yahoo. New bars arrive when
    ``icarus-plant ingest-drop`` (or ``ingest-bars``) rewrites the CSV; FileFeed
    reloads on mtime.
    """

    GRANULARITIES = FileFeed.GRANULARITIES

    def __init__(self, base_dir: str):
        self.base_dir = base_dir
        self._feeds: Dict[str, FileFeed] = {}

    def _feed(self, ticker: str) -> FileFeed:
        from ..assets import REGISTRY
        from ..calendar import get_calendar
        sym = _hub_symbol(ticker)
        spec = REGISTRY.get(sym)
        mintick = spec.mintick if spec else 0.25
        calendar = None
        if spec is not None:
            calendar = get_calendar(spec.calendar, spec.anchor_et, session=spec.session, group=spec.group)
        path, _ = find_history(self.base_dir, sym, 1)
        if path is None:
            path, _ = find_history(self.base_dir, sym, 20)
        prev = self._feeds.get(sym)
        if path is None:
            if prev is not None:
                # The file disappeared: do not keep serving its old bars.
                prev._bars = []
                prev._path = None
                prev._mtime = 0.0
                prev._size = None
                return prev
            return FileFeed([], mintick=mintick, calendar=calendar)
        if prev is None or prev._path != path:
            prev = FileFeed.from_csv(path, mintick=mintick, calendar=calendar)
            self._feeds[sym] = prev
        else:
            prev._calendar = calendar
            prev._maybe_reload()
        return prev

    def mintick(self, ticker: str) -> float:
        return self._feed(ticker).mintick(ticker)

    def ticker(self, ticker: str) -> Optional[float]:
        return self._feed(ticker).ticker(ticker)

    def candles(self, ticker: str, granularity: int, start_ts: int, end_ts: int) -> List[Bar]:
        return self._feed(ticker).candles(ticker, granularity, start_ts, end_ts)

    def recent_ex(self, ticker: str, granularity: int = 60, since_ts: Optional[int] = None):
        return self._feed(ticker).recent_ex(ticker, granularity, since_ts)

    def recent(self, ticker: str, granularity: int = 60) -> List[Bar]:
        return self._feed(ticker).recent(ticker, granularity)

    def daily_volume(self, ticker: str, days: int = 5):
        return self._feed(ticker).daily_volume(ticker, days)
