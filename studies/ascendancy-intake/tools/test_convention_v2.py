#!/usr/bin/env python3
"""Convention v2 tests. Run from the directory containing tools/ + vendor/:
python3 -m unittest tools.test_convention_v2 -v
Corpus-parity tests skip when the local intake corpus is not present
(e.g. in the self-contained PR tree); all mechanism tests always run."""
import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import convention_v2 as cv2

BASE = Path(__file__).resolve().parents[1]


def make_candidate(title="Synthetic monthly momentum sort", **overrides):
    body = {
        "origin": "public_research",
        "source_repo": "reppiks490/Icarus",
        "source_commit": cv2.PINNED_INTAKE_COMMIT,
        "title": title,
        "hypothesis": "Past winners keep winning next month.",
        "mechanism": {
            "family": "momentum", "market": "us_equities",
            "timeframe": "monthly", "direction": "long_short",
            "entry_rule_type": "free_text_legacy_only",
            "exit_rule_type": "monthly_rebalance",
            "key_parameters_bucketed": {"formation": "6_month"},
            "parameters": {"formation_months": 6, "holding_months": 1},
            "structured_core": {
                "signal_operator": "cross_sectional_rank_sort",
                "universe": "us_equities_broad", "formation": "monthly_3_6",
                "holding": "monthly_1", "weighting": "equal",
                "direction": "long_short", "market": "equities",
                "timeframe": "monthly"},
            "executability_status": "needs_operator:cross_sectional_rank",
            "operator_requirements": ["cross_sectional_rank"],
            "holdout_status": "undeclared_not_evaluable",
            "family_id": cv2.FAMILY_ID,
            "falsifier_specs": [{
                "metric": "net_mean_excess_return", "threshold": 0,
                "alpha": 0.05, "cost_model_ref": "costs-v1",
                "regime_window": "post_publication"}],
        },
        "expected_advantage": {"direction": "positive"},
        "required_observations": [
            {"name": "monthly_equity_returns", "evidence_class": "observed"}],
        "falsifiers": ["Statistical: net mean excess return <= 0 OOS."],
        "evaluation_contract": {
            "objectives": [{"name": "net_sharpe_ratio", "direction": "max"}],
            "descriptor_keys": ["momentum"],
            "protected_holdout_required": True},
        "resource_budget": {"max_evaluations": 20, "max_wall_seconds": 300,
                            "max_cost_units": 1},
        "metadata": {"source_url": "https://example.org/paper",
                     "author": "A. Author", "source_title": "Paper",
                     "source_verified_against": "full_text"},
    }
    body.update(overrides)
    return body


def write_batch(tmp, bodies):
    """bodies: list of (slug, body). Returns (manifest, candidates_dir)."""
    cdir = Path(tmp) / "candidates"
    cdir.mkdir(parents=True, exist_ok=True)
    entries = []
    for slug, body in bodies:
        raw = json.dumps(body, indent=1, sort_keys=True).encode()
        (cdir / f"{slug}.json").write_bytes(raw)
        entries.append(cv2.manifest_entry(slug, f"{slug}.json", raw, body))
    manifest = cv2.build_manifest("test-001", entries, created_date="2026-12-24")
    return manifest, cdir


class FakeStore:
    """Idempotent store keyed by candidate_id, with crash injection."""
    def __init__(self, crash_after=None):
        self.rows, self.calls, self.crash_after = {}, 0, crash_after

    def _register(self, body):
        self.calls += 1
        if self.crash_after is not None and self.calls > self.crash_after:
            raise RuntimeError("simulated crash")
        cid = cv2.foundry_candidate_id(body)
        if cid in self.rows:
            return {"idempotent": True}
        self.rows[cid] = copy.deepcopy(body)
        return {"idempotent": False}

    def register(self, body):
        return self._register(body)

    def register_candidate(self, body):
        return self._register(body)


class ValidatorTests(unittest.TestCase):
    def test_valid_new_candidate(self):
        r = cv2.validate_v2(make_candidate())
        self.assertEqual(r["errors"], [], r)
        self.assertFalse(r["evaluable_without_holdout_pin"])  # holdout unpinned

    def test_unavailable_is_valid_registrable_not_error(self):
        body = make_candidate()
        body["required_observations"] = [{
            "name": "point_in_time_consensus_estimates",
            "evidence_class": "unavailable",
            "details": {"status": "needs_evidence"}}]
        r = cv2.validate_v2(body)
        self.assertEqual(r["errors"], [], r)
        self.assertEqual(r["data_status"], "needs_evidence")
        self.assertFalse(cv2.evaluable(body, holdout_id="h1"))

    def test_needs_evidence_literal_not_validator_error(self):
        body = make_candidate()
        body["required_observations"][0]["evidence_class"] = "needs_evidence"
        r = cv2.validate_v2(body)
        self.assertEqual(r["errors"], [], r)
        self.assertTrue(any("encode needs_evidence" in w for w in r["warnings"]))

    def test_observed_licensed_pit_without_manifest_ref_rejected(self):
        body = make_candidate()
        body["required_observations"] = [{
            "name": "point_in_time_consensus_estimates",
            "evidence_class": "observed"}]
        r = cv2.validate_v2(body)
        self.assertTrue(any("data_manifest_ref" in e for e in r["errors"]), r)
        body["required_observations"][0]["details"] = {
            "data_manifest_ref": "data-manifest:ibes-2026-12-24"}
        self.assertEqual(cv2.validate_v2(body)["errors"], [])

    def test_executability_required_and_consistent(self):
        body = make_candidate()
        del body["mechanism"]["executability_status"]
        self.assertTrue(any("executability_status required" in e
                            for e in cv2.validate_v2(body)["errors"]))
        body = make_candidate()
        body["mechanism"]["executability_status"] = "executable_now"
        self.assertTrue(any("executable_now but" in e
                            for e in cv2.validate_v2(body)["errors"]))
        body["mechanism"]["operator_requirements"] = ["weighted_sum"]
        self.assertEqual(cv2.validate_v2(body)["errors"], [])

    def test_ambiguous_or_parameter_rejected_strike_rule_ok(self):
        body = make_candidate()
        body["mechanism"]["parameters"]["holding_months"] = "6_or_12"
        self.assertTrue(any("ambiguous parameter" in e
                            for e in cv2.validate_v2(body)["errors"]))
        body["mechanism"]["parameters"] = {
            "strike_rule": "nearest_listed_at_or_above_spot"}
        self.assertEqual(cv2.validate_v2(body)["errors"], [])

    def test_volatile_metadata_and_unpinned_commit_rejected_new(self):
        body = make_candidate()
        body["metadata"]["retrieved_at"] = "2026-12-24T00:00:00Z"
        body["metadata"]["lane"] = "momentum"
        self.assertTrue(any("volatile metadata" in e
                            for e in cv2.validate_v2(body)["errors"]))
        body = make_candidate(source_commit="a" * 40)
        self.assertTrue(any("pinned intake" in e
                            for e in cv2.validate_v2(body)["errors"]))
        # legacy mode downgrades both to warnings
        r = cv2.validate_v2(body, mode="legacy")
        self.assertFalse(any("pinned intake" in e for e in r["errors"]))

    def test_free_text_structured_core_rejected(self):
        body = make_candidate()
        body["mechanism"]["structured_core"]["signal_operator"] = \
            "my_unique_rule_type_722_of_722"
        self.assertTrue(any("controlled vocabulary" in e
                            for e in cv2.validate_v2(body)["errors"]))

    def test_falsifier_specs_warned_not_blocking(self):
        body = make_candidate()
        del body["mechanism"]["falsifier_specs"]
        r = cv2.validate_v2(body)
        self.assertEqual(r["errors"], [])
        self.assertTrue(any("falsifier_specs" in w for w in r["warnings"]))

    def test_contract_identity_excludes_descriptor_keys(self):
        a, b = make_candidate(), make_candidate()
        b["evaluation_contract"]["descriptor_keys"] = ["totally", "different"]
        self.assertEqual(cv2.contract_identity_hash(a),
                         cv2.contract_identity_hash(b))
        self.assertNotEqual(
            cv2.normalize_candidate(a)["evaluation_contract"]["contract_hash"],
            cv2.normalize_candidate(b)["evaluation_contract"]["contract_hash"])
        self.assertNotEqual(cv2.contract_identity_hash(a, holdout_id="h1"),
                            cv2.contract_identity_hash(a))


class FingerprintTests(unittest.TestCase):
    def test_rfp_v2_rename_proof(self):
        a = make_candidate()
        b = make_candidate(title="Renamed repackaged idea")
        b["mechanism"]["entry_rule_type"] = "completely_new_wording"
        b["metadata"]["source_url"] = "https://example.org/other"
        self.assertEqual(cv2.research_fingerprint_v2(a),
                         cv2.research_fingerprint_v2(b))  # flag catches rename
        self.assertNotEqual(cv2.foundry_candidate_id(a),
                            cv2.foundry_candidate_id(b))
        self.assertTrue(cv2.research_fingerprint_v2(a).startswith("rfp-v2:"))


class DotFourCasesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        # Distinct titles: near-identical titles now trigger adjudication.
        titles = ["Alpha monthly equity sort", "Zeta weekly bond timing",
                  "Gamma daily currency rank"]
        self.bodies = [(f"cand-{i}", make_candidate(title=titles[i]))
                       for i in range(3)]
        # distinct structured cores so batch itself is clean
        for i, (_, body) in enumerate(self.bodies):
            body["mechanism"]["structured_core"]["formation"] = \
                ["monthly_1", "monthly_3_6", "monthly_12"][i]
            body["metadata"]["source_url"] = f"https://example.org/p{i}"
        self.manifest, self.cdir = write_batch(self.tmp.name, self.bodies)

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_batch_passes(self):
        r = cv2.preflight_v2(self.manifest, self.cdir)
        self.assertEqual(r["status"], "pass", r)
        self.assertEqual(r["checked"], 3)

    def test_a_slug_conflict(self):
        existing = [dict(self.manifest["candidates"][0],
                         file_digest="0" * 64, foundry_candidate_id="1" * 64,
                         research_fingerprint="rfp-v2:" + "2" * 64,
                         source_url="https://example.org/unrelated")]
        r = cv2.preflight_v2(self.manifest, self.cdir, existing=existing)
        self.assertEqual(r["status"], "rejected")
        self.assertTrue(any("slug conflict" in e for e in r["errors"]), r)

    def test_b_repackage_flag_requires_adjudication(self):
        existing = [dict(self.manifest["candidates"][0], slug="renamed-copy",
                         foundry_candidate_id="3" * 64,
                         file_digest="4" * 64,
                         source_url="https://example.org/unrelated")]
        r = cv2.preflight_v2(self.manifest, self.cdir, existing=existing)
        self.assertEqual(r["status"], "rejected")
        self.assertTrue(any("repackaged" in f for f in r["flags"]), r)
        self.assertTrue(any("adjudication" in e for e in r["errors"]), r)
        # with recorded distinct_because it passes the flag (still flagged)
        manifest = copy.deepcopy(self.manifest)
        manifest["candidates"][0]["adjudication"] = {
            "distinct_because": "different universe/holding; see adjudication file"}
        manifest["manifest_digest"] = cv2.manifest_digest(manifest)
        r = cv2.preflight_v2(manifest, self.cdir, existing=existing)
        self.assertEqual(r["status"], "pass", r)
        self.assertTrue(r["flags"])

    def test_c_exact_replay_no_op(self):
        existing = copy.deepcopy(self.manifest["candidates"])
        r = cv2.preflight_v2(self.manifest, self.cdir, existing=existing)
        self.assertEqual(r["status"], "no_op", r)

    def test_c_whitespace_reformat_is_not_replay(self):
        # Same semantic body, different bytes: same candidate_id, new digest.
        slug, body = self.bodies[0]
        raw = json.dumps(body, separators=(",", ":"), sort_keys=True).encode()
        (self.cdir / f"{slug}.json").write_bytes(raw)
        existing = copy.deepcopy(self.manifest["candidates"])
        r = cv2.preflight_v2(self.manifest, self.cdir, existing=existing)
        self.assertEqual(r["status"], "rejected", r)
        self.assertTrue(any("file_digest mismatch" in e for e in r["errors"]))

    def test_d_altered_bytes_and_mismatched_declared_id(self):
        for field in ("file_digest", "foundry_candidate_id",
                      "research_fingerprint", "evaluation_contract_hash"):
            manifest = copy.deepcopy(self.manifest)
            manifest["candidates"][0][field] = (
                "rfp-v2:" + "f" * 64 if field == "research_fingerprint"
                else "f" * 64)
            manifest["manifest_digest"] = cv2.manifest_digest(manifest)
            r = cv2.preflight_v2(manifest, self.cdir)
            self.assertEqual(r["status"], "rejected", (field, r))

    def test_manifest_tamper_detected_by_digest(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["counts"]["candidates"] = 99  # no re-seal
        r = cv2.preflight_v2(manifest, self.cdir)
        self.assertEqual(r["status"], "rejected")
        self.assertTrue(any("manifest_digest" in e for e in r["errors"]))

    def test_content_addressed_filename(self):
        name = cv2.content_addressed_manifest_filename("test-001", self.manifest)
        self.assertRegex(name, r"^manifest-test-001-[0-9a-f]{12}\.json$")


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        bodies = []
        for i in range(3):
            body = make_candidate(title=["Alpha monthly equity sort",
                                         "Zeta weekly bond timing",
                                         "Gamma daily currency rank"][i])
            body["mechanism"]["structured_core"]["formation"] = \
                ["monthly_1", "monthly_3_6", "monthly_12"][i]
            body["metadata"]["source_url"] = f"https://example.org/r{i}"
            bodies.append((f"reg-{i}", body))
        self.manifest, self.cdir = write_batch(self.tmp.name, bodies)

    def tearDown(self):
        self.tmp.cleanup()

    def test_register_order_and_idempotent_replay(self):
        foundry_store, evaluator_store, journal = FakeStore(), FakeStore(), []
        r = cv2.register_batch(self.manifest, self.cdir, foundry_store,
                               evaluator_store, journal)
        self.assertEqual(r["status"], "registered")
        self.assertEqual(len(foundry_store.rows), 3)
        self.assertEqual(len(evaluator_store.rows), 3)
        self.assertEqual([j["store"] for j in journal],
                         ["foundry", "evaluator"] * 3)  # store order
        # exact replay with same journal: no-op, no new store calls
        calls = (foundry_store.calls, evaluator_store.calls)
        r2 = cv2.register_batch(self.manifest, self.cdir, foundry_store,
                                evaluator_store, journal,
                                existing=self.manifest["candidates"])
        self.assertEqual(r2["status"], "no_op")
        self.assertEqual((foundry_store.calls, evaluator_store.calls), calls)

    def test_partial_failure_resume(self):
        # Crash on evaluator's 2nd candidate: candidate 2 is foundry_only.
        foundry_store = FakeStore()
        evaluator_store = FakeStore(crash_after=1)
        journal = []
        with self.assertRaises(RuntimeError):
            cv2.register_batch(self.manifest, self.cdir, foundry_store,
                               evaluator_store, journal)
        self.assertEqual(len(foundry_store.rows), 2)
        self.assertEqual(len(evaluator_store.rows), 1)
        # Resume with healthy evaluator + same journal completes exactly once.
        evaluator_store.crash_after = None
        r = cv2.register_batch(self.manifest, self.cdir, foundry_store,
                               evaluator_store, journal)
        self.assertEqual(r["status"], "registered")
        self.assertEqual(len(foundry_store.rows), 3)
        self.assertEqual(len(evaluator_store.rows), 3)
        pairs = [(j["foundry_candidate_id"], j["store"]) for j in journal]
        self.assertEqual(len(pairs), len(set(pairs)))  # no duplicate receipts

    def test_evaluator_only_partial_is_error(self):
        journal = [{"foundry_candidate_id":
                    self.manifest["candidates"][0]["foundry_candidate_id"],
                    "slug": "reg-0", "store": "evaluator"}]
        with self.assertRaises(cv2.RegistrationError):
            cv2.register_batch(self.manifest, self.cdir, FakeStore(),
                               FakeStore(), journal)

    def test_not_executable_registers_stamped_not_evaluable(self):
        foundry_store, evaluator_store, journal = FakeStore(), FakeStore(), []
        cv2.register_batch(self.manifest, self.cdir, foundry_store,
                           evaluator_store, journal)
        eval_rows = [j for j in journal if j["store"] == "evaluator"]
        self.assertTrue(all(j["evaluable"] is False for j in eval_rows))
        self.assertTrue(all("NOT_EXECUTABLE_YET" in j["disposition"]
                            for j in eval_rows))


class DotReplay20261225Tests(unittest.TestCase):
    """Dot's independent replay of draft #669 (2026-12-25): three
    adversarial probes that must reject/halt, never pass/register."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        bodies = []
        for i in range(3):
            body = make_candidate(title=["Alpha monthly equity sort",
                                         "Zeta weekly bond timing",
                                         "Gamma daily currency rank"][i])
            body["mechanism"]["structured_core"]["formation"] = \
                ["monthly_1", "monthly_3_6", "monthly_12"][i]
            body["metadata"]["source_url"] = f"https://example.org/d{i}"
            bodies.append((f"dot-{i}", body))
        self.manifest, self.cdir = write_batch(self.tmp.name, bodies)

    def tearDown(self):
        self.tmp.cleanup()

    def test_probe1_slug_conflict_despite_exact_replay_alias(self):
        # Exact bytes under an earlier alias + different candidate on the
        # current slug: replay must not branch around the slug check.
        existing = copy.deepcopy(self.manifest["candidates"])
        existing[0] = dict(existing[0], slug="earlier-alias")
        existing.append(dict(self.manifest["candidates"][0],
                             file_digest="0" * 64,
                             foundry_candidate_id="1" * 64,
                             research_fingerprint="rfp-v2:" + "2" * 64,
                             source_url="https://example.org/unrelated",
                             title="Unrelated occupant"))
        r = cv2.preflight_v2(self.manifest, self.cdir, existing=existing)
        self.assertEqual(r["status"], "rejected", r)
        self.assertTrue(any("slug conflict" in e for e in r["errors"]), r)

    def test_probe1b_inconsistent_ledger_rows_same_slug(self):
        existing = copy.deepcopy(self.manifest["candidates"])
        existing.append(dict(self.manifest["candidates"][0],
                             file_digest="0" * 64))
        r = cv2.preflight_v2(self.manifest, self.cdir, existing=existing)
        self.assertEqual(r["status"], "rejected", r)
        self.assertTrue(any("slug conflict" in e for e in r["errors"]), r)

    def test_probe2_mutation_during_registration_halts(self):
        cdir, manifest = self.cdir, self.manifest

        class MutatingStore(FakeStore):
            def register(self, body):
                result = super().register(body)
                target = cdir / manifest["candidates"][1]["file"]
                target.write_bytes(target.read_bytes() + b"\n")
                return result

        journal = []
        with self.assertRaises(cv2.RegistrationError):
            cv2.register_batch(manifest, cdir, MutatingStore(),
                               FakeStore(), journal)
        # Candidate 2 never registered in either store.
        cid2 = manifest["candidates"][1]["foundry_candidate_id"]
        self.assertFalse(any(j["foundry_candidate_id"] == cid2
                             for j in journal), journal)

    def test_probe3_resealed_header_provenance_and_authority(self):
        for field, bad in (("foundry_source_commit", "0" * 40),
                           ("foundry_source_blob_sha", "0" * 40),
                           ("foundry_source_repo", "someone/else"),
                           ("broker_authority", True),
                           ("production_decision_authorized", True),
                           ("execution_authorized", True)):
            manifest = copy.deepcopy(self.manifest)
            manifest[field] = bad
            manifest["manifest_digest"] = cv2.manifest_digest(manifest)
            r = cv2.preflight_v2(manifest, self.cdir)
            self.assertEqual(r["status"], "rejected", (field, r))


class B1NetAndStampTests(unittest.TestCase):
    """Regression tests for the 2026-12-24 adversarial re-check probes
    (F2 title/unclassified/both-entries, F3 body stamp, F4 panel parity)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def _batch(self, bodies, adjudications=None):
        manifest, cdir = write_batch(self.tmp.name, bodies)
        for entry, adj in zip(manifest["candidates"],
                              adjudications or [None] * len(bodies)):
            entry["adjudication"] = adj
        manifest["manifest_digest"] = cv2.manifest_digest(manifest)
        return manifest, cdir

    def test_title_similarity_in_batch_requires_both_adjudications(self):
        # Re-check probe (i): near-identical title, one bucket shifted,
        # new URL, different rfp -> must not pass without adjudication.
        a = make_candidate(
            title="Cross-sectional equity momentum winners minus losers")
        b = make_candidate(
            title="Cross-sectional equity momentum winners minus losers "
                  "revisited")
        b["mechanism"]["structured_core"]["formation"] = "monthly_12"
        b["metadata"]["source_url"] = "https://example.org/other-paper"
        self.assertNotEqual(cv2.research_fingerprint_v2(a),
                            cv2.research_fingerprint_v2(b))
        self.assertGreaterEqual(cv2.title_similarity(a["title"], b["title"]),
                                cv2.TITLE_SIMILARITY_THRESHOLD)
        bodies = [("title-a", a), ("title-b", b)]
        manifest, cdir = self._batch(bodies)
        r = cv2.preflight_v2(manifest, cdir)
        self.assertEqual(r["status"], "rejected", r)
        self.assertTrue(any("title similarity" in e for e in r["errors"]), r)
        # Adjudication on only the second entry still fails (both required).
        manifest, cdir = self._batch(
            bodies, [None, {"distinct_because": "different formation"}])
        r = cv2.preflight_v2(manifest, cdir)
        self.assertEqual(r["status"], "rejected", r)
        self.assertTrue(any("title-a" in e and "both" in e
                            for e in r["errors"]), r)
        # Both adjudicated: flagged but passes.
        adj = {"distinct_because": "formation bucket differs; counted trial"}
        manifest, cdir = self._batch(bodies, [adj, adj])
        r = cv2.preflight_v2(manifest, cdir)
        self.assertEqual(r["status"], "pass", r)
        self.assertTrue(any("title similarity" in f for f in r["flags"]), r)

    def test_title_similarity_vs_existing_requires_adjudication(self):
        body = make_candidate(
            title="Cross-sectional equity momentum winners minus losers")
        existing = [{
            "slug": "prior-momentum", "file_digest": "0" * 64,
            "foundry_candidate_id": "1" * 64,
            "research_fingerprint": "rfp-v2:" + "2" * 64,
            "source_url": "https://example.org/unrelated",
            "title": "Cross-sectional equity momentum winners minus "
                     "losers revisited"}]
        manifest, cdir = self._batch([("new-momentum", body)])
        r = cv2.preflight_v2(manifest, cdir, existing=existing)
        self.assertEqual(r["status"], "rejected", r)
        self.assertTrue(any("title similarity" in e for e in r["errors"]), r)
        manifest, cdir = self._batch(
            [("new-momentum", body)],
            [{"variant_of": "prior-momentum"}])
        r = cv2.preflight_v2(manifest, cdir, existing=existing)
        self.assertEqual(r["status"], "pass", r)

    def test_unclassified_declared_forces_adjudication(self):
        # Re-check probe (ii): 3 fields, and even all 8, unclassified must
        # not pass clean without adjudication.
        for fields in (["weighting", "universe", "formation"],
                       list(cv2.STRUCTURED_CORE_FIELDS)):
            body = make_candidate(title="Unclassified escape hatch probe")
            for field in fields:
                body["mechanism"]["structured_core"][field] = \
                    "unclassified_declared"
            self.assertEqual(cv2.validate_v2(body)["errors"], [])
            self.assertTrue(cv2.validate_v2(body)["adjudication_required"])
            manifest, cdir = self._batch([("unclassified-probe", body)])
            r = cv2.preflight_v2(manifest, cdir)
            self.assertEqual(r["status"], "rejected", (fields, r))
            self.assertTrue(any("unclassified_declared" in e
                                and "adjudication" in e
                                for e in r["errors"]), r)
            manifest, cdir = self._batch(
                [("unclassified-probe", body)],
                [{"distinct_because": "vocabulary has no truthful value; "
                                      "reviewed as distinct"}])
            r = cv2.preflight_v2(manifest, cdir)
            self.assertEqual(r["status"], "pass", (fields, r))

    def test_in_batch_rfp_collision_requires_both_adjudications(self):
        # Re-check probe (iii): first adjudication=null, second
        # distinct_because -> previously passed; must now reject.
        a = make_candidate(title="Alpha monthly equity sort")
        b = make_candidate(title="Zeta weekly bond timing")
        b["metadata"]["source_url"] = "https://example.org/zeta"
        self.assertEqual(cv2.research_fingerprint_v2(a),
                         cv2.research_fingerprint_v2(b))
        bodies = [("collide-a", a), ("collide-b", b)]
        manifest, cdir = self._batch(
            bodies, [None, {"distinct_because": "different mechanism"}])
        r = cv2.preflight_v2(manifest, cdir)
        self.assertEqual(r["status"], "rejected", r)
        self.assertTrue(any("collide-a" in e and "both" in e
                            for e in r["errors"]), r)
        adj = {"distinct_because": "same coarse core, different mechanism"}
        manifest, cdir = self._batch(bodies, [adj, adj])
        self.assertEqual(cv2.preflight_v2(manifest, cdir)["status"], "pass")

    def test_panel_name_parity_with_needs_operator(self):
        body = make_candidate()
        body["mechanism"]["executability_status"] = \
            "needs_precomputed_panel:factor_return_panel"
        body["mechanism"]["operator_requirements"] = ["some_other_operator"]
        r = cv2.validate_v2(body)
        self.assertTrue(any("needs_precomputed_panel:<name> must name" in e
                            for e in r["errors"]), r)
        body["mechanism"]["operator_requirements"].insert(
            0, "factor_return_panel")
        self.assertEqual(cv2.validate_v2(body)["errors"], [])

    def test_holdout_family_stamp_in_body(self):
        body = make_candidate()
        del body["mechanism"]["holdout_status"]
        self.assertTrue(any("holdout_status required" in e
                            for e in cv2.validate_v2(body)["errors"]))
        body = make_candidate()
        body["mechanism"]["family_id"] = "some-other-family"
        self.assertTrue(any("family_id" in e
                            for e in cv2.validate_v2(body)["errors"]))
        # Body claiming pinned while manifest holdout undeclared: rejected.
        body = make_candidate()
        body["mechanism"]["holdout_status"] = "pinned"
        manifest, cdir = self._batch([("pinned-claim", body)])
        r = cv2.preflight_v2(manifest, cdir)
        self.assertEqual(r["status"], "rejected", r)
        self.assertTrue(any("holdout" in e for e in r["errors"]), r)
        # Undeclared stamp is never evaluable, even executable + evidence +
        # a manifest holdout_id: pinning needs a superseding body.
        body = make_candidate()
        body["mechanism"]["executability_status"] = "executable_now"
        body["mechanism"]["operator_requirements"] = ["weighted_sum"]
        self.assertFalse(cv2.evaluable(body, holdout_id="h1"))
        body["mechanism"]["holdout_status"] = "pinned"
        self.assertTrue(cv2.evaluable(body, holdout_id="h1"))


class ParityAndCorpusTests(unittest.TestCase):
    @unittest.skipUnless(
        (BASE / "batches/momentum-001-bundle/loader/preflight.py").is_file(),
        "local corpus not present (self-contained PR tree)")
    def test_vendor_parity_vs_bundle_replica_momentum001(self):
        spec = importlib.util.spec_from_file_location(
            "bundle_preflight",
            BASE / "batches/momentum-001-bundle/loader/preflight.py")
        replica = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(replica)
        cdir = BASE / "batches/momentum-001-bundle/candidates"
        files = sorted(cdir.glob("*.json"))
        self.assertEqual(len(files), 25)
        for path in files:
            body = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(cv2.foundry_candidate_id(body),
                             replica.foundry_candidate_id(body), path.name)
            self.assertEqual(cv2.research_fingerprint_v1_legacy(body),
                             replica.research_fingerprint(body), path.name)

    @unittest.skipUnless((BASE / "intake").is_dir(),
                         "local corpus not present (self-contained PR tree)")
    def test_legacy_corpus_normalizes_and_audits(self):
        files = sorted((BASE / "intake").glob("*/*.json"))
        self.assertEqual(len(files), 722)
        for path in files:
            body = json.loads(path.read_text(encoding="utf-8"))
            cv2.normalize_candidate(body)  # Foundry's own, must not raise
            r = cv2.validate_v2(body, mode="legacy")
            self.assertFalse(any("unavailable" in e and "valid" not in e
                                 for e in r["errors"]), path)

    @unittest.skipUnless((BASE / "intake").is_dir(),
                         "local corpus not present (self-contained PR tree)")
    def test_ledger_backfill_rows(self):
        rows = cv2.ledger_backfill_rows(BASE / "intake", [])
        self.assertEqual(len(rows), 722)
        self.assertTrue(all(r["slug"] and r["path"] and r["file_digest"]
                            and r["foundry_candidate_id"] for r in rows))
        self.assertTrue(all(r["research_fingerprint"] is None for r in rows),
                            "rfp-v2 must not be invented for legacy bodies")
        again = cv2.ledger_backfill_rows(BASE / "intake", rows)
        self.assertEqual(again, [])  # append-only migration is idempotent


if __name__ == "__main__":
    unittest.main(verbosity=2)
