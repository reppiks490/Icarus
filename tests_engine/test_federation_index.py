"""Contract tests for the whole-federation capability index."""
from __future__ import annotations

import json

import pytest

from icarus_engine.federation_index import (
    AUTHORITY_RANK,
    SCHEMA_VERSION,
    build_federation_index,
    federation_index_json,
    federation_index_markdown,
    federation_index_sha256,
    federation_index_violations,
    main,
)


@pytest.fixture(scope="module")
def index() -> dict:
    return build_federation_index()


def _invariant(index: dict, invariant_id: str) -> dict:
    rows = [row for row in index["invariants"] if row["id"] == invariant_id]
    assert len(rows) == 1, f"missing or duplicate invariant {invariant_id}"
    return rows[0]


def test_index_is_deterministic_and_integrity_hashed(index: dict) -> None:
    second = build_federation_index()
    assert index["schema_version"] == SCHEMA_VERSION
    assert federation_index_json(index) == federation_index_json(second)
    assert index["integrity"]["sha256"] == federation_index_sha256(index)
    assert federation_index_violations(index) == []


def test_every_transport_surface_is_present_and_source_bound(index: dict) -> None:
    surfaces = index["surfaces"]
    assert set(surfaces) == {"local-engine", "mobile-gateway", "hosted-edge", "paper-bridge"}
    for surface in surfaces.values():
        assert surface["available"] is True
        assert surface["route_count"] == len(surface["routes"])
        assert len(surface["source_sha256"]) == 64
    assert surfaces["local-engine"]["route_count"] > 100


def test_edge_is_get_only_and_declares_no_execution_authority(index: dict) -> None:
    edge = index["surfaces"]["hosted-edge"]
    assert {row["method"] for row in edge["routes"]} == {"GET"}
    assert "/api/engine/status" in {row["path"] for row in edge["routes"]}
    assert _invariant(index, "edge.read_only")["ok"] is True
    assert _invariant(index, "edge.authority_flags_false")["ok"] is True


def test_gateway_exposes_only_the_rate_limited_backtest_mutation(index: dict) -> None:
    gateway = index["surfaces"]["mobile-gateway"]
    posts = [row for row in gateway["routes"] if row["method"] == "POST"]
    assert [row["path"] for row in posts] == ["/v1/backtest"]
    assert all(row["authenticated"] for row in posts)
    assert _invariant(index, "gateway.trade_mutations_blocked")["ok"] is True


def test_every_gateway_upstream_resolves_to_a_real_engine_route(index: dict) -> None:
    contract = index["surfaces"]["mobile-gateway"]["contract"]
    engine = index["surfaces"]["local-engine"]["routes"]
    exact = {row["path"] for row in engine if not row["path"].endswith("*")}
    prefixes = tuple(row["path"][:-1] for row in engine if row["path"].endswith("*"))
    unresolved = []
    for target in contract["upstream_targets"]:
        bare = target[:-1] if target.endswith("*") else target
        if bare in exact or any(bare.startswith(prefix) for prefix in prefixes):
            continue
        unresolved.append(target)
    assert unresolved == []
    assert _invariant(index, "gateway.upstream_parity")["ok"] is True


def test_paper_bridge_webhook_is_secret_guarded(index: dict) -> None:
    bridge = index["surfaces"]["paper-bridge"]
    assert "/webhook" in {
        row["path"] for row in bridge["routes"] if row["method"] == "POST"
    }
    assert _invariant(index, "bridge.webhook_requires_secret")["ok"] is True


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
    assert mesh["available"] is True
    assert mesh["nodes"]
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
    violations = federation_index_violations(tampered)
    assert any("integrity digest" in row for row in violations)

    tampered = json.loads(federation_index_json(index))
    tampered["invariants"][0]["ok"] = False
    tampered["integrity"]["sha256"] = federation_index_sha256(tampered)
    violations = federation_index_violations(tampered)
    assert any(tampered["invariants"][0]["id"] in row for row in violations)


def test_missing_sources_fail_closed(tmp_path) -> None:
    index = build_federation_index(root=tmp_path)
    assert index["status"] == "drift"
    assert index["counts"]["surfaces_available"] == 0
    assert _invariant(index, "surfaces.sources_available")["ok"] is False
    assert index["gaps"]


def test_cli_check_exits_zero_on_conformance(capsys) -> None:
    assert main(["--check", "--json"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["status"] == "conformant"
    assert "federation index conformant" in captured.err
