"""Fixed-shape performance guard for the OMNIVISION Stage 1 trust substrate.

Run with:
    python scripts/audit_omnivision_stage1_perf.py

The measurements are environment-specific observations, not universal guarantees.
No provider is called and no performance dependency is added.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

# Measure this checkout, never an installed icarus_engine from another worktree.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from icarus_engine.omnivision import (
    ProvenanceDAG,
    ProvenanceEdge,
    ProvenanceNode,
    SourceCapability,
    SourceCapabilityRegistry,
    TrialLedger,
    TrialRecord,
)


def digest(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


FAMILY_ID = digest("family")


def capability(index: int) -> SourceCapability:
    return SourceCapability(
        source_id=f"source-{index:04d}",
        provider="Synthetic Provider",
        version=index + 1,
        domain_classes=("macro",),
        access_class="public",
        epistemic_role="primary_observation",
        auth_mode="none",
        entitlement_state="public",
        health_state="healthy",
        rate_limit_state="within_limit",
        cost_class="free",
        reliability_evidence=("synthetic_contract",),
        timing_semantics="published_at",
        revision_semantics="versioned",
        freshness_policy="until_superseded",
        allowed_entities=("US_CPI",),
        forbidden_uses=("live_execution",),
        valid_from=100 + index,
    )


def trial(index: int) -> TrialRecord:
    return TrialRecord.build(
        hypothesis_id=digest(f"hypothesis-{index}"),
        hypothesis_family_id=FAMILY_ID,
        parent_trial_ids=(),
        generation_method="synthetic-audit",
        feature_config_hash=digest(f"features-{index}"),
        dataset_snapshot_hashes=(digest("dataset"),),
        train_start=10,
        train_end=20,
        validation_start=20,
        validation_end=30,
        holdout_start=30,
        holdout_end=40,
        code_hash=digest("code"),
        config_hash=digest("config"),
        decision_at=40 + index,
        metrics=(("correlation", float(index % 7)),),
        cost_assumptions=(("slippage_bps", 1.0),),
        status="passed",
        rejection_reason=None,
        family_memberships=("synthetic-family",),
        execution_authorized=False,
    )


def benchmark_capabilities() -> dict:
    # SQLite may retain a Windows file handle until process teardown; the
    # measurements matter, not deleting the temporary directory here.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        registry = SourceCapabilityRegistry(Path(directory) / "capabilities.sqlite3")
        records = [capability(index) for index in range(1000)]
        started = time.perf_counter()
        for record in records:
            registry.register(record, recorded_at=record.valid_from)
        register_seconds = time.perf_counter() - started
        started = time.perf_counter()
        replay = registry.as_of(records[-1].source_id, records[-1].valid_from + 1)
        replay_seconds = time.perf_counter() - started
        if replay != records[-1]:
            raise RuntimeError("capability replay does not match the recorded capability")
    return {
        "versions": 1000,
        "register_seconds": round(register_seconds, 6),
        "as_of_seconds": round(replay_seconds, 6),
    }


def benchmark_trials() -> dict:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        ledger = TrialLedger(Path(directory) / "trials.sqlite3")
        records = [trial(index) for index in range(10000)]
        started = time.perf_counter()
        for record in records:
            ledger.record(record, recorded_at=record.decision_at)
        record_seconds = time.perf_counter() - started
        started = time.perf_counter()
        summary = ledger.family_summary(FAMILY_ID)
        summary_seconds = time.perf_counter() - started
        if summary["attempts_total"] != 10000:
            raise RuntimeError("trial family summary lost recorded attempts")
    return {
        "trials": 10000,
        "record_seconds": round(record_seconds, 6),
        "family_summary_seconds": round(summary_seconds, 6),
    }


def benchmark_provenance() -> dict:
    graph = ProvenanceDAG()
    root = ProvenanceNode.build(
        kind="raw_evidence",
        external_id="audit-root",
        as_of=100,
        content_hash=digest("root"),
        metadata=(("audit", "perf"),),
    )
    graph.add_node(root)
    started = time.perf_counter()
    for index in range(1, 10000):
        child = ProvenanceNode.build(
            kind="normalized_observation",
            external_id=f"audit-node-{index}",
            as_of=100 + index,
            content_hash=digest(f"node-{index}"),
            metadata=(("audit", "perf"),),
        )
        graph.add_node(child)
        graph.add_edge(
            ProvenanceEdge.build(
                kind="normalized_from",
                source_node_id=root.node_id,
                target_node_id=child.node_id,
                run_id="stage1-perf-audit",
                created_at=100 + index,
                transform_id="audit-v1",
                evidence_hashes=(digest(f"edge-{index}"),),
            )
        )
    build_seconds = time.perf_counter() - started
    started = time.perf_counter()
    descendants = graph.descendants(root.node_id)
    traversal_seconds = time.perf_counter() - started
    started = time.perf_counter()
    snapshot = graph.snapshot_hash()
    snapshot_seconds = time.perf_counter() - started
    if len(descendants) != 9999:
        raise RuntimeError("provenance traversal lost descendants")
    if len(snapshot) != 64:
        raise RuntimeError("provenance snapshot hash is not a sha256 hex digest")
    return {
        "nodes": 10000,
        "edges": 9999,
        "build_seconds": round(build_seconds, 6),
        "descendants_seconds": round(traversal_seconds, 6),
        "snapshot_hash_seconds": round(snapshot_seconds, 6),
    }


def main() -> None:
    print(json.dumps({
        "capability_registry": benchmark_capabilities(),
        "trial_ledger": benchmark_trials(),
        "provenance_dag": benchmark_provenance(),
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
