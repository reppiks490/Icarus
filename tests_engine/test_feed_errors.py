"""The shared feed failure taxonomy and its adapter boundaries."""
from __future__ import annotations

import json
import socket
import sys
import types
import urllib.error
from pathlib import Path

import pytest

import icarus_engine.feeds as feeds
from icarus_engine.feeds import errors as fe
from icarus_engine.feeds import events as event_feeds
from icarus_engine.feeds.bars import parse_ohlcv_csv, read_text_csv
from icarus_engine.feeds.databento import Databento
from icarus_engine.feeds.events import CoinbaseTradeEvents, DatabentoContinuousEvents
from icarus_engine.feeds.fmp import FmpHistory
from icarus_engine.feeds.yahoo import Yahoo


def _fake_sdk():
    return types.SimpleNamespace(Historical=lambda key: object())


class _Response:
    def __init__(self, body: bytes):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, *args):
        return self._body


# ── taxonomy ──────────────────────────────────────────────────────────────

def test_every_code_is_reachable_from_a_default_class():
    classes = [
        fe.FeedConfigError,
        fe.FeedDependencyError,
        fe.FeedCredentialError,
        fe.FeedAuthenticationError,
        fe.FeedPermissionError,
        fe.FeedRateLimitError,
        fe.FeedHttpStatusError,
        fe.FeedTransportError,
        fe.FeedTimeoutError,
        fe.FeedResponseError,
        fe.FeedUnavailableError,
        fe.FeedIntegrityError,
        fe.FeedClosedError,
        fe.FeedFileError,
        fe.FeedDataError,
    ]
    assert {cls.default_code for cls in classes} == set(fe.CODES)
    assert fe.CODES  # not vacuous


def test_unknown_code_fails_closed():
    with pytest.raises(ValueError, match="unknown feed failure code"):
        fe.FeedError("boom", code="feed_made_up")
    with pytest.raises(ValueError, match="non-empty detail"):
        fe.FeedError("   ")


def test_failure_record_is_receipt_safe_and_grants_nothing():
    marker = object()
    exc = fe.FeedTransportError(
        "connection refused",
        provider="coinbase",
        context={"url": "https://example.invalid", "marker": marker},
    )
    record = exc.to_dict()
    assert record["schema_version"] == fe.SCHEMA == "icarus-feed-failure-v1"
    assert record["provider"] == "coinbase"
    assert record["code"] == "feed_transport"
    assert record["retryable"] is True
    assert record["authority"] == "feed_failure_only"
    assert record["execution_authorized"] is False
    assert record["production_decision_authorized"] is False
    assert record["context"]["marker"] == str(marker)
    assert json.loads(json.dumps(record)) == record
    assert str(exc) == "connection refused"


def test_native_base_classes_still_catch_the_taxonomy():
    assert issubclass(fe.FeedConfigError, ValueError)
    assert issubclass(fe.FeedCredentialError, ValueError)
    assert issubclass(fe.FeedDataError, ValueError)
    assert issubclass(fe.FeedTimeoutError, TimeoutError)
    assert issubclass(fe.FeedFileError, OSError)
    for cls in (
        fe.FeedConfigError,
        fe.FeedDependencyError,
        fe.FeedCredentialError,
        fe.FeedAuthenticationError,
        fe.FeedPermissionError,
        fe.FeedRateLimitError,
        fe.FeedHttpStatusError,
        fe.FeedTransportError,
        fe.FeedTimeoutError,
        fe.FeedResponseError,
        fe.FeedUnavailableError,
        fe.FeedIntegrityError,
        fe.FeedClosedError,
        fe.FeedDataError,
        fe.FeedFileError,
    ):
        assert issubclass(cls, fe.FeedError)
        assert issubclass(cls, RuntimeError)


# ── classification ────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("status", "cls", "retryable"),
    [
        (401, fe.FeedAuthenticationError, False),
        (403, fe.FeedPermissionError, False),
        (404, fe.FeedHttpStatusError, False),
        (429, fe.FeedRateLimitError, True),
        (503, fe.FeedHttpStatusError, True),
    ],
)
def test_http_statuses_map_to_one_code(status, cls, retryable):
    native = urllib.error.HTTPError("https://example.invalid", status, "x", {}, None)
    out = fe.classify_feed_error(native, provider="fmp")
    assert isinstance(out, cls)
    assert out.code == cls.default_code
    assert out.retryable is retryable
    assert out.context["status"] == status
    assert out.provider == "fmp"


def test_transport_timeout_and_malformed_are_distinct():
    assert isinstance(
        fe.classify_feed_error(urllib.error.URLError(ConnectionRefusedError(111, "no route"))),
        fe.FeedTransportError,
    )
    assert isinstance(
        fe.classify_feed_error(urllib.error.URLError(socket.timeout("slow"))),
        fe.FeedTimeoutError,
    )
    assert isinstance(fe.classify_feed_error(TimeoutError("slow")), fe.FeedTimeoutError)
    assert isinstance(
        fe.classify_feed_error(json.JSONDecodeError("x", "", 0)),
        fe.FeedResponseError,
    )


def test_unrecognized_failure_is_not_relabelled_as_transport():
    out = fe.classify_feed_error(KeyError("missing"), provider="yahoo")
    assert isinstance(out, fe.FeedUnavailableError)
    assert out.code == "feed_unavailable"
    assert out.provider == "yahoo"


def test_classification_preserves_an_existing_typed_error():
    original = fe.FeedDataError("bad row", provider="")
    again = fe.classify_feed_error(original, provider="fmp")
    assert again is original
    assert again.provider == "fmp"


def test_feed_failure_helper_returns_the_same_record():
    record = fe.feed_failure(ValueError("nope"), provider="kraken")
    assert record["code"] == "feed_unavailable"
    assert record["provider"] == "kraken"


# ── adapter boundaries ────────────────────────────────────────────────────

def test_http_json_transport_error_is_typed(monkeypatch):
    monkeypatch.setattr(feeds.time, "sleep", lambda _s: None)
    monkeypatch.setattr(
        feeds.urllib.request,
        "urlopen",
        lambda *a, **k: (_ for _ in ()).throw(urllib.error.URLError(ConnectionRefusedError(111, "refused"))),
    )
    with pytest.raises(fe.FeedTransportError) as caught:
        feeds.http_json("https://example.invalid/x", retries=2, provider="coinbase")
    assert caught.value.code == "feed_transport"
    assert caught.value.provider == "coinbase"
    assert caught.value.context["attempts"] == 2
    assert "GET https://example.invalid/x failed" in str(caught.value)


def test_http_json_rate_limit_is_typed(monkeypatch):
    monkeypatch.setattr(feeds.time, "sleep", lambda _s: None)
    native = urllib.error.HTTPError("https://example.invalid", 429, "slow down", {}, None)
    monkeypatch.setattr(
        feeds.urllib.request,
        "urlopen",
        lambda *a, **k: (_ for _ in ()).throw(native),
    )
    with pytest.raises(fe.FeedRateLimitError) as caught:
        feeds.http_json("https://example.invalid/x", retries=2, provider="kraken")
    assert caught.value.retryable is True
    assert caught.value.provider == "kraken"


def test_http_json_invalid_retry_count_is_configuration():
    with pytest.raises(fe.FeedConfigError):
        feeds.http_json("https://example.invalid/x", retries=0)
    with pytest.raises(fe.FeedConfigError):
        feeds.http_json("https://example.invalid/x", timeout=0)


def test_non_finite_context_stays_strict_json():
    record = fe.FeedError(
        "nope",
        context={"inf": float("inf"), "nan": float("nan"), "ok": 1.5},
    ).to_dict()
    assert record["context"] == {"inf": "inf", "nan": "nan", "ok": 1.5}
    json.dumps(record, allow_nan=False)


def test_feed_boundary_translates_and_passes_typed_errors():
    with pytest.raises(fe.FeedTransportError) as caught:
        with fe.feed_boundary("fmp"):
            raise ConnectionRefusedError(111, "refused")
    assert caught.value.provider == "fmp"

    with pytest.raises(fe.FeedConfigError) as typed:
        with fe.feed_boundary("fmp"):
            raise fe.FeedConfigError("already typed", provider="fmp")
    assert typed.value.code == "feed_configuration"


def test_invalid_granularities_fail_before_any_request():
    with pytest.raises(fe.FeedConfigError):
        feeds.Coinbase().candles("BTC-USD", 42, 0, 60)
    with pytest.raises(fe.FeedConfigError):
        feeds.Coinbase().recent("BTC-USD", 42)
    with pytest.raises(fe.FeedConfigError):
        feeds.Kraken().recent("BTC-USD", 7)
    with pytest.raises(fe.FeedConfigError):
        Yahoo().candles("NQ=F", 42, 0, 60)
    with pytest.raises(fe.FeedConfigError):
        Yahoo().recent_ex("NQ=F", 42)


def test_http_json_malformed_json_is_typed_without_retry(monkeypatch):
    monkeypatch.setattr(feeds.urllib.request, "urlopen", lambda *a, **k: _Response(b"{not json"))
    with pytest.raises(fe.FeedResponseError) as caught:
        feeds.http_json("https://example.invalid/x", provider="coinbase")
    assert caught.value.code == "feed_malformed_response"
    assert isinstance(caught.value.__cause__, json.JSONDecodeError)


def test_coinbase_malformed_product_is_typed(monkeypatch):
    monkeypatch.setattr(feeds.Coinbase, "product", lambda self, product: {})
    with pytest.raises(fe.FeedResponseError) as caught:
        feeds.Coinbase().mintick("BTC-USD")
    assert caught.value.provider == "coinbase"
    assert caught.value.context["product"] == "BTC-USD"


def test_yahoo_no_data_is_unavailable(monkeypatch):
    monkeypatch.setattr(
        Yahoo,
        "_get",
        lambda self, url, timeout=15.0, retries=3: {
            "chart": {"result": [], "error": {"code": "Not Found", "description": "No data found"}}
        },
    )
    with pytest.raises(fe.FeedUnavailableError) as caught:
        Yahoo()._chart("NQ=F", "1m")
    assert caught.value.code == "feed_unavailable"
    assert caught.value.context["symbol"] == "NQ=F"


def test_yahoo_unknown_tick_size_is_configuration():
    with pytest.raises(fe.FeedConfigError) as caught:
        Yahoo().mintick("NOT_A_REGISTERED_SYMBOL")
    assert isinstance(caught.value, ValueError)


def test_fmp_missing_credential_is_typed(monkeypatch):
    monkeypatch.delenv("FMP_API_KEY", raising=False)
    with pytest.raises(fe.FeedCredentialError) as caught:
        FmpHistory(api_key="")
    assert caught.value.code == "feed_credential_missing"
    assert caught.value.context["env"] == "FMP_API_KEY"


def test_fmp_unsupported_interval_is_configuration():
    with pytest.raises(fe.FeedConfigError):
        FmpHistory(api_key="test-key").candles("AAPL", 120, 0, 86400)


def test_csv_parser_failure_is_typed_and_still_a_value_error():
    with pytest.raises(fe.FeedDataError) as caught:
        parse_ohlcv_csv("time,open\n1700000000,10\n")
    assert isinstance(caught.value, ValueError)
    assert caught.value.provider == "local_csv"
    assert caught.value.code == "feed_data_invalid"


def test_missing_local_csv_is_typed_and_still_an_os_error(tmp_path: Path):
    missing = tmp_path / "nope.csv"
    with pytest.raises(fe.FeedFileError) as caught:
        read_text_csv(str(missing))
    assert isinstance(caught.value, OSError)
    assert caught.value.code == "feed_file_unreadable"
    assert caught.value.context["path"] == str(missing)


def test_malformed_utf16_csv_is_typed(tmp_path: Path):
    broken = tmp_path / "broken.csv"
    broken.write_bytes(b"\xff\xfe\x00")  # BOM plus a truncated code unit
    with pytest.raises(fe.FeedDataError) as caught:
        read_text_csv(str(broken))
    assert caught.value.code == "feed_data_invalid"
    assert caught.value.provider == "local_csv"


def _clear_databento_env(monkeypatch) -> None:
    monkeypatch.delenv("DATABENTO_API_KEY", raising=False)
    monkeypatch.delenv("DATABENTO_DATASET", raising=False)
    monkeypatch.delenv("DATABENTO_ROLL_RULE", raising=False)


def _databento_api(monkeypatch) -> Databento:
    _clear_databento_env(monkeypatch)
    return Databento(api_key="test-key", sdk=_fake_sdk())


def test_databento_bad_dataset_is_configuration():
    with pytest.raises(fe.FeedConfigError) as caught:
        Databento(api_key="test-key", dataset="XNAS.ITCH", sdk=_fake_sdk())
    assert caught.value.context["dataset"] == "XNAS.ITCH"


def test_databento_missing_credential_is_typed(monkeypatch):
    _clear_databento_env(monkeypatch)
    with pytest.raises(fe.FeedCredentialError) as caught:
        Databento(sdk=_fake_sdk())
    assert caught.value.code == "feed_credential_missing"


def test_databento_closed_is_typed(monkeypatch):
    adapter = _databento_api(monkeypatch)
    adapter._closed = True
    with pytest.raises(fe.FeedClosedError) as caught:
        adapter._ensure_open()
    assert caught.value.code == "feed_closed"
    assert isinstance(caught.value, RuntimeError)


def test_databento_missing_sdk_is_a_dependency_failure(monkeypatch):
    monkeypatch.setitem(sys.modules, "databento", None)
    with pytest.raises(fe.FeedDependencyError) as caught:
        Databento._load_sdk()
    assert caught.value.code == "feed_dependency_missing"


def test_coinbase_event_page_transport_is_typed(monkeypatch):
    monkeypatch.setattr(
        event_feeds.urllib.request,
        "urlopen",
        lambda *a, **k: (_ for _ in ()).throw(urllib.error.URLError(ConnectionRefusedError(111, "refused"))),
    )
    with pytest.raises(fe.FeedTransportError) as caught:
        CoinbaseTradeEvents("BTC-USD", 0.01)._page()
    assert caught.value.provider == "coinbase"
    assert caught.value.context["instrument"] == "BTC-USD"


def test_coinbase_event_bad_row_is_typed():
    with pytest.raises(fe.FeedDataError) as caught:
        event_feeds._coinbase_event(
            "BTC-USD",
            {"trade_id": 1, "time": "2026-01-01T00:00:00Z"},
            0,
            0.01,
        )
    assert caught.value.provider == "coinbase"
    assert "invalid" in str(caught.value)


def test_databento_event_bad_record_is_typed():
    feed = DatabentoContinuousEvents("NQ", 0.25, db_module=object())
    record = types.SimpleNamespace(ts_event=1, ts_recv=1, price="not-a-price", size=1, sequence=1)
    with pytest.raises(fe.FeedDataError) as caught:
        feed._record_to_event(record)
    assert caught.value.provider == "databento"


def test_databento_prepare_live_wraps_sdk_failure(monkeypatch):
    adapter = _databento_api(monkeypatch)

    def boom():
        raise RuntimeError("sdk boom")

    adapter._live_factory = boom
    with pytest.raises(fe.FeedUnavailableError, match="sdk boom") as caught:
        adapter.prepare_live(["NQ"])
    assert caught.value.provider == "databento"


def test_event_adapter_overflow_is_an_integrity_failure():
    feed = DatabentoContinuousEvents("NQ", 0.25, db_module=object())
    feed._overflow = True
    feed._error = ""
    with pytest.raises(fe.FeedIntegrityError) as caught:
        feed.drain()
    assert "queue overflow" in str(caught.value)
    assert caught.value.provider == "databento"


def test_event_adapter_missing_sdk_is_a_dependency_failure(monkeypatch):
    monkeypatch.setitem(sys.modules, "databento", None)
    feed = DatabentoContinuousEvents("NQ", 0.25)
    with pytest.raises(fe.FeedDependencyError):
        feed._db()


def test_kraken_malformed_row_is_typed(monkeypatch):
    monkeypatch.setattr(
        feeds,
        "http_json",
        lambda *a, **k: {"result": {"XBTUSD": [[1, "not-a-number"]]}},
    )
    with pytest.raises(fe.FeedDataError) as caught:
        feeds.Kraken().recent("BTC-USD", 1)
    assert caught.value.provider == "kraken"
    assert caught.value.context["product"] == "BTC-USD"


def test_yahoo_non_object_payload_is_typed(monkeypatch):
    monkeypatch.setattr(Yahoo, "_get", lambda self, url, timeout=15.0, retries=3: [])
    with pytest.raises(fe.FeedResponseError) as caught:
        Yahoo()._chart("NQ=F", "1m")
    assert caught.value.provider == "yahoo"
    assert "not an object" in str(caught.value)


def test_databento_historical_failure_is_typed():
    class BoomHistorical:
        def __init__(self):
            self.timeseries = self

        def get_range(self, **kwargs):
            raise RuntimeError("get_range boom")

    adapter = Databento(api_key="test-key", historical=BoomHistorical(), sdk=_fake_sdk())
    with pytest.raises(fe.FeedUnavailableError, match="get_range boom") as caught:
        adapter.candles("NQ", 60, 0, 1_800_000_000)
    assert caught.value.provider == "databento"


def test_databento_snapshot_live_failure_is_typed(monkeypatch):
    adapter = _databento_api(monkeypatch)
    adapter._sdk.RecordFlags = types.SimpleNamespace(F_LAST=1)

    def boom():
        raise RuntimeError("snapshot live boom")

    adapter._live_factory = boom
    with pytest.raises(fe.FeedUnavailableError, match="snapshot live boom") as caught:
        adapter.mbo_snapshot("NQ", timeout=0.01)
    assert caught.value.provider == "databento"


def test_databento_event_history_failure_is_typed():
    def boom(key):
        raise RuntimeError("sdk history boom")

    feed = DatabentoContinuousEvents(
        "NQ", 0.25, db_module=types.SimpleNamespace(Historical=boom)
    )
    with pytest.raises(fe.FeedUnavailableError, match="sdk history boom") as caught:
        feed.history(0, 1)
    assert caught.value.provider == "databento"


def test_databento_depth_events_subscribe_failure_is_typed(monkeypatch):
    adapter = _databento_api(monkeypatch)

    class BoomDepthClient:
        def add_callback(self, callback):
            pass

        def add_reconnect_callback(self, callback):
            pass

        def subscribe(self, **kwargs):
            raise RuntimeError("depth subscribe boom")

        def start(self):
            pass

        def terminate(self):
            pass

    adapter._live_factory = BoomDepthClient
    with pytest.raises(fe.FeedUnavailableError, match="depth subscribe boom") as caught:
        adapter.depth_events("NQ", schema="mbp-10")
    assert caught.value.provider == "databento"


def test_databento_stop_live_failure_is_typed(monkeypatch):
    adapter = _databento_api(monkeypatch)

    class BoomStopClient:
        def stop(self):
            raise RuntimeError("stop boom")

        def terminate(self):
            raise RuntimeError("terminate boom")

    client = BoomStopClient()
    adapter._shared_live = client
    adapter._live_started.add("NQ")
    adapter._live["NQ"] = client
    with pytest.raises(fe.FeedUnavailableError, match="stop boom") as caught:
        adapter.stop_live()
    assert caught.value.provider == "databento"


def test_databento_close_depth_failure_is_typed(monkeypatch):
    adapter = _databento_api(monkeypatch)

    class BoomStopClient:
        def stop(self):
            raise RuntimeError("depth stop boom")

        def terminate(self):
            raise RuntimeError("depth terminate boom")

    adapter._depth_live["mbp-10"] = BoomStopClient()
    adapter._depth_started.add("mbp-10")
    with pytest.raises(fe.FeedUnavailableError, match="depth stop boom") as caught:
        adapter.close()
    assert caught.value.provider == "databento"


def test_event_bar_bad_conversion_is_typed():
    raw = {
        "start_ns": "not-an-int",
        "open_ticks": 1,
        "high_ticks": 1,
        "low_ticks": 1,
        "close_ticks": 1,
        "volume": 1,
    }
    with pytest.raises(fe.FeedDataError) as caught:
        event_feeds.event_bar_to_bar(raw, 0.25)
    assert caught.value.provider == "events"
