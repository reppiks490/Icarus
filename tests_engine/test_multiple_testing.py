from __future__ import annotations

import math
import random
from statistics import NormalDist

import pytest

from icarus_engine.qualification.multiple_testing import (
    MultipleTestingError,
    bootstrap_sharpe_interval,
    deflated_sharpe_ratio,
    expected_max_sharpe,
    probability_of_backtest_overfitting,
    sharpe_ratio,
)


def _series(n: int, *, mean: float = 0.0, sd: float = 0.01, seed: int = 0) -> list[float]:
    rng = random.Random(seed)
    return [rng.gauss(mean, sd) for _ in range(n)]


def _strong(n: int = 600) -> list[float]:
    return _series(n, mean=0.002, sd=0.01, seed=7)


def test_sharpe_is_per_period_and_rejects_degenerate_input():
    returns = [0.01, -0.01, 0.02, 0.0]
    mean = sum(returns) / len(returns)
    var = sum((x - mean) ** 2 for x in returns) / (len(returns) - 1)
    assert sharpe_ratio(returns) == pytest.approx(mean / math.sqrt(var))
    for bad in ([], [0.01], [0.01, float("nan")], [0.01, float("inf")]):
        with pytest.raises(MultipleTestingError):
            sharpe_ratio(bad)
    with pytest.raises(MultipleTestingError):
        sharpe_ratio([0.01, 0.01, 0.01])          # zero variance


def test_expected_max_hurdle_grows_with_trials_and_is_zero_for_one():
    assert expected_max_sharpe(1, 0.5) == 0.0
    values = [expected_max_sharpe(n, 0.5) for n in (2, 10, 100, 1000)]
    assert values == sorted(values) and values[-1] > values[0] > 0.0
    with pytest.raises(MultipleTestingError):
        expected_max_sharpe(0, 0.5)
    with pytest.raises(MultipleTestingError):
        expected_max_sharpe(10, -0.1)


def test_dsr_penalizes_more_trials_with_the_same_track_record():
    returns = _strong()
    tight = deflated_sharpe_ratio(returns, trials=5, sharpe_variance=1.0 / len(returns))
    wide = deflated_sharpe_ratio(returns, trials=500, sharpe_variance=1.0 / len(returns))
    assert tight["deflated_sharpe_ratio"] > wide["deflated_sharpe_ratio"]
    assert wide["deflated_hurdle"] > tight["deflated_hurdle"] > 0.0


def test_dsr_does_not_certify_a_pure_noise_track_record():
    returns = _series(1000, seed=11)
    result = deflated_sharpe_ratio(returns, trials=50, sharpe_variance=1.0 / len(returns))
    assert result["deflated_sharpe_ratio"] < 0.5
    assert result["p_value"] > 0.5


def test_single_trial_dsr_matches_the_probabilistic_sharpe_definition():
    returns = _strong(400)
    result = deflated_sharpe_ratio(returns, trials=1)
    sr = result["sharpe_per_period"]
    denominator = 1.0 - result["skewness"] * sr + (result["kurtosis"] - 1.0) / 4.0 * sr * sr
    expected = NormalDist().cdf(sr * math.sqrt(len(returns) - 1) / math.sqrt(denominator))
    assert result["deflated_sharpe_ratio"] == pytest.approx(expected)
    assert result["deflated_sharpe_ratio"] > 0.99


def test_dsr_refuses_to_invent_cross_trial_dispersion():
    with pytest.raises(MultipleTestingError):
        deflated_sharpe_ratio(_strong(), trials=10)
    with pytest.raises(MultipleTestingError):
        deflated_sharpe_ratio(_strong(), trials=10, trial_sharpes=[0.1, 0.2], sharpe_variance=0.01)
    with pytest.raises(MultipleTestingError):
        deflated_sharpe_ratio(_strong(), trials=10, trial_sharpes=[0.1])
    with pytest.raises(MultipleTestingError):
        deflated_sharpe_ratio(_strong(), trials=3, trial_sharpes=[0.1, 0.2])   # not one per trial
    with pytest.raises(MultipleTestingError):
        deflated_sharpe_ratio(_strong(), trials=10, sharpe_variance=-1.0)
    with pytest.raises(MultipleTestingError):
        deflated_sharpe_ratio(_strong(), trials=0, sharpe_variance=0.01)
    with pytest.raises(MultipleTestingError):
        deflated_sharpe_ratio(_strong(), trials=1, trial_sharpes=[9.0, 9.0])


def test_dsr_accepts_trial_sharpes_and_reports_its_authority():
    result = deflated_sharpe_ratio(_strong(), trials=5, trial_sharpes=[-0.05, 0.0, 0.02, 0.04, 0.08])
    assert 0.0 <= result["deflated_sharpe_ratio"] <= 1.0
    assert result["authority"] == "advisory_research_evidence_only"
    assert result["trials"] == 5 and result["observations"] == 600


def test_dsr_rejects_zero_trial_dispersion():
    returns = _strong()
    with pytest.raises(MultipleTestingError):
        deflated_sharpe_ratio(returns, trials=10, trial_sharpes=[0.5] * 10)
    with pytest.raises(MultipleTestingError):
        deflated_sharpe_ratio(returns, trials=10, sharpe_variance=0.0)
    with pytest.raises(MultipleTestingError):
        expected_max_sharpe(10, 0.0)
    assert expected_max_sharpe(1, 0.0) == 0.0


def test_pbo_refuses_when_no_split_is_estimable():
    zeros = [[0.0] * 64 for _ in range(3)]
    with pytest.raises(MultipleTestingError):
        probability_of_backtest_overfitting(zeros, partitions=8)


def test_pbo_is_high_for_noise_and_lower_for_a_persistent_edge():
    noise = [_series(512, seed=100 + i) for i in range(6)]
    edge = [_series(512, mean=0.002, sd=0.01, seed=200)] + [
        _series(512, seed=300 + i) for i in range(5)
    ]
    noise_result = probability_of_backtest_overfitting(noise, partitions=8)
    edge_result = probability_of_backtest_overfitting(edge, partitions=8)
    assert noise_result["pbo"] > 0.3
    assert edge_result["pbo"] < noise_result["pbo"]
    assert edge_result["pbo"] < 0.2
    assert noise_result["authority"] == "advisory_research_evidence_only"
    assert noise_result["splits"] == 70 and edge_result["splits"] == 70


def test_pbo_validates_shape_and_partitions():
    rows = [_series(64, seed=i) for i in range(3)]
    with pytest.raises(MultipleTestingError):
        probability_of_backtest_overfitting(rows[:1])
    with pytest.raises(MultipleTestingError):
        probability_of_backtest_overfitting([_series(64), _series(65)])
    with pytest.raises(MultipleTestingError):
        probability_of_backtest_overfitting(rows, partitions=7)
    with pytest.raises(MultipleTestingError):
        probability_of_backtest_overfitting(rows, partitions=2)
    with pytest.raises(MultipleTestingError):
        probability_of_backtest_overfitting([_series(63), _series(63)], partitions=7)
    with pytest.raises(MultipleTestingError):
        probability_of_backtest_overfitting([_series(60), _series(60)], partitions=0)


def test_bootstrap_interval_contains_the_point_estimate_and_is_seeded():
    returns = _strong(500)
    first = bootstrap_sharpe_interval(returns, n_boot=400, seed=3)
    second = bootstrap_sharpe_interval(returns, n_boot=400, seed=3)
    other = bootstrap_sharpe_interval(returns, n_boot=400, seed=4)
    assert first == second
    assert first["lower"] <= first["sharpe_per_period"] <= first["upper"]
    assert (first["lower"], first["upper"]) != (other["lower"], other["upper"])
    assert first["authority"] == "advisory_research_evidence_only"


def test_bootstrap_validates_arguments():
    returns = _strong(100)
    with pytest.raises(MultipleTestingError):
        bootstrap_sharpe_interval(returns, n_boot=10)
    with pytest.raises(MultipleTestingError):
        bootstrap_sharpe_interval(returns, confidence=1.0)
    with pytest.raises(MultipleTestingError):
        bootstrap_sharpe_interval(returns, seed=1.5)
    with pytest.raises(MultipleTestingError):
        bootstrap_sharpe_interval([0.0, 0.0, 0.0])
