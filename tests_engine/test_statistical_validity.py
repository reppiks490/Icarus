import math

import pytest

from icarus_engine.statistical_validity import (
    bootstrap_mean_interval,
    cscv_pbo,
    deflated_sharpe_ratio,
    family_search_burden,
    negative_control_check,
    parameter_neighborhood_stability,
    regime_holdout_matrix,
)


def test_single_trial_has_no_selection_threshold_and_never_authorizes():
    out = deflated_sharpe_ratio(1.0, 1, 0.05, 252)
    assert out["expected_max_sharpe"] == 0.0
    assert out["deflated_sharpe"] > 0.99
    assert out["passes"] is True
    assert out["execution_authorized"] is False
    assert out["production_decision_authorized"] is False


def test_more_trials_raise_the_threshold_and_lower_the_deflated_sharpe():
    one = deflated_sharpe_ratio(1.0, 1, 0.25, 252)
    ten = deflated_sharpe_ratio(1.0, 10, 0.25, 252)
    hundred = deflated_sharpe_ratio(1.0, 100, 0.25, 252)
    assert one["expected_max_sharpe"] == 0.0
    assert one["expected_max_sharpe"] < ten["expected_max_sharpe"]
    assert ten["expected_max_sharpe"] < hundred["expected_max_sharpe"]
    assert one["deflated_sharpe"] > ten["deflated_sharpe"] > hundred["deflated_sharpe"]


def test_higher_sharpe_variance_raises_the_selection_threshold():
    low = deflated_sharpe_ratio(1.5, 50, 0.01, 500)
    high = deflated_sharpe_ratio(1.5, 50, 0.5, 500)
    assert high["expected_max_sharpe"] > low["expected_max_sharpe"]
    assert high["deflated_sharpe"] < low["deflated_sharpe"]


def test_negative_observed_sharpe_cannot_pass_a_positive_threshold():
    out = deflated_sharpe_ratio(-0.5, 100, 0.25, 252)
    assert out["deflated_sharpe"] < 0.5
    assert out["passes"] is False


def test_deflated_sharpe_rejects_invalid_parameters():
    with pytest.raises(ValueError, match="observed_sharpe"):
        deflated_sharpe_ratio(math.nan, 10, 0.1, 252)
    with pytest.raises(ValueError, match="trial_count"):
        deflated_sharpe_ratio(1.0, 0, 0.1, 252)
    with pytest.raises(ValueError, match="sample_size"):
        deflated_sharpe_ratio(1.0, 10, 0.1, 1)
    with pytest.raises(ValueError, match="sharpe_variance"):
        deflated_sharpe_ratio(1.0, 10, -0.1, 252)
    with pytest.raises(ValueError, match="kurtosis"):
        deflated_sharpe_ratio(1.0, 10, 0.1, 252, kurtosis=0.5)
    with pytest.raises(ValueError, match="confidence"):
        deflated_sharpe_ratio(1.0, 10, 0.1, 252, confidence=1.0)


def test_cscv_dominant_config_has_zero_pbo():
    out = cscv_pbo(
        {"dominant": [1.0, 1.1] * 16, "inverted": [-1.0, -1.1] * 16},
        partitions=4,
    )
    assert out["pbo"] == 0.0
    assert out["overfit_splits"] == 0
    assert out["split_count"] == 6
    assert out["selected_counts"] == {"dominant": 6, "inverted": 0}
    assert out["execution_authorized"] is False
    assert out["production_decision_authorized"] is False


def test_cscv_rejects_one_observation_before_statistics():
    with pytest.raises(ValueError, match="at least two observations"):
        cscv_pbo({"a": [0.0], "b": [0.0]}, partitions=4)


def test_cscv_rejects_uneven_blocks_and_marks_partition_degeneracy():
    with pytest.raises(ValueError, match="divisible"):
        cscv_pbo({"a": [0.1, -0.1] * 10, "b": [0.1, -0.1] * 10}, partitions=8)
    result = cscv_pbo(
        {"a": [1.0, 1.0, 1.0, 1.0, 2.0, 2.0, 3.0, 3.0],
         "b": [1.0, 2.0, 1.0, 2.0, 1.0, 2.0, 1.0, 2.0]},
        partitions=4,
    )
    assert result["degenerate_splits"] > 0
    assert result["pbo_defined"] is False
    assert result["pbo"] is None


def test_cscv_detects_a_regime_inverted_selection():
    high = [1.0, 0.8] * 8
    low = [-0.2, -0.1] * 8
    first = high + high + low + low
    second = low + low + high + high
    out = cscv_pbo({"a": first, "b": second}, partitions=4)
    assert 0.0 < out["pbo"] < 1.0
    assert out["overfit_splits"] > 0
    assert out["selected_counts"]["a"] > 0
    assert out["selected_counts"]["b"] > 0


def test_cscv_rejects_zero_dispersion_and_invalid_shapes():
    with pytest.raises(ValueError, match="zero dispersion"):
        cscv_pbo({"flat": [0.0] * 20, "variable": [0.1, -0.1] * 10})
    with pytest.raises(ValueError, match="at least two"):
        cscv_pbo({"only": [0.0] * 20})
    with pytest.raises(ValueError, match="same length"):
        cscv_pbo({"a": [0.1, -0.1] * 10, "b": ([0.1, -0.1] * 9) + [0.1]})
    with pytest.raises(ValueError, match="even"):
        cscv_pbo({"a": [0.1, -0.1] * 10, "b": [0.1, -0.1] * 10}, partitions=5)
    with pytest.raises(ValueError, match="two observations per partition"):
        cscv_pbo({"a": [0.1, -0.1] * 3 + [0.1], "b": [0.1, -0.1] * 3 + [0.1]}, partitions=4)
    with pytest.raises(ValueError, match="max_combinations"):
        cscv_pbo({"a": [0.1, -0.1] * 10, "b": [0.1, -0.1] * 10}, partitions=4, max_combinations=1)


def test_bootstrap_is_deterministic_and_reports_the_observed_mean():
    first = bootstrap_mean_interval([0.0, 1.0, 2.0, 100.0], samples=500, seed=7)
    second = bootstrap_mean_interval([0.0, 1.0, 2.0, 100.0], samples=500, seed=7)
    assert first == second
    assert first["mean"] == 25.75
    assert first["lower"] <= first["mean"] <= first["upper"]
    assert first["execution_authorized"] is False


def test_bootstrap_constant_values_have_a_zero_width_interval():
    out = bootstrap_mean_interval([2.0, 2.0, 2.0], samples=100, seed=1)
    assert out["lower"] == out["upper"] == 2.0


def test_bootstrap_rejects_invalid_inputs():
    with pytest.raises(ValueError, match="non-empty"):
        bootstrap_mean_interval([])
    with pytest.raises(ValueError, match="finite"):
        bootstrap_mean_interval([1.0, math.inf])
    with pytest.raises(ValueError, match="samples"):
        bootstrap_mean_interval([1.0], samples=0)
    with pytest.raises(ValueError, match="confidence"):
        bootstrap_mean_interval([1.0], confidence=0.0)
    with pytest.raises(ValueError, match="seed"):
        bootstrap_mean_interval([1.0], seed=1.5)


def test_family_search_burden_counts_every_attempt_and_requires_correction():
    attempts = [
        {"config_hash": "c1", "dataset_snapshot_hashes": ("d1",), "status": "rejected"},
        {"config_hash": "c1", "dataset_snapshot_hashes": ("d1",), "status": "passed"},
        {"feature_config_hash": "c2", "dataset_snapshot_hashes": ("d1", "d2"), "status": "deferred"},
    ]
    out = family_search_burden(attempts)
    assert out["attempts_total"] == 3
    assert out["distinct_configs"] == 2
    assert out["distinct_datasets"] == 2
    assert out["evaluated_attempts"] == 2
    assert out["correction_required"] is True
    assert out["reason"] == "multiple_search_paths"
    assert out["execution_authorized"] is False


def test_family_search_burden_marks_single_attempt_and_empty_family():
    single = family_search_burden([
        {"config_hash": "c1", "dataset_snapshot_hashes": ("d1",), "status": "passed"},
    ])
    assert single["correction_required"] is False
    assert single["reason"] == "single_recorded_attempt"
    empty = family_search_burden([])
    assert empty["attempts_total"] == 0
    assert empty["correction_required"] is False
    assert empty["reason"] == "no_recorded_attempts"


def test_family_search_burden_rejects_missing_identity():
    with pytest.raises(ValueError, match="config hash"):
        family_search_burden([{"dataset_snapshot_hashes": ("d1",)}])
    with pytest.raises(ValueError, match="dataset_snapshot_hashes"):
        family_search_burden([{"config_hash": "c1"}])


def test_parameter_neighborhood_reports_a_stable_interior_optimum():
    out = parameter_neighborhood_stability([0, 1, 2, 3, 4], [0, 2, 4, 1, 0])
    assert out["best_index"] == 2
    assert out["best_parameter"] == 2
    assert out["is_interior"] is True
    assert out["is_local_max"] is True
    assert out["left_slope"] > 0 and out["right_slope"] < 0
    assert out["curvature"] < 0
    assert out["stable_local_optimum"] is True
    assert out["neighborhood_dispersion"] > 0
    assert out["execution_authorized"] is False
    assert out["production_decision_authorized"] is False


def test_parameter_neighborhood_flags_a_boundary_spike_as_unstable():
    out = parameter_neighborhood_stability([0, 1, 2, 3, 4], [10, 0, 0, 0, 0])
    assert out["best_index"] == 0
    assert out["is_interior"] is False
    assert out["left_slope"] is None and out["right_slope"] is None
    assert out["stable_local_optimum"] is False


def test_parameter_neighborhood_rejects_invalid_grids_and_shapes():
    with pytest.raises(ValueError, match="strictly increasing"):
        parameter_neighborhood_stability([0, 2, 1], [1, 2, 3])
    with pytest.raises(ValueError, match="same length"):
        parameter_neighborhood_stability([0, 1, 2], [1, 2])
    with pytest.raises(ValueError, match="at least three"):
        parameter_neighborhood_stability([0, 1], [1, 2])
    with pytest.raises(ValueError, match="neighborhood"):
        parameter_neighborhood_stability([0, 1, 2], [1, 2, 1], neighborhood=0)
    with pytest.raises(ValueError, match="finite"):
        parameter_neighborhood_stability([0, 1, 2], [1, math.nan, 1])


def test_regime_holdout_matrix_isolates_the_worst_regime():
    out = regime_holdout_matrix(["bull", "bull", "bear", "bear", "bear"],
                                [1, 3, -2, 0, -4])
    assert out["regime_count"] == 2
    assert out["regime_sample_counts"] == {"bull": 2, "bear": 3}
    assert out["regime_means"] == {"bull": 2.0, "bear": -2.0}
    assert out["worst_regime"] == "bear"
    assert out["worst_regime_mean"] == -2.0
    assert out["worst_observation"] == -4
    assert out["under_sampled_regimes"] == []
    assert out["execution_authorized"] is False


def test_regime_holdout_matrix_reports_under_sampled_regimes():
    out = regime_holdout_matrix(["a", "a", "b"], [1, 2, 3], min_samples=2)
    assert out["under_sampled_regimes"] == ["b"]
    assert out["worst_regime"] == "a"


def test_regime_holdout_matrix_rejects_invalid_labels_and_shapes():
    with pytest.raises(ValueError, match="same length"):
        regime_holdout_matrix(["a", "b"], [1])
    with pytest.raises(ValueError, match="non-empty string"):
        regime_holdout_matrix(["a", ""], [1, 2])
    with pytest.raises(ValueError, match="min_samples"):
        regime_holdout_matrix(["a"], [1], min_samples=0)


def test_negative_control_is_deterministic_and_detects_separation():
    first = negative_control_check([10, 11, 12, 13, 14], [0, 1, 2, 3, 4],
                                   permutations=500, seed=7)
    second = negative_control_check([10, 11, 12, 13, 14], [0, 1, 2, 3, 4],
                                    permutations=500, seed=7)
    assert first == second
    assert first["observed_difference"] == 10.0
    assert first["p_value"] < 0.05
    assert first["distinguishable"] is True
    assert first["indistinguishable"] is False
    assert first["control_method"] == "label_permutation"
    assert first["execution_authorized"] is False


def test_negative_control_flags_an_indistinguishable_candidate():
    out = negative_control_check([1, 2, 3], [1, 2, 3], permutations=200, seed=1)
    assert out["observed_difference"] == 0.0
    assert out["p_value"] == 1.0
    assert out["distinguishable"] is False
    assert out["indistinguishable"] is True


def test_negative_control_rejects_invalid_inputs():
    with pytest.raises(ValueError, match="at least two"):
        negative_control_check([1], [1, 2])
    with pytest.raises(ValueError, match="at least two"):
        negative_control_check([1, 2], [1])
    with pytest.raises(ValueError, match="alpha"):
        negative_control_check([1, 2], [1, 2], alpha=0)
    with pytest.raises(ValueError, match="permutations"):
        negative_control_check([1, 2], [1, 2], permutations=0)
    with pytest.raises(ValueError, match="finite"):
        negative_control_check([1, math.inf], [1, 2])
