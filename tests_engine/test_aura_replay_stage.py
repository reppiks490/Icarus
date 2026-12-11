"""Acceptance cases for a native, synthetic-only AURA replay stage."""
from __future__ import annotations

from copy import deepcopy
import json
import math
import unittest

from icarus_engine.ascendancy.aura_replay_stage import measure_replay, normalize_replay_request


def case():
    rows = []
    for instrument, sign in (("ASC", 1), ("DEC", -1)):
        for index in range(5):
            base = 100 + index * 3 * sign
            rows.append({
                "instrument": instrument, "open_at": 1_000 + index * 60,
                "close_at": 1_060 + index * 60,
                "available_at": 1_060 + index * 60,
                "received_at": 1_060 + index * 60,
                "open": float(base), "high": float(base + 2),
                "low": float(base - 2), "close": float(base + sign),
                "features": {"signal": float(sign), "noise": 0.0},
            })
    tape = {"schema_version": "icarus-aura-replay-tape-v1", "dataset_id": "two-markets",
            "data_kind": "synthetic_fixture", "rows": rows}
    mechanism = {"type": "aura_cross_sectional_signal_v1", "operator": "weighted_sum",
                 "inputs": ["signal", "noise"], "weights": {"signal": 1, "noise": 0},
                 "outputs": ["score"]}
    request = {"schema_version": "icarus-aura-replay-request-v1", "dataset_id": "two-markets",
               "dataset_sha256": "0" * 64, "quantity": 1.0, "signal_threshold": 0.2,
               "slippage_bps": 10.0, "fee_bps": 5.0,
               "min_trades": 4, "min_excess_pnl": 0.0,
               "max_drawdown_dollars": 1000.0, "initial_equity": 1000.0}
    return tape, mechanism, request


class ReplayMeasurements(unittest.TestCase):
    def test_positive_signal_beats_same_fill_baseline(self):
        tape, mechanism, request = case()
        result = measure_replay(tape, mechanism, request)
        self.assertEqual(result["outcome"], "PASS")
        self.assertEqual(result["metrics"]["trade_count"], 8)
        self.assertGreater(result["metrics"]["net_excess_over_always_long"], 0)
        self.assertEqual(result["stage"], "LOW_FIDELITY_REPLAY")
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["metrics"]["market_performance_evaluated"])

    def test_negative_signal_fails(self):
        tape, mechanism, request = case()
        mechanism["weights"]["signal"] = -1
        result = measure_replay(tape, mechanism, request)
        self.assertEqual(result["outcome"], "FAIL")
        self.assertLess(result["metrics"]["net_excess_over_always_long"], 0)

    def test_execution_uses_following_open_never_current_bar(self):
        tape, mechanism, request = case()
        result = measure_replay(tape, mechanism, request)
        first = result["fills"][0]
        self.assertEqual(first["decision_at"], 1060)
        self.assertEqual(first["fill_at"], 1060)
        self.assertEqual(first["exit_at"], 1120)
        self.assertEqual(first["fill_mid"], 103.0)
        self.assertEqual(first["exit_mid"], 104.0)
        self.assertEqual(first["side"], "LONG")
        self.assertGreater(first["entry_cost_dollars"], 0)

    def test_costs_apply_to_both_sides_and_opening_drawdown(self):
        tape, mechanism, request = case()
        result = measure_replay(tape, mechanism, request)
        first = result["fills"][0]
        expected_slip = (103 + 104) * .001
        expected_entry = 103 * 1.001
        expected_exit = 104 * .999
        expected_fee = (expected_entry + expected_exit) * .0005
        self.assertAlmostEqual(first["slippage_dollars"], expected_slip)
        self.assertAlmostEqual(first["fees_dollars"], expected_fee)
        self.assertAlmostEqual(first["net_pnl"], 1 - expected_slip - expected_fee)
        self.assertGreater(result["metrics"]["max_drawdown_dollars"], 0)
        self.assertLess(result["metrics"]["minimum_equity"], request["initial_equity"] + 1)

    def test_future_prices_cannot_change_past_decisions(self):
        tape, mechanism, request = case()
        before = measure_replay(tape, mechanism, request)
        changed = deepcopy(tape)
        for row in changed["rows"]:
            if row["open_at"] >= 1_180:
                row["open"] += 50
                row["close"] += 50
                row["high"] += 50
                row["low"] += 50
        after = measure_replay(changed, mechanism, request)
        before_decisions = [(x["instrument"], x["decision_at"], x["side"])
                            for x in before["fills"] if x["decision_at"] < 1180]
        after_decisions = [(x["instrument"], x["decision_at"], x["side"])
                           for x in after["fills"] if x["decision_at"] < 1180]
        self.assertEqual(before_decisions, after_decisions)

    def test_reorders_rows_deterministically(self):
        tape, mechanism, request = case()
        original = measure_replay(tape, mechanism, request)
        tape["rows"] = list(reversed(tape["rows"]))
        again = measure_replay(tape, mechanism, request)
        self.assertEqual(original["fills"], again["fills"])
        self.assertEqual(original["metrics"], again["metrics"])
        self.assertEqual(original["trace_sha256"], again["trace_sha256"])

    def test_no_trades_is_failure_not_false_performance(self):
        tape, mechanism, request = case()
        request["signal_threshold"] = 100
        result = measure_replay(tape, mechanism, request)
        self.assertEqual(result["outcome"], "FAIL")
        self.assertEqual(result["metrics"]["trade_count"], 0)
        self.assertEqual(result["metrics"]["candidate_net_pnl"], 0.0)

    def test_late_received_bar_refuses_stale_entry(self):
        tape, mechanism, request = case()
        for row in tape["rows"]:
            if row["instrument"] == "ASC" and row["open_at"] == 1000:
                row["received_at"] = 1070
        with self.assertRaisesRegex(ValueError, "already opened"):
            measure_replay(tape, mechanism, request)

    def test_missing_bar_interval_refuses(self):
        tape, mechanism, request = case()
        tape["rows"] = [r for r in tape["rows"] if not (r["instrument"] == "ASC" and r["open_at"] == 1120)]
        with self.assertRaisesRegex(ValueError, "gap"):
            measure_replay(tape, mechanism, request)

    def test_impossible_ohlc_refuses(self):
        tape, mechanism, request = case()
        tape["rows"][0]["high"] = 0.1
        with self.assertRaisesRegex(ValueError, "OHLC"):
            measure_replay(tape, mechanism, request)

    def test_future_source_availability_refuses(self):
        tape, mechanism, request = case()
        tape["rows"][0]["available_at"] = tape["rows"][0]["received_at"] + 1
        with self.assertRaisesRegex(ValueError, "chronology"):
            measure_replay(tape, mechanism, request)

    def test_boolean_nonfinite_and_extreme_numbers_refuse(self):
        tape, mechanism, request = case()
        tape["rows"][0]["open"] = True
        with self.assertRaises(ValueError):
            measure_replay(tape, mechanism, request)
        tape, mechanism, request = case()
        tape["rows"][0]["features"]["signal"] = math.nan
        with self.assertRaises(ValueError):
            measure_replay(tape, mechanism, request)
        tape, mechanism, request = case()
        tape["rows"][0]["features"]["signal"] = 1e308
        with self.assertRaises(ValueError):
            measure_replay(tape, mechanism, request)

    def test_historical_data_is_not_self_enrolled(self):
        tape, mechanism, request = case()
        tape["data_kind"] = "historical_observations"
        with self.assertRaisesRegex(ValueError, "historical"):
            measure_replay(tape, mechanism, request)

    def test_request_has_no_extra_fields(self):
        _, _, request = case()
        request["execution_authorized"] = True
        with self.assertRaises(ValueError):
            normalize_replay_request(request)

    def test_negative_equity_retained_not_corrupt(self):
        tape, mechanism, request = case()
        request["initial_equity"] = 0.01
        result = measure_replay(tape, mechanism, request)
        self.assertLess(result["metrics"]["minimum_equity"], 0.01)
        self.assertTrue(math.isfinite(result["metrics"]["max_drawdown_dollars"]))


if __name__ == "__main__":
    unittest.main()


class FakeEvaluator:
    """A bounded receipt sink for adapter recovery tests, not a trading simulator."""
    def __init__(self, base_dir, candidate):
        from pathlib import Path
        self.base_dir = Path(base_dir)
        self.definition = candidate
        self.stage = "LOW_FIDELITY_REPLAY"
        self.charges = 0
        self.existing = {}
        self.refuse_once = False

    def candidate(self, candidate_id):
        return {"candidate_id": candidate_id, "state": "EVALUATING",
                "next_stage": self.stage, "execution_authorized": False}

    def candidate_definition(self, candidate_id):
        return self.definition

    def record(self, body):
        from icarus_engine.ascendancy.aura_replay_stage import digest
        if self.refuse_once:
            self.refuse_once = False
            raise RuntimeError("simulated interruption before native commit")
        receipt = {**body, "receipt_id": digest(body)}
        identity = receipt["receipt_id"]
        if identity in self.existing:
            return {"idempotent": True, "receipt": receipt, "candidate": self.candidate(body["candidate_id"])}
        if self.stage != "LOW_FIDELITY_REPLAY":
            raise ValueError("stage mismatch")
        self.existing[identity] = receipt
        self.charges += body["resource_usage"]["evaluations"]
        self.stage = "ABLATION" if body["outcome"] == "PASS" else "HALTED_FAILED"
        return {"idempotent": False, "receipt": receipt, "candidate": self.candidate(body["candidate_id"])}


class ReplayNativeBridge(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from icarus_engine.ascendancy import aura_replay_stage as module
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.tape, self.mechanism, self.request = case()
        self.raw = json.dumps(self.tape, sort_keys=True, separators=(",", ":"))
        import hashlib
        self.request["dataset_sha256"] = hashlib.sha256(self.raw.encode()).hexdigest()
        self.candidate = {"candidate_id": "1" * 64, "source_repo": "reppiks490/Icarus",
                          "source_commit": "2" * 40, "evaluation_contract": {"contract_hash": "3" * 64},
                          "mechanism": self.mechanism,
                          "metadata": {"aura_replay": self.request}}
        self.registration = {"relative_path": "synthetic.json", "sha256": self.request["dataset_sha256"],
                             "partition": "development", "data_kind": "synthetic_fixture",
                             "evaluation_as_of": 2000}
        self.registry = {self.request["dataset_id"]: self.registration}
        self.ev = FakeEvaluator(self.base, self.candidate)
        self.read_patch = patch.object(module, "_read_operator_tape", return_value=self.raw)
        self.native_patch = patch.object(module, "_native_candidate", side_effect=lambda x: x)
        self.reader = self.read_patch.start()
        self.native_patch.start()
        self.addCleanup(self.read_patch.stop)
        self.addCleanup(self.native_patch.stop)

    def run_stage(self):
        from icarus_engine.ascendancy.aura_replay_stage import run_candidate
        return run_candidate(self.base, evaluator=self.ev, data_root=self.base,
                             dataset_allowlist=self.registry, candidate_id=self.candidate["candidate_id"])

    def test_native_stage_submits_one_measured_receipt(self):
        result = self.run_stage()
        self.assertEqual(result["report"]["outcome"], "PASS")
        self.assertEqual(result["evaluation"]["candidate"]["next_stage"], "ABLATION")
        self.assertEqual(self.ev.charges, 1)
        self.assertEqual(result["report"]["metrics"]["trade_count"], 8)
        self.assertFalse(result["execution_authorized"])

    def test_retry_after_tape_removal_does_not_read_or_recharge(self):
        self.run_stage()
        self.reader.side_effect = AssertionError("retry must not read the source")
        repeated = self.run_stage()
        self.assertTrue(repeated["idempotent"])
        self.assertEqual(self.ev.charges, 1)
        self.assertEqual(len(self.ev.existing), 1)

    def test_lost_acknowledgement_recovers_from_precommitted_artifact(self):
        self.ev.refuse_once = True
        with self.assertRaisesRegex(RuntimeError, "interruption"):
            self.run_stage()
        self.reader.side_effect = AssertionError("recovery must not read the source")
        recovered = self.run_stage()
        self.assertEqual(recovered["evaluation"]["candidate"]["next_stage"], "ABLATION")
        self.assertEqual(self.ev.charges, 1)

    def test_tampering_in_retained_report_fails_closed(self):
        import sqlite3
        self.run_stage()
        path = self.base / "research" / "aura_replay_runs.sqlite3"
        with sqlite3.connect(path) as con:
            con.execute("DROP TRIGGER replay_artifact_no_update")
            con.execute("UPDATE artifacts SET report_json = '[]'")
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            self.run_stage()
        self.assertEqual(self.ev.charges, 1)

    def test_replay_refuses_missing_stage_before_any_data_read(self):
        self.ev.stage = "SMOKE_NULLS"
        with self.assertRaisesRegex(ValueError, "LOW_FIDELITY_REPLAY"):
            self.run_stage()
        self.reader.assert_not_called()

    def test_replay_refuses_real_source_even_if_operator_claims_development(self):
        self.registry[self.request["dataset_id"]]["data_kind"] = "historical_observations"
        with self.assertRaisesRegex(ValueError, "historical"):
            self.run_stage()
        self.reader.assert_not_called()

    def test_replay_refuses_mismatched_source_hash_before_read(self):
        self.registry[self.request["dataset_id"]]["sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "sha256"):
            self.run_stage()
        self.reader.assert_not_called()

    def test_replay_refuses_definition_change_on_retry(self):
        self.run_stage()
        self.ev.definition["metadata"]["aura_replay"]["fee_bps"] = 99
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            self.run_stage()
        self.assertEqual(self.ev.charges, 1)

    def test_native_failure_halts_but_still_retains_result(self):
        self.ev.definition["mechanism"]["weights"]["signal"] = -1
        result = self.run_stage()
        self.assertEqual(result["report"]["outcome"], "FAIL")
        self.assertEqual(result["evaluation"]["candidate"]["next_stage"], "HALTED_FAILED")
        self.assertEqual(self.ev.charges, 1)

    def test_invalid_json_refuses_before_recording(self):
        # Match the operator's byte registration so the strict JSON parser,
        # rather than the earlier hash gate, is what rejects duplicate keys.
        self.reader.return_value = '{"schema_version":"x","schema_version":"x"}'
        import hashlib
        new_sha = hashlib.sha256(self.reader.return_value.encode()).hexdigest()
        self.request["dataset_sha256"] = new_sha
        self.registration["sha256"] = new_sha
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.run_stage()
        self.assertEqual(self.ev.charges, 0)


class ReplayAdditionalSafety(unittest.TestCase):
    def test_rejects_overlapping_bar_series(self):
        tape, mechanism, request = case()
        for row in tape["rows"]:
            if row["instrument"] == "DEC" and row["open_at"] == 1060:
                row["open_at"] = 1050
        with self.assertRaisesRegex(ValueError, "overlapping"):
            measure_replay(tape, mechanism, request)

    def test_rejects_future_feature_in_same_decision_bar(self):
        tape, mechanism, request = case()
        tape["rows"][0]["received_at"] = tape["rows"][0]["close_at"] - 1
        with self.assertRaisesRegex(ValueError, "chronology"):
            measure_replay(tape, mechanism, request)

    def test_price_cost_stress_never_improves_net(self):
        tape, mechanism, request = case()
        ordinary = measure_replay(tape, mechanism, request)
        request["slippage_bps"] = 50
        request["fee_bps"] = 50
        stressed = measure_replay(tape, mechanism, request)
        self.assertLess(stressed["metrics"]["candidate_net_pnl"], ordinary["metrics"]["candidate_net_pnl"])
        self.assertEqual([(x["side"], x["decision_at"]) for x in stressed["fills"]],
                         [(x["side"], x["decision_at"]) for x in ordinary["fills"]])

    def test_invalid_registered_bytes_refuse_with_zero_charges(self):
        import hashlib
        from pathlib import Path
        from unittest.mock import patch
        import tempfile
        from icarus_engine.ascendancy import aura_replay_stage as module
        with tempfile.TemporaryDirectory() as temp:
            tape, mechanism, request = case()
            raw = json.dumps(tape, sort_keys=True, separators=(",", ":"))
            request["dataset_sha256"] = hashlib.sha256(raw.encode()).hexdigest()
            candidate = {"candidate_id": "1" * 64, "source_repo": "reppiks490/Icarus",
                         "source_commit": "2" * 40,
                         "evaluation_contract": {"contract_hash": "3" * 64},
                         "mechanism": mechanism, "metadata": {"aura_replay": request}}
            registry = {request["dataset_id"]: {"relative_path": "synthetic.json", "sha256": request["dataset_sha256"],
                          "partition": "development", "data_kind": "synthetic_fixture", "evaluation_as_of": 2000}}
            ev = FakeEvaluator(Path(temp), candidate)
            with patch.object(module, "_native_candidate", side_effect=lambda x: x), \
                 patch.object(module, "_read_operator_tape", return_value=raw + " "):
                with self.assertRaisesRegex(ValueError, "sha256"):
                    module.run_candidate(temp, evaluator=ev, data_root=temp,
                                         dataset_allowlist=registry, candidate_id=candidate["candidate_id"])
            self.assertEqual(ev.charges, 0)

    def test_explicit_cli_help_no_network_required(self):
        import subprocess
        import sys
        p = subprocess.run([sys.executable, "-m", "icarus_engine.ascendancy.aura_replay_stage", "--help"],
                           capture_output=True, text=True, timeout=5, check=True)
        self.assertIn("research-only", p.stdout)
        self.assertIn("--candidate-id", subprocess.run(
            [sys.executable, "-m", "icarus_engine.ascendancy.aura_replay_stage", "run", "--help"],
            capture_output=True, text=True, timeout=5, check=True).stdout)


class ReplayNativeEndToEnd(unittest.TestCase):
    @unittest.skipUnless(__import__("importlib").util.find_spec("icarus_engine.ascendancy.foundry"),
                         "requires the complete, real Icarus native checkout")
    def test_real_foundry_contract_smoke_replay_retry(self):
        """GitHub CI must exercise the actual evaluator rather than the FakeEvaluator."""
        import hashlib
        from pathlib import Path
        import subprocess
        import tempfile
        from icarus_engine.ascendancy.aura_cli import _demo_candidate
        from icarus_engine.ascendancy.aura_worker_adapter import AuraScientificWorker
        from icarus_engine.ascendancy.evaluator import EvaluatorCascade
        from icarus_engine.ascendancy.foundry import CandidateFoundry, normalize_candidate
        from icarus_engine.ascendancy.native_validation import NativeContractValidator
        from icarus_engine.ascendancy.aura_replay_stage import canonical, run_candidate

        root = Path(__file__).resolve().parents[1]
        revision = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                                  capture_output=True, text=True, check=True, timeout=5).stdout.strip()
        fixture = root / "tests_engine" / "fixtures" / "aura" / "worker"
        smoke_registry = json.loads((fixture / "dataset_registry.json").read_text(encoding="utf-8"))
        smoke_sha = smoke_registry["aura-synthetic-signal-v1"]["sha256"]
        tape, _, replay_request = case()
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            data_root = base / "data"
            data_root.mkdir()
            tape_raw = canonical(tape, max_bytes=2_097_152)
            tape_file = data_root / "synthetic.json"
            tape_file.write_text(tape_raw, encoding="utf-8")
            replay_request["dataset_sha256"] = hashlib.sha256(tape_raw.encode()).hexdigest()
            tape_registry = {replay_request["dataset_id"]: {
                "relative_path": "synthetic.json", "sha256": replay_request["dataset_sha256"],
                "partition": "development", "data_kind": "synthetic_fixture", "evaluation_as_of": 2000}}
            original = _demo_candidate(revision, smoke_sha, "positive_signal")
            draft = {**original, "metadata": {**original["metadata"], "aura_replay": replay_request}}
            candidate = normalize_candidate(draft)
            CandidateFoundry(base).register(candidate)
            evaluator = EvaluatorCascade(base)
            evaluator.register_candidate(candidate)
            validator = NativeContractValidator(base, evaluator=evaluator, checkout_root=root,
                                                max_candidates=1, worker_timeout=5.0, enabled=False)
            validator.run_once()
            self.assertEqual(evaluator.candidate(candidate["candidate_id"])["next_stage"], "SMOKE_NULLS")
            smoke_result = AuraScientificWorker(base, evaluator=evaluator, data_root=fixture,
                                                dataset_allowlist=smoke_registry).run_candidate(candidate["candidate_id"])
            self.assertEqual(smoke_result["report"]["outcome"], "PASS")
            self.assertEqual(evaluator.candidate(candidate["candidate_id"])["next_stage"], "LOW_FIDELITY_REPLAY")
            result = run_candidate(base, evaluator=evaluator, data_root=data_root,
                                   dataset_allowlist=tape_registry, candidate_id=candidate["candidate_id"])
            self.assertEqual(result["report"]["outcome"], "PASS")
            self.assertEqual(evaluator.candidate(candidate["candidate_id"])["next_stage"], "ABLATION")
            tape_file.unlink()
            retried = run_candidate(base, evaluator=evaluator, data_root=data_root,
                                    dataset_allowlist=tape_registry, candidate_id=candidate["candidate_id"])
            self.assertTrue(retried["idempotent"])
            self.assertEqual(retried["artifact_sha256"], result["artifact_sha256"])
            self.assertEqual(evaluator.snapshot()["receipt_count"], 3)