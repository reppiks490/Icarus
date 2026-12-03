from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from icarus_engine.cli import main as engine_main
from icarus_engine.doctor import inspect
from icarus_engine.feeds.bars import parse_ohlcv_csv
from icarus_engine.feeds.vintage import (
    MarketDataVintageLedger,
    file_sha256,
    ledger_path,
    verify_vintage_ledger,
    vintage_as_of,
)
from icarus_plant.drop import ingest_file


_CSV = (
    "time,open,high,low,close,Volume\n"
    "2026-09-14T13:30:00Z,24700,24701,24699,24700.5,4\n"
    "2026-09-14T13:31:00Z,24700.5,24702,24700,24701,5\n"
)


def _write_legacy_ledger(tmp_path):
    path = Path(ledger_path(str(tmp_path)))
    path.parent.mkdir(parents=True)
    with sqlite3.connect(path) as con:
        con.executescript(
            """
            CREATE TABLE ingest_batches (
                batch_id TEXT PRIMARY KEY, observed_ns INTEGER NOT NULL,
                source_sha256 TEXT NOT NULL, source_kind TEXT NOT NULL,
                source_path TEXT NOT NULL, symbol TEXT NOT NULL,
                minutes INTEGER NOT NULL, row_count INTEGER NOT NULL
            );
            CREATE TABLE bar_observations (
                observation_id TEXT PRIMARY KEY, batch_id TEXT NOT NULL,
                symbol TEXT NOT NULL, minutes INTEGER NOT NULL,
                event_ts INTEGER NOT NULL, observed_ns INTEGER NOT NULL,
                disposition TEXT NOT NULL, value_sha256 TEXT NOT NULL,
                open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL,
                close REAL NOT NULL, volume REAL NOT NULL,
                supersedes_observation_id TEXT
            );
            INSERT INTO ingest_batches VALUES ('b1', 101, 'sha256:x', 'OWNER_CSV', 'old.csv', 'NQ', 1, 1);
            INSERT INTO bar_observations VALUES ('o1', 'b1', 'NQ', 1, 100, 101, 'FIRST_CAPTURED', 'sha256:y', 1, 2, 0.5, 1.5, 1, NULL);
            """
        )
    return path


def test_ingest_creates_append_only_market_data_observation_ledger(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")

    ingest_file(str(src), root=str(tmp_path))

    ledger = tmp_path / "history" / "vintage.sqlite3"
    assert ledger.is_file(), "market-data ingest must preserve an as-observed provenance ledger"

    with sqlite3.connect(ledger) as con:
        batches = con.execute(
            "SELECT source_sha256, symbol, minutes, row_count FROM ingest_batches"
        ).fetchall()
        observations = con.execute(
            "SELECT event_ts, disposition, value_sha256 FROM bar_observations ORDER BY event_ts"
        ).fetchall()

    assert len(batches) == 1
    assert batches[0][1:] == ("NQ", 1, 2)
    assert len(observations) == 2
    assert [row[1] for row in observations] == ["FIRST_CAPTURED", "FIRST_CAPTURED"]
    assert all(str(row[2]).startswith("sha256:") for row in observations)


def test_vintage_chain_verifies_and_detects_payload_tampering(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")

    result = ingest_file(str(src), root=str(tmp_path))
    assert result["vintage_chain_sha256"].startswith("sha256:")

    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "VALID"
    assert report["chain_entries"] == 3  # one batch + two observations
    assert report["legacy_unchained"] == 0

    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        con.execute("DROP TRIGGER bar_observations_no_update")
        con.execute("UPDATE bar_observations SET close=close+1 WHERE event_ts=(SELECT MIN(event_ts) FROM bar_observations)")

    tampered = verify_vintage_ledger(str(tmp_path))
    assert tampered["status"] == "INVALID"
    assert any("payload digest mismatch" in error for error in tampered["errors"])


def test_vintage_chain_rejects_a_missing_chain_entry(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))

    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        con.execute("DROP TRIGGER ledger_chain_no_delete")
        con.execute("DELETE FROM ledger_chain WHERE seq=(SELECT MAX(seq) FROM ledger_chain)")

    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "INVALID"
    assert any("unchained OBSERVATION" in error for error in report["errors"])


def test_vintage_chain_rejects_tail_truncation(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))

    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        con.execute("DROP TRIGGER bar_observations_no_delete")
        con.execute("DROP TRIGGER ledger_chain_no_delete")
        con.execute(
            "DELETE FROM bar_observations WHERE event_ts=(SELECT MAX(event_ts) FROM bar_observations)"
        )
        con.execute("DELETE FROM ledger_chain WHERE seq=(SELECT MAX(seq) FROM ledger_chain)")

    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "INVALID"
    assert any("chain head records" in error for error in report["errors"])


def test_vintage_chain_preserves_revisions_and_deduplicates_the_same_source(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    first = ingest_file(str(src), root=str(tmp_path))

    src.write_text(_CSV.replace("24700.5,4", "24700.7,4"), encoding="utf-8")
    revised = ingest_file(str(src), root=str(tmp_path))
    assert revised["vintage_batch_id"] != first["vintage_batch_id"]

    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        dispositions = [
            row[0]
            for row in con.execute(
                "SELECT disposition FROM bar_observations ORDER BY observed_ns, event_ts"
            )
        ]
    assert "REVISION" in dispositions

    duplicate = ingest_file(str(src), root=str(tmp_path))
    assert duplicate["duplicate_source_batch"] is True
    assert duplicate["observations_recorded"] == 0
    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "VALID"
    assert report["chain_entries"] == 6  # two batches + four observations


def test_ingest_refuses_to_write_after_payload_tampering(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))

    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        con.execute("DROP TRIGGER bar_observations_no_update")
        con.execute("UPDATE bar_observations SET close=close+1")

    with pytest.raises(ValueError, match="integrity check"):
        ingest_file(str(src), root=str(tmp_path))
    assert verify_vintage_ledger(str(tmp_path))["status"] == "INVALID"


def test_writer_does_not_reconstruct_a_deleted_chain_head(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))

    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        con.execute("DROP TABLE ledger_meta")
    assert verify_vintage_ledger(str(tmp_path))["status"] == "INVALID"

    with pytest.raises(ValueError, match="integrity check"):
        ingest_file(str(src), root=str(tmp_path))
    assert verify_vintage_ledger(str(tmp_path))["status"] == "INVALID"


def test_writer_does_not_reclassify_removed_chain_tables_as_legacy(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))

    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        con.execute("DROP TABLE ledger_chain")
        con.execute("DROP TABLE ledger_meta")
    assert verify_vintage_ledger(str(tmp_path))["status"] == "INVALID"

    with pytest.raises(ValueError, match="integrity check"):
        ingest_file(str(src), root=str(tmp_path))
    assert verify_vintage_ledger(str(tmp_path))["status"] == "INVALID"


def test_writer_does_not_reclassify_full_chain_table_erasure_as_legacy(tmp_path):
    # Assumes the SQLite header marker remains intact; resetting it is a deliberate
    # whole-database action outside this table-erasure guarantee.
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))

    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        con.execute("DROP TABLE ledger_chain")
        con.execute("DROP TABLE ledger_meta")
        con.execute("DROP TABLE legacy_entities")

    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "INVALID"
    assert any("chain tables are missing" in error for error in report["errors"])

    with pytest.raises(ValueError, match="integrity check"):
        ingest_file(str(src), root=str(tmp_path))
    assert verify_vintage_ledger(str(tmp_path))["status"] == "INVALID"


def test_vintage_full_chain_erasure_is_invalid_not_legacy(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))

    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        con.execute("DROP TRIGGER ledger_chain_no_delete")
        con.execute("DELETE FROM ledger_chain")

    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "INVALID"
    assert any("chain head records" in error for error in report["errors"])


def test_all_source_and_chain_rows_deleted_is_invalid(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))

    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        for trigger in ("bar_observations_no_delete", "ingest_batches_no_delete", "ledger_chain_no_delete"):
            con.execute(f"DROP TRIGGER {trigger}")
        con.execute("DELETE FROM ledger_chain")
        con.execute("DELETE FROM bar_observations")
        con.execute("DELETE FROM ingest_batches")

    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "INVALID"
    assert report["errors"]


def test_legacy_schema_missing_one_source_table_fails_closed(tmp_path):
    path = _write_legacy_ledger(tmp_path)
    with sqlite3.connect(path) as con:
        con.execute("DROP TABLE bar_observations")
    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "INVALID"
    assert any("source schema is incomplete" in error for error in report["errors"])


def test_true_legacy_ledger_is_not_modified_or_promoted(tmp_path):
    path = _write_legacy_ledger(tmp_path)

    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "UNVERIFIED_LEGACY"
    assert report["legacy_unchained"] == 2
    with sqlite3.connect(path) as con:
        tables = {str(row[0]) for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "ledger_chain" not in tables
    assert "ledger_meta" not in tables


def test_mixed_legacy_and_new_rows_are_reported_as_legacy(tmp_path):
    _write_legacy_ledger(tmp_path)
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))

    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "UNVERIFIED_LEGACY"
    assert report["legacy_unchained"] == 2
    assert report["chain_entries"] == 3
    assert report["errors"] == []


def test_empty_existing_ledger_verifies_as_empty(tmp_path):
    from icarus_engine.feeds.vintage import MarketDataVintageLedger

    MarketDataVintageLedger(str(tmp_path))
    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "EMPTY"
    assert report["chain_entries"] == 0


def test_partial_chain_schema_and_source_loss_fail_closed(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))
    path = ledger_path(str(tmp_path))

    with sqlite3.connect(path) as con:
        con.execute("DROP TABLE ledger_meta")
    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "INVALID"
    assert any("schema is incomplete" in error for error in report["errors"])

    with sqlite3.connect(path) as con:
        con.execute("DROP TABLE bar_observations")
        con.execute("DROP TABLE ingest_batches")
    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "INVALID"
    assert any("source tables are missing" in error for error in report["errors"])


def test_malformed_scalar_and_removed_chain_tables_fail_closed(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))
    path = ledger_path(str(tmp_path))

    with sqlite3.connect(path) as con:
        con.execute("DROP TRIGGER bar_observations_no_update")
        con.execute("UPDATE bar_observations SET close='not-a-number'")
    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "INVALID"

    with sqlite3.connect(path) as con:
        con.execute("DROP TABLE ledger_chain")
        con.execute("DROP TABLE ledger_meta")
    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "INVALID"
    assert any("chain tables are missing" in error for error in report["errors"])


def test_vintage_missing_ledger_is_not_created_by_verification(tmp_path):
    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "MISSING"
    assert not (tmp_path / "history" / "vintage.sqlite3").exists()


def test_cli_vintage_verify_returns_nonzero_for_tampering(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))

    assert engine_main(["vintage-verify", "--root", str(tmp_path)]) == 0
    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        con.execute("DROP TRIGGER bar_observations_no_update")
        con.execute("UPDATE bar_observations SET volume=volume+1")
    assert engine_main(["vintage-verify", "--root", str(tmp_path)]) == 1


def test_cli_vintage_verify_reports_a_corrupt_database(tmp_path, capsys):
    path = Path(ledger_path(str(tmp_path)))
    path.parent.mkdir(parents=True)
    path.write_text("not a database", encoding="utf-8")

    assert engine_main(["vintage-verify", "--root", str(tmp_path)]) == 1
    output = capsys.readouterr().out
    assert '"status": "INVALID"' in output
    assert "cannot be" in output


def _record_two_vintages(tmp_path):
    src = tmp_path / "owner.NQ.csv"
    src.write_text(_CSV, encoding="utf-8")
    bars = parse_ohlcv_csv(_CSV)
    event_start = int(bars[0].ts)
    first_observed = int(bars[-1].ts) + 10
    second_observed = first_observed + 10
    ledger = MarketDataVintageLedger(str(tmp_path))
    ledger.record_source(
        str(src), symbol="NQ", minutes=1, bars=bars, observed_ns=first_observed
    )
    src.write_text(
        _CSV.replace("24700,24701,24699,24700.5,4", "24700,24701,24699,24700.6,4"),
        encoding="utf-8",
    )
    ledger.record_source(
        str(src), symbol="NQ", minutes=1,
        bars=parse_ohlcv_csv(src.read_text(encoding="utf-8")), observed_ns=second_observed,
    )
    return src, first_observed, second_observed, event_start


def test_vintage_as_of_reconstructs_only_visible_revisions(tmp_path):
    _, first_observed, second_observed, event_start = _record_two_vintages(tmp_path)

    before = vintage_as_of(
        str(tmp_path), symbol="NQ", minutes=1, cutoff_ns=first_observed + 5
    )
    assert before["status"] == "VALID"
    assert before["provenance_status"] == "VALID"
    assert before["bar_count"] == 2
    assert before["bars"][0].c == pytest.approx(24700.5)
    assert before["revision_count"] == 0
    assert before["execution_authorized"] is False
    assert before["chain_head_sha256"].startswith("sha256:")
    assert before["view_sha256"].startswith("sha256:")

    after = vintage_as_of(
        str(tmp_path), symbol="NQ", minutes=1, cutoff_ns=second_observed + 5
    )
    assert after["bar_count"] == 2
    assert after["bars"][0].c == pytest.approx(24700.6)
    assert after["revision_count"] >= 1
    assert after["view_sha256"] != before["view_sha256"]
    assert after["view_chain_seq_max"] > 0

    none = vintage_as_of(str(tmp_path), symbol="NQ", minutes=1, cutoff_ns=event_start - 1)
    assert none["status"] == "NO_OBSERVATIONS"
    assert none["bars"] == []


def test_vintage_as_of_excludes_future_event_timestamps(tmp_path):
    path = _write_legacy_ledger(tmp_path)
    with sqlite3.connect(path) as con:
        con.execute("UPDATE bar_observations SET event_ts=1000")

    view = vintage_as_of(str(tmp_path), symbol="NQ", minutes=1, cutoff_ns=102)
    assert view["status"] == "NO_OBSERVATIONS"
    assert view["bar_count"] == 0
    assert view["bars"] == []


def test_record_source_rejects_a_bar_after_its_observation_time(tmp_path):
    src = tmp_path / "future.NQ.csv"
    src.write_text(_CSV.replace("2026-09-14", "2030-01-01"), encoding="utf-8")
    bars = parse_ohlcv_csv(src.read_text(encoding="utf-8"))
    ledger = MarketDataVintageLedger(str(tmp_path))

    with pytest.raises(ValueError, match="later than its observation"):
        ledger.record_source(
            str(src), symbol="NQ", minutes=1, bars=bars,
            observed_ns=int(bars[0].ts) - 1,
        )


def test_vintage_as_of_same_observed_time_uses_chain_order(tmp_path):
    src = tmp_path / "owner.NQ.csv"
    src.write_text(_CSV, encoding="utf-8")
    bars = parse_ohlcv_csv(_CSV)
    observed_ns = int(bars[-1].ts) + 10
    ledger = MarketDataVintageLedger(str(tmp_path))
    ledger.record_source(
        str(src), symbol="NQ", minutes=1, bars=bars, observed_ns=observed_ns
    )
    src.write_text(
        _CSV.replace("24700,24701,24699,24700.5,4", "24700,24701,24699,24700.6,4"),
        encoding="utf-8",
    )
    ledger.record_source(
        str(src), symbol="NQ", minutes=1,
        bars=parse_ohlcv_csv(src.read_text(encoding="utf-8")), observed_ns=observed_ns,
    )

    view = vintage_as_of(str(tmp_path), symbol="NQ", minutes=1, cutoff_ns=observed_ns)
    assert view["bars"][0].c == pytest.approx(24700.6)
    assert view["revision_count"] >= 1


def test_erased_source_and_chain_schema_with_marker_fails_closed(tmp_path):
    _, _, second_observed, _ = _record_two_vintages(tmp_path)
    path = ledger_path(str(tmp_path))
    with sqlite3.connect(path) as con:
        for table in ("bar_observations", "ingest_batches", "ledger_chain", "ledger_meta"):
            con.execute(f"DROP TABLE {table}")

    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "INVALID"
    assert any("source tables are missing" in error for error in report["errors"])
    doctor = inspect(str(tmp_path), today=date(2026, 9, 20))
    item = {entry["name"]: entry for entry in doctor["items"]}["market-data vintage chain"]
    assert item["ok"] is False and item["level"] == "fail"

    with pytest.raises(ValueError, match="integrity check"):
        vintage_as_of(
            str(tmp_path), symbol="NQ", minutes=1, cutoff_ns=second_observed + 5
        )


def test_vintage_as_of_refuses_a_tampered_chain(tmp_path):
    _, _, second_observed, _ = _record_two_vintages(tmp_path)
    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        con.execute("DROP TRIGGER bar_observations_no_update")
        con.execute("UPDATE bar_observations SET close=close+1")

    with pytest.raises(ValueError, match="integrity check"):
        vintage_as_of(
            str(tmp_path), symbol="NQ", minutes=1, cutoff_ns=second_observed + 5
        )


def test_cli_vintage_as_of_handles_an_empty_database_without_a_traceback(tmp_path, capsys):
    path = Path(ledger_path(str(tmp_path)))
    path.parent.mkdir(parents=True)
    sqlite3.connect(path).close()
    out = tmp_path / "pit.csv"

    assert engine_main([
        "vintage-as-of", "--root", str(tmp_path), "--symbol", "NQ",
        "--as-of", "1", "--out", str(out),
    ]) == 1
    assert not out.exists()
    assert "no observations" in capsys.readouterr().err


def test_vintage_as_of_rejects_out_of_range_cutoffs(tmp_path):
    _record_two_vintages(tmp_path)
    with pytest.raises(ValueError, match="cutoff_ns"):
        vintage_as_of(str(tmp_path), symbol="NQ", minutes=1, cutoff_ns=10**30)


def test_cli_vintage_as_of_protects_the_ledger_and_canonical_history(tmp_path, capsys):
    _, first_observed, _, _ = _record_two_vintages(tmp_path)
    cutoff = str(first_observed + 5)
    canonical = tmp_path / "history" / "NQ_1m.csv"
    canonical.write_text("sentinel\n", encoding="utf-8")

    assert engine_main([
        "vintage-as-of", "--root", str(tmp_path), "--symbol", "NQ",
        "--as-of", cutoff, "--out", str(canonical),
    ]) == 2
    assert canonical.read_text(encoding="utf-8") == "sentinel\n"

    other = tmp_path / "history" / "ES_1m.csv"
    other.write_text("other sentinel\n", encoding="utf-8")
    assert engine_main([
        "vintage-as-of", "--root", str(tmp_path), "--symbol", "NQ",
        "--as-of", cutoff, "--out", str(other),
    ]) == 2
    assert other.read_text(encoding="utf-8") == "other sentinel\n"

    ledger = ledger_path(str(tmp_path))
    assert engine_main([
        "vintage-as-of", "--root", str(tmp_path), "--symbol", "NQ",
        "--as-of", cutoff, "--out", ledger,
    ]) == 2
    assert verify_vintage_ledger(str(tmp_path))["status"] == "VALID"
    assert "must be outside history/" in capsys.readouterr().err


def test_vintage_cutoff_parser_preserves_nanoseconds():
    from icarus_engine.cli import _parse_vintage_cutoff

    assert _parse_vintage_cutoff("1970-01-01T00:00:00.000000001Z") == 1
    assert _parse_vintage_cutoff("1970-01-01T00:00:01.123456789Z") == 1_123_456_789


def test_cli_vintage_as_of_exports_a_research_csv(tmp_path, capsys):
    _, first_observed, _, _ = _record_two_vintages(tmp_path)
    out = tmp_path / "pit.csv"

    assert engine_main([
        "vintage-as-of", "--root", str(tmp_path), "--symbol", "NQ",
        "--minutes", "1", "--as-of", str(first_observed + 5), "--out", str(out),
    ]) == 0
    bars = parse_ohlcv_csv(out.read_text(encoding="utf-8"))
    assert len(bars) == 2
    assert bars[0].c == pytest.approx(24700.5)
    payload = capsys.readouterr().out
    assert '"provenance_status": "VALID"' in payload
    assert '"execution_authorized": false' in payload
    assert '"rows_written": 2' in payload
    assert '"view_sha256": "sha256:' in payload
    assert '"output_sha256": "sha256:' in payload
    assert file_sha256(str(out)) in payload

    iso = tmp_path / "pit-iso.csv"
    assert engine_main([
        "vintage-as-of", "--root", str(tmp_path), "--symbol", "nq",
        "--as-of", "2030-01-01T00:00:00Z", "--out", str(iso),
    ]) == 0
    assert parse_ohlcv_csv(iso.read_text(encoding="utf-8"))[0].c == pytest.approx(24700.6)


def test_vintage_as_of_serves_legacy_rows_but_cli_rejects_them(tmp_path, capsys):
    _write_legacy_ledger(tmp_path)
    view = vintage_as_of(str(tmp_path), symbol="NQ", minutes=1, cutoff_ns=102)
    assert view["status"] == "UNVERIFIED_LEGACY"
    assert view["provenance_status"] == "UNVERIFIED_LEGACY"
    assert view["bars"][0].c == pytest.approx(1.5)

    out = tmp_path / "pit.csv"
    assert engine_main([
        "vintage-as-of", "--root", str(tmp_path), "--symbol", "NQ",
        "--as-of", "102", "--out", str(out),
    ]) == 2
    assert not out.exists()
    assert "not fully chain-verified" in capsys.readouterr().err


def test_cli_vintage_as_of_refuses_a_cutoff_before_any_observation(tmp_path, capsys):
    _record_two_vintages(tmp_path)
    out = tmp_path / "pit.csv"

    assert engine_main([
        "vintage-as-of", "--root", str(tmp_path), "--symbol", "NQ",
        "--as-of", "50", "--out", str(out),
    ]) == 1
    assert not out.exists()
    assert "no observations" in capsys.readouterr().err


def test_doctor_surfaces_vintage_chain_health(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))

    report = inspect(str(tmp_path), today=date(2026, 9, 20))
    item = {entry["name"]: entry for entry in report["items"]}["market-data vintage chain"]
    assert item["ok"] is True
    assert item["level"] == "ok"
    assert "VALID" in item["detail"]

    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        con.execute("DROP TRIGGER bar_observations_no_update")
        con.execute("UPDATE bar_observations SET close=close+1")
    report = inspect(str(tmp_path), today=date(2026, 9, 20))
    item = {entry["name"]: entry for entry in report["items"]}["market-data vintage chain"]
    assert item["ok"] is False and item["level"] == "fail"
    assert report["ok"] is False
