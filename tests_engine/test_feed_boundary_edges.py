"""Boundary regressions for the runtime type surface and feed parsing.

* The runtime's ``Sequence`` annotation is only latent while
  ``from __future__ import annotations`` is in effect, so importing the module
  does not prove the name exists. ``typing.get_type_hints`` evaluates it and
  fails with ``NameError`` when the import is missing.
* Coinbase used a bare ``assert`` for an unsupported granularity; a Python run
  with ``-O`` would silently continue with a value the API cannot serve, and
  callers could not catch a configuration error as ``ValueError``.
* The event CSV importer resolves column aliases per row; binding the row's
  mapping explicitly keeps a later refactor from reading the next row.
"""
from __future__ import annotations

import typing
from collections.abc import Sequence

import pytest

from icarus_engine.events.calendar import load_event_csv
from icarus_engine.feeds import Coinbase
from icarus_engine.runtime import Portfolio


def test_runtime_depth_annotation_resolves():
    hints = typing.get_type_hints(Portfolio._prepare_depth_context)
    assert hints["tickers"] == Sequence[str]


def test_coinbase_candles_rejects_unsupported_granularity_as_value_error():
    with pytest.raises(ValueError, match="unsupported Coinbase granularity"):
        Coinbase().candles("BTC-USD", 42, 0, 60)


def test_event_csv_resolves_each_rows_aliases_independently(tmp_path):
    path = tmp_path / "events.csv"
    path.write_text(
        "ts,kind,scope,name\n"
        "1700000000,fomc,rates,FOMC decision\n"
        "1700003600,cpi,equity,CPI print\n",
        encoding="utf-8",
    )
    rows = load_event_csv(path)
    assert [row["kind"] for row in rows] == ["fomc", "cpi"]
    assert [row["name"] for row in rows] == ["FOMC decision", "CPI print"]
    assert rows[0]["source"] == "events.csv"
    assert rows[0]["surprise"] is None
