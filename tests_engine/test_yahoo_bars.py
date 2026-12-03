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


def test_zero_and_pre_epoch_timestamps_are_rejected():
    for ts in (0, -1, 1):
        res = _payload([ts], open=[100.0], high=[101.0], low=[99.0], close=[100.5], volume=[10])
        assert Yahoo._bars(res, 60) == []


def test_hourly_bars_may_start_on_the_session_half_hour():
    ts = (1_700_000_000 // 3600) * 3600 + 1800
    res = _payload([ts], open=[100.0], high=[101.0], low=[99.0], close=[100.5], volume=[10])

    bars = Yahoo._bars(res, 3600)

    assert [b.ts for b in bars] == [ts]


def test_nonfinite_quote_and_feed_time_fail_closed(monkeypatch):
    client = Yahoo()
    payload = {
        "meta": {"regularMarketPrice": float("inf"), "regularMarketTime": "not-a-clock"},
        "timestamp": [],
        "indicators": {"quote": [{}]},
    }
    monkeypatch.setattr(client, "_chart", lambda *args, **kwargs: payload)

    assert client.ticker("NQ=F") is None
    bars, feed_time, price = client.recent_ex("NQ=F", 60)
    assert bars == [] and feed_time == 0 and price is None


def test_daily_volume_excludes_the_forming_session(monkeypatch):
    client = Yahoo()
    now = 1_700_000_000
    current = now - (now % 86400)
    previous = current - 86400
    payload = {
        "meta": {"regularMarketTime": now},
        "timestamp": [previous, current],
        "indicators": {"quote": [{
            "open": [100.0, 101.0], "high": [101.0, 102.0],
            "low": [99.0, 100.0], "close": [100.5, 101.5], "volume": [10, 20],
        }]},
    }
    monkeypatch.setattr(client, "_chart", lambda *args, **kwargs: payload)

    assert client.daily_volume("NQ=F", 2) == [(previous, 100.5, 10.0)]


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
