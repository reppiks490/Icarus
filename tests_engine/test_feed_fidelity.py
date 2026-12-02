from __future__ import annotations

import pytest

from icarus_engine.feeds.fidelity import (
    FidelityError,
    RESOLUTION_RANK,
    SCHEMA_RESOLUTION,
    fidelity_tag,
    replay_fidelity,
    require_fidelity,
    schema_fidelity,
)


def test_every_declared_schema_has_a_rank_and_a_resolution():
    assert set(SCHEMA_RESOLUTION.values()) <= set(RESOLUTION_RANK)
    assert fidelity_tag("ohlcv-1d")["resolution"] == "bars_daily"
    assert fidelity_tag("OHLCV-1S")["resolution"] == "bars_1s"      # case-insensitive
    assert fidelity_tag("mbp-10")["resolution"] == "l2_book"
    assert fidelity_tag("mbo")["resolution"] == "l3_book"


def test_simulation_fidelity_never_exceeds_the_data():
    assert fidelity_tag("mbo", "queue_position")["supported"] is True
    assert fidelity_tag("mbo", "book_pressure")["supported"] is True
    assert fidelity_tag("mbo", "adverse_selection")["supported"] is True
    assert fidelity_tag("mbp-10", "book_pressure")["supported"] is True
    assert fidelity_tag("mbp-10", "queue_position")["supported"] is False
    assert fidelity_tag("mbp-10", "adverse_selection")["supported"] is False
    assert fidelity_tag("trades", "trade_flow_slippage")["supported"] is True
    assert fidelity_tag("ohlcv-1m", "trade_flow_slippage")["supported"] is False
    assert fidelity_tag("ohlcv-1m", "intrabar_stop_target")["supported"] is False
    assert fidelity_tag("ohlcv-1s", "intrabar_stop_target")["supported"] is True
    assert fidelity_tag("ohlcv-1s", "trade_flow_slippage")["supported"] is False
    assert fidelity_tag("aggregate_trades", "intrabar_path")["supported"] is True
    assert fidelity_tag("aggregate_trades", "trade_flow_slippage")["supported"] is True
    assert fidelity_tag("aggregate_trades", "queue_position")["supported"] is False
    assert fidelity_tag("ohlcv-1d", "close_only_backtest")["supported"] is True


def test_replay_fidelity_never_claims_sub_bar_timing_and_names_its_path_model():
    tag = replay_fidelity(5, [1, 5])
    assert tag["resolution"] == "bars_intraday"
    assert tag["finest_source_minutes"] == 1 and tag["sub_bar_steps"] is True
    assert tag["intrabar_path"] == "assumed_ohlc_legs"
    assert tag["capabilities"]["sub_bar_timing"] is False
    assert tag["supported_simulations"]["close_only_backtest"] is True
    assert tag["supported_simulations"]["intrabar_stop_target"] is False
    daily = replay_fidelity(1440, [1440])
    assert daily["resolution"] == "bars_daily" and daily["sub_bar_steps"] is False
    assert require_fidelity(tag["schema"], "close_only_backtest")["supported"] is True
    with pytest.raises(FidelityError):
        replay_fidelity(0, [1])
    with pytest.raises(FidelityError):
        replay_fidelity(5, [])
    with pytest.raises(FidelityError):
        replay_fidelity(5.5, [1])
    with pytest.raises(FidelityError):
        replay_fidelity(5, [1.5])
    with pytest.raises(FidelityError):
        replay_fidelity(5, [15])
    with pytest.raises(FidelityError):
        replay_fidelity(True, [1])
    with pytest.raises(FidelityError):
        replay_fidelity(5, [True])
    with pytest.raises(FidelityError):
        replay_fidelity(5, [3])
    with pytest.raises(FidelityError):
        replay_fidelity(5, [2, 3])


def test_a_resolution_can_be_tagged_without_inventing_a_schema():
    from icarus_engine.feeds.fidelity import FidelityError

    tag = fidelity_tag("bars_intraday")
    assert tag["schema"] == "bars_intraday" and tag["resolution"] == "bars_intraday"
    assert fidelity_tag("bars_daily", "close_only_backtest")["supported"] is True
    with pytest.raises(FidelityError):
        fidelity_tag("bars_15m")


def test_a_large_csv_with_a_corrupt_tail_is_not_advertised_or_served(tmp_path):
    from icarus_engine.feeds.bars import HistoryHub, find_history

    history = tmp_path / "history"
    history.mkdir()
    rows = ["ts,open,high,low,close,volume"]
    base = 1759500000
    for index in range(4200):  # > 64 KiB once written
        rows.append(f"{base + 60 * index},100,101,99,100.5,10")
    rows.append(f"{base + 60 * 4200},not,a,bar,,")
    path = history / "NQ_1m.csv"
    path.write_text("\n".join(rows) + "\n")
    assert path.stat().st_size > 64 * 1024

    hub = HistoryHub(str(tmp_path))
    caps = hub.capabilities("NQ")
    assert caps["status"] == "UNAVAILABLE"
    assert caps["granularities_minutes"] == []
    assert find_history(str(tmp_path), "NQ", 1) == (None, None)
    assert hub._feed("NQ")._bars == []


def test_capabilities_are_orthogonal_and_can_be_limited_to_a_provider():
    aggregate = fidelity_tag("aggregate_trades")["capabilities"]
    assert aggregate == {
        "sub_bar_timing": True,
        "trade_prints": True,
        "book_depth": False,
        "order_ids": False,
    }
    limited = schema_fidelity(["trades", "mbp-10"])
    assert set(limited) == {"trades", "mbp-10"}
    assert "aggregate_trades" not in limited
    assert set(schema_fidelity("mbo")) == {"mbo"}          # one schema, not its characters


def test_file_history_hub_reports_measured_granularity(tmp_path):
    from icarus_engine.feeds.bars import HistoryHub

    history = tmp_path / "history"
    history.mkdir()
    (history / "NQ_20m.csv").write_text(
        "ts,open,high,low,close,volume\n1759500000,1,1,1,1,1\n"
    )
    caps = HistoryHub(str(tmp_path)).capabilities()
    assert caps["status"] == "ACTIVE"
    assert caps["network"] is False
    assert caps["interpolated_ticks"] is False
    assert caps["bar_only"] is True
    assert caps["granularities_minutes"] == [20]
    assert caps["resolution"] == "bars_intraday"
    assert caps["capabilities"]["sub_bar_timing"] is False
    assert caps["capabilities"]["trade_prints"] is False
    assert caps["capabilities"]["book_depth"] is False
    assert "schemas" not in caps        # no vendor schema is invented
    assert "ohlcv-1m" not in repr(caps)  # a 20m corpus never claims 1m data
    assert caps["attests"].startswith("parsed local files")   # measured, not merely declared


def test_file_history_hub_daily_corpus_is_daily(tmp_path):
    from icarus_engine.feeds.bars import HistoryHub

    history = tmp_path / "history"
    history.mkdir()
    (history / "NQ_1440m.csv").write_text(
        "ts,open,high,low,close,volume\n1759500000,1,1,1,1,1\n"
    )
    caps = HistoryHub(str(tmp_path)).capabilities()
    assert caps["status"] == "ACTIVE"
    assert caps["resolution"] == "bars_daily"
    assert caps["finest_granularity_minutes"] == 1440


def test_file_history_hub_ignores_header_only_and_invalid_files(tmp_path):
    from icarus_engine.feeds.bars import HistoryHub

    history = tmp_path / "history"
    history.mkdir()
    (history / "NQ_20m.csv").write_text("ts,open,high,low,close,volume\n")
    (history / "NQ_0m.csv").write_text("ts,open,high,low,close,volume\n1759500000,1,1,1,1,1\n")
    caps = HistoryHub(str(tmp_path)).capabilities()
    assert caps["status"] == "UNAVAILABLE"
    assert caps["resolution"] is None
    assert caps["capabilities"] == {}
    assert caps["granularities_minutes"] == []


def test_header_only_finer_file_does_not_shadow_valid_coarser(tmp_path):
    from icarus_engine.feeds.bars import HistoryHub

    history = tmp_path / "history"
    history.mkdir()
    (history / "NQ_1m.csv").write_text("ts,open,high,low,close,volume\n")
    (history / "NQ_20m.csv").write_text(
        "ts,open,high,low,close,volume\n1759500000,1,1,1,1,1\n"
    )
    hub = HistoryHub(str(tmp_path))
    caps = hub.capabilities()
    assert caps["status"] == "ACTIVE"
    assert caps["granularities_minutes"] == [20]
    feed = hub._feed("NQ")
    assert feed._bars and feed._path.endswith("NQ_20m.csv")


def test_garbage_rows_are_not_available(tmp_path):
    from icarus_engine.feeds.bars import HistoryHub

    history = tmp_path / "history"
    history.mkdir()
    (history / "NQ_20m.csv").write_text(
        "ts,open,high,low,close,volume\ngarbage,not,a,bar\n"
    )
    hub = HistoryHub(str(tmp_path))
    assert hub.capabilities()["status"] == "UNAVAILABLE"
    assert hub._feed("NQ")._bars == []


def test_truncated_file_does_not_keep_serving_stale_bars(tmp_path):
    from icarus_engine.feeds.bars import HistoryHub

    history = tmp_path / "history"
    history.mkdir()
    path = history / "NQ_20m.csv"
    path.write_text("ts,open,high,low,close,volume\n1759500000,1,1,1,1,1\n")
    hub = HistoryHub(str(tmp_path))
    assert hub._feed("NQ")._bars
    path.write_text("ts,open,high,low,close,volume\n")
    assert hub.capabilities()["status"] == "UNAVAILABLE"
    assert hub._feed("NQ")._bars == []


def test_file_history_hub_is_unavailable_without_files(tmp_path):
    from icarus_engine.feeds.bars import HistoryHub

    caps = HistoryHub(str(tmp_path)).capabilities()
    assert caps["status"] == "UNAVAILABLE"
    assert caps["resolution"] is None
    assert caps["capabilities"] == {}
    assert caps["granularities_minutes"] == []


def test_schema_fidelity_covers_every_declared_schema():
    tags = schema_fidelity()
    assert set(tags) == set(SCHEMA_RESOLUTION)
    assert all(tag["schema"] == key and tag["resolution"] in RESOLUTION_RANK for key, tag in tags.items())
    assert tags["mbo"]["resolution_rank"] > tags["ohlcv-1m"]["resolution_rank"]


def test_unknown_schema_or_feature_fails_closed():
    with pytest.raises(FidelityError):
        fidelity_tag("not-a-schema")
    with pytest.raises(FidelityError):
        fidelity_tag("")
    with pytest.raises(FidelityError):
        fidelity_tag("ohlcv-1m", "not-a-simulation")
    with pytest.raises(FidelityError):
        require_fidelity("ohlcv-1m", "queue_position")


def test_bar_capability_builder_classifies_from_the_finest_declared_bar():
    from icarus_engine.feeds.fidelity import bar_capabilities

    intraday = bar_capabilities("demo", [60, 86400], transport="https_json", status="DECLARED")
    assert intraday["resolution"] == "bars_intraday"
    assert intraday["granularities_minutes"] == [1, 1440]
    assert intraday["finest_granularity_minutes"] == 1
    assert intraday["capabilities"] == {
        "sub_bar_timing": False, "trade_prints": False, "book_depth": False, "order_ids": False,
    }
    assert "schemas" not in intraday and "schema_fidelity" not in intraday

    daily = bar_capabilities("demo", [86400, 604800], transport="local_csv", status="ACTIVE", network=False)
    assert daily["resolution"] == "bars_daily" and daily["network"] is False
    assert daily["finest_granularity_minutes"] == 1440

    empty = bar_capabilities("demo", [], transport="local_csv", status="UNAVAILABLE", network=False)
    assert empty["resolution"] is None and empty["capabilities"] == {}
    assert empty["granularities_minutes"] == [] and empty["status"] == "UNAVAILABLE"


def test_bar_capability_builder_rejects_non_minute_granularities():
    from icarus_engine.feeds.fidelity import bar_capabilities

    for bad in (0, -60, 90, 61):
        with pytest.raises(FidelityError):
            bar_capabilities("demo", [bad], transport="https_json", status="DECLARED")


def test_every_bar_adapter_declares_bar_only_capabilities_without_a_request():
    from icarus_engine.feeds import Coinbase, Kraken
    from icarus_engine.feeds.fmp import FmpHistory
    from icarus_engine.feeds.yahoo import Yahoo

    declarations = {
        "yahoo": Yahoo().capabilities(),
        "coinbase": Coinbase().capabilities(),
        "kraken": Kraken().capabilities(),
        "fmp": FmpHistory.capabilities(),          # no key needed to state the interval table
    }
    for provider, caps in declarations.items():
        assert caps["provider"] == provider
        assert caps["status"] == "DECLARED"
        assert caps["bar_only"] is True and caps["network"] is True
        assert caps["interpolated_ticks"] is False
        assert caps["resolution"] == "bars_intraday"
        assert caps["capabilities"] == {
            "sub_bar_timing": False, "trade_prints": False, "book_depth": False, "order_ids": False,
        }
        assert caps["granularities_minutes"] == sorted(caps["granularities_minutes"])
        assert caps["granularities_minutes"][0] == 1
        assert "schemas" not in caps
    assert declarations["fmp"]["requires_configuration"] == ["FMP_API_KEY"]
    assert "requires_configuration" not in declarations["yahoo"]
    assert declarations["yahoo"]["delay"] == "measured_10_minutes"
    assert declarations["kraken"]["granularities_minutes"][-1] == 21600


def test_find_history_ignores_header_only_and_unparsable_files(tmp_path):
    from icarus_engine.feeds.bars import find_history

    history = tmp_path / "history"
    history.mkdir()
    (history / "NQ_1m.csv").write_text("ts,open,high,low,close,volume\n")
    (history / "NQ_20m.csv").write_text("ts,open,high,low,close,volume\n1759500000,1,1,1,1,1\n")
    path, minutes = find_history(str(tmp_path), "NQ", 20)
    assert minutes == 20 and path.endswith("NQ_20m.csv")

    (history / "NQ_20m.csv").write_text("ts,open,high,low,close,volume\n")
    assert find_history(str(tmp_path), "NQ", 20) == (None, None)


def test_fidelity_cli_reports_support_and_fails_closed_on_excess(tmp_path, monkeypatch, capsys):
    import json

    from icarus_engine.cli import main

    assert main(["fidelity", "--schema", "mbo", "--simulation", "queue_position"]) == 0
    ok = json.loads(capsys.readouterr().out)
    assert ok["supported_by_schema"] == {"mbo": True} and ok["unsupported"] == []

    assert main(["fidelity", "--schema", "ohlcv-1m", "--simulation", "book_pressure"]) == 1
    bad = json.loads(capsys.readouterr().out)
    assert bad["unsupported"] == ["ohlcv-1m"] and bad["requirements"] == {"book_depth": True}

    assert main(["fidelity", "--schema", "not-a-schema"]) == 2
    assert json.loads(capsys.readouterr().out)["ok"] is False
    assert main(["fidelity", "--simulation", "not-a-feature"]) == 2
    assert json.loads(capsys.readouterr().out)["ok"] is False

    assert main(["fidelity"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert set(listed["schemas"]) == set(SCHEMA_RESOLUTION)
    assert "book_pressure" in listed["simulation_features"]

    monkeypatch.delenv("ICARUS_HOME", raising=False)
    monkeypatch.chdir(tmp_path)
    assert main(["fidelity", "--feed", "file"]) == 1          # no corpus here
    assert json.loads(capsys.readouterr().out)["status"] == "UNAVAILABLE"
    assert main(["fidelity", "--feed", "yahoo"]) == 0
    declared = json.loads(capsys.readouterr().out)
    assert declared["provider"] == "yahoo" and declared["resolution"] == "bars_intraday"


def test_capability_declarations_do_not_touch_the_network(monkeypatch):
    import icarus_engine.feeds as feeds_module
    from icarus_engine.feeds import Coinbase, Kraken
    from icarus_engine.feeds.fmp import FmpHistory
    from icarus_engine.feeds.yahoo import Yahoo

    def refuse(*args, **kwargs):
        raise AssertionError("a capability declaration must not perform I/O")

    monkeypatch.setattr(feeds_module, "http_json", refuse)
    monkeypatch.setattr("urllib.request.urlopen", refuse)
    declarations = (Yahoo().capabilities(), Coinbase().capabilities(),
                    Kraken().capabilities(), FmpHistory.capabilities())
    assert all(caps["status"] == "DECLARED" for caps in declarations)
    assert all(caps["kind"] == "bar_only" for caps in declarations)


def test_fractional_granularities_are_rejected_not_truncated():
    from icarus_engine.feeds.fidelity import bar_capabilities

    with pytest.raises(FidelityError):
        bar_capabilities("demo", [60.5], transport="https_json", status="DECLARED")


def test_require_fidelity_returns_the_supported_tag_and_names_the_gap():
    tag = require_fidelity("mbo", "queue_position")
    assert tag["supported"] is True and tag["exceeds_resolution"] is False
    with pytest.raises(FidelityError) as excinfo:
        require_fidelity("ohlcv-1d", "book_pressure")
    message = str(excinfo.value)
    assert "book_depth" in message and "bars_daily" in message


def test_history_hub_capabilities_can_be_scoped_to_one_symbol(tmp_path):
    from icarus_engine.feeds.bars import HistoryHub

    history = tmp_path / "history"
    history.mkdir()
    (history / "NQ_20m.csv").write_text("ts,open,high,low,close,volume\n1759500000,1,1,1,1,1\n")
    (history / "ES_5m.csv").write_text("ts,open,high,low,close,volume\n1759500000,2,2,2,2,2\n")
    hub = HistoryHub(str(tmp_path))

    corpus = hub.capabilities()
    assert corpus["scope"] == "corpus" and corpus["symbols"] == ["ES", "NQ"]
    assert corpus["finest_granularity_minutes"] == 5

    nq = hub.capabilities("NQ")
    assert nq["scope"] == "symbol" and nq["symbols"] == ["NQ"]
    assert nq["granularities_minutes"] == [20]
    assert nq["status"] == "ACTIVE"

    missing = hub.capabilities("BTC")
    assert missing["status"] == "UNAVAILABLE"
    assert missing["resolution"] is None and missing["symbols"] == []


def test_a_fifo_named_like_a_csv_is_never_opened(tmp_path):
    import os

    if not hasattr(os, "mkfifo"):
        pytest.skip("mkfifo is unavailable on this platform")
    from icarus_engine.feeds.bars import HistoryHub, find_history

    history = tmp_path / "history"
    history.mkdir()
    os.mkfifo(history / "NQ_1m.csv")
    (history / "NQ_20m.csv").write_text("ts,open,high,low,close,volume\n1759500000,1,1,1,1,1\n")

    hub = HistoryHub(str(tmp_path))
    assert hub.capabilities("NQ")["granularities_minutes"] == [20]
    assert find_history(str(tmp_path), "NQ", 20)[1] == 20


def test_go_live_tape_gate_rejects_a_header_only_history(tmp_path):
    from icarus_engine import golive

    history = tmp_path / "history"
    history.mkdir()
    (history / "NQ_1m.csv").write_text("ts,open,high,low,close,volume\n")
    report = golive.from_status(
        {"assets": [{"symbol": "NQ", "price": None, "bar_index": -1}], "now": 1_800_000_000},
        feed="file", env={}, base_dir=str(tmp_path),
    )
    tape = next(g for g in report["gates"] if g["id"] == "tape")
    assert tape["ok"] is False
    assert "no usable NQ CSV" in tape["detail"]
