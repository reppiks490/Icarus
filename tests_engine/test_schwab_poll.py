"""Read-only Schwab poller boundaries: no path escape, no fake quote rows."""
from __future__ import annotations

import csv

from icarus_plant import schwab_poll
from icarus_plant.schwab import default_symbols


def test_symbols_cannot_escape_the_history_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(schwab_poll, "ensure", lambda _root=None: {"root": str(tmp_path)})
    monkeypatch.setattr(schwab_poll, "quotes", lambda root=None: {
        "NQ1!": {"quote": {"lastPrice": "20000.5", "bidPrice": "20000", "askPrice": "20001"}},
        "/NQ": {"quote": {"lastPrice": "20100.5"}},
        "../../outside": {"quote": {"lastPrice": 1.0}},
        "ZERO": {"quote": {"lastPrice": 0}},
        "TEXT": {"quote": {"lastPrice": "not-a-number"}},
        "EMPTY": {"quote": {}},
    })

    report = schwab_poll.poll_once(root=str(tmp_path))
    assert report["n"] == 2
    assert report["wrote"] == [
        str(tmp_path / "history" / "schwab" / "execution" / "NQ1!_quote.csv"),
        str(tmp_path / "history" / "schwab" / "execution" / "_NQ_quote.csv"),
    ]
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


def test_default_futures_symbols_are_filename_safe(monkeypatch):
    monkeypatch.delenv("SCHWAB_SYMBOLS", raising=False)
    symbols = default_symbols()
    assert symbols and all(schwab_poll._safe_symbol(symbol) for symbol in symbols)
    assert schwab_poll._safe_symbol("/NQ") == "_NQ"
    assert schwab_poll._safe_symbol("$SPX.X") == "_SPX.X"
    assert schwab_poll._safe_symbol("^VIX") == "_VIX"
    assert schwab_poll._safe_symbol("/../NQ") == ""
