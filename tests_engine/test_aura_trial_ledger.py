"""Executable accounting and exact fixed-family arithmetic regressions."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from itertools import product
import json
import math
import sqlite3

import pytest

from icarus_engine.ascendancy.aura_trial_ledger import (
    AuraTrialLedger, TrialLedgerIntegrityError, fixed_family_adjustments,
    exact_positive_group_tail,
)
from icarus_engine.ascendancy.aura_worker import canonical, digest


def protocol():
    return {
        "schema_version": "icarus-aura-fixed-study-v1", "name": "controlled-fixture",
        "source_repo": "reppiks490/Icarus", "source_commit": "1" * 40,
        "dataset_sha256": "2" * 64, "alpha": .05,
        "history_scope": "prospective_controlled_runner",
        "stopping_rule": "all_planned_or_resource_cap",
        "maximum_evaluations": 40, "maximum_wall_seconds": 120.0,
    }


def proposals(n=3):
    return [{"proposal_sha256": f"{i + 1:064x}", "candidate_id": None} for i in range(n)]


def usage(evaluations=0, wall=0.0, complete=True):
    return {"evaluations": evaluations, "wall_seconds": wall, "cost_units": 0.0,
            "accounting_complete": complete}


def terminal(ledger, study, ordinal, status="COMPLETED_PASS"):
    trial = ledger.claim_trial(study["study_id"], ordinal, proposals(ordinal + 1)[ordinal]["proposal_sha256"],
                               worker_id="controlled-worker")
    ledger.record_event(trial["trial_id"], "RUNNING", "run-" + str(ordinal), [], usage())
    return ledger.record_event(trial["trial_id"], status, "run-" + str(ordinal),
                               ["report-sha256:" + "a" * 64], usage(1, .2))


def test_fixed_study_idempotency_and_full_negative_inventory(tmp_path):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals())
    assert ledger.freeze_study(protocol(), proposals())["study_id"] == study["study_id"]
    terminal(ledger, study, 0)
    terminal(ledger, study, 1, "COMPLETED_FAIL")
    trial_id = ledger.snapshot(study["study_id"])["trials"][2]["trial_id"]
    ledger.record_event(trial_id, "REFUSED", "invalid-proposal", ["reason:invalid-contract"], usage())
    inventory = ledger.close_study(study["study_id"])
    assert inventory["complete"] is True
    assert inventory["planned_count"] == inventory["terminal_count"] == 3
    assert [t["status"] for t in inventory["trials"]] == ["COMPLETED_PASS", "COMPLETED_FAIL", "REFUSED"]
    assert inventory["resources"]["evaluations"] == 2
    assert inventory["resources"]["accounting_complete"] is True
    assert inventory["external_history_verified"] is False
    assert inventory["execution_authorized"] is False
    assert ledger.close_study(study["study_id"])["closure_sha256"] == inventory["closure_sha256"]


def test_incomplete_study_cannot_hide_pending_trial_or_offer_family_result(tmp_path):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(2))
    terminal(ledger, study, 0)
    with pytest.raises(ValueError, match="terminal"):
        ledger.close_study(study["study_id"])
    with pytest.raises(ValueError, match="closed"):
        fixed_family_adjustments(ledger.snapshot(study["study_id"]), {})
    assert ledger.snapshot(study["study_id"])["planned_count"] == 2


def test_terminal_replay_has_same_event_and_no_duplicate_charge(tmp_path):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(1))
    first = terminal(ledger, study, 0)
    again = ledger.record_event(first["trial_id"], "COMPLETED_PASS", "run-0",
                                ["report-sha256:" + "a" * 64], usage(1, .2))
    assert again["event_id"] == first["event_id"]
    assert again["idempotent"] is True
    assert ledger.snapshot(study["study_id"])["resources"]["evaluations"] == 1
    with pytest.raises(ValueError, match="different"):
        ledger.record_event(first["trial_id"], "COMPLETED_PASS", "run-0",
                            ["report-sha256:" + "b" * 64], usage(1, .2))


def test_exact_proposal_and_atomic_claim_ownership(tmp_path):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(1))
    with pytest.raises(ValueError, match="proposal"):
        ledger.claim_trial(study["study_id"], 0, "f" * 64, worker_id="wrong")
    def claim(worker):
        try:
            result = AuraTrialLedger(tmp_path).claim_trial(study["study_id"], 0,
                        proposals(1)[0]["proposal_sha256"], worker_id=worker)
            return "claimed", result
        except ValueError:
            return "refused", None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(claim, ["worker-a", "worker-b"]))
    assert sorted(r[0] for r in results) == ["claimed", "refused"]


def test_invalid_transition_and_closed_mutation_refused(tmp_path):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(1))
    tid = ledger.snapshot(study["study_id"])["trials"][0]["trial_id"]
    with pytest.raises(ValueError, match="transition"):
        ledger.record_event(tid, "COMPLETED_PASS", "fake", [], usage())
    terminal(ledger, study, 0)
    ledger.close_study(study["study_id"])
    with pytest.raises(ValueError):
        ledger.record_event(tid, "COMPLETED_FAIL", "changed", [], usage())


def test_unknown_interrupted_resources_remain_unknown(tmp_path):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(1))
    tid = ledger.claim_trial(study["study_id"], 0, proposals(1)[0]["proposal_sha256"],
                             worker_id="worker")["trial_id"]
    ledger.record_event(tid, "RUNNING", "lost", [], usage())
    ledger.record_event(tid, "INTERRUPTED", "lost", ["reason:host-stopped"],
                        {"evaluations": None, "wall_seconds": None, "cost_units": None,
                         "accounting_complete": False})
    result = ledger.close_study(study["study_id"])
    assert result["resources"]["accounting_complete"] is False
    assert result["resources"]["evaluations"] is None
    assert result["resources"]["known_evaluations"] == 0
    assert result["trials"][0]["status"] == "INTERRUPTED"


def test_hash_chain_and_database_immutability(tmp_path):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(1))
    terminal(ledger, study, 0)
    with sqlite3.connect(ledger.path) as con:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            con.execute("UPDATE events SET payload_json='{}'")
        con.execute("DROP TRIGGER aura_trial_event_update")
        con.execute("UPDATE events SET payload_json='{}' WHERE sequence=2")
    with pytest.raises(TrialLedgerIntegrityError):
        ledger.snapshot(study["study_id"])


def test_read_only_projection_does_not_create_state(tmp_path):
    before = set(tmp_path.rglob("*"))
    result = AuraTrialLedger.read_snapshot(tmp_path)
    assert result["available"] is False
    assert set(tmp_path.rglob("*")) == before


def test_fixed_family_counts_refused_and_cancelled_slots(tmp_path):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(3))
    terminal(ledger, study, 0)
    rows = ledger.snapshot(study["study_id"])["trials"]
    ledger.record_event(rows[1]["trial_id"], "REFUSED", "refused", [], usage())
    ledger.record_event(rows[2]["trial_id"], "CANCELLED_RESOURCE_CAP", "cap", [], usage())
    result = fixed_family_adjustments(ledger.close_study(study["study_id"]),
                                     {rows[0]["trial_id"]: .01})
    assert result["family_size"] == 3
    assert result["bonferroni"][rows[0]["trial_id"]] == pytest.approx(.03)
    assert result["bonferroni"][rows[1]["trial_id"]] == 1.0
    assert result["formal_error_control_established"] is False
    with pytest.raises(ValueError):
        fixed_family_adjustments(ledger.snapshot(study["study_id"]), {"unknown": .001})


def test_large_legal_history_closes_compactly_without_discarding_events(tmp_path):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(40))
    references = ["ref:" + "x" * 999 for _ in range(128)]
    for trial in study["trials"]:
        ledger.record_event(trial["trial_id"], "REFUSED", "large-admission", references, usage())
    closed = ledger.close_study(study["study_id"])
    assert closed["planned_count"] == closed["terminal_count"] == 40
    assert closed["complete"] is True
    assert all(trial["events"][0]["artifact_refs"] == references for trial in closed["trials"])
    assert ledger.close_study(study["study_id"])["closure_sha256"] == closed["closure_sha256"]
    assert AuraTrialLedger.read_snapshot(tmp_path)["studies"][0] == closed
    with sqlite3.connect(ledger.path) as con:
        retained = con.execute("SELECT payload_json FROM closures").fetchone()[0]
    assert len(retained.encode("utf-8")) < 65_536
    adjusted = fixed_family_adjustments(closed, {})
    assert adjusted["family_size"] == 40
    assert set(adjusted["bonferroni"].values()) == {1.0}


def test_compact_closure_still_binds_full_history_when_consuming_inventory(tmp_path):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(1))
    terminal(ledger, study, 0)
    inventory = ledger.close_study(study["study_id"])
    changed = deepcopy(inventory)
    changed["trials"][0]["events"][-1]["artifact_refs"] = ["changed:history"]
    with pytest.raises(ValueError, match="binding"):
        fixed_family_adjustments(changed, {})
    changed = deepcopy(inventory)
    changed["protocol"]["alpha"] = .1
    with pytest.raises(ValueError, match="binding"):
        fixed_family_adjustments(changed, {})


def test_existing_full_payload_closure_stays_readable_without_rewriting(tmp_path):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(1))
    terminal(ledger, study, 0)
    inventory = ledger.snapshot(study["study_id"])
    # This is the exact closure format written before compact closures existed.
    legacy_payload = {key: inventory[key] for key in ("study_id", "final_event_id", "trials", "resources")}
    legacy_sha, legacy_raw = digest(legacy_payload), canonical(legacy_payload)
    with sqlite3.connect(ledger.path) as con:
        con.execute("INSERT INTO closures VALUES (?,?,?)", (study["study_id"], legacy_sha, legacy_raw))
    restored = ledger.close_study(study["study_id"])
    assert restored["complete"] is True
    assert restored["closure_sha256"] == legacy_sha
    assert restored["closure_schema_version"] == "icarus-aura-trial-closure-v1"
    assert fixed_family_adjustments(restored, {})["family_size"] == 1
    changed = deepcopy(restored)
    changed["protocol"]["alpha"] = .1
    with pytest.raises(ValueError, match="binding"):
        fixed_family_adjustments(changed, {})
    with sqlite3.connect(ledger.path) as con:
        assert con.execute("SELECT closure_sha256,payload_json FROM closures").fetchone() == (legacy_sha, legacy_raw)


def test_nonobject_retained_closure_is_a_typed_integrity_failure(tmp_path):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(1))
    terminal(ledger, study, 0)
    ledger.close_study(study["study_id"])
    with sqlite3.connect(ledger.path) as con:
        con.execute("DROP TRIGGER aura_trial_closure_update")
        con.execute("UPDATE closures SET payload_json='[]'")
    with pytest.raises(TrialLedgerIntegrityError):
        ledger.snapshot(study["study_id"])


@pytest.mark.parametrize("value", [True, math.nan, math.inf, -.1, 1.1])
def test_invalid_family_p_values_refused(tmp_path, value):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(1))
    terminal(ledger, study, 0)
    inventory = ledger.close_study(study["study_id"])
    with pytest.raises(ValueError):
        fixed_family_adjustments(inventory, {inventory["trials"][0]["trial_id"]: value})


def test_exact_sign_tail_matches_enumeration_and_null_rejection_bound():
    for n in range(1, 8):
        counts = [sum(bits) for bits in product([0, 1], repeat=n)]
        for k in range(n + 1):
            expected = sum(v >= k for v in counts) / len(counts)
            got = exact_positive_group_tail(k, n)
            assert got["p_value"] == expected
            assert got["assumptions_verified"] is False
        for alpha in (.05, .1, .25, .5):
            rejection = sum(exact_positive_group_tail(k, n)["p_value"] <= alpha for k in counts) / len(counts)
            assert rejection <= alpha


def test_prospective_label_does_not_claim_external_history_or_market_validity(tmp_path):
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(1))
    inventory = ledger.snapshot(study["study_id"])
    assert inventory["history_scope"] == "prospective_controlled_runner"
    assert inventory["external_history_verified"] is False
    assert inventory["market_performance_qualified"] is False
