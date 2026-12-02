from __future__ import annotations


def _e(eid, value, *, kind="observed", received="2026-10-01T14:00:01Z"):
    return {"evidence_id":eid,"kind":kind,"subject":"NQ:liquidity","value":{"asset":"NQ",**value},"source":{"subsystem":"argus","source_repo":"reppiks490/Icarus","source_commit":"a"*40,"source_record_id":eid},"observed_at":"2026-10-01T14:00:00Z","received_at":received,"calculated_at":received,"confidence":0.8,"quality":0.9}


def test_true_depth_is_exposed_only_from_observed_depth_evidence():
    from icarus_engine.apex.liquidity import liquidity_topology
    out=liquidity_topology([_e("d",{"price":25000.0,"depth":120.0,"spread":0.25})],asset="NQ",as_of="2026-10-01T14:01:00Z",price_grid=[25000.0])
    assert out["depth_status"] == "OBSERVED"
    assert out["cells"][0]["depth"] == 120.0
    assert out["depth_levels"] == 1 and out["book_status"] == "SINGLE_LEVEL"


def test_proxy_only_evidence_never_manufactures_depth():
    from icarus_engine.apex.liquidity import liquidity_topology
    out=liquidity_topology([_e("p",{"price":25000.0,"fragility":0.7,"proxy":True},kind="derived")],asset="NQ",as_of="2026-10-01T14:01:00Z",price_grid=[25000.0])
    assert out["depth_status"] == "UNAVAILABLE"
    assert out["cells"][0]["depth"] is None
    assert "fragility" in out["proxy_fields"]


def test_fidelity_is_tagged_and_proxy_only_topology_refuses_depth_simulations():
    import pytest

    from icarus_engine.apex.liquidity import liquidity_topology
    from icarus_engine.feeds.fidelity import FidelityError

    observed = liquidity_topology(
        [_e("d1", {"price": 25000.0, "depth": 120.0}), _e("d2", {"price": 25001.0, "depth": 80.0})],
        asset="NQ", as_of="2026-10-01T14:01:00Z", price_grid=[25000.0, 25001.0],
        simulation="book_pressure",
    )
    assert observed["fidelity"]["resolution"] == "l2_book"
    assert observed["fidelity"]["supported"] is True
    assert observed["book_status"] == "OBSERVED" and observed["depth_levels"] == 2

    proxy = liquidity_topology(
        [_e("p", {"price": 25000.0, "fragility": 0.7, "proxy": True}, kind="derived")],
        asset="NQ", as_of="2026-10-01T14:01:00Z", price_grid=[25000.0],
    )
    assert proxy["fidelity"]["resolution"] == "bars_intraday"

    with pytest.raises(FidelityError):
        liquidity_topology(
            [_e("p", {"price": 25000.0, "fragility": 0.7, "proxy": True}, kind="derived")],
            asset="NQ", as_of="2026-10-01T14:01:00Z", price_grid=[25000.0],
            simulation="book_pressure",
        )


def test_depth_off_the_price_grid_still_counts_toward_the_book_tag():
    from icarus_engine.apex.liquidity import liquidity_topology

    out = liquidity_topology(
        [_e("d1", {"price": 26000.0, "depth": 40.0}), _e("d2", {"price": 26100.0, "depth": 25.0})],
        asset="NQ", as_of="2026-10-01T14:01:00Z", price_grid=[25000.0],
    )
    assert out["depth_status"] == "OBSERVED"
    assert out["depth_levels"] == 2
    assert out["fidelity"]["resolution"] == "l2_book"
    assert out["cells"][0]["depth"] is None      # not invented on the wrong price


def test_one_depth_level_is_observed_but_cannot_support_a_book_simulation():
    import pytest

    from icarus_engine.apex.liquidity import liquidity_topology
    from icarus_engine.feeds.fidelity import FidelityError

    one = liquidity_topology(
        [_e("d", {"price": 25000.0, "depth": 120.0})],
        asset="NQ", as_of="2026-10-01T14:01:00Z", price_grid=[25000.0],
    )
    assert one["depth_status"] == "OBSERVED"
    assert one["book_status"] == "SINGLE_LEVEL" and one["depth_levels"] == 1
    assert one["fidelity"]["resolution"] == "bars_intraday"

    with pytest.raises(FidelityError):
        liquidity_topology(
            [_e("d", {"price": 25000.0, "depth": 120.0})],
            asset="NQ", as_of="2026-10-01T14:01:00Z", price_grid=[25000.0],
            simulation="book_pressure",
        )


def test_stale_future_receipt_is_excluded():
    from icarus_engine.apex.liquidity import liquidity_topology
    out=liquidity_topology([_e("d",{"price":25000.0,"depth":120.0},received="2026-10-01T15:00:00Z")],asset="NQ",as_of="2026-10-01T14:01:00Z",price_grid=[25000.0])
    assert out["cells"][0]["depth"] is None


def test_non_finite_depth_never_counts_as_a_book_level():
    from icarus_engine.apex.liquidity import liquidity_topology

    out = liquidity_topology(
        [_e("d1", {"price": 26000.0, "depth": float("nan")}), _e("d2", {"price": 26100.0, "depth": "deep"})],
        asset="NQ", as_of="2026-10-01T14:01:00Z", price_grid=[25000.0],
    )
    assert out["depth_levels"] == 0 and out["book_status"] == "UNAVAILABLE"
    assert out["fidelity"]["resolution"] == "bars_intraday"
