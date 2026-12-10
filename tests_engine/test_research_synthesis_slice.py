"""Synthetic-only qualification: no runtime, network, provider or broker actions."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from icarus_engine.synthesis.kernel import (
    ContractError, MODEL_PREDICTIONS, PROBE_OPERATIONS, adapter_operation, compose_probe,
    count_to_response, digest_payload, posterior_candidates, rank_probe_sets,
)
from icarus_engine.synthesis.challenge import (
    AdmissionError, SyntheticEvaluator, admit_observation,
    minimize_duplicate_counterexample, run_challenge, verify_receipt, verify_receipt_file,
    write_receipt,
)


class PlannerTests(unittest.TestCase):
    def test_baseline_worlds_indistinguishable(self):
        self.assertEqual(len(MODEL_PREDICTIONS), 4)
        self.assertEqual({v['baseline'] for v in MODEL_PREDICTIONS.values()}, {0})

    def test_selects_complementary_two_probe_plan(self):
        ranked = rank_probe_sets(budget=2, max_probes=2)
        self.assertEqual(ranked[0]['probes'], ['x', 'z'])
        self.assertTrue(ranked[0]['separates_all_registered_worlds'])
        self.assertEqual(ranked[0]['predicted_information_bits'], 2.0)
        self.assertEqual(ranked[0]['cost'], 2)

    def test_equal_budget_single_combined_probe_is_ambiguous(self):
        ranked = rank_probe_sets(budget=2, max_probes=2)
        combined = next(row for row in ranked if row['probes'] == ['xz'])
        self.assertEqual(combined['distinct_signatures'], 2)
        self.assertFalse(combined['separates_all_registered_worlds'])
        self.assertEqual(combined['cost'], 2)

    def test_low_budget_never_claims_complete_discrimination(self):
        self.assertFalse(any(row['separates_all_registered_worlds']
                             for row in rank_probe_sets(budget=1, max_probes=2)))

    def test_budget_and_cardinality_are_bounded(self):
        for budget, max_probes in [(0, 2), (999, 2), (2, 0), (2, 9), (True, 2)]:
            with self.subTest(budget=budget, max_probes=max_probes):
                with self.assertRaises(ContractError):
                    rank_probe_sets(budget=budget, max_probes=max_probes)

    def test_typed_chain(self):
        chain = compose_probe('x', budget=1)
        self.assertEqual(chain['operations'], ['instrument.x', 'adapter.counter_binary'])
        self.assertEqual(chain['output_type'], 'synthetic.binary.v1')

    def test_wrong_unit_fail_closed(self):
        overridden = dict(PROBE_OPERATIONS['x'], output_type='candle.proxy.v1')
        with self.assertRaises(ContractError):
            compose_probe('x', budget=2, operation_override=overridden)

    def test_paired_overrides_must_use_the_registered_intermediate_type(self):
        instrument = dict(PROBE_OPERATIONS['x'], output_type='counter.other')
        adapter = dict(adapter_operation(), input_type='counter.other')
        with self.assertRaisesRegex(ContractError, 'incompatible_operation_types'):
            compose_probe('x', budget=2, operation_override=instrument, adapter_override=adapter)

    def test_operation_overrides_cannot_change_registered_costs(self):
        instrument = dict(PROBE_OPERATIONS['x'], cost=0)
        with self.assertRaisesRegex(ContractError, 'unregistered_cost'):
            compose_probe('x', budget=0, operation_override=instrument)

    def test_unauthorized_instrument_fail_closed(self):
        overridden = dict(PROBE_OPERATIONS['x'], authority='external_write')
        with self.assertRaises(ContractError):
            compose_probe('x', budget=2, operation_override=overridden)

    def test_private_to_public_visibility_fail_closed(self):
        overridden = dict(PROBE_OPERATIONS['x'], source_class='private', visibility='public')
        with self.assertRaises(ContractError):
            compose_probe('x', budget=2, operation_override=overridden)

    def test_unknown_probe_fail_closed(self):
        with self.assertRaises(ContractError):
            compose_probe('arbitrary_tool', budget=2)

    def test_strict_adapter_calibration(self):
        self.assertEqual(count_to_response(0), 0)
        self.assertEqual(count_to_response(10), 1)
        for invalid in (1, -1, 11, 1.0, True, None, '10'):
            with self.subTest(invalid=invalid), self.assertRaises(ContractError):
                count_to_response(invalid)
        for references in (((0, 0), (10, 0)), ((0.0, False), (10.0, True)), (0, 10)):
            with self.subTest(references=references):
                with self.assertRaisesRegex(ContractError, 'calibration_mismatch'):
                    count_to_response(10, references=references)

    def test_posterior_abstains_on_out_of_model(self):
        result = posterior_candidates([{'probe': 'x', 'response': 0},
                                       {'probe': 'x', 'response': 1}])
        self.assertEqual(result['status'], 'OUT_OF_MODEL')
        self.assertEqual(result['candidates'], [])

    def test_posterior_abstains_on_missing(self):
        result = posterior_candidates([{'probe': 'x', 'response': None}])
        self.assertEqual(result['status'], 'UNRESOLVED_MISSING')
        self.assertEqual(len(result['candidates']), 4)


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.eval = SyntheticEvaluator(hidden_world='W11', seed=17)

    def test_evaluator_separation_from_planner(self):
        public_plans = rank_probe_sets(budget=2, max_probes=2)
        self.assertNotIn('hidden_world', json.dumps(public_plans))
        first = SyntheticEvaluator(hidden_world='W11', seed=17)
        second = SyntheticEvaluator(hidden_world='W11', seed=17)
        self.assertEqual(first.observe('x'), second.observe('x'))
        self.assertEqual(first.observe('x')['raw_count'], 10)

    def test_frozen_cutoff_admits_timely_receipt(self):
        row = self.eval.observe('x')
        result = admit_observation(row, cutoff=10, seen_ancestry=set())
        self.assertEqual(result['response'], 1)

    def test_future_received_at_rejected(self):
        row = dict(self.eval.observe('x'), observed_at=3, received_at=11)
        with self.assertRaisesRegex(AdmissionError, 'future_evidence'):
            admit_observation(row, cutoff=10, seen_ancestry=set())

    def test_missing_source_identity_rejected(self):
        for source_id in ('', 'synthetic:', 'synthetic:  '):
            with self.subTest(source_id=source_id):
                row = dict(self.eval.observe('x'), source_id=source_id)
                with self.assertRaisesRegex(AdmissionError, 'missing_identity'):
                    admit_observation(row, cutoff=10, seen_ancestry=set())

    def test_missing_raw_count_rejected(self):
        row = dict(self.eval.observe('x'))
        del row['raw_count']
        with self.assertRaisesRegex(AdmissionError, 'missing_observation'):
            admit_observation(row, cutoff=10, seen_ancestry=set())

    def test_unexpected_count_rejected_not_coerced(self):
        row = dict(self.eval.observe('x'), raw_count=5)
        with self.assertRaisesRegex(AdmissionError, 'unmodeled_outcome'):
            admit_observation(row, cutoff=10, seen_ancestry=set())

    def test_unregistered_probe_rejected(self):
        for probe in ('other', ['x']):
            with self.subTest(probe=probe):
                row = dict(self.eval.observe('x'), probe=probe)
                with self.assertRaisesRegex(AdmissionError, 'unregistered_probe'):
                    admit_observation(row, cutoff=10, seen_ancestry=set())

    def test_wrong_unit_rejected(self):
        row = dict(self.eval.observe('x'), unit='synthetic.binary.v1')
        with self.assertRaisesRegex(AdmissionError, 'wrong_unit'):
            admit_observation(row, cutoff=10, seen_ancestry=set())

    def test_unauthorized_record_rejected(self):
        row = dict(self.eval.observe('x'), authority='external_write')
        with self.assertRaisesRegex(AdmissionError, 'unauthorized'):
            admit_observation(row, cutoff=10, seen_ancestry=set())

    def test_duplicate_ancestry_rejected_within_and_across(self):
        row = self.eval.observe('x')
        seen = set()
        admit_observation(row, cutoff=10, seen_ancestry=seen)
        with self.assertRaisesRegex(AdmissionError, 'duplicate_ancestry'):
            admit_observation(row, cutoff=10, seen_ancestry=seen)
        row2 = dict(self.eval.observe('z'), ancestry=[row['ancestry'][0]] * 2)
        with self.assertRaisesRegex(AdmissionError, 'duplicate_ancestry'):
            admit_observation(row2, cutoff=10, seen_ancestry=set())

    def test_failed_admission_does_not_pollute_seen_set(self):
        row = self.eval.observe('x')
        seen = {'external:existing'}
        bad = dict(row, received_at=99)
        with self.assertRaises(AdmissionError):
            admit_observation(bad, cutoff=10, seen_ancestry=seen)
        self.assertEqual(seen, {'external:existing'})

    def test_minimal_negative_counterexample_is_two_records(self):
        x = self.eval.observe('x')
        z = self.eval.observe('z')
        rows = [z, x, copy.deepcopy(x)]
        reduced = minimize_duplicate_counterexample(rows, cutoff=10)
        self.assertEqual(len(reduced), 2)
        self.assertEqual([r['probe'] for r in reduced], ['x', 'x'])
        with self.assertRaisesRegex(AdmissionError, 'duplicate_ancestry'):
            seen = set()
            for row in reduced:
                admit_observation(row, cutoff=10, seen_ancestry=seen)


class ReceiptTests(unittest.TestCase):
    def test_deterministic_receipt_and_registered_scope(self):
        first = run_challenge(hidden_world='W11', cutoff=10, seed=17,
                              source_ref='test-pin-123')
        second = run_challenge(hidden_world='W11', cutoff=10, seed=17,
                               source_ref='test-pin-123')
        self.assertEqual(first, second)
        self.assertTrue(verify_receipt(first))
        self.assertEqual(first['posterior']['candidates'], ['W11'])
        self.assertEqual(first['posterior']['status'], 'IDENTIFIED_WITHIN_REGISTERED_MODELS')
        self.assertEqual(len(first['negative_counterexample']['records']), 2)
        self.assertEqual(first['grade'], 'synthetic_fixture_only')
        self.assertNotIn('hidden_world', json.dumps(first))
        self.assertFalse(first['authority']['execution_authorized'])
        self.assertFalse(first['authority']['production_decision_authorized'])

    def test_receipt_digest_catches_mutation(self):
        receipt = run_challenge(source_ref='test-pin-123')
        changed = copy.deepcopy(receipt)
        changed['selected']['cost'] = 99
        self.assertFalse(verify_receipt(changed))
        changed['receipt_id'] = digest_payload({k: v for k, v in changed.items()
                                                 if k != 'receipt_id'})
        self.assertFalse(verify_receipt(changed))

    def test_equal_budget_comparators_do_not_exaggerate_advantage(self):
        r = run_challenge()
        self.assertEqual(r['comparators']['round_robin']['remaining'], 1)
        self.assertEqual(r['comparators']['single_combined']['remaining'], 2)
        self.assertEqual(r['comparators']['round_robin']['cost'], 2)
        self.assertEqual(r['comparators']['single_combined']['cost'], 2)
        self.assertEqual(r['selected']['cost'], 2)

    def test_receipt_write_idempotent_and_conflict_rejected(self):
        first = run_challenge(source_ref='test-pin-123')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'one.json'
            self.assertTrue(write_receipt(path, first))
            self.assertFalse(write_receipt(path, first))
            self.assertEqual(json.loads(path.read_text()), first)
            other = run_challenge(seed=19, source_ref='test-pin-123')
            with self.assertRaises(FileExistsError):
                write_receipt(path, other)

    def test_receipt_verifier_rejects_unknown_schema(self):
        r = run_challenge()
        r['schema_version'] = 'unexpected'
        r['receipt_id'] = digest_payload({k: v for k, v in r.items()
                                         if k != 'receipt_id'})
        self.assertFalse(verify_receipt(r))

    def test_frozen_low_cutoff_rejects_positive_evidence(self):
        with self.assertRaisesRegex(AdmissionError, 'future_evidence'):
            run_challenge(cutoff=2)


class AdditionalAdversarialTests(unittest.TestCase):
    def setUp(self):
        self.evaluator = SyntheticEvaluator(hidden_world='W10', seed=4)

    def test_receipt_can_be_reproduced_for_all_registered_worlds(self):
        for world in sorted(MODEL_PREDICTIONS):
            with self.subTest(world=world):
                a = run_challenge(hidden_world=world, seed=4, source_ref='frozen')
                b = run_challenge(hidden_world=world, seed=4, source_ref='frozen')
                self.assertEqual(a, b)
                self.assertTrue(verify_receipt(a))
                self.assertEqual(a['posterior']['candidates'], [world])

    def test_forged_equal_budget_comparator_is_semantically_invalid(self):
        r = run_challenge()
        r['comparators']['single_combined']['remaining'] = 1
        r['receipt_id'] = digest_payload({k: v for k, v in r.items()
                                         if k != 'receipt_id'})
        self.assertFalse(verify_receipt(r))

    def test_forged_authority_missing_explicit_deny_is_invalid(self):
        r = run_challenge()
        del r['authority']['execution_authorized']
        r['receipt_id'] = digest_payload({k: v for k, v in r.items()
                                         if k != 'receipt_id'})
        self.assertFalse(verify_receipt(r))

    def test_rehashed_receipt_must_match_frozen_fixture_replay(self):
        changes = (
            ('frozen', 'seed', -1),
            ('frozen', 'seed', 18),
            ('frozen', 'cost_budget', 2.0),
            ('authority', 'execution_authorized', 0),
            ('negative_counterexample', 'scope', 'unregistered_scope'),
        )
        for section, field, value in changes:
            with self.subTest(section=section, field=field, value=value):
                receipt = run_challenge()
                receipt[section][field] = value
                del receipt['receipt_id']
                receipt['receipt_id'] = digest_payload(receipt)
                self.assertFalse(verify_receipt(receipt))

    def test_observation_time_after_cutoff_rejected(self):
        row = dict(self.evaluator.observe('x'), observed_at=11, received_at=11)
        with self.assertRaisesRegex(AdmissionError, 'future_evidence'):
            admit_observation(row, cutoff=10)

    def test_receipt_before_observation_rejected(self):
        row = dict(self.evaluator.observe('x'), observed_at=5, received_at=4)
        with self.assertRaisesRegex(AdmissionError, 'temporal_order'):
            admit_observation(row, cutoff=10)

    def test_empty_ancestry_rejected(self):
        row = dict(self.evaluator.observe('x'), ancestry=[])
        with self.assertRaisesRegex(AdmissionError, 'missing_identity'):
            admit_observation(row, cutoff=10)

    def test_wrong_source_class_rejected(self):
        row = dict(self.evaluator.observe('x'), source_class='private')
        with self.assertRaisesRegex(AdmissionError, 'incompatible_source_class'):
            admit_observation(row, cutoff=10)

    def test_invalid_posterior_response_abstains(self):
        outcome = posterior_candidates([{'probe': 'x', 'response': 5}])
        self.assertEqual(outcome['status'], 'UNMODELED_OBSERVATION')

    def test_nonnegative_timestamps_and_int_type_required(self):
        for tick in (-1, True, 0.5):
            with self.subTest(tick=tick):
                row = dict(self.evaluator.observe('x'), observed_at=tick)
                with self.assertRaises(AdmissionError):
                    admit_observation(row, cutoff=10)

    def test_minimizer_does_not_invent_a_failure(self):
        with self.assertRaisesRegex(ContractError, 'not_a_duplicate_counterexample'):
            minimize_duplicate_counterexample([self.evaluator.observe('x')], cutoff=10)

    def test_minimizer_has_record_cap(self):
        with self.assertRaisesRegex(ContractError, 'counterexample_resource_cap'):
            minimize_duplicate_counterexample([self.evaluator.observe('x')] * 13, cutoff=10)

class RestartAndVerifierTests(unittest.TestCase):
    def test_rejects_unrecognized_receipt_fields_even_with_new_digest(self):
        r = run_challenge()
        r['unreviewed_claim'] = 'derived_from_nothing'
        r['receipt_id'] = digest_payload({k: v for k, v in r.items()
                                         if k != 'receipt_id'})
        self.assertFalse(verify_receipt(r))

    def test_rejects_unbounded_identity(self):
        r = SyntheticEvaluator(hidden_world='W00').observe('x')
        r['ancestry'] = ['synthetic:' + 'x' * 500]
        with self.assertRaisesRegex(AdmissionError, 'identity_resource_cap'):
            admit_observation(r, cutoff=10)

    def test_receipt_writer_leaves_no_intermediate_files(self):
        r = run_challenge()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'result.json'
            self.assertTrue(write_receipt(path, r))
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ['result.json'])
            self.assertFalse(write_receipt(path, r))
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ['result.json'])

    def test_independent_process_verifies_and_rejects_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'result.json'
            write_receipt(path, run_challenge(source_ref='frozen-test-revision'))
            cmd = [sys.executable, '-m', 'icarus_engine.synthesis', '--verify', str(path)]
            ok = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertIn('VERIFIED_SYNTHETIC_ONLY', ok.stdout)
            doc = json.loads(path.read_text())
            doc['selected']['cost'] = 12
            path.write_text(json.dumps(doc))
            bad = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0)

    def test_verification_refuses_giant_receipt_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'too-large.json'
            path.write_bytes(b'x' * 65537)
            r = subprocess.run([sys.executable, '-m', 'icarus_engine.synthesis',
                                '--verify', str(path)], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)

    def test_receipt_file_rejects_duplicate_keys_and_excessive_nesting(self):
        receipt = run_challenge()
        duplicate = json.dumps({'schema_version': receipt['schema_version']})[:-1]
        duplicate += ',' + json.dumps(receipt)[1:]
        nesting = '[' * 2000 + '0' + ']' * 2000
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'invalid.json'
            for content in (duplicate, nesting):
                path.write_text(content, encoding='utf-8')
                self.assertFalse(verify_receipt_file(path))

    @unittest.skipUnless(hasattr(os, 'mkfifo'), 'requires a POSIX named pipe')
    def test_existing_pipe_fails_verification_and_write_without_waiting(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'receipt.pipe'
            os.mkfifo(path)
            script = '''
import sys
from icarus_engine.synthesis.challenge import run_challenge, verify_receipt_file, write_receipt

path = sys.argv[1]
assert not verify_receipt_file(path)
try:
    write_receipt(path, run_challenge())
except FileExistsError:
    pass
else:
    raise AssertionError('expected a receipt conflict')
'''
            result = subprocess.run([sys.executable, '-c', script, str(path)],
                                    capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
