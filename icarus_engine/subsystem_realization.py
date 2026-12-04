"""Whole-fabric realization contract for the ICARUS adaptive brain.

The adaptive brain registers *research* subsystems. Registration is a claim about
the research fabric, not evidence that a local implementation or test exists.
This module makes that distinction explicit, deterministic and CI-checkable.

Statuses per registered subsystem:

``REFERENCED``
    At least one local module references the subsystem, or an explicit override
    names its canonical module(s) and tests. A reference is not proof of a
    complete implementation, so test evidence is recorded separately.

``REGISTRY_ONLY``
    No local module/test evidence exists; the declaration is recorded with a
    reason and remains research-only. Federated implementation is not claimed.

``UNEXPLAINED``
    Registered with neither local evidence nor a declared reason. This is drift
    and fails ``--check``.

Nothing here grants execution or production-decision authority.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

SCHEMA_VERSION = "icarus-subsystem-realization-v1"
BASELINE_SCHEMA_VERSION = "icarus-subsystem-realization-baseline-v1"
BASELINE_NAME = "subsystem_realization_baseline.json"

REFERENCED = "REFERENCED"
REGISTRY_ONLY = "REGISTRY_ONLY"
UNEXPLAINED = "UNEXPLAINED"

_EXCLUDED_IMPLEMENTATION_FILES = frozenset(
    {"brain.py", "brain_sync.py", "subsystem_realization.py"}
)
_MAX_EVIDENCE_PATHS = 8

# Subsystems whose ids do not appear verbatim in their implementation. These are
# deliberately explicit: a reviewer must be able to see why the mapping is valid.
LOCAL_OVERRIDES: Mapping[str, Mapping[str, Sequence[str]]] = {
    "apex-omega": {
        "modules": ("icarus_engine/apex",),
        "tests": ("tests_engine/test_apex_kernel.py",),
    },
    "capability-orchestrator": {
        "modules": ("icarus_engine/ascendancy/capabilities.py",),
        "tests": ("tests_engine/test_ascendancy_capabilities.py",),
    },
}

# Declarations with no local realization. These remain part of the research
# fabric and must not be presented as implemented modules.
REGISTRY_ONLY_REASONS: Mapping[str, str] = {
    "athena": (
        "Declared supervisory world-state agent. No local module or test realizes "
        "it in this repository; federated evidence would be required before "
        "claiming a runtime implementation."
    ),
    "helios-prime": (
        "Declared cross-system integration agent. No local module or test realizes "
        "it in this repository; integration work lives outside this tree."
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


def _tokens(subsystem_id: str) -> tuple[str, ...]:
    lowered = subsystem_id.strip().lower()
    return tuple(sorted({lowered, lowered.replace("-", "_"), lowered.replace("-", "")}))


def _pattern(token: str) -> re.Pattern[str]:
    # Treat underscores and hyphens as token separators, but never match inside a
    # larger alphanumeric word ("ml" must not match "html").
    return re.compile(r"(?<![a-z0-9])" + re.escape(token) + r"(?![a-z0-9])")


def _relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _python_files(
    directory: Path, excluded: frozenset[str] = _EXCLUDED_IMPLEMENTATION_FILES
) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(
        path
        for path in directory.rglob("*.py")
        if "__pycache__" not in path.parts and path.name not in excluded
    )


@lru_cache(maxsize=4096)
def _read_lower(path: str) -> str:
    return Path(path).read_text(encoding="utf-8", errors="ignore").lower()


def _token_index(
    items: Iterable[Mapping[str, Any]],
) -> tuple[dict[str, set[str]], re.Pattern[str]]:
    token_map: dict[str, set[str]] = {}
    for item in items:
        subsystem_id = str(item.get("id") or "").strip().lower()
        for token in _tokens(subsystem_id):
            token_map.setdefault(token, set()).add(subsystem_id)
    alternation = "|".join(
        re.escape(token) for token in sorted(token_map, key=lambda token: (-len(token), token))
    )
    return token_map, re.compile(r"(?<![a-z0-9])(" + alternation + r")(?![a-z0-9])")


def _scan(
    directory: Path,
    base: Path,
    token_map: Mapping[str, set[str]],
    token_pattern: re.Pattern[str],
    excluded: frozenset[str] = _EXCLUDED_IMPLEMENTATION_FILES,
) -> dict[str, list[str]]:
    hits: dict[str, list[str]] = {}
    for path in _python_files(directory, excluded):
        for token in set(token_pattern.findall(_read_lower(str(path)))):
            for subsystem_id in token_map.get(token, ()):
                hits.setdefault(subsystem_id, []).append(_relative(path, base))
    return {subsystem_id: sorted(set(paths)) for subsystem_id, paths in hits.items()}


def _path_evidence(root: Path, relative: str) -> bool:
    path = root / relative
    if path.is_file():
        return path.suffix == ".py"
    if path.is_dir():
        return any(child.suffix == ".py" for child in path.rglob("*.py"))
    return False


def _registered_subsystems() -> list[Mapping[str, Any]]:
    from .brain import SUBSYSTEMS

    return list(SUBSYSTEMS)


def audit_realization(
    root: str | Path = ".",
    subsystems: Iterable[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute deterministic realization status for every registered subsystem."""
    base = Path(root).resolve()
    registered = list(subsystems) if subsystems is not None else _registered_subsystems()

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

    token_map, token_pattern = _token_index(rows_input)
    implementation_hits = _scan(base / "icarus_engine", base, token_map, token_pattern)
    test_hits = _scan(
        base / "tests_engine", base, token_map, token_pattern, excluded=frozenset()
    )

    rows: list[dict[str, Any]] = []
    for item in sorted(rows_input, key=lambda row: str(row.get("id") or "")):
        subsystem_id = str(item["id"]).strip().lower()
        override = LOCAL_OVERRIDES.get(subsystem_id) or {}
        override_modules = [str(value) for value in override.get("modules", ())]
        override_tests = [str(value) for value in override.get("tests", ())]
        module_exists = any(_path_evidence(base, value) for value in override_modules)

        matched_modules = implementation_hits.get(subsystem_id, [])
        matched_tests = test_hits.get(subsystem_id, [])

        if override_modules:
            implementation_paths = sorted(set(override_modules)) if module_exists else []
            test_paths = sorted(set(override_tests)) if any(
                (base / value).exists() for value in override_tests
            ) else []
        else:
            implementation_paths = matched_modules
            test_paths = matched_tests

        if implementation_paths:
            status = REFERENCED
            reason = "explicit local override" if override_modules else ""
        elif subsystem_id in REGISTRY_ONLY_REASONS:
            status = REGISTRY_ONLY
            reason = REGISTRY_ONLY_REASONS[subsystem_id]
        else:
            status = UNEXPLAINED
            reason = ""

        rows.append(
            {
                "id": subsystem_id,
                "title": str(item.get("title") or subsystem_id),
                "owner": str(item.get("owner") or ""),
                "status": status,
                "implementation_paths": implementation_paths[:_MAX_EVIDENCE_PATHS],
                "test_paths": test_paths[:_MAX_EVIDENCE_PATHS],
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
            "Registration is not implementation; REFERENCED requires a local "
            "module reference, REGISTRY_ONLY requires an explicit reason, "
            "UNEXPLAINED fails the check."
        ),
    }
    payload["audit_sha256"] = _sha256(payload)
    return payload


def build_baseline(audit: Mapping[str, Any]) -> dict[str, Any]:
    rows = audit.get("rows")
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        raise ValueError("audit rows must be a list")
    statuses: dict[str, str] = {}
    reasons: dict[str, str] = {}
    test_evidence: dict[str, bool] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("audit row must be an object")
        subsystem_id = str(row.get("id") or "")
        status = str(row.get("status") or "")
        if not subsystem_id or status not in {REFERENCED, REGISTRY_ONLY, UNEXPLAINED}:
            raise ValueError("invalid audit row")
        statuses[subsystem_id] = status
        test_evidence[subsystem_id] = bool(row.get("test_evidence"))
        if status == REGISTRY_ONLY:
            reasons[subsystem_id] = str(row.get("reason") or "")
    return {
        "schema_version": BASELINE_SCHEMA_VERSION,
        "subsystem_count": int(audit.get("subsystem_count") or 0),
        "statuses": dict(sorted(statuses.items())),
        "test_evidence": dict(sorted(test_evidence.items())),
        "registry_only_reasons": dict(sorted(reasons.items())),
    }


def baseline_path() -> Path:
    return Path(__file__).with_name(BASELINE_NAME)


def load_baseline(path: str | Path | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else baseline_path()
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("schema_version") != BASELINE_SCHEMA_VERSION:
        raise ValueError("unsupported realization baseline")
    statuses = raw.get("statuses")
    if not isinstance(statuses, dict) or not statuses:
        raise ValueError("realization baseline has no statuses")
    return raw


def check_realization(
    root: str | Path = ".",
    baseline: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    audit = audit_realization(root)
    base = dict(baseline) if baseline is not None else load_baseline()
    expected = dict(base.get("statuses") or {})
    expected_tests = dict(base.get("test_evidence") or {})
    drift: list[str] = []

    if int(base.get("subsystem_count") or 0) != audit["subsystem_count"]:
        drift.append(
            f"registered subsystem count changed: baseline {base.get('subsystem_count')} "
            f"!= live {audit['subsystem_count']}"
        )
    live_ids = {str(row["id"]) for row in audit["rows"]}
    for missing in sorted(set(expected) - live_ids):
        drift.append(f"baseline subsystem missing from registry: {missing}")
    for added in sorted(live_ids - set(expected)):
        drift.append(f"registered subsystem missing from baseline: {added}")

    for row in audit["rows"]:
        subsystem_id = str(row["id"])
        wanted = expected.get(subsystem_id)
        if wanted is not None and wanted != row["status"]:
            drift.append(
                f"{subsystem_id}: realization changed from {wanted} to {row['status']}"
            )
        if subsystem_id in expected_tests and bool(expected_tests[subsystem_id]) != bool(row["test_evidence"]):
            drift.append(
                f"{subsystem_id}: test evidence changed from "
                f"{bool(expected_tests[subsystem_id])} to {bool(row['test_evidence'])}"
            )
        if row["status"] == UNEXPLAINED:
            drift.append(f"{subsystem_id}: no local evidence and no declared reason")
        if row["status"] == REGISTRY_ONLY and not str(row["reason"]).strip():
            drift.append(f"{subsystem_id}: registry-only status requires a reason")

    return {
        "schema_version": SCHEMA_VERSION,
        "conformant": not drift,
        "subsystem_count": audit["subsystem_count"],
        "counts": audit["counts"],
        "drift": sorted(drift),
        "audit_sha256": audit["audit_sha256"],
    }


_CONTRACT: dict[str, dict[str, str]] | None = None


def realization_contract() -> dict[str, dict[str, str]]:
    """Return the committed status map for brain consumers.

    A missing or invalid baseline degrades to an empty contract; the brain then
    shows ``UNVERIFIED`` rather than inventing a realization claim.
    """
    global _CONTRACT
    if _CONTRACT is not None:
        return _CONTRACT
    try:
        base = load_baseline()
    except (OSError, ValueError):
        _CONTRACT = {}
        return _CONTRACT
    reasons = dict(base.get("registry_only_reasons") or {})
    statuses = dict(base.get("statuses") or {})
    tests = dict(base.get("test_evidence") or {})
    _CONTRACT = {
        str(subsystem_id): {
            "status": str(status),
            "test_evidence": bool(tests.get(subsystem_id)),
            "reason": str(reasons.get(subsystem_id) or ""),
        }
        for subsystem_id, status in statuses.items()
    }
    return _CONTRACT


def realization_summary() -> dict[str, Any]:
    contract = realization_contract()
    if not contract:
        return {
            "available": False,
            "referenced": 0,
            "registry_only": 0,
            "schema_version": SCHEMA_VERSION,
        }
    statuses = sorted(row["status"] for row in contract.values())
    return {
        "available": True,
        "referenced": statuses.count(REFERENCED),
        "registry_only": statuses.count(REGISTRY_ONLY),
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
        f"- Unexplained: {audit['counts']['unexplained']}",
        "",
        "| Subsystem | Status | Tests | Reason |",
        "| --- | --- | --- | --- |",
    ]
    for row in audit["rows"]:
        tests = "yes" if row["test_paths"] else "no"
        reason = str(row["reason"]).replace("|", "/")
        lines.append(f"| `{row['id']}` | {row['status']} | {tests} | {reason} |")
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
