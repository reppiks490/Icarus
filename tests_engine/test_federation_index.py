"""Contract tests for the whole-federation capability index."""
from __future__ import annotations

import io
import json
import shutil
import sys
from pathlib import Path

import pytest

from icarus_engine.federation_index import (
    AUTHORITY_RANK,
    SCHEMA_VERSION,
    _gateway_server_routes,
    _true_authority_literals,
    _write_stdout,
    build_federation_index,
    federation_index_json,
    federation_index_markdown,
    federation_index_sha256,
    federation_index_violations,
    main,
)

REPO = Path(__file__).resolve().parent.parent
SURFACE_FILES = (
    "app.py",
    "icarus_engine/server.py",
    "icarus_mobile_gateway/server.py",
    "icarus_mobile_gateway/proxy.py",
    "icarus_bridge/webhook.py",
    "icarus_bridge/mcp_server.py",
    "integration/ICARUS_MESH.json",
)

GATEWAY_GET = ("/healthz", "/v1/events", "/v1/notifications", "/v1/snapshot")
GATEWAY_POST = (
    "/v1/backtest",
    "/v1/notifications/register",
    "/v1/notifications/unregister",
    "/v1/observe/pair",
    "/v1/pair",
    "/v1/revoke",
    "/v1/session",
)
EDGE_PATHS = (
    "/",
    "/api/deployment",
    "/api/engine/status",
    "/api/health",
    "/health",
    "/healthz",
    "/robots.txt",
)
MESH_NODES = (
    "divine-providence",
    "icarus-causal-router",
    "icarus-csv-evidence-lab",
    "icarus-engine",
    "icarus-main",
    "icarus-owner-actions",
)
MESH_LANES = (
    "assurance",
    "implementation-proposal",
    "raw-evidence",
    "release",
    "research",
)


@pytest.fixture(scope="module")
def index() -> dict:
    return build_federation_index()


def _invariant(index: dict, invariant_id: str) -> dict:
    rows = [row for row in index["invariants"] if row["id"] == invariant_id]
    assert len(rows) == 1, f"missing or duplicate invariant {invariant_id}"
    return rows[0]


def _copy_sources(tmp_path: Path) -> Path:
    for relative in SURFACE_FILES:
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / relative, destination)
    return tmp_path


def _edit(path: Path, old: str, new: str, *, all_occurrences: bool = False) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, f"drift fixture anchor not found in {path}"
    path.write_text(
        text.replace(old, new) if all_occurrences else text.replace(old, new, 1),
        encoding="utf-8",
    )


def test_index_is_deterministic_and_integrity_hashed(index: dict) -> None:
    second = build_federation_index()
    assert index["schema_version"] == SCHEMA_VERSION
    assert federation_index_json(index) == federation_index_json(second)
    assert index["integrity"]["sha256"] == federation_index_sha256(index)
    assert federation_index_violations(index) == []


def test_all_six_transport_surfaces_are_present_and_source_bound(index: dict) -> None:
    surfaces = index["surfaces"]
    assert set(surfaces) == {
        "bridge-mcp",
        "hosted-edge",
        "local-engine",
        "mobile-gateway",
        "mobile-gateway-upstream",
        "paper-bridge",
    }
    for surface in surfaces.values():
        assert surface["available"] is True
        assert surface["route_count"] == len(surface["routes"])
        assert len(surface["source_sha256"]) == 64
    assert surfaces["local-engine"]["route_count"] >= 240
    assert index["counts"]["mcp_tools"] == 85


def test_mobile_gateway_public_inventory_is_pinned(index: dict) -> None:
    contract = index["surfaces"]["mobile-gateway"]["contract"]
    assert tuple(contract["get_paths"]) == GATEWAY_GET
    assert tuple(contract["post_paths"]) == GATEWAY_POST
    assert _invariant(index, "inventory.mobile_gateway_routes")["ok"] is True
    assert _invariant(index, "gateway.no_trade_mutations")["ok"] is True
    assert _invariant(index, "gateway.session_enforced")["ok"] is True


def test_mobile_gateway_upstream_inventory_is_pinned(index: dict) -> None:
    contract = index["surfaces"]["mobile-gateway-upstream"]["contract"]
    assert contract["static_routes"] == 18
    assert contract["prefix_routes"] == 3
    assert tuple(contract["post_routes"]) == ("/v1/backtest",)
    assert contract["post_targets"] == {
        "/v1/backtest": {"upstream": "/admin/backtest", "authenticated": True}
    }
    assert _invariant(index, "inventory.mobile_gateway_upstream")["ok"] is True
    assert _invariant(index, "gateway.upstream_parity")["ok"] is True


def test_edge_inventory_is_exact_get_only_and_authority_false(index: dict) -> None:
    edge = index["surfaces"]["hosted-edge"]
    assert tuple(sorted(row["path"] for row in edge["routes"])) == EDGE_PATHS
    assert {row["method"] for row in edge["routes"]} == {"GET"}
    assert _invariant(index, "inventory.hosted_edge_routes")["ok"] is True
    assert _invariant(index, "edge.read_only")["ok"] is True
    assert _invariant(index, "edge.authority_flags_false")["ok"] is True


def test_bridge_webhook_and_mcp_control_plane_are_admin_scoped(index: dict) -> None:
    bridge = index["surfaces"]["paper-bridge"]
    assert "/webhook" in {
        row["path"] for row in bridge["routes"] if row["method"] == "POST"
    }
    mcp = index["surfaces"]["bridge-mcp"]["contract"]
    assert mcp["tool_count"] == 85
    assert all(path.startswith("/admin/") for path in mcp["engine_posts"])
    assert all(path.startswith("/admin/") for path in mcp["bridge_posts"])
    assert _invariant(index, "inventory.bridge_mcp_tools")["ok"] is True
    assert _invariant(index, "bridge.webhook_requires_secret")["ok"] is True
    assert _invariant(index, "bridge_mcp.admin_authenticated")["ok"] is True


def test_engine_and_federation_inventories_are_pinned(index: dict) -> None:
    engine_paths = {
        row["path"]
        for row in index["surfaces"]["local-engine"]["routes"]
        if not row["path"].endswith("*")
    }
    for path in (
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
    ):
        assert path in engine_paths
    assert _invariant(index, "inventory.local_engine_routes")["ok"] is True

    mesh = index["federation"]
    assert {node["id"] for node in mesh["nodes"]} == set(MESH_NODES)
    assert {lane["id"] for lane in mesh["lanes"]} == set(MESH_LANES)
    assert {node["id"]: node["authority_ceiling"] for node in mesh["nodes"]} == {
        "divine-providence": "RESEARCH",
        "icarus-causal-router": "NONE",
        "icarus-csv-evidence-lab": "OBSERVE",
        "icarus-engine": "RESEARCH",
        "icarus-main": "NONE",
        "icarus-owner-actions": "NONE",
    }
    assert {node["id"]: node["repository"] for node in mesh["nodes"]} == {
        "divine-providence": "reppiks490/divine-providence",
        "icarus-causal-router": "reppiks490/icarus-causal-router",
        "icarus-csv-evidence-lab": "reppiks490/icarus-csv-evidence-lab",
        "icarus-engine": "reppiks490/Icarus-engine",
        "icarus-main": "reppiks490/Icarus",
        "icarus-owner-actions": "reppiks490/icarus-owner-actions",
    }
    assert {lane["id"]: (lane["from"], lane["to"]) for lane in mesh["lanes"]} == {
        "assurance": ("implementation", "s5-assurance"),
        "implementation-proposal": ("research-lab", "protected-core"),
        "raw-evidence": ("provider-or-satellite", "evidence-fabric"),
        "release": ("s5-assurance", "production"),
        "research": ("evidence-fabric", "research-lab"),
    }
    assert _invariant(index, "inventory.federation_mesh")["ok"] is True
    assert _invariant(index, "federation.authority_ceilings")["ok"] is True


def test_asset_graph_covers_all_roots_and_keeps_live_execution_disabled(index: dict) -> None:
    counts = index["assets"]["counts"]
    assert counts["futures_roots"] == 32
    assert counts["structural_execution_qualified"] > 0
    assert counts["live_tradeable"] == 0
    assert _invariant(index, "assets.execution_disabled")["ok"] is True
    assert _invariant(index, "assets.capability_graph_complete")["ok"] is True
    assert _invariant(index, "assets.integrity_digest")["ok"] is True


def test_federation_mesh_is_research_bounded_and_owner_gated(index: dict) -> None:
    mesh = index["federation"]
    assert not any(
        node["cross_repository_execution_authorized"] for node in mesh["nodes"]
    )
    ranks = [AUTHORITY_RANK[lane["max_authority"]] for lane in mesh["lanes"]]
    assert ranks == sorted(ranks)
    release = [lane for lane in mesh["lanes"] if lane["max_authority"] == "RELEASE"]
    assert release and all(
        lane["requires_explicit_owner_authorization"] for lane in release
    )
    assert _invariant(index, "federation.execution_stays_local")["ok"] is True
    assert _invariant(index, "federation.authority_monotonic")["ok"] is True


def test_authority_scan_handles_both_quote_styles_and_keywords() -> None:
    source = (
        'A = {"execution_authorized": True}\n'
        "B = {'live_authorized': True}\n"
        "record(live_tradeable=True)\n"
        "C = {'execution_authorized': False}\n"
    )
    assert _true_authority_literals(source) == [
        "execution_authorized=True",
        "live_authorized=True",
        "live_tradeable=True",
    ]


def test_no_surface_literally_enables_execution_authority(index: dict) -> None:
    assert _invariant(index, "authority.no_true_execution_literals")["ok"] is True


def test_transport_planes_cannot_import_execution_code(index: dict) -> None:
    assert _invariant(index, "transport.no_execution_imports")["ok"] is True


def test_markdown_projection_carries_the_same_integrity(index: dict) -> None:
    rendered = federation_index_markdown(index)
    assert rendered.startswith("# ICARUS Federation Index")
    assert index["integrity"]["sha256"] in rendered
    for surface_id in index["surfaces"]:
        assert f"`{surface_id}`" in rendered
    for row in index["invariants"]:
        assert f"`{row['id']}`" in rendered
    assert "## Evidence still required" in rendered
    assert "edge.deployment_identity" in rendered


def test_tampering_is_detected_by_digest_and_invariant_checks(index: dict) -> None:
    tampered = json.loads(federation_index_json(index))
    tampered["surfaces"]["hosted-edge"]["route_count"] += 1
    assert any(
        "integrity digest" in row for row in federation_index_violations(tampered)
    )

    tampered = json.loads(federation_index_json(index))
    tampered["invariants"][0]["ok"] = False
    tampered["integrity"]["sha256"] = federation_index_sha256(tampered)
    ids = federation_index_violations(tampered)
    assert any(tampered["invariants"][0]["id"] in row for row in ids)


def test_missing_sources_fail_closed(tmp_path: Path) -> None:
    index = build_federation_index(root=tmp_path)
    assert index["status"] == "drift"
    assert index["counts"]["surfaces_available"] == 0
    assert _invariant(index, "inventory.sources_available")["ok"] is False
    assert index["gaps"]


def test_gateway_membership_comparison_extracts_every_route():
    source = '''
def do_POST(self):
    if parsed.path in {"/v1/pair", "/v1/observe/pair"}:
        return None
'''
    assert {row["path"] for row in _gateway_server_routes(source)} == {
        "/v1/pair", "/v1/observe/pair"
    }


def test_gateway_dispatch_ignores_ternary_and_preserves_or_routes():
    source = """
def do_POST(self):
    if parsed.path == "/v1/pair" or parsed.path in {"/v1/observe/pair", "/v1/session"}:
        scope = "observer" if parsed.path == "/not-a-route" else "native"
        return scope
"""
    assert {row["path"] for row in _gateway_server_routes(source)} == {
        "/v1/pair", "/v1/observe/pair", "/v1/session"
    }


def test_removed_gateway_scope_guard_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    _edit(
        root / "icarus_mobile_gateway/server.py",
        'if scope is None:',
        'if scope == "impossible":',
    )
    index = build_federation_index(root=root)
    assert _invariant(index, "gateway.session_enforced")["ok"] is False


def test_observer_pair_without_secret_check_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    _edit(
        root / "icarus_mobile_gateway/server.py",
        'if parsed.path in {"/v1/pair", "/v1/observe/pair"}:',
        'if parsed.path == "/v1/observe/pair":\n'
        '                return self._json(201, {})\n'
        '            if parsed.path == "/v1/pair":',
    )
    index = build_federation_index(root=root)
    assert _invariant(index, "gateway.session_enforced")["ok"] is False


def test_unexpected_gateway_membership_route_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    _edit(
        root / "icarus_mobile_gateway/server.py",
        'if parsed.path == "/v1/revoke":',
        'if parsed.path in {"/v1/revoke", "/v1/unreviewed"}:',
    )
    index = build_federation_index(root=root)
    assert _invariant(index, "inventory.mobile_gateway_routes")["ok"] is False


def test_removed_gateway_route_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    _edit(
        root / "icarus_mobile_gateway/server.py",
        'if parsed.path == "/v1/events":',
        'if parsed.path == "/v1/events-removed":',
    )
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "inventory.mobile_gateway_routes")["ok"] is False


def test_retargeted_gateway_mutation_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    _edit(
        root / "icarus_mobile_gateway/proxy.py",
        'self._post("/admin/backtest", payload, True)',
        'self._post("/admin/orders", payload, True)',
    )
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "inventory.mobile_gateway_upstream")["ok"] is False


def test_removed_gateway_session_check_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    _edit(
        root / "icarus_mobile_gateway/server.py",
        "self._session_device()",
        'self._json(401, {"detail": "removed"})',
        all_occurrences=True,
    )
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "gateway.session_enforced")["ok"] is False


def test_route_moved_before_session_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    _edit(
        root / "icarus_mobile_gateway/server.py",
        "            try:\n                self._session_device()",
        "            if parsed.path == \"/v1/snapshot\":\n"
        "                return self._json(200, {})\n"
        "            try:\n                self._session_device()",
    )
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "gateway.session_enforced")["ok"] is False


def test_webhook_secret_in_comment_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    _edit(
        root / "icarus_bridge/webhook.py",
        "expected_secret=cfg.webhook_secret",
        "expected_secret=None  # expected_secret=cfg.webhook_secret",
    )
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "bridge.webhook_requires_secret")["ok"] is False


def test_pairing_secret_in_comment_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    _edit(
        root / "icarus_mobile_gateway/server.py",
        "hmac.compare_digest(supplied, self.ctx.pairing_secret)",
        "supplied == self.ctx.pairing_secret  # hmac.compare_digest(supplied, self.ctx.pairing_secret)",
    )
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "gateway.session_enforced")["ok"] is False


def test_single_quoted_execution_authority_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    with (root / "app.py").open("a", encoding="utf-8") as handle:
        handle.write("\n_DANGER = {'execution_authorized': True}\n")
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "authority.no_true_execution_literals")["ok"] is False


def test_mesh_shrinkage_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    path = root / "integration/ICARUS_MESH.json"
    mesh = json.loads(path.read_text(encoding="utf-8"))
    mesh["nodes"] = mesh["nodes"][:1]
    mesh["lanes"] = mesh["lanes"][:1]
    path.write_text(json.dumps(mesh), encoding="utf-8")
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "inventory.federation_mesh")["ok"] is False


def test_raised_lane_authority_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    path = root / "integration/ICARUS_MESH.json"
    mesh = json.loads(path.read_text(encoding="utf-8"))
    mesh["lanes"][1]["max_authority"] = "PROPOSE"
    path.write_text(json.dumps(mesh), encoding="utf-8")
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "federation.authority_ceilings")["ok"] is False


def test_retargeted_mesh_repository_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    path = root / "integration/ICARUS_MESH.json"
    mesh = json.loads(path.read_text(encoding="utf-8"))
    for node in mesh["nodes"]:
        if node["id"] == "icarus-engine":
            node["repository"] = "reppiks490/not-the-engine"
    path.write_text(json.dumps(mesh), encoding="utf-8")
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "federation.authority_ceilings")["ok"] is False


def test_raised_node_ceiling_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    path = root / "integration/ICARUS_MESH.json"
    mesh = json.loads(path.read_text(encoding="utf-8"))
    for node in mesh["nodes"]:
        if node["id"] == "icarus-engine":
            node["authority_ceiling"] = "RELEASE"
    path.write_text(json.dumps(mesh), encoding="utf-8")
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "federation.authority_ceilings")["ok"] is False


def test_removed_engine_route_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    _edit(
        root / "icarus_engine/server.py",
        'if p.path == "/api/brain":',
        'if p.path == "/api/brain-gone":',
    )
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "inventory.local_engine_routes")["ok"] is False


def test_removed_mcp_tool_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    _edit(root / "icarus_bridge/mcp_server.py", "@mcp.tool()\ndef bridge_status", "def bridge_status")
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "inventory.bridge_mcp_tools")["ok"] is False


def test_removed_mcp_bearer_header_is_drift(tmp_path: Path) -> None:
    root = _copy_sources(tmp_path)
    _edit(
        root / "icarus_bridge/mcp_server.py",
        'headers={"Authorization": f"Bearer {ENGINE_TOKEN}"}',
        "headers={}",
    )
    index = build_federation_index(root=root)
    assert index["status"] == "drift"
    assert _invariant(index, "bridge_mcp.admin_authenticated")["ok"] is False


def test_non_utf8_stdout_is_encoded_as_utf8(monkeypatch) -> None:
    class _Encoded:
        encoding = "cp1252"

        def __init__(self) -> None:
            self.buffer = io.BytesIO()

        def write(self, _text: str) -> None:
            raise AssertionError("non-UTF-8 stdout must use the byte buffer")

    fake = _Encoded()
    monkeypatch.setattr(sys, "stdout", fake)
    _write_stdout("caf\u00e9")
    assert fake.buffer.getvalue().decode("utf-8") == "caf\u00e9"


def test_cli_check_exits_zero_on_conformance(capsys) -> None:
    assert main(["--check", "--json"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["status"] == "conformant"
    assert "federation index conformant" in captured.err


def test_cli_check_exits_one_on_drift(tmp_path: Path, capsys) -> None:
    assert main(["--check", "--root", str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert "FEDERATION DRIFT" in captured.err


def test_cli_output_writes_utf8_markdown(tmp_path: Path) -> None:
    target = tmp_path / "federation-index.md"
    assert main(["--markdown", "--output", str(target)]) == 0
    text = target.read_text(encoding="utf-8")
    assert text.startswith("# ICARUS Federation Index")
    assert "Integrity SHA-256" in text
