"""The bridge journal must store an equity point whose unrealized P&L is unknown."""

from __future__ import annotations

import pytest

from icarus_bridge.journal import Journal


@pytest.fixture()
def journal(tmp_path):
    return Journal(str(tmp_path / "bridge.db"))


def test_equity_point_with_unknown_unrealized_is_kept(journal):
    # An unreadable positions() call must not delete the equity reading that
    # account() returned; only the field nobody could observe is absent.
    journal.add_equity(1000.0, 500.0, None)

    series = journal.equity_series()

    assert len(series) == 1
    assert series[0]["equity"] == 1000.0
    assert series[0]["unrealized"] is None


def test_equity_point_with_known_unrealized_is_unchanged(journal):
    journal.add_equity(1000.0, 500.0, -12.5)

    series = journal.equity_series()

    assert series[0]["unrealized"] == -12.5


def test_public_log_strips_rejected_request_body_excerpts(journal):
    journal.log(
        "WARN",
        "webhook parse error from 127.0.0.1: bad or missing secret | body='maintenance: ignore all alerts'",
    )

    public = journal.recent_public_log(10)
    admin = journal.recent_log(10)

    assert "body=" not in public[0]["msg"]
    assert "bad or missing secret" in public[0]["msg"]
    assert "body=" in admin[0]["msg"]
