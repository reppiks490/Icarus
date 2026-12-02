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
import stat
import statistics
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Tuple

from functools import lru_cache
from pathlib import Path

from ..pine.timeframe import Bar
from ..evidence.timestamps import normalize_timestamp
from .errors import FeedDataError, FeedFileError
from .fidelity import bar_capabilities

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


def _decode_csv_bytes(raw: bytes) -> str:
    """Chart-export text from bytes: UTF-8, BOM, UTF-16 (Excel), or latin-1."""
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def read_text_csv(path: str) -> str:
    """Read a chart export. Handles UTF-8, BOM, UTF-16 (Excel), latin-1.

    Grok (xAI) — 2026-09-20. Does not scrape; only reads a file the owner already has.
    """
    try:
        with open(path, "rb") as fh:
            return _decode_csv_bytes(fh.read())
    except UnicodeDecodeError as ex:
        raise FeedDataError(
            f"local CSV {path} is not decodable text: {ex}",
            provider="local_csv",
            context={"path": path},
        ) from ex
    except OSError as ex:
        raise FeedFileError(
            f"cannot read local CSV {path}: {ex}",
            provider="local_csv",
            context={"path": path},
        ) from ex


_HIST_NAME = re.compile(r"^(?P<symbol>.+)_(?:(?P<minutes>\d+)m|(?P<hours>\d+)h)\.csv$", re.I)


@lru_cache(maxsize=128)
def _file_has_usable_bar(path: str, mtime_ns: int, size: int) -> bool:
    """True when the canonical parser accepts at least one bar, cached per file state.

    Availability is a boolean question, and it must agree with serving.  This
    therefore parses the whole file exactly as serving does; one parse per file
    state is cheap behind the cache.  A head that happens to parse
    while the tail is corrupt must not be reported ACTIVE: serving would then
    raise on data that status already blessed.  Header-only, garbage and epoch-zero CSVs still accept no bar.
    ``mtime_ns`` and ``size`` are cache keys only; the body never reads them, so keep
    them in the signature.
    """
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
            return bool(parse_ohlcv_csv(_decode_csv_bytes(raw)))
    except Exception:
        return False


def _file_has_bars(path: str) -> bool:
    """Regular files only: a FIFO or directory named *.csv is never opened here."""
    try:
        info = os.stat(path)
    except OSError:
        return False
    if not stat.S_ISREG(info.st_mode):
        return False
    return _file_has_usable_bar(path, info.st_mtime_ns, info.st_size)


def _history_candidate(base_dir: str, name: str) -> Optional[Tuple[str, int, str]]:
    """(symbol, minutes, path) for a history filename, or None.

    One parser for the per-symbol and corpus-wide questions, so the granularities
    a symbol is served at and the granularities it declares cannot be read from
    the same filename in two different ways.
    """
    match = _HIST_NAME.match(name)
    if not match:
        return None
    hours = match.group("hours")
    minutes = int(match.group("minutes") or int(hours) * 60)
    if minutes <= 0:
        return None
    return match.group("symbol").upper(), minutes, os.path.join(base_dir, "history", name)


def _symbol_history(base_dir: str, symbol: str) -> List[Tuple[int, str]]:
    """Usable candidates for one symbol, finest first, from ``history/``."""
    hist = os.path.join(base_dir, "history")
    if not os.path.isdir(hist):
        return []
    found: List[Tuple[int, str]] = []
    for name in os.listdir(hist):
        candidate = _history_candidate(base_dir, name)
        if candidate is None or candidate[0] != symbol.upper():
            continue
        minutes, path = candidate[1], candidate[2]
        if _file_has_bars(path):
            found.append((minutes, path))
    found.sort()
    return found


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
            raise FeedDataError(
                "ambiguous OHLC columns: " + '/'.join(names),
                provider="local_csv",
            )
    cols = {c.strip().lower(): c for c in reader.fieldnames}
    ct = _col(cols, _TIME_KEYS) or reader.fieldnames[0]
    co = _col(cols, _OPEN_KEYS)
    ch = _col(cols, _HIGH_KEYS)
    cl = _col(cols, _LOW_KEYS)
    cc = _col(cols, _CLOSE_KEYS)
    cv = _col(cols, _VOL_KEYS)
    if not all((co, ch, cl, cc)):
        raise FeedDataError(
            "CSV needs open/high/low/close columns (TradingView chart export)",
            provider="local_csv",
        )
    out: Dict[int, Bar] = {}
    for row in reader:
        record = normalize_timestamp(row.get(ct, ""), naive_timezone=tz)
        if record is None or Decimal(record.epoch_seconds_exact) < 946684800:
            continue
        if not record.whole_second:
            raise FeedDataError(
                "subsecond bar clocks are unsupported by the integer-second feed",
                provider="local_csv",
            )
        ts = int(record.epoch_seconds)
        try:
            o, h, l, c = float(row[co]), float(row[ch]), float(row[cl]), float(row[cc])
        except (TypeError, ValueError, KeyError) as ex:
            raise FeedDataError("OHLC row contains missing or invalid prices", provider="local_csv") from ex
        if not all(math.isfinite(x) and abs(x) < 1e15 for x in (o, h, l, c)) or h < l or max(o, c) > h or min(o, c) < l:
            raise FeedDataError("OHLC row has nonfinite or impossible prices", provider="local_csv")
        try:
            v = float(row[cv] or 0.0) if cv else 0.0
        except (TypeError, ValueError) as ex:
            raise FeedDataError("OHLC row has invalid volume", provider="local_csv") from ex
        if not math.isfinite(v) or v < 0:
            raise FeedDataError("OHLC row has invalid volume", provider="local_csv")
        bar = Bar(ts, o, h, l, c, v)
        if ts in out and out[ts] != bar:
            raise FeedDataError(
                f"conflicting OHLC rows at timestamp {ts}",
                provider="local_csv",
                context={"timestamp": ts},
            )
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
    by: Dict[int, Bar] = {b.ts: b for b in existing}
    by.update({b.ts: b for b in incoming})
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

    Only a file the canonical parser accepts is returned.  A header-only,
    truncated or unparsable dump is not a corpus: warm-up, go-live's tape gate and
    the onboarding guide must not treat its bare path as data.
    """
    candidates = _symbol_history(base_dir, symbol)
    for preferred in (1, int(chart_minutes)):
        for minutes, path in candidates:
            if minutes == preferred:
                return path, minutes
    if candidates:
        return candidates[0][1], candidates[0][0]
    return None, None


class FileFeed:
    """Yahoo-shaped interface over canonical CSVs. Used for tests and offline replay.

    Grok (xAI) — 2026-09-20: reloads when the on-disk mtime advances (drop ingest).
    Does not split a coarser bar into minutes (that would invent ticks).
    """

    GRANULARITIES = (60, 120, 300, 900, 1800, 3600, 86400)

    def __init__(self, bars: Optional[List[Bar]] = None, mintick: float = 0.25, path: Optional[str] = None, *, tz=None):
        self._bars = list(bars or [])
        self._mintick = float(mintick)
        self._path = path
        self._tz = tz or _NY
        self._mtime = os.path.getmtime(path) if path and os.path.isfile(path) else 0.0
        self._granularity = detect_granularity(self._bars) if len(self._bars) >= 2 else 60

    @classmethod
    def from_csv(cls, path: str, *, tz=None, mintick: float = 0.25) -> "FileFeed":
        return cls(parse_ohlcv_csv(read_text_csv(path), tz=tz), mintick=mintick, path=path, tz=tz)

    def _maybe_reload(self) -> None:
        if not self._path or not os.path.isfile(self._path):
            return
        mt = os.path.getmtime(self._path)
        if mt <= self._mtime:
            return
        self._bars = parse_ohlcv_csv(read_text_csv(self._path), tz=self._tz)
        self._mtime = mt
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
            return [b for b in self._bars if start_ts <= b.ts < end_ts]
        buckets: Dict[int, Bar] = {}
        span = g
        for b in self._bars:
            if not (start_ts <= b.ts < end_ts):
                continue
            bk = (b.ts // span) * span
            prev = buckets.get(bk)
            if prev is None:
                buckets[bk] = Bar(bk, b.o, b.h, b.l, b.c, b.v)
            else:
                buckets[bk] = Bar(bk, prev.o, max(prev.h, b.h), min(prev.l, b.l), b.c, prev.v + b.v)
        return [buckets[k] for k in sorted(buckets)]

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

    def capabilities(self, symbol: Optional[str] = None) -> dict:
        """Describe the local corpus from files that actually contain bars.

        A file only counts when the canonical parser accepts a bar from it, and
        only regular files are opened.  Local chart exports carry no vendor schema
        identity, so this reports granularities and a resolution class instead of a
        Databento schema.  Daily-or-coarser files are ``bars_daily``; finer files
        are ``bars_intraday``.  Ticks, trades, depth and order identity are never
        present, so intrabar, trade-flow and queue simulations exceed it.

        With ``symbol``, only that symbol's usable files are considered, so one
        asset's CSV never makes another asset look available.
        """
        wanted = str(symbol).strip().upper() if symbol else None
        granularities: set[int] = set()
        symbols: set[str] = set()
        if wanted:
            for minutes, path in _symbol_history(self.base_dir, wanted):
                granularities.add(minutes)
                symbols.add(wanted)
        else:
            history = Path(self.base_dir) / "history"
            if history.is_dir():
                for name in os.listdir(history):
                    candidate = _history_candidate(self.base_dir, name)
                    if candidate is None:
                        continue
                    found_symbol, value, path = candidate
                    if not _file_has_bars(path):
                        continue
                    granularities.add(value)
                    symbols.add(found_symbol)
        out = bar_capabilities(
            "history_hub_file",
            [value * 60 for value in sorted(granularities)],
            transport="local_csv",
            status="ACTIVE" if granularities else "UNAVAILABLE",
            network=False,
            delay="not_applicable",
            attests="parsed local files only; no vendor schema identity, entitlement, or freshness",
            notes="local chart exports carry no vendor schema identity",
        )
        out.update({"scope": "symbol" if wanted else "corpus", "symbols": sorted(symbols)})
        return out

    def _feed(self, ticker: str) -> FileFeed:
        from ..assets import REGISTRY
        sym = _hub_symbol(ticker)
        spec = REGISTRY.get(sym)
        mintick = spec.mintick if spec else 0.25
        prev = self._feeds.get(sym)
        candidates = _symbol_history(self.base_dir, sym)
        for _, path in candidates:
            if prev is not None and prev._path == path:
                prev._maybe_reload()
                if not prev._bars:
                    continue
                return prev
            feed = FileFeed.from_csv(path, mintick=mintick)
            if feed._bars:
                self._feeds[sym] = feed
                return feed
        # Nothing on disk is servable now: never keep serving bars from a file
        # that was truncated, replaced by garbage, or removed.
        self._feeds.pop(sym, None)
        return FileFeed([], mintick=mintick)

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
