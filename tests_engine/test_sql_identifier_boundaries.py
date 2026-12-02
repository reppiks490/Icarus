"""Identifier-boundary regressions for SQL assembled from table/column names.

Values are always bound parameters in these stores; the remaining risk class is
an identifier that cannot be parameterised. Such a name must come from a fixed
allowlist (APEX research-state tables/columns) or be quoted by the database
rules (a table name read from an untrusted journal file).
"""
from __future__ import annotations

import sqlite3

import pytest

from icarus_engine.apex.store import ApexStore
from icarus_engine.failure.losers import losers_from_journal

HOSTILE = "state_id; DROP TABLE evidence;--"


def test_apex_research_identifier_must_come_from_the_table_allowlist(tmp_path):
    store = ApexStore(tmp_path)
    try:
        with pytest.raises(ValueError, match="unsupported research state"):
            store._record_research_state("participant_states", HOSTILE, {})
        with pytest.raises(ValueError, match="unsupported research state"):
            store._research_states_as_of(
                "participant_states", HOSTILE, "2026-01-01T00:00:00Z"
            )
        # A real column from the wrong table is rejected too.
        with pytest.raises(ValueError, match="unsupported research state"):
            store._record_research_state("participant_states", "field_id", {})
        # The fixed identifier still works on an empty store.
        assert store._research_states_as_of(
            "participant_states", "state_id", "2026-01-01T00:00:00Z"
        ) == []
        assert store._conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0] == 0
    finally:
        store.close()


def test_losers_quotes_a_table_name_containing_a_quote(tmp_path):
    path = tmp_path / "paper-trades.sqlite3"
    name = 'pa"per_trades; DROP TABLE evidence;--'
    db = sqlite3.connect(str(path))
    try:
        quoted = '"' + name.replace('"', '""') + '"'
        db.execute(f"CREATE TABLE {quoted} (pnl REAL, symbol TEXT)")
        db.execute(f"INSERT INTO {quoted} (pnl, symbol) VALUES (?, ?)", (-1.5, "NQ"))
        db.commit()
    finally:
        db.close()

    report = losers_from_journal(path)

    assert report["status"] == "ok"
    assert report["n_rows"] == 1
    assert report["table"] == name
    assert report["losers"][0]["symbol"] == "NQ"
    # The hostile suffix was data, not SQL: the table is still there.
    db = sqlite3.connect(str(path))
    try:
        names = {
            row[0]
            for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    finally:
        db.close()
    assert name in names


def test_losers_still_reads_an_ordinary_table(tmp_path):
    path = tmp_path / "journal.sqlite3"
    db = sqlite3.connect(str(path))
    try:
        db.execute("CREATE TABLE trades (pnl REAL, symbol TEXT)")
        db.execute("INSERT INTO trades (pnl, symbol) VALUES (?, ?)", (-2.0, "ES"))
        db.commit()
    finally:
        db.close()

    report = losers_from_journal(path)

    assert report["table"] == "trades"
    assert report["n_losers"] == 1
    assert report["execution_authorized"] is False
