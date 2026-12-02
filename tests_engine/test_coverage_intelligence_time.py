"""Contract tests for ``icarus_engine.intelligence_time``.

The module exists because journal timestamps have optional fractional seconds
and their text order is not chronological (``.9`` sorts after ``.10``). These
tests pin the parser, the comparator and the SQLite collation that depend on it.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pytest

from icarus_engine.intelligence_time import _compare, instant, register_time_collation


def test_instant_parses_z_and_numeric_offsets_to_aware_datetimes():
    zulu = instant("2026-01-01T00:00:00.250Z")
    offset = instant("2025-12-31T19:00:00.250-05:00")
    assert zulu.tzinfo is not None and zulu.utcoffset() is not None
    assert zulu == offset
    assert zulu.astimezone(timezone.utc).isoformat() == "2026-01-01T00:00:00.250000+00:00"


def test_instant_rejects_naive_or_unparseable_timestamps():
    with pytest.raises(ValueError, match="timezone"):
        instant("2026-01-01T00:00:00")
    with pytest.raises(ValueError, match="timezone"):
        instant("2026-01-01")
    with pytest.raises(ValueError):
        instant("not-a-timestamp")


def test_compare_orders_fractional_seconds_chronologically_not_lexically():
    # Text order puts "01.5Z" before "01Z" because '.' < 'Z', but 1.5s is later.
    assert _compare("2026-01-01T00:00:01Z", "2026-01-01T00:00:01.5Z") == -1
    assert _compare("2026-01-01T00:00:01.5Z", "2026-01-01T00:00:01Z") == 1
    # Same instant written with and without an explicit zero fraction.
    assert _compare("2026-01-01T00:00:01Z", "2026-01-01T00:00:01.000Z") == 0


def test_compare_treats_the_same_instant_in_different_offsets_as_equal():
    assert _compare("2026-01-01T00:00:00Z", "2025-12-31T19:00:00-05:00") == 0


def test_sqlite_collation_orders_rows_chronologically_and_matches_equality():
    connection = sqlite3.connect(":memory:")
    try:
        register_time_collation(connection)
        connection.execute("CREATE TABLE events (ts TEXT COLLATE ICARUS_TIME)")
        stamps = [
            "2026-01-01T00:00:01.9Z",
            "2026-01-01T00:00:01.10Z",
            "2025-12-31T19:00:02-05:00",
        ]
        connection.executemany("INSERT INTO events VALUES (?)", [(s,) for s in stamps])
        ordered = [row[0] for row in connection.execute("SELECT ts FROM events ORDER BY ts")]
        assert ordered == [
            "2026-01-01T00:00:01.10Z",
            "2026-01-01T00:00:01.9Z",
            "2025-12-31T19:00:02-05:00",
        ]
        same_instant = connection.execute(
            "SELECT COUNT(*) FROM events WHERE ts = ?",
            ("2026-01-01T00:00:01.900Z",),
        ).fetchone()[0]
        assert same_instant == 1
    finally:
        connection.close()
