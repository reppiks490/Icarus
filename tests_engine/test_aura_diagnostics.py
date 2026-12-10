"""Independent arithmetic oracles for descriptive evidence diagnostics."""
import math
import pytest

from icarus_engine.ascendancy.aura_diagnostics import (
    probability_diagnostics, empirical_drift, equity_diagnostics,
    cost_sensitivity, stationary_block_summary,
)


def test_binary_scores_and_reliability_have_explicit_row_and_group_weights():
    rows = [{"sample_id": "a", "decision_at": 10, "probability": .8, "target": 1},
            {"sample_id": "b", "decision_at": 20, "probability": .2, "target": 1},
            {"sample_id": "c", "decision_at": 20, "probability": .6, "target": 0}]
    result = probability_diagnostics(rows, bins=5)
    expected = [.04, .64, .36]
    assert result["row_weighted"]["brier"] == pytest.approx(sum(expected) / 3)
    assert result["decision_group_weighted"]["brier"] == pytest.approx((.04 + (.64 + .36) / 2) / 2)
    assert result["row_weighted"]["log_loss"] == pytest.approx(-math.log(.8 * .2 * .4) / 3)
    assert sum(row["count"] for row in result["reliability_bins"]) == 3
    assert result["calibration_guarantee_established"] is False


def test_probability_boundaries_and_duplicate_samples():
    rows = [{"sample_id": "a", "decision_at": 1, "probability": 0.0, "target": 1},
            {"sample_id": "b", "decision_at": 2, "probability": 1.0, "target": 0}]
    result = probability_diagnostics(rows)
    assert result["row_weighted"]["brier"] == 1
    assert math.isfinite(result["row_weighted"]["log_loss"])
    assert result["clipped_probability_count"] == 2
    with pytest.raises(ValueError, match="duplicate"):
        probability_diagnostics(rows + rows[:1])


def test_empirical_drift_exact_ties_translation_and_window_refusal():
    reference = [{"at": i, "value": value} for i, value in enumerate([0, 1, 1, 2])]
    current = [{"at": i + 10, "value": value + 2} for i, value in enumerate([0, 1, 1, 2])]
    result = empirical_drift(reference, current, reference_window={"start_at": 0, "end_at": 4},
                             current_window={"start_at": 10, "end_at": 14})
    assert result["wasserstein_1"] == 2
    assert result["ks_distance"] == .75
    assert result["p_value"] is None
    with pytest.raises(ValueError, match="window"):
        empirical_drift(reference, current, reference_window={"start_at": 0, "end_at": 11},
                        current_window={"start_at": 10, "end_at": 14})


def test_equity_drawdown_and_discrete_empirical_tail():
    result = equity_diagnostics([{"at": i, "equity": x} for i, x in enumerate([100, 110, 99, 99, 118.8])],
                                tail_fraction=.5)
    assert result["net_return"] == pytest.approx(.188)
    assert result["maximum_drawdown_fraction_of_running_peak"] == pytest.approx(.1)
    assert result["maximum_drawdown_currency"] == 11
    assert result["empirical_upper_tail_mean_loss"] == pytest.approx(.05)
    assert result["tail_sample_count"] == 2
    assert result["future_tail_guarantee_established"] is False


def test_cost_sensitivity_uses_actual_both_sided_units_and_instrument_values():
    fills = [{"qty": 2, "tick": .25, "multiplier": 50},
             {"qty": 2, "tick": .25, "multiplier": 50}]
    result = cost_sensitivity(100, fills, [{"name": "stress", "commission_per_unit": 1, "slippage_ticks": 2}])
    assert result["scenarios"][0]["additional_cost"] == 104
    assert result["scenarios"][0]["net_profit"] == -4
    assert result["fills_reexecuted"] is False


def test_stationary_resampling_constant_oracle_and_deterministic_indices():
    result = stationary_block_summary([3.0] * 12, mean_block_length=3, replicates=99, seed=17)
    assert result["resampled_mean_quantiles"] == {"q025": 3, "q50": 3, "q975": 3}
    assert result["resample_indices_sha256"]
    assert result["coverage_guarantee_established"] is False
    varying = stationary_block_summary(list(range(12)), mean_block_length=3, replicates=99, seed=17)
    assert varying == stationary_block_summary(list(range(12)), mean_block_length=3, replicates=99, seed=17)
    assert varying["resample_indices_sha256"] == result["resample_indices_sha256"]
    assert varying["resampled_mean_quantiles"]["q025"] < varying["resampled_mean_quantiles"]["q975"]


@pytest.mark.parametrize("bad", [True, math.nan, math.inf, -1, 2])
def test_invalid_probabilities_do_not_create_diagnostics(bad):
    with pytest.raises(ValueError):
        probability_diagnostics([{"sample_id": "a", "decision_at": 1, "probability": bad, "target": 1}])


@pytest.mark.parametrize("kwargs", [{"replicates": 1001}, {"mean_block_length": 0}, {"seed": True}])
def test_resampling_budget_is_bounded(kwargs):
    config = {"mean_block_length": 2, "replicates": 99, "seed": 17}
    config.update(kwargs)
    with pytest.raises(ValueError):
        stationary_block_summary([0, 1, 2, 3], **config)


def test_nonpositive_equity_preserves_capital_and_currency_without_negative_base_returns():
    points = [{"at": i, "equity": value} for i, value in enumerate([100, 0, -20, -10])]
    result = equity_diagnostics(points, initial_equity=100)
    assert result["net_change_currency"] == -110
    assert result["net_return"] == pytest.approx(-1.1)
    assert result["maximum_drawdown_currency"] == 120
    assert result["maximum_drawdown_fraction_of_running_peak"] == pytest.approx(1.2)
    assert result["maximum_drawdown_fraction_of_initial_equity"] == pytest.approx(1.2)
    assert result["increment_count"] == 4
    assert result["nonpositive_increment_base_count"] == 2
    assert result["availability"] == "PARTIAL"
    for name in ("tail_sample_count", "empirical_loss_quantile", "empirical_upper_tail_mean_loss"):
        assert result[name] is None
        assert result["unavailable_quantities"][name]["code"] == "NONPOSITIVE_INCREMENT_BASE"
    assert points[-1]["equity"] == -10


@pytest.mark.parametrize("equity", [0, -10])
def test_a_nonpositive_terminal_mark_is_a_loss_from_a_positive_base(equity):
    result = equity_diagnostics([{"at": 1, "equity": 100}, {"at": 2, "equity": equity}])
    assert result["availability"] == "AVAILABLE"
    assert result["empirical_upper_tail_mean_loss"] == pytest.approx(1 - equity / 100)
    assert result["unavailable_quantities"] == {}


@pytest.mark.parametrize("initial", [0, -100])
def test_nonpositive_initial_equity_has_no_capital_percentage_interpretation(initial):
    result = equity_diagnostics([{"at": 1, "equity": initial}, {"at": 2, "equity": initial - 10}])
    assert result["net_change_currency"] == -10
    assert result["maximum_drawdown_currency"] == 10
    assert result["net_return"] is None
    assert result["maximum_drawdown_fraction_of_initial_equity"] is None
    assert result["maximum_drawdown_fraction_of_running_peak"] is None
    assert result["unavailable_quantities"]["net_return"]["code"] == "NONPOSITIVE_INITIAL_EQUITY"


def test_finite_economics_have_no_arbitrary_currency_cap_and_overflow_is_explicit():
    result = equity_diagnostics([{"at": 1, "equity": 1e308}, {"at": 2, "equity": -1e308}])
    assert result["net_return"] == -2
    assert result["maximum_drawdown_fraction_of_running_peak"] == 2
    assert result["empirical_upper_tail_mean_loss"] == 2
    assert result["net_change_currency"] is result["maximum_drawdown_currency"] is None
    assert result["unavailable_quantities"]["net_change_currency"]["code"] == "NONFINITE_RESULT"
    assert result["availability"] == "PARTIAL"


@pytest.mark.parametrize("bad", [True, math.nan, math.inf, -math.inf])
def test_nonfinite_economics_and_unordered_clock_are_refused(bad):
    with pytest.raises(ValueError):
        equity_diagnostics([{"at": 1, "equity": 100}, {"at": 2, "equity": bad}])
    with pytest.raises(ValueError):
        cost_sensitivity(bad, [{"qty": 1, "tick": 1, "multiplier": 1}],
                         [{"name": "stress", "commission_per_unit": 1, "slippage_ticks": 1}])
    with pytest.raises(ValueError):
        equity_diagnostics([{"at": 2, "equity": 100}, {"at": 1, "equity": 110}])


def economic_replay_payload(control):
    """Preregister economics before hashing; retain the real native producer."""
    from tests_engine.test_aura_replay_worker import replay_payload
    capital, commission, quantity, multiplier = {
        "ordinary": (100000.0, 1.0, 1, 2.0),
        "nonpositive_equity": (10.0, 1000.0, 1, 2.0),
        "high_capital": (1e13, 1.0, 1, 2.0),
        "large_profit": (1e15, 1.0, 100, 1e8),
    }[control]
    def mutate(dataset, bundle):
        protocol = bundle["protocol"]
        protocol["capital_per_instrument"] = capital
        protocol["costs"]["commission_per_contract_per_fill"] = commission
        protocol["score_to_position"]["quantity"] = quantity
        for instrument in bundle["instruments"]:
            instrument["multiplier"] = multiplier
            instrument["asset_spec"].update(capital=capital, commission=commission, multiplier=multiplier)
    return replay_payload(mutation=mutate)


@pytest.mark.parametrize("control", ["nonpositive_equity", "high_capital", "large_profit"])
def test_actual_native_economic_domains_remain_diagnostic_after_validation(control, monkeypatch):
    from copy import deepcopy
    from icarus_engine.ascendancy import aura_replay_worker as replay
    from icarus_engine.ascendancy.aura_diagnostics import from_replay_report
    payload = economic_replay_payload(control)
    report = replay.evaluate_payload(payload)
    assert report["assessment_state"] == "measured", report.get("error")
    assert report["native_replays_completed"] == 8
    replay.validate_report(report, payload["manifest"])
    original = deepcopy(report)
    def forbidden(*args, **kwargs):
        raise AssertionError("diagnostics must consume existing native evidence")
    monkeypatch.setattr(replay, "run_backtest", forbidden)
    result = from_replay_report(report, payload["manifest"])
    for role in ("baseline", "candidate"):
        assert result[role]["cost_sensitivity"]["base_net_profit"] == report["metrics"][role + "_net_profit"]
        assert result[role]["cost_sensitivity"]["fill_count"] == 8
        assert result[role]["risk"]["initial_equity"] == report["metrics"]["allocated_capital"]
    if control == "nonpositive_equity":
        assert report["outcome"] == "FAIL"
        assert result["availability"] == "PARTIAL"
        assert result["candidate"]["risk"]["empirical_upper_tail_mean_loss"] is None
        assert result["candidate"]["risk"]["net_change_currency"] == -7688
    else:
        assert result["availability"] == "AVAILABLE"
        assert result["candidate"]["risk"]["initial_equity"] > 1e12
    if control == "large_profit":
        assert report["metrics"]["baseline_net_profit"] == -1_640_000_000_800
        assert report["metrics"]["candidate_net_profit"] == 1_559_999_999_200
        assert result["candidate"]["cost_sensitivity"]["scenarios"][0]["additional_cost"] == 40_000_000_000
    assert report == original
    altered = deepcopy(report)
    altered["diagnostics"]["native_results"][0]["native_replay"]["equity_path"][-1]["equity"] += 1
    with pytest.raises(ValueError):
        from_replay_report(altered, payload["manifest"])


def test_actual_native_replay_diagnostics_consume_verified_fills_without_reexecution(monkeypatch):
    from tests_engine.test_aura_replay_worker import replay_payload
    from icarus_engine.ascendancy import aura_replay_worker as replay
    from icarus_engine.ascendancy.aura_diagnostics import from_replay_report
    payload = replay_payload()
    report = replay.evaluate_payload(payload)
    def forbidden(*args, **kwargs):
        raise AssertionError("diagnostic replay must consume retained evidence")
    monkeypatch.setattr(replay, "run_backtest", forbidden)
    result = from_replay_report(report, payload["manifest"])
    costs = result["candidate"]["cost_sensitivity"]
    assert costs["fill_count"] == 8
    assert costs["base_net_profit"] == 304
    assert costs["scenarios"][0]["additional_cost"] == 8
    assert costs["scenarios"][1]["net_profit"] == 288
    assert result["execution_authorized"] is False


def test_explicit_initial_equity_includes_first_mark_loss_without_inventing_time():
    points = [{"at": 10, "equity": 90}, {"at": 20, "equity": 110}]
    result = equity_diagnostics(points, initial_equity=100, tail_fraction=.5)
    assert points == [{"at": 10, "equity": 90}, {"at": 20, "equity": 110}]
    assert result["point_count"] == 2
    assert result["initial_equity"] == 100
    assert result["initial_equity_basis"] == "declared_before_first_mark"
    assert result["increment_count"] == 2
    assert result["net_return"] == pytest.approx(.1)
    assert result["maximum_drawdown_currency"] == 10
    assert result["maximum_drawdown_fraction_of_running_peak"] == pytest.approx(.1)
    assert result["empirical_upper_tail_mean_loss"] == pytest.approx(.1)


def test_native_window_start_on_entry_retains_declared_capital_and_opening_cost(monkeypatch):
    from tests_engine.test_aura_replay_worker import BASE, replay_payload
    from icarus_engine.ascendancy import aura_replay_worker as replay
    from icarus_engine.ascendancy.aura_diagnostics import from_replay_report
    payload = replay_payload(mutation=lambda dataset, bundle: bundle["protocol"].update(window_start=BASE + 60))
    report = replay.evaluate_payload(payload)
    assert report["outcome"] == "PASS"
    assert report["metrics"]["candidate_net_profit"] == 304
    def forbidden(*args, **kwargs):
        raise AssertionError("diagnostics must consume the actual retained replay")
    monkeypatch.setattr(replay, "run_backtest", forbidden)
    risk = from_replay_report(report, payload["manifest"])["candidate"]["risk"]
    assert risk["net_return"] == pytest.approx(.00076)
    assert risk["maximum_drawdown_currency"] == 8
    assert risk["maximum_drawdown_fraction_of_running_peak"] == pytest.approx(.00002)
    assert risk["empirical_upper_tail_mean_loss"] == pytest.approx(.00002)
    assert risk["point_count"] == risk["increment_count"] == 5
    assert risk["initial_equity"] == 400000
