"""Bounded paired replay: immutable inputs, real native evidence and refusals."""
from copy import deepcopy
from dataclasses import asdict
import hashlib
import json

import pytest

from icarus_engine.ascendancy import aura_replay_worker as worker
from icarus_engine.ascendancy.aura_worker import canonical, digest
from tests_engine.test_ascendancy_evaluator import _candidate
from tests_engine.test_aura_backtest import source


BASE = 1735689600


def replay_payload(*, declining=False, candidate_weights=None, mutation=None):
    """New immutable candidate; this helper never invents evaluator receipts."""
    symbols = ["FIX00", "FIX01", "FIX02", "FIX03"]
    mechanism = {"type": "aura_cross_sectional_signal_v1", "operator": "weighted_sum",
                 "inputs": ["signal", "noise"], "weights": candidate_weights or {"signal": 1.0, "noise": 0.0},
                 "outputs": ["score"]}
    baseline = deepcopy(mechanism)
    baseline["weights"] = {"signal": -1.0, "noise": 0.0}
    rows = []
    for clock in range(BASE + 60, BASE + 241, 60):
        for index, symbol in enumerate(symbols):
            rows.append({"sample_id": f"{symbol}-{clock}", "instrument": symbol,
                         "observed_at": clock, "available_at": clock, "local_received_at": clock,
                         "decision_at": clock, "label_end_at": clock + 30,
                         "label_available_at": clock + 31, "label_received_at": clock + 32,
                         "features": {"signal": index + 1, "noise": 0}, "label": (index + 1) / 100})
    dataset = {"schema_version": "icarus-aura-signal-dataset-v1", "dataset_id": "replay-signals-v1",
               "data_kind": "synthetic_fixture", "partition": "development",
               "evaluation_as_of": BASE + 400, "rows": rows}
    protocol = {"baseline_mechanism": baseline, "universe": symbols, "chart_minutes": 1,
                "source_minutes": 1, "calendar": "crypto", "warmup_start": BASE,
                "window_start": BASE, "window_end": BASE + 360, "decision_start_at": BASE + 60,
                "flatten_decision_at": BASE + 300, "score_to_position": {"deadband": 0.0, "quantity": 1},
                "costs": {"commission_per_contract_per_fill": 1.0, "slippage_ticks": 1},
                "capital_per_instrument": 100000.0, "minimum_candidate_completed_trades": 4,
                "minimum_baseline_completed_trades": 4, "minimum_net_return_delta": .0001,
                "maximum_drawdown_fraction": .5}
    instruments = []
    for index, symbol in enumerate(symbols):
        src = source().runners["TEST"]
        spec = asdict(src.spec)
        spec.update(symbol=symbol, ticker=symbol + "-USD", capital=100000.0)
        cfg = asdict(src.cfg)
        del cfg["spec"], cfg["inputs"]
        bars = []
        for minute in range(6):
            price = 200 + index * 10 + (-1 if declining else 1) * minute * 10
            opened = BASE + minute * 60
            bars.append({"open_at": opened, "source_minutes": 1, "o": price, "h": price + 1,
                         "l": price - 1, "c": price, "v": 10, "completed_at": opened + 60,
                         "available_at": opened + 60, "local_received_at": opened + 60})
        instruments.append({"symbol": symbol, "asset_spec": spec, "runner_config": cfg,
                            "inputs": src.inputs.to_dict(), "tick": .5, "multiplier": 2.0,
                            "fixed_pts_scale": 1.0, "scale_known_at": None, "deep": {}, "bars": bars})
    source_identity = {"source_id": "literal-synthetic-prices", "source_version": "1",
                       "adapter_id": "synthetic-bars-v1", "transform_id": "literal-ohlcv-v1",
                       "raw_manifest_sha256": digest({"fixture": "declared synthetic only"}),
                       "cache_sha256": "0" * 64, "interval_convention": "[start,end)",
                       "receiver_contract": "completed<=available<=received",
                       "admission_reference": "operator-synthetic-enrollment",
                       "admission_scope": "synthetic_fixture_only"}
    features = deepcopy(source_identity)
    features.update(source_id="separate-synthetic-features", transform_id="literal-feature-rows-v1")
    provenance = {"schema_version": "icarus-aura-replay-source-provenance-v1",
                  "price_source": source_identity, "feature_source": features,
                  "feature_bindings": [{"sample_id": row["sample_id"],
                                        "interval_start_at": row["observed_at"] - 60,
                                        "interval_end_at": row["observed_at"],
                                        "available_at": row["available_at"],
                                        "local_received_at": row["local_received_at"],
                                        "features_sha256": digest(row["features"])} for row in rows]}
    bundle = {"schema_version": "icarus-aura-replay-bundle-v1", "bundle_id": "replay-prices-v1",
              "data_kind": "synthetic_fixture", "partition": "development", "evaluation_as_of": BASE + 400,
              "signal_dataset_id": dataset["dataset_id"], "signal_dataset_sha256": "0" * 64,
              "source_provenance": provenance, "protocol": protocol, "instruments": instruments}
    if mutation:
        mutation(dataset, bundle)
    raw_signal = canonical(dataset)
    signal_sha = hashlib.sha256(raw_signal.encode()).hexdigest()
    bundle["signal_dataset_sha256"] = signal_sha
    bundle["source_provenance"]["feature_source"]["cache_sha256"] = signal_sha
    bundle["source_provenance"]["price_source"]["cache_sha256"] = digest(
        [{"symbol": instrument["symbol"], "bars": instrument["bars"]} for instrument in instruments])
    raw_bundle = canonical(bundle)
    request = {"schema_version": "icarus-aura-replay-request-v1", "signal_dataset_id": dataset["dataset_id"],
               "signal_dataset_sha256": signal_sha, "replay_bundle_id": bundle["bundle_id"],
               "replay_bundle_sha256": hashlib.sha256(raw_bundle.encode()).hexdigest(),
               "protocol_sha256": digest(protocol)}
    smoke = {"schema_version": "icarus-aura-smoke-request-v1", "dataset_id": dataset["dataset_id"],
             "dataset_sha256": signal_sha, "seed": 17, "permutations": 99,
             "minimum_effect": .1, "embargo_seconds": 0}
    candidate = _candidate(mechanism=mechanism, metadata={"aura_smoke_nulls": smoke, worker.REQUEST_KEY: request})
    registrations = {}
    for role, dataset_id, sha in (("signal_dataset", dataset["dataset_id"], signal_sha),
                                 ("replay_bundle", bundle["bundle_id"], request["replay_bundle_sha256"])):
        registrations[role] = {"dataset_id": dataset_id,
                               "registration": {"relative_path": dataset_id + ".json", "sha256": sha,
                                                "partition": "development", "data_kind": "synthetic_fixture",
                                                "evaluation_as_of": BASE + 400}}
    manifest = {"schema_version": "icarus-aura-stage-manifest-v1", "stage": worker.STAGE,
                "candidate_id": candidate["candidate_id"], "source_repo": candidate["source_repo"],
                "source_commit": candidate["source_commit"],
                "evaluation_contract_hash": candidate["evaluation_contract"]["contract_hash"],
                "mechanism_sha256": digest(candidate["mechanism"]), "request": request,
                "parameters_sha256": digest(request), "registrations": registrations,
                "registration_sha256": digest(registrations), "protocol_sha256": request["protocol_sha256"],
                "implementation_sha256": "a" * 64, "bounds": deepcopy(worker.DEFAULT_BOUNDS)}
    manifest["run_id"] = digest(manifest)
    return {"candidate": candidate, "manifest": manifest,
            "artifact_json": {"signal_dataset": raw_signal, "replay_bundle": raw_bundle},
            "artifact_provenance_json": {"signal_dataset": None, "replay_bundle": None},
            "evaluation_clock": BASE + 500}


def test_positive_and_baseline_are_actual_native_runs_with_exact_cash_accounting(monkeypatch):
    calls = []
    actual = worker.run_backtest
    def counted(*args, **kwargs):
        calls.append((args[1], kwargs["replay_policy"]["role"]))
        return actual(*args, **kwargs)
    monkeypatch.setattr(worker, "run_backtest", counted)
    payload = replay_payload()
    report = worker.evaluate_payload(payload)
    assert report["state"] == "completed", report.get("error")
    assert report["outcome"] == "PASS"
    assert report["metrics"]["candidate_net_profit"] == 4 * ((249.5 - 210.5) * 2 - 2)
    assert report["metrics"]["baseline_net_profit"] == 4 * ((209.5 - 250.5) * 2 - 2)
    assert report["metrics"]["net_return_delta"] == pytest.approx(.0016)
    assert report["metrics"]["market_performance_evaluated"] is False
    assert report["claim_scope"] == "synthetic native integration only"
    assert report["native_replays_started"] == report["native_replays_completed"] == len(calls) == 8
    assert report["native_replays_by_role"] == {role: {"started": 4, "completed": 4} for role in ("candidate", "baseline")}
    assert {role for _, role in calls} == {"candidate", "baseline"}
    assert all(item["native_replay"]["fills"] for item in report["diagnostics"]["native_results"])
    worker.validate_report(report, payload["manifest"])
    assert len(canonical(report).encode()) < 2_097_152
    assert report["execution_authorized"] is report["production_decision_authorized"] is False


def test_measured_negative_halts_only_when_host_submits_and_null_is_inconclusive():
    losing = worker.evaluate_payload(replay_payload(declining=True))
    assert losing["outcome"] == "FAIL"
    assert losing["assessment_state"] == "measured"
    null = worker.evaluate_payload(replay_payload(candidate_weights={"signal": 0.0, "noise": 1.0}))
    assert null["outcome"] == "INCONCLUSIVE"
    assert null["metrics"]["candidate_completed_trades"] == 0
    assert null["metrics"]["baseline_completed_trades"] == 4


@pytest.mark.parametrize("mutation,match", [
    (lambda d, b: b["instruments"][0]["bars"].pop(2), "complete.*grid"),
    (lambda d, b: b["instruments"][0]["bars"].pop(), "complete.*grid"),
    (lambda d, b: b["instruments"][0]["bars"].insert(2, b["instruments"][0]["bars"][1]), "complete.*grid"),
    (lambda d, b: b["instruments"][0]["bars"][0].update(source_minutes=20), "one.minute|source_minutes"),
    (lambda d, b: b["instruments"][0]["bars"][0].update(h=1), "OHLC"),
    (lambda d, b: d["rows"][0].update(local_received_at=d["rows"][0]["decision_at"] + 1), "feature timestamps"),
    (lambda d, b: d["rows"][0].update(observed_at=d["rows"][0]["observed_at"] - 1), "interval.*complet|interval.*end"),
    (lambda d, b: b["instruments"][0]["bars"][0].update(local_received_at=BASE + 900), "clock|cutoff"),
])
def test_all_instruments_and_clocks_admitted_before_either_role_runs(mutation, match, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("bad input must never invoke native replay")
    monkeypatch.setattr(worker, "run_backtest", forbidden)
    report = worker.evaluate_payload(replay_payload(mutation=mutation))
    assert report["state"] == "blocked", report
    assert report["outcome"] is None
    assert report["native_replays_started"] == report["native_replays_completed"] == 0
    import re
    assert re.search(match, report["error"]["message"])


def test_frozen_bytes_and_deterministic_report():
    payload = replay_payload()
    before = deepcopy(payload)
    one = worker.evaluate_payload(payload)
    assert payload == before
    assert worker.evaluate_payload(payload) == one
    payload["artifact_json"]["replay_bundle"] += " "
    bad = worker.evaluate_payload(payload)
    assert bad["state"] == "blocked"
    assert "hash" in bad["error"]["message"]


@pytest.mark.parametrize("target", ["fill", "score", "consumption", "baseline", "metrics", "empty"])
def test_report_validator_rejects_corrupt_trace_even_with_rehashed_array(target):
    payload = replay_payload()
    report = worker.evaluate_payload(payload)
    trace = report["diagnostics"]["native_results"][0]["native_replay"]
    if target == "fill":
        trace["fills"][0]["price"] += 10
    elif target == "score":
        trace["decisions"][0]["score"] += 1
    elif target == "consumption":
        trace["consumed_bars"].pop()
    elif target == "baseline":
        trace["policy"]["mechanism"]["weights"]["signal"] *= -1
        trace["policy_sha256"] = digest(trace["policy"])
    elif target == "metrics":
        report["metrics"]["net_return_delta"] += 1
    else:
        trace["fills"] = []
    for name in trace["hashes"]:
        trace["hashes"][name] = digest(trace[name])
        trace["counts"][name] = len(trace[name])
    with pytest.raises(ValueError):
        worker.validate_report(report, payload["manifest"])


def test_bound_report_refused_before_native_work(monkeypatch):
    payload = replay_payload()
    payload["manifest"]["bounds"]["max_report_bytes"] = 4000
    payload["manifest"]["run_id"] = digest({k: v for k, v in payload["manifest"].items() if k != "run_id"})
    monkeypatch.setattr(worker, "run_backtest", lambda *a, **k: pytest.fail("must preflight before replay"))
    report = worker.evaluate_payload(payload)
    assert report["state"] == "blocked"
    assert report["native_replays_started"] == 0
    assert "report" in report["error"]["message"]


def test_native_failure_keeps_known_counts_and_completed_baseline(monkeypatch):
    actual = worker.run_backtest
    count = 0
    def fail_second(*args, **kwargs):
        nonlocal count
        count += 1
        if count == 2:
            raise RuntimeError("native failure test")
        return actual(*args, **kwargs)
    monkeypatch.setattr(worker, "run_backtest", fail_second)
    payload = replay_payload()
    report = worker.evaluate_payload(payload)
    assert report["state"] == "failed"
    assert report["outcome"] == "INCONCLUSIVE"
    assert report["assessment_state"] == "invalid"
    assert report["native_replays_started"] == 2 and report["native_replays_completed"] == 1
    assert report["native_replays_by_role"] == {"baseline": {"started": 1, "completed": 1},
                                                "candidate": {"started": 1, "completed": 0}}
    assert len(report["diagnostics"]["native_results"]) == 1
    worker.validate_report(report, payload["manifest"])


def test_report_reconciles_reversals_deadband_closes_and_fractional_native_prices():
    def change(dataset, bundle):
        for row in dataset["rows"]:
            group = (row["decision_at"] - BASE) // 60 - 1
            row["features"]["signal"] *= [1, -1, 0, 1][group]
        for binding, row in zip(bundle["source_provenance"]["feature_bindings"], dataset["rows"]):
            binding["features_sha256"] = digest(row["features"])
        bundle["protocol"]["score_to_position"]["quantity"] = 3
        for instrument in bundle["instruments"]:
            for bar in instrument["bars"]:
                for key in ("o", "h", "l", "c"):
                    bar[key] = bar[key] * .017 + .003
    payload = replay_payload(mutation=change)
    report = worker.evaluate_payload(payload)
    assert report["state"] == "completed", report.get("error")
    assert report["metrics"]["candidate_completed_trades"] == 12
    assert report["metrics"]["baseline_completed_trades"] == 12
    worker.validate_report(report, payload["manifest"])
