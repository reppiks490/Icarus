"""Deterministic capability index for the *entire* ICARUS federation.

``icarus_engine.system_index`` answers the futures question: which roots exist,
which are structurally executable, and which are safe for broker paper. This
module answers the federation question on top of it: which transport surfaces
exist, what each one exposes, where authority stops, whether the surfaces still
agree with each other, and which truths only live evidence can establish.

The index is compiled from repository sources rather than chat memory. It is
deliberately conservative:

* static declarations are never treated as verified provider, deployment, or
  broker evidence;
* a surface that cannot be read fails closed instead of disappearing;
* every cross-surface contract is checked as an invariant, not a comment;
* the payload is deterministic and integrity-hashed, so drift is visible.

This plane is diagnostic only. It never grants execution authority.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from .system_index import build_system_index, system_index_sha256

SCHEMA_VERSION = "icarus-federation-index-v1"
REPOSITORY = "reppiks490/Icarus"
OWNER_EXECUTION_POLICY = "live_disabled"

# The source of record for every surface. New transport surfaces must be added
# here; the ``surfaces.available`` invariant then fails closed until they are.
SURFACE_SOURCES: tuple[tuple[str, str, str], ...] = (
    ("local-engine", "icarus_engine/server.py", "runtime"),
    ("mobile-gateway", "icarus_mobile_gateway/proxy.py", "transport"),
    ("hosted-edge", "app.py", "hosted"),
    ("paper-bridge", "icarus_bridge/webhook.py", "paper-execution"),
)

AUTHORITY_RANK = {
    "NONE": 0,
    "OBSERVE": 1,
    "RESEARCH": 2,
    "PROPOSE": 3,
    "IMPLEMENT": 4,
    "ASSURE": 5,
    "RELEASE": 6,
}

_GATEWAY_PREFIX_PAIR = re.compile(
    r'\(\s*"(/v1/[^"]+)"\s*,\s*"(/api/[^"]+)"\s*,'
)
_GATEWAY_POST = re.compile(r'if\s+path\s*!=\s*"(/v1/[^"]+)"')
_TRUE_EXECUTION = re.compile(
    r'(?:"execution_authorized"|"live_authorized"|"production_decision_authorized")'
    r"\s*[:=]\s*True"
)


def _canonical_json(value: Mapping[str, Any]) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def federation_index_sha256(index: Mapping[str, Any]) -> str:
    payload = json.loads(json.dumps(dict(index), ensure_ascii=False))
    integrity = payload.get("integrity")
    if isinstance(integrity, dict):
        integrity.pop("sha256", None)
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _source_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read_source(base: Path, relative: str) -> Optional[str]:
    path = base / relative
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _route_kind(path: str) -> str:
    if path.startswith("/admin/"):
        return "admin"
    if path.startswith("/api/") or path in {"/healthz", "/health", "/status/public"}:
        return "api"
    if path.endswith((".js", ".css", ".html")):
        return "asset"
    return "page"


def _string_constants(node: ast.AST, consts: Mapping[str, Any]) -> set[str]:
    """Collect string constants from a literal container or a named literal."""
    if isinstance(node, ast.Name):
        value = consts.get(node.id)
        return set(_string_constants(value, consts)) if value is not None else set()
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        out: set[str] = set()
        for item in node.elts:
            out |= _string_constants(item, consts)
        return out
    if isinstance(node, ast.Dict):
        out = set()
        for key in node.keys:
            if key is not None:
                out |= _string_constants(key, consts)
        return out
    return set()


def _engine_routes(text: str) -> list[dict[str, Any]]:
    """Extract paths tested against ``p.path``, including dict/set dispatch."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    consts: dict[str, ast.AST] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    consts[target.id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.value is not None:
                consts[node.target.id] = node.value

    exact: set[str] = set()
    prefixes: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        left = node.left
        if not (isinstance(left, ast.Attribute) and left.attr == "path"):
            continue
        for op, comparator in zip(node.ops, node.comparators):
            if isinstance(op, ast.Eq):
                exact |= _string_constants(comparator, consts)
            elif isinstance(op, ast.In):
                exact |= _string_constants(comparator, consts)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr != "startswith":
            continue
        receiver = node.func.value
        if not (isinstance(receiver, ast.Attribute) and receiver.attr == "path"):
            continue
        for argument in node.args:
            prefixes |= _string_constants(argument, consts)
    prefixes -= exact
    exact = {path for path in exact if path.startswith("/")}
    prefixes = {path for path in prefixes if path.startswith("/")}
    routes = [
        {
            "method": "GET",
            "path": path,
            "kind": _route_kind(path),
            "mutation_capable": path.startswith("/admin/"),
        }
        for path in exact
    ]
    routes.extend(
        {
            "method": "GET",
            "path": prefix + "*",
            "kind": _route_kind(prefix),
            "mutation_capable": prefix.startswith("/admin/"),
        }
        for prefix in prefixes
    )
    return routes


def _decorated_routes(text: str, *, module: str) -> list[dict[str, Any]]:
    """Return routes declared as ``@<name>.<verb>("path")`` in one module."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    routes: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not decorator.args:
                continue
            func = decorator.func
            if not isinstance(func, ast.Attribute) or not isinstance(func.value, ast.Name):
                continue
            verb = func.attr.upper()
            if verb not in {"GET", "POST", "PUT", "DELETE", "PATCH"}:
                continue
            first = decorator.args[0]
            if not isinstance(first, ast.Constant) or not isinstance(first.value, str):
                continue
            path = first.value
            routes.append(
                {
                    "module": module,
                    "method": verb,
                    "path": path,
                    "kind": _route_kind(path),
                    "mutation_capable": verb != "GET",
                }
            )
    return sorted(routes, key=lambda row: (row["path"], row["method"]))


def _gateway_static_routes(text: str) -> dict[str, dict[str, Any]]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    for node in ast.walk(tree):
        target = None
        value = None
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target, value = node.target.id, node.value
        elif isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if "STATIC_ROUTES" in names:
                target, value = "STATIC_ROUTES", node.value
        if target != "STATIC_ROUTES" or value is None:
            continue
        try:
            raw = ast.literal_eval(value)
        except (ValueError, SyntaxError):
            return {}
        if not isinstance(raw, dict):
            return {}
        out: dict[str, dict[str, Any]] = {}
        for path, entry in raw.items():
            if not isinstance(path, str) or not isinstance(entry, (tuple, list)) or len(entry) < 2:
                continue
            out[path] = {"upstream": str(entry[0]), "authenticated": bool(entry[1])}
        return dict(sorted(out.items()))
    return {}


def _gateway_prefix_routes(text: str) -> dict[str, str]:
    pairs = _GATEWAY_PREFIX_PAIR.findall(text)
    return {public: upstream for public, upstream in sorted(set(pairs))}


def _gateway_mobile_post_paths(text: str) -> list[str]:
    marker = "def mobile_post"
    if marker not in text:
        return []
    tail = text.split(marker, 1)[1]
    # Bound the scan to the function body before the next top-level method.
    end = tail.find("\n    def ")
    body = tail if end < 0 else tail[:end]
    return sorted(set(_GATEWAY_POST.findall(body)))


def _surface_routes(
    surface_id: str, text: Optional[str]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return (routes, contract) for one surface. Missing sources fail closed."""
    contract: dict[str, Any] = {}
    if text is None:
        return [], contract
    if surface_id == "local-engine":
        routes = _engine_routes(text)
        contract = {
            "route_model": "path-equality-dispatch",
            "admin_prefix": "/admin/",
            "admin_requires_auth": text.count("_require_admin") > 0 or "admin_token" in text,
        }
        return routes, contract
    if surface_id == "mobile-gateway":
        static = _gateway_static_routes(text)
        prefixes = _gateway_prefix_routes(text)
        posts = _gateway_mobile_post_paths(text)
        routes = [
            {
                "method": "GET",
                "path": public,
                "kind": _route_kind(public),
                "mutation_capable": False,
                "upstream": entry["upstream"],
                "authenticated": entry["authenticated"],
            }
            for public, entry in static.items()
        ]
        routes.extend(
            {
                "method": "GET",
                "path": public + "*",
                "kind": _route_kind(public),
                "mutation_capable": False,
                "upstream": upstream + "*",
                "authenticated": False,
            }
            for public, upstream in prefixes.items()
        )
        routes.extend(
            {
                "method": "POST",
                "path": path,
                "kind": _route_kind(path),
                "mutation_capable": True,
                "upstream": "/admin/backtest",
                "authenticated": True,
            }
            for path in posts
        )
        contract = {
            "route_model": "curated-allowlist",
            "static_routes": len(static),
            "prefix_routes": len(prefixes),
            "post_routes": posts,
            "upstream_targets": sorted(
                {entry["upstream"] for entry in static.values()} | set(prefixes.values())
            ),
        }
        return sorted(routes, key=lambda row: (row["path"], row["method"])), contract
    routes = _decorated_routes(text, module=surface_id)
    contract = {
        "route_model": "decorator",
        "post_routes": [row["path"] for row in routes if row["method"] == "POST"],
    }
    return routes, contract


def _system_assets() -> dict[str, Any]:
    index = build_system_index()
    return {
        "schema_version": index["schema_version"],
        "owner_policy": index["owner_policy"],
        "counts": index["counts"],
        "integrity_sha256": index["integrity"]["sha256"],
        "recomputed_sha256": system_index_sha256(index),
    }


def _federation_mesh(base: Path) -> dict[str, Any]:
    path = base / "integration" / "ICARUS_MESH.json"
    try:
        mesh = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {"available": False, "nodes": [], "lanes": [], "policy": {}}
    nodes = []
    for node in mesh.get("nodes", []):
        if not isinstance(node, dict):
            continue
        nodes.append(
            {
                "id": str(node.get("id", "")),
                "repository": str(node.get("repository", "")),
                "role": str(node.get("role", "")),
                "status": str(node.get("status", "")),
                "authority_ceiling": str(node.get("authority_ceiling") or "NONE"),
                "cross_repository_execution_authorized": (
                    node.get("cross_repository_execution_authorized") is True
                ),
            }
        )
    lanes = []
    for lane in mesh.get("lanes", []):
        if not isinstance(lane, dict):
            continue
        lanes.append(
            {
                "id": str(lane.get("id", "")),
                "from": str(lane.get("from", "")),
                "to": str(lane.get("to", "")),
                "max_authority": str(lane.get("max_authority") or "NONE"),
                "requires_explicit_owner_authorization": (
                    lane.get("requires_explicit_owner_authorization") is True
                ),
            }
        )
    return {
        "available": True,
        "mesh_id": str(mesh.get("mesh_id", "")),
        "canonical_repository": str(mesh.get("canonical_repository", "")),
        "policy": mesh.get("policy") if isinstance(mesh.get("policy"), dict) else {},
        "nodes": sorted(nodes, key=lambda row: row["id"]),
        # Lane order is the declared flow order; sorting would hide a backwards
        # authority transition, so it is preserved exactly as published.
        "lanes": lanes,
    }


def _invariant(
    invariant_id: str,
    ok: bool,
    detail: str,
    *,
    evidence: str,
    gap_owner: str,
) -> dict[str, Any]:
    return {
        "id": invariant_id,
        "ok": bool(ok),
        "detail": detail,
        "evidence": evidence,
        "gap_owner": gap_owner,
    }


def _import_roots(text: str) -> set[str]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def _surface_texts(base: Path) -> dict[str, Optional[str]]:
    return {surface_id: _read_source(base, relative) for surface_id, relative, _ in SURFACE_SOURCES}


def _build_invariants(
    *,
    texts: Mapping[str, Optional[str]],
    surfaces: Mapping[str, Mapping[str, Any]],
    assets: Mapping[str, Any],
    mesh: Mapping[str, Any],
) -> list[dict[str, Any]]:
    invariants: list[dict[str, Any]] = []

    missing = sorted(surface_id for surface_id, text in texts.items() if text is None)
    invariants.append(
        _invariant(
            "surfaces.sources_available",
            not missing,
            "all declared surface sources are readable"
            if not missing
            else "unreadable surface sources: " + ", ".join(missing),
            evidence="icarus_engine/federation_index.py:SURFACE_SOURCES",
            gap_owner="federation",
        )
    )

    edge_routes = list(surfaces.get("hosted-edge", {}).get("routes", []))
    edge_mutations = [row for row in edge_routes if row.get("method") != "GET"]
    invariants.append(
        _invariant(
            "edge.read_only",
            bool(edge_routes) and not edge_mutations,
            f"{len(edge_routes)} edge routes, {len(edge_mutations)} non-GET"
            if edge_routes
            else "no edge routes discovered",
            evidence="app.py",
            gap_owner="hosted-edge",
        )
    )

    edge_text = texts.get("hosted-edge") or ""
    edge_authority_false = (
        '"execution_authorized": False' in edge_text
        and '"production_decision_authorized": False' in edge_text
    )
    invariants.append(
        _invariant(
            "edge.authority_flags_false",
            edge_authority_false,
            "edge declares execution_authorized=false and production_decision_authorized=false"
            if edge_authority_false
            else "edge authority flags are missing or not literal false",
            evidence="app.py:AUTHORITY",
            gap_owner="hosted-edge",
        )
    )

    gateway = surfaces.get("mobile-gateway", {})
    gateway_contract = gateway.get("contract", {})
    post_routes = list(gateway_contract.get("post_routes") or [])
    allowed_posts = {"/v1/backtest"}
    invariants.append(
        _invariant(
            "gateway.trade_mutations_blocked",
            bool(post_routes) and set(post_routes) <= allowed_posts,
            f"gateway POST routes: {post_routes}" if post_routes else "no gateway POST routes discovered",
            evidence="icarus_mobile_gateway/proxy.py",
            gap_owner="mobile-gateway",
        )
    )

    engine_paths = {
        row["path"]
        for row in surfaces.get("local-engine", {}).get("routes", [])
        if not str(row["path"]).endswith("*")
    }
    engine_prefixes = tuple(
        str(row["path"])[:-1]
        for row in surfaces.get("local-engine", {}).get("routes", [])
        if str(row["path"]).endswith("*")
    )
    upstream_targets = list(gateway_contract.get("upstream_targets") or [])
    unresolved = []
    for target in upstream_targets:
        bare = target[:-1] if target.endswith("*") else target
        if bare in engine_paths:
            continue
        if any(bare.startswith(prefix) for prefix in engine_prefixes):
            continue
        unresolved.append(target)
    invariants.append(
        _invariant(
            "gateway.upstream_parity",
            bool(upstream_targets) and not unresolved,
            f"{len(upstream_targets)} upstream targets resolved against the engine"
            if upstream_targets and not unresolved
            else "unresolved gateway upstream targets: " + ", ".join(unresolved or ["<none declared>"]),
            evidence="icarus_mobile_gateway/proxy.py -> icarus_engine/server.py",
            gap_owner="mobile-gateway",
        )
    )

    bridge_text = texts.get("paper-bridge") or ""
    bridge_routes = list(surfaces.get("paper-bridge", {}).get("routes", []))
    bridge_post = [row for row in bridge_routes if row.get("method") == "POST"]
    webhook_guarded = (
        "/webhook" in {row["path"] for row in bridge_post}
        and "webhook_secret" in bridge_text
        and "expected_secret=cfg.webhook_secret" in bridge_text
    )
    invariants.append(
        _invariant(
            "bridge.webhook_requires_secret",
            webhook_guarded,
            "paper bridge exposes POST /webhook and validates cfg.webhook_secret"
            if webhook_guarded
            else "paper bridge webhook route or webhook-secret validation is missing",
            evidence="icarus_bridge/webhook.py",
            gap_owner="paper-bridge",
        )
    )

    live_tradeable = int(assets.get("counts", {}).get("live_tradeable", -1))
    policy = str(assets.get("owner_policy", {}).get("live_execution", ""))
    invariants.append(
        _invariant(
            "assets.execution_disabled",
            live_tradeable == 0 and policy == "disabled",
            f"live_tradeable={live_tradeable}, owner policy={policy or '<missing>'}",
            evidence="icarus_engine/system_index.py",
            gap_owner="assets",
        )
    )

    roots = int(assets.get("counts", {}).get("futures_roots", 0))
    qualified = int(assets.get("counts", {}).get("structural_execution_qualified", 0))
    invariants.append(
        _invariant(
            "assets.capability_graph_complete",
            roots == 32 and qualified > 0,
            f"{roots} futures roots indexed, {qualified} structurally execution-qualified",
            evidence="icarus_engine/futures_catalog.py",
            gap_owner="assets",
        )
    )

    digest_ok = str(assets.get("integrity_sha256")) == str(assets.get("recomputed_sha256"))
    invariants.append(
        _invariant(
            "assets.integrity_digest",
            digest_ok,
            "asset index digest recomputes exactly"
            if digest_ok
            else "asset index digest does not recompute",
            evidence="icarus_engine/system_index.py",
            gap_owner="assets",
        )
    )

    nodes = list(mesh.get("nodes") or [])
    cross_repo = [
        node["id"] for node in nodes if node.get("cross_repository_execution_authorized") is True
    ]
    invariants.append(
        _invariant(
            "federation.execution_stays_local",
            bool(nodes) and not cross_repo,
            f"{len(nodes)} federation nodes, none carry cross-repository execution authority"
            if nodes and not cross_repo
            else "cross-repository execution claimed by: " + ", ".join(cross_repo or ["<no mesh nodes>"]),
            evidence="integration/ICARUS_MESH.json",
            gap_owner="federation",
        )
    )

    lanes = list(mesh.get("lanes") or [])
    lane_ranks = [AUTHORITY_RANK.get(str(lane.get("max_authority")), -1) for lane in lanes]
    monotonic = bool(lanes) and all(
        later >= earlier for earlier, later in zip(lane_ranks, lane_ranks[1:])
    )
    release_gated = all(
        lane.get("requires_explicit_owner_authorization") is True
        for lane in lanes
        if lane.get("max_authority") == "RELEASE"
    )
    invariants.append(
        _invariant(
            "federation.authority_monotonic",
            monotonic and release_gated,
            f"{len(lanes)} lanes ordered non-decreasing by authority; release lane explicitly gated"
            if monotonic and release_gated
            else "federation lanes increase out of order or release is not owner-gated",
            evidence="integration/ICARUS_MESH.json",
            gap_owner="federation",
        )
    )

    isolated_planes = ("hosted-edge", "mobile-gateway")
    execution_imports = {
        "icarus_bridge",
        "icarus_engine",
        "ibapi",
        "alpaca_trade_api",
        "alpaca",
    }
    reachable = sorted(
        surface_id
        for surface_id in isolated_planes
        if _import_roots(texts.get(surface_id) or "") & execution_imports
    )
    invariants.append(
        _invariant(
            "transport.no_execution_imports",
            not reachable,
            "hosted edge and mobile gateway import no broker or runtime execution modules"
            if not reachable
            else "execution modules imported by: " + ", ".join(reachable),
            evidence="app.py, icarus_mobile_gateway/proxy.py",
            gap_owner="authority",
        )
    )

    surface_texts = [text for text in texts.values() if text]
    true_flags = sorted(
        relative
        for surface_id, relative, _ in SURFACE_SOURCES
        if (texts.get(surface_id) or "") and _TRUE_EXECUTION.search(texts[surface_id] or "")
    )
    invariants.append(
        _invariant(
            "authority.no_true_execution_literals",
            not true_flags,
            f"scanned {len(surface_texts)} surface sources; no literal True execution authority"
            if not true_flags
            else "literal True execution authority in: " + ", ".join(true_flags),
            evidence="surface sources",
            gap_owner="authority",
        )
    )
    return invariants


def _evidence_requirements() -> list[dict[str, str]]:
    """Truths that static repository inspection cannot establish."""
    return [
        {
            "id": "edge.deployment_identity",
            "requirement": "Hosted edge commit, environment, and HTTP state must come from the deployment provider.",
            "evidence_path": "docs/VERCEL_OPERATIONS.md",
        },
        {
            "id": "engine.runtime_warmth",
            "requirement": "A live engine health observation is required before claiming warm assets or uptime.",
            "evidence_path": "tools/vercel_edge_verify.py",
        },
        {
            "id": "provider.freshness",
            "requirement": "Provider access, entitlement, and freshness require provider evidence, not configuration.",
            "evidence_path": "docs/AI_DATA_ACCESS.md",
        },
        {
            "id": "broker.paper_reconciliation",
            "requirement": "Broker-paper eligibility requires exact contract readback and reconciliation receipts.",
            "evidence_path": "icarus_engine/system_index.py",
        },
        {
            "id": "coordination.leases",
            "requirement": "Path reservations and session state live in the coordination bus, not in this repository.",
            "evidence_path": "reppiks490/icarus-owner-actions:coordination/ACTIVE.md",
        },
    ]


def build_federation_index(*, root: Optional[str | Path] = None) -> dict[str, Any]:
    """Compile the whole-federation capability index. Deterministic, read-only."""
    base = Path(root).resolve() if root is not None else Path(__file__).resolve().parent.parent
    texts = _surface_texts(base)
    surfaces: dict[str, Any] = {}
    for surface_id, relative, kind in SURFACE_SOURCES:
        text = texts.get(surface_id)
        routes, contract = _surface_routes(surface_id, text)
        surfaces[surface_id] = {
            "kind": kind,
            "entrypoint": relative,
            "available": text is not None,
            "source_sha256": _source_sha256(text) if text is not None else None,
            "routes": routes,
            "route_count": len(routes),
            "mutation_route_count": sum(1 for row in routes if row.get("mutation_capable")),
            "contract": contract,
        }

    assets = _system_assets()
    mesh = _federation_mesh(base)
    invariants = _build_invariants(
        texts=texts, surfaces=surfaces, assets=assets, mesh=mesh
    )
    failures = [row for row in invariants if not row["ok"]]
    gaps = [
        {
            "id": row["id"],
            "owner": row["gap_owner"],
            "detail": row["detail"],
            "evidence": row["evidence"],
        }
        for row in failures
    ]

    route_total = sum(surface["route_count"] for surface in surfaces.values())
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "repository": REPOSITORY,
        "owner_policy": {
            "live_execution": OWNER_EXECUTION_POLICY,
            "research": "allowed",
            "replay": "allowed",
            "simulated_paper": "allowed",
            "broker_paper": "qualification_required",
        },
        "surfaces": surfaces,
        "assets": {
            "schema_version": assets["schema_version"],
            "owner_policy": assets["owner_policy"],
            "counts": assets["counts"],
            "integrity_sha256": assets["integrity_sha256"],
        },
        "federation": mesh,
        "invariants": invariants,
        "gaps": gaps,
        "evidence_requirements": _evidence_requirements(),
        "counts": {
            "surfaces": len(surfaces),
            "surfaces_available": sum(1 for surface in surfaces.values() if surface["available"]),
            "routes": route_total,
            "mutation_capable_routes": sum(
                surface["mutation_route_count"] for surface in surfaces.values()
            ),
            "federation_nodes": len(mesh.get("nodes") or []),
            "federation_lanes": len(mesh.get("lanes") or []),
            "futures_roots": int(assets["counts"].get("futures_roots", 0)),
            "invariants": len(invariants),
            "invariant_failures": len(failures),
            "evidence_requirements": len(_evidence_requirements()),
        },
        "status": "conformant" if not failures else "drift",
        "integrity": {"algorithm": "sha256"},
    }
    result["integrity"]["sha256"] = federation_index_sha256(result)
    return result


def federation_index_violations(index: Mapping[str, Any]) -> list[str]:
    """Return every integrity or invariant violation in an index payload."""
    violations: list[str] = []
    integrity = index.get("integrity")
    expected = integrity.get("sha256") if isinstance(integrity, dict) else None
    actual = federation_index_sha256(index)
    if not expected or expected != actual:
        violations.append("integrity digest does not match the payload")
    for row in index.get("invariants") or []:
        if not isinstance(row, dict) or row.get("ok") is not True:
            invariant_id = row.get("id") if isinstance(row, dict) else "<malformed>"
            violations.append(f"invariant failed: {invariant_id}")
    return violations


def federation_index_json(index: Optional[Mapping[str, Any]] = None) -> str:
    data = dict(index or build_federation_index())
    return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def federation_index_markdown(index: Optional[Mapping[str, Any]] = None) -> str:
    data = dict(index or build_federation_index())
    lines = [
        "# ICARUS Federation Index",
        "",
        f"Schema: `{data['schema_version']}`",
        f"Status: **{data['status']}**",
        "",
        "Live execution: DISABLED",
        "",
        "## Transport surfaces",
        "",
        "| Surface | Kind | Routes | Mutation-capable | Source SHA-256 |",
        "|---|---|---:|---:|---|",
    ]
    for surface_id in sorted(data["surfaces"]):
        surface = data["surfaces"][surface_id]
        digest = (surface.get("source_sha256") or "unavailable")[:12]
        lines.append(
            f"| `{surface_id}` | {surface['kind']} | {surface['route_count']} | "
            f"{surface['mutation_route_count']} | `{digest}` |"
        )

    assets = data["assets"]["counts"]
    lines.extend(
        [
            "",
            "## Asset graph",
            "",
            f"Futures roots: {assets.get('futures_roots', 0)} · "
            f"runtime admitted: {assets.get('runtime_admitted', 0)} · "
            f"structurally execution-qualified: {assets.get('structural_execution_qualified', 0)} · "
            f"broker-paper tradeable: {assets.get('broker_paper_tradeable', 0)} · "
            f"live tradeable: {assets.get('live_tradeable', 0)}",
        ]
    )

    lines.extend(
        [
            "",
            "## Federation mesh",
            "",
            "| Node | Repository | Role | Ceiling | Cross-repo execution |",
            "|---|---|---|---|---|",
        ]
    )
    for node in data["federation"].get("nodes") or []:
        lines.append(
            f"| `{node['id']}` | `{node['repository']}` | {node['role']} | "
            f"{node['authority_ceiling']} | {'yes' if node['cross_repository_execution_authorized'] else 'no'} |"
        )

    lines.extend(["", "## Invariants", "", "| Invariant | Result | Detail |", "|---|---|---|"])
    for row in data["invariants"]:
        detail = str(row["detail"]).replace("|", "\\|")
        lines.append(f"| `{row['id']}` | {'PASS' if row['ok'] else 'FAIL'} | {detail} |")

    lines.extend(["", "## Evidence still required", ""])
    for item in data["evidence_requirements"]:
        lines.append(f"- **{item['id']}** — {item['requirement']} (`{item['evidence_path']}`)")

    lines.extend(["", f"Integrity SHA-256: `{data['integrity']['sha256']}`", ""])
    return "\n".join(lines)


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m icarus_engine.federation_index",
        description="Compile the deterministic whole-federation capability index.",
    )
    parser.add_argument("--json", action="store_true", help="emit canonical JSON")
    parser.add_argument("--markdown", action="store_true", help="emit the Markdown projection")
    parser.add_argument("--check", action="store_true", help="exit 1 on drift or integrity failure")
    parser.add_argument("--output", help="write the selected projection to a file")
    args = parser.parse_args(list(argv) if argv is not None else None)

    index = build_federation_index()
    if args.markdown:
        rendered = federation_index_markdown(index)
    else:
        rendered = federation_index_json(index)

    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)

    if args.check:
        violations = federation_index_violations(index)
        if violations:
            for violation in violations:
                sys.stderr.write(f"FEDERATION DRIFT: {violation}\n")
            return 1
        sys.stderr.write(
            f"federation index conformant: {index['counts']['surfaces']} surfaces, "
            f"{index['counts']['routes']} routes, {index['counts']['invariants']} invariants\n"
        )
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entrypoint
    raise SystemExit(main())
