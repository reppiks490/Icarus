#!/usr/bin/env python3
"""Deterministic synthetic discovery reference lab; Python standard library only.

This module performs no network access, package installation, external execution,
or production mutation. See README.md for the narrow experimental semantics.
"""

from __future__ import annotations

import argparse
import copy
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import itertools
import json
from pathlib import Path
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "fixtures"
ORIGIN = "SYNTHETIC_FIXTURE"
COST_WEIGHT = Fraction(1, 16)
AUDIT_COST = 1
DEFAULT_BUDGETS = (1, 3, 5, 7, 9)


def digest(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def exact(value: Fraction | int) -> str:
    return str(Fraction(value))


class MeasurementUnavailable(RuntimeError):
    """No observation exists under the currently available source contract."""


class InstrumentNotInstalled(MeasurementUnavailable):
    pass


@dataclass(frozen=True, order=True)
class Model:
    late: int
    ancestry: int
    consumer: int

    @property
    def model_id(self) -> str:
        return f"L{self.late}A{self.ancestry}C{self.consumer}"

    def predict(self, probe: str) -> int:
        # Hypothesis definitions only. No fixture, oracle, or assessment access.
        if probe == "passive":
            return int(bool(self.late or self.ancestry or self.consumer))
        if probe == "clock":
            return self.late
        if probe == "ancestry":
            return self.ancestry
        if probe == "consumer":
            return self.consumer
        if probe == "rerouted_replay":
            # The synthetic replay routes to the intended consumer and reports
            # the remaining *integer contract-violation signature* L + A.
            return self.late + self.ancestry
        if probe == "audit":
            return 0
        raise KeyError(probe)


MODELS = tuple(Model(*bits) for bits in itertools.product((0, 1), repeat=3))


def narrow(models: Iterable[Model], probe: str, observation: int) -> tuple[Model, ...]:
    return tuple(model for model in models if model.predict(probe) == observation)


def partition(models: Iterable[Model], probe: str) -> dict[int, tuple[Model, ...]]:
    buckets: dict[int, list[Model]] = {}
    for model in models:
        buckets.setdefault(model.predict(probe), []).append(model)
    return {answer: tuple(bucket) for answer, bucket in sorted(buckets.items())}


def disagreement(models: Iterable[Model], probe: str) -> Fraction:
    models = tuple(models)
    if not models:
        return Fraction(0)
    n = len(models)
    return Fraction(1) - sum(
        (Fraction(len(bucket), n) ** 2 for bucket in partition(models, probe).values()),
        Fraction(0),
    )


@dataclass(frozen=True)
class Probe:
    probe_id: str
    read_cost: int
    source: str | None = None
    instrument: str | None = None


@dataclass(frozen=True)
class Template:
    template_id: str
    probe_id: str
    source: str
    build_cost: int


PROBES = {
    "consumer": Probe("consumer", 1, "route_trace"),
    "rerouted_replay": Probe("rerouted_replay", 2),
    "clock": Probe("clock", 1, "clock_trace", "clock_v1"),
    "ancestry": Probe("ancestry", 1, "ancestry_trace", "ancestry_v1"),
}
TEMPLATES = {
    "clock_v1": Template("clock_v1", "clock", "clock_trace", 2),
    "ancestry_v1": Template("ancestry_v1", "ancestry", "ancestry_trace", 3),
}
FIXED_ORDERS = {
    "fixed_metadata": ("clock", "ancestry", "consumer", "rerouted_replay"),
    "fixed_cheap": ("consumer", "rerouted_replay", "clock", "ancestry"),
}
POLICIES = ("adaptive", "fixed_metadata", "fixed_cheap")


@dataclass(frozen=True)
class CaseFixture:
    case_id: str
    observations: Mapping[str, int]
    sources: Mapping[str, Any]

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> "CaseFixture":
        # Deliberately omit split, assessment labels, and expected model IDs.
        return cls(row["case_id"], copy.deepcopy(row["observations"]), copy.deepcopy(row["sources"]))


class FixtureOracle:
    """A fixed read-only experimental environment, separate from model.predict."""

    def __init__(self, fixture: CaseFixture):
        self._observations = copy.deepcopy(dict(fixture.observations))
        self._sources = copy.deepcopy(dict(fixture.sources))
        self.read_log: list[str] = []

    def has_source(self, source: str) -> bool:
        return source in self._sources

    def has_observation(self, probe: str) -> bool:
        return probe in self._observations

    def source(self, source: str) -> Any:
        self.read_log.append(source)
        if source not in self._sources:
            raise MeasurementUnavailable(f"source unavailable: {source}")
        return copy.deepcopy(self._sources[source])

    def observation(self, probe: str) -> int:
        self.read_log.append(probe)
        if probe not in self._observations:
            raise MeasurementUnavailable(f"observation unavailable: {probe}")
        value = self._observations[probe]
        if type(value) is not int:
            raise MeasurementUnavailable(f"integer observation required: {probe}")
        return value


def source_integer(payload: Any, key: str) -> int:
    if not isinstance(payload, dict) or type(payload.get(key)) is not int:
        raise MeasurementUnavailable(f"missing or invalid integer field: {key}")
    return payload[key]


@dataclass(frozen=True)
class Sampler:
    template: Template

    def measure(self, oracle: FixtureOracle) -> int:
        payload = oracle.source(self.template.source)
        if self.template.probe_id == "clock":
            event = source_integer(payload, "event_time")
            available = source_integer(payload, "available_time")
            as_of = source_integer(payload, "as_of")
            return int(event <= as_of < available)
        if self.template.probe_id == "ancestry":
            roots = payload.get("roots") if isinstance(payload, dict) else None
            if not isinstance(roots, list) or any(type(root) is not str for root in roots):
                raise MeasurementUnavailable("missing or invalid ancestry roots")
            return int(len(roots) != len(set(roots)))
        raise MeasurementUnavailable("unimplemented allowlisted adapter")


class Instruments:
    """Construct executable adapters from an explicit, immutable-in-use allowlist."""

    def __init__(self, oracle: FixtureOracle):
        self.oracle = oracle
        self.installed: dict[str, Sampler] = {}

    def feasibility(self, probe_id: str) -> dict[str, Any]:
        spec = PROBES[probe_id]
        if spec.source and not self.oracle.has_source(spec.source):
            return {"available": False, "state": "blocked_missing_source", "source": spec.source}
        if not spec.source and not self.oracle.has_observation(probe_id):
            return {"available": False, "state": "blocked_missing_observation"}
        if spec.instrument and spec.instrument not in self.installed:
            return {
                "available": True,
                "state": "requires_instrument_construction",
                "template": spec.instrument,
                "acquisition_cost": spec.read_cost + TEMPLATES[spec.instrument].build_cost,
            }
        return {"available": True, "state": "ready", "acquisition_cost": spec.read_cost}

    def construct(self, template_id: str) -> dict[str, Any]:
        if template_id not in TEMPLATES:
            raise ValueError(f"template not allowlisted: {template_id}")
        template = TEMPLATES[template_id]
        if not self.oracle.has_source(template.source):
            raise MeasurementUnavailable(f"construction cannot create source: {template.source}")
        if template_id in self.installed:
            return {"event": "instrument_already_installed", "template": template_id, "cost": 0}
        self.installed[template_id] = Sampler(template)
        manifest = {
            "template": template_id,
            "probe": template.probe_id,
            "source": template.source,
            "construction_mode": "instantiate_allowlisted_adapter",
            "origin_label": ORIGIN,
            "evidence_kind": "derived",
        }
        return {"event": "instrument_constructed", **manifest, "cost": template.build_cost,
                "manifest_sha256": digest(manifest)}

    def measure(self, probe_id: str) -> int:
        spec = PROBES[probe_id]
        if spec.instrument:
            if spec.instrument not in self.installed:
                raise InstrumentNotInstalled(f"instrument not installed: {spec.instrument}")
            return self.installed[spec.instrument].measure(self.oracle)
        if probe_id == "consumer":
            payload = self.oracle.source("route_trace")
            if not isinstance(payload, dict) or any(type(payload.get(key)) is not str for key in ("actual", "requested")):
                raise MeasurementUnavailable("missing or invalid route trace")
            return int(payload["actual"] != payload["requested"])
        return self.oracle.observation(probe_id)


def choose_probe(models: tuple[Model, ...], instruments: Instruments, attempted: set[str],
                 remaining_budget: int, policy: str) -> dict[str, Any] | None:
    choices = []
    for probe_id in sorted(PROBES):
        if probe_id in attempted:
            continue
        feasibility = instruments.feasibility(probe_id)
        if not feasibility["available"]:
            continue
        cost = feasibility["acquisition_cost"]
        gain = disagreement(models, probe_id)
        if cost > remaining_budget or gain <= 0:
            continue
        score = gain - COST_WEIGHT * cost
        choices.append({"probe": probe_id, "gain": gain, "cost": cost, "score": score,
                        "partitions": {str(answer): len(bucket) for answer, bucket in partition(models, probe_id).items()}})
    if not choices:
        return None
    if policy == "adaptive":
        best = min(choices, key=lambda item: (-item["score"], -item["gain"], item["cost"], item["probe"]))
        return best if best["score"] > 0 else None
    if policy not in FIXED_ORDERS:
        raise ValueError(f"unknown policy: {policy}")
    priority = FIXED_ORDERS[policy]
    return min(choices, key=lambda item: priority.index(item["probe"]))


def run_diagnosis(fixture: CaseFixture, policy: str = "adaptive", budget: int = 9) -> dict[str, Any]:
    if policy not in POLICIES:
        raise ValueError(f"unknown policy: {policy}")
    if type(budget) is not int or budget < AUDIT_COST:
        raise ValueError("budget must reserve at least one independent audit unit")
    oracle = FixtureOracle(fixture)
    instruments = Instruments(oracle)
    inventory = {probe: instruments.feasibility(probe) for probe in sorted(PROBES)}
    passive = oracle.observation("passive")
    models = narrow(MODELS, "passive", passive)
    trace: list[dict[str, Any]] = [{"event": "observation", "probe": "passive", "value": passive,
                                  "cost": 0, "models_remaining": [m.model_id for m in models]}]
    attempted: set[str] = set()
    spent = 0
    measurements = {"passive": passive}
    while len(models) > 1:
        choice = choose_probe(models, instruments, attempted, budget - AUDIT_COST - spent, policy)
        if choice is None:
            trace.append({"event": "diagnostic_search_stopped", "reason": "no_feasible_affordable_informative_probe",
                          "remaining_diagnostic_budget": budget - AUDIT_COST - spent,
                          "unattempted_inventory": {p: instruments.feasibility(p) for p in sorted(PROBES) if p not in attempted}})
            break
        probe_id = choice["probe"]
        trace.append({"event": "probe_selected", **{key: exact(value) if isinstance(value, Fraction) else value for key, value in choice.items()}})
        spec = PROBES[probe_id]
        if spec.instrument and spec.instrument not in instruments.installed:
            constructed = instruments.construct(spec.instrument)
            spent += constructed["cost"]
            trace.append(constructed)
        attempted.add(probe_id)
        spent += spec.read_cost  # Failed acquisitions still consume declared cost.
        try:
            value = instruments.measure(probe_id)
        except MeasurementUnavailable as error:
            trace.append({"event": "measurement_unavailable", "probe": probe_id, "reason": str(error),
                          "cost": spec.read_cost, "models_remaining": [m.model_id for m in models]})
            continue
        measurements[probe_id] = value
        models = narrow(models, probe_id, value)
        trace.append({"event": "observation", "probe": probe_id, "value": value, "cost": spec.read_cost,
                      "origin_label": ORIGIN, "evidence_kind": "derived",
                      "models_remaining": [m.model_id for m in models]})
    before_audit = [model.model_id for model in models]
    spent += AUDIT_COST
    try:
        audit = oracle.observation("audit")
        measurements["audit"] = audit
        models = narrow(models, "audit", audit)
        audit_status = "passed" if audit == 0 else "failed"
        trace.append({"event": "independent_audit", "value": audit, "cost": AUDIT_COST,
                      "status": audit_status, "models_remaining": [m.model_id for m in models]})
    except MeasurementUnavailable as error:
        audit_status = "unavailable"
        trace.append({"event": "independent_audit_unavailable", "reason": str(error), "cost": AUDIT_COST})
    if not models:
        inference = "no_supported_model"
        semantic_status = "unresolved"
        reason = "outside_family_or_observation_contract_mismatch"
    elif audit_status == "unavailable":
        inference = "audit_unavailable"
        semantic_status = "unresolved"
        reason = "independent_audit_missing"
    elif len(models) == 1:
        inference = "unique_within_declared_family"
        semantic_status = "passed_evaluated_cases"
        reason = "conditional_on_finite_model_family_and_observations"
    else:
        inference = "ambiguous_within_declared_family"
        semantic_status = "unresolved"
        reason = "multiple_models_remain"
    assert spent <= budget, (spent, budget)
    return {
        "case_id": fixture.case_id, "origin_label": ORIGIN, "evidence_kind": "derived",
        "policy": policy, "budget": budget, "total_cost": spent,
        "diagnostic_probe_count": len(attempted), "audit_probe_count": 1,
        "initial_models_after_passive": trace[0]["models_remaining"],
        "models_before_audit": before_audit, "models_remaining": [m.model_id for m in models],
        "semantic_status": semantic_status, "inference_status": inference, "reason": reason,
        "conditional_candidate": models[0].model_id if len(models) == 1 and audit_status == "passed" else None,
        "model_family_complete_assumed": False, "audit_status": audit_status,
        "measurements": measurements, "initial_probe_inventory": inventory,
        "installed_instruments": sorted(instruments.installed), "trace": trace,
    }


def load_json(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def verify_fixture_hashes() -> dict[str, str]:
    manifest = load_json("manifest.json")
    for name, expected in manifest["sha256"].items():
        actual = hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"frozen fixture changed: {name}")
    return dict(manifest["sha256"])


@dataclass(frozen=True)
class ConsumerPolicy:
    available_at_cutoff: bool
    deduplicate_ancestry: bool
    requested_consumer: bool

    @property
    def policy_id(self) -> str:
        return f"L{int(self.available_at_cutoff)}A{int(self.deduplicate_ancestry)}C{int(self.requested_consumer)}"

    def as_dict(self) -> dict[str, Any]:
        return {"policy_id": self.policy_id, "available_at_cutoff": self.available_at_cutoff,
                "deduplicate_ancestry": self.deduplicate_ancestry, "requested_consumer": self.requested_consumer}


CONSUMER_POLICIES = tuple(ConsumerPolicy(*bits) for bits in itertools.product((False, True), repeat=3))


def consume(records: list[dict[str, Any]], as_of: int, requested: str, policy: ConsumerPolicy) -> int:
    selected_consumer = requested if policy.requested_consumer else "shadow"
    seen_roots: set[str] = set()
    total = 0
    for record in sorted(records, key=lambda row: (row["event_time"], row["available_time"], row["id"])):
        if record["consumer"] != selected_consumer or record["event_time"] > as_of:
            continue
        if policy.available_at_cutoff and record["available_time"] > as_of:
            continue
        if policy.deduplicate_ancestry and record["root"] in seen_roots:
            continue
        seen_roots.add(record["root"])
        total += record["value"]
    return total


def subset_records(case: Mapping[str, Any], mask: int) -> list[dict[str, Any]]:
    return [record for index, record in enumerate(case["records"]) if mask & (1 << index)]


def frozen_expected(case: Mapping[str, Any], mask: int) -> int:
    # Never derive expected totals by calling consume or its helper functions.
    return case["expected_by_mask"][str(mask)]


def actual_for(case: Mapping[str, Any], mask: int, policy: ConsumerPolicy) -> int:
    return consume(subset_records(case, mask), case["as_of"], case["requested_consumer"], policy)


def validate_consumer_tables(cases: Iterable[Mapping[str, Any]]) -> None:
    for case in cases:
        expected_keys = {str(mask) for mask in range(1 << len(case["records"]))}
        if set(case["expected_by_mask"]) != expected_keys:
            raise ValueError(f"incomplete all-subset truth table: {case['case_id']}")
        if any(type(value) is not int for value in case["expected_by_mask"].values()):
            raise ValueError("truth table values must be exact integers")


def first_counterexample(cases: Iterable[Mapping[str, Any]], policy: ConsumerPolicy) -> tuple[Mapping[str, Any], int] | None:
    for case in cases:
        masks = sorted(range(1 << len(case["records"])), key=lambda mask: (-mask.bit_count(), mask))
        for mask in masks:
            if actual_for(case, mask, policy) != frozen_expected(case, mask):
                return case, mask
    return None


def minimize_counterexample(case: Mapping[str, Any], original_mask: int, policy: ConsumerPolicy) -> int:
    candidates = [mask for mask in range(1 << len(case["records"])) if mask & original_mask == mask]
    for mask in sorted(candidates, key=lambda mask: (mask.bit_count(), mask)):
        if actual_for(case, mask, policy) != frozen_expected(case, mask):
            return mask
    raise ValueError("the supplied scenario contains no counterexample")


def synthesize(witnesses: list[tuple[Mapping[str, Any], int]]) -> ConsumerPolicy:
    for policy in CONSUMER_POLICIES:
        if all(actual_for(case, mask, policy) == frozen_expected(case, mask) for case, mask in witnesses):
            return policy
    raise ValueError("no repair exists inside the eight-policy repair grammar")


def evaluate_consumer(cases: Iterable[Mapping[str, Any]], policy: ConsumerPolicy) -> dict[str, Any]:
    evaluated = 0
    failures = []
    for case in cases:
        for mask in range(1 << len(case["records"])):
            evaluated += 1
            actual = actual_for(case, mask, policy)
            expected = frozen_expected(case, mask)
            if actual != expected:
                failures.append({"case_id": case["case_id"], "mask": mask, "expected": expected, "actual": actual})
    return {"evaluated_cases": evaluated, "passed_cases": evaluated - len(failures), "failures": failures}


def repair_consumer(cases: list[dict[str, Any]]) -> dict[str, Any]:
    validate_consumer_tables(cases)
    development = [case for case in cases if case["split"] == "development"]
    holdout = [case for case in cases if case["split"] == "holdout"]
    policy = CONSUMER_POLICIES[0]
    witnesses: list[tuple[Mapping[str, Any], int]] = []
    trace = []
    for _ in range(len(CONSUMER_POLICIES)):
        failure = first_counterexample(development, policy)
        if failure is None:
            break
        case, original_mask = failure
        mask = minimize_counterexample(case, original_mask, policy)
        trace.append({
            "candidate": policy.as_dict(), "case_id": case["case_id"],
            "original_mask": original_mask, "original_record_count": original_mask.bit_count(),
            "minimal_mask": mask, "minimal_record_count": mask.bit_count(),
            "minimality_scope": "minimum_record_subset_within_this_frozen_scenario",
            "records": subset_records(case, mask), "expected": frozen_expected(case, mask),
            "actual": actual_for(case, mask, policy),
        })
        witnesses.append((case, mask))
        policy = synthesize(witnesses)
    else:
        raise RuntimeError("finite repair search did not terminate within its declared bound")
    # The held-out tables are first evaluated after the repair has been frozen.
    development_result = evaluate_consumer(development, policy)
    holdout_result = evaluate_consumer(holdout, policy)
    ablations = []
    for name, ablated in (
        ("remove_availability_fix", ConsumerPolicy(False, policy.deduplicate_ancestry, policy.requested_consumer)),
        ("remove_ancestry_fix", ConsumerPolicy(policy.available_at_cutoff, False, policy.requested_consumer)),
        ("remove_consumer_fix", ConsumerPolicy(policy.available_at_cutoff, policy.deduplicate_ancestry, False)),
    ):
        evaluation = evaluate_consumer(development, ablated)
        ablations.append({"ablation": name, "policy": ablated.as_dict(),
                          "development_failures": len(evaluation["failures"]),
                          "evaluated_cases": evaluation["evaluated_cases"]})
    passed = not development_result["failures"] and not holdout_result["failures"]
    return {
        "origin_label": ORIGIN, "evidence_kind": "derived",
        "semantic_status": "passed_evaluated_cases" if passed else "unresolved",
        "repair_search_space_size": len(CONSUMER_POLICIES), "counterexample_rounds": len(trace),
        "final_policy": policy.as_dict(), "counterexamples": trace,
        "development": development_result, "holdout": holdout_result,
        "regression_ablations": ablations,
        "claim_scope": "exact integer agreement on the 40 listed record subsets; no proof for arbitrary inputs",
    }


def summarize(runs: list[dict[str, Any]], rows: list[dict[str, Any]]) -> dict[str, Any]:
    lookup = {row["case_id"]: row["assessment"] for row in rows}
    known = [run for run in runs if lookup[run["case_id"]]["domain"] == "in_family"]
    correct = sum(run["semantic_status"] == "passed_evaluated_cases" and
                  run["conditional_candidate"] == lookup[run["case_id"]].get("model") for run in known)
    outside = [run for run in runs if lookup[run["case_id"]]["domain"] == "outside_family"]
    detected = sum(run["inference_status"] == "no_supported_model" for run in outside)
    aliased_singletons = sum(run["semantic_status"] == "passed_evaluated_cases" for run in outside)
    costs = sum(run["total_cost"] for run in runs)
    calls = sum(run["diagnostic_probe_count"] for run in runs)
    return {
        "cases": len(runs), "in_family_cases": len(known), "in_family_unique_passed": correct,
        "in_family_coverage_exact": exact(Fraction(correct, len(known))) if known else None,
        "outside_family_cases": len(outside), "outside_family_detected": detected,
        "outside_family_conditional_singletons": aliased_singletons,
        "total_acquisition_cost": costs, "mean_acquisition_cost_exact": exact(Fraction(costs, len(runs))),
        "diagnostic_probe_calls": calls, "mean_diagnostic_probe_calls_exact": exact(Fraction(calls, len(runs))),
        "audit_probe_calls": sum(run["audit_probe_count"] for run in runs),
        "unresolved_cases": sum(run["semantic_status"] == "unresolved" for run in runs),
    }


def run_all() -> dict[str, Any]:
    hashes = verify_fixture_hashes()
    rows = load_json("diagnostic_cases.json")["cases"]
    benchmark = [row for row in rows if row["split"] != "instrument_control"]
    controls = [row for row in rows if row["split"] == "instrument_control"]
    comparison = []
    full_runs = []
    for budget in DEFAULT_BUDGETS:
        for policy in POLICIES:
            runs = [run_diagnosis(CaseFixture.from_row(row), policy, budget) for row in benchmark]
            comparison.append({"budget_per_case": budget, "policy": policy, **summarize(runs, benchmark)})
            if budget == 9:
                for row, run in zip(benchmark, runs):
                    full_runs.append({"split": row["split"], "assessment_only": row["assessment"], "run": run})
    instrument_runs = [{"assessment_only": row["assessment"],
                        "run": run_diagnosis(CaseFixture.from_row(row), "adaptive", 20)} for row in controls]
    return {
        "schema_version": 1, "origin_label": ORIGIN, "evidence_kind": "derived",
        "protocol": {
            "name": "finite-discrepancy-reference-v1", "model_count": len(MODELS),
            "model_ids": [model.model_id for model in MODELS], "uniform_version_space_prior": True,
            "score": "1 - sum((partition_size / version_space_size)^2) - acquisition_cost / 16",
            "cost_weight_exact": exact(COST_WEIGHT), "independent_audit_cost": AUDIT_COST,
            "independent_audit_reserved_before_search": True,
            "tie_break": ["score descending", "gain descending", "cost ascending", "probe ID ascending"],
            "fixed_probe_orders": {key: list(value) for key, value in FIXED_ORDERS.items()},
            "probe_read_costs": {key: value.read_cost for key, value in PROBES.items()},
            "instrument_build_costs": {key: value.build_cost for key, value in TEMPLATES.items()},
            "fixture_sha256": hashes,
            "holdout_security": "author-visible downloadable fixtures; separated in execution, not secure blind tests",
        },
        "comparison_by_budget": comparison, "full_budget_runs": full_runs,
        "instrument_controls": instrument_runs,
        "consumer_repair": repair_consumer(load_json("consumer_cases.json")["cases"]),
        "limits": [
            "All costs, signatures, data, and results are synthetic; cost units are not measured money or latency.",
            "The replay signature L+A and fixed three-bit model family are declared toy assumptions.",
            "A unique surviving model is conditional on this family; an observationally identical unknown survives all checks.",
            "Independent means separate code/data paths, not external custody or a statistically independent real-world experiment.",
            "Instrument construction instantiates allowlisted adapters; it cannot invent missing source data or new physical sensors.",
            "The repair is eight-policy enumeration with exact finite-table checks, not arbitrary program synthesis.",
            "No causal, market, production, security-isolation, or generalization claim follows from these results.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results.json")
    args = parser.parse_args()
    result = run_all()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("Synthetic reference experiment; no production or causal claim.")
    for item in result["comparison_by_budget"]:
        if item["budget_per_case"] in (3, 5, 9):
            print(f"budget={item['budget_per_case']} policy={item['policy']} "
                  f"known={item['in_family_unique_passed']}/{item['in_family_cases']} "
                  f"unknown_detected={item['outside_family_detected']}/{item['outside_family_cases']} "
                  f"cost={item['total_acquisition_cost']} diagnostic_calls={item['diagnostic_probe_calls']}")
    repair = result["consumer_repair"]
    print(f"repair={repair['final_policy']['policy_id']} rounds={repair['counterexample_rounds']} "
          f"development={repair['development']['passed_cases']}/{repair['development']['evaluated_cases']} "
          f"holdout={repair['holdout']['passed_cases']}/{repair['holdout']['evaluated_cases']}")
    for item in result["instrument_controls"]:
        run = item["run"]
        print(f"instrument_control={run['case_id']} status={run['semantic_status']} "
              f"remaining={','.join(run['models_remaining'])} instruments={','.join(run['installed_instruments'])}")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
