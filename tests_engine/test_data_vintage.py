from __future__ import annotations

import sqlite3

from icarus_engine.cli import main as engine_main
from icarus_engine.feeds.vintage import ledger_path, verify_vintage_ledger
from icarus_plant.drop import ingest_file


_CSV = (
    "time,open,high,low,close,Volume\n"
    "2026-09-14T13:30:00Z,24700,24701,24699,24700.5,4\n"
    "2026-09-14T13:31:00Z,24700.5,24702,24700,24701,5\n"
)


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


def test_vintage_legacy_rows_are_never_silently_upgraded_to_verified(tmp_path):
    src = tmp_path / "CME_MINI_NQ1!, 1.csv"
    src.write_text(_CSV, encoding="utf-8")
    ingest_file(str(src), root=str(tmp_path))

    with sqlite3.connect(ledger_path(str(tmp_path))) as con:
        con.execute("DROP TRIGGER ledger_chain_no_delete")
        con.execute("DELETE FROM ledger_chain")

    report = verify_vintage_ledger(str(tmp_path))
    assert report["status"] == "UNVERIFIED_LEGACY"
    assert report["legacy_unchained"] == 3
    assert report["last_chain_sha256"] is None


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
