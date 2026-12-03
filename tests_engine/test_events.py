import pytest

# Grok (xAI) — 2026-09-22.
from icarus_engine.events.calendar import event_features, event_features_asof, fomc_days, load_event_csv, seed_events
from icarus_engine.events.candidate import annotate_bar
from icarus_engine.strategy.inputs import Inputs
from icarus_engine.trainers.dataset import attach_labels

FOMC_2026_09_16 = 1789581600  # 2026-09-16 18:00 UTC


def test_fomc_seed_matches_engine_inputs():
    days = set(fomc_days())
    engine = {s.strip() for s in Inputs().fomc_dates.split(",") if s.strip()}
    assert days == engine
    assert "2026-10-28" in days and "2026-11-04" not in days


def test_fomc_seed_hits_sept_2026():
    ev = seed_events()
    assert any(e["kind"] == "fomc" for e in ev)
    feat = event_features(FOMC_2026_09_16, ev, "NQ")
    assert feat["fomc"] == 1 and feat["any_macro"] == 1


def test_quiet_day_has_no_fomc():
    ev = seed_events()
    feat = event_features(1700000000, ev, "NQ")
    assert feat["fomc"] == 0 and feat["event_n"] == 0


def test_owner_csv(tmp_path):
    p = tmp_path / "macro.csv"
    p.write_text("ts_or_date,name,kind,scope,surprise\n2026-10-15,CPI,cpi,equity,0.2\n")
    rows = load_event_csv(p)
    assert rows[0]["kind"] == "cpi" and rows[0]["surprise"] == 0.2


def test_owner_csv_preserves_an_explicit_iso_clock(tmp_path):
    p = tmp_path / "macro.csv"
    p.write_text("ts,name,kind,scope\n2026-10-15T08:30:00Z,CPI,cpi,equity\n", encoding="utf-8")
    row = load_event_csv(p)[0]
    from datetime import datetime, timezone
    assert datetime.fromtimestamp(row["ts"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") == "2026-10-15T08:30:00Z"
    assert row["time_precision"] == "timestamp"


def test_date_only_event_is_not_admitted_before_its_release(tmp_path):
    p = tmp_path / "macro.csv"
    p.write_text("ts,name,kind,scope\n2026-10-15,CPI,cpi,equity\n", encoding="utf-8")
    row = load_event_csv(p)[0]
    from datetime import datetime, timezone
    assert datetime.fromtimestamp(row["ts"], timezone.utc).hour == 23
    assert row["time_precision"] == "date"


def test_compact_and_slash_dates_are_not_1970_epochs(tmp_path):
    from datetime import datetime, timezone
    for raw in ("20261015", "10/15/2026", "15.10.2026"):
        p = tmp_path / f"macro-{raw.replace('/', '-').replace('.', '-')}.csv"
        p.write_text(f"ts,name,kind,scope\n{raw},CPI,cpi,equity\n", encoding="utf-8")
        row = load_event_csv(p)[0]
        assert datetime.fromtimestamp(row["ts"], timezone.utc).strftime("%Y-%m-%d") == "2026-10-15"
        assert row["time_precision"] == "date"


def test_naive_iso_clock_is_preserved_as_utc(tmp_path):
    p = tmp_path / "macro.csv"
    p.write_text("ts,name,kind,scope\n2026-10-15T08:30:00,CPI,cpi,equity\n", encoding="utf-8")
    row = load_event_csv(p)[0]
    from datetime import datetime, timezone
    assert datetime.fromtimestamp(row["ts"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") == "2026-10-15T08:30:00Z"
    assert row["time_precision"] == "timestamp"


def test_scope_excludes_an_unrelated_ticker():
    ts = 1_700_000_000
    aapl = [{"ts": ts, "name": "AAPL earnings", "kind": "earnings", "scope": "AAPL", "surprise": 2.0}]
    assert event_features_asof(ts, aapl, "NQ")["earnings"] == 0
    assert event_features_asof(ts, aapl, "AAPL")["earnings"] == 1
    equity = [{"ts": ts, "name": "CPI", "kind": "cpi", "scope": "equity", "surprise": 0.2}]
    assert event_features_asof(ts, equity, "NQ")["cpi"] == 1
    assert event_features_asof(ts, equity, "UNREGISTERED")["cpi"] == 0
    by_sector = {"BTC": "crypto", "ZN": "rates", "CL": "energy", "6E": "dollar"}
    for asset, sector in by_sector.items():
        event = [{"ts": ts, "name": sector, "kind": "cpi", "scope": sector}]
        assert event_features_asof(ts, event, asset)["cpi"] == 1
        assert event_features_asof(ts, equity, asset)["cpi"] == 0


def test_annotate_bar_keeps_ohlc():
    ev = seed_events()
    bar = {"ts": FOMC_2026_09_16, "open": 1, "high": 2, "low": 1, "close": 1.5,
           "tide_long": 1, "tide_short": 0}
    out = annotate_bar(bar, ev, asset="NQ")
    assert out["close"] == 1.5 and out["events"]["fomc"] == 1 and out["micro"]["tide"] == 1


def test_trainer_labels_apply_asset_scope():
    ts = 1_700_000_000
    bars = [{"ts": ts + i * 60, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0 + i}
            for i in range(4)]
    event = [{"ts": ts, "name": "AAPL CPI", "kind": "cpi", "scope": "AAPL"}]
    nq = attach_labels(bars, "clock_minutes", events=event, asset="NQ")
    aapl = attach_labels(bars, "clock_minutes", events=event, asset="AAPL")
    assert nq and all(row["x"]["any_macro"] == 0 for row in nq)
    assert aapl and any(row["x"]["any_macro"] == 1 for row in aapl)


def test_malformed_event_file_is_refused_in_strict_mode(tmp_path):
    from icarus_engine.events.calendar import load_events
    folder = tmp_path / "history" / "events"
    folder.mkdir(parents=True)
    (folder / "broken.csv").write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(ValueError, match="event file"):
        load_events(tmp_path, strict=True)
    assert isinstance(load_events(tmp_path), list)


def test_strict_mode_refuses_a_row_without_a_timestamp(tmp_path):
    from icarus_engine.events.calendar import load_events
    folder = tmp_path / "history" / "events"
    folder.mkdir(parents=True)
    (folder / "missing.csv").write_text("ts,name,kind,scope\n,CPI,cpi,equity\n", encoding="utf-8")
    with pytest.raises(ValueError, match="row 2 has no event timestamp"):
        load_events(tmp_path, strict=True)
    assert len(load_events(tmp_path)) == len(seed_events())


def test_date_parser_rejects_trailing_garbage(tmp_path):
    from icarus_engine.events.calendar import load_events
    folder = tmp_path / "history" / "events"
    folder.mkdir(parents=True)
    (folder / "trailing.csv").write_text("ts,name,kind,scope\n2026-10-15junk,CPI,cpi,equity\n",
                                          encoding="utf-8")
    with pytest.raises(ValueError, match="invalid event date"):
        load_events(tmp_path, strict=True)


def test_strict_mode_refuses_a_malformed_clock_instead_of_silently_dropping_it(tmp_path):
    from icarus_engine.events.calendar import load_events
    folder = tmp_path / "history" / "events"
    folder.mkdir(parents=True)
    (folder / "bad-clock.csv").write_text("ts,name,kind,scope\n2026-10-15T25:99:00Z,CPI,cpi,equity\n",
                                          encoding="utf-8")
    with pytest.raises(ValueError, match="invalid event clock"):
        load_events(tmp_path, strict=True)


def test_nonfinite_event_surprise_is_not_admitted_to_features(tmp_path):
    from icarus_engine.events.calendar import load_events
    folder = tmp_path / "history" / "events"
    folder.mkdir(parents=True)
    (folder / "nan.csv").write_text(
        "ts,name,kind,scope,surprise\n2026-10-15T08:30:00Z,CPI,cpi,equity,nan\n",
        encoding="utf-8",
    )

    row = [e for e in load_events(tmp_path) if e["source"] == "nan.csv"][0]
    assert row["surprise"] is None
    assert event_features_asof(row["ts"], [row], "NQ")["surprise_abs"] == 0.0
    assert event_features_asof(row["ts"], [{"ts": row["ts"], "kind": "cpi",
                                             "scope": "equity", "surprise": float("inf")}], "NQ")["surprise_abs"] == 0.0
    with pytest.raises(ValueError, match="invalid event surprise"):
        load_events(tmp_path, strict=True)
