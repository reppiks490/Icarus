"""Whole-fabric realization contract for the ICARUS adaptive brain.

The adaptive brain registers *research* subsystems. Registration is a claim about
the research fabric, not evidence that a local implementation or test exists.
This module records, per registered subsystem, which local paths represent it.
The manifest is reviewed code, not a heuristic scan: every path below is checked
to exist, and every registered subsystem must have either evidence or a written
registry-only reason.

Statuses:

``REFERENCED``
    One or more named local modules represent the subsystem. A reference is not
    proof of a complete implementation, so test evidence is recorded separately.

``REGISTRY_ONLY``
    No local module/test evidence. The declaration stays in the fabric with a
    written reason; no runtime implementation is claimed.

``UNEXPLAINED``
    Registered with neither evidence nor a declared reason. This is drift and
    fails ``--check``.

Nothing here grants execution or production-decision authority.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

SCHEMA_VERSION = "icarus-subsystem-realization-v2"

REFERENCED = "REFERENCED"
REGISTRY_ONLY = "REGISTRY_ONLY"
UNEXPLAINED = "UNEXPLAINED"

# Reviewed evidence manifest: subsystem id -> local module paths and tests that
# intentionally represent it. Paths are repository-relative and validated by
# ``--check``. Contract-level agents point at the contract/faculty module that
# defines them, not at incidental mentions elsewhere.
EVIDENCE: Mapping[str, Mapping[str, Sequence[str]]] = {
    "aether": {
        "modules": ("icarus_engine/pantheon/aether.py",),
        "tests": ("tests_engine/test_pantheon_aether.py",),
    },
    "aion": {
        "modules": ("icarus_engine/native_subsystems/_divine/aion",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "ananke": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "apex-omega": {
        "modules": ("icarus_engine/apex",),
        "tests": ("tests_engine/test_apex_kernel.py",),
    },
    "aporia": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "archon": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "ascendancy-contribution": {
        "modules": ("icarus_engine/ascendancy/contribution.py",),
        "tests": ("tests_engine/test_ascendancy_brain.py",),
    },
    "ascendancy-evaluator": {
        "modules": ("icarus_engine/ascendancy/evaluator.py",),
        "tests": ("tests_engine/test_ascendancy_brain.py",),
    },
    "ascendancy-foundry": {
        "modules": ("icarus_engine/ascendancy/foundry.py",),
        "tests": ("tests_engine/test_ascendancy_brain.py",),
    },
    "ascendancy-governor": {
        "modules": ("icarus_engine/ascendancy/governor.py",),
        "tests": ("tests_engine/test_ascendancy_brain.py",),
    },
    "ascendancy-invention": {
        "modules": ("icarus_engine/ascendancy/invention.py",),
        "tests": ("tests_engine/test_ascendancy_brain.py",),
    },
    "ascendancy-mechanisms": {
        "modules": ("icarus_engine/ascendancy/mechanisms.py",),
        "tests": ("tests_engine/test_ascendancy_brain.py",),
    },
    "ascendancy-unknowns": {
        "modules": ("icarus_engine/ascendancy/unknowns.py",),
        "tests": ("tests_engine/test_ascendancy_brain.py",),
    },
    "ascendancy-work-orders": {
        "modules": ("icarus_engine/ascendancy/work_orders.py",),
        "tests": ("tests_engine/test_ascendancy_brain.py",),
    },
    "atlas": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "autognosis": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "axiom": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "capability-orchestrator": {
        "modules": ("icarus_engine/ascendancy/capabilities.py",),
        "tests": ("tests_engine/test_ascendancy_capabilities.py",),
    },
    "csv-evidence-lab": {
        "modules": (
            "icarus_engine/evidence_lab_sync.py",
            "icarus_engine/system_audit.py",
        ),
        "tests": ("tests_engine/test_brain_sync.py",),
    },
    "data": {
        "modules": (
            "icarus_engine/corpus.py",
            "icarus_engine/market_sources.py",
        ),
        "tests": (
            "tests_engine/test_corpus_evidence.py",
            "tests_engine/test_market_sources.py",
        ),
    },
    "dreamstate": {
        "modules": ("icarus_engine/dreamstate.py",),
        "tests": ("tests_engine/test_parallax_dreamstate.py",),
    },
    "echo": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "ex-nihilo": {
        "modules": ("icarus_engine/pantheon/faculties.py",),
        "tests": ("tests_engine/test_pantheon_aether.py",),
    },
    "godel": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "icarus": {
        "modules": ("icarus_engine/__init__.py",),
        "tests": (),
    },
    "kairos": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "learning-fabric": {
        "modules": ("icarus_engine/learning_fabric.py",),
        "tests": ("tests_engine/test_learning_fabric.py",),
    },
    "lethe": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "mint": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "ml": {
        "modules": ("icarus_engine/trainers",),
        "tests": ("tests_engine/test_trainers.py",),
    },
    "nemesis": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "nexus": {
        "modules": ("icarus_engine/native_subsystems/_divine/nexus",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "nullspace": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "omnigenesis": {
        "modules": ("icarus_engine/omnigenesis",),
        "tests": ("tests_engine/test_omnigenesis.py",),
    },
    "oracle": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "pantheon": {
        "modules": ("icarus_engine/pantheon",),
        "tests": ("tests_engine/test_pantheon_aether.py",),
    },
    "parallax": {
        "modules": ("icarus_engine/parallax.py",),
        "tests": ("tests_engine/test_parallax_dreamstate.py",),
    },
    "provenance": {
        "modules": ("icarus_engine/code_provenance.py",),
        "tests": ("tests_engine/test_code_provenance.py",),
    },
    "psi": {
        "modules": ("icarus_engine/psi_evidence.py",),
        "tests": (),
    },
    "sibyl": {
        "modules": ("icarus_engine/sibyl.py",),
        "tests": ("tests_engine/test_sibyl.py",),
    },
    "socrates": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
    "unified-intelligence": {
        "modules": ("icarus_engine/unified_intelligence.py",),
        "tests": ("tests_engine/test_unified_intelligence.py",),
    },
    "veritas": {
        "modules": ("icarus_engine/pantheon/contracts.py",),
        "tests": ("tests_engine/test_evolution_sync.py",),
    },
}

# Declarations with no local realization. These remain part of the research
# fabric and must not be presented as implemented modules.
REGISTRY_ONLY_REASONS: Mapping[str, str] = {
    "aegis": (
        "Declared independent qualification role in candidate_qualification.py. "
        "No dedicated module or test realizes it; the role is exercised only as a "
        "qualification label."
    ),
    "argus": (
        "Declared qualification role in candidate_qualification.py. No dedicated "
        "module or test realizes it; the role is exercised only as a qualification "
        "label."
    ),
    "ascension": (
        "Declared independent qualification role in candidate_qualification.py. No "
        "dedicated module or test realizes it; the role is exercised only as a "
        "qualification label."
    ),
    "athena": (
        "Declared supervisory world-state agent. No local module or test realizes "
        "it in this repository; test files mention the name only in fixtures."
    ),
    "daedalus": (
        "Declared qualification role and work-order label. No dedicated module or "
        "test realizes it; the role is exercised only as a qualification label."
    ),
    "helios-prime": (
        "Declared cross-system integration agent. No local module or test realizes "
        "it in this repository; integration work lives outside this tree."
    ),
    "infrastructure": (
        "Declared qualification role in candidate_qualification.py. No dedicated "
        "module or test realizes it; the role is exercised only as a qualification "
        "label."
    ),
    "janus": (
        "Declared causal project-twin agent. No local module or test realizes it in "
        "this repository; it remains a research declaration."
    ),
    "prometheus": (
        "Declared autonomous research-evolution agent. No local module or test "
        "realizes it in this repository; research evolution is currently delivered "
        "through the ASCENDANCY modules instead."
    ),
    "supermesh-x": (
        "Declared capability discovery/routing agent. No local module or test "
        "realizes it in this repository; provider contracts live in the capability "
        "catalog and sibling repositories."
    ),
}


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _registered_subsystems() -> list[Mapping[str, Any]]:
    from .brain import SUBSYSTEMS

    return list(SUBSYSTEMS)


def _path_exists(root: Path, relative: str) -> bool:
    path = root / relative
    if path.is_file():
        return True
    if path.is_dir():
        return any(child.suffix == ".py" for child in path.rglob("*.py"))
    return False


def _normalize_evidence(
    evidence: Mapping[str, Mapping[str, Sequence[str]]],
) -> dict[str, dict[str, list[str]]]:
    normalized: dict[str, dict[str, list[str]]] = {}
    for subsystem_id, entry in evidence.items():
        if not isinstance(entry, Mapping):
            raise ValueError(f"evidence for {subsystem_id} must be an object")
        modules = [str(value) for value in entry.get("modules", ())]
        tests = [str(value) for value in entry.get("tests", ())]
        if not modules:
            raise ValueError(f"evidence for {subsystem_id} must name at least one module")
        normalized[str(subsystem_id)] = {"modules": modules, "tests": tests}
    return normalized


def _manifest_drift(
    root: Path,
    registered_ids: set[str],
    evidence: Mapping[str, Mapping[str, Sequence[str]]],
    reasons: Mapping[str, str],
) -> list[str]:
    drift: list[str] = []
    evidence_ids = set(evidence)
    reason_ids = set(reasons)
    for subsystem_id in sorted(evidence_ids & reason_ids):
        drift.append(f"{subsystem_id}: has both local evidence and a registry-only reason")
    for subsystem_id in sorted((evidence_ids | reason_ids) - registered_ids):
        drift.append(f"{subsystem_id}: manifested but not registered")
    for subsystem_id in sorted(registered_ids - (evidence_ids | reason_ids)):
        drift.append(f"{subsystem_id}: no local evidence and no declared reason")
    for subsystem_id in sorted(evidence_ids):
        entry = evidence[subsystem_id]
        for relative in [*entry.get("modules", ()), *entry.get("tests", ())]:
            if not _path_exists(root, str(relative)):
                drift.append(f"{subsystem_id}: evidence path missing: {relative}")
    for subsystem_id in sorted(reason_ids):
        if not str(reasons[subsystem_id]).strip():
            drift.append(f"{subsystem_id}: registry-only status requires a reason")
    return drift


def audit_realization(
    root: str | Path = ".",
    subsystems: Iterable[Mapping[str, Any]] | None = None,
    evidence: Mapping[str, Mapping[str, Sequence[str]]] | None = None,
    reasons: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Compute deterministic realization status for every registered subsystem."""
    base = Path(root).resolve()
    registered = list(subsystems) if subsystems is not None else _registered_subsystems()
    manifest = _normalize_evidence(evidence if evidence is not None else EVIDENCE)
    reason_map = dict(reasons if reasons is not None else REGISTRY_ONLY_REASONS)

    seen: set[str] = set()
    rows_input: list[Mapping[str, Any]] = []
    for item in registered:
        if not isinstance(item, Mapping):
            raise ValueError("subsystem records must be objects")
        subsystem_id = str(item.get("id") or "").strip().lower()
        if not subsystem_id:
            raise ValueError("subsystem id is required")
        if subsystem_id in seen:
            raise ValueError(f"duplicate subsystem id: {subsystem_id}")
        seen.add(subsystem_id)
        rows_input.append(item)

    rows: list[dict[str, Any]] = []
    for item in sorted(rows_input, key=lambda row: str(row.get("id") or "")):
        subsystem_id = str(item["id"]).strip().lower()
        entry = manifest.get(subsystem_id)
        if entry:
            status = REFERENCED
            implementation_paths = entry["modules"]
            test_paths = entry["tests"]
            reason = ""
        elif subsystem_id in reason_map:
            status = REGISTRY_ONLY
            implementation_paths = []
            test_paths = []
            reason = str(reason_map[subsystem_id])
        else:
            status = UNEXPLAINED
            implementation_paths = []
            test_paths = []
            reason = ""
        rows.append(
            {
                "id": subsystem_id,
                "title": str(item.get("title") or subsystem_id),
                "owner": str(item.get("owner") or ""),
                "status": status,
                "implementation_paths": implementation_paths,
                "test_paths": test_paths,
                "test_evidence": bool(test_paths),
                "reason": reason,
            }
        )

    counts = {
        "referenced": sum(1 for row in rows if row["status"] == REFERENCED),
        "registry_only": sum(1 for row in rows if row["status"] == REGISTRY_ONLY),
        "unexplained": sum(1 for row in rows if row["status"] == UNEXPLAINED),
        "referenced_without_test": sum(
            1 for row in rows if row["status"] == REFERENCED and not row["test_paths"]
        ),
    }
    payload = {
        "schema_version": SCHEMA_VERSION,
        "subsystem_count": len(rows),
        "counts": counts,
        "rows": rows,
        "execution_authorized": False,
        "production_decision_authorized": False,
        "rule": (
            "Registration is not implementation; REFERENCED requires reviewed local "
            "module evidence, REGISTRY_ONLY requires an explicit reason, UNEXPLAINED "
            "fails the check."
        ),
    }
    payload["audit_sha256"] = _sha256(payload)
    return payload


def check_realization(
    root: str | Path = ".",
    evidence: Mapping[str, Mapping[str, Sequence[str]]] | None = None,
    reasons: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    audit = audit_realization(root, evidence=evidence, reasons=reasons)
    registered_ids = {str(row["id"]) for row in audit["rows"]}
    manifest = evidence if evidence is not None else EVIDENCE
    reason_map = reasons if reasons is not None else REGISTRY_ONLY_REASONS
    drift = _manifest_drift(Path(root).resolve(), registered_ids, manifest, reason_map)
    for row in audit["rows"]:
        if row["status"] == UNEXPLAINED:
            drift.append(f"{row['id']}: no local evidence and no declared reason")
    return {
        "schema_version": SCHEMA_VERSION,
        "conformant": not drift,
        "subsystem_count": audit["subsystem_count"],
        "counts": audit["counts"],
        "drift": sorted(set(drift)),
        "audit_sha256": audit["audit_sha256"],
    }


def realization_contract() -> dict[str, dict[str, Any]]:
    """Return the committed status map for brain consumers."""
    contract: dict[str, dict[str, Any]] = {}
    for subsystem_id in EVIDENCE:
        entry = EVIDENCE[subsystem_id]
        contract[str(subsystem_id)] = {
            "status": REFERENCED,
            "test_evidence": bool(entry.get("tests")),
            "reason": "",
        }
    for subsystem_id, reason in REGISTRY_ONLY_REASONS.items():
        contract[str(subsystem_id)] = {
            "status": REGISTRY_ONLY,
            "test_evidence": False,
            "reason": str(reason),
        }
    return contract


def realization_summary() -> dict[str, Any]:
    contract = realization_contract()
    statuses = [row["status"] for row in contract.values()]
    return {
        "available": bool(contract),
        "referenced": statuses.count(REFERENCED),
        "registry_only": statuses.count(REGISTRY_ONLY),
        "referenced_without_test": sum(
            1
            for row in contract.values()
            if row["status"] == REFERENCED and not row["test_evidence"]
        ),
        "schema_version": SCHEMA_VERSION,
        "contract_sha256": _sha256(contract),
    }


def render_markdown(audit: Mapping[str, Any]) -> str:
    lines = [
        "# ICARUS subsystem realization",
        "",
        f"- Registered: {audit['subsystem_count']}",
        f"- Referenced: {audit['counts']['referenced']}",
        f"- Registry only: {audit['counts']['registry_only']}",
        f"- Referenced without test evidence: {audit['counts']['referenced_without_test']}",
        f"- Unexplained: {audit['counts']['unexplained']}",
        "",
        "| Subsystem | Status | Tests | Evidence |",
        "| --- | --- | --- | --- |",
    ]
    for row in audit["rows"]:
        tests = "yes" if row["test_paths"] else "no"
        evidence = ", ".join(row["implementation_paths"]) or str(row["reason"])
        lines.append(f"| `{row['id']}` | {row['status']} | {tests} | {evidence} |")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit ICARUS subsystem realization")
    parser.add_argument("--root", default=".")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--markdown", action="store_true")
    args = parser.parse_args(argv)

    if args.check:
        result = check_realization(args.root)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["conformant"] else 1

    audit = audit_realization(args.root)
    if args.markdown:
        print(render_markdown(audit))
    else:
        print(json.dumps(audit, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
