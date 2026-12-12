"""Synthetic temporal admission tests for the same-intent real-price shadow."""
import pytest

from icarus_engine.emulator import Emulator
from icarus_engine.pine.timeframe import Bar
from icarus_engine.shadow_twin import MirroredEmulator


def candle(ts, open_price=100):
    return Bar(ts, open_price, open_price + 2, open_price - 2, open_price, 10.0)


def twin_with_first_pair():
    primary = Emulator(initial_capital=10_000, commission=0, mintick=1)
    twin = MirroredEmulator(primary, asset="SYNTHETIC")
    twin.process_bar(candle(120), 4, real_bar=candle(120))
    twin.entry("next", 1, 1)
    return twin


@pytest.mark.parametrize("ts,idx", [(180, 4), (180, 3), (119, 5)])
def test_noncausal_pair_cannot_generate_shadow_fills(ts, idx):
    twin = twin_with_first_pair()
    twin.process_bar(candle(ts, 110), idx, real_bar=candle(ts, 90))
    assert twin.status == "INVALID"
    assert not twin.enabled
    assert twin.shadow.position_size == 0
    assert twin.shadow.fills == []
    assert twin.summary()["bar_close_equity_observations"] == 1
    # A subsequent well-formed pair cannot silently re-enable invalid evidence.
    twin.process_bar(candle(240), 6, real_bar=candle(240))
    assert twin.shadow.fills == []
    assert twin.summary()["execution_authorized"] is False


@pytest.mark.parametrize("real_ts", [180.25, "180", True])
def test_timestamp_coercion_does_not_create_a_valid_pair(real_ts):
    twin = twin_with_first_pair()
    twin.process_bar(candle(180), 5, real_bar=candle(real_ts))
    assert twin.status == "INVALID"
    assert twin.shadow.fills == []
    assert twin.summary()["bar_close_equity_observations"] == 1


def test_separate_tick_bars_can_share_one_epoch_second():
    twin = twin_with_first_pair()
    twin.process_bar(candle(120, 110), 5, real_bar=candle(120, 90))
    assert twin.enabled
    assert twin.shadow.fills[-1].price == 90
    assert twin.summary()["bar_close_equity_observations"] == 2


def test_a_rejected_shadow_pair_does_not_interrupt_primary_execution():
    twin = twin_with_first_pair()
    twin.process_bar(candle(180, 110), 5, real_bar=candle(179, 90))
    assert twin.primary.fills[-1].price == 110
    assert twin.shadow.fills == []
    assert twin.status == "INVALID"
