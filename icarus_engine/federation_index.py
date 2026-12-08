"""Deterministic capability index for the transport, asset, and mesh planes of ICARUS.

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
* high-value route, tool, node, and lane inventories are pinned, so silent
  coverage loss is drift rather than a smaller "conformant" report;
* execution-authority literals are detected with an AST, so quote style and
  keyword arguments cannot hide them;
* the payload is deterministic and integrity-hashed, so any change is visible.

It does not compile the research/Brain, provider-data, dashboard, or
coordination-bus planes. Those remain explicit evidence requirements with their
canonical evidence paths; a conformant index is a structural baseline, not
whole-system readiness.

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

# Every transport plane, including the real mobile HTTP server and the bridge MCP
# control surface. A new plane must be added here; otherwise it is invisible to
# the contract and the sources-available invariant cannot vouch for it.
SURFACE_SOURCES: tuple[tuple[str, str, str], ...] = (
    ("local-engine", "icarus_engine/server.py", "runtime"),
    ("mobile-gateway", "icarus_mobile_gateway/server.py", "transport"),
    ("mobile-gateway-upstream", "icarus_mobile_gateway/proxy.py", "transport-contract"),
    ("hosted-edge", "app.py", "hosted"),
    ("paper-bridge", "icarus_bridge/webhook.py", "paper-execution"),
    ("bridge-mcp", "icarus_bridge/mcp_server.py", "paper-control"),
)

# Pinned expectations. These are the "entirety" contract: losing a route, tool,
# node, lane, or mutation target is drift even if every remaining record is
# internally consistent.
EXPECTED_INVENTORY: dict[str, Any] = {
    "mobile-gateway": {
        "get_paths": ("/healthz", "/v1/events", "/v1/notifications", "/v1/snapshot"),
        "post_paths": (
            "/v1/backtest",
            "/v1/notifications/register",
            "/v1/notifications/unregister",
            # The private browser observer pairs through its own route: same
            # pairing secret and rate limit, a session scoped to read-only
            # observation, and no upstream mutation target.
            "/v1/observe/pair",
            "/v1/pair",
            "/v1/revoke",
            "/v1/session",
        ),
    },
    "mobile-gateway-upstream": {
        "static_routes": 18,
        "prefix_routes": 3,
        "post_routes": ("/v1/backtest",),
        "post_targets": {
            "/v1/backtest": {"upstream": "/admin/backtest", "authenticated": True}
        },
    },
    "hosted-edge": {
        "paths": (
            "/",
            "/api/deployment",
            "/api/engine/status",
            "/api/health",
            "/health",
            "/healthz",
            "/robots.txt",
        ),
    },
    "paper-bridge": {
        "required_paths": ("/healthz", "/status", "/status/public", "/webhook"),
    },
    "bridge-mcp": {
        "tool_count": 85,
        "required_tools": (
            "bridge_status",
            "engine_brain_state",
            "engine_integrity_state",
            "engine_repository_audit",
            "engine_sibyl_state",
            "engine_status",
            "flatten_all",
            "pause_trading",
            "record_engine_system_event",
            "start_engine_backtest",
        ),
    },
    "local-engine": {
        "minimum_routes": 240,
        "minimum_admin_routes": 100,
        "minimum_api_routes": 85,
        "required_paths": (
            "/admin/backtest",
            "/admin/system/audit",
            "/admin/system/event",
            "/api/apex",
            "/api/brain",
            "/api/briefing",
            "/api/integrity",
            "/api/learning/health",
            "/api/research",
            "/api/sibyl",
            "/api/system/audit",
            "/healthz",
            "/status/public",
        ),
    },
    "federation": {
        "nodes": (
            "divine-providence",
            "icarus-causal-router",
            "icarus-csv-evidence-lab",
            "icarus-engine",
            "icarus-main",
            "icarus-owner-actions",
        ),
        "lanes": (
            "assurance",
            "implementation-proposal",
            "raw-evidence",
            "release",
            "research",
        ),
        "node_ceilings": {
            "divine-providence": "RESEARCH",
            "icarus-causal-router": "NONE",
            "icarus-csv-evidence-lab": "OBSERVE",
            "icarus-engine": "RESEARCH",
            "icarus-main": "NONE",
            "icarus-owner-actions": "NONE",
        },
        "lane_authorities": {
            "assurance": "ASSURE",
            "implementation-proposal": "PROPOSE",
            "raw-evidence": "OBSERVE",
            "release": "RELEASE",
            "research": "RESEARCH",
        },
        "policy": {
            "authority_monotonicity": True,
            "cross_revision_authority": False,
            "default_trust": "none",
            "production_mutation_from_provider": False,
        },
        "node_repositories": {
            "divine-providence": "reppiks490/divine-providence",
            "icarus-causal-router": "reppiks490/icarus-causal-router",
            "icarus-csv-evidence-lab": "reppiks490/icarus-csv-evidence-lab",
            "icarus-engine": "reppiks490/Icarus-engine",
            "icarus-main": "reppiks490/Icarus",
            "icarus-owner-actions": "reppiks490/icarus-owner-actions",
        },
        "lane_endpoints": {
            "assurance": {"from": "implementation", "to": "s5-assurance"},
            "implementation-proposal": {"from": "research-lab", "to": "protected-core"},
            "raw-evidence": {"from": "provider-or-satellite", "to": "evidence-fabric"},
            "release": {"from": "s5-assurance", "to": "production"},
            "research": {"from": "evidence-fabric", "to": "research-lab"},
        },
    },
    "assets": {"futures_roots": 32},
}

AUTHORITY_RANK = {
    "NONE": 0,
    "OBSERVE": 1,
    "RESEARCH": 2,
    "PROPOSE": 3,
    "IMPLEMENT": 4,
    "ASSURE": 5,
    "RELEASE": 6,
}
AUTHORITY_FLAGS = {
    "execution_authorized",
    "live_authorized",
    "live_tradeable",
    "production_decision_authorized",
}
MUTATION_WORDS = ("order", "trade", "position", "flatten", "liquidat")

_GATEWAY_PREFIX_PAIR = re.compile(
    r'\(\s*"(/v1/[^"]+)"\s*,\s*"(/api/[^"]+)"\s*,'
)
_GATEWAY_PUBLIC_POST = re.compile(r'if\s+path\s*!=\s*"(/v1/[^"]+)"')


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
    try:
        return (base / relative).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _parse(text: Optional[str]) -> Optional[ast.Module]:
    if text is None:
        return None
    try:
        return ast.parse(text)
    except SyntaxError:
        return None


def _const_str(node: Optional[ast.AST]) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _route_kind(path: str) -> str:
    if path.startswith(("/admin/", "/_internal/")):
        return "admin"
    if path.startswith("/api/") or path in {"/healthz", "/health", "/status/public"}:
        return "api"
    if path.endswith((".js", ".css", ".html")):
        return "asset"
    return "page"


def _literal_constants(node: ast.AST, consts: Mapping[str, ast.AST]) -> set[str]:
    if isinstance(node, ast.Name):
        value = consts.get(node.id)
        return set(_literal_constants(value, consts)) if value is not None else set()
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        out: set[str] = set()
        for item in node.elts:
            out |= _literal_constants(item, consts)
        return out
    if isinstance(node, ast.Dict):
        out = set()
        for key in node.keys:
            if key is not None:
                out |= _literal_constants(key, consts)
        return out
    return set()


def _engine_routes(text: str) -> list[dict[str, Any]]:
    """Extract paths tested against a ``.path`` attribute, including dict dispatch."""
    tree = _parse(text)
    if tree is None:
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
        if isinstance(node, ast.Compare):
            left = node.left
            if not (isinstance(left, ast.Attribute) and left.attr == "path"):
                continue
            for op, comparator in zip(node.ops, node.comparators):
                if isinstance(op, (ast.Eq, ast.In)):
                    exact |= _literal_constants(comparator, consts)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr != "startswith":
                continue
            receiver = node.func.value
            if isinstance(receiver, ast.Attribute) and receiver.attr == "path":
                for argument in node.args:
                    prefixes |= _literal_constants(argument, consts)

    exact = {path for path in exact if path.startswith("/")}
    prefixes = {path for path in prefixes if path.startswith("/")} - exact
    routes = [
        {
            "method": "ANY",
            "path": path,
            "kind": _route_kind(path),
            "mutation_capable": path.startswith(("/admin/", "/_internal/")),
        }
        for path in sorted(exact)
    ]
    routes.extend(
        {
            "method": "ANY",
            "path": prefix + "*",
            "kind": _route_kind(prefix),
            "mutation_capable": prefix.startswith(("/admin/", "/_internal/")),
        }
        for prefix in sorted(prefixes)
    )
    return routes


def _decorated_routes(text: str) -> list[dict[str, Any]]:
    """Return routes declared as ``@<name>.<verb>("path")`` in one module."""
    tree = _parse(text)
    if tree is None:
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
            path = _const_str(decorator.args[0])
            if path is None:
                continue
            routes.append(
                {
                    "method": verb,
                    "path": path,
                    "kind": _route_kind(path),
                    "mutation_capable": verb != "GET",
                }
            )
    return sorted(routes, key=lambda row: (row["path"], row["method"]))


def _gateway_server_routes(text: str) -> list[dict[str, Any]]:
    """Extract ``do_GET`` / ``do_POST`` path comparisons from the real server."""
    tree = _parse(text)
    if tree is None:
        return []
    routes: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name not in {"do_GET", "do_POST"}:
            continue
        method = "GET" if node.name == "do_GET" else "POST"
        paths: set[str] = set(_dispatch_paths(node))
        routes.extend(
            {
                "method": method,
                "path": path,
                "kind": _route_kind(path),
                "mutation_capable": method != "GET",
            }
            for path in sorted(paths)
        )
    return sorted(routes, key=lambda row: (row["path"], row["method"]))


def _gateway_proxy_routes(text: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Parse the curated upstream allowlist, including the real POST target."""
    tree = _parse(text)
    if tree is None:
        return [], {}
    static: dict[str, dict[str, Any]] = {}
    posted: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        value = None
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == "STATIC_ROUTES":
                value = node.value
        elif isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == "STATIC_ROUTES" for t in node.targets):
                value = node.value
        if value is not None:
            try:
                raw = ast.literal_eval(value)
            except (ValueError, SyntaxError):
                raw = {}
            if isinstance(raw, dict):
                static = {
                    str(path): {"upstream": str(entry[0]), "authenticated": bool(entry[1])}
                    for path, entry in raw.items()
                    if isinstance(path, str)
                    and isinstance(entry, (tuple, list))
                    and len(entry) >= 2
                }
        if isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute)):
            name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr
            if name == "_post" and node.args:
                target = _const_str(node.args[0])
                if target:
                    authenticated = bool(
                        isinstance(node.args[2], ast.Constant) and node.args[2].value is True
                    )
                    posted.append({"upstream": target, "authenticated": authenticated})

    prefixes: dict[str, str] = {}
    for public, upstream in _GATEWAY_PREFIX_PAIR.findall(text):
        prefixes[public] = upstream
    # Job-scoped routes are dispatched with a literal startswith, not the pair table.
    for public in re.findall(r'path\.startswith\(\s*"(/v1/[^"]+)"', text):
        prefixes.setdefault(public, "/api/" + public[len("/v1/") :])
    public_posts = sorted(set(_GATEWAY_PUBLIC_POST.findall(text)))
    # Pair each public mutation route with the upstream call the client makes.
    post_targets = {
        public: posted[index]
        for index, public in enumerate(public_posts)
        if index < len(posted)
    }

    routes: list[dict[str, Any]] = []
    for public, entry in sorted(static.items()):
        routes.append(
            {
                "method": "GET",
                "path": public,
                "kind": _route_kind(public),
                "mutation_capable": False,
                "upstream": entry["upstream"],
                "authenticated": entry["authenticated"],
            }
        )
    for public, upstream in sorted(prefixes.items()):
        routes.append(
            {
                "method": "GET",
                "path": public + "*",
                "kind": _route_kind(public),
                "mutation_capable": False,
                "upstream": upstream + "*",
                "authenticated": False,
            }
        )
    for public in public_posts:
        target = post_targets.get(public, {})
        routes.append(
            {
                "method": "POST",
                "path": public,
                "kind": _route_kind(public),
                "mutation_capable": True,
                "upstream": target.get("upstream"),
                "authenticated": bool(target.get("authenticated")),
            }
        )
    contract = {
        "route_model": "curated-allowlist",
        "static_routes": len(static),
        "prefix_routes": len(prefixes),
        "post_routes": public_posts,
        "post_targets": post_targets,
        "upstream_targets": sorted(
            {entry["upstream"] for entry in static.values()} | set(prefixes.values())
        ),
    }
    return sorted(routes, key=lambda row: (row["path"], row["method"])), contract


def _mcp_routes(text: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Index every ``@mcp.tool()`` and the endpoints it calls."""
    tree = _parse(text)
    if tree is None:
        return [], {}
    routes: list[dict[str, Any]] = []
    engine_posts: list[str] = []
    bridge_posts: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not any(
            isinstance(decorator, ast.Call)
            and isinstance(decorator.func, ast.Attribute)
            and decorator.func.attr == "tool"
            for decorator in node.decorator_list
        ):
            continue
        tool_name = node.name
        posts: list[str] = []
        for child in ast.walk(node):
            if not isinstance(child, ast.Call) or not child.args:
                continue
            func_name = None
            if isinstance(child.func, ast.Name):
                func_name = child.func.id
            elif isinstance(child.func, ast.Attribute):
                func_name = child.func.attr
            target = _const_str(child.args[0])
            if func_name is None or target is None:
                continue
            if func_name == "_engine_post":
                engine_posts.append(target)
                posts.append(target)
            elif func_name == "_post":
                bridge_posts.append(target)
                posts.append(target)
        routes.append(
            {
                "method": "TOOL",
                "path": tool_name,
                "kind": "tool",
                "mutation_capable": bool(posts),
                "targets": sorted(set(posts)),
            }
        )
    contract = {
        "route_model": "mcp-tools",
        "tool_count": len(routes),
        "mutation_tools": sorted(row["path"] for row in routes if row["mutation_capable"]),
        "engine_posts": sorted(set(engine_posts)),
        "bridge_posts": sorted(set(bridge_posts)),
    }
    return sorted(routes, key=lambda row: row["path"]), contract


def _surface_routes(
    surface_id: str, text: Optional[str]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if text is None:
        return [], {}
    if surface_id == "local-engine":
        return _engine_routes(text), {
            "route_model": "path-dispatch",
            "method_semantics": "ANY",
        }
    if surface_id == "mobile-gateway":
        routes = _gateway_server_routes(text)
        contract = {
            "route_model": "http-server",
            "get_paths": sorted({row["path"] for row in routes if row["method"] == "GET"}),
            "post_paths": sorted({row["path"] for row in routes if row["method"] == "POST"}),
        }
        return routes, contract
    if surface_id == "mobile-gateway-upstream":
        return _gateway_proxy_routes(text)
    if surface_id == "bridge-mcp":
        return _mcp_routes(text)
    routes = _decorated_routes(text)
    return routes, {
        "route_model": "decorator",
        "post_routes": [row["path"] for row in routes if row["method"] == "POST"],
    }


def _true_authority_literals(text: str) -> list[str]:
    """Return every literal True execution-authority setting in one source."""
    tree = _parse(text)
    if tree is None:
        return []
    hits: set[str] = set()

    def add(name: str) -> None:
        if name in AUTHORITY_FLAGS:
            hits.add(f"{name}=True")

    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if (
                    isinstance(key, ast.Constant)
                    and isinstance(key.value, str)
                    and isinstance(value, ast.Constant)
                    and value.value is True
                ):
                    add(key.value)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and isinstance(node.value, ast.Constant):
                    if node.value.value is True:
                        add(target.id)
                elif isinstance(target, ast.Attribute) and isinstance(node.value, ast.Constant):
                    if node.value.value is True:
                        add(target.attr)
        elif isinstance(node, ast.AnnAssign):
            target = node.target
            if isinstance(target, ast.Name) and isinstance(node.value, ast.Constant):
                if node.value.value is True:
                    add(target.id)
        elif isinstance(node, ast.Call):
            for keyword in node.keywords:
                if (
                    keyword.arg
                    and isinstance(keyword.value, ast.Constant)
                    and keyword.value.value is True
                ):
                    add(keyword.arg)
    return sorted(hits)


def _false_authority_keys(text: str) -> set[str]:
    tree = _parse(text)
    if tree is None:
        return set()
    keys: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values):
            if (
                isinstance(key, ast.Constant)
                and isinstance(key.value, str)
                and key.value in AUTHORITY_FLAGS
                and isinstance(value, ast.Constant)
                and value.value is False
            ):
                keys.add(key.value)
    return keys


def _import_roots(text: str) -> set[str]:
    tree = _parse(text)
    if tree is None:
        return set()
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def _functions(tree: Optional[ast.Module], name: str) -> list[ast.AST]:
    if tree is None:
        return []
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    ]


def _call_min_line(func: ast.AST, names: set[str]) -> Optional[int]:
    lines: list[int] = []
    for node in ast.walk(func):
        if not isinstance(node, ast.Call):
            continue
        func_node = node.func
        if isinstance(func_node, ast.Attribute):
            name = func_node.attr
        elif isinstance(func_node, ast.Name):
            name = func_node.id
        else:
            continue
        if name in names:
            lines.append(node.lineno)
    return min(lines) if lines else None


def _dispatch_test_paths(test: ast.AST) -> set[str]:
    """Return literal path comparisons in a dispatch condition."""
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or):
        return {path for value in test.values for path in _dispatch_test_paths(value)}
    if not isinstance(test, ast.Compare):
        return set()
    left = test.left
    if not (isinstance(left, ast.Attribute) and left.attr == "path"):
        return set()
    paths: set[str] = set()
    for op, comparator in zip(test.ops, test.comparators):
        if isinstance(op, ast.Eq):
            path = _const_str(comparator)
            if path:
                paths.add(path)
        elif isinstance(op, ast.In) and isinstance(comparator, (ast.Set, ast.Tuple, ast.List)):
            paths.update(path for item in comparator.elts if (path := _const_str(item)))
    return paths


def _dispatch_paths(handler: ast.AST) -> dict[str, int]:
    """Map literal dispatch paths to the earliest if-test line.

    Comparisons in conditional expressions choose a value, not a route.
    Equality, literal membership and OR chains are supported.
    """
    lines: dict[str, int] = {}
    for node in ast.walk(handler):
        if isinstance(node, ast.If):
            for path in _dispatch_test_paths(node.test):
                lines[path] = min(lines.get(path, node.lineno), node.lineno)
    return lines


def _call_has_attribute_arg(func: Optional[ast.AST], call_name: str, attribute: str) -> bool:
    if func is None:
        return False
    for node in ast.walk(func):
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        name = target.attr if isinstance(target, ast.Attribute) else (
            target.id if isinstance(target, ast.Name) else None
        )
        if name != call_name:
            continue
        if any(
            isinstance(argument, ast.Attribute) and argument.attr == attribute
            for argument in node.args
        ):
            return True
    return False


def _scope_rejects_unknown_device(handler: ast.AST) -> bool:
    """Require the scope lookup's None result to reject the session."""
    for node in ast.walk(handler):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target, call = node.targets[0], node.value
        if not (
            isinstance(target, ast.Name)
            and isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and call.func.attr == "scope"
        ):
            continue
        for guard in ast.walk(handler):
            if not isinstance(guard, ast.If) or guard.lineno <= node.lineno:
                continue
            test = guard.test
            if (
                isinstance(test, ast.Compare)
                and isinstance(test.left, ast.Name)
                and test.left.id == target.id
                and len(test.ops) == 1
                and isinstance(test.ops[0], ast.Is)
                and isinstance(test.comparators[0], ast.Constant)
                and test.comparators[0].value is None
                and any(
                    isinstance(statement, ast.Raise)
                    and isinstance(statement.exc, ast.Call)
                    and isinstance(statement.exc.func, ast.Name)
                    and statement.exc.func.id == "AuthError"
                    for statement in guard.body
                )
            ):
                return True
    return False



def _gateway_auth(text: str) -> dict[str, bool]:
    """Prove every protected gateway route sits behind session validation."""
    tree = _parse(text)
    get_handlers = _functions(tree, "do_GET")
    post_handlers = _functions(tree, "do_POST")
    session_handlers = _functions(tree, "_session_device")
    get_handler = get_handlers[0] if get_handlers else None
    post_handler = post_handlers[0] if post_handlers else None
    session_handler = session_handlers[0] if session_handlers else None

    session_get = _call_min_line(get_handler, {"_session_device"}) if get_handler else None
    session_post = _call_min_line(post_handler, {"_session_device"}) if post_handler else None
    get_routes = _dispatch_paths(get_handler) if get_handler else {}
    post_routes = _dispatch_paths(post_handler) if post_handler else {}

    get_protected = {path: line for path, line in get_routes.items() if path != "/healthz"}
    pair_paths = {"/v1/pair", "/v1/observe/pair"}
    post_protected = {
        path: line
        for path, line in post_routes.items()
        if path not in pair_paths | {"/v1/session"}
    }
    # Pairing bootstraps sessions, so each pairing route must perform the
    # secret comparison in its own dispatch branch, not elsewhere in do_POST.
    checked_pairs: set[str] = set()
    pair_checks: list[bool] = []
    if post_handler is not None:
        for node in ast.walk(post_handler):
            if isinstance(node, ast.If):
                paired = _dispatch_test_paths(node.test) & pair_paths
                if paired:
                    checked_pairs.update(paired)
                    pair_checks.append(any(
                        _call_has_attribute_arg(statement, "compare_digest", "pairing_secret")
                        for statement in node.body
                    ))
    return {
        "get_requires_session": bool(session_get)
        and bool(get_protected)
        and all(session_get < line for line in get_protected.values()),
        "post_requires_session": bool(session_post)
        and bool(post_protected)
        and all(session_post < line for line in post_protected.values()),
        "pair_secret_compared": checked_pairs == pair_paths and all(pair_checks),
        "session_verifies_signer": bool(
            session_handler is not None
            and _call_min_line(session_handler, {"verify"}) is not None
            and _scope_rejects_unknown_device(session_handler)
        ),
    }


def _webhook_secret_wired(text: str) -> bool:
    """Require parse_alert(..., expected_secret=cfg.webhook_secret) as a real call."""
    tree = _parse(text)
    if tree is None:
        return False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = node.func.attr if isinstance(node.func, ast.Attribute) else (
            node.func.id if isinstance(node.func, ast.Name) else None
        )
        if name != "parse_alert":
            continue
        for keyword in node.keywords:
            if keyword.arg != "expected_secret":
                continue
            value = keyword.value
            if isinstance(value, ast.Attribute) and value.attr == "webhook_secret":
                return True
    return False


def _uses_name(node: ast.AST, name: str) -> bool:
    return any(
        isinstance(child, ast.Name) and child.id == name for child in ast.walk(node)
    )


def _engine_client_uses_bearer(text: str) -> bool:
    """Prove the MCP engine client still sends Authorization: Bearer ENGINE_TOKEN."""
    tree = _parse(text)
    clients = _functions(tree, "_engine_client")
    if not clients:
        return False
    for node in ast.walk(clients[0]):
        if not isinstance(node, ast.Call):
            continue
        for keyword in node.keywords:
            if keyword.arg != "headers" or not isinstance(keyword.value, ast.Dict):
                continue
            for key, value in zip(keyword.value.keys, keyword.value.values):
                if _const_str(key) == "Authorization" and _uses_name(value, "ENGINE_TOKEN"):
                    return True
    return False


def _federation_mesh(base: Path) -> dict[str, Any]:
    try:
        mesh = json.loads((base / "integration" / "ICARUS_MESH.json").read_text(encoding="utf-8"))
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
        # Declaration order is the authority flow; sorting would hide a backwards lane.
        "lanes": lanes,
    }


def _assets() -> dict[str, Any]:
    index = build_system_index()
    return {
        "schema_version": index["schema_version"],
        "owner_policy": index["owner_policy"],
        "counts": index["counts"],
        "integrity_sha256": index["integrity"]["sha256"],
        "recomputed_sha256": system_index_sha256(index),
    }


def _invariant(
    invariant_id: str, ok: bool, detail: str, *, evidence: str, gap_owner: str
) -> dict[str, Any]:
    return {
        "id": invariant_id,
        "ok": bool(ok),
        "detail": detail,
        "evidence": evidence,
        "gap_owner": gap_owner,
    }


def _path_set(routes: Iterable[Mapping[str, Any]], method: Optional[str] = None) -> set[str]:
    return {
        str(row["path"])
        for row in routes
        if method is None or row.get("method") == method
    }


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
            "inventory.sources_available",
            not missing,
            "all six declared surface sources are readable"
            if not missing
            else "unreadable surface sources: " + ", ".join(missing),
            evidence="icarus_engine/federation_index.py:SURFACE_SOURCES",
            gap_owner="federation",
        )
    )

    gateway = surfaces.get("mobile-gateway", {})
    gateway_contract = gateway.get("contract", {})
    expected = EXPECTED_INVENTORY["mobile-gateway"]
    gateway_get = sorted(gateway_contract.get("get_paths") or [])
    gateway_post = sorted(gateway_contract.get("post_paths") or [])
    invariants.append(
        _invariant(
            "inventory.mobile_gateway_routes",
            gateway_get == list(expected["get_paths"])
            and gateway_post == list(expected["post_paths"]),
            f"GET {gateway_get} / POST {gateway_post}",
            evidence="icarus_mobile_gateway/server.py",
            gap_owner="mobile-gateway",
        )
    )

    upstream = surfaces.get("mobile-gateway-upstream", {}).get("contract", {})
    expected_upstream = EXPECTED_INVENTORY["mobile-gateway-upstream"]
    upstream_ok = (
        upstream.get("static_routes") == expected_upstream["static_routes"]
        and upstream.get("prefix_routes") == expected_upstream["prefix_routes"]
        and tuple(upstream.get("post_routes") or ()) == expected_upstream["post_routes"]
        and upstream.get("post_targets") == expected_upstream["post_targets"]
    )
    invariants.append(
        _invariant(
            "inventory.mobile_gateway_upstream",
            upstream_ok,
            f"{upstream.get('static_routes')} static / {upstream.get('prefix_routes')} prefix / "
            f"POST targets {sorted((upstream.get('post_targets') or {}))}",
            evidence="icarus_mobile_gateway/proxy.py",
            gap_owner="mobile-gateway",
        )
    )

    edge_paths = sorted(_path_set(surfaces.get("hosted-edge", {}).get("routes", [])))
    invariants.append(
        _invariant(
            "inventory.hosted_edge_routes",
            edge_paths == list(EXPECTED_INVENTORY["hosted-edge"]["paths"]),
            f"edge paths: {edge_paths}",
            evidence="app.py",
            gap_owner="hosted-edge",
        )
    )

    bridge_paths = _path_set(surfaces.get("paper-bridge", {}).get("routes", []))
    missing_bridge = sorted(
        set(EXPECTED_INVENTORY["paper-bridge"]["required_paths"]) - bridge_paths
    )
    invariants.append(
        _invariant(
            "inventory.paper_bridge_routes",
            not missing_bridge,
            f"{len(bridge_paths)} bridge paths; required present"
            if not missing_bridge
            else "missing bridge paths: " + ", ".join(missing_bridge),
            evidence="icarus_bridge/webhook.py",
            gap_owner="paper-bridge",
        )
    )

    mcp = surfaces.get("bridge-mcp", {})
    mcp_contract = mcp.get("contract", {})
    tool_paths = _path_set(mcp.get("routes", []))
    tool_count = int(mcp_contract.get("tool_count") or 0)
    mcp_expected = EXPECTED_INVENTORY["bridge-mcp"]
    required_tools = set(mcp_expected["required_tools"])
    missing_tools = sorted(required_tools - tool_paths)
    invariants.append(
        _invariant(
            "inventory.bridge_mcp_tools",
            tool_count == int(mcp_expected["tool_count"])
            and len(tool_paths) == tool_count
            and not missing_tools,
            f"{tool_count} unique MCP tools (pinned {mcp_expected['tool_count']}); "
            f"{len(required_tools - set(missing_tools))}/{len(required_tools)} required present",
            evidence="icarus_bridge/mcp_server.py",
            gap_owner="bridge-mcp",
        )
    )

    engine_routes = list(surfaces.get("local-engine", {}).get("routes", []))
    engine_paths = _path_set(engine_routes)
    engine_exact = {path for path in engine_paths if not path.endswith("*")}
    engine_prefixes = tuple(path[:-1] for path in engine_paths if path.endswith("*"))
    required_engine = set(EXPECTED_INVENTORY["local-engine"]["required_paths"])
    admin_count = sum(1 for row in engine_routes if row.get("kind") == "admin")
    api_count = sum(1 for row in engine_routes if row.get("kind") == "api")
    engine_expected = EXPECTED_INVENTORY["local-engine"]
    engine_ok = (
        len(engine_paths) >= int(engine_expected["minimum_routes"])
        and admin_count >= int(engine_expected["minimum_admin_routes"])
        and api_count >= int(engine_expected["minimum_api_routes"])
        and required_engine <= engine_exact
    )
    invariants.append(
        _invariant(
            "inventory.local_engine_routes",
            engine_ok,
            f"{len(engine_paths)} paths ({admin_count} admin, {api_count} api); "
            f"{len(required_engine & engine_exact)}/{len(required_engine)} required present",
            evidence="icarus_engine/server.py",
            gap_owner="local-engine",
        )
    )

    node_ids = {str(node["id"]) for node in mesh.get("nodes") or []}
    lane_ids = {str(lane["id"]) for lane in mesh.get("lanes") or []}
    mesh_expected = EXPECTED_INVENTORY["federation"]
    invariants.append(
        _invariant(
            "inventory.federation_mesh",
            node_ids == set(mesh_expected["nodes"]) and lane_ids == set(mesh_expected["lanes"]),
            f"{len(node_ids)} nodes, {len(lane_ids)} lanes; expected "
            f"{len(mesh_expected['nodes'])}/{len(mesh_expected['lanes'])}",
            evidence="integration/ICARUS_MESH.json",
            gap_owner="federation",
        )
    )

    node_ceilings = {str(node["id"]): str(node["authority_ceiling"]) for node in mesh.get("nodes") or []}
    node_repositories = {str(node["id"]): str(node["repository"]) for node in mesh.get("nodes") or []}
    lane_authorities = {str(lane["id"]): str(lane["max_authority"]) for lane in mesh.get("lanes") or []}
    lane_endpoints = {
        str(lane["id"]): {"from": str(lane["from"]), "to": str(lane["to"])}
        for lane in mesh.get("lanes") or []
    }
    mesh_policy = mesh.get("policy") if isinstance(mesh.get("policy"), dict) else {}
    policy_ok = all(
        mesh_policy.get(key) == value
        for key, value in mesh_expected["policy"].items()
    )
    ceilings_ok = (
        node_ceilings == mesh_expected["node_ceilings"]
        and node_repositories == mesh_expected["node_repositories"]
        and lane_authorities == mesh_expected["lane_authorities"]
        and lane_endpoints == mesh_expected["lane_endpoints"]
        and policy_ok
    )
    invariants.append(
        _invariant(
            "federation.authority_ceilings",
            ceilings_ok,
            "node ceilings, lane authorities, and mesh policy match the pinned contract"
            if ceilings_ok
            else "mesh ceilings, lane authorities, or policy drifted from the pinned contract",
            evidence="integration/ICARUS_MESH.json",
            gap_owner="federation",
        )
    )

    upstream_targets = list(upstream.get("upstream_targets") or [])
    unresolved = []
    for target in upstream_targets:
        bare = target[:-1] if target.endswith("*") else target
        if bare in engine_exact or any(bare.startswith(prefix) for prefix in engine_prefixes):
            continue
        unresolved.append(target)
    invariants.append(
        _invariant(
            "gateway.upstream_parity",
            bool(upstream_targets) and not unresolved,
            f"{len(upstream_targets)} upstream targets resolved against engine dispatch"
            if upstream_targets and not unresolved
            else "unresolved gateway upstreams: " + ", ".join(unresolved or ["<none declared>"]),
            evidence="icarus_mobile_gateway/proxy.py -> icarus_engine/server.py",
            gap_owner="mobile-gateway",
        )
    )

    trade_mutations = sorted(
        path
        for path in gateway_post
        if any(word in path.casefold() for word in MUTATION_WORDS)
    )
    invariants.append(
        _invariant(
            "gateway.no_trade_mutations",
            not trade_mutations,
            "public gateway mutations are pairing/session/notifications/backtest only"
            if not trade_mutations
            else "gateway exposes trade-like mutations: " + ", ".join(trade_mutations),
            evidence="icarus_mobile_gateway/server.py",
            gap_owner="mobile-gateway",
        )
    )

    gateway_auth = _gateway_auth(texts.get("mobile-gateway") or "")
    session_ok = bool(gateway_auth) and all(gateway_auth.values())
    invariants.append(
        _invariant(
            "gateway.session_enforced",
            session_ok,
            "gateway authenticates reads and mutations and compares the pairing secret"
            if session_ok
            else "gateway session/pairing enforcement drifted: "
            + ", ".join(sorted(key for key, ok in gateway_auth.items() if not ok)),
            evidence="icarus_mobile_gateway/server.py",
            gap_owner="mobile-gateway",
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

    edge_authority = _false_authority_keys(texts.get("hosted-edge") or "")
    invariants.append(
        _invariant(
            "edge.authority_flags_false",
            {"execution_authorized", "production_decision_authorized"} <= edge_authority,
            "edge declares execution_authorized=false and production_decision_authorized=false"
            if {"execution_authorized", "production_decision_authorized"} <= edge_authority
            else "edge authority flags are missing or not literal false",
            evidence="app.py:AUTHORITY",
            gap_owner="hosted-edge",
        )
    )

    bridge_text = texts.get("paper-bridge") or ""
    bridge_post = _path_set(
        [row for row in surfaces.get("paper-bridge", {}).get("routes", []) if row.get("method") == "POST"]
    )
    webhook_guarded = "/webhook" in bridge_post and _webhook_secret_wired(bridge_text)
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

    mcp_text = texts.get("bridge-mcp") or ""
    engine_posts = list(mcp_contract.get("engine_posts") or [])
    bridge_posts = list(mcp_contract.get("bridge_posts") or [])
    admin_ok = all(path.startswith("/admin/") for path in engine_posts + bridge_posts)
    token_ok = _engine_client_uses_bearer(mcp_text)
    engine_post_functions = _functions(_parse(mcp_text), "_engine_post")
    client_wired = bool(engine_post_functions) and (
        _call_min_line(engine_post_functions[0], {"_engine_client"}) is not None
    )
    mcp_auth_ok = (
        bool(mcp_contract.get("tool_count")) and admin_ok and token_ok and client_wired
    )
    invariants.append(
        _invariant(
            "bridge_mcp.admin_authenticated",
            mcp_auth_ok,
            f"{len(engine_posts)} engine mutations and {len(bridge_posts)} bridge mutations, "
            "all under /admin/ with Authorization: Bearer ENGINE_TOKEN"
            if mcp_auth_ok
            else "MCP mutation targets or bearer credential wiring are not admin-scoped",
            evidence="icarus_bridge/mcp_server.py",
            gap_owner="bridge-mcp",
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
            roots == int(EXPECTED_INVENTORY["assets"]["futures_roots"]) and qualified > 0,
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

    cross_repo = [
        node["id"]
        for node in mesh.get("nodes") or []
        if node.get("cross_repository_execution_authorized") is True
    ]
    invariants.append(
        _invariant(
            "federation.execution_stays_local",
            bool(mesh.get("nodes")) and not cross_repo,
            f"{len(mesh.get('nodes') or [])} federation nodes, none carry cross-repository execution authority"
            if mesh.get("nodes") and not cross_repo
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
    release = [lane for lane in lanes if lane.get("max_authority") == "RELEASE"]
    release_gated = bool(release) and all(
        lane.get("requires_explicit_owner_authorization") is True for lane in release
    )
    invariants.append(
        _invariant(
            "federation.authority_monotonic",
            monotonic and release_gated,
            f"{len(lanes)} lanes ordered non-decreasing by authority; "
            f"{len(release)} release lane(s) explicitly owner-gated"
            if monotonic and release_gated
            else "federation lanes increase out of order or release is not owner-gated",
            evidence="integration/ICARUS_MESH.json",
            gap_owner="federation",
        )
    )

    true_flags = sorted(
        relative
        for surface_id, relative, _ in SURFACE_SOURCES
        if (texts.get(surface_id) or "")
        and _true_authority_literals(texts.get(surface_id) or "")
    )
    invariants.append(
        _invariant(
            "authority.no_true_execution_literals",
            not true_flags,
            f"AST-scanned {len([text for text in texts.values() if text])} surface sources; "
            "no literal True execution authority"
            if not true_flags
            else "literal True execution authority in: " + ", ".join(true_flags),
            evidence="surface sources",
            gap_owner="authority",
        )
    )

    isolated = ("hosted-edge", "mobile-gateway", "mobile-gateway-upstream")
    execution_imports = {
        "icarus_bridge",
        "icarus_engine",
        "ibapi",
        "alpaca_trade_api",
        "alpaca",
    }
    reachable = sorted(
        surface_id
        for surface_id in isolated
        if _import_roots(texts.get(surface_id) or "") & execution_imports
    )
    invariants.append(
        _invariant(
            "transport.no_execution_imports",
            not reachable,
            "hosted edge and both gateway planes import no broker or runtime execution modules"
            if not reachable
            else "execution modules imported by: " + ", ".join(reachable),
            evidence="app.py, icarus_mobile_gateway/server.py, icarus_mobile_gateway/proxy.py",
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
    texts = {surface_id: _read_source(base, relative) for surface_id, relative, _ in SURFACE_SOURCES}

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

    assets = _assets()
    mesh = _federation_mesh(base)
    invariants = _build_invariants(texts=texts, surfaces=surfaces, assets=assets, mesh=mesh)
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

    package_root = Path(__file__).resolve().parent.parent
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "repository": REPOSITORY,
        "revision": {
            "surface_root": str(base),
            "asset_source": str(package_root),
            "mixed_root": base != package_root,
        },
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
            "routes": sum(surface["route_count"] for surface in surfaces.values()),
            "mutation_capable_routes": sum(
                surface["mutation_route_count"] for surface in surfaces.values()
            ),
            "mcp_tools": int(surfaces["bridge-mcp"]["contract"].get("tool_count") or 0),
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
    if not expected or expected != federation_index_sha256(index):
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
            f"Futures roots: {assets.get('futures_roots', 0)} | "
            f"runtime admitted: {assets.get('runtime_admitted', 0)} | "
            f"structurally execution-qualified: {assets.get('structural_execution_qualified', 0)} | "
            f"broker-paper tradeable: {assets.get('broker_paper_tradeable', 0)} | "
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
        lines.append(f"- **{item['id']}** - {item['requirement']} (`{item['evidence_path']}`)")

    lines.extend(["", f"Integrity SHA-256: `{data['integrity']['sha256']}`", ""])
    return "\n".join(lines)


def _write_stdout(rendered: str) -> None:
    stream = sys.stdout
    encoding = (getattr(stream, "encoding", None) or "").lower().replace("_", "-")
    if encoding not in {"utf-8", "utf8"} and hasattr(stream, "buffer"):
        stream.buffer.write(rendered.encode("utf-8"))
        stream.buffer.flush()
    else:
        stream.write(rendered)


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m icarus_engine.federation_index",
        description="Compile the deterministic whole-federation capability index.",
    )
    projection = parser.add_mutually_exclusive_group()
    projection.add_argument("--json", action="store_true", help="emit canonical JSON (default)")
    projection.add_argument("--markdown", action="store_true", help="emit the Markdown projection")
    parser.add_argument("--check", action="store_true", help="exit 1 on drift or integrity failure")
    parser.add_argument("--output", help="write the selected projection to a file")
    parser.add_argument(
        "--root",
        help="compile surface sources from this checkout (diagnostics and drift tests)",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    index = build_federation_index(root=args.root)
    rendered = federation_index_markdown(index) if args.markdown else federation_index_json(index)

    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
    else:
        _write_stdout(rendered)

    if args.check:
        violations = federation_index_violations(index)
        if violations:
            for violation in violations:
                sys.stderr.write(f"FEDERATION DRIFT: {violation}\n")
            return 1
        sys.stderr.write(
            f"federation index conformant: {index['counts']['surfaces']} surfaces, "
            f"{index['counts']['routes']} routes, {index['counts']['mcp_tools']} MCP tools, "
            f"{index['counts']['invariants']} invariants\n"
        )
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entrypoint
    raise SystemExit(main())
