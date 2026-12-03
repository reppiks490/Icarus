"""Fail-closed contracts for the statistical qualification helpers."""
from __future__ import annotations

import pytest

from icarus_engine.trainers.calibrate import isotonic_fit
from icarus_engine.trainers.metrics import logloss, paired_test, sign_accuracy, significance


def test_constant_difference_is_uninformative_not_significant():
    result = paired_test([-0.1] * 10)
    assert result["p"] == 1.0
    assert result["se"] == 0.0
    assert result["z"] is None
    sig = significance([0.8] * 10, [0.2] * 10, 0.2, [1] * 10, "logit")
    assert sig["significant"] is False
    assert sig["vs_logit"]["p"] == 1.0 and sig["vs_null"]["p"] == 1.0


def test_single_row_cannot_establish_significance():
    result = paired_test([-1.0])
    assert result["p"] == 1.0 and result["se"] == 0.0


def test_mismatched_arrays_are_rejected_not_truncated():
    with pytest.raises(ValueError, match="equal lengths"):
        logloss([0.5], [1, 0])
    with pytest.raises(ValueError, match="equal lengths"):
        sign_accuracy([0.5], [1, 0])
    with pytest.raises(ValueError, match="equal lengths"):
        significance([0.9] * 3, [0.5], 0.5, [1, 1], "base")


def test_empty_inputs_are_rejected():
    with pytest.raises(ValueError):
        paired_test([])
    with pytest.raises(ValueError):
        logloss([], [])
    with pytest.raises(ValueError):
        isotonic_fit([], [])


def test_invalid_lag_is_rejected_not_silently_disabled():
    for bad in (-1, True, 1.5, "4"):
        with pytest.raises(ValueError, match="lag"):
            paired_test([-0.1, 0.2], lag=bad)


def test_calibration_requires_aligned_inputs():
    with pytest.raises(ValueError, match="aligned"):
        isotonic_fit([0.1, 0.2, 0.3], [0])
