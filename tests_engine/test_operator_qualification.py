"""CA: operator thresholds are evaluated only on complete supplied metrics."""
import pytest

from icarus_engine.qualification.assess import assess_trade_metrics
from icarus_engine.qualification.operator_goal import GOAL


FAMILY = "clock_minutes"


def _hold(**changes):
    report = dict(
        win_rate=85.0, trades=200, trades_per_day=1.5, mean_hold=8.0,
        expectancy=300.0, runner_legs=0, consistency=0.6,
        positive_block_rate=75.0, top_decile_share=40.0,
        streak_vs_random=1.2, streak_ratio=3.0, mean_run_ratio=1.8,
        hold_p90=18.0, same_bar_rate=1.0, hold_asymmetry=1.67,
        hold_drift=0.05, r_per_bar=37.5, overnight_rate=0.0,
        overnight_net_share=0.0,
    )
    report.update(changes)
    return report


def test_complete_operator_metrics_can_pass_without_execution_authority():
    assert GOAL.min_win_rate == 82.0 and GOAL.min_runner_win_rate == 90.0
    report = assess_trade_metrics(_hold(), {"win_rate": 85.0, "expectancy": 300.0},
                                  tf_minutes=20, chart_family=FAMILY)
    assert report["status"] == "thresholds_met_on_supplied_metrics"
    assert report["candidate_qualified"] is False
    assert report["trade_tape_verified"] is False
    assert report["execution_authorized"] is False


def test_missing_tune_or_metric_is_insufficient_not_a_zero_value():
    assert assess_trade_metrics(_hold(), None, tf_minutes=20, chart_family=FAMILY)["status"] == "insufficient_evidence"
    report = assess_trade_metrics(_hold(top_decile_share=None),
                                  {"win_rate": 85.0, "expectancy": 300.0},
                                  tf_minutes=20, chart_family=FAMILY)
    assert report["status"] == "insufficient_evidence"
    assert "hold.top_decile_share" in report["missing"]


def test_tune_and_runner_thresholds_are_enforced():
    weak = assess_trade_metrics(_hold(), {"win_rate": 70.0, "expectancy": 300.0},
                                tf_minutes=20, chart_family=FAMILY)
    assert weak["status"] == "thresholds_failed"
    assert any("tune win" in gap for gap in weak["shortfall"])
    runner = _hold(runner_legs=40, runner_win_rate=95.0,
                   tp1_rate=20.0, tp2_rate=18.0, tp_gap_pp=2.0)
    incomplete = assess_trade_metrics(runner, {"win_rate": 85.0, "expectancy": 300.0},
                                      tf_minutes=20, chart_family=FAMILY)
    assert incomplete["status"] == "insufficient_evidence"
    assert "tune.tp_gap_pp" in incomplete["missing"]
    tune = {"win_rate": 85.0, "expectancy": 300.0,
            "runner_win_rate": 95.0, "tp_gap_pp": 2.0}
    assert assess_trade_metrics(runner, tune, tf_minutes=20,
                                chart_family=FAMILY)["status"] == "thresholds_met_on_supplied_metrics"
    assert assess_trade_metrics(runner, {**tune, "tp_gap_pp": 20.0},
                                tf_minutes=20, chart_family=FAMILY)["status"] == "thresholds_failed"


def test_nonfinite_metric_or_unknown_timeframe_cannot_pass():
    tune = {"win_rate": 85.0, "expectancy": 300.0}
    assert assess_trade_metrics(_hold(win_rate=float("nan")), tune,
                                tf_minutes=20, chart_family=FAMILY)["status"] == "insufficient_evidence"
    assert assess_trade_metrics(_hold(), tune,
                                tf_minutes=0, chart_family=FAMILY)["status"] == "insufficient_evidence"
    assert assess_trade_metrics(_hold(runner_legs=-1), tune,
                                tf_minutes=20, chart_family=FAMILY)["status"] == "insufficient_evidence"
    assert assess_trade_metrics(_hold(), tune, tf_minutes=20,
                                chart_family="range")["status"] == "insufficient_evidence"


_RUNNER_TUNE = {"win_rate": 85.0, "expectancy": 300.0,
                "runner_win_rate": 95.0, "tp_gap_pp": 0.0}


@pytest.mark.parametrize("hold_changes,tune", [
    # A win rate is a percentage. 8200 is not a better 82.
    ({"win_rate": 8200.0}, {"win_rate": 85.0, "expectancy": 300.0}),
    ({"positive_block_rate": 175.0}, {"win_rate": 85.0, "expectancy": 300.0}),
    # Rates cannot be negative; GOAL only tests the upper bounds it names.
    ({"same_bar_rate": -5.0}, {"win_rate": 85.0, "expectancy": 300.0}),
    ({"overnight_rate": -1.0}, {"win_rate": 85.0, "expectancy": 300.0}),
    # TP2 only exists on a runner leg, and runner legs are a subset of trades.
    ({"tp2_rate": 90.0}, {"win_rate": 85.0, "expectancy": 300.0}),
    ({"runner_legs": 250, "runner_win_rate": 95.0, "tp1_rate": 95.0,
      "tp2_rate": 95.0, "tp_gap_pp": 0.0}, _RUNNER_TUNE),
    # 200 positions cannot contain 40 runner legs at a 45% TP2 fill rate.
    ({"runner_legs": 40, "runner_win_rate": 95.0, "tp1_rate": 45.0,
      "tp2_rate": 45.0, "tp_gap_pp": 0.0}, _RUNNER_TUNE),
    ({"mean_hold": -8.0}, {"win_rate": 85.0, "expectancy": 300.0}),
    ({"consistency": -0.5}, {"win_rate": 85.0, "expectancy": 300.0}),
    # 1 - variation/mean cannot exceed one for a real tape.
    ({"consistency": 2.0}, {"win_rate": 85.0, "expectancy": 300.0}),
    # Optional metrics, when supplied, still have to be real numbers.
    ({"tp1_rate": float("nan")}, {"win_rate": 85.0, "expectancy": 300.0}),
    ({"runner_win_rate": float("nan")}, {"win_rate": 85.0, "expectancy": 300.0}),
    # A top-decile share is a percentage, and a TP gap is an absolute distance.
    ({"top_decile_share": -10.0}, {"win_rate": 85.0, "expectancy": 300.0}),
    ({"runner_legs": 40, "runner_win_rate": 95.0, "tp1_rate": 20.0,
      "tp2_rate": 18.0, "tp_gap_pp": -50.0}, _RUNNER_TUNE),
    # A gap between two percentage rates cannot exceed 100 points.
    ({"runner_legs": 40, "runner_win_rate": 95.0, "tp1_rate": 20.0,
      "tp2_rate": 18.0, "tp_gap_pp": 150.0}, _RUNNER_TUNE),
    ({"runner_legs": 40, "runner_win_rate": 95.0, "tp1_rate": 20.0,
      "tp2_rate": 18.0, "tp_gap_pp": 2.0},
     {"win_rate": 85.0, "expectancy": 300.0, "runner_win_rate": 95.0,
      "tp_gap_pp": -50.0}),
])
def test_incoherent_declared_metrics_fail_closed(hold_changes, tune):
    report = assess_trade_metrics(_hold(**hold_changes), tune,
                                  tf_minutes=20, chart_family=FAMILY)
    assert report["status"] == "insufficient_evidence"
    assert report["candidate_qualified"] is False
    assert report["execution_authorized"] is False
    assert report["missing"] == []
    assert report["invalid"]


def test_incoherent_tune_percentage_fails_closed():
    report = assess_trade_metrics(_hold(), {"win_rate": 8500.0, "expectancy": 300.0},
                                  tf_minutes=20, chart_family=FAMILY)
    assert report["status"] == "insufficient_evidence"
    assert any("tune.win_rate" in item for item in report["invalid"])


def test_top_decile_share_above_100_is_a_threshold_failure_not_impossible():
    # A concentrated tape can make the best decile exceed total net profit when
    # the rest of the book loses. That is a genuine metric the gate must reject
    # on its 65% limit, not an out-of-range percentage.
    report = assess_trade_metrics(_hold(top_decile_share=150.0),
                                  {"win_rate": 85.0, "expectancy": 300.0},
                                  tf_minutes=20, chart_family=FAMILY)
    assert report["status"] == "thresholds_failed"
    assert any("top-decile" in gap for gap in report["shortfall"])


def test_pinned_gate_rejects_negative_impossible_metrics_directly():
    from icarus_engine.qualification.operator_goal import GOAL
    tune = {"win_rate": 85.0, "expectancy": 300.0}
    assert GOAL.clears(_hold(top_decile_share=-10.0), tune, tf_minutes=20) is False
    assert GOAL.clears(_hold(streak_vs_random=-1.0), tune, tf_minutes=20) is False
    runner = _hold(runner_legs=40, runner_win_rate=95.0, tp1_rate=20.0,
                   tp2_rate=18.0, tp_gap_pp=-50.0)
    assert GOAL.clears(runner, _RUNNER_TUNE, tf_minutes=20) is False


def test_pinned_gate_fails_closed_on_missing_or_non_numeric_metrics():
    from icarus_engine.qualification.operator_goal import GOAL
    tune = {"win_rate": 85.0, "expectancy": 300.0}
    for value in (None, "high", float("nan"), float("inf")):
        assert GOAL.clears(_hold(top_decile_share=value), tune, tf_minutes=20) is False
        assert GOAL.clears(_hold(streak_vs_random=value), tune, tf_minutes=20) is False
    gaps = GOAL.shortfall(_hold(top_decile_share=None, streak_vs_random=None), tf_minutes=20)
    assert any("top-decile" in gap for gap in gaps)
    assert any("streak-vs-random" in gap for gap in gaps)


def test_pinned_gate_requires_complete_hold_and_tune_reports():
    from icarus_engine.qualification.operator_goal import GOAL
    tune = {"win_rate": 85.0, "expectancy": 300.0}
    for field in ("top_decile_share", "streak_vs_random", "runner_legs",
                  "same_bar_rate", "overnight_rate", "hold_drift"):
        hold = _hold()
        hold.pop(field)
        assert GOAL.clears(hold, tune, tf_minutes=20) is False
        assert any(field.replace("_", "-") in gap
                   for gap in GOAL.shortfall(hold, tf_minutes=20))
    assert GOAL.clears(_hold(), None, tf_minutes=20) is False


def test_pinned_gate_requires_a_positive_numeric_timeframe_and_whole_counts():
    from icarus_engine.qualification.operator_goal import GOAL
    tune = {"win_rate": 85.0, "expectancy": 300.0}
    for tf in (None, 0, -20, True, "20"):
        assert GOAL.clears(_hold(), tune, tf_minutes=tf) is False
        assert any("tf_minutes" in gap for gap in GOAL.shortfall(_hold(), tf_minutes=tf))
    for field, value in (("trades", 150.5), ("trades", True), ("runner_legs", 40.5),
                         ("runner_legs", -1)):
        hold = _hold()
        hold[field] = value
        assert GOAL.clears(hold, tune, tf_minutes=20) is False


def test_direct_pinned_gate_rejects_impossible_metric_shapes():
    from icarus_engine.qualification.operator_goal import GOAL
    tune = {"win_rate": 85.0, "expectancy": 300.0}
    runner_tune = {"win_rate": 85.0, "expectancy": 300.0,
                   "runner_win_rate": 95.0, "tp_gap_pp": 0.0}
    cases = [
        (_hold(win_rate=150.0), tune),
        (_hold(positive_block_rate=175.0), tune),
        (_hold(tp1_rate=150.0, tp2_rate=150.0, tp_gap_pp=0.0), tune),
        (_hold(runner_legs=250, runner_win_rate=95.0, tp1_rate=95.0,
               tp2_rate=95.0, tp_gap_pp=0.0), runner_tune),
        (_hold(runner_legs=40, runner_win_rate=95.0, tp1_rate=95.0,
               tp2_rate=95.0, tp_gap_pp=0.0), runner_tune),
        (_hold(tp2_rate=95.0), tune),
        (_hold(consistency=2.0), tune),
        (_hold(tp1_rate=float("nan")), tune),
        (_hold(tp2_rate=float("nan")), tune),
        (_hold(runner_win_rate=float("nan")), tune),
    ]
    for hold, tune_report in cases:
        assert GOAL.clears(hold, tune_report, tf_minutes=20) is False
        assert GOAL.shortfall(hold, tf_minutes=20)


def test_negative_or_over_100_tp_gap_fails_even_without_a_runner():
    from icarus_engine.qualification.operator_goal import GOAL
    tune = {"win_rate": 85.0, "expectancy": 300.0}
    assert GOAL.clears(_hold(tp_gap_pp=-50.0), tune, tf_minutes=20) is False
    assert GOAL.clears(_hold(tp_gap_pp=150.0), tune, tf_minutes=20) is False


def test_single_target_shortfall_does_not_invent_tp_legs():
    from icarus_engine.qualification.operator_goal import GOAL
    gaps = GOAL.shortfall(_hold(), tf_minutes=20)
    assert not any("tp1_rate" in gap or "tp2_rate" in gap for gap in gaps)


def test_score_does_not_reward_a_zero_win_runner_or_negative_gap():
    from icarus_engine.qualification.operator_goal import GOAL
    runner = _hold(runner_legs=40, runner_win_rate=0.0, tp1_rate=20.0,
                   tp2_rate=18.0, tp_gap_pp=2.0)
    good = {**runner, "runner_win_rate": 95.0}
    assert GOAL.score(runner) < GOAL.score(good)
    assert GOAL.score(_hold(tp_gap_pp=-50.0)) < GOAL.score(_hold(tp_gap_pp=2.0))
