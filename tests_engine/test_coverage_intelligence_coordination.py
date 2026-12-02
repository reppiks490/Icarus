"""Contract tests for presence leases and incident-room identity.

``CapabilityPresenceRegistry`` is process-local and time-bounded: a lease must
expire exactly at its deadline, matching must require every capability, and a
full registry must refuse new principals without dropping existing leases.
"""
from __future__ import annotations

import pytest

from icarus_engine.intelligence_coordination import (
    MAX_ROOM_MEMBERS,
    CapabilityPresenceRegistry,
    incident_room_id,
)


def test_advertise_normalises_capabilities_and_returns_the_expiry():
    registry = CapabilityPresenceRegistry()
    lease = registry.advertise(
        principal_id="agent-a", principal_kind="agent",
        capabilities=["Risk ", "risk", "MARKET"], ttl_seconds=30, now_monotonic=100.0,
    )
    assert lease.capabilities == ("market", "risk")
    assert lease.expires_monotonic == 130.0
    assert lease.status == "available"
    assert registry.list(now_monotonic=129.9) == (lease,)


def test_lease_expires_exactly_at_its_deadline():
    registry = CapabilityPresenceRegistry()
    registry.advertise(principal_id="agent-a", principal_kind="agent",
                       capabilities=["risk"], ttl_seconds=10, now_monotonic=100.0)
    assert len(registry.list(now_monotonic=109.999)) == 1
    assert registry.list(now_monotonic=110.0) == ()


def test_match_requires_every_capability_and_available_status():
    registry = CapabilityPresenceRegistry()
    registry.advertise(principal_id="a", principal_kind="agent",
                       capabilities=["risk", "market"], now_monotonic=0.0)
    registry.advertise(principal_id="b", principal_kind="agent",
                       capabilities=["risk"], now_monotonic=0.0)
    registry.advertise(principal_id="c", principal_kind="agent",
                       capabilities=["risk", "market"], status="busy", now_monotonic=0.0)
    matches = registry.match(["RISK"], now_monotonic=0.0)
    assert [lease.principal_id for lease in matches] == ["a", "b"]
    assert [lease.principal_id for lease in registry.match(["risk", "market"], now_monotonic=0.0)] == ["a"]
    assert [lease.principal_id for lease in registry.match(["market"], now_monotonic=0.0)] == ["a"]


def test_full_registry_refuses_new_principals_but_allows_refresh():
    registry = CapabilityPresenceRegistry(max_principals=2)
    registry.advertise(principal_id="a", principal_kind="agent",
                       capabilities=["risk"], now_monotonic=0.0)
    registry.advertise(principal_id="b", principal_kind="agent",
                       capabilities=["risk"], now_monotonic=0.0)
    with pytest.raises(ValueError, match="full"):
        registry.advertise(principal_id="c", principal_kind="agent",
                           capabilities=["risk"], now_monotonic=0.0)
    refreshed = registry.advertise(principal_id="a", principal_kind="agent",
                                   capabilities=["market"], now_monotonic=1.0)
    assert refreshed.capabilities == ("market",)


def test_withdraw_reports_whether_a_lease_existed():
    registry = CapabilityPresenceRegistry()
    registry.advertise(principal_id="a", principal_kind="human",
                       capabilities=["review"], now_monotonic=0.0)
    assert registry.withdraw("a") is True
    assert registry.withdraw("a") is False


@pytest.mark.parametrize("kwargs", [
    {"max_principals": 0},
    {"max_principals": True},
    {"max_ttl_seconds": 9},
    {"max_ttl_seconds": 3601},
])
def test_registry_bounds_are_enforced(kwargs):
    with pytest.raises(ValueError):
        CapabilityPresenceRegistry(**kwargs)


def test_advertise_rejects_invalid_identity_capabilities_and_ttl():
    registry = CapabilityPresenceRegistry()
    common = dict(principal_id="a", principal_kind="agent", now_monotonic=0.0)
    with pytest.raises(ValueError):
        registry.advertise(capabilities=["risk"], principal_kind="robot", **{k: v for k, v in common.items() if k != "principal_kind"})
    with pytest.raises(ValueError):
        registry.advertise(capabilities="risk", **common)
    with pytest.raises(ValueError):
        registry.advertise(capabilities=[f"c{i}" for i in range(33)], **common)
    with pytest.raises(ValueError):
        registry.advertise(capabilities=["risk"], ttl_seconds=9, **common)
    with pytest.raises(ValueError):
        registry.advertise(capabilities=["risk"], status="offline", **common)


def test_incident_room_id_is_stable_per_work_and_rejects_bad_input():
    assert incident_room_id("work-1") == incident_room_id("work-1")
    assert incident_room_id("work-1") != incident_room_id("work-2")
    assert len(incident_room_id("work-1")) == 64
    with pytest.raises(ValueError):
        incident_room_id("")
    with pytest.raises(ValueError):
        incident_room_id("x" * (MAX_ROOM_MEMBERS + 1))


def test_match_rejects_none_capabilities():
    registry = CapabilityPresenceRegistry()
    with pytest.raises(ValueError):
        registry.match(None)
