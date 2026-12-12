"""Capacity and deduplication contracts for the chronological feed path."""
import pytest

from icarus_engine.feeds.databento import Databento, TradeTick


@pytest.mark.parametrize("schema", ["trades", "mbo", "mbp-10"])
def test_full_buffer_evicts_only_oldest_key(schema, monkeypatch):
    feed = Databento(api_key="offline", sdk=object(), historical=object(),
                     max_trades=1000, max_depth=1000)
    if schema == "trades":
        key_name = "_trade_key"
        buffer = feed._trades["ES=F"]

        def append(index):
            tick = TradeTick(index, index, 1.0, 1, sequence=index, ts_recv_ns=index)
            return feed._append_trade_locked("ES=F", tick)
    else:
        key_name = "_depth_key"
        buffer = feed._depth[("ES=F", schema)]

        def append(index):
            return feed._append_depth_locked("ES=F", {
                "schema": schema, "ts_recv_ns": index, "ts_event_ns": index, "sequence": index,
            })

    key = getattr(feed, key_name)
    key_calls = 0

    def counted(record):
        nonlocal key_calls
        key_calls += 1
        return key(record)

    with feed._lock:
        for index in range(1000):
            assert append(index)
        monkeypatch.setattr(feed, key_name, counted)
        assert append(1000)
        assert key_calls <= 2
        assert len(buffer) == 1000
        assert not append(1000)
        # The evicted key is free, but replay outside retention still cannot displace newer data.
        assert not append(0)
        assert not append(1)
        assert append(1001)
        if schema == "trades":
            assert [item.sequence for item in buffer] == list(range(2, 1002))
        else:
            assert [item["sequence"] for item in buffer] == list(range(2, 1002))

def test_depth_readers_cannot_mutate_retained_records(monkeypatch):
    feed = Databento(api_key="offline", sdk=object(), historical=object())
    monkeypatch.setattr(feed, "_prepare_depth_live", lambda *args: None)
    symbol = "ES=F"
    schema = "mbp-10"
    row = {"schema": schema, "sequence": 1, "ts_recv_ns": 10, "levels": [{"bid_sz": 2}]}
    with feed._lock:
        assert feed._append_depth_locked(symbol, row)
        feed._depth_ready[(symbol, schema)].set()
    observed = feed.depth_events(symbol, schema=schema, limit=1)[0]
    observed["sequence"] = 8
    observed["levels"][0]["bid_sz"] = 100
    fresh = feed.depth_events(symbol, schema=schema, limit=1)[0]
    assert fresh["sequence"] == 1
    assert fresh["levels"] == [{"bid_sz": 2}]
