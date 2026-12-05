"""Yahoo Finance chart API — keyless bars for CME futures (NQ=F, ES=F, YM=F, GC=F, SI=F, PL=F, PA=F, BTC=F).

Limits of the public endpoint (documented, not worked around):
  * 1-minute bars only for the last 30 days, 7 days per request; 5m/15m/30m for
    60 days; 1h for 730 days; 1d unlimited.
  * Minutes with no trades are returned as nulls (skipped) or as flat zero-volume rows (skipped).
  * CME data on Yahoo is DELAYED by 10 minutes (measured 600-605 s on NQ/ES/GC/BTC futures;
    `meta.exchangeDataDelayedBy` is absent for futures). `meta.regularMarketTime` is the feed's
    own clock; the runtime closes bars on that clock, never on the wall clock.
  * Every 1-minute response ends with a "quote row" (timestamp = regularMarketTime, not minute
    aligned, O=H=L=C=last price, volume 0) and, before it, the feed's still-forming minute.
    `_bars` drops the quote row; `recent_ex` reports `feed_time` so callers can drop the forming
    minute (closed <=> ts + 60 <= feed_time).
  * Futures use Yahoo's provider-native continuous `=F` symbols end-to-end. ICARUS intentionally
    does not select month-coded expiring contracts. TradingView `1!` remains the parity/display identity,
    and its rollover timing can differ from Yahoo around rollover sessions.
A real-time feed (Databento, a broker API, TradingView alerts through icarus_bridge) plugs in
through the same `candles/recent_ex/ticker` interface.
"""
from __future__ import annotations

import contextlib
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
import threading
from typing import Dict, List, Optional, Tuple

from ..pine.timeframe import Bar

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) icarus-engine/0.3", "Accept": "application/json"}
_INTERVAL = {60: "1m", 120: "2m", 300: "5m", 900: "15m", 1800: "30m", 3600: "1h", 86400: "1d"}
_MAX_SPAN = {60: 7 * 86400, 120: 60 * 86400, 300: 60 * 86400, 900: 60 * 86400, 1800: 60 * 86400, 3600: 730 * 86400, 86400: 3650 * 86400}
_MAX_BACK = {60: 29 * 86400 + 3600, 120: 59 * 86400 + 3600, 300: 59 * 86400 + 3600, 900: 59 * 86400 + 3600, 1800: 59 * 86400 + 3600, 3600: 729 * 86400, 86400: 40 * 365 * 86400}   # Yahoo rejects (422) requests at the exact edge
_MAX_BYTES = 32 << 20
_MAX_META_AGE = 900.0          # Yahoo futures are delayed ~10 min; older cache is not a quote
_MIN_TS = 946684800            # 2000-01-01 UTC; older rows are not usable futures history
_MAX_TS = 4102444800           # 2100-01-01 UTC, exclusive


def _finite_price(value) -> Optional[float]:
    """Return a usable positive quote, never NaN/inf from provider JSON."""
    try:
        price = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return price if math.isfinite(price) and price > 0 else None


class Yahoo:
    BASE = "https://query1.finance.yahoo.com/v8/finance/chart/"
    GRANULARITIES = (60, 120, 300, 900, 1800, 3600, 86400)

    def __init__(self, min_interval: float = 0.35):
        self._last = 0.0
        self.min_interval = min_interval
        # All asset runners share one Yahoo client. Serialize request starts
        # under one lock so parallel warm-ups cannot burst past Yahoo's
        # anonymous rate limits; the lock covers the urlopen call itself
        # (through response headers) and the next slot is timed from the
        # previous call's return, so a preempted thread cannot be overtaken or
        # shorten the following gap.
        self._request_lock = threading.Lock()
        self._meta: Dict[str, dict] = {}
        self._meta_at: Dict[str, float] = {}
        self.requests = 0

    def _open_request(self, request: urllib.request.Request, timeout: float):
        """Enter urlopen no closer than min_interval after the prior start.

        The lock must cover the call, not just the timestamp reservation: a
        thread preempted between reserving a slot and entering urlopen can be
        overtaken by a later-reserved thread, which produces actual starts
        closer together than min_interval. The next slot is timed from this
        call's return, not from a pre-call timestamp: the return is a provable
        lower bound on the actual start, so a thread delayed before entering
        urlopen cannot shorten the following gap. urlopen returns after the
        response headers, so callers still read response bodies concurrently.

        The lock spans urlopen, so a provider that stalls until the socket
        timeout serializes warm-ups for up to `timeout` each; that cost is the
        documented price of a provable start order and is accepted here.
        """
        # One call site for both modes: a bypassed client still records the return
        # time, which is harmless and keeps a later min_interval change anchored.
        guard = self._request_lock if self.min_interval > 0 else contextlib.nullcontext()
        with guard:
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            try:
                return urllib.request.urlopen(request, timeout=timeout)
            finally:
                self._last = time.monotonic()

    def _get(self, url: str, timeout: float = 15.0, retries: int = 3):
        last = None
        for k in range(retries):
            try:
                with self._open_request(urllib.request.Request(url, headers=UA), timeout) as r:
                    self.requests += 1
                    if not r.geturl().startswith("https://"):
                        raise RuntimeError(f"Yahoo redirected to a non-https URL: {r.geturl()}")
                    raw = r.read(_MAX_BYTES + 1)
                    if len(raw) > _MAX_BYTES:
                        raise RuntimeError("Yahoo response too large")
                    return json.loads(raw.decode("utf-8"))
            except urllib.error.HTTPError as ex:              # 429 / 5xx → honour Retry-After, then back off
                last = ex
                ra = ex.headers.get("Retry-After") if ex.headers else None
                try:
                    time.sleep(min(float(ra), 30.0) if ra else 1.5 * (k + 1))
                except ValueError:
                    time.sleep(1.5 * (k + 1))
            except Exception as ex:                           # transient network error → back off
                last = ex
                time.sleep(1.5 * (k + 1))
        raise RuntimeError(f"Yahoo GET failed: {last}")

    def _chart(self, symbol: str, interval: str, **params) -> dict:
        q = dict(interval=interval, includePrePost="false", events="")
        q.update({k: v for k, v in params.items() if v is not None})
        d = self._get(f"{self.BASE}{urllib.parse.quote(symbol)}?{urllib.parse.urlencode(q)}")
        res = (d.get("chart") or {}).get("result") or []
        if not res:
            err = (d.get("chart") or {}).get("error")
            raise RuntimeError(f"Yahoo: no data for {symbol} {interval}: {err}")
        self._meta[symbol] = res[0].get("meta") or {}
        self._meta_at[symbol] = time.time()
        return res[0]

    @staticmethod
    def _bars(res: dict, granularity: int = 60) -> List[Bar]:
        """Return usable Yahoo rows, excluding malformed provider candles.

        One invalid candle must not invalidate an otherwise useful history batch:
        the batch receipt records the resulting gap, while the adapter rejects
        non-finite/negative-volume or internally inconsistent OHLCV rows here.
        """
        ts = res.get("timestamp") or []
        quotes = ((res.get("indicators") or {}).get("quote") or [{}])
        q = quotes[0] if quotes and isinstance(quotes[0], dict) else {}
        o, h, l, c, v = (q.get(k) or [] for k in ("open", "high", "low", "close", "volume"))
        intraday = granularity < 86400
        out = []
        seen = set()
        # Yahoo can truncate one quote array independently of the others. A
        # shorter open/high/low array used to raise IndexError and abort the
        # whole batch instead of skipping that malformed candle.
        count = min(len(ts), len(o), len(h), len(l), len(c))
        for i in range(count):
            if c[i] is None or o[i] is None or h[i] is None or l[i] is None:
                continue
            try:
                t = int(ts[i])
            except (TypeError, ValueError, OverflowError):
                continue
            if not (_MIN_TS <= t < _MAX_TS):
                continue
            if intraday:
                remainder = t % granularity
                # Yahoo's 1h futures bars are anchored to the session clock;
                # RTH opens at :30 past the UTC hour. Rejecting every
                # non-UTC-aligned row would silently drop the whole hourly
                # series. Other intraday intervals remain strictly aligned.
                if remainder != 0 and not (granularity == 3600 and remainder == 1800):
                    continue
            try:
                op, hi, lo, cl = (float(x[i]) for x in (o, h, l, c))
                vol = float(v[i] or 0.0) if i < len(v) else 0.0
            except (TypeError, ValueError, OverflowError):
                continue
            values = (op, hi, lo, cl, vol)
            if (not all(math.isfinite(value) for value in values)
                    or vol < 0
                    or lo > min(op, cl)
                    or hi < max(op, cl)):
                continue
            if intraday and vol == 0.0 and op == hi == lo == cl:
                continue
            if t in seen:
                continue
            seen.add(t)
            out.append(Bar(t, op, hi, lo, cl, vol))
        out.sort(key=lambda b: b.ts)
        return out

    # ── Feed interface ──
    def mintick(self, symbol: str) -> float:
        """Yahoo's chart API does not carry tick sizes; the asset registry does (assets.REGISTRY)."""
        from ..assets import REGISTRY
        for spec in REGISTRY.values():
            if spec.ticker == symbol:
                return spec.mintick
        raise ValueError(f"tick size for {symbol} unknown - add it to assets.REGISTRY")

    def meta(self, symbol: str) -> dict:
        if symbol not in self._meta:
            try:
                self._chart(symbol, "1d", range="5d")
            except Exception:
                return {}
        return self._meta.get(symbol, {})

    def ticker(self, symbol: str) -> Optional[float]:
        try:
            res = self._chart(symbol, "1m", range="1d")
            m = res.get("meta") or {}
            price = _finite_price(m.get("regularMarketPrice"))
            if price is not None:
                return price
            bars = self._bars(res)
            return bars[-1].c if bars else None
        except Exception:
            m = self._meta.get(symbol) or {}
            fetched = self._meta_at.get(symbol, 0.0)
            cached = _finite_price(m.get("regularMarketPrice"))
            if cached is not None and fetched and time.time() - fetched <= _MAX_META_AGE:
                return cached
            return None

    def candles(self, symbol: str, granularity: int, start_ts: int, end_ts: int) -> List[Bar]:
        """Bars with open time in [start_ts, end_ts), ascending; paged per Yahoo's per-request limits."""
        iv = _INTERVAL[granularity]
        now = int(time.time())
        start_ts = max(int(start_ts), now - _MAX_BACK[granularity])
        out: Dict[int, Bar] = {}
        t0 = start_ts
        while t0 < end_ts:
            t1 = min(t0 + _MAX_SPAN[granularity], int(end_ts))
            res = self._chart(symbol, iv, period1=t0, period2=t1)
            for b in self._bars(res, granularity):
                if start_ts <= b.ts < end_ts:
                    out[b.ts] = b
            t0 = t1
        return [out[k] for k in sorted(out)]

    def recent_ex(self, symbol: str, granularity: int = 60, since_ts: Optional[int] = None) -> Tuple[List[Bar], int, Optional[float]]:
        """(bars, feed_time, last_price): the latest bars (from `since_ts` - 15 min when given, else 5 days),
        the feed's clock (`regularMarketTime`, epoch) and its last price. A bar is CLOSED on the feed's side
        only when `bar.ts + granularity <= feed_time`; the caller decides."""
        iv = _INTERVAL[granularity]
        now = int(time.time())
        if since_ts:
            res = self._chart(symbol, iv, period1=max(int(since_ts) - 900, now - _MAX_BACK[granularity]), period2=now + 120)
        else:
            res = self._chart(symbol, iv, range="5d" if granularity <= 300 else "1mo")
        m = res.get("meta")
        if not isinstance(m, dict):
            m = {}
        try:
            feed_time = max(0, int(m.get("regularMarketTime") or 0))
        except (TypeError, ValueError, OverflowError):
            feed_time = 0
        px = _finite_price(m.get("regularMarketPrice"))
        return self._bars(res, granularity), feed_time, px

    def recent(self, symbol: str, granularity: int = 60) -> List[Bar]:
        return self.recent_ex(symbol, granularity)[0]

    def daily_volume(self, symbol: str, days: int = 5) -> List[Tuple[int, float, float]]:
        """(ts, close, volume) of the last completed daily bars - used by the contract-roll rule."""
        res = self._chart(symbol, "1d", range=f"{max(days, 2)}d")
        bars = self._bars(res, 86400)
        meta = res.get("meta")
        if isinstance(meta, dict):
            try:
                feed_time = int(meta.get("regularMarketTime") or 0)
            except (TypeError, ValueError, OverflowError):
                feed_time = 0
            if feed_time > 0:
                # Yahoo's range response includes the still-forming session.
                # A daily bar is complete only after its full day has elapsed.
                bars = [b for b in bars if b.ts + 86400 <= feed_time]
        return [(b.ts, b.c, b.v) for b in bars]
