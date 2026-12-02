"""Contract tests for the operator hold-time envelope.

The module converts a wall-clock duration envelope into bars per timeframe.
These tests pin the interpolation, the ordering invariants that keep a test from
silently inverting, and the derived forward-return horizons.
"""
from __future__ import annotations

import pytest

from icarus_engine.qualification.operator_duration import HOLD, HoldSpec


def test_fast_and_slow_timeframes_use_the_declared_targets():
    assert HOLD.target_minutes(1) == 120.0
    assert HOLD.target_minutes(5) == 120.0
    assert HOLD.target_minutes(20) == 240.0
    assert HOLD.target_minutes(30) == 240.0


def test_intermediate_timeframe_interpolates_linearly_instead_of_snapping():
    # 10m is halfway between the 5m and 20m anchors.
    assert HOLD.target_minutes(10) == pytest.approx(160.0)


def test_bars_are_ordered_and_derived_from_minutes_for_every_supported_chart():
    for tf in (1, 2, 5, 10, 15, 20, 30, 60, 120):
        floor, target, ceiling = HOLD.bars(tf)
        assert 1 <= floor <= target <= ceiling, (tf, floor, target, ceiling)
        assert ceiling == round(HOLD.ceiling_minutes / tf)
        assert floor * tf >= min(HOLD.floor_minutes, HOLD.ceiling_minutes) - 1
        assert target * tf <= HOLD.ceiling_minutes + tf


def test_a_chart_too_slow_for_the_floor_keeps_the_envelope_ordered():
    # At 120m only two bars fit under the 4h ceiling; the 6-bar floor cannot.
    floor, target, ceiling = HOLD.bars(120)
    assert (floor, target, ceiling) == (2, 2, 2)


def test_horizons_are_sorted_unique_and_inside_the_envelope():
    for tf in (1, 5, 10, 20):
        floor, _target, ceiling = HOLD.bars(tf)
        horizons = HOLD.horizons(tf)
        assert horizons == sorted(set(horizons))
        assert horizons == [h for h in horizons if h >= 1]
        assert all(floor <= h <= ceiling for h in horizons), (tf, horizons, floor, ceiling)
        assert floor in horizons and ceiling in horizons


def test_horizons_never_ask_about_a_hold_shorter_than_the_floor():
    # bars(30) is (6, 8, 8); the half-target horizon used to round to 4 bars
    # (2h), below the 3h (6-bar) floor this envelope declares. It is now
    # clamped to the floor; this assertion pins the fixed behaviour.
    floor, _target, _ceiling = HOLD.bars(30)
    assert min(HOLD.horizons(30)) >= floor


def test_describe_reports_bars_and_minutes_for_the_chart():
    text = HOLD.describe(5)
    assert text.startswith("5m:")
    assert "floor 6b/30min" in text
    assert "target 24b/120min" in text
    assert "ceiling 48b/240min" in text


def test_custom_spec_can_tighten_the_envelope_without_inverting_it():
    spec = HoldSpec(ceiling_minutes=30.0, fast_target_minutes=15.0,
                    slow_target_minutes=30.0, floor_minutes=10.0, floor_bars=2)
    floor, target, ceiling = spec.bars(5)
    assert (floor, target, ceiling) == (2, 3, 6)
    assert spec.bars(20) == (2, 2, 2)


def test_bars_rejects_a_non_positive_or_non_numeric_timeframe():
    for bad in (0, -5, float("nan"), float("inf"), "5m", None):
        with pytest.raises(ValueError):
            HOLD.bars(bad)
