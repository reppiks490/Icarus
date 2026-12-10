"""Explicit, research-only entry points for the native AURA diagnostic worker.

Run ``python -m icarus_engine.ascendancy.aura_cli --help``. No background
scheduler, model call, provider collection, or broker operation is installed.
"""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from copy import deepcopy
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

from .evaluator import EvaluatorCascade, evaluation_stage_catalog
from .foundry import CandidateFoundry, normalize_candidate
from .native_validation import NativeContractValidator
from .aura_worker import canonical, digest, strict_json


_ROOT = Path(__file__).resolve().parents[2]
_SCHEMA = "icarus-aura-command-v1"
_AUTHORITY = {"execution_authorized": False, "production_decision_authorized": False}
_DEMO_ID = "aura-synthetic-signal-v1"


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def _read_json(path, *, maximum=262144):
    with Path(path).open("rb") as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("JSON input exceeds the command bound")
    def reject_constant(value):
        raise ValueError(f"non-finite JSON constant: {value}")
    try:
        value = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=reject_constant)
    except RecursionError as ex:
        raise ValueError("JSON nesting exceeds parser limit") from ex
    if not isinstance(value, dict):
        raise ValueError("JSON input must be an object")
    return value


def _source_revision(checkout_root):
    def git(*args):
        result = subprocess.run(
            ["git", "-C", str(checkout_root), *args], capture_output=True,
            text=True, encoding="utf-8", timeout=5,
        )
        if result.returncode:
            raise ValueError("a local Icarus Git checkout is required for the demonstration")
        return result.stdout.strip()
    remote = git("remote", "get-url", "origin")
    if remote not in {"https://github.com/reppiks490/Icarus.git",
                      "https://github.com/reppiks490/Icarus",
                      "git@github.com:reppiks490/Icarus.git"}:
        raise ValueError("demonstration checkout origin must be reppiks490/Icarus")
    revision = git("rev-parse", "--verify", "HEAD^{commit}")
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("checkout did not return an exact Git revision")
    return revision


def _register(base_dir, body):
    candidate = normalize_candidate(body)  # Validate before creating any database.
    foundry = CandidateFoundry(base_dir).register(candidate)
    evaluated = EvaluatorCascade(base_dir).register_candidate(candidate)
    return {"candidate": evaluated["candidate"],
            "idempotent": foundry["idempotent"] and evaluated["idempotent"],
            "foundry_registered": True, "evaluator_registered": True, **_AUTHORITY}


def _demo_candidate(revision, dataset_sha256, control):
    return normalize_candidate({
        "origin": "generated_math", "source_repo": "reppiks490/Icarus",
        "source_commit": revision, "title": f"AURA synthetic demonstration: {control}",
        "hypothesis": "A declared weighted-sum mechanism must survive a measured association/null screen.",
        "mechanism": {
            "type": "aura_cross_sectional_signal_v1", "operator": "weighted_sum",
            "inputs": ["signal", "noise"],
            "weights": {"signal": 1.0 if control == "positive_signal" else 0.0,
                        "noise": 0.0 if control == "positive_signal" else 1.0},
            "outputs": ["score"],
        },
        "expected_advantage": {"target": "mean_rank_ic", "direction": "increase",
                               "scope": "synthetic_fixture_only"},
        "required_observations": [{"name": "signal", "evidence_class": "derived"},
                                  {"name": "noise", "evidence_class": "derived"}],
        "falsifiers": ["mean rank IC below the preregistered effect threshold",
                       "within-time permutation control is not rejected"],
        "evaluation_contract": {
            "objectives": [{"name": "mean_rank_ic", "direction": "max"}],
            "descriptor_keys": ["data_kind"], "protected_holdout_required": True,
        },
        "resource_budget": {"max_evaluations": 10, "max_wall_seconds": 60,
                            "max_cost_units": 0.0},
        "metadata": {"aura_smoke_nulls": {
            "schema_version": "icarus-aura-smoke-request-v1", "dataset_id": _DEMO_ID,
            "dataset_sha256": dataset_sha256, "seed": 1729, "permutations": 99,
            "minimum_effect": 0.25, "embargo_seconds": 30,
        }, "synthetic_fixture": True, "market_performance_evaluated": False},
    })


def _worker(base_dir, data_root, registry, timeout=5.0):
    from .aura_worker_adapter import AuraScientificWorker
    return AuraScientificWorker(base_dir, evaluator=EvaluatorCascade(base_dir),
                                data_root=data_root, dataset_allowlist=registry,
                                worker_timeout=timeout)


def _check_demo_candidates(base, candidate_ids):
    """Check both native ledgers without initializing or writing either one."""
    placeholders = ",".join("?" for _ in candidate_ids)
    for filename in ("ascendancy_candidates.sqlite3", "ascendancy_evaluator.sqlite3"):
        path = base / "research" / filename
        if not path.exists():
            continue
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as database:
            candidate_table = database.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='candidates'"
            ).fetchone()
            if candidate_table is None:
                # A crash can leave an empty database before its first schema commit.
                if database.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                    raise ValueError("demonstration state contains an unrecognized native ledger")
                continue
            unrelated = database.execute(
                "SELECT 1 FROM candidates WHERE candidate_id IS NULL "
                f"OR candidate_id NOT IN ({placeholders}) LIMIT 1", candidate_ids,
            ).fetchone()
            if unrelated:
                raise ValueError("demo state contains unrelated native candidates; choose a new directory")


def _demonstrate(args):
    base = Path(args.base_dir)
    marker = base / "aura_demo_manifest.json"
    if base.exists() and any(base.iterdir()) and not marker.is_file():
        raise ValueError("demo requires an empty directory or its own matching demonstration state")
    revision = _source_revision(args.checkout_root)
    data_root = Path(args.data_root or _ROOT / "tests_engine/fixtures/aura/worker")
    registry = _read_json(data_root / "dataset_registry.json")
    if _DEMO_ID not in registry:
        raise ValueError("demonstration dataset is absent from the fixture registry")
    entry = registry[_DEMO_ID]
    if not isinstance(entry, dict) or entry.get("data_kind") != "synthetic_fixture":
        raise ValueError("the demonstration requires the explicitly synthetic fixture")
    controls = ["positive_signal", "null_feature"]
    candidates = [_demo_candidate(revision, entry["sha256"], control) for control in controls]
    manifest = {"schema_version": "icarus-aura-demo-v1", "source_commit": revision,
                "registry_sha256": hashlib.sha256(_canonical(registry).encode()).hexdigest(),
                "candidate_ids": [x["candidate_id"] for x in candidates], **_AUTHORITY}
    if marker.exists():
        if _read_json(marker) != manifest:
            raise ValueError("demonstration state is bound to a different source or dataset; choose a new directory")
    # Marker identity does not prove that later registrations kept the ledgers isolated.
    # Missing controls are valid interrupted demos; any unrelated candidate is not.
    _check_demo_candidates(base, manifest["candidate_ids"])
    if not marker.exists():
        base.mkdir(parents=True, exist_ok=True)
        with marker.open("x", encoding="utf-8") as stream:
            stream.write(_canonical(manifest) + "\n")
    # Register both independent controls before the existing bounded validator runs.
    for candidate in candidates:
        _register(base, candidate)
    evaluator = EvaluatorCascade(base)
    validator = NativeContractValidator(base, evaluator=evaluator,
                                        checkout_root=args.checkout_root, max_candidates=2,
                                        worker_timeout=5.0, enabled=False)
    validation = validator.run_once()
    runner = _worker(base, data_root, registry)
    experiments = []
    for control, candidate in zip(controls, candidates):
        result = runner.run_candidate(candidate["candidate_id"])
        # The native evaluator's persisted state is the authority for progression.
        result["candidate"] = evaluator.candidate(candidate["candidate_id"])
        result["control"] = control
        experiments.append(result)
    expected = (experiments[0]["candidate"]["next_stage"] == "LOW_FIDELITY_REPLAY"
                and experiments[1]["candidate"]["state"] == "HALTED_FAILED")
    return {"status": "DEMONSTRATED" if expected else "BLOCKED",
            "synthetic_fixture": True, "data_kind": "synthetic_fixture",
            "market_performance_evaluated": False, "source_commit": revision,
            "contract_validation": validation, "experiments": experiments,
            "remaining_gates": [x["id"] for x in evaluation_stage_catalog()[2:]],
            "evaluator_receipt_count": evaluator.snapshot()["receipt_count"], **_AUTHORITY}


def _write_exact(path, raw):
    path = Path(path)
    raw = raw.encode("utf-8") if isinstance(raw, str) else raw
    if path.is_symlink():
        raise ValueError("campaign output cannot replace a symbolic link")
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("existing campaign artifact differs; choose a new isolated directory")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)


def _fixture_export(base, *, variant, groups):
    from .aura_source_adapter import fixture_source_bundle, build_fixture_export
    bundle = fixture_source_bundle(variant=variant, group_count=groups)
    source = base / "sources" / bundle["plan"]["dataset_id"]
    for kind in ("snapshots", "cache"):
        for relative, raw in bundle[kind].items():
            _write_exact(source / kind / relative, raw)
    result = build_fixture_export(bundle["plan"], snapshots_root=source / "snapshots", cache_root=source / "cache",
                                  fixture_admission=bundle["fixture_admission"])
    if result["state"] != "exported":
        raise ValueError("recognized source fixture export was refused: " + canonical(result))
    dataset_id = result["dataset_id"]
    registration = deepcopy(result["enrollment_proposal"])
    registration["relative_path"] = dataset_id + "/dataset.json"
    registration["provenance"]["relative_path"] = dataset_id + "/source-provenance.json"
    _write_exact(base / "inputs" / registration["relative_path"], result["dataset_json"])
    _write_exact(base / "inputs" / registration["provenance"]["relative_path"], result["provenance_json"])
    return result, registration


def _campaign_replay(export, *, declining=False):
    """A separately invented minute tape; never interpolate retained market bars."""
    from ..assets import AssetSpec
    from ..runtime import RunnerConfig
    from ..strategy.inputs import Inputs
    from .aura_source_contracts import utc_fraction
    dataset = strict_json(export["dataset_json"])
    provenance = strict_json(export["provenance_json"])
    symbols = sorted({row["instrument"] for row in dataset["rows"]})
    decisions = sorted({row["decision_at"] for row in dataset["rows"]})
    feature = "realized_vol_20d_pct"
    baseline = {"type": "aura_cross_sectional_signal_v1", "operator": "weighted_sum",
                "inputs": [feature], "weights": {feature: -1.0}, "outputs": ["score"]}
    start, flatten, end = decisions[0] - 60, decisions[-1] + 60, decisions[-1] + 120
    protocol = {"baseline_mechanism": baseline, "universe": symbols, "chart_minutes": 1,
                "source_minutes": 1, "calendar": "crypto", "warmup_start": start,
                "window_start": start, "window_end": end, "decision_start_at": decisions[0],
                "flatten_decision_at": flatten, "score_to_position": {"deadband": 0.0, "quantity": 1},
                "costs": {"commission_per_contract_per_fill": 1.0, "slippage_ticks": 1},
                "capital_per_instrument": 100000.0, "minimum_candidate_completed_trades": 6,
                "minimum_baseline_completed_trades": 6, "minimum_net_return_delta": .0001,
                "maximum_drawdown_fraction": .5}
    instruments = []
    for index, symbol in enumerate(symbols):
        spec = AssetSpec(symbol, "Invented AURA tape; ticker label only", "coinbase", symbol + "-FIXTURE",
                         "crypto", .5, 2.0, kind="crypto", chart_tf="1", capital=100000.0,
                         commission=1.0, slippage_ticks=1, security_source="standard")
        inputs = Inputs()
        cfg = asdict(RunnerConfig(spec, inputs, warmup_bars=0, fixed_pts_scale=1.0, mintick=.5,
                                  sources=["aura-invented-minute-tape-v1"], pts_ref_price=0))
        del cfg["spec"], cfg["inputs"]
        bars = []
        for minute, clock in enumerate(range(start, end, 60)):
            price = 200 + index * 10 + (-.25 if declining else .25) * minute
            bars.append({"open_at": clock, "source_minutes": 1, "o": price, "h": price + 1,
                         "l": price - 1, "c": price, "v": 10, "completed_at": clock + 60,
                         "available_at": clock + 60, "local_received_at": clock + 60})
        instruments.append({"symbol": symbol, "asset_spec": asdict(spec), "runner_config": cfg,
                            "inputs": inputs.to_dict(), "tick": .5, "multiplier": 2.0,
                            "fixed_pts_scale": 1.0, "scale_known_at": None, "deep": {}, "bars": bars})
    price_identity = {"source_id": "aura-invented-minute-tape-v1", "source_version": "1",
        "adapter_id": "aura-declared-minute-fixture-v1", "transform_id": "literal-finite-OHLC-v1",
        "raw_manifest_sha256": digest({"generator": "aura-invented-minute-tape-v1", "declining": declining}),
        "cache_sha256": digest([{"symbol": row["symbol"], "bars": row["bars"]} for row in instruments]),
        "interval_convention": "[start,end)", "receiver_contract": "completed<=available<=received",
        "admission_reference": "fixture:separate-invented-minute-tape", "admission_scope": "synthetic_fixture_only"}
    feature_identity = {**price_identity, "source_id": dataset["dataset_id"],
        "adapter_id": "engine-retained-snapshot-fixture-v1", "transform_id": provenance["transform"]["schema_version"],
        "raw_manifest_sha256": export["enrollment_proposal"]["admission"]["source_set_sha256"],
        "cache_sha256": export["dataset_sha256"], "admission_reference": "fixture:invented-engine-snapshot-v1"}
    generated = {decision: int(utc_fraction(receipt["generated_at"]))
                 for decision, receipt in zip(decisions, provenance["receipts"]["features"])}
    source_provenance = {"schema_version": "icarus-aura-replay-source-provenance-v1", "price_source": price_identity,
        "feature_source": feature_identity, "feature_bindings": [
            {"sample_id": row["sample_id"], "interval_start_at": generated[row["decision_at"]],
             "interval_end_at": row["observed_at"], "available_at": row["available_at"],
             "local_received_at": row["local_received_at"], "features_sha256": digest(row["features"])} for row in dataset["rows"]]}
    return {"schema_version": "icarus-aura-replay-bundle-v1",
            "bundle_id": dataset["dataset_id"] + ("-falling-prices" if declining else "-rising-prices"),
            "data_kind": "synthetic_fixture", "partition": "development", "evaluation_as_of": dataset["evaluation_as_of"],
            "signal_dataset_id": dataset["dataset_id"], "signal_dataset_sha256": export["dataset_sha256"],
            "source_provenance": source_provenance, "protocol": protocol, "instruments": instruments}


def _campaign_fitting(export, registration, *, duplicate=False):
    dataset = strict_json(export["dataset_json"])
    base = min(row["decision_at"] for row in dataset["rows"])
    def window(first, last):
        return {"start_at": base + first * 3900, "end_at": base + last * 3900}
    folds = [{"fold_id": name, "role": role, "train": window(0, start), "validation": None,
              "test": window(start, start + 2), "fit_as_of": base + start * 3900}
             for name, role, start in (("early-ablation", "ablation", 4), ("later-one", "walk_forward", 8),
                                       ("later-two", "walk_forward", 12))]
    criteria = {"minimum_rows": 12, "minimum_groups": 2, "minimum_mean_log_loss_gain": .01,
                "minimum_positive_fold_fraction": 1.0}
    return {"schema_version": "icarus-aura-fitting-request-v1", "dataset_id": dataset["dataset_id"],
        "dataset_sha256": export["dataset_sha256"], "source_admission_sha256": digest(registration),
        "score_operator": "candidate_weighted_sum_v1", "baseline_inputs": ["realized_vol_20d_pct"] if duplicate else [],
        "target": {"key": "label", "transform": "label_gt_threshold_v1", "horizon_seconds": 3600, "threshold": 3.5 / 64},
        "learner": {"name": "native_logit_newton_v1", "l2": .02, "max_iterations": 100,
                    "tolerance": 1e-10, "max_gradient_residual": 1e-6},
        "preprocessor": "train_mean_population_std_v1", "folds": folds, "embargo_seconds": 300,
        "selection_policy": "fixed_recipe_no_validation_selection_v1", "rolling_policy": "expanding_received_labels_v1",
        "seed": None, "acceptance": {"ablation": dict(criteria), "walk_forward": dict(criteria)}}


def prepare_campaign(base_dir, *, checkout_root=_ROOT):
    """Freeze all controls, sources and recipes before any native measurement."""
    base = Path(base_dir).resolve()
    manifest_path = base / "aura_campaign.json"
    if manifest_path.exists():
        manifest = _read_json(manifest_path, maximum=1_048_576)
        if (manifest.get("schema_version") != "icarus-aura-connected-campaign-v1"
                or manifest.get("campaign_id") != digest({k: v for k, v in manifest.items() if k != "campaign_id"})):
            raise ValueError("campaign manifest identity differs")
        for candidate in manifest["candidates"]:
            if canonical(normalize_candidate(candidate)) != canonical(candidate):
                raise ValueError("campaign candidate identity differs")
        return manifest
    if base.exists() and any(base.iterdir()):
        raise ValueError("campaign requires an empty directory or its own matching manifest")
    revision = _source_revision(checkout_root)
    exports, registry = {}, {}
    for variant, groups in (("positive", 4), ("positive", 16), ("null", 4), ("degenerate", 4)):
        exported, registration = _fixture_export(base, variant=variant, groups=groups)
        exports[(variant, groups)] = exported
        registry[exported["dataset_id"]] = registration
    candidates, summaries = [], []
    later = exports[("positive", 16)]
    controls = (("positive_signal", "positive", False, False), ("null_association", "null", False, False),
                ("degenerate_labels", "degenerate", False, False), ("adverse_prices", "positive", True, False),
                ("duplicate_score", "positive", False, True))
    for control, variant, declining, duplicate in controls:
        early = exports[(variant, 4)]
        bundle = _campaign_replay(early, declining=declining)
        raw = canonical(bundle)
        bundle_sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        registry[bundle["bundle_id"]] = {"relative_path": bundle["bundle_id"] + ".json", "sha256": bundle_sha,
            "partition": "development", "data_kind": "synthetic_fixture", "evaluation_as_of": bundle["evaluation_as_of"]}
        _write_exact(base / "inputs" / registry[bundle["bundle_id"]]["relative_path"], raw)
        body = _demo_candidate(revision, early["dataset_sha256"], "positive_signal")
        body.update(title="AURA connected control: " + control,
            hypothesis="A frozen synthetic control must traverse truthful native stages and stop when its measured claim fails.",
            mechanism={"type": "aura_cross_sectional_signal_v1", "operator": "weighted_sum",
                       "inputs": ["realized_vol_20d_pct"], "weights": {"realized_vol_20d_pct": 1.0}, "outputs": ["score"]},
            required_observations=[{"name": "realized_vol_20d_pct", "evidence_class": "derived"}],
            resource_budget={"max_evaluations": 20, "max_wall_seconds": 180, "max_cost_units": 0.0})
        body["metadata"] = {"aura_campaign": {"control": control, "data_kind": "synthetic_fixture",
            "price_tape_scope": "separate invented minute bars; 24/7 replay mechanics; no equity-market simulation claim"},
            "aura_smoke_nulls": {"schema_version": "icarus-aura-smoke-request-v1", "dataset_id": early["dataset_id"],
                "dataset_sha256": early["dataset_sha256"], "seed": 17, "permutations": 99, "minimum_effect": .1,
                "embargo_seconds": 300},
            "aura_low_fidelity_replay": {"schema_version": "icarus-aura-replay-request-v1", "signal_dataset_id": early["dataset_id"],
                "signal_dataset_sha256": early["dataset_sha256"], "replay_bundle_id": bundle["bundle_id"],
                "replay_bundle_sha256": bundle_sha, "protocol_sha256": digest(bundle["protocol"])},
            "aura_fitting": _campaign_fitting(later, registry[later["dataset_id"]], duplicate=duplicate)}
        candidates.append(normalize_candidate(body))
    for (variant, groups), exported in exports.items():
        summaries.append({"variant": variant, "groups": groups, "dataset_id": exported["dataset_id"],
                          "dataset_sha256": exported["dataset_sha256"], "provenance_sha256": exported["provenance_sha256"]})
    manifest = {"schema_version": "icarus-aura-connected-campaign-v1", "source_repo": "reppiks490/Icarus",
        "source_commit": revision, "registry": registry, "source_exports": summaries, "candidates": candidates,
        "claim_scope": "invented-source and native research integration, no market qualification",
        "study_protocol": {"schema_version": "icarus-aura-fixed-study-v1", "name": "AURA five fixed controls",
            "source_repo": "reppiks490/Icarus", "source_commit": revision, "dataset_sha256": digest(registry),
            "alpha": .05, "history_scope": "prospective_controlled_runner", "stopping_rule": "all_planned_or_resource_cap",
            "maximum_evaluations": 40, "maximum_wall_seconds": 300.0}, **_AUTHORITY}
    manifest["campaign_id"] = digest(manifest)
    _write_exact(base / "inputs" / "registry.json", canonical(registry))
    _write_exact(manifest_path, canonical(manifest))
    return manifest


class _ReadOnlyEvaluator(EvaluatorCascade):
    """Use native decoding without initializing a ledger or changing its schema."""
    def __init__(self, base_dir):
        self.base_dir = Path(base_dir).resolve()
        self.path = self.base_dir / "research" / "ascendancy_evaluator.sqlite3"
        if not self.path.is_file():
            raise ValueError("no existing native evaluator state in the requested directory")

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA query_only=ON")
            con.execute("BEGIN")
            yield con


def _diagnose_retained(retained):
    from .aura_diagnostics import from_fitting_report, from_replay_report
    report, manifest = retained["run"], retained["manifest"]
    measurement = report.get("measurement_report")
    if measurement is None or measurement.get("assessment_state") != "measured":
        return {"available": False, "reason": "NO_COMPLETE_MEASURED_ARTIFACT", **_AUTHORITY}
    if report["stage"] == "LOW_FIDELITY_REPLAY":
        return from_replay_report(measurement, manifest)
    if report["stage"] == "ABLATION":
        measurement = measurement["fitting_report"]
    return from_fitting_report(measurement, manifest)


def _run_summary(run):
    fields = ("run_id", "stage", "state", "assessment_state", "outcome", "metrics",
              "submission_state", "receipt_id", "resource_usage", "resource_accounting_complete", "error")
    return {key: run.get(key) for key in fields}


def run_campaign(base_dir, *, checkout_root=_ROOT):
    """Run the fixed development family through real native screens and queue."""
    from .aura_experiment_queue import AuraExperimentQueue
    from .aura_stage_worker import AuraStageWorker
    from .aura_trial_ledger import fixed_family_adjustments
    base = Path(base_dir).resolve()
    manifest = prepare_campaign(base, checkout_root=checkout_root)
    candidate_ids = [c["candidate_id"] for c in manifest["candidates"]]
    _check_demo_candidates(base, candidate_ids)
    for candidate in manifest["candidates"]:
        _register(base, candidate)
    evaluator = EvaluatorCascade(base)
    host = AuraStageWorker(base, evaluator=evaluator, data_root=base / "inputs",
                           dataset_allowlist=manifest["registry"], worker_timeout=20.0)
    queue = AuraExperimentQueue(base, evaluator=evaluator, stage_worker=host)
    # Freeze every slot before contract validation, smoke, or model fitting.
    frozen = queue.create(manifest["study_protocol"], candidate_ids, max_trials_per_invocation=4,
                          stage_wall_seconds=20.0, max_concurrent_trials=4)
    validator = NativeContractValidator(base, evaluator=evaluator, checkout_root=checkout_root,
                                        max_candidates=16, worker_timeout=5.0, enabled=False)
    contract = validator.run_once()
    smoke = _worker(base, base / "inputs", manifest["registry"])
    screens = {cid: smoke.run_candidate(cid)["run"] for cid in candidate_ids}
    invocations = []
    job = frozen
    # Explicit bounded invocation, never a background scheduler or open search.
    for index in range((len(candidate_ids) + 3) // 4 + 1):
        if job["state"] != "ACTIVE":
            break
        invocation = queue.run_once(job["job_id"], worker_id="aura-connected-campaign-v1", max_trials=4)
        invocations.append({"processed_count": invocation["processed_count"], "idempotent": invocation["idempotent"]})
        job = invocation["snapshot"]
        if invocation["processed_count"] == 0:
            break
    job = queue.snapshot(job["job_id"])
    trial_by_candidate = {row["candidate_id"]: row for row in job["trials"]}
    controls, raw_p = [], {}
    for definition in manifest["candidates"]:
        cid = definition["candidate_id"]
        current, trial = evaluator.candidate(cid), trial_by_candidate[cid]
        stages = []
        for stage in ("LOW_FIDELITY_REPLAY", "ABLATION", "WALK_FORWARD"):
            retained = host.retained_run(cid, stage=stage)
            if retained is not None:
                stages.append({**_run_summary(retained["run"]),
                               "manifest_sha256": digest(retained["manifest"]),
                               "diagnostics": _diagnose_retained(retained)})
        p_value = screens[cid].get("metrics", {}).get("permutation_p_value")
        if p_value is not None:
            raw_p[trial["trial_id"]] = p_value
        controls.append({"control": definition["metadata"]["aura_campaign"]["control"],
            "candidate_id": cid, "source_commit": definition["source_commit"],
            "native_state": current["state"], "next_stage": current["next_stage"],
            "qualified_shadow": current["qualified_shadow"], "resource_used": current["resource_used"],
            "queue_state": trial["state"], "prior_native_usage": trial["prior_native_usage"],
            "smoke": _run_summary(screens[cid]), "stages": stages, **_AUTHORITY})
    observed = {row["control"]: row for row in controls}
    positive = observed["positive_signal"]
    expected = (job["state"] == "COMPLETE" and positive["next_stage"] == "OOS"
        and [row["outcome"] for row in positive["stages"]] == ["PASS"] * 3
        and observed["null_association"]["smoke"]["outcome"] == "FAIL"
        and observed["degenerate_labels"]["smoke"]["outcome"] == "INCONCLUSIVE"
        and [(row["stage"], row["outcome"]) for row in observed["adverse_prices"]["stages"]] == [("LOW_FIDELITY_REPLAY", "FAIL")]
        and [(row["stage"], row["outcome"]) for row in observed["duplicate_score"]["stages"]] == [("LOW_FIDELITY_REPLAY", "PASS"), ("ABLATION", "FAIL")])
    inventory = job["trial_inventory"]
    return {"status": "DEMONSTRATED" if expected else "BLOCKED", "campaign_id": manifest["campaign_id"],
        "source_repo": manifest["source_repo"], "source_commit": manifest["source_commit"],
        "job_id": job["job_id"], "study_id": job["study_id"], "queue_state": job["state"],
        "queue_resources": job["resources"], "queue_resource_scope": job["resource_scope"],
        "contract_validation": contract, "queue_invocations": invocations, "controls": controls,
        "trial_inventory": inventory, "family_adjustments": fixed_family_adjustments(inventory, raw_p) if inventory["complete"] else None,
        "evaluator_receipt_count": evaluator.snapshot()["receipt_count"],
        "synthetic_fixture": True, "market_performance_evaluated": False,
        "remaining_gates": [x["id"] for x in evaluation_stage_catalog()[5:]],
        "claim_scope": manifest["claim_scope"], **_AUTHORITY}


def _source_command(args):
    from .aura_source_adapter import build_fixture_export, inspect_retained_source
    plan = _read_json(args.plan, maximum=1_048_576)
    if args.command == "inspect-source":
        result = inspect_retained_source(plan, snapshots_root=args.snapshots_root, cache_root=args.cache_root,
                                          cache_restore=_read_json(args.cache_restore))
        return {"status": "BLOCKED" if result["state"] == "blocked" else "INSPECTED", "inspection": result}
    result = build_fixture_export(plan, snapshots_root=args.snapshots_root, cache_root=args.cache_root,
                                  fixture_admission=_read_json(args.admission))
    if result["state"] != "exported":
        return {"status": "BLOCKED", "export": result}
    output = Path(args.output_dir).resolve()
    _write_exact(output / "dataset.json", result["dataset_json"])
    _write_exact(output / "source-provenance.json", result["provenance_json"])
    _write_exact(output / "enrollment-proposal.json", canonical(result["enrollment_proposal"]))
    return {"status": "EXPORTED", "output_dir": str(output),
            "export": {key: value for key, value in result.items() if key not in {"dataset_json", "provenance_json"}}}


def _stage_worker(args, evaluator):
    from .aura_stage_worker import AuraStageWorker
    registry = _read_json(args.registry, maximum=1_048_576) if args.registry else {}
    return AuraStageWorker(args.base_dir, evaluator=evaluator, data_root=args.data_root or args.base_dir / "inputs",
                           dataset_allowlist=registry, worker_timeout=args.worker_timeout)


def _queue_command(args):
    from .aura_experiment_queue import AuraExperimentQueue
    if args.command == "queue-status":
        return {"status": "READ", "queue": AuraExperimentQueue.read_snapshot(args.base_dir)}
    if args.command != "queue-create" and not (args.base_dir / "research" / "aura_experiment_queue.sqlite3").is_file():
        raise ValueError("no existing AURA queue in the requested directory")
    evaluator = EvaluatorCascade(args.base_dir)
    runner = _stage_worker(args, evaluator) if args.command == "queue-run" else None
    queue = AuraExperimentQueue(args.base_dir, evaluator=evaluator, stage_worker=runner)
    if args.command == "queue-create":
        return {"status": "PLANNED", "queue": queue.create(_read_json(args.protocol), args.candidate_id,
            stop_after_stage=args.stop_after_stage, max_trials_per_invocation=args.max_trials,
            stage_wall_seconds=args.stage_wall_seconds, max_concurrent_trials=args.max_concurrent_trials)}
    if args.command == "queue-cancel":
        return {"status": "CANCELLED", "queue": queue.cancel(args.job_id, reason=args.reason)}
    result = queue.run_once(args.job_id, worker_id=args.worker_id, max_trials=args.max_trials)
    return {"status": "PROCESSED", **result}


def native_source_inventory(checkout_root=_ROOT):
    """Bind committed Python bytes, refusing a mixed working-tree identity."""
    root = Path(checkout_root).resolve()
    revision = _source_revision(root)
    def git(*args):
        result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=10)
        if result.returncode:
            raise ValueError("could not read the exact native source inventory")
        return result.stdout
    if git("status", "--porcelain", "--untracked-files=all", "--", "icarus_engine"):
        raise ValueError("native source inventory requires committed unchanged Python sources")
    inventory = []
    for record in git("ls-tree", "-r", "-z", revision, "--", "icarus_engine").split(b"\0"):
        if not record:
            continue
        metadata, path_raw = record.split(b"\t", 1)
        mode, kind, blob = metadata.decode("ascii").split()
        path = path_raw.decode("utf-8")
        if not path.endswith(".py"):
            continue
        source = root / path
        if kind != "blob" or mode not in {"100644", "100755"} or source.is_symlink():
            raise ValueError("native Python source is not a regular committed file")
        raw = source.read_bytes()
        actual_blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        if actual_blob != blob:
            raise ValueError("native source bytes differ from their committed Git blob")
        inventory.append({"repository": "reppiks490/Icarus", "revision": revision, "path": path,
                          "git_blob_sha": blob, "sha256": hashlib.sha256(raw).hexdigest()})
    if not inventory:
        raise ValueError("no committed native Python sources were found")
    return sorted(inventory, key=lambda row: row["path"])


def _graph_command(args):
    from .aura_capability_graph import build_federation_graph, attach_native_stage_evidence, analyze_gaps
    from .aura_stage_worker import AuraStageWorker
    graph = build_federation_graph(native_sources=native_source_inventory(args.checkout_root))
    snapshot = AuraStageWorker.read_snapshot(args.base_dir)
    retained = [AuraStageWorker.read_retained_run(args.base_dir, row["candidate_id"], stage=row["stage"])
                for row in snapshot["runs"]]
    graph = attach_native_stage_evidence(graph, retained)
    if args.output_file:
        _write_exact(args.output_file, canonical(graph))
    return {"status": "READ", "graph": graph, "gaps": analyze_gaps(graph),
            "native_run_count": snapshot["run_count"], "included_run_count": len(retained),
            "run_inventory_truncated": snapshot["truncated"]}


def _read_artifact_command(args):
    from .aura_stage_worker import AuraStageWorker
    retained = AuraStageWorker.read_retained_run(args.base_dir, args.candidate_id, stage=args.stage)
    if retained is None:
        raise ValueError("no retained native artifact for the requested candidate and stage")
    if args.command == "diagnostics":
        return {"status": "READ", "diagnostics": _diagnose_retained(retained)}
    raw = canonical(retained, max_bytes=8_388_608)
    if args.output_file:
        _write_exact(args.output_file, raw)
        return {"status": "EXPORTED", "run_id": retained["run"]["run_id"],
                "artifact_sha256": hashlib.sha256(raw.encode()).hexdigest(),
                "output_file": str(args.output_file.resolve())}
    return {"status": "READ", "artifact": retained}


def _report_command(args):
    from .aura_projection import build_projection, render_html
    graph = _read_json(args.graph, maximum=4_194_304) if args.graph else None
    projection = build_projection(args.base_dir, graph=graph)
    raw = render_html(projection) if args.format == "html" else canonical(projection, max_bytes=8_388_608)
    if args.output_file:
        _write_exact(args.output_file, raw)
        return {"status": "EXPORTED", "format": args.format, "output_file": str(args.output_file.resolve()),
                "artifact_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest()}
    if args.format == "html":
        raise ValueError("HTML export requires --output-file")
    return {"status": "READ", "projection": projection}


def build_parser():
    parser = argparse.ArgumentParser(description="Explicit native AURA research diagnostics")
    commands = parser.add_subparsers(dest="command", required=True)
    register = commands.add_parser("register", help="register a candidate in the native foundry and evaluator")
    register.add_argument("--base-dir", type=Path, required=True)
    register.add_argument("candidate_file", type=Path)
    validate = commands.add_parser("validate-contracts", help="run the existing bounded CONTRACT_VALIDATION worker")
    validate.add_argument("--base-dir", type=Path, required=True)
    validate.add_argument("--checkout-root", type=Path, default=_ROOT)
    validate.add_argument("--max-candidates", type=int, default=4)
    run = commands.add_parser("run", help="evaluate one registered candidate using an operator-owned dataset registry")
    run.add_argument("--base-dir", type=Path, required=True)
    run.add_argument("--data-root", type=Path, required=True)
    run.add_argument("--registry", type=Path, required=True)
    run.add_argument("--candidate-id", required=True)
    run.add_argument("--worker-timeout", type=float, default=5.0)
    demo = commands.add_parser("demo", help="execute positive and null controls in an isolated research directory")
    demo.add_argument("--base-dir", type=Path, required=True)
    demo.add_argument("--checkout-root", type=Path, default=_ROOT)
    demo.add_argument("--data-root", type=Path, help="directory with the checked-in synthetic fixture and registry")
    status = commands.add_parser("status", help="read existing evaluator evidence")
    status.add_argument("--base-dir", type=Path, required=True)
    for name in ("prepare-campaign", "campaign"):
        campaign = commands.add_parser(name, help="freeze or execute the five-control native research family")
        campaign.add_argument("--base-dir", type=Path, required=True)
        campaign.add_argument("--checkout-root", type=Path, default=_ROOT)
    for name in ("export-fixture", "inspect-source"):
        source = commands.add_parser(name, help="parse bound source bytes under the declared admission contract")
        source.add_argument("--plan", type=Path, required=True)
        source.add_argument("--snapshots-root", type=Path, required=True)
        source.add_argument("--cache-root", type=Path, required=True)
        if name == "export-fixture":
            source.add_argument("--admission", type=Path, required=True)
            source.add_argument("--output-dir", type=Path, required=True)
        else:
            source.add_argument("--cache-restore", type=Path, required=True)
    for name in ("run-stage", "queue-run"):
        stage = commands.add_parser(name, help="explicitly run bounded native research work")
        stage.add_argument("--base-dir", type=Path, required=True)
        stage.add_argument("--data-root", type=Path)
        stage.add_argument("--registry", type=Path, help="independent enrollment; optional for retained retries")
        stage.add_argument("--worker-timeout", type=float, default=20.0)
        if name == "run-stage":
            stage.add_argument("--candidate-id", required=True)
            stage.add_argument("--stage", choices=("LOW_FIDELITY_REPLAY", "ABLATION", "WALK_FORWARD"), required=True)
        else:
            stage.add_argument("--job-id", required=True)
            stage.add_argument("--worker-id", required=True)
            stage.add_argument("--max-trials", type=int)
    create = commands.add_parser("queue-create", help="preregister the complete finite candidate family")
    create.add_argument("--base-dir", type=Path, required=True)
    create.add_argument("--protocol", type=Path, required=True)
    create.add_argument("--candidate-id", action="append", required=True)
    create.add_argument("--stop-after-stage", choices=("LOW_FIDELITY_REPLAY", "ABLATION", "WALK_FORWARD"), default="WALK_FORWARD")
    create.add_argument("--max-trials", type=int, default=4)
    create.add_argument("--stage-wall-seconds", type=float, default=20.0)
    create.add_argument("--max-concurrent-trials", type=int, default=4)
    cancel = commands.add_parser("queue-cancel", help="record explicit cancellation of queued work")
    cancel.add_argument("--base-dir", type=Path, required=True)
    cancel.add_argument("--job-id", required=True)
    cancel.add_argument("--reason", required=True)
    for name in ("queue-status", "trials"):
        read = commands.add_parser(name, help="read verified retained accounting without initializing state")
        read.add_argument("--base-dir", type=Path, required=True)
    for name in ("artifact", "diagnostics"):
        artifact = commands.add_parser(name, help="consume an exact retained stage artifact without re-execution")
        artifact.add_argument("--base-dir", type=Path, required=True)
        artifact.add_argument("--candidate-id", required=True)
        artifact.add_argument("--stage", choices=("LOW_FIDELITY_REPLAY", "ABLATION", "WALK_FORWARD"), required=True)
        if name == "artifact":
            artifact.add_argument("--output-file", type=Path)
    graph = commands.add_parser("graph", help="bind source capabilities and actual native evidence")
    graph.add_argument("--base-dir", type=Path, required=True)
    graph.add_argument("--checkout-root", type=Path, default=_ROOT)
    graph.add_argument("--output-file", type=Path)
    report = commands.add_parser("report", help="export the read-only operator projection")
    report.add_argument("--base-dir", type=Path, required=True)
    report.add_argument("--graph", type=Path)
    report.add_argument("--format", choices=("json", "html"), default="json")
    report.add_argument("--output-file", type=Path)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "register":
            result = {"status": "REGISTERED", **_register(args.base_dir, _read_json(args.candidate_file))}
        elif args.command == "validate-contracts":
            evaluator = EvaluatorCascade(args.base_dir)
            runner = NativeContractValidator(args.base_dir, evaluator=evaluator,
                                              checkout_root=args.checkout_root,
                                              max_candidates=args.max_candidates, enabled=False)
            result = {"status": "CONTRACT_CHECKED", **runner.run_once()}
        elif args.command == "run":
            registry = _read_json(args.registry)
            result = _worker(args.base_dir, args.data_root, registry, args.worker_timeout).run_candidate(args.candidate_id)
            result["status"] = "RECORDED" if result.get("run", {}).get("submission_state") == "SUBMITTED" else "BLOCKED"
        elif args.command == "demo":
            result = _demonstrate(args)
        elif args.command == "prepare-campaign":
            result = {"status": "PREPARED", "campaign": prepare_campaign(args.base_dir, checkout_root=args.checkout_root)}
        elif args.command == "campaign":
            result = run_campaign(args.base_dir, checkout_root=args.checkout_root)
        elif args.command in {"export-fixture", "inspect-source"}:
            result = _source_command(args)
        elif args.command == "run-stage":
            runner = _stage_worker(args, EvaluatorCascade(args.base_dir))
            result = runner.run_candidate(args.candidate_id, stage=args.stage)
            result["status"] = "RECORDED" if result["run"]["submission_state"] == "SUBMITTED" else "BLOCKED"
        elif args.command.startswith("queue-"):
            result = _queue_command(args)
        elif args.command == "trials":
            from .aura_trial_ledger import AuraTrialLedger
            result = {"status": "READ", "trials": AuraTrialLedger.read_snapshot(args.base_dir)}
        elif args.command in {"artifact", "diagnostics"}:
            result = _read_artifact_command(args)
        elif args.command == "graph":
            result = _graph_command(args)
        elif args.command == "report":
            result = _report_command(args)
        else:
            result = {"status": "READ", "evaluator": _ReadOnlyEvaluator(args.base_dir).snapshot(), **_AUTHORITY}
        result = {"schema_version": _SCHEMA, **result, **_AUTHORITY}
        code = 2 if result["status"] == "BLOCKED" else 0
        output = json.dumps(result, sort_keys=True, allow_nan=False)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RuntimeError,
            RecursionError, sqlite3.DatabaseError, subprocess.TimeoutExpired) as exc:
        result = {"schema_version": _SCHEMA, "status": "ERROR",
                  "error_type": type(exc).__name__, "error": str(exc)[:1000], **_AUTHORITY}
        code = 2
        output = json.dumps(result, sort_keys=True, allow_nan=False)
    print(output)
    return code


if __name__ == "__main__":
    sys.exit(main())
