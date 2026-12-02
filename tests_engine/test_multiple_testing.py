import json
import math

import pytest

from icarus_engine.multiple_testing import family_summary, holm_adjusted, holm_decisions
from icarus_engine.omnivision.trials import TrialLedger, TrialRecord


def test_holm_adjustment_is_familywise_and_order_preserving():
    assert holm_adjusted([0.01, 0.04, 0.03]) == (0.03, 0.06, 0.06)
    assert holm_adjusted([0.5]) == (0.5,)
    assert holm_adjusted([]) == ()
    assert holm_decisions([0.01, 0.04, 0.03]) == (True, False, False)


@pytest.mark.parametrize("values", [[-0.01], [1.01], [math.nan], [math.inf], [True], ["0.1"]])
def test_holm_rejects_invalid_p_values(values):
    with pytest.raises(ValueError):
        holm_adjusted(values)


def test_family_summary_is_research_only_and_complete():
    report = family_summary([0.01, 0.04], alpha=0.05)
    assert report["method"] == "holm_bonferroni"
    assert report["family_size"] == 2
    assert report["adjusted_p_values"] == [0.02, 0.04]
    assert report["rejected"] == [True, True]
    assert report["complete_family"] is True
    assert report["execution_authorized"] is False
    assert report["production_decision_authorized"] is False


def _trial(p_value, *, family="b" * 64, metrics=None):
    return TrialRecord.build(
        hypothesis_id="a" * 64,
        hypothesis_family_id=family,
        parent_trial_ids=(),
        generation_method="manual_hypothesis",
        feature_config_hash=(str(p_value).replace(".", "") * 32)[:64].ljust(64, "c"),
        dataset_snapshot_hashes=("d" * 64,),
        train_start=10, train_end=20, validation_start=20, validation_end=30,
        holdout_start=30, holdout_end=40, code_hash="e" * 64, config_hash="f" * 64,
        decision_at=40,
        metrics=metrics if metrics is not None else (("p_value", p_value),),
        cost_assumptions=(("slippage_bps", 1.0),),
        status="passed", rejection_reason=None, family_memberships=("family-a",),
        execution_authorized=False,
    )


def test_trial_ledger_adjusts_the_complete_durable_family(tmp_path):
    ledger = TrialLedger(tmp_path / "trials.sqlite3")
    for p_value in (0.01, 0.04, 0.03):
        item = _trial(p_value)
        ledger.record(item, recorded_at=item.decision_at)
    report = ledger.family_multiple_testing("b" * 64)
    assert report["status"] == "available"
    assert report["family_size"] == 3
    assert report["adjusted_p_values"] == [0.03, 0.06, 0.06]
    assert report["rejected"] == [True, False, False]
    assert report["execution_authorized"] is False


def test_trial_ledger_refuses_to_drop_a_trial_missing_the_metric(tmp_path):
    ledger = TrialLedger(tmp_path / "trials.sqlite3")
    first = _trial(0.01)
    missing = _trial(0.02, metrics=(("correlation", 0.2),))
    ledger.record(first, recorded_at=first.decision_at)
    ledger.record(missing, recorded_at=missing.decision_at)
    report = ledger.family_multiple_testing("b" * 64)
    assert report["status"] == "unavailable"
    assert report["reason"] == "missing_metric"
    assert missing.trial_id in report["missing_trial_ids"]


def test_trial_ledger_empty_family_has_no_multiple_testing_claim(tmp_path):
    ledger = TrialLedger(tmp_path / "trials.sqlite3")
    report = ledger.family_multiple_testing("b" * 64)
    assert report["status"] == "unavailable"
    assert report["reason"] == "no_recorded_attempts"


def test_icarus_engine_trials_cli_prints_family_evidence(tmp_path, capsys):
    from icarus_engine.cli import main

    ledger = TrialLedger(tmp_path / "trials.sqlite3")
    item = _trial(0.01)
    ledger.record(item, recorded_at=item.decision_at)
    assert main(["trials", "--db", str(tmp_path / "trials.sqlite3"), "--family", "b" * 64]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "available"
    assert report["adjusted_p_values"] == [0.01]
    assert report["execution_authorized"] is False