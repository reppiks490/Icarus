"""Bounded data-only AURA replay producer; evaluator and filesystem state stay with the host.

The host verifies the implementation hash and native prior-stage receipts, reads
registered bytes securely, applies process limits, retains the report and submits
one evaluator unit per preregistered stage attempt. This module independently
binds those frozen inputs and counts every actual per-symbol native invocation.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict
import hashlib
import math
import re
import threading
from types import SimpleNamespace
from typing import Any, Mapping

from ..assets import AssetSpec
from ..backtest import (_consumed_source_record, _normalize_replay_policy,
                        _validate_policy_source, run_backtest)
from ..metrics import Piece, tv_summary
from ..pine.timeframe import Bar
from ..runtime import RunnerConfig, validate_values
from ..strategy.inputs import Inputs
from .aura_temporal import validate_observation_rows
from .aura_worker import (AUTHORITY, _identifier, _integer, _number, _sha256,
                          canonical, digest, normalize_mechanism,
                          normalize_registration as _legacy_registration,
                          normalize_request as _smoke_request, strict_json)
from .foundry import normalize_candidate

STAGE = "LOW_FIDELITY_REPLAY"
REQUEST_KEY = "aura_low_fidelity_replay"
SCHEMA_VERSION = "icarus-aura-replay-run-v1"
MAX_ARTIFACT_BYTES = 2_097_152
# Both complete native traces plus the exact four-group v2 source sidecar.
# The manifest binds this ceiling; input artifact limits remain independent.
MAX_REPORT_BYTES = 2_621_440
DEFAULT_BOUNDS = {"max_instruments": 8, "max_source_bars": 4096, "max_signal_rows": 512,
                  "max_artifact_bytes": MAX_ARTIFACT_BYTES, "max_report_bytes": MAX_REPORT_BYTES,
                  "max_wall_seconds": 30}
_ROLES = ("signal_dataset", "replay_bundle")
_NATIVE_ROLES = ("baseline", "candidate")
_TRACE_ARRAYS = ("decisions", "intents", "fills", "consumed_bars", "closed_trades", "equity_path")
_MAX_CLOCK = 253_402_300_799


def _exact(value, keys, name, optional=()):
    if type(value) is not dict or not set(keys) <= set(value) or set(value) - set(keys) - set(optional):
        raise ValueError(f"{name} requires exactly the supported fields")
    return value


def _same(actual, expected, message):
    # JSON distinguishes 1/1.0, true/1 and missing/null when checking retained evidence.
    if canonical(actual) != canonical(expected):
        raise ValueError(message)


def _text(value, name, bound=240):
    if type(value) is not str or not 1 <= len(value) <= bound or not value.isprintable() or value != value.strip():
        raise ValueError(f"{name} must be bounded printable text")
    return value


def normalize_request(value) -> dict:
    fields = {"schema_version", "signal_dataset_id", "signal_dataset_sha256", "replay_bundle_id",
              "replay_bundle_sha256", "protocol_sha256"}
    _exact(value, fields, REQUEST_KEY)
    if value["schema_version"] != "icarus-aura-replay-request-v1":
        raise ValueError("unsupported AURA replay request schema")
    return {"schema_version": value["schema_version"],
            **{k: _identifier(value[k], k) for k in ("signal_dataset_id", "replay_bundle_id")},
            **{k: _sha256(value[k]) for k in ("signal_dataset_sha256", "replay_bundle_sha256", "protocol_sha256")}}


def required_artifacts(candidate, request) -> dict[str, dict]:
    request = normalize_request(request)
    _same(request, normalize_request(candidate["metadata"].get(REQUEST_KEY)), "replay request differs from immutable candidate")
    smoke = _smoke_request(candidate["metadata"].get("aura_smoke_nulls"))
    if (request["signal_dataset_id"] != smoke["dataset_id"]
            or request["signal_dataset_sha256"] != smoke["dataset_sha256"]):
        raise ValueError("replay signal identity must equal the preregistered native smoke identity")
    return {role: {"dataset_id": request[f"{role}_id"], "sha256": request[f"{role}_sha256"]} for role in _ROLES}


def _registration(value):
    try:
        from .aura_source_contracts import normalize_registration
    except ModuleNotFoundError as error:
        if error.name != "icarus_engine.ascendancy.aura_source_contracts":
            raise
        return _legacy_registration(value)
    return normalize_registration(value)


def _bound_provenance(registration, raw, *, dataset_id, dataset, timing_witness):
    try:
        from .aura_source_contracts import validate_bound_provenance
    except ModuleNotFoundError as error:
        if error.name != "icarus_engine.ascendancy.aura_source_contracts":
            raise
        if set(registration) != {"relative_path", "sha256", "partition", "data_kind", "evaluation_as_of"} or raw is not None:
            raise ValueError("versioned source provenance validator is unavailable") from error
        return None
    return validate_bound_provenance(registration, raw, dataset_id=dataset_id, dataset=dataset,
                                     timing_witness=timing_witness)


def _manifest(candidate, manifest):
    keys = {"schema_version", "stage", "candidate_id", "evaluation_contract_hash", "source_repo", "source_commit",
            "mechanism_sha256", "request", "parameters_sha256", "registrations", "registration_sha256",
            "protocol_sha256", "implementation_sha256", "bounds", "run_id"}
    _exact(manifest, keys, "stage manifest")
    request = normalize_request(candidate["metadata"].get(REQUEST_KEY))
    required = required_artifacts(candidate, request)
    _exact(manifest["bounds"], DEFAULT_BOUNDS, "replay bounds")
    bounds = {k: _integer(manifest["bounds"][k], k, 1, maximum) for k, maximum in DEFAULT_BOUNDS.items()}
    _exact(manifest["registrations"], _ROLES, "artifact registrations")
    registrations = {}
    for role in _ROLES:
        value = _exact(manifest["registrations"][role], {"dataset_id", "registration"}, role + " registration")
        reg = _registration(value["registration"])
        if value["dataset_id"] != required[role]["dataset_id"] or reg["sha256"] != required[role]["sha256"]:
            raise ValueError("replay artifact is not the exact operator-registered role")
        registrations[role] = {"dataset_id": value["dataset_id"], "registration": reg}
    expected = {"schema_version": "icarus-aura-stage-manifest-v1", "stage": STAGE,
                "candidate_id": candidate["candidate_id"], "evaluation_contract_hash": candidate["evaluation_contract"]["contract_hash"],
                "source_repo": candidate["source_repo"], "source_commit": candidate["source_commit"],
                "mechanism_sha256": digest(candidate["mechanism"]), "request": request,
                "parameters_sha256": digest(request), "registrations": registrations,
                "registration_sha256": digest(registrations), "protocol_sha256": request["protocol_sha256"],
                "implementation_sha256": _sha256(manifest["implementation_sha256"]), "bounds": bounds}
    expected["run_id"] = digest(expected)
    _same(manifest, expected, "worker manifest, candidate or registered input identity mismatch")
    return request, bounds, registrations


def _artifact(raw, role, registration, identity, bounds, clock):
    if type(raw) is not str or len(raw.encode("utf-8")) > bounds["max_artifact_bytes"]:
        raise ValueError(f"{role} artifact exceeds byte bound")
    if hashlib.sha256(raw.encode("utf-8")).hexdigest() != registration["sha256"]:
        raise ValueError(f"{role} artifact byte hash mismatch")
    result = strict_json(raw)
    fields = {"schema_version", "data_kind", "partition", "evaluation_as_of"}
    if role == "signal_dataset":
        fields |= {"dataset_id", "rows"}
        schema, id_key = "icarus-aura-signal-dataset-v1", "dataset_id"
    else:
        fields |= {"bundle_id", "signal_dataset_id", "signal_dataset_sha256", "source_provenance", "protocol", "instruments"}
        schema, id_key = "icarus-aura-replay-bundle-v1", "bundle_id"
    _exact(result, fields, role)
    if result["schema_version"] != schema or result[id_key] != identity:
        raise ValueError(f"{role} schema or identity mismatch")
    for key in ("data_kind", "partition", "evaluation_as_of"):
        _same(result[key], registration[key], f"{role} {key} differs from operator registration")
    if _integer(result["evaluation_as_of"], "evaluation cutoff", 0, _MAX_CLOCK) > clock:
        raise ValueError("evaluation cutoff is in the future")
    return result


def _protocol(value, bounds):
    fields = {"baseline_mechanism", "universe", "chart_minutes", "source_minutes", "calendar", "warmup_start",
              "window_start", "window_end", "decision_start_at", "flatten_decision_at", "score_to_position",
              "costs", "capital_per_instrument", "minimum_candidate_completed_trades",
              "minimum_baseline_completed_trades", "minimum_net_return_delta"}
    _exact(value, fields, "replay protocol", {"maximum_drawdown_fraction"})
    normalize_mechanism(value["baseline_mechanism"])
    universe = value["universe"]
    if (type(universe) is not list or not 1 <= len(universe) <= bounds["max_instruments"]
            or any(type(s) is not str or not re.fullmatch(r"[A-Z0-9][A-Z0-9_.-]{0,15}", s) for s in universe)
            or universe != sorted(set(universe))):
        raise ValueError("replay universe must contain unique sorted bounded symbols")
    minutes = _integer(value["chart_minutes"], "chart_minutes", 1, 60)
    if type(value["source_minutes"]) is not int or value["source_minutes"] != 1 or value["calendar"] != "crypto":
        raise ValueError("replay requires one-minute source and the 24/7 crypto calendar")
    for key in ("warmup_start", "window_start", "window_end", "decision_start_at", "flatten_decision_at"):
        if _integer(value[key], key, 0, _MAX_CLOCK) % (minutes * 60):
            raise ValueError("replay windows and decisions must be complete chart boundaries")
    if not (value["warmup_start"] <= value["window_start"] <= value["decision_start_at"]
            < value["flatten_decision_at"] <= value["window_end"] - minutes * 60):
        raise ValueError("replay windows must include warmup, ordered decisions and complete liquidation bar")
    expected_count = (value["window_end"] - value["warmup_start"]) // 60 * len(universe)
    if not 1 <= expected_count <= bounds["max_source_bars"]:
        raise ValueError("complete expected source grid exceeds total source-bar bound")
    _exact(value["score_to_position"], {"quantity", "deadband"}, "score_to_position")
    _integer(value["score_to_position"]["quantity"], "quantity", 1, 1000)
    _number(value["score_to_position"]["deadband"], "deadband", 0, 1e12)
    _exact(value["costs"], {"commission_per_contract_per_fill", "slippage_ticks"}, "costs")
    _number(value["costs"]["commission_per_contract_per_fill"], "commission", 0, 1e6)
    _integer(value["costs"]["slippage_ticks"], "slippage_ticks", 0, 1000000)
    _number(value["capital_per_instrument"], "capital", 1, 1e15)
    for key in ("minimum_candidate_completed_trades", "minimum_baseline_completed_trades"):
        _integer(value[key], key, 1, 1024)
    _number(value["minimum_net_return_delta"], "minimum_net_return_delta", 0, 1e6)
    if value.get("maximum_drawdown_fraction") is not None:
        _number(value["maximum_drawdown_fraction"], "maximum_drawdown_fraction", 0, 1e6)
    return deepcopy(value)


def _source_provenance(bundle, signal, request):
    provenance = _exact(bundle["source_provenance"], {"schema_version", "price_source", "feature_source", "feature_bindings"},
                        "source provenance")
    if provenance["schema_version"] != "icarus-aura-replay-source-provenance-v1":
        raise ValueError("unsupported replay source provenance")
    fields = {"source_id", "source_version", "adapter_id", "transform_id", "raw_manifest_sha256", "cache_sha256",
              "interval_convention", "receiver_contract", "admission_reference", "admission_scope"}
    for role, kind in (("price_source", bundle["data_kind"]), ("feature_source", signal["data_kind"])):
        item = _exact(provenance[role], fields, role)
        for key in ("source_id", "source_version", "adapter_id", "transform_id", "admission_reference"):
            _text(item[key], role + "." + key)
        _sha256(item["raw_manifest_sha256"])
        _sha256(item["cache_sha256"])
        scope = "synthetic_fixture_only" if kind == "synthetic_fixture" else "operator_enrolled_development"
        if (item["interval_convention"] != "[start,end)" or item["receiver_contract"] != "completed<=available<=received"
                or item["admission_scope"] != scope):
            raise ValueError("replay source interval, receiver or admission scope mismatch")
    if provenance["price_source"]["cache_sha256"] != digest(
            [{"symbol": item["symbol"], "bars": item["bars"]} for item in bundle["instruments"]]):
        raise ValueError("price source cache identity mismatch")
    if provenance["feature_source"]["cache_sha256"] != request["signal_dataset_sha256"]:
        raise ValueError("feature source cache identity mismatch")
    bindings = provenance["feature_bindings"]
    if type(bindings) is not list or len(bindings) != len(signal["rows"]):
        raise ValueError("every feature row requires exactly one source-transform interval binding")
    by_id = {row["sample_id"]: row for row in signal["rows"]}
    seen = set()
    for binding in bindings:
        _exact(binding, {"sample_id", "interval_start_at", "interval_end_at", "available_at", "local_received_at", "features_sha256"},
               "feature interval binding")
        sample = binding["sample_id"]
        if type(sample) is not str or sample not in by_id or sample in seen:
            raise ValueError("feature interval identity is missing or duplicated")
        seen.add(sample)
        row = by_id[sample]
        start = _integer(binding["interval_start_at"], "feature interval start", 0, _MAX_CLOCK)
        end = _integer(binding["interval_end_at"], "feature interval end", 0, _MAX_CLOCK)
        if not start < end or end != row["observed_at"]:
            raise ValueError("feature observed_at must equal its source interval completion end")
        if (any(type(binding[key]) is not int for key in ("available_at", "local_received_at"))
                or binding["available_at"] != row["available_at"] or binding["local_received_at"] != row["local_received_at"]):
            raise ValueError("feature source receiver clocks differ from signal row")
        if binding["features_sha256"] != digest(row["features"]):
            raise ValueError("feature source transform values are not bound to the signal row")
    return {"schema_version": "icarus-aura-replay-source-witness-v1", "provenance_sha256": digest(provenance),
            "feature_interval_bindings": len(bindings), "price_source_id": provenance["price_source"]["source_id"],
            "feature_source_id": provenance["feature_source"]["source_id"],
            "independent_source_authenticity_verified": False,
            "feature_transform_reconstructed_by_replay": False, "declared_interval_clock_checks_passed": True}


def _frozen_port(instrument, protocol):
    keys = {"symbol", "asset_spec", "runner_config", "inputs", "tick", "multiplier", "fixed_pts_scale", "scale_known_at", "deep", "bars"}
    _exact(instrument, keys, "replay instrument")
    _exact(instrument["asset_spec"], AssetSpec.__dataclass_fields__, "frozen AssetSpec")
    _exact(instrument["inputs"], Inputs.__dataclass_fields__, "frozen Inputs")
    cfg_keys = set(RunnerConfig.__dataclass_fields__) - {"spec", "inputs"}
    config = _exact(instrument["runner_config"], cfg_keys, "frozen RunnerConfig")
    if (config["base_dir"] is not None or config["base_spec"] is not None or config["preset"] is not None
            or config["shadow_real_fills"] is not False or config["pts_ref_price"] != 0
            or config["fixed_pts_scale"] != 1 or instrument["fixed_pts_scale"] != 1 or instrument["deep"] != {}):
        raise ValueError("replay requires literal frozen configuration, empty deep history and no file-backed presets")
    if (any(type(value) not in (int, float) for value in (config["pts_ref_price"], config["fixed_pts_scale"], instrument["fixed_pts_scale"]))
            or type(config["mintick"]) not in (int, float)):
        raise ValueError("replay requires numeric literal scale and tick values")
    _integer(config["warmup_bars"], "warmup_bars", 0, 10000)
    _text(config["profile"], "profile", 64)
    if type(config["sources"]) is not list or not 1 <= len(config["sources"]) <= 16:
        raise ValueError("frozen configuration requires bounded source identities")
    for item in config["sources"]:
        _text(item, "configuration source")
    if instrument["scale_known_at"] is not None:
        _integer(instrument["scale_known_at"], "scale_known_at", 0, protocol["window_start"])
    if config["scale_known_at"] != instrument["scale_known_at"]:
        raise ValueError("frozen scale clock differs from configuration")
    tick = _number(instrument["tick"], "tick", 1e-12, 1e9)
    multiplier = _number(instrument["multiplier"], "multiplier", 1e-12, 1e9)
    spec = AssetSpec(**deepcopy(instrument["asset_spec"]))
    _same(asdict(spec), instrument["asset_spec"], "frozen asset identity is not canonical")
    if (spec.symbol != instrument["symbol"] or spec.chart_tf != str(protocol["chart_minutes"])
            or spec.capital != protocol["capital_per_instrument"] or spec.calendar != protocol["calendar"]
            or spec.commission != protocol["costs"]["commission_per_contract_per_fill"]
            or spec.slippage_ticks != protocol["costs"]["slippage_ticks"]
            or spec.multiplier != multiplier or spec.mintick != tick or config["mintick"] != tick
            or spec.preset is not None or spec.kind != "crypto" or spec.anchor_et is not None):
        raise ValueError("frozen instrument economics, calendar or chart differ from preregistered protocol")
    validate_values(instrument["inputs"])
    inp = Inputs(**deepcopy(instrument["inputs"]))
    cfg = RunnerConfig(spec=spec, inputs=inp, **deepcopy(config))
    raw = instrument["bars"]
    if type(raw) is not list or not 1 <= len(raw) <= 4096:
        raise ValueError("replay source bars must be a bounded complete source grid")
    bars = []
    for item in raw:
        _exact(item, {"open_at", "source_minutes", "o", "h", "l", "c", "v", "completed_at", "available_at", "local_received_at"},
               "price source bar")
        opened = _integer(item["open_at"], "price bar open", 0, _MAX_CLOCK)
        if type(item["source_minutes"]) is not int or item["source_minutes"] != 1:
            raise ValueError("replay requires genuinely one-minute source_minutes")
        clocks = [item[k] for k in ("completed_at", "available_at", "local_received_at")]
        if (any(type(t) is not int or not 0 <= t <= _MAX_CLOCK for t in clocks)
                or clocks[0] != opened + 60 or clocks != sorted(clocks)):
            raise ValueError("price source clocks must mean interval completion, availability and local receipt")
        bars.append((Bar(opened, *(item[key] for key in ("o", "h", "l", "c", "v"))), 1))
    frozen = SimpleNamespace(spec=spec, cfg=cfg, inputs_base=inp, inputs=inp, mintick=tick,
                             pts_scale=1.0, T_w=protocol["warmup_start"], chains=(), deep={},
                             subbars=tuple(bars), lock=threading.RLock())
    return SimpleNamespace(runners={spec.symbol: frozen}, base_dir="", profile=cfg.profile, feeds={},
                           preset_for=lambda _: None, _replay_frozen=True)


def _policy(role, mechanism, rows, protocol):
    fields = {"sample_id", "instrument", "observed_at", "available_at", "local_received_at", "decision_at", "features"}
    return {"schema_version": "icarus-native-weighted-sum-policy-v1", "role": role, "mechanism": mechanism,
            "decision_rows": [{key: deepcopy(value) for key, value in row.items() if key in fields} for row in rows],
            "score_to_position": deepcopy(protocol["score_to_position"]),
            "decision_start_at": protocol["decision_start_at"], "flatten_decision_at": protocol["flatten_decision_at"]}


def _admit(payload):
    _exact(payload, {"candidate", "manifest", "artifact_json", "evaluation_clock"}, "replay payload", {"artifact_provenance_json"})
    candidate = normalize_candidate(payload["candidate"])
    _same(candidate, payload["candidate"], "candidate identity mismatch")
    request, bounds, registrations = _manifest(candidate, payload["manifest"])
    clock = _integer(payload["evaluation_clock"], "evaluation_clock", 0, _MAX_CLOCK)
    _exact(payload["artifact_json"], _ROLES, "artifact JSON roles")
    artifacts = {role: _artifact(payload["artifact_json"][role], role, registrations[role]["registration"],
                                 registrations[role]["dataset_id"], bounds, clock) for role in _ROLES}
    signal, bundle = artifacts["signal_dataset"], artifacts["replay_bundle"]
    if (bundle["signal_dataset_id"] != request["signal_dataset_id"]
            or bundle["signal_dataset_sha256"] != request["signal_dataset_sha256"]
            or digest(bundle["protocol"]) != request["protocol_sha256"]):
        raise ValueError("replay bundle substituted the bound signal or protocol")
    if type(signal["rows"]) is not list or not 1 <= len(signal["rows"]) <= bounds["max_signal_rows"]:
        raise ValueError("replay signal rows exceed bound")
    smoke = _smoke_request(candidate["metadata"]["aura_smoke_nulls"])
    witness = validate_observation_rows(signal["rows"], evaluation_as_of=signal["evaluation_as_of"],
                                        embargo_seconds=smoke["embargo_seconds"])
    provenance_raw = payload.get("artifact_provenance_json", {role: None for role in _ROLES})
    _exact(provenance_raw, _ROLES, "artifact provenance roles")
    qualified = {}
    for role in _ROLES:
        raw = provenance_raw[role]
        if raw is not None and (type(raw) is not str or len(raw.encode()) > 65536):
            raise ValueError("bound source provenance exceeds byte bound")
        qualified[role] = _bound_provenance(registrations[role]["registration"], raw,
                                            dataset_id=registrations[role]["dataset_id"], dataset=artifacts[role],
                                            timing_witness=witness if role == "signal_dataset" else None)
    protocol = _protocol(bundle["protocol"], bounds)
    if {row["instrument"] for row in signal["rows"]} != set(protocol["universe"]):
        raise ValueError("signal universe differs from frozen replay universe")
    instruments = bundle["instruments"]
    if (type(instruments) is not list or len(instruments) != len(protocol["universe"])
            or [item.get("symbol") for item in instruments if isinstance(item, dict)] != protocol["universe"]):
        raise ValueError("every frozen universe instrument must be present exactly once in order")
    source_witness = _source_provenance(bundle, signal, request)
    mechanisms = {"candidate": normalize_mechanism(candidate["mechanism"]),
                  "baseline": normalize_mechanism(protocol["baseline_mechanism"])}
    ports, policies = {}, {}
    for instrument in instruments:
        symbol = instrument["symbol"]
        port = _frozen_port(instrument, protocol)
        if any(bar["local_received_at"] > bundle["evaluation_as_of"] for bar in instrument["bars"]):
            raise ValueError("price source receiver clock exceeds evaluation cutoff")
        rows = sorted((row for row in signal["rows"] if row["instrument"] == symbol), key=lambda row: row["decision_at"])
        for role in _NATIVE_ROLES:
            policy = _normalize_replay_policy(_policy(role, mechanisms[role], rows, protocol), symbol)
            _validate_policy_source(port.runners[symbol], port.runners[symbol].spec, policy,
                                    protocol["window_start"], protocol["window_end"])
            policies[(role, symbol)] = policy
        ports[symbol] = port
    source_count = sum(len(item["bars"]) for item in instruments)
    if source_count > bounds["max_source_bars"]:
        raise ValueError("total source bars exceed bound")
    grid = [[symbol, bar.ts, bar.ts + 60] for symbol in protocol["universe"]
            for bar, _ in ports[symbol].runners[symbol].subbars]
    grid_witness = {"schema_version": "icarus-aura-replay-grid-witness-v1", "calendar": "crypto",
                    "source_minutes": 1, "chart_minutes": protocol["chart_minutes"],
                    **{key: protocol[key] for key in ("warmup_start", "window_start", "window_end", "decision_start_at", "flatten_decision_at")},
                    "expected_source_bars": source_count, "observed_source_bars": source_count,
                    "source_intervals_sha256": digest(grid), "complete_ordered_grid": True,
                    "every_decision_has_complete_next_chart_bar": True,
                    "no_deduplication_imputation_or_source_substitution": True}
    return {"candidate": candidate, "request": request, "bounds": bounds, "signal": signal, "bundle": bundle,
            "protocol": protocol, "mechanisms": mechanisms, "ports": ports, "policies": policies,
            "timing_witness": witness, "source_witness": source_witness, "bound_provenance": qualified,
            "source_count": source_count, "grid_witness": grid_witness, "provenance_raw": provenance_raw}


def report_base(manifest):
    request = manifest.get("request") or {}
    request = request if isinstance(request, Mapping) else {}
    return {"schema_version": SCHEMA_VERSION, "stage": STAGE,
            **{key: manifest.get(key) for key in ("run_id", "candidate_id", "evaluation_contract_hash", "implementation_sha256",
                                                "mechanism_sha256", "parameters_sha256", "registration_sha256", "protocol_sha256")},
            **{key: request.get(key) for key in ("signal_dataset_id", "signal_dataset_sha256", "replay_bundle_id", "replay_bundle_sha256")},
            "state": "blocked", "assessment_state": "blocked", "outcome": None, "evaluation_kind": "native_replay",
            "metrics": {}, "diagnostics": {}, "native_replays_started": 0, "native_replays_completed": 0,
            "native_replays_by_role": {role: {"started": 0, "completed": 0} for role in _NATIVE_ROLES},
            "claim_scope": "no measured replay result", "limitations": [
                "Development-only market-emulator experiment; no statistical significance, holdout or conditional-contribution claim.",
                "Source and feature interval clocks are validated declarations; upstream authenticity is not established by replay.",
                "Features may have a separately declared source transform; replay does not reconstruct that transform or its warmup.",
                "One fixed quantity per instrument; no portfolio ranking, reallocation, liquidity model or intrabar decision.",
                "Native market fills use the next chart open with zero modeled processing latency; historical OHLC is an execution tape.",
                "Native cash-per-contract fees are charged per fill; adverse tick slippage is already in fill prices.",
                "Native nearest-extreme-first OHLC path remains an assumption; this policy emits only market orders.",
                "Inputs and HTF/Pulse indicators are frozen but are not feature sources for this weighted-sum policy.",
                "One preregistered stage attempt is one evaluator unit; actual per-symbol baseline/candidate invocation counts are separate.",
            ], **AUTHORITY}


def _raw_inputs(payload):
    return {"candidate": deepcopy(payload["candidate"]), "artifact_json": deepcopy(payload["artifact_json"]),
            "artifact_provenance_json": deepcopy(payload.get("artifact_provenance_json", {role: None for role in _ROLES})),
            "evaluation_clock": payload["evaluation_clock"]}


def _preflight_report(payload, admitted):
    # Conservative upper bound includes both complete traces, not truncated samples.
    estimate = len(canonical(_raw_inputs(payload)).encode()) + 12000
    for symbol in admitted["protocol"]["universe"]:
        count = len(admitted["ports"][symbol].runners[symbol].subbars)
        for role in _NATIVE_ROLES:
            policy = admitted["policies"][(role, symbol)]
            estimate += 25000 + count * 600 + len(policy["decision_rows"]) * 2300 + len(canonical(policy).encode()) * 2
    if estimate > admitted["bounds"]["max_report_bytes"]:
        raise ValueError("complete retained report cannot fit the preregistered report byte bound")
    return estimate


def _result_record(role, symbol, result):
    reproducibility = result["config"]["reproducibility"]
    return {"role": role, "symbol": symbol, "native_replay": result["native_replay"], "summary": result["summary"],
            "bars": result["bars"], "range": result["range"],
            "source_config_sha256": reproducibility["source_config_sha256"],
            "effective_config_sha256": reproducibility["effective_config_sha256"],
            "subbars_sha256": reproducibility["subbars_sha256"], "deep_sha256": reproducibility["deep_sha256"]}


def _paired_metrics(admitted, results):
    protocol = admitted["protocol"]
    capital = protocol["capital_per_instrument"] * len(protocol["universe"])
    metrics = {"mechanism_executed": True, "scientific_performance_evaluated": True,
               "market_performance_evaluated": all(admitted[key]["data_kind"] == "historical_observations" for key in ("signal", "bundle")),
               "data_kind": admitted["bundle"]["data_kind"], "signal_data_kind": admitted["signal"]["data_kind"],
               "partition": "development", "allocated_capital": capital,
               "source_bar_count": admitted["source_count"], "signal_row_count": len(admitted["signal"]["rows"]),
               "baseline_mechanism_sha256": digest(protocol["baseline_mechanism"]),
               "baseline_executed_mechanism_sha256": digest(admitted["mechanisms"]["baseline"]),
               "candidate_executed_mechanism_sha256": digest(admitted["mechanisms"]["candidate"]),
               "minimum_net_return_delta": protocol["minimum_net_return_delta"],
               "maximum_drawdown_fraction": protocol.get("maximum_drawdown_fraction"),
               "native_evidence": []}
    for role in _NATIVE_ROLES:
        group = [item for item in results if item["role"] == role]
        net = math.fsum(item["native_replay"]["terminal"]["net_profit"] for item in group)
        completed = sum(len(item["native_replay"]["closed_trades"]) for item in group)
        curves = [[point for point in item["native_replay"]["equity_path"] if point["chart_open_at"] >= protocol["window_start"]] for item in group]
        peak, drawdown = capital, 0.0
        for points in zip(*curves):
            value = math.fsum(point["equity"] for point in points)
            peak = max(peak, value)
            drawdown = max(drawdown, peak - value)
        metrics.update({f"{role}_net_profit": net, f"{role}_net_return": net / capital,
                        f"{role}_completed_trades": completed,
                        f"{role}_maximum_drawdown_fraction": drawdown / capital,
                        f"{role}_native_replays": len(group)})
    metrics["net_return_delta"] = metrics["candidate_net_return"] - metrics["baseline_net_return"]
    for item in results:
        trace = item["native_replay"]
        metrics["native_evidence"].append({"role": item["role"], "symbol": item["symbol"],
                                           "policy_sha256": trace["policy_sha256"], "counts": trace["counts"],
                                           "hashes": trace["hashes"], "subbars_sha256": item["subbars_sha256"],
                                           "source_config_sha256": item["source_config_sha256"],
                                           "effective_config_sha256": item["effective_config_sha256"]})
    canonical(metrics, max_bytes=65536)
    return metrics


def _verdict(metrics, protocol):
    if any(metrics[f"{role}_completed_trades"] < protocol[f"minimum_{role}_completed_trades"] for role in _NATIVE_ROLES):
        return "INCONCLUSIVE"
    passed = metrics["net_return_delta"] >= protocol["minimum_net_return_delta"]
    if protocol.get("maximum_drawdown_fraction") is not None:
        passed = passed and metrics["candidate_maximum_drawdown_fraction"] <= protocol["maximum_drawdown_fraction"]
    return "PASS" if passed else "FAIL"


def evaluate_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate both artifacts, run both frozen roles, retain every native event."""
    manifest = payload.get("manifest", {}) if isinstance(payload, Mapping) else {}
    report = report_base(manifest if isinstance(manifest, Mapping) else {})
    try:
        admitted = _admit(payload)
        estimate = _preflight_report(payload, admitted)
        report["diagnostics"] = {"frozen_inputs": _raw_inputs(payload), "timing_witness": admitted["timing_witness"],
                                 "source_witness": admitted["source_witness"], "bound_provenance": admitted["bound_provenance"],
                                 "grid_witness": admitted["grid_witness"],
                                 "estimated_maximum_report_bytes": estimate, "native_results": []}
        protocol = admitted["protocol"]
        for symbol in protocol["universe"]:
            for role in _NATIVE_ROLES:
                report["native_replays_started"] += 1
                report["native_replays_by_role"][role]["started"] += 1
                result = run_backtest(admitted["ports"][symbol], symbol,
                                      replay_policy=admitted["policies"][(role, symbol)], capture_evidence=True,
                                      window_start=protocol["window_start"], window_end=protocol["window_end"])
                report["native_replays_completed"] += 1
                report["native_replays_by_role"][role]["completed"] += 1
                report["diagnostics"]["native_results"].append(_result_record(role, symbol, result))
        report["metrics"] = _paired_metrics(admitted, report["diagnostics"]["native_results"])
        report.update(state="completed", assessment_state="measured", outcome=_verdict(report["metrics"], protocol),
                      claim_scope=("historical development native simulation only" if report["metrics"]["market_performance_evaluated"]
                                   else "synthetic native integration only"))
        validate_report(report, manifest)
        canonical(report, max_bytes=admitted["bounds"]["max_report_bytes"])
    except (ValueError, TypeError, KeyError, OverflowError, ArithmeticError, RuntimeError, OSError) as error:
        started = report["native_replays_started"]
        report.update(state="failed" if started else "blocked", assessment_state="invalid" if started else "blocked",
                      outcome="INCONCLUSIVE" if started else None, metrics={}, claim_scope="no measured replay result",
                      error={"type": type(error).__name__, "message": str(error)[:600]})
    return report


def _reconcile_native_record(record, admitted):
    """Independent market-order cash/position oracle for the retained native trace.

    This does not call AssetRunner, Aggregator, Emulator, or run_backtest. It
    groups the already validated complete tape arithmetically and checks the
    actual retained records, including excursions, rather than minting evidence.
    """
    role, symbol = record["role"], record["symbol"]
    protocol, trace = admitted["protocol"], record["native_replay"]
    policy = admitted["policies"][(role, symbol)]
    if trace.get("engine_id") != "icarus-native-weighted-sum-replay-v1" or trace.get("role") != role:
        raise ValueError("retained native engine or role mismatch")
    _same(trace.get("policy"), policy, "retained policy or baseline mechanism differs from preregistration")
    if trace.get("policy_sha256") != digest(policy):
        raise ValueError("retained native policy hash mismatch")
    _exact(trace.get("hashes"), _TRACE_ARRAYS, "native trace hashes")
    _exact(trace.get("counts"), _TRACE_ARRAYS, "native trace counts")
    for name in _TRACE_ARRAYS:
        values = trace.get(name)
        if type(values) is not list or trace["hashes"][name] != digest(values) or trace["counts"][name] != len(values):
            raise ValueError(f"retained complete {name} evidence count or hash mismatch")
    src = admitted["ports"][symbol].runners[symbol]
    minutes = protocol["chart_minutes"]
    consumed = [_consumed_source_record(symbol, bar, sub, minutes) for bar, sub in src.subbars]
    _same(trace["consumed_bars"], consumed, "retained source consumption differs from the complete frozen source")
    charts = []
    for index in range(0, len(src.subbars), minutes):
        group = [bar for bar, _ in src.subbars[index:index + minutes]]
        charts.append(Bar(group[0].ts, group[0].o, max(b.h for b in group), min(b.l for b in group),
                          group[-1].c, sum(b.v for b in group)))
    decisions, intents, fills, closed, equity = [], [], [], [], []
    rows = {row["decision_at"]: row for row in policy["decision_rows"]}
    lot, pending, position, net, native_sequence = None, None, 0, 0.0, 0
    commission, multiplier, tick = float(src.spec.commission), float(src.spec.multiplier), float(src.mintick)
    initial = float(src.spec.capital)
    rule, mechanism = policy["score_to_position"], policy["mechanism"]
    entry_id = f"aura:{role}:{symbol}"

    def append_fill(bar, bar_index, side, price, kind, comment, profit, intent):
        fills.append({"sequence": len(fills) + 1, "ts": bar.ts, "bar": bar_index,
                      "entry_id": entry_id, "side": side, "qty": rule["quantity"], "price": price,
                      "kind": kind, "comment": comment, "profit": profit, "position_after": position,
                      "intent_sequence": intent["sequence"], "decision_sequence": intent["decision_sequence"]})

    def slipped(open_price, direction):
        return open_price + direction * src.spec.slippage_ticks * tick if src.spec.slippage_ticks else open_price

    def close_lot(bar, index, price, kind, comment, intent):
        nonlocal lot, position, net
        direction, quantity = lot["direction"], lot["qty"]
        best = max(lot["best"], price) if direction > 0 else min(lot["best"], price)
        worst = min(lot["worst"], price) if direction > 0 else max(lot["worst"], price)
        profit = direction * (price - lot["entry_price"]) * quantity * multiplier - commission * quantity * 2.0
        closed.append({"entry_id": entry_id, "direction": direction, "qty": quantity,
                       "entry_price": lot["entry_price"], "entry_bar": lot["entry_bar"], "entry_ts": lot["entry_ts"],
                       "exit_price": price, "exit_bar": index, "exit_ts": bar.ts, "exit_comment": comment,
                       "profit": profit, "entry_comment": "weighted_sum", "exit_kind": kind,
                       "runup": max(0.0, direction * (best - lot["entry_price"]) * quantity * multiplier - commission * quantity),
                       "drawdown": min(0.0, direction * (worst - lot["entry_price"])) * quantity * multiplier - commission * quantity,
                       "bars": index - lot["entry_bar"], "lot_id": lot["seq"], "entry_qty": quantity})
        net += profit
        position = 0
        append_fill(bar, index, "sell" if direction > 0 else "buy", price, kind, comment, profit, intent)
        lot = None

    for index, bar in enumerate(charts):
        if pending is not None:
            if pending["method"] == "entry":
                direction, quantity = pending["args"]["direction"], pending["args"]["qty"]
                price = slipped(bar.o, direction)
                if lot is not None:
                    if lot["direction"] == direction:
                        raise ValueError("retained policy unexpectedly pyramids")
                    close_lot(bar, index, price, "reverse", "weighted_sum", pending)
                native_sequence += 1
                lot = {"direction": direction, "qty": quantity, "entry_price": price, "entry_bar": index,
                       "entry_ts": bar.ts, "seq": native_sequence, "best": price, "worst": price}
                position = direction * quantity
                append_fill(bar, index, "buy" if direction > 0 else "sell", price, "entry", "weighted_sum", None, pending)
            else:
                if lot is None:
                    raise ValueError("retained close does not have a native position")
                close_lot(bar, index, slipped(bar.o, -lot["direction"]), "close", pending["args"]["comment"], pending)
            pending = None
        if lot is not None:
            if lot["direction"] > 0:
                lot["best"], lot["worst"] = max(lot["best"], bar.h), min(lot["worst"], bar.l)
            else:
                lot["best"], lot["worst"] = min(lot["best"], bar.l), max(lot["worst"], bar.h)
        open_profit = lot["direction"] * (bar.c - lot["entry_price"]) * lot["qty"] * multiplier if lot else 0.0
        current_equity = initial + net - (commission * lot["qty"] if lot else 0.0) + open_profit
        close_at = bar.ts + minutes * 60
        equity.append({"chart_bar_index": index, "chart_open_at": bar.ts, "chart_close_at": close_at,
                       "mark": bar.c, "equity": current_equity})
        row = rows.get(close_at)
        terminal = close_at == protocol["flatten_decision_at"]
        if row is None and not terminal:
            continue
        features = {name: row["features"][name] for name in mechanism["inputs"]} if row else {}
        score = math.fsum(mechanism["weights"][name] * features[name] for name in mechanism["inputs"]) if row else None
        target = (rule["quantity"] if score > rule["deadband"] else -rule["quantity"] if score < -rule["deadband"] else 0) if row else 0
        decision = {"sequence": len(decisions) + 1, "symbol": symbol, "sample_id": row["sample_id"] if row else None,
                    "terminal_reason": "preregistered_liquidation" if terminal else None,
                    "chart_bar_index": index, "chart_open_at": bar.ts, "chart_close_at": close_at, "decision_at": close_at,
                    **{key: row[key] if row else None for key in ("observed_at", "available_at", "local_received_at")},
                    "consumed_features": features, "feature_row_sha256": digest(row) if row else None,
                    "score": score, "prior_position": position, "target_position": target,
                    "emitted_intent_sequences": []}
        decisions.append(decision)
        if target != position:
            if target:
                method, args = "entry", {"id": entry_id, "direction": 1 if target > 0 else -1,
                                         "qty": abs(target), "limit": None, "comment": "weighted_sum", "alert_message": ""}
            else:
                method, args = "close", {"entry_id": entry_id, "comment": "preregistered_liquidation" if terminal else "deadband"}
            native_sequence += 1
            sequence = len(intents) + 1
            pending = {"sequence": sequence, "decision_sequence": decision["sequence"], "decision_at": close_at,
                       "method": method, "args": args, "native_intent": {"intent_seq": sequence, "bar_index": index,
                       "bar_ts": bar.ts, "method": method, "args": args, "execution_authorized": False}}
            intents.append(pending)
            decision["emitted_intent_sequences"].append(sequence)
    if lot is not None or pending is not None:
        raise ValueError("native report has incomplete terminal liquidation")
    for name, values in (("decisions", decisions), ("intents", intents), ("fills", fills), ("closed_trades", closed), ("equity_path", equity)):
        _same(trace[name], values, f"retained native {name} fails score, next-bar, position or cash reconciliation")
    _same(trace.get("terminal"), {"open_lots": [], "pending_entries": [], "pending_closes": [], "pending_exits": [],
                                  "net_profit": net, "equity": initial + net, "mark": charts[-1].c,
                                  "mark_basis": "last completed real chart close"}, "native terminal cash or position mismatch")
    _same(trace.get("assumptions"), {"processing_latency_seconds": 0, "fill_timing": "next native chart bar open",
                                     "fees": "cash per contract per fill", "slippage": "adverse ticks already in fill prices",
                                     "ohlc_path": "native nearest-extreme-first path; market-only orders",
                                     "pulse_or_htf_features_consumed": False}, "native execution assumption mismatch")
    pieces = [Piece(no=index, direction=t["direction"], qty=t["qty"], entry_ts=t["entry_ts"], entry_px=t["entry_price"],
                    exit_ts=t["exit_ts"], exit_px=t["exit_price"], exit_signal=t["exit_comment"], pnl=t["profit"],
                    commission=commission * t["qty"] * 2.0, runup=t["runup"], drawdown=t["drawdown"], bars=t["bars"],
                    entry_id=t["entry_id"], lot_id=t["lot_id"], entry_qty=t["entry_qty"], entry_bar=t["entry_bar"], exit_bar=t["exit_bar"])
              for index, t in enumerate(closed, 1)]
    window_curve = [point for point in equity if point["chart_open_at"] >= protocol["window_start"]]
    summary = tv_summary(pieces, [], initial_capital=src.spec.capital, point_value=multiplier,
                         backtest_start=window_curve[0]["chart_open_at"], backtest_end=window_curve[-1]["chart_close_at"],
                         first_close=window_curve[0]["mark"], last_close=window_curve[-1]["mark"], leverage=50.0,
                         equity_path=[(point["chart_open_at"], point["equity"]) for point in window_curve])
    _same(record.get("summary"), summary, "native summary does not reconcile to complete retained fill events")
    if type(record.get("bars")) is not int or record["bars"] != len(window_curve):
        raise ValueError("native chart count mismatch")
    _same(record.get("range"), {"start": window_curve[0]["chart_open_at"], "end": window_curve[-1]["chart_close_at"],
                                "first_trade": closed[0]["entry_ts"] if closed else None,
                                "last_trade": closed[-1]["exit_ts"] if closed else None}, "native completed replay window mismatch")
    source_config = {"spec": asdict(src.spec), "runner_config": asdict(src.cfg), "base_inputs": src.inputs_base.to_dict(),
                     "effective_inputs": src.inputs.to_dict(), "mintick": src.mintick, "pts_scale": src.pts_scale, "T_w": src.T_w}
    effective_config = {"spec": asdict(src.spec), "base_inputs": src.inputs_base.to_dict(), "effective_inputs": src.inputs.to_dict(),
                        "mintick": src.mintick, "pts_scale": src.pts_scale, "window_start": protocol["window_start"],
                        "window_end": protocol["window_end"], "leverage": 50.0}
    for key, value in (("source_config_sha256", source_config), ("effective_config_sha256", effective_config),
                       ("subbars_sha256", [(asdict(bar), minutes) for bar, minutes in src.subbars]), ("deep_sha256", {})):
        if record.get(key) != digest(value):
            raise ValueError("retained frozen native source/configuration hash mismatch")


def validate_report(report: Mapping[str, Any], manifest: Mapping[str, Any]) -> None:
    """Reconcile complete retained native evidence without invoking another replay."""
    base = report_base(manifest)
    for key in ("schema_version", "stage", "run_id", "candidate_id", "evaluation_contract_hash", "implementation_sha256",
                "mechanism_sha256", "parameters_sha256", "registration_sha256", "protocol_sha256",
                "signal_dataset_id", "signal_dataset_sha256", "replay_bundle_id", "replay_bundle_sha256", "execution_authorized", "production_decision_authorized"):
        _same(report.get(key), base[key], f"retained report {key} differs from bound manifest")
    started = _integer(report.get("native_replays_started"), "native_replays_started", 0, 16)
    completed = _integer(report.get("native_replays_completed"), "native_replays_completed", 0, started)
    if report.get("state") == "blocked":
        if started or completed or report.get("assessment_state") != "blocked" or report.get("outcome") is not None or report.get("metrics"):
            raise ValueError("blocked replay cannot claim measured outcomes or native invocations")
        _same(report.get("native_replays_by_role"), base["native_replays_by_role"], "blocked replay has fabricated role invocations")
        return
    diagnostics = report.get("diagnostics")
    if not isinstance(diagnostics, dict) or "frozen_inputs" not in diagnostics:
        raise ValueError("native report must retain exact frozen input bytes and identities")
    admitted = _admit({**diagnostics["frozen_inputs"], "manifest": manifest})
    _same(diagnostics.get("timing_witness"), admitted["timing_witness"], "retained timing witness mismatch")
    _same(diagnostics.get("source_witness"), admitted["source_witness"], "retained source witness mismatch")
    _same(diagnostics.get("bound_provenance"), admitted["bound_provenance"], "retained bound provenance mismatch")
    _same(diagnostics.get("grid_witness"), admitted["grid_witness"], "retained complete source grid witness mismatch")
    records = diagnostics.get("native_results")
    if type(records) is not list or len(records) != completed:
        raise ValueError("native replay completion count differs from retained complete results")
    order = [(role, symbol) for symbol in admitted["protocol"]["universe"] for role in _NATIVE_ROLES]
    per_role = {role: {"started": sum(r == role for r, _ in order[:started]),
                       "completed": sum(r == role for r, _ in order[:completed])} for role in _NATIVE_ROLES}
    _same(report.get("native_replays_by_role"), per_role, "native role invocation counts differ from retained execution order")
    if [(item.get("role"), item.get("symbol")) for item in records] != order[:completed]:
        raise ValueError("native replay role order or universe differs from preregistration")
    for item in records:
        _reconcile_native_record(item, admitted)
    if report.get("state") != "completed":
        if (report.get("state") not in {"failed", "interrupted"} or report.get("assessment_state") != "invalid"
                or report.get("outcome") != "INCONCLUSIVE" or report.get("metrics") or not started
                or started > len(order) or started - completed > 1):
            raise ValueError("operational replay failure cannot claim a scientific outcome")
        return
    if completed != len(order) or started != completed or report.get("assessment_state") != "measured":
        raise ValueError("paired replay requires every baseline and candidate invocation to complete")
    for symbol in admitted["protocol"]["universe"]:
        pair = [item for item in records if item["symbol"] == symbol]
        for key in ("source_config_sha256", "effective_config_sha256", "subbars_sha256", "deep_sha256"):
            _same(pair[0][key], pair[1][key], "baseline and candidate native source/configuration parity failed")
        _same(pair[0]["native_replay"]["consumed_bars"], pair[1]["native_replay"]["consumed_bars"], "paired source consumption mismatch")
    metrics = _paired_metrics(admitted, records)
    _same(report.get("metrics"), metrics, "retained paired numerical metrics differ from native events")
    if report.get("outcome") != _verdict(metrics, admitted["protocol"]):
        raise ValueError("retained replay outcome differs from preregistered thresholds")
    scope = "historical development native simulation only" if metrics["market_performance_evaluated"] else "synthetic native integration only"
    if report.get("claim_scope") != scope:
        raise ValueError("retained replay claim scope exceeds the bound data kind")
    canonical(report, max_bytes=admitted["bounds"]["max_report_bytes"])
