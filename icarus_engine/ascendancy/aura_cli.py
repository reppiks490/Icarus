"""Explicit, research-only entry points for the native AURA diagnostic worker.

Run ``python -m icarus_engine.ascendancy.aura_cli --help``. No background
scheduler, model call, provider collection, or broker operation is installed.
"""
from __future__ import annotations

import argparse
from contextlib import closing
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
    value = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=reject_constant)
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
        else:
            if not (args.base_dir / "research" / "ascendancy_evaluator.sqlite3").is_file():
                raise ValueError("no existing native evaluator state in the requested directory")
            result = {"status": "READ", "evaluator": EvaluatorCascade(args.base_dir).snapshot(), **_AUTHORITY}
        result = {"schema_version": _SCHEMA, **result, **_AUTHORITY}
        code = 2 if result["status"] == "BLOCKED" else 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RuntimeError,
            sqlite3.DatabaseError, subprocess.TimeoutExpired) as exc:
        result = {"schema_version": _SCHEMA, "status": "ERROR",
                  "error_type": type(exc).__name__, "error": str(exc)[:1000], **_AUTHORITY}
        code = 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
