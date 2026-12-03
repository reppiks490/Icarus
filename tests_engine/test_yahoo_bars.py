"""Yahoo adapter must fail closed on truncated/malformed quote arrays and stale metadata."""
from __future__ import annotations

import time

from icarus_engine.feeds.yahoo import Yahoo


def _payload(timestamps, **arrays):
    quote = {key: arrays.get(key, []) for key in ("open", "high", "low", "close", "volume")}
    return {"timestamp": timestamps, "indicators": {"quote": [quote]}}


def test_short_quote_arrays_are_skipped_not_crashed():
    res = _payload(
        [1_700_000_040, 1_700_000_100],
        open=[100.0],
        high=[101.0, 102.0],
        low=[99.0, 100.0],
        close=[100.5, 101.5],
        volume=[10, 20],
    )
    bars = Yahoo._bars(res, 60)
    assert len(bars) == 1
    assert bars[0].ts == 1_700_000_040


def test_malformed_timestamp_is_skipped():
    res = _payload(
        ["not-a-time", 1_700_000_100],
        open=[100.0, 101.0],
        high=[101.0, 102.0],
        low=[99.0, 100.0],
        close=[100.5, 101.5],
        volume=[10, 20],
    )
    bars = Yahoo._bars(res, 60)
    assert [b.ts for b in bars] == [1_700_000_100]


def test_duplicate_timestamps_are_not_double_counted():
    res = _payload(
        [1_700_000_040, 1_700_000_040],
        open=[100.0, 200.0],
        high=[101.0, 201.0],
        low=[99.0, 199.0],
        close=[100.5, 200.5],
        volume=[10, 20],
    )
    bars = Yahoo._bars(res, 60)
    assert len(bars) == 1 and bars[0].v == 10


def test_ticker_does_not_return_an_expired_cached_quote(monkeypatch):
    client = Yahoo()
    client._meta["NQ=F"] = {"regularMarketPrice": 20000.0}
    client._meta_at["NQ=F"] = time.time() - 901

    def fail(*args, **kwargs):
        raise RuntimeError("network down")

    monkeypatch.setattr(client, "_chart", fail)
    assert client.ticker("NQ=F") is None


def test_ticker_can_use_a_fresh_cached_quote(monkeypatch):
    client = Yahoo()
    client._meta["NQ=F"] = {"regularMarketPrice": 20000.0}
    client._meta_at["NQ=F"] = time.time()

    def fail(*args, **kwargs):
        raise RuntimeError("network down")

    monkeypatch.setattr(client, "_chart", fail)
    assert client.ticker("NQ=F") == 20000.0
