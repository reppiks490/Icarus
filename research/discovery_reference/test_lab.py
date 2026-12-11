"""Finite, deterministic checks against independent declarative audit fixtures."""

import copy
from fractions import Fraction
import json
import unittest
from unittest.mock import patch

import lab


class ReferenceLabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = lab.load_json("diagnostic_cases.json")["cases"]
        cls.by_id = {row["case_id"]: row for row in cls.rows}
        cls.consumer_cases = lab.load_json("consumer_cases.json")["cases"]

    def fixture(self, case_id):
        return lab.CaseFixture.from_row(self.by_id[case_id])

    def run_case(self, case_id, policy="adaptive", budget=9):
        return lab.run_diagnosis(self.fixture(case_id), policy, budget)

    def test_frozen_fixture_hashes(self):
        self.assertEqual(set(lab.verify_fixture_hashes()), {"diagnostic_cases.json", "consumer_cases.json"})

    def test_explicit_fixture_split_counts(self):
        counts = {split: sum(row["split"] == split for row in self.rows)
                  for split in ("development", "holdout", "instrument_control")}
        self.assertEqual(counts, {"development": 4, "holdout": 7, "instrument_control": 4})

    def test_eight_distinct_models(self):
        self.assertEqual(len(lab.MODELS), 8)
        self.assertEqual(len({model.model_id for model in lab.MODELS}), 8)

    def test_passive_incident_is_ambiguous(self):
        models = lab.narrow(lab.MODELS, "passive", 1)
        self.assertEqual(len(models), 7)
        self.assertNotIn("L0A0C0", [model.model_id for model in models])

    def test_exact_partition_disagreement(self):
        models = lab.narrow(lab.MODELS, "passive", 1)
        self.assertEqual(lab.disagreement(models, "clock"), Fraction(24, 49))
        self.assertEqual(lab.disagreement(models, "rerouted_replay"), Fraction(4, 7))
        self.assertEqual({key: len(value) for key, value in lab.partition(models, "rerouted_replay").items()},
                         {0: 1, 1: 4, 2: 2})

    def test_adaptive_first_selection_and_exact_score(self):
        instruments = lab.Instruments(lab.FixtureOracle(self.fixture("D01")))
        choice = lab.choose_probe(lab.narrow(lab.MODELS, "passive", 1), instruments, set(), 8, "adaptive")
        self.assertEqual(choice["probe"], "rerouted_replay")
        self.assertEqual(choice["score"], Fraction(25, 56))

    def test_instrument_construction_is_in_acquisition_cost(self):
        instruments = lab.Instruments(lab.FixtureOracle(self.fixture("D01")))
        self.assertEqual(instruments.feasibility("clock")["acquisition_cost"], 3)
        self.assertEqual(instruments.feasibility("ancestry")["acquisition_cost"], 4)
        instruments.construct("clock_v1")
        self.assertEqual(instruments.feasibility("clock")["acquisition_cost"], 1)

    def test_measurement_unavailable_until_instrument_constructed(self):
        oracle = lab.FixtureOracle(self.fixture("D01"))
        instruments = lab.Instruments(oracle)
        with self.assertRaises(lab.InstrumentNotInstalled):
            instruments.measure("clock")
        self.assertEqual(oracle.read_log, [])
        event = instruments.construct("clock_v1")
        self.assertEqual(event["cost"], 2)
        self.assertEqual(instruments.measure("clock"), 1)

    def test_instrument_build_is_one_time(self):
        instruments = lab.Instruments(lab.FixtureOracle(self.fixture("D01")))
        self.assertEqual(instruments.construct("clock_v1")["cost"], 2)
        self.assertEqual(instruments.construct("clock_v1")["cost"], 0)

    def test_unallowlisted_instrument_rejected(self):
        instruments = lab.Instruments(lab.FixtureOracle(self.fixture("D01")))
        with self.assertRaises(ValueError):
            instruments.construct("arbitrary_code")

    def test_missing_source_cannot_be_constructed(self):
        instruments = lab.Instruments(lab.FixtureOracle(self.fixture("I02")))
        self.assertEqual(instruments.feasibility("clock")["state"], "blocked_missing_source")
        with self.assertRaises(lab.MeasurementUnavailable):
            instruments.construct("clock_v1")
        self.assertEqual(instruments.installed, {})

    def test_oracle_and_instruments_do_not_use_model_predictions(self):
        oracle = lab.FixtureOracle(self.fixture("D01"))
        instruments = lab.Instruments(oracle)
        with patch.object(lab.Model, "predict", side_effect=AssertionError("oracle must not call prediction")):
            self.assertEqual(oracle.observation("passive"), 1)
            instruments.construct("clock_v1")
            self.assertEqual(instruments.measure("clock"), 1)
            self.assertEqual(instruments.measure("consumer"), 0)

    def test_assessment_labels_cannot_influence_planner(self):
        modified = copy.deepcopy(self.by_id["D01"])
        modified["assessment"] = {"model": "invented-label", "domain": "invented-domain"}
        self.assertEqual(lab.run_diagnosis(lab.CaseFixture.from_row(modified)), self.run_case("D01"))

    def test_clock_source_absent_uses_constructed_ancestry(self):
        run = self.run_case("I01", budget=20)
        self.assertEqual(run["conditional_candidate"], "L0A1C0")
        self.assertEqual(run["installed_instruments"], ["ancestry_v1"])
        self.assertNotIn("clock", run["measurements"])

    def test_missing_both_sources_preserves_ambiguity(self):
        run = self.run_case("I02", budget=20)
        self.assertEqual(set(run["models_remaining"]), {"L1A0C0", "L0A1C0"})
        self.assertEqual(run["semantic_status"], "unresolved")
        self.assertIsNone(run["conditional_candidate"])
        self.assertEqual(run["installed_instruments"], [])

    def test_incomplete_clock_payload_never_becomes_observed_zero(self):
        run = self.run_case("I03", budget=20)
        self.assertEqual(run["installed_instruments"], ["clock_v1"])
        self.assertNotIn("clock", run["measurements"])
        failures = [event for event in run["trace"] if event["event"] == "measurement_unavailable"]
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["probe"], "clock")
        self.assertEqual(set(failures[0]["models_remaining"]), {"L1A0C0", "L0A1C0"})
        self.assertEqual(set(run["models_remaining"]), {"L1A0C0", "L0A1C0"})

    def test_missing_independent_audit_blocks_audit_passed_singleton(self):
        run = self.run_case("I04", budget=20)
        self.assertEqual(run["models_remaining"], ["L1A0C0"])
        self.assertEqual(run["inference_status"], "audit_unavailable")
        self.assertEqual(run["semantic_status"], "unresolved")
        self.assertIsNone(run["conditional_candidate"])

    def test_independent_audit_rejects_a_provisional_unique_model(self):
        run = self.run_case("H05")
        self.assertEqual(run["models_before_audit"], ["L0A0C1"])
        self.assertEqual(run["audit_status"], "failed")
        self.assertEqual(run["models_remaining"], [])
        self.assertEqual(run["inference_status"], "no_supported_model")
        self.assertEqual(run["semantic_status"], "unresolved")

    def test_combined_known_and_unknown_signature_rejected(self):
        run = self.run_case("H06")
        self.assertEqual(run["models_before_audit"], ["L1A0C0"])
        self.assertEqual(run["models_remaining"], [])

    def test_observationally_identical_unknown_is_explicit_limit(self):
        known = self.run_case("D02")
        unknown = self.run_case("H07")
        self.assertEqual(known["measurements"], unknown["measurements"])
        self.assertEqual(known["conditional_candidate"], unknown["conditional_candidate"])
        self.assertEqual(unknown["semantic_status"], "passed_evaluated_cases")
        self.assertFalse(unknown["model_family_complete_assumed"])
        self.assertEqual(self.by_id["H07"]["assessment"]["domain"], "outside_family")

    def test_mixed_holdout_models_are_conditionally_separated(self):
        expected = {"H01": "L1A1C0", "H02": "L1A0C1", "H03": "L0A1C1", "H04": "L1A1C1"}
        for case_id, model_id in expected.items():
            with self.subTest(case_id=case_id):
                run = self.run_case(case_id)
                self.assertEqual(run["conditional_candidate"], model_id)
                self.assertEqual(run["semantic_status"], "passed_evaluated_cases")

    def test_audit_cost_is_reserved_before_search(self):
        run = self.run_case("D01", budget=1)
        self.assertEqual(run["diagnostic_probe_count"], 0)
        self.assertEqual(run["total_cost"], 1)
        self.assertEqual(run["audit_probe_count"], 1)
        self.assertEqual(len(run["models_remaining"]), 7)

    def test_exhaustive_small_budget_caps_and_semantic_labels(self):
        for row in self.rows:
            for policy in lab.POLICIES:
                for budget in range(1, 10):
                    with self.subTest(case=row["case_id"], policy=policy, budget=budget):
                        run = lab.run_diagnosis(lab.CaseFixture.from_row(row), policy, budget)
                        self.assertLessEqual(run["total_cost"], budget)
                        self.assertIn(run["semantic_status"], ("passed_evaluated_cases", "unresolved"))
                        self.assertEqual(run["origin_label"], "SYNTHETIC_FIXTURE")
                        self.assertEqual(run["evidence_kind"], "derived")

    def test_budget_three_coverage_uses_same_caps(self):
        rows = [row for row in self.rows if row["split"] != "instrument_control"]
        counts = {}
        for policy in lab.POLICIES:
            runs = [lab.run_diagnosis(lab.CaseFixture.from_row(row), policy, 3) for row in rows]
            counts[policy] = lab.summarize(runs, rows)["in_family_unique_passed"]
        self.assertEqual(counts, {"adaptive": 2, "fixed_metadata": 1, "fixed_cheap": 1})

    def test_full_budget_compares_two_baselines_without_claiming_unknown_recall(self):
        rows = [row for row in self.rows if row["split"] != "instrument_control"]
        metrics = {}
        for policy in lab.POLICIES:
            runs = [lab.run_diagnosis(lab.CaseFixture.from_row(row), policy, 9) for row in rows]
            metrics[policy] = lab.summarize(runs, rows)
            self.assertEqual(metrics[policy]["in_family_unique_passed"], 8)
            self.assertEqual(metrics[policy]["outside_family_detected"], 2)
            self.assertEqual(metrics[policy]["outside_family_conditional_singletons"], 1)
        self.assertLess(metrics["adaptive"]["total_acquisition_cost"], metrics["fixed_cheap"]["total_acquisition_cost"])
        self.assertLess(metrics["fixed_cheap"]["total_acquisition_cost"], metrics["fixed_metadata"]["total_acquisition_cost"])

    def test_invalid_budget_and_policy_rejected(self):
        with self.assertRaises(ValueError):
            self.run_case("D01", budget=0)
        with self.assertRaises(ValueError):
            self.run_case("D01", policy="invented-policy")

    def test_raw_time_fields_require_exact_integers(self):
        bad = copy.deepcopy(self.by_id["D01"])
        bad["sources"]["clock_trace"]["available_time"] = 12.0
        instruments = lab.Instruments(lab.FixtureOracle(lab.CaseFixture.from_row(bad)))
        instruments.construct("clock_v1")
        with self.assertRaises(lab.MeasurementUnavailable):
            instruments.measure("clock")

    def test_consumer_tables_cover_every_declared_subset(self):
        lab.validate_consumer_tables(self.consumer_cases)
        self.assertEqual(sum(len(case["expected_by_mask"]) for case in self.consumer_cases), 40)

    def test_consumer_expected_oracle_does_not_call_implementation(self):
        case = self.consumer_cases[0]
        with patch.object(lab, "consume", side_effect=AssertionError("expected oracle must not call implementation")):
            self.assertEqual(lab.frozen_expected(case, 3), 5)

    def test_buggy_consumer_has_a_concrete_counterexample(self):
        case = self.consumer_cases[0]
        self.assertEqual(lab.actual_for(case, 3, lab.CONSUMER_POLICIES[0]), 9)
        self.assertEqual(lab.frozen_expected(case, 3), 5)

    def test_three_counterexample_rounds_and_bounded_repair(self):
        result = lab.repair_consumer(self.consumer_cases)
        self.assertEqual(result["repair_search_space_size"], 8)
        self.assertEqual(result["counterexample_rounds"], 3)
        self.assertEqual(result["final_policy"]["policy_id"], "L1A1C1")
        self.assertEqual([item["minimal_record_count"] for item in result["counterexamples"]], [1, 1, 2])
        self.assertEqual([item["original_record_count"] for item in result["counterexamples"]], [2, 2, 3])

    def test_counterexample_minimality_is_exhaustive_within_scenario(self):
        result = lab.repair_consumer(self.consumer_cases)
        lookup = {case["case_id"]: case for case in self.consumer_cases}
        policy_lookup = {policy.policy_id: policy for policy in lab.CONSUMER_POLICIES}
        for witness in result["counterexamples"]:
            case = lookup[witness["case_id"]]
            policy = policy_lookup[witness["candidate"]["policy_id"]]
            for mask in range(1 << len(case["records"])):
                if mask & witness["original_mask"] == mask and mask.bit_count() < witness["minimal_record_count"]:
                    self.assertEqual(lab.actual_for(case, mask, policy), lab.frozen_expected(case, mask))

    def test_repaired_consumer_passes_development_and_separate_holdouts(self):
        result = lab.repair_consumer(self.consumer_cases)
        self.assertEqual(result["development"]["evaluated_cases"], 16)
        self.assertEqual(result["development"]["passed_cases"], 16)
        self.assertEqual(result["holdout"]["evaluated_cases"], 24)
        self.assertEqual(result["holdout"]["passed_cases"], 24)

    def test_holdout_cases_are_never_synthesis_constraints(self):
        seen = []
        original = lab.synthesize

        def recording_synthesis(witnesses):
            seen.extend(case["split"] for case, _ in witnesses)
            return original(witnesses)

        with patch.object(lab, "synthesize", side_effect=recording_synthesis):
            lab.repair_consumer(self.consumer_cases)
        self.assertTrue(seen)
        self.assertEqual(set(seen), {"development"})

    def test_each_removed_fix_reintroduces_a_regression(self):
        result = lab.repair_consumer(self.consumer_cases)
        self.assertEqual(len(result["regression_ablations"]), 3)
        for ablation in result["regression_ablations"]:
            self.assertGreater(ablation["development_failures"], 0)

    def test_only_one_bounded_policy_matches_development_tables(self):
        development = [case for case in self.consumer_cases if case["split"] == "development"]
        passing = [policy.policy_id for policy in lab.CONSUMER_POLICIES
                   if not lab.evaluate_consumer(development, policy)["failures"]]
        self.assertEqual(passing, ["L1A1C1"])

    def test_machine_readable_report_is_deterministic(self):
        first = json.dumps(lab.run_all(), sort_keys=True)
        second = json.dumps(lab.run_all(), sort_keys=True)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main(verbosity=2)
