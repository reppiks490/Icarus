import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.client import IncompleteRead
from io import BytesIO
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest

from icarus_engine.assets import REGISTRY
from icarus_engine.feeds import yahoo
from icarus_engine.paper_workspaces import SharedFeed
from icarus_engine.runtime import Journal, Portfolio


class _Response:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def geturl(self):
        return "https://query1.finance.yahoo.com/test"

    def read(self, _limit):
        return json.dumps({"ok": True}).encode()


def test_shared_client_paces_concurrent_request_starts(monkeypatch):
    interval = 0.04
    client = yahoo.Yahoo(min_interval=interval)
    starts = []
    starts_lock = threading.Lock()

    def fake_urlopen(_request, timeout):
        with starts_lock:
            starts.append(time.monotonic())
        return _Response()

    monkeypatch.setattr(yahoo.urllib.request, "urlopen", fake_urlopen)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda n: client._get(f"https://example.test/{n}"), range(8)))

    assert all(result == {"ok": True} for result in results)
    assert len(starts) == 8
    gaps = [later - earlier for earlier, later in zip(starts, starts[1:])]
    assert min(gaps) >= interval * 0.75


_NOW = int(datetime(2026, 12, 30, 16, tzinfo=timezone.utc).timestamp())


def _chart_payload(market_time, stamps=()):
    return {
        "meta": {"symbol": "NQ=F", "regularMarketTime": market_time, "regularMarketPrice": 105},
        "timestamp": list(stamps),
        "indicators": {"quote": [{key: [value] * len(stamps) for key, value in
                                 {"open": 100, "high": 106, "low": 99, "close": 105, "volume": 12}.items()}]},
    }


class _ChartResponse(_Response):
    def __init__(self, result):
        self.result = result

    def read(self, _limit):
        return json.dumps({"chart": {"result": [self.result], "error": None}}).encode()


def _rejected_range(request):
    payload = {"chart": {"result": None, "error": {
        "code": "Unprocessable Entity",
        "description": "Only 8 days worth of 1m granularity data are allowed to be fetched per request.",
    }}}
    return HTTPError(request.full_url, 422, "Unprocessable Entity", {}, BytesIO(json.dumps(payload).encode()))


@pytest.mark.parametrize("truncated_error", [False, True])
def test_recent_uses_named_range_once_after_yahoo_rejects_explicit_range(monkeypatch, truncated_error):
    client = yahoo.Yahoo(min_interval=0)
    monkeypatch.setattr(yahoo.time, "time", lambda: _NOW)
    monkeypatch.setattr(yahoo.time, "sleep", lambda _: pytest.fail("422 should not retry the same request"))
    feed_time = _NOW - 600
    requests = []

    def open_chart(request, timeout):
        query = parse_qs(urlsplit(request.full_url).query)
        requests.append(query)
        if "period1" in query:
            error = _rejected_range(request)
            if truncated_error:
                def incomplete(_limit):
                    raise IncompleteRead(b'{"chart":')

                monkeypatch.setattr(error, "read", incomplete)
            raise error
        assert query["range"] == ["7d"]
        return _ChartResponse(_chart_payload(feed_time, (_NOW - 7200, feed_time - 60, feed_time)))

    monkeypatch.setattr(yahoo.urllib.request, "urlopen", open_chart)
    bars, observed, _ = client.recent_ex("NQ=F", since_ts=_NOW - 1800)
    assert [bar.ts for bar in bars] == [feed_time - 60, feed_time]
    assert observed == feed_time
    assert len(requests) == 2


def test_history_recovers_week_after_yahoo_rejects_one_minute_pages(monkeypatch):
    client = yahoo.Yahoo(min_interval=0)
    monkeypatch.setattr(yahoo.time, "time", lambda: _NOW)
    monkeypatch.setattr(yahoo.time, "sleep", lambda _: pytest.fail("422 should not retry the same request"))
    start, end = _NOW - 14 * 86400, _NOW - 60
    fetched_ranges = []
    retained, recovered = start + 60, end - 60

    def open_chart(request, timeout):
        query = parse_qs(urlsplit(request.full_url).query)
        if query.get("range") == ["7d"]:
            fetched_ranges.append(query["range"][0])
            return _ChartResponse(_chart_payload(_NOW, (recovered, end)))
        if int(query["period1"][0]) == start:
            return _ChartResponse(_chart_payload(_NOW, (retained,)))
        raise _rejected_range(request)

    monkeypatch.setattr(yahoo.urllib.request, "urlopen", open_chart)
    assert [bar.ts for bar in client.candles("NQ=F", 60, start, end)] == [retained, recovered]
    assert fetched_ranges == ["7d"]


def test_recent_surfaces_yahoo_reason_when_named_range_also_returns_422(monkeypatch):
    client = yahoo.Yahoo(min_interval=0)
    monkeypatch.setattr(yahoo.time, "time", lambda: _NOW)
    monkeypatch.setattr(yahoo.time, "sleep", lambda _: pytest.fail("422 should not retry the same request"))
    requests = []

    def open_chart(request, timeout):
        requests.append(parse_qs(urlsplit(request.full_url).query))
        raise _rejected_range(request)

    monkeypatch.setattr(yahoo.urllib.request, "urlopen", open_chart)
    with pytest.raises(RuntimeError, match=r"HTTP 422.*Only 8 days"):
        client.recent_ex("NQ=F", since_ts=_NOW - 1800)
    assert len(requests) == 2
    assert requests[-1]["range"] == ["7d"]


def test_history_recovers_empty_recent_pages_once_and_preserves_bounds(monkeypatch):
    client = yahoo.Yahoo()
    monkeypatch.setattr(yahoo.time, "time", lambda: _NOW)
    start, end = _NOW - 14 * 86400, _NOW - 60
    old, recovered = start + 60, _NOW - 120
    calls = []

    def chart(symbol, interval, **params):
        assert (symbol, interval) == ("NQ=F", "1m")
        calls.append(params)
        if params.get("range") == "7d":
            return _chart_payload(_NOW, (start - 60, old, recovered, end))
        return _chart_payload(_NOW, (old,)) if params["period1"] == start else _chart_payload(_NOW)

    monkeypatch.setattr(client, "_chart", chart)
    assert [bar.ts for bar in client.candles("NQ=F", 60, start, end)] == [old, recovered]
    assert calls.count({"range": "7d"}) == 1


def test_history_keeps_successful_pages_if_supplemental_range_fails(monkeypatch):
    client = yahoo.Yahoo()
    monkeypatch.setattr(yahoo.time, "time", lambda: _NOW)
    start = _NOW - 14 * 86400

    def chart(symbol, interval, **params):
        if params.get("range") == "7d":
            raise RuntimeError("temporary Yahoo failure")
        return _chart_payload(_NOW, (start,)) if params["period1"] == start else _chart_payload(_NOW)

    monkeypatch.setattr(client, "_chart", chart)
    assert [bar.ts for bar in client.candles("NQ=F", 60, start, _NOW)] == [start]


@pytest.mark.parametrize("since", [None, _NOW - 1800, _NOW - 20 * 86400])
def test_recent_recovers_one_minute_bars_with_their_actual_clock(monkeypatch, since):
    client = yahoo.Yahoo()
    monkeypatch.setattr(yahoo.time, "time", lambda: _NOW)
    feed_time = _NOW - 600
    calls = []

    def chart(symbol, interval, **params):
        assert (symbol, interval) == ("NQ=F", "1m")
        calls.append(params)
        if params.get("range") == "7d":
            return _chart_payload(feed_time, (feed_time - 60, feed_time))
        assert params.get("period1", _NOW) >= _NOW - 7 * 86400
        return _chart_payload(_NOW)

    monkeypatch.setattr(client, "_chart", chart)
    bars, observed, price = client.recent_ex("NQ=F", since_ts=since)
    assert [bar.ts for bar in bars] == [feed_time - 60, feed_time]
    assert observed == feed_time
    assert price == 105
    if since == _NOW - 20 * 86400:
        assert calls == [{"range": "7d"}]


@pytest.mark.parametrize("primary_stamp", [_NOW - 3600, _NOW - 600])
def test_recent_recovers_when_primary_has_no_usable_closed_bar(monkeypatch, primary_stamp):
    client = yahoo.Yahoo()
    monkeypatch.setattr(yahoo.time, "time", lambda: _NOW)
    feed_time = _NOW - 600

    def chart(symbol, interval, **params):
        stamps = (feed_time - 60,) if params.get("range") == "7d" else (primary_stamp,)
        return _chart_payload(feed_time, stamps)

    monkeypatch.setattr(client, "_chart", chart)
    bars, _, _ = client.recent_ex("NQ=F", since_ts=_NOW - 1800)
    assert [bar.ts for bar in bars] == [feed_time - 60]


@pytest.mark.parametrize("wrapped", [False, True])
def test_yahoo_poll_keeps_empty_and_stale_responses_degraded(tmp_path, monkeypatch, wrapped):
    client = yahoo.Yahoo()
    feed = SharedFeed(client) if wrapped else client
    monkeypatch.setattr(yahoo.time, "time", lambda: _NOW)
    monkeypatch.delenv("ICARUS_FEED", raising=False)
    stale = _NOW - 3600
    responses = iter([
        ([], _NOW - 600, 105),
        (client._bars(_chart_payload(stale, (stale - 60,))), stale, 105),
        (client._bars(_chart_payload(_NOW - 600, (_NOW - 660,))), _NOW - 600, 105),
    ])
    monkeypatch.setattr(client, "recent_ex", lambda *_args, **_kwargs: next(responses))
    journal = Journal(":memory:")
    try:
        portfolio = Portfolio(journal, str(tmp_path), feeds={"yahoo": feed})
        portfolio.pts_ref_price = 100
        runner = portfolio.add_asset(REGISTRY["NQ"], start=False)
        runner.poll()
        assert "no usable" in runner.feed_error
        assert runner.last_poll_ok == 0
        if wrapped:
            feed._short_cache.clear()
        runner.poll()
        assert "stale" in runner.feed_error
        assert runner.last_poll_ok == 0
        assert runner.feed_time == stale
        if wrapped:
            feed._short_cache.clear()
        runner.poll()
        assert runner.last_poll_ok == _NOW
        assert runner.feed_error == ""
    finally:
        journal.close()
