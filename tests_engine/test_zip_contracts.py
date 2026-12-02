"""Representative contracts for the reviewed zip() sweep.

The bulk change only pays off if equal-length invariants fail loudly and the
intentional adjacent-point/short-row cases stay tolerant. These tests exercise
both sides through the functions that own the zip calls.
"""
from __future__ import annotations

import pytest

from icarus_engine.research import return_correlation
from icarus_engine.trainers import logit, metrics


def test_strict_vector_sites_reject_length_mismatches():
    with pytest.raises(ValueError, match="zip"):
        logit._dot([1.0, 2.0], [1.0])
    with pytest.raises(ValueError):
        metrics.logloss([0.5], [1, 0])
    with pytest.raises(ValueError):
        metrics.sign_accuracy([0.5, 0.6], [1])
    with pytest.raises(ValueError):
        metrics.significance([0.5, 0.6], [0.4], [0.5], [1, 0], "base")


def test_adjacent_point_zips_remain_intentionally_non_strict():
    points = [(0, 0, 100.0), (3600, 3600, 110.0)]
    result = return_correlation(points, points, as_of=3600, min_pairs=2)
    assert result["pairs"] == 1
    assert result["correlation"] is None
    assert result["reason"] == "insufficient aligned returns"
