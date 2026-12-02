"""Market-data feeds.

  databento Optional authenticated CME/Globex adapter: continuous volume-front futures,
            1-second OHLCV, trades, MBP-10 and MBO snapshots.
  coinbase  Coinbase Exchange public REST — the same prints TradingView shows for
            COINBASE:BTCUSD, so a parity check against a TradingView chart of the
            same symbol compares like with like. History is paged (300 candles per
            call) so warm-up depth is not limited.
  kraken    fallback for live 1-minute candles / last price.
  bars      local OHLCV (TradingView Supercharts export / FileFeed / HistoryHub).
            No network. `icarus-engine ingest-bars` writes history/{SYM}_{N}m.csv;
            warm-up prefers that file over Yahoo. `ICARUS_FEED=file` (plant --offline)
            swaps Yahoo for HistoryHub so live poll reads the same CSVs (mtime reload).
            This is the legal free path to the same bars the chart used — a TV CME
            pack does not stream here.
"""
# Grok (xAI) — 2026-09-20. `bars` / FileFeed / HistoryHub paragraph in the docstring above.
from __future__ import annotations

import json
import math
import time
import urllib.parse
import urllib.request
from typing import Dict, List, Optional

from ..pine.timeframe import Bar
from .errors import *  # noqa: F401,F403 - the public surface is errors.__all__
from .fidelity import bar_capabilities

UA = {"User-Agent": "icarus-engine/0.1 (+local paper trading)"}


def http_json(url: str, timeout: float = 10.0, retries: int = 3, *, provider: str = ""):
    if isinstance(retries, bool) or not isinstance(retries, int) or retries < 1:
        raise FeedConfigError("http_json retries must be a positive integer", provider=provider)
    if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or not math.isfinite(float(timeout)) or float(timeout) <= 0):
        raise FeedConfigError("http_json timeout must be a positive number of seconds", provider=provider)
    last: Optional[BaseException] = None
    for k in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read().decode("utf-8")
            try:
                return json.loads(body)
            except json.JSONDecodeError as ex:
                raise classify_feed_error(
                    ex,
                    provider=provider,
                    detail=f"GET {url} returned malformed JSON",
                    context={"url": url},
                ) from ex
        except FeedError:
            raise
        except Exception as ex:            # network hiccup / 429 → back off and retry
            last = ex
            time.sleep(0.6 * (k + 1))
    raise classify_feed_error(
        last if last is not None else RuntimeError("no attempt was made"),
        provider=provider,
        detail=f"GET {url} failed: {last}",
        context={"url": url, "attempts": retries},
    )


def normalize_symbol(sym: str) -> str:
    """'btc' / 'BTCUSD' / 'BTC-USD' / 'COINBASE:BTCUSD' / 'BTC/USD' -> 'BTC-USD'."""
    s = sym.strip().upper()
    if ":" in s:
        s = s.split(":", 1)[1]
    s = s.replace("/", "-").replace("_", "-")
    for q in ("USDT", "USDC", "USD"):
        if s.endswith("-" + q):
            return s[: -len(q) - 1] + "-USD"
        if s.endswith(q) and len(s) > len(q):
            return s[: -len(q)] + "-USD"
    return s + "-USD"


class Coinbase:
    BASE = "https://api.exchange.coinbase.com"
    GRANULARITIES = (60, 300, 900, 3600, 21600, 86400)

    def capabilities(self) -> dict:
        """Declared bar-only capabilities; no request is made and nothing live is attested."""
        return bar_capabilities(
            "coinbase",
            self.GRANULARITIES,
            transport="https_json",
            status="DECLARED",
            notes="public Exchange REST candles and ticker only",
        )

    def product(self, product: str) -> Dict:
        return http_json(f"{self.BASE}/products/{product}", provider="coinbase")

    def mintick(self, product: str) -> float:
        increment = self.product(product).get("quote_increment")
        if increment in (None, ""):
            raise FeedResponseError(
                f"Coinbase did not provide quote_increment for {product}",
                provider="coinbase",
                context={"product": product},
            )
        try:
            value = float(increment)
        except (TypeError, ValueError) as ex:
            raise FeedResponseError(
                f"Coinbase provided an invalid quote_increment for {product}",
                provider="coinbase",
                context={"product": product, "value": increment},
            ) from ex
        if value <= 0:
            raise FeedResponseError(
                f"Coinbase provided an invalid quote_increment for {product}",
                provider="coinbase",
                context={"product": product, "value": increment},
            )
        return value

    def ticker(self, product: str) -> Optional[float]:
        try:
            return float(http_json(f"{self.BASE}/products/{product}/ticker", timeout=6, retries=2, provider="coinbase")["price"])
        except Exception:
            return None

    def candles(self, product: str, granularity: int, start_ts: int, end_ts: int) -> List[Bar]:
        """All candles with open time in [start_ts, end_ts), ascending. Empty minutes are absent."""
        if granularity not in self.GRANULARITIES:
            raise FeedConfigError(
                f"Coinbase does not support {granularity}-second candles",
                provider="coinbase",
                context={"granularity": granularity},
            )
        out: Dict[int, Bar] = {}
        span = granularity * 300                         # 300 candles per request
        t0 = int(start_ts) - (int(start_ts) % granularity)
        while t0 < end_ts:
            t1 = min(t0 + span, int(end_ts))
            q = urllib.parse.urlencode({
                "granularity": granularity,
                "start": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0)),
                "end": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t1)),
            })
            rows = http_json(f"{self.BASE}/products/{product}/candles?{q}", provider="coinbase")
            try:
                for r in rows:                              # [time, low, high, open, close, volume]
                    ts = int(r[0])
                    if start_ts <= ts < end_ts:
                        out[ts] = Bar(ts, float(r[3]), float(r[2]), float(r[1]), float(r[4]), float(r[5]))
            except (IndexError, TypeError, ValueError) as ex:
                raise FeedResponseError(
                    f"Coinbase returned a malformed candle row: {type(ex).__name__}: {ex}",
                    provider="coinbase",
                    context={"product": product},
                ) from ex
            t0 = t1
            time.sleep(0.12)                                # public rate limit: 10 req/s
        return [out[k] for k in sorted(out)]

    def recent(self, product: str, granularity: int = 60) -> List[Bar]:
        if granularity not in self.GRANULARITIES:
            raise FeedConfigError(
                f"Coinbase does not support {granularity}-second candles",
                provider="coinbase",
                context={"granularity": granularity},
            )
        rows = http_json(
            f"{self.BASE}/products/{product}/candles?granularity={granularity}",
            timeout=6,
            retries=2,
            provider="coinbase",
        )
        try:
            bars = [Bar(int(r[0]), float(r[3]), float(r[2]), float(r[1]), float(r[4]), float(r[5])) for r in rows]
        except (IndexError, TypeError, ValueError) as ex:
            raise FeedResponseError(
                f"Coinbase returned a malformed candle row: {type(ex).__name__}: {ex}",
                provider="coinbase",
                context={"product": product},
            ) from ex
        bars.sort(key=lambda b: b.ts)
        return bars


class Kraken:
    BASE = "https://api.kraken.com/0/public"
    ALIAS = {"BTC": "XBT", "DOGE": "XDG"}
    # Documented /OHLC intervals in minutes; this adapter asks for one of these.
    INTERVALS_MINUTES = (1, 5, 15, 30, 60, 240, 1440, 10080, 21600)

    def capabilities(self) -> dict:
        """Declared bar-only capabilities; no request is made and nothing live is attested."""
        return bar_capabilities(
            "kraken",
            [minutes * 60 for minutes in self.INTERVALS_MINUTES],
            transport="https_json",
            status="DECLARED",
            notes="public OHLC and ticker endpoints only",
        )

    def pair(self, product: str) -> str:
        base = product.split("-")[0]
        return self.ALIAS.get(base, base) + "USD"

    def recent(self, product: str, interval_min: int = 1) -> List[Bar]:
        if interval_min not in self.INTERVALS_MINUTES:
            raise FeedConfigError(
                f"Kraken does not support a {interval_min}-minute interval",
                provider="kraken",
                context={"interval_minutes": interval_min},
            )
        data = http_json(
            f"{self.BASE}/OHLC?pair={self.pair(product)}&interval={interval_min}",
            timeout=8,
            retries=2,
            provider="kraken",
        )
        try:
            res = data.get("result", {})
            key = next((k for k in res.keys() if k != "last"), None)
            if not key:
                return []
            bars = [Bar(int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[6])) for r in res[key]]
        except (AttributeError, KeyError, IndexError, TypeError, ValueError) as ex:
            raise FeedDataError(
                f"Kraken returned a malformed OHLC payload: {type(ex).__name__}: {ex}",
                provider="kraken",
                context={"product": product, "interval_minutes": interval_min},
            ) from ex
        bars.sort(key=lambda b: b.ts)
        return bars

    def ticker(self, product: str) -> Optional[float]:
        try:
            data = http_json(
                f"{self.BASE}/Ticker?pair={self.pair(product)}",
                timeout=6,
                retries=2,
                provider="kraken",
            )
            res = data.get("result", {})
            key = next(iter(res.keys()))
            return float(res[key]["c"][0])
        except Exception:
            return None
