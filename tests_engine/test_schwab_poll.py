"""Read-only Schwab poller boundaries: no path escape, no fake quote rows."""
from __future__ import annotations

import csv

from icarus_plant import schwab_poll


def test_symbols_cannot_escape_the_history_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(schwab_poll, "ensure", lambda _root=None: {"root": str(tmp_path)})
    monkeypatch.setattr(schwab_poll, "quotes", lambda root=None: {
        "NQ1!": {"quote": {"lastPrice": "20000.5", "bidPrice": "20000", "askPrice": "20001"}},
        "../../outside": {"quote": {"lastPrice": 1.0}},
        "ZERO": {"quote": {"lastPrice": 0}},
        "TEXT": {"quote": {"lastPrice": "not-a-number"}},
        "EMPTY": {"quote": {}},
    })

    report = schwab_poll.poll_once(root=str(tmp_path))
    assert report["n"] == 1
    assert report["wrote"] == [str(tmp_path / "history" / "schwab" / "execution" / "NQ1!_quote.csv")]
    assert not (tmp_path / "outside_quote.csv").exists()
    assert not (tmp_path.parent / "outside_quote.csv").exists()
    assert sorted(report["skipped"]) == ["../../outside", "EMPTY", "TEXT", "ZERO"]

    with (tmp_path / "history" / "schwab" / "execution" / "NQ1!_quote.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        rows = list(csv.reader(stream))
    assert rows[0] == ["time", "open", "high", "low", "close", "volume", "bid", "ask", "symbol"]
    assert rows[1][1] == "20000.5" and rows[1][-1] == "NQ1!"


def test_safe_symbol_rejects_separators_and_parent_references():
    assert schwab_poll._safe_symbol("NQ1!") == "NQ1!"
    assert schwab_poll._safe_symbol("BRK.B") == "BRK.B"
    assert schwab_poll._safe_symbol("../x") == ""
    assert schwab_poll._safe_symbol("a/b") == ""
    assert schwab_poll._safe_symbol("a\\b") == ""
    assert schwab_poll._safe_symbol("..") == ""
    assert schwab_poll._safe_symbol("x" * 33) == ""
