import sqlite3
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from icarus_engine.mffu_ninjatrader_bridge import MffuBridge as _MffuBridge


def MffuBridge(*args, **kwargs):
    kwargs.setdefault("profile_binding_key_provider", lambda: b"k" * 32)
    return _MffuBridge(*args, **kwargs)


def config():
    return {
        "connection_id": "mffu_eval_50k",
        "program": "Rapid EOD",
        "stage": "Evaluation",
        "size_usd": 50000,
        "variant": "Default: no Daily Loss Limit",
        "account_name": "Sim101",
        "owner_attested": True,
    }


def snapshot(**overrides):
    row = {
        "schema_version": "icarus.mffu-ninjatrader/1",
        "platform": "NinjaTrader",
        "connection_name": "My NinjaTrader",
        "connection_mode": "Simulation",
        "connected": True,
        "account_name": "Sim101",
        "account_type": "Simulation",
        "currency": "USD",
        "cash": 50000.0,
        "net_liquidation": 50000.0,
        "unrealized_pnl": 0.0,
        "realized_pnl": 250.0,
        "gross_realized_pnl": 255.0,
        "buying_power": 50000.0,
        "initial_margin": 0.0,
        "maintenance_margin": 0.0,
        "intraday_margin": 0.0,
        "excess_initial_margin": 50000.0,
        "excess_maintenance_margin": 50000.0,
        "excess_intraday_margin": 50000.0,
        "positions": [],
        "open_orders": [],
        "execution_count": 0,
    }
    row.update(overrides)
    return row


def paired(clock):
    bridge = MffuBridge(clock=clock)
    result = bridge.pair(config())
    token = bridge.exchange(result["pairing_code"])["bridge_token"]
    return bridge, token


def test_pairing_is_single_use_and_owner_gated():
    bridge = MffuBridge(clock=lambda: 1000)
    with pytest.raises(ValueError):
        bridge.pair(dict(config(), owner_attested=False))
    code = bridge.pair(config())["pairing_code"]
    bridge.exchange(code)
    with pytest.raises(ValueError):
        bridge.exchange(code)


@pytest.mark.parametrize("overrides", [
    {"program": "Pro 50K One Day", "stage": "Evaluation", "size_usd": 25000, "variant": "Default: no Daily Loss Limit"},
    {"program": "Builder", "stage": "Evaluation", "size_usd": 25000, "variant": "Alternate MLL add-on: exact agreement required"},
    {"program": "Builder", "stage": "Evaluation", "size_usd": 25000, "variant": "Unknown variant"},
    {"program": "Pro", "stage": "Evaluation", "size_usd": 50000, "variant": "Unknown variant"},
    {"program": "Pro 50K One Day", "stage": "Evaluation", "size_usd": 50000, "variant": "Unknown variant"},
    {"program": "Pro 50K One Day", "stage": "Evaluation", "size_usd": 50000, "variant": "One Day"},
])
def test_pairing_rejects_unresolved_exact_program_size_and_variant(overrides):
    bridge = MffuBridge(clock=lambda: 1000.0)
    with pytest.raises(ValueError, match="MFFU program selection is not pairable"):
        bridge.pair(dict(config(), **overrides))


def test_pairing_requires_explicit_pro_one_day_size():
    bridge = MffuBridge(clock=lambda: 1000.0)
    with pytest.raises(ValueError, match="exact account size"):
        bridge.pair(dict(config(), program="Pro 50K One Day", size_usd=None))


def test_pairing_accepts_pro_one_day_catalog_default_variant():
    bridge = MffuBridge(clock=lambda: 1000.0)
    result = bridge.pair(dict(config(), program="Pro 50K One Day", size_usd=50000, variant="Default / no add-on"))
    assert result["pairing_code"]


def test_pairing_rejects_pro_one_day_sim_funded_stage():
    bridge = MffuBridge(clock=lambda: 1000.0)
    with pytest.raises(ValueError, match="PRO_ONE_DAY_VARIANT_IS_EVALUATION_ONLY"):
        bridge.pair(dict(
            config(), program="Pro 50K One Day", stage="Sim Funded", size_usd=50000,
            variant="Default / no add-on",
        ))


def test_exchange_readback_binding_is_stable_opaque_and_profile_scoped():
    bridge = MffuBridge(clock=lambda: 1000.0)

    def exchange(profile):
        pairing = bridge.pair(profile)
        return pairing["pairing_code"], bridge.exchange(pairing["pairing_code"])

    first_code, first = exchange(config())
    _, same_profile = exchange(config())
    _, different_connection = exchange(dict(config(), connection_id="mffu_other_profile"))
    _, different_account = exchange(dict(config(), account_name="Sim202"))

    assert set(first) == {"bridge_token", "expires_in_seconds", "readback_binding_id"}
    assert first["readback_binding_id"].startswith("mffu-readback-v2:")
    assert len(first["readback_binding_id"].split(":", 1)[1]) == 64
    assert first["readback_binding_id"] == same_profile["readback_binding_id"]
    assert first["readback_binding_id"] == different_connection["readback_binding_id"]
    assert first["readback_binding_id"] != different_account["readback_binding_id"]
    serialized = json.dumps(first)
    assert first_code not in serialized
    assert "mffu_eval_50k" not in serialized
    assert "Sim101" not in serialized
    assert "account_session" not in serialized
    assert "pairing_code" not in serialized


def test_readback_binding_changes_for_each_resolver_approved_profile_dimension():
    base = dict(config(), program="Rapid EOD", stage="Evaluation", size_usd=25000,
                variant="Default: no Daily Loss Limit")

    def binding(profile, *, endpoint="http://127.0.0.1:8791"):
        bridge = MffuBridge(clock=lambda: 1000.0, profile_binding_endpoint=endpoint)
        paired = bridge.pair(profile)
        return bridge.exchange(paired["pairing_code"])["readback_binding_id"]

    original = binding(base)
    variants = [
        dict(base, account_name="Sim202"),
        dict(base, program="Rapid", variant="Rapid 50K new purchase on/after 2026-12-08: default no DLL (4 mini / 40 micro Evaluation cap)", size_usd=50000),
        dict(base, stage="Sim Funded"),
        dict(base, size_usd=50000, variant="Default: no Daily Loss Limit"),
        dict(base, variant="Daily Loss Limit add-on: exact agreement required"),
    ]
    assert all(binding(profile) != original for profile in variants)
    assert binding(base, endpoint="http://127.0.0.1:8792") != original


def test_original_program_alias_and_resolver_purchase_cohort_are_binding_dimensions():
    bridge = MffuBridge(clock=lambda: 1000.0)
    ordinary = dict(config(), program="Pro", stage="Evaluation", size_usd=50000,
                    variant="Default / no add-on")
    one_day = dict(ordinary, program="Pro 50K One Day")
    assert bridge._profile_binding(ordinary) != bridge._profile_binding(one_day)

    generic_variant = dict(config(), program="Rapid", stage="Evaluation", size_usd=50000,
                           variant="Default: no Daily Loss Limit")
    new_purchase = dict(generic_variant, purchase_cohort="NEW_PURCHASE_ON_OR_AFTER_2026-12-08")
    legacy_purchase = dict(generic_variant, purchase_cohort="LEGACY_ACCOUNT_PRE_2026-12-08")
    assert bridge._profile_binding(new_purchase) != bridge._profile_binding(legacy_purchase)
    with pytest.raises(ValueError, match="exact program, stage, size, variant"):
        bridge.pair(dict(generic_variant, purchase_cohort="NEW_PURCHASE_ON_OR_AFTER_2026-12-08"))


def test_paired_runtime_session_requires_opaque_v2_binding():
    bridge = MffuBridge(clock=lambda: 1000.0)
    bridge.pair(config())
    profile = bridge._pairing[next(iter(bridge._pairing))][1]
    assert bridge._account_session(profile).startswith("mffu-profile-v2:")
    corrupted = dict(profile)
    corrupted.pop("_mffu_profile_binding")
    with pytest.raises(ValueError, match="paired MFFU profile binding is unavailable"):
        bridge._account_session(corrupted)


def test_duplicate_readback_event_cannot_cross_profile_or_endpoint_session(tmp_path):
    path = tmp_path / "normalized.sqlite3"
    key = lambda: b"k" * 32
    first = MffuBridge(clock=lambda: 1000.0, journal_path=path, readback_root=tmp_path,
                       profile_binding_key_provider=key)
    token = first.exchange(first.pair(config())["pairing_code"])["bridge_token"]
    first.ingest(token, snapshot())
    cross_profile_event = account_event(event_id="cross-profile-replay")
    cross_endpoint_event = account_event(event_id="cross-endpoint-replay")
    assert first.ingest_event(token, cross_profile_event)["accepted"] is True
    assert first.ingest_event(token, cross_endpoint_event)["accepted"] is True
    first.close()

    changed_profile = MffuBridge(clock=lambda: 1000.0, journal_path=path, readback_root=tmp_path,
                                 profile_binding_key_provider=key)
    changed_profile_token = changed_profile.exchange(changed_profile.pair(dict(
        config(), size_usd=25000, variant="Default: no Daily Loss Limit",
    ))["pairing_code"])["bridge_token"]
    changed_profile.ingest(changed_profile_token, snapshot())
    rejected = changed_profile.ingest_event(changed_profile_token, cross_profile_event)
    assert rejected["reason"] == "READBACK_PROFILE_BINDING_MISMATCH"
    profile_session = changed_profile._account_session(changed_profile._profile)
    assert changed_profile._journal.observation_count(profile_session, "account_event") == 0
    assert changed_profile._journal.broker_facts(profile_session) == []
    assert changed_profile.commands(changed_profile_token)["commands"] == []
    assert changed_profile.commands(changed_profile_token)["execution_authorized"] is False
    changed_profile.close()

    changed_endpoint = MffuBridge(
        clock=lambda: 1000.0, journal_path=path, readback_root=tmp_path,
        profile_binding_key_provider=key, profile_binding_endpoint="http://127.0.0.1:8792",
    )
    endpoint_token = changed_endpoint.exchange(changed_endpoint.pair(config())["pairing_code"])["bridge_token"]
    changed_endpoint.ingest(endpoint_token, snapshot())
    rejected = changed_endpoint.ingest_event(endpoint_token, cross_endpoint_event)
    assert rejected["reason"] == "READBACK_PROFILE_BINDING_MISMATCH"
    endpoint_session = changed_endpoint._account_session(changed_endpoint._profile)
    assert changed_endpoint._journal.observation_count(endpoint_session, "account_event") == 0
    assert changed_endpoint._journal.broker_facts(endpoint_session) == []
    assert changed_endpoint.commands(endpoint_token)["commands"] == []
    assert changed_endpoint.commands(endpoint_token)["execution_authorized"] is False
    changed_endpoint.close()


def test_legacy_account_only_receipt_blocks_new_profile_fact_rebinding(tmp_path, monkeypatch):
    path = tmp_path / "normalized.sqlite3"
    key = lambda: b"k" * 32
    legacy = MffuBridge(clock=lambda: 1000.0, journal_path=path, readback_root=tmp_path,
                        profile_binding_key_provider=key)
    token = legacy.exchange(legacy.pair(config())["pairing_code"])["bridge_token"]
    legacy.ingest(token, snapshot())
    original_record = legacy._readback_journal.record

    def record_v1(account_name, event, received_at, *, profile_binding=None):
        return original_record(account_name, event, received_at)

    monkeypatch.setattr(legacy._readback_journal, "record", record_v1)
    event = account_event(event_id="legacy-account-only-receipt")
    assert legacy.ingest_event(token, event)["accepted"] is True
    legacy.close()

    current = MffuBridge(clock=lambda: 1000.0, journal_path=path, readback_root=tmp_path,
                         profile_binding_key_provider=key)
    current_token = current.exchange(current.pair(dict(
        config(), size_usd=25000, variant="Default: no Daily Loss Limit",
    ))["pairing_code"])["bridge_token"]
    current.ingest(current_token, snapshot())
    rejected = current.ingest_event(current_token, event)
    assert rejected["reason"] == "READBACK_PROFILE_BINDING_UNAVAILABLE"
    current_session = current._account_session(current._profile)
    assert current._journal.observation_count(current_session, "account_event") == 0
    assert current._journal.broker_facts(current_session) == []
    assert current.commands(current_token)["commands"] == []
    assert current.commands(current_token)["execution_authorized"] is False
    current.close()


def test_same_profile_retry_recovers_receipt_only_crash_before_observation(tmp_path, monkeypatch):
    from icarus_engine.mffu_readback_journal import ReadbackStorageError
    path = tmp_path / "normalized.sqlite3"
    options = dict(
        clock=lambda: 1000.0, journal_path=path, readback_root=tmp_path,
        profile_binding_key_provider=lambda: b"k" * 32,
    )
    first = MffuBridge(**options)
    token = first.exchange(first.pair(config())["pairing_code"])["bridge_token"]
    first.ingest(token, snapshot())
    session = first._account_session(first._profile)
    event = account_event(event_id="receipt-only-crash-recovery")
    monkeypatch.setattr(first._journal, "record_observation",
                        lambda *args, **kwargs: (_ for _ in ()).throw(sqlite3.OperationalError("crash fixture")))
    with pytest.raises(ReadbackStorageError, match="normalized fact journal unavailable"):
        first.ingest_event(token, event)
    assert first._journal.observation_count(session, "account_event") == 0
    assert first._journal.broker_facts(session) == []
    first.close()

    recovered = MffuBridge(**options)
    recovered_token = recovered.exchange(recovered.pair(config())["pairing_code"])["bridge_token"]
    recovered.ingest(recovered_token, snapshot())
    result = recovered.ingest_event(recovered_token, event)
    assert result["duplicate"] is True
    assert result["execution_authorized"] is False
    recovered_session = recovered._account_session(recovered._profile)
    assert recovered_session == session
    assert recovered._journal.observation_count(session, "account_event") == 1
    assert len(recovered._journal.broker_facts(session)) == 1
    assert recovered.commands(recovered_token)["commands"] == []
    recovered.close()


def test_durable_event_ack_echoes_exact_id_with_false_authority_and_baseline(tmp_path):
    bridge, token = _candidate_bridge(tmp_path)
    event = account_event(event_id="durable-ack-accepted")
    accepted = bridge.ingest_event(token, event)
    duplicate = bridge.ingest_event(token, event)

    assert accepted["accepted"] is True
    assert accepted["duplicate"] is False
    assert accepted["event_id"] == event["event_id"]
    assert accepted["baseline_reconciled"] is False
    assert accepted["ledger_reconciled"] is False
    assert accepted["execution_authorized"] is False
    assert duplicate["accepted"] is False and duplicate["duplicate"] is True
    assert duplicate["event_id"] == event["event_id"]
    assert duplicate["baseline_reconciled"] is False
    assert duplicate["ledger_reconciled"] is False
    assert duplicate["execution_authorized"] is False
    bridge.close()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows spool ACL contract")
def test_actual_bridge_lifecycle_responses_drain_csharp_spool(tmp_path):
    pwsh = shutil.which("pwsh")
    if pwsh is None:
        pytest.skip("PowerShell is required to compile the standalone C# spool")
    bridge, token = _candidate_bridge(tmp_path, readback_root=tmp_path)
    event = account_event(event_id="actual-bridge-ack")
    next_event = account_event(event_id="actual-bridge-next", order_id="order-next")
    profile_unavailable_event = account_event(event_id="actual-bridge-profile-unavailable")
    try:
        accepted = bridge.ingest_event(token, event)
        duplicate = bridge.ingest_event(token, event)
        profile_unavailable_seed = bridge.ingest_event(token, profile_unavailable_event)
        next_accepted = bridge.ingest_event(token, next_event)
        assert profile_unavailable_seed["accepted"] is True
        with sqlite3.connect(bridge._readback_journal.path) as db:
            db.execute("DELETE FROM receipt_profiles WHERE event_id=?", (profile_unavailable_event["event_id"],))
            raw_receipts_before = db.execute(
                "SELECT scope,event_id,payload,received_at FROM receipts ORDER BY event_id"
            ).fetchall()

        new_code = bridge.pair(dict(config(), size_usd=25000, variant="Default: no Daily Loss Limit"))["pairing_code"]
        profile_b_token = bridge.exchange(new_code)["bridge_token"]
        bridge.ingest(profile_b_token, snapshot())
        profile_mismatch = bridge.ingest_event(profile_b_token, event)
        profile_unavailable = bridge.ingest_event(profile_b_token, profile_unavailable_event)
        assert profile_mismatch["reason"] == "READBACK_PROFILE_BINDING_MISMATCH"
        assert profile_unavailable["reason"] == "READBACK_PROFILE_BINDING_UNAVAILABLE"
        for refusal, original in ((profile_mismatch, event), (profile_unavailable, profile_unavailable_event)):
            assert refusal["event_id"] == original["event_id"]
            assert refusal["accepted"] is False and refusal["duplicate"] is True
            assert refusal["baseline_reconciled"] is False
            assert refusal["ledger_reconciled"] is False
            assert refusal["execution_authorized"] is False
        profile_b_session = bridge._account_session(bridge._profile)
        assert bridge._journal.observation_count(profile_b_session, "account_event") == 0
        assert bridge._journal.broker_facts(profile_b_session) == []
        assert bridge.commands(profile_b_token)["commands"] == []
        assert bridge.commands(profile_b_token)["execution_authorized"] is False
        with sqlite3.connect(bridge._readback_journal.path) as db:
            assert db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 3
            assert db.execute("SELECT COUNT(*) FROM receipt_profiles").fetchone()[0] == 2
            assert db.execute(
                "SELECT scope,event_id,payload,received_at FROM receipts ORDER BY event_id"
            ).fetchall() == raw_receipts_before
        assert accepted["accepted"] is True and duplicate["duplicate"] is True
        fixtures = tmp_path / "bridge-responses"
        fixtures.mkdir()
        for name, response in {
            "event": event, "accepted": accepted, "duplicate": duplicate,
            "next-event": next_event, "next-accepted": next_accepted,
            "profile-mismatch": profile_mismatch, "profile-unavailable": profile_unavailable,
            "profile-unavailable-event": profile_unavailable_event,
        }.items():
            (fixtures / (name + ".json")).write_text(json.dumps(response), encoding="utf-8")
        (fixtures / "malformed.json").write_text(json.dumps(accepted)[:-1], encoding="utf-8")
        runner = (Path(__file__).resolve().parents[1] / "integration" / "mffu-ninjatrader"
                  / "tests" / "MffuLifecycleSpool.Tests" / "Invoke-MffuLifecycleSpoolTests.ps1")
        result = subprocess.run(
            [pwsh, "-NoLogo", "-NoProfile", "-File", str(runner),
             "-BridgeResponseDirectory", str(fixtures)],
            capture_output=True, text=True, timeout=90,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "15 durable spool tests passed" in result.stdout
        assert "actual bridge lifecycle responses passed" in result.stdout
    finally:
        bridge.close()


def test_new_pair_supersedes_old_bridge_token():
    bridge = MffuBridge(clock=lambda: 1000.0)
    old_code=bridge.pair(config())["pairing_code"]
    old_token=bridge.exchange(old_code)["bridge_token"]
    new_code=bridge.pair(config())["pairing_code"]
    new_token=bridge.exchange(new_code)["bridge_token"]
    with pytest.raises(PermissionError):
        bridge.ingest(old_token,snapshot())
    assert bridge.ingest(new_token,snapshot())["connection_status"]=="CONNECTED_SIMULATED"


def test_account_usage_counts_fresh_positions_and_working_orders_without_qualifying_them():
    bridge, token = paired(lambda: 1000.0)
    result = bridge.ingest(token, snapshot(
        positions=[{
            "instrument": "MNQ 03-27", "quantity": 2,
            "average_price": 20000.0, "market_position": "Long",
        }],
        open_orders=[{
            "instrument": "MNQ 03-27", "name": "entry", "state": "Working", "quantity": 1,
        }],
    ))
    usage = result["account_usage_verification"]
    assert usage["status"] == "PARTIAL_READBACK_ONLY"
    assert usage["open_position_count"] == 1
    assert usage["working_order_count"] == 1
    assert usage["current_session_execution_count"] == 0
    assert usage["execution_history_scope"] == "CURRENT_NINJATRADER_SESSION_ONLY"
    assert usage["simulation_connection_mode_verified"] is True
    assert usage["full_account_usage_verified"] is False
    assert usage["execution_authorized"] is False


def test_current_session_execution_count_is_validated_without_coercion():
    bridge, token = paired(lambda: 1000.0)
    for value in (-1, 100001, True, 1.5):
        with pytest.raises(ValueError):
            bridge.ingest(token, snapshot(execution_count=value))


def test_only_fresh_ninjatrader_simulation_is_reported_and_never_armed():
    now = [1000.0]
    bridge, token = paired(lambda: now[0])
    result = bridge.ingest(token, snapshot())
    assert result["connection_status"] == "CONNECTED_SIMULATED"
    assert result["account_identity_verified_by_firm"] is False
    assert result["execution_authorized"] is False
    assert result["armed"] is False
    assert result["order_route"] == "SIMULATION_EXECUTOR_PRESENT_POLICY_BLOCKED"
    assert result["account_margin_readback_available"] is True
    assert result["account"]["buying_power"] == 50000.0
    usage = result["account_usage_verification"]
    assert usage["status"] == "PARTIAL_READBACK_ONLY"
    assert usage["open_position_count"] == 0
    assert usage["working_order_count"] == 0
    assert usage["current_session_execution_count"] == 0
    assert usage["execution_history_scope"] == "CURRENT_NINJATRADER_SESSION_ONLY"
    assert "buying_power" in usage["reported_metrics"]
    assert "realized_pnl" in usage["reported_metrics"]
    assert "daily_realized_pnl_and_mffu_session_reset_alignment" in usage["missing_for_full_verification"]
    assert "complete_execution_history_and_reconciliation_to_icarus_strategy_ledger" in usage["missing_for_full_verification"]
    assert usage["full_account_usage_verified"] is False
    assert result["per_contract_margin_verified"] is False
    assert result["asset_eligibility_filter_active"] is False
    preview = result["public_rule_preview"]
    assert preview["status"] == "UNVERIFIED_DISPLAY_ONLY"
    assert preview["limits"]["max_minis"] == 3
    assert preview["limits"]["max_micros"] == 30
    assert preview["execution_authorized"] is False
    commands = bridge.commands(token)
    assert commands["commands"] == []
    assert commands["execution_authorized"] is False
    assert commands["orders_blocked"] is True
    assert "ORDER_ROUTE_NOT_QUALIFIED" in commands["blockers"]
    now[0] += 6
    stale = bridge.status()
    assert stale["connection_status"] == "DISCONNECTED_OR_STALE"
    assert stale["armed"] is False
    assert stale["account_usage_verification"]["status"] == "UNAVAILABLE"
    assert stale["account_usage_verification"]["full_account_usage_verified"] is False


@pytest.mark.parametrize("changes", [
    {"account_type": "Live"},
    {"connection_mode": "Live"},
    {"account_name": "WrongAccount"},
    {"connection_name": "Other Connection"},
    {"platform": "Tradovate"},
])
def test_unqualified_platform_or_account_is_rejected(changes):
    bridge, token = paired(lambda: 1000.0)
    with pytest.raises(ValueError):
        bridge.ingest(token, snapshot(**changes))


def test_disconnected_snapshot_clears_account_and_stays_blocked():
    bridge, token = paired(lambda: 1000.0)
    result = bridge.ingest(token, snapshot(connected=False))
    assert result["connection_status"] == "DISCONNECTED_OR_STALE"
    assert result["account"] is None
    assert result["execution_authorized"] is False


def test_expired_pair_code_is_rejected():
    now = [1000.0]
    bridge = MffuBridge(clock=lambda: now[0])
    code = bridge.pair(config())["pairing_code"]
    now[0] += 301
    with pytest.raises(ValueError):
        bridge.exchange(code)



def strategy_intent(intent_id="MNQ:run-1:1", **overrides):
    row = {
        "schema_version": "icarus.strategy-order-intent/1",
        "intent_id": intent_id,
        "sequence": 1,
        "source": "PulseStrategy",
        "asset": "MNQ",
        "bar_index": 12,
        "bar_ts": 1700000000,
        "method": "entry",
        "args": {"id": "Long", "direction": 1, "qty": 1, "limit": None},
        "execution_authorized": False,
    }
    row.update(overrides)
    return row


def test_strategy_proposals_are_visible_but_never_become_commands():
    bridge, token = paired(lambda: 1000.0)
    bridge.mark_strategy_intent_observer_attached(True)
    bridge.ingest(token, snapshot())

    accepted = bridge.observe_intent(strategy_intent())
    status = bridge.status()

    assert accepted == {
        "accepted": True,
        "intent_id": "MNQ:run-1:1",
        "status": "OBSERVED_ONLY_BLOCKED",
        "execution_authorized": False,
        "orders_blocked": True,
    }
    assert status["strategy_intent_observer"] == "ATTACHED"
    assert status["strategy_intent_count"] == 1
    last_intent = status["last_strategy_intent"]
    assert {key: last_intent[key] for key in (
        "intent_id", "source", "asset", "method", "received_at", "status"
    )} == {
        "intent_id": "MNQ:run-1:1",
        "source": "PulseStrategy",
        "asset": "MNQ",
        "method": "entry",
        "received_at": 1000.0,
        "status": "OBSERVED_ONLY_BLOCKED",
    }
    assert last_intent["preflight_status"] == "BLOCKED"
    assert "NINJATRADER_ORDER_AND_FILL_RECONCILIATION_NOT_IMPLEMENTED" in last_intent["preflight_blockers"]
    assert "ACCOUNT_RISK_FIELD_MISSING:daily_realized_pnl" in last_intent["preflight_blockers"]
    assert "ACCOUNT_RISK_FIELD_MISSING:high_water_equity" in last_intent["preflight_blockers"]
    assert "ACCOUNT_RISK_FIELD_MISSING:available_margin" in last_intent["preflight_blockers"]
    assert last_intent["projected_exposure"]["mini_equivalent"] == 0.1
    assert "args" not in last_intent
    assert status["order_route"] == "SIMULATION_EXECUTOR_PRESENT_POLICY_BLOCKED"
    assert bridge.commands(token)["commands"] == []
    assert bridge.commands(token)["execution_authorized"] is False


def test_strategy_proposal_receipt_deduplicates_after_bridge_restart(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=path)
    code = bridge.pair(config())["pairing_code"]
    token = bridge.exchange(code)["bridge_token"]
    bridge.ingest(token, snapshot())
    assert bridge.observe_intent(strategy_intent())["accepted"] is True
    bridge.close()

    recovered = MffuBridge(clock=lambda: 1000.0, journal_path=path)
    token = recovered.exchange(recovered.pair(config())["pairing_code"])["bridge_token"]
    recovered.ingest(token, snapshot())
    result = recovered.observe_intent(strategy_intent())
    status = recovered.status()
    assert result["accepted"] is False
    assert result["duplicate"] is True
    assert status["strategy_intent_count"] == 0
    assert status["durable_strategy_intent_receipt_count"] == 1
    assert status["strategy_intents_are_proposals_only"] is True
    assert status["execution_authorized"] is False
    recovered.close()


def test_minimized_strategy_proposal_survives_restart_without_raw_arguments(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=path)
    token = bridge.exchange(bridge.pair(config())["pairing_code"])["bridge_token"]
    bridge.ingest(token, snapshot())
    intent = strategy_intent(args={
        "id": "Long", "direction": 1, "qty": 2, "private_sentinel": "NO_RAW_ARGS_STORAGE",
    })

    assert bridge.observe_intent(intent)["accepted"] is True
    session = bridge._account_session(bridge._profile)
    proposals = bridge._journal.proposals(session)
    assert len(proposals) == 1
    assert proposals[0]["proposal_id"] == intent["intent_id"]
    assert proposals[0]["side"] == "long"
    assert proposals[0]["quantity"] == 2
    assert proposals[0]["order_terms"] == {"id": "Long", "direction": 1, "qty": 2}
    assert "args" not in proposals[0]
    bridge.close()

    with closing(sqlite3.connect(path)) as db:
        stored = db.execute("SELECT * FROM mffu_proposals").fetchone()
        assert "NO_RAW_ARGS_STORAGE" not in repr(stored)
    assert b"NO_RAW_ARGS_STORAGE" not in path.read_bytes()

    recovered = MffuBridge(clock=lambda: 1000.0, journal_path=path)
    recovered.exchange(recovered.pair(config())["pairing_code"])
    session = recovered._account_session(recovered._profile)
    recovered_proposals = recovered._journal.proposals(session)
    assert recovered_proposals == proposals
    recovered.close()


def test_normalized_broker_facts_persist_add_update_correction_remove(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=path)
    token = bridge.exchange(bridge.pair(config())["pairing_code"])["bridge_token"]
    bridge.ingest(token, snapshot())
    base = account_event("EXECUTION_UPDATE", event_id="exec-add", quantity=2, filled=1, order_state="PartFilled")
    updates = [
        base,
        {**base, "event_id": "exec-update", "execution_operation": "Update", "execution_quantity": 2,
         "quantity": 2, "price": 20001.0, "filled": 2, "order_state": "Filled"},
        {**base, "event_id": "exec-correction", "execution_operation": "Correction", "price": 19999.5},
        {**base, "event_id": "exec-remove", "execution_operation": "Remove", "execution_quantity": 0,
         "quantity": None, "filled": None, "price": None, "average_fill_price": None},
        {**base, "event_id": "exec-add-after-remove", "execution_operation": "Add"},
    ]

    responses = [bridge.ingest_event(token, event) for event in updates]
    assert all(response["accepted"] for response in responses)
    assert responses[-1]["durable_fact_status"] == "CONFLICT"
    session = bridge._account_session(bridge._profile)
    facts = bridge._journal.broker_facts(session)
    assert [item["fact"]["operation"] for item in facts] == ["Add", "Update", "Correction", "Remove", "Add"]
    assert [item["fact"]["execution_quantity"] for item in facts] == [1, 2, 1, 0, 1]
    assert facts[0]["fact"]["quantity"] == 2
    assert facts[0]["fact"]["filled"] == 1
    projection = bridge._journal.execution_projection(session, "execution-1")
    assert projection["active"] is False
    assert projection["latest_event_id"] == "exec-remove"
    assert projection["fact"]["execution_quantity"] == 0
    assert projection["ledger_reconciled"] is False
    assert responses[3]["durable_execution_projection"]["active"] is False
    assert responses[-1]["durable_execution_projection"]["latest_event_id"] == "exec-remove"
    assert bridge.status()["account_lifecycle_projection"]["executions"] == []
    assert all(response["execution_authorized"] is False for response in responses)
    bridge.close()

    recovered = MffuBridge(clock=lambda: 1000.0, journal_path=path)
    token = recovered.exchange(recovered.pair(config())["pairing_code"])["bridge_token"]
    recovered.ingest(token, snapshot())
    session = recovered._account_session(recovered._profile)
    recovered_facts = recovered._journal.broker_facts(session)
    recovered_projection = recovered._journal.execution_projection(session, "execution-1")
    assert [item["event_id"] for item in recovered_facts] == [event["event_id"] for event in updates]
    assert recovered_projection["active"] is False
    assert recovered_facts[0]["fact"]["execution_quantity"] == 1
    assert recovered_facts[0]["fact"]["quantity"] == 2
    assert recovered_facts[0]["fact"]["filled"] == 1
    assert recovered_projection["fact"]["execution_quantity"] == 0
    assert recovered.status()["account_lifecycle_projection"]["history_complete"] is False
    recovered.close()


def test_unmatched_broker_update_is_durable_but_not_reconciled(tmp_path):
    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=tmp_path / "mffu.sqlite3")
    token = bridge.exchange(bridge.pair(config())["pairing_code"])["bridge_token"]
    bridge.ingest(token, snapshot())
    update = account_event("EXECUTION_UPDATE", event_id="orphan-update", execution_operation="Update")

    result = bridge.ingest_event(token, update)
    session = bridge._account_session(bridge._profile)
    projection = bridge._journal.execution_projection(session, "execution-1")
    assert result["accepted"] is True
    assert result["ledger_reconciled"] is False
    assert result["durable_execution_projection"]["active"] is None
    assert projection["active"] is None
    assert projection["correlation_status"] == "UNMATCHED"
    assert projection["ledger_reconciled"] is False
    bridge.close()


def test_journal_write_failure_rejects_event_then_same_event_retries_to_durable_record(tmp_path):
    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=tmp_path / "mffu.sqlite3")
    token = bridge.exchange(bridge.pair(config())["pairing_code"])["bridge_token"]
    bridge.ingest(token, snapshot())
    event = account_event("EXECUTION_UPDATE", event_id="retry-after-journal-failure")
    journal = bridge._journal
    record_fact = journal.record_broker_fact
    failures = [1]

    def fail_once(*args, **kwargs):
        if failures:
            failures.pop()
            raise OverflowError("capacity reached")
        return record_fact(*args, **kwargs)

    journal.record_broker_fact = fail_once
    rejected = bridge.ingest_event(token, event)
    assert rejected["accepted"] is False
    assert rejected["execution_authorized"] is False
    assert bridge.status()["account_lifecycle_event_count"] == 0

    accepted = bridge.ingest_event(token, event)
    assert accepted["accepted"] is True
    assert accepted["ledger_reconciled"] is False
    assert len(journal.broker_facts(bridge._account_session(bridge._profile))) == 1
    assert bridge.status()["account_lifecycle_projection"]["history_complete"] is False
    bridge.close()


def test_conflicting_hash_receipt_is_rejected_before_normalized_fact_mutation(tmp_path):
    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=tmp_path / "mffu.sqlite3")
    token = bridge.exchange(bridge.pair(config())["pairing_code"])["bridge_token"]
    bridge.ingest(token, snapshot())
    event = account_event("EXECUTION_UPDATE", event_id="partial-write-conflict")
    session = bridge._account_session(bridge._profile)
    bridge._journal.record_observation(session, "account_event", event["event_id"], {"prior": "other payload"})

    result = bridge.ingest_event(token, event)

    assert result["accepted"] is False
    assert result["reason"] == "DUPLICATE_EVENT_ID_CONFLICT"
    assert bridge._journal.broker_facts(session) == []
    with pytest.raises(KeyError):
        bridge._journal.execution_projection(session, "execution-1")
    assert bridge.status()["account_lifecycle_event_count"] == 0
    bridge.close()


def test_proposal_write_failure_rolls_back_all_parts_and_retry_succeeds(tmp_path):
    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=tmp_path / "mffu.sqlite3")
    token = bridge.exchange(bridge.pair(config())["pairing_code"])["bridge_token"]
    bridge.ingest(token, snapshot())
    journal = bridge._journal
    with sqlite3.connect(journal.path) as db:
        db.execute("CREATE TRIGGER fail_proposal BEFORE INSERT ON mffu_proposals "
                   "BEGIN SELECT RAISE(ABORT,'storage failure'); END")
    rejected = bridge.observe_intent(strategy_intent())
    assert rejected["accepted"] is False
    assert rejected["reason"] == "DURABLE_PROPOSAL_JOURNAL_FAILURE"
    session = bridge._account_session(bridge._profile)
    assert journal.proposals(session) == []
    assert journal.observation_count(session, "strategy_intent") == 0
    with sqlite3.connect(journal.path) as db:
        assert db.execute("SELECT COUNT(*) FROM mffu_proposal_terms").fetchone() == (0,)
        db.execute("DROP TRIGGER fail_proposal")
    assert bridge.commands(token)["commands"] == []

    retried = bridge.observe_intent(strategy_intent())
    assert retried["accepted"] is True
    assert len(journal.proposals(session)) == 1
    assert journal.observation_count(session, "strategy_intent") == 1
    changed_price = strategy_intent(args={"id": "Long", "direction": 1, "qty": 1, "limit": 101})
    assert bridge.observe_intent(changed_price)["reason"] == "INTENT_ID_CONFLICT"
    assert bridge.commands(token)["execution_authorized"] is False
    bridge.close()


def test_fresh_simulation_and_observed_events_never_authorize_or_emit_commands():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event("EXECUTION_UPDATE", event_id="exec-command-gate"))

    response = bridge.commands(token)

    assert response["commands"] == []
    assert response["execution_authorized"] is False
    assert response["orders_blocked"] is True
    assert "BROKER_EXECUTIONS_NOT_RECONCILED_TO_ICARUS_STRATEGY_LEDGER" in response["blockers"]


def test_lifecycle_event_receipts_deduplicate_after_restart_without_claiming_history(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=path)
    token = bridge.exchange(bridge.pair(config())["pairing_code"])["bridge_token"]
    bridge.ingest(token, snapshot())
    event = account_event("ORDER_UPDATE", event_id="durable-event-1")
    assert bridge.ingest_event(token, event)["accepted"] is True
    bridge.close()

    recovered = MffuBridge(clock=lambda: 1000.0, journal_path=path)
    token = recovered.exchange(recovered.pair(config())["pairing_code"])["bridge_token"]
    recovered.ingest(token, snapshot())
    result = recovered.ingest_event(token, event)
    status = recovered.status()
    projection = status["account_lifecycle_projection"]
    session = recovered._account_session(recovered._profile)
    facts = recovered._journal.broker_facts(session)
    assert result["accepted"] is False
    assert result["duplicate"] is True
    assert status["durable_account_event_receipt_count"] == 1
    assert status["durable_event_receipts_are_complete_history"] is False
    assert len(facts) == 1
    assert facts[0]["fact_type"] == "ORDER_OUTCOME"
    assert facts[0]["fact"]["event_id"] == event["event_id"]
    assert "execution_quantity" not in facts[0]["fact"]
    assert facts[0]["fact"]["action"] == "Buy"
    assert facts[0]["fact"]["order_type"] == "Market"
    assert facts[0]["fact"]["average_fill_price"] == 0.0
    assert status["account_lifecycle_event_count"] == 0
    assert projection["history_complete"] is False
    assert projection["reconciled_to_icarus_strategy_ledger"] is False
    assert projection["execution_authorized"] is False
    durable = status["durable_broker_fact_readback"]
    assert durable["status"] == "PERSISTED_OBSERVED_FACTS"
    assert durable["facts_total"] == 1
    assert durable["facts_returned"] == 1
    assert durable["facts"][0]["event_id"] == event["event_id"]
    assert durable["history_complete"] is False
    assert durable["current_account_state_verified"] is False
    assert durable["reconciled_to_icarus_strategy_ledger"] is False
    assert durable["execution_authorized"] is False
    assert recovered.commands(token)["commands"] == []
    recovered.close()


def test_durable_broker_status_window_is_last_64_ordered_facts_after_restart(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=path)
    token = bridge.exchange(bridge.pair(config())["pairing_code"])["bridge_token"]
    bridge.ingest(token, snapshot())
    for index in range(65):
        result = bridge.ingest_event(token, account_event(
            "ORDER_UPDATE", event_id=f"durable-window-{index:03d}", order_id=f"order-{index:03d}",
        ))
        assert result["accepted"] is True
    bridge.close()

    recovered = MffuBridge(clock=lambda: 1000.0, journal_path=path)
    token = recovered.exchange(recovered.pair(config())["pairing_code"])["bridge_token"]
    recovered.ingest(token, snapshot())
    status = recovered.status()
    durable = status["durable_broker_fact_readback"]

    assert durable["facts_total"] == 65
    assert durable["facts_returned"] == 64
    assert durable["truncated"] is True
    assert [fact["event_id"] for fact in durable["facts"]] == [
        f"durable-window-{index:03d}" for index in range(1, 65)
    ]
    assert durable["history_complete"] is False
    assert durable["current_account_state_verified"] is False
    assert durable["reconciled_to_icarus_strategy_ledger"] is False
    assert durable["execution_authorized"] is False
    assert status["account_lifecycle_event_count"] == 0
    assert status["account_lifecycle_projection"]["orders"] == []
    assert status["account_lifecycle_projection"]["execution_authorized"] is False
    assert status["execution_authorized"] is False
    assert recovered.commands(token)["commands"] == []
    recovered.close()


def test_older_execution_retry_returns_latest_durable_projection_after_restart(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=path, readback_root=tmp_path)
    token = bridge.exchange(bridge.pair(config())["pairing_code"])["bridge_token"]
    bridge.ingest(token, snapshot())
    added = account_event("EXECUTION_UPDATE", event_id="durable-execution-add")
    removed = account_event(
        "EXECUTION_UPDATE", event_id="durable-execution-remove", execution_operation="Remove",
        execution_id=added["execution_id"],
        execution_quantity=0, quantity=None, filled=None, price=None, average_fill_price=None,
    )

    accepted = bridge.ingest_event(token, added)
    assert accepted["accepted"] is True
    assert accepted["durable_execution_projection"]["latest_event_id"] == added["event_id"]
    assert accepted["durable_execution_projection"]["active"] is True

    removal = bridge.ingest_event(token, removed)
    assert removal["accepted"] is True
    latest_projection = {
        "latest_event_id": removed["event_id"],
        "active": False,
        "correlation_status": "UNMATCHED",
    }
    assert removal["durable_execution_projection"] == latest_projection

    bridge.close()

    recovered = MffuBridge(clock=lambda: 1000.0, journal_path=path, readback_root=tmp_path)
    token = recovered.exchange(recovered.pair(config())["pairing_code"])["bridge_token"]
    recovered.ingest(token, snapshot())
    duplicate = recovered.ingest_event(token, added)

    assert duplicate["accepted"] is False
    assert duplicate["duplicate"] is True
    assert duplicate["durable_execution_projection"] == latest_projection
    assert duplicate["ledger_reconciled"] is False
    assert duplicate["execution_authorized"] is False
    status = recovered.status()
    assert status["account_lifecycle_event_count"] == 0
    assert status["account_lifecycle_projection"]["executions"] == []
    assert status["account_lifecycle_projection"]["history_complete"] is False
    assert status["account_lifecycle_projection"]["execution_authorized"] is False
    assert recovered.commands(token)["commands"] == []
    recovered.close()


def test_strategy_proposal_ids_are_deduplicated_and_bounded_to_fresh_account_session():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    row = strategy_intent()

    assert bridge.observe_intent(row)["accepted"] is True
    duplicate = bridge.observe_intent(row)
    assert duplicate["duplicate"] is True
    assert bridge.status()["strategy_intent_count"] == 1

    bridge.ingest(token, snapshot(connected=False))
    assert bridge.status()["strategy_intent_count"] == 0


def test_strategy_proposals_reject_invalid_schemas_without_pausing_the_runtime():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    row = strategy_intent()
    row["execution_authorized"] = True

    result = bridge.observe_intent(row)

    assert result["accepted"] is False
    assert result["execution_authorized"] is False
    assert bridge.status()["strategy_intent_count"] == 0


def test_proposals_are_rejected_without_fresh_mffu_simulation():
    bridge, _token = paired(lambda: 1000.0)
    result = bridge.observe_intent(strategy_intent())
    assert result["accepted"] is False
    assert result["reason"] == "FRESH_MFFU_SIMULATION_SESSION_REQUIRED"



def test_proposal_preflight_blocks_unlisted_roots_without_exposing_strategy_arguments():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    row = strategy_intent(asset="ZB")

    assert bridge.observe_intent(row)["accepted"] is True
    latest = bridge.status()["last_strategy_intent"]
    assert latest["preflight_status"] == "BLOCKED"
    assert "MFFU_INSTRUMENT_NOT_ON_CURRENT_FIRM_LIST" in latest["preflight_blockers"]
    assert "args" not in latest
    assert bridge.status()["execution_authorized"] is False



def account_event(kind="ORDER_UPDATE", **overrides):
    row = {
        "schema_version": "icarus.mffu-ninjatrader-event/1",
        "event_id": "order-event-1",
        "kind": kind,
        "account_name": "Sim101",
        "instrument": "MNQ 03-27",
        "order_id": "order-1",
        "execution_id": None,
        "observed_at_utc": "1970-01-01T00:16:40Z",
        "order_state": "Working",
        "action": "Buy",
        "order_type": "Market",
        "quantity": 1,
        "filled": 0,
        "execution_quantity": None,
        "execution_operation": None,
        "price": None,
        "average_fill_price": 0.0,
        "limit_price": None,
        "stop_price": None,
    }
    if kind == "EXECUTION_UPDATE":
        row.update({
            "execution_id": "execution-1",
            "order_state": "Filled",
            "filled": 1,
            "execution_quantity": 1,
            "execution_operation": "Add",
            "price": 20000.0,
            "average_fill_price": 20000.0,
        })
    row.update(overrides)
    return row



def test_version_two_lifecycle_callback_reconciles_command_receipt_only(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=path)
    token = bridge.exchange(bridge.pair(config())["pairing_code"])["bridge_token"]
    bridge.ingest(token, snapshot())
    journal = bridge._journal
    assert journal is not None
    account_session = bridge._account_session(bridge._profile)
    journal.create(account_session, "cmd-submit", {
        "operation": "submit", "instrument": "MNQ 03-27", "action": "Buy",
        "order_type": "Limit", "quantity": 1, "limit_price": 20000.0, "stop_price": 0.0,
    })
    assert len(journal.claim_created(account_session)) == 1
    journal.mark_attempted(account_session, "cmd-submit")

    event = account_event(
        schema_version="icarus.mffu-ninjatrader-event/2",
        command_id="cmd-submit", name_tag="ICARUS-CMD-cmd-submit",
        order_type="Limit", limit_price=20000.0, stop_price=0.0,
    )
    result = bridge.ingest_event(token, event)

    assert result["accepted"] is True
    assert result["execution_authorized"] is False
    assert result["ledger_reconciled"] is False
    assert journal.get(account_session, "cmd-submit")["state"] == "OBSERVED"
    fact = journal.broker_facts(account_session)[0]
    assert fact["correlation_status"] == "MATCHED_TO_COMMAND"
    bridge.close()


def test_version_two_lifecycle_rejects_mismatched_command_name_tag():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    event = account_event(
        schema_version="icarus.mffu-ninjatrader-event/2",
        command_id="cmd-a", name_tag="ICARUS-CMD-cmd-b",
    )

    with pytest.raises(ValueError, match="order name tag"):
        bridge.ingest_event(token, event)

    assert bridge.status()["execution_authorized"] is False
    bridge.close()


def test_order_and_execution_events_are_readback_only_and_deduplicated():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())

    accepted = bridge.ingest_event(token, account_event())
    duplicate = bridge.ingest_event(token, account_event())
    execution = bridge.ingest_event(token, account_event("EXECUTION_UPDATE", event_id="execution-event-1"))
    status = bridge.status()

    assert accepted == {"accepted": True, "duplicate": False, "status": "READBACK_WINDOW_ONLY", "execution_authorized": False}
    assert duplicate["duplicate"] is True
    assert duplicate["baseline_reconciled"] is False
    assert duplicate["ledger_reconciled"] is False
    assert duplicate["execution_authorized"] is False
    assert execution["accepted"] is True
    assert status["account_lifecycle_event_count"] == 2
    assert status["account_lifecycle_events_are_readback_only"] is True
    assert status["last_account_lifecycle_event"]["kind"] == "EXECUTION_UPDATE"
    assert status["last_account_lifecycle_event"]["execution_id"] == "execution-1"
    assert status["last_account_lifecycle_event"]["execution_quantity"] == 1
    assert status["last_account_lifecycle_event"]["execution_operation"] == "Add"
    assert status["execution_authorized"] is False
    command_response = bridge.commands(token)
    assert command_response["commands"] == []
    assert command_response["execution_authorized"] is False
    assert command_response["orders_blocked"] is True
    assert command_response["supported_operations"] == ["submit", "cancel", "change"]
    assert "MFFU_ACCOUNT_RULES_NOT_VERIFIED" in command_response["blockers"]
    assert "NEWS_CALENDAR_AND_REQUIRED_FLATTEN_WINDOW_NOT_VERIFIED" in command_response["blockers"]
    assert "CURRENT_MARGIN_AND_CAPACITY_NOT_VERIFIED" in command_response["blockers"]
    assert "BROKER_EXECUTIONS_NOT_RECONCILED_TO_ICARUS_STRATEGY_LEDGER" in command_response["blockers"]


def test_execution_projection_applies_add_update_remove_idempotently_without_strategy_reconciliation():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())

    added = account_event("EXECUTION_UPDATE", event_id="exec-add")
    updated = account_event(
        "EXECUTION_UPDATE", event_id="exec-update", execution_operation="Update",
        execution_quantity=2, quantity=2, filled=2, price=20001.0, average_fill_price=20001.0,
    )
    removed = account_event(
        "EXECUTION_UPDATE", event_id="exec-remove", execution_operation="Remove",
        execution_quantity=0, quantity=None, filled=None, price=None, average_fill_price=None,
    )

    assert bridge.ingest_event(token, added)["accepted"] is True
    assert bridge.ingest_event(token, {**added, "event_id": "exec-add-retry"})["accepted"] is True
    assert len(bridge.status()["account_lifecycle_projection"]["executions"]) == 1
    assert bridge.ingest_event(token, updated)["accepted"] is True
    projection = bridge.status()["account_lifecycle_projection"]
    assert len(projection["executions"]) == 1
    assert projection["executions"][0]["execution_quantity"] == 2
    assert projection["executions"][0]["price"] == 20001.0
    assert bridge.ingest_event(token, removed)["accepted"] is True
    projection = bridge.status()["account_lifecycle_projection"]
    assert projection["executions"] == []
    assert projection["history_complete"] is False
    assert projection["reconciled_to_icarus_strategy_ledger"] is False
    assert "NO_AUTHORITATIVE_LIFECYCLE_BASELINE" in projection["blockers"]
    assert bridge.status()["execution_authorized"] is False


def test_unknown_execution_update_or_remove_fails_closed_without_creating_a_projection_row():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())

    update = account_event("EXECUTION_UPDATE", execution_operation="Update", event_id="unknown-update")
    remove = account_event(
        "EXECUTION_UPDATE", execution_operation="Remove", execution_quantity=0,
        quantity=None, filled=None, price=None, average_fill_price=None, event_id="unknown-remove",
    )
    assert bridge.ingest_event(token, update)["accepted"] is True
    assert bridge.ingest_event(token, remove)["accepted"] is True
    projection = bridge.status()["account_lifecycle_projection"]
    assert projection["executions"] == []
    assert "EXECUTION_UPDATE_WITHOUT_BASELINE" in projection["issues"]
    assert projection["status"] == "INCOMPLETE"
    assert projection["execution_authorized"] is False


def test_conflicting_duplicate_execution_id_and_order_id_fail_closed():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())

    added = account_event("EXECUTION_UPDATE", event_id="exec-add")
    bridge.ingest_event(token, added)
    conflict = {**added, "event_id": "exec-conflict", "price": 20003.0}
    bridge.ingest_event(token, conflict)
    bridge.ingest_event(token, account_event(event_id="order-first"))
    order_conflict = account_event(event_id="order-conflict", instrument="MNQ 06-27")
    bridge.ingest_event(token, order_conflict)

    projection = bridge.status()["account_lifecycle_projection"]
    assert "EXECUTION_ADD_CONFLICT" in projection["issues"]
    assert "ORDER_ID_CONFLICT" in projection["issues"]
    assert projection["status"] == "INCOMPLETE"
    assert projection["reconciled_to_icarus_strategy_ledger"] is False


def test_reused_event_id_with_changed_payload_is_reported_as_ambiguous():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    original = account_event(event_id="same-event-id")
    bridge.ingest_event(token, original)
    duplicate = bridge.ingest_event(token, {**original, "order_state": "Cancelled"})

    assert duplicate["duplicate"] is True
    projection = bridge.status()["account_lifecycle_projection"]
    assert "DUPLICATE_EVENT_ID_CONFLICT" in projection["issues"]
    assert projection["status"] == "INCOMPLETE"


def test_order_projection_updates_state_and_reports_missing_stable_identity():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event(event_id="working"))
    bridge.ingest_event(token, account_event(event_id="filled", order_state="Filled", filled=1))
    projection = bridge.status()["account_lifecycle_projection"]
    assert len(projection["orders"]) == 1
    assert projection["orders"][0]["order_state"] == "Filled"

    bridge.ingest_event(token, account_event(event_id="missing-id", order_id=None))
    projection = bridge.status()["account_lifecycle_projection"]
    assert len(projection["orders"]) == 1
    assert "ORDER_ID_MISSING" in projection["issues"]
    assert projection["status"] == "INCOMPLETE"


def test_event_time_regression_blocks_projection_of_late_out_of_order_update():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event(
        event_id="later", observed_at_utc="1970-01-01T00:16:41Z",
    ))
    bridge.ingest_event(token, account_event(
        event_id="earlier", order_id="older-order", observed_at_utc="1970-01-01T00:16:40Z",
    ))

    projection = bridge.status()["account_lifecycle_projection"]
    assert len(projection["orders"]) == 1
    assert projection["orders"][0]["order_id"] == "order-1"
    assert "EVENT_TIME_REGRESSION" in projection["issues"]
    assert projection["status"] == "INCOMPLETE"


def test_event_window_overflow_and_stale_reset_are_reported_as_incomplete():
    now = [1000.0]
    bridge, token = paired(lambda: now[0])
    bridge.ingest(token, snapshot())
    for index in range(257):
        bridge.ingest_event(token, account_event(
            event_id=f"order-event-{index}", order_id=f"order-{index}",
        ))

    projection = bridge.status()["account_lifecycle_projection"]
    assert projection["observed_event_count"] == 256
    assert "EVENT_WINDOW_OVERFLOW" in projection["issues"]
    assert projection["status"] == "INCOMPLETE"

    now[0] += 6
    stale = bridge.status()["account_lifecycle_projection"]
    assert stale["orders"] == []
    assert stale["executions"] == []
    assert "STALE_SNAPSHOT_RESET" in stale["issues"]
    assert stale["status"] == "INCOMPLETE"

    bridge.ingest(token, snapshot())
    recovered = bridge.status()["account_lifecycle_projection"]
    assert recovered["orders"] == []
    assert "SNAPSHOT_GAP_RESET" in recovered["issues"]
    assert recovered["status"] == "INCOMPLETE"


def test_account_lifecycle_events_reject_wrong_account_and_stale_session():
    now = [1000.0]
    bridge, token = paired(lambda: now[0])
    bridge.ingest(token, snapshot())
    with pytest.raises(ValueError):
        bridge.ingest_event(token, account_event(account_name="OtherAccount"))
    now[0] += 6
    with pytest.raises(PermissionError):
        bridge.ingest_event(token, account_event())


def test_snapshot_account_change_invalidates_pair_and_clears_lifecycle_projection():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event("EXECUTION_UPDATE", event_id="execution-before-change"))

    with pytest.raises(ValueError, match="does not match the account selected"):
        bridge.ingest(token, snapshot(account_name="DifferentSimulation"))

    status = bridge.status()
    projection = status["account_lifecycle_projection"]
    assert status["connection_status"] == "DISCONNECTED_OR_STALE"
    assert status["account_lifecycle_event_count"] == 0
    assert projection["orders"] == []
    assert projection["executions"] == []
    assert "ACCOUNT_SELECTION_CHANGED" in projection["issues"]
    with pytest.raises(PermissionError):
        bridge.commands(token)


def test_non_simulation_mode_immediately_invalidates_snapshot_and_bridge_session():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event("EXECUTION_UPDATE", event_id="execution-before-mode-change"))
    bridge._commands.append({"command_id": "pending-simulation-command"})

    with pytest.raises(ValueError, match="Simulation platform session"):
        bridge.ingest(token, snapshot(account_type="Live"))

    status = bridge.status()
    projection = status["account_lifecycle_projection"]
    assert status["connection_status"] == "DISCONNECTED_OR_STALE"
    assert status["account_lifecycle_event_count"] == 0
    assert len(bridge._commands) == 0
    assert projection["orders"] == []
    assert projection["executions"] == []
    assert "NON_SIMULATION_MODE" in projection["issues"]
    assert status["execution_authorized"] is False
    with pytest.raises(PermissionError):
        bridge.commands(token)


@pytest.mark.parametrize("invalid", [
    {"execution_id": None},
    {"price": None},
    {"execution_quantity": None},
    {"execution_quantity": 0},
    {"execution_operation": "Unknown"},
])
def test_execution_event_requires_execution_id_price_and_positive_quantity(invalid):
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    with pytest.raises(ValueError):
        bridge.ingest_event(token, account_event("EXECUTION_UPDATE", **invalid))
    assert bridge.status()["account"] is None
    with pytest.raises(PermissionError):
        bridge.ingest_event(token, account_event("EXECUTION_UPDATE"))
    bridge.ingest(token, snapshot())
    assert bridge.ingest_event(token, account_event("EXECUTION_UPDATE"))["accepted"]


def test_stale_lifecycle_events_are_cleared_by_status_and_before_recovery_heartbeat():
    now = [1000.0]
    bridge, token = paired(lambda: now[0])
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event())

    now[0] += 6
    stale_status = bridge.status()
    assert stale_status["account_lifecycle_event_count"] == 0
    assert stale_status["last_account_lifecycle_event"] is None

    bridge.ingest(token, snapshot())
    assert bridge.status()["account_lifecycle_event_count"] == 0


def test_stale_events_clear_even_if_heartbeat_recovers_before_status_is_read():
    now = [1000.0]
    bridge, token = paired(lambda: now[0])
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event())

    now[0] += 6
    bridge.ingest(token, snapshot())
    assert bridge.status()["account_lifecycle_event_count"] == 0
    assert bridge.status()["last_account_lifecycle_event"] is None


def test_execution_removal_is_recorded_as_an_operation_not_as_a_new_fill():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    event = account_event(
        "EXECUTION_UPDATE",
        event_id="execution-removal-1",
        execution_quantity=0,
        execution_operation="Remove",
        quantity=None,
        filled=None,
        price=None,
        average_fill_price=None,
    )

    assert bridge.ingest_event(token, event)["accepted"] is True
    latest = bridge.status()["last_account_lifecycle_event"]
    assert latest["execution_operation"] == "Remove"
    assert latest["execution_quantity"] == 0
    assert latest["price"] is None



def test_composed_journals_restart_and_fail_closed(tmp_path, monkeypatch):
    from icarus_engine.mffu_readback_journal import ReadbackStorageError
    path = tmp_path / "normalized.sqlite3"
    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=path, readback_root=tmp_path)
    token = bridge.exchange(bridge.pair(config())["pairing_code"])["bridge_token"]
    bridge.ingest(token, snapshot())
    event = account_event("EXECUTION_UPDATE", event_id="composed-retry")
    original = bridge._journal.record_broker_fact
    def fail(*args, **kwargs):
        raise sqlite3.OperationalError("fixture second-store failure")
    monkeypatch.setattr(bridge._journal, "record_broker_fact", fail)
    with pytest.raises(ReadbackStorageError):
        bridge.ingest_event(token, event)
    assert bridge.status()["account"] is None
    assert bridge.commands(token)["commands"] == []
    with sqlite3.connect(tmp_path / "mffu-lifecycle-readback.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 1
    monkeypatch.setattr(bridge._journal, "record_broker_fact", original)
    with pytest.raises(PermissionError, match="fresh"):
        bridge.ingest_event(token, event)
    bridge.ingest(token, snapshot())
    retry = bridge.ingest_event(token, event)
    assert retry["duplicate"] is True
    assert retry["execution_authorized"] is False
    assert retry["ledger_reconciled"] is False
    assert retry["durable_execution_projection"] == {
        "latest_event_id": event["event_id"],
        "active": True,
        "correlation_status": "UNMATCHED",
    }
    assert bridge.status()["account_lifecycle_event_count"] == 0
    bridge.close()
    recovered = MffuBridge(clock=lambda: 1000.0, journal_path=path, readback_root=tmp_path)
    token = recovered.exchange(recovered.pair(config())["pairing_code"])["bridge_token"]
    recovered.ingest(token, snapshot())
    recovered_retry = recovered.ingest_event(token, event)
    assert recovered_retry["duplicate"] is True
    assert recovered_retry["durable_execution_projection"] == retry["durable_execution_projection"]
    assert recovered_retry["ledger_reconciled"] is False
    assert recovered.commands(token)["execution_authorized"] is False
    assert recovered.status()["durable_lifecycle_receipts_configured"] is True
    recovered.close()


def test_non_simulation_connection_mode_revokes_session_even_if_account_label_is_simulation():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    with pytest.raises(ValueError, match="Simulation platform session"):
        bridge.ingest(token, snapshot(connection_mode="Live"))
    assert bridge.status()["account"] is None
    with pytest.raises(PermissionError):
        bridge.commands(token)


def _candidate_bridge(tmp_path, **options):
    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=tmp_path / "route.sqlite3", **options)
    token = bridge.exchange(bridge.pair(config())["pairing_code"])["bridge_token"]
    bridge.ingest(token, snapshot())
    return bridge, token


def test_actual_asset_runner_entry_reaches_disabled_candidate_adapter(tmp_path):
    import threading
    from types import SimpleNamespace
    from typing import Any, cast
    from icarus_engine.emulator import Emulator
    from icarus_engine.runtime import AssetRunner

    bridge, token = _candidate_bridge(tmp_path, simulation_instruments={"MNQ": "MNQ 03-27"})
    runner = cast(Any, object.__new__(AssetRunner))
    runner._strategy_intent_sink = None
    runner._strategy_intent_sink_failure = None
    runner._strategy_intent_seq = 0
    runner._strategy_intent_run_id = "candidate-run"
    runner._capture_live_strategy_intents = False
    runner._strategy_intent_bar_ts = 1700000000
    runner.symbol, runner.bar_index = "MNQ", 12
    runner.runtime_error, runner.paused = "", False
    runner.strat = SimpleNamespace(paused=False)
    runner.journal = SimpleNamespace(log=lambda level, message: None)
    runner.lock, runner.em = threading.RLock(), Emulator()
    runner.set_strategy_intent_sink(bridge.observe_intent)
    runner._capture_live_strategy_intents = True
    runner.em.entry("Long", 1, 1, limit=20000.25)

    candidate = bridge.status()["last_strategy_intent"]["simulation_candidate"]
    assert candidate["status"] == "CANDIDATE_BLOCKED"
    assert candidate["instrument"] == "MNQ 03-27"
    assert candidate["action"] == "Buy"
    assert candidate["order_type"] == "Limit"
    assert "SIMULATION_ROUTE_DISABLED" in candidate["blockers"]
    assert "SIMULATION_ADMISSION_NOT_AVAILABLE" in candidate["blockers"]
    assert bridge._journal is not None
    with pytest.raises(KeyError):
        bridge._journal.get(bridge._account_session(bridge._profile), candidate["candidate_command_id"])
    assert bridge.commands(token)["commands"] == []
    assert runner._strategy_intent_sink_failure is None
    bridge.close()


@pytest.mark.parametrize("direction,limit,action,order_type", [
    (1, None, "Buy", "Market"), (-1, 20000.25, "SellShort", "Limit"),
])
def test_entry_adapter_records_exact_candidate_only_with_internal_admission(
        tmp_path, direction, limit, action, order_type):
    requests = []

    def admission(request):
        # Synthetic test plumbing only; production server supplies no admission.
        requests.append(request)
        return {key: value for key, value in request.items() if key not in {"intent", "payload"}} | {
            "admitted": True, "qualification_revision": "fixture", "preflight_id": "fixture-check",
        }

    mapping = {"MNQ": "MNQ 03-27"}
    bridge, token = _candidate_bridge(tmp_path, simulation_instruments=mapping,
                                     simulation_route_enabled=True, simulation_admission=admission)
    mapping["MNQ"] = "MNQ 06-27"
    proposal = strategy_intent(args={"id": "Long", "direction": direction, "qty": 1, "limit": limit})
    assert bridge.observe_intent(proposal)["accepted"] is True
    candidate = bridge.status()["last_strategy_intent"]["simulation_candidate"]
    assert candidate["status"] == "CANDIDATE_RECORDED_DISPATCH_BLOCKED"
    assert candidate["state"] == "CREATED"
    assert requests[0]["intent"]["instrument"] == "MNQ 03-27"
    assert requests[0]["payload"]["action"] == action
    assert requests[0]["payload"]["order_type"] == order_type
    assert requests[0]["payload"]["limit_price"] == (0.0 if limit is None else limit)
    assert bridge.observe_intent(proposal)["duplicate"] is True
    assert len(requests) == 1
    assert bridge.commands(token)["commands"] == []
    assert bridge.status()["execution_authorized"] is False
    bridge.close()


def test_entry_adapter_never_guesses_contract_or_admits_unsupported_target_operation(tmp_path):
    calls = []
    bridge, token = _candidate_bridge(tmp_path, simulation_route_enabled=True,
                                     simulation_admission=calls.append)
    bridge.observe_intent(strategy_intent())
    candidate = bridge.status()["last_strategy_intent"]["simulation_candidate"]
    assert "EXACT_NINJATRADER_CONTRACT_NOT_CONFIGURED" in candidate["blockers"]
    bridge.observe_intent(strategy_intent("exit-1", method="exit", args={"id": "Exit", "from_entry": "Long"}))
    candidate = bridge.status()["last_strategy_intent"]["simulation_candidate"]
    assert candidate["blockers"] == ["STRATEGY_OPERATION_REQUIRES_BROKER_TARGET_ADAPTER"]
    assert calls == []
    assert bridge.commands(token)["commands"] == []
    bridge.close()


@pytest.mark.parametrize("mapping", [True, {"MNQ": "NQ 03-27"}, {"MNQ": "MNQ"}, {"MNQ": "MNQ 13-27"}])
def test_entry_adapter_configuration_requires_explicit_matching_contract(tmp_path, mapping):
    with pytest.raises(ValueError):
        _candidate_bridge(tmp_path, simulation_instruments=mapping)


def _command_result(command_id="receipt-command", operation="cancel", **changes):
    return {
        "schema_version": "icarus.mffu-command-result/1", "event_id": "dispatch-result-1",
        "kind": "COMMAND_DISPATCH_RESULT", "account_name": "Sim101", "connection_mode": "Simulation",
        "command_id": command_id, "operation": operation, "instrument": "MNQ 03-27",
        "target_order_ids": ["target-order-1"], "dispatch_status": "CALL_RETURNED",
        "dispatch_started_at_utc": "2026-12-11T15:00:00Z",
        "observed_at_utc": "2026-12-11T15:00:01Z", **changes,
    }


def _claim_receipt_command(bridge, command_id="receipt-command"):
    assert bridge._journal is not None
    session = bridge._account_session(bridge._profile)
    bridge._journal.create(session, command_id, {
        "operation": "cancel", "instrument": "MNQ 03-27", "order_id": "target-order-1",
    })
    bridge._journal.claim_for_dispatch(session, command_ids=[command_id])
    return session


@pytest.mark.parametrize("outcome,state", [
    ("CALL_RETURNED", "ATTEMPTED"), ("OUTCOME_UNKNOWN", "OUTCOME_UNKNOWN"),
    ("REJECTED_BEFORE_CALL", "REJECTED"),
])
def test_command_dispatch_receipt_persists_without_claiming_broker_outcome(tmp_path, outcome, state):
    bridge, token = _candidate_bridge(tmp_path)
    session = _claim_receipt_command(bridge)
    event = _command_result(dispatch_status=outcome,
                            dispatch_started_at_utc=None if outcome == "REJECTED_BEFORE_CALL" else "2026-12-11T15:00:00Z")
    receipt = bridge.ingest_event(token, event)
    assert receipt["accepted"] is True
    assert receipt["broker_outcome_confirmed"] is False
    assert receipt["ledger_reconciled"] is False
    assert bridge._journal is not None
    assert bridge._journal.get(session, event["command_id"])["state"] == state
    assert bridge.ingest_event(token, event)["duplicate"] is True
    readback = bridge.status()["durable_command_dispatch_readback"]
    assert readback["status"] == "PERSISTED_DISPATCH_RECEIPTS"
    assert readback["receipts"][0]["command_id"] == event["command_id"]
    assert readback["broker_outcomes_confirmed"] is False
    assert readback["history_complete"] is False
    bridge.close()

    recovered, token = _candidate_bridge(tmp_path)
    assert recovered.ingest_event(token, event)["duplicate"] is True
    assert recovered.status()["durable_command_dispatch_readback"]["receipts"][0]["dispatch_status"] == outcome
    assert recovered.commands(token)["commands"] == []
    assert recovered.status()["execution_authorized"] is False
    recovered.close()


@pytest.mark.parametrize("changes", [
    {"account_name": "Other"}, {"connection_mode": "Live"}, {"target_order_ids": ["wrong-order"]},
    {"operation": "flatten"}, {"instrument": "NQ 03-27"}, {"dispatch_status": "FILLED"},
    {"extra": True},
])
def test_invalid_command_dispatch_receipt_does_not_acknowledge_command(tmp_path, changes):
    bridge, token = _candidate_bridge(tmp_path)
    session = _claim_receipt_command(bridge)
    with pytest.raises(ValueError):
        bridge.ingest_event(token, _command_result(**changes))
    assert bridge._journal is not None
    assert bridge._journal.get(session, "receipt-command")["state"] == "ATTEMPTED"
    assert bridge._journal.dispatch_results(session) == []
    assert bridge.status()["account"] is None
    bridge.close()


def test_dispatch_receipt_conflict_and_storage_failure_never_acknowledge(tmp_path, monkeypatch):
    from icarus_engine.mffu_readback_journal import ReadbackStorageError

    bridge, token = _candidate_bridge(tmp_path)
    _claim_receipt_command(bridge)
    event = _command_result()
    bridge.ingest_event(token, event)
    conflict = bridge.ingest_event(token, {**event, "dispatch_status": "OUTCOME_UNKNOWN"})
    assert conflict["accepted"] is False
    assert conflict["reason"] == "COMMAND_DISPATCH_RESULT_CONFLICT"

    def unavailable(*args):
        raise OSError("private storage unavailable")

    assert bridge._journal is not None
    with monkeypatch.context() as outage:
        outage.setattr(bridge._journal, "record_dispatch_result", unavailable)
        with pytest.raises(ReadbackStorageError):
            bridge.ingest_event(token, event)
    assert bridge.status()["account"] is None
    assert bridge.commands(token)["execution_authorized"] is False
    with pytest.raises(PermissionError, match="fresh"):
        bridge.ingest_event(token, event)
    bridge.ingest(token, snapshot())
    retry = bridge.ingest_event(token, event)
    assert retry["duplicate"] is True
    assert retry["execution_authorized"] is False
    bridge.close()


def _operation_event(**changes):
    return {
        "schema_version": "icarus.mffu-operation-observation/1", "event_id": "operation-event-1",
        "kind": "OPERATION_STATE_OBSERVED", "account_name": "Sim101", "connection_mode": "Simulation",
        "command_id": "receipt-command", "operation": "cancel", "instrument": "MNQ 03-27",
        "dispatch_event_id": "dispatch-result-1", "observed_at_utc": "2026-12-11T15:00:02.0000001Z",
        "target_order_ids": ["target-order-1"], "target_order_state": "Cancelled",
        "quantity": None, "limit_price": None, "stop_price": None,
        "open_order_count": None, "position_count": None, **changes,
    }


def test_operation_observation_is_distinct_from_dispatch_and_survives_repair(tmp_path):
    bridge, token = _candidate_bridge(tmp_path)
    session = _claim_receipt_command(bridge)
    bridge.ingest_event(token, _command_result())
    assert bridge.status()["durable_command_dispatch_readback"]["operation_observations"] == []
    response = bridge.ingest_event(token, _operation_event())
    assert response["accepted"] and not response["broker_outcome_confirmed"]
    assert not response["ledger_reconciled"] and not response["execution_authorized"]
    bridge.close()
    recovered, token = _candidate_bridge(tmp_path)
    assert recovered.ingest_event(token, _operation_event())["duplicate"]
    readback = recovered.status()["durable_command_dispatch_readback"]
    assert readback["operation_observations"][0]["dispatch_event_id"] == "dispatch-result-1"
    assert readback["operation_acknowledgement_required"] and not readback["broker_outcomes_confirmed"]
    assert recovered._journal is not None
    assert recovered._journal.get(session, "receipt-command")["state"] == "ATTEMPTED"
    assert recovered.commands(token)["commands"] == []
    conflict = recovered.ingest_event(token, _operation_event(event_id="another"))
    assert not conflict["accepted"] and conflict["reason"] == "OPERATION_OBSERVATION_CONFLICT"
    recovered.close()


@pytest.mark.parametrize("changes", [
    {"account_name": "Other"}, {"connection_mode": "Live"}, {"kind": "ORDER_UPDATE"},
    {"dispatch_event_id": "wrong-receipt"}, {"event_id": "dispatch-result-1"},
    {"event_id": " padded"}, {"target_order_ids": []}, {"unexpected": "ignored"},
])
def test_operation_observation_requires_exact_envelope_and_attempt(tmp_path, changes):
    bridge, token = _candidate_bridge(tmp_path)
    session = _claim_receipt_command(bridge)
    bridge.ingest_event(token, _command_result())
    with pytest.raises(ValueError):
        bridge.ingest_event(token, _operation_event(**changes))
    assert bridge._journal is not None
    assert bridge._journal.operation_observations(session) == []
    assert bridge.status()["account"] is None
    bridge.close()


def test_flatten_observation_is_rejected_even_when_latest_snapshot_is_empty(tmp_path):
    bridge, token = _candidate_bridge(tmp_path)
    session = bridge._account_session(bridge._profile)
    assert bridge._journal is not None
    bridge._journal.create(session, "receipt-command", {"operation": "flatten", "instrument": "MNQ 03-27"})
    bridge._journal.claim_for_dispatch(session, command_ids=["receipt-command"])
    bridge.ingest_event(token, _command_result(operation="flatten", target_order_ids=[]))
    event = _operation_event(operation="flatten", target_order_ids=[], target_order_state=None,
                             position_count=0, open_order_count=0)
    bridge.ingest(token, snapshot())
    with pytest.raises(ValueError, match="contemporaneous broker inventory baseline"):
        bridge.ingest_event(token, event)
    assert bridge._journal.operation_observations(session) == []
    assert bridge._journal.get(session, "receipt-command")["state"] == "ATTEMPTED"
    bridge.close()


def test_operation_observation_storage_failure_invalidates_snapshot(tmp_path, monkeypatch):
    from icarus_engine.mffu_readback_journal import ReadbackStorageError

    bridge, token = _candidate_bridge(tmp_path)
    _claim_receipt_command(bridge)
    bridge.ingest_event(token, _command_result())

    def fail(*args):
        raise OSError("offline")

    assert bridge._journal is not None
    with monkeypatch.context() as outage:
        outage.setattr(bridge._journal, "record_operation_observation", fail)
        with pytest.raises(ReadbackStorageError):
            bridge.ingest_event(token, _operation_event())
    assert bridge.status()["account"] is None
    assert bridge.commands(token)["commands"] == []
    with pytest.raises(PermissionError, match="fresh"):
        bridge.ingest_event(token, _operation_event())
    bridge.ingest(token, snapshot())
    retry = bridge.ingest_event(token, _operation_event())
    assert retry["accepted"] is True
    assert retry["execution_authorized"] is False
    bridge.close()


def test_actual_callback_recovers_durable_original_candidate_after_restart(tmp_path):
    def admission(request):
        return {key: value for key, value in request.items() if key not in {"intent", "payload"}} | {
            "admitted": True, "qualification_revision": "fixture", "preflight_id": "fixture-check",
        }

    bridge, token = _candidate_bridge(tmp_path, simulation_instruments={"MNQ": "MNQ 03-27"},
                                     simulation_route_enabled=True, simulation_admission=admission)
    bridge.observe_intent(strategy_intent())
    command_id = bridge.status()["last_strategy_intent"]["simulation_candidate"]["candidate_command_id"]
    session = bridge._account_session(bridge._profile)
    assert bridge._journal is not None
    bridge._journal.claim_for_dispatch(session, command_ids=[command_id])
    event = account_event("EXECUTION_UPDATE", schema_version="icarus.mffu-ninjatrader-event/2",
                          command_id=command_id, name_tag="ICARUS-CMD-" + command_id, order_type="Market")
    observed = bridge.ingest_event(token, event)
    assert observed["simulation_route_reconciliation"]["status"] == "EXECUTION_OBSERVED"
    assert observed["simulation_route_reconciliation"]["strategy_ledger_event_committed"] is True
    assert observed["simulation_route_reconciliation"]["ledger_reconciled"] is False
    assert observed["ledger_reconciled"] is False
    assert observed["simulation_route_reconciliation"]["baseline_reconciled"] is False
    assert bridge._journal.strategy_positions(session)[0]["net_quantity"] == 1
    bridge.close()

    # Production-default constructor has no enabled route or admission provider.
    # Its readback still recovers the previously committed original intent.
    recovered, token = _candidate_bridge(tmp_path)
    retry = recovered.ingest_event(token, event)
    assert retry["duplicate"] is True
    assert retry["simulation_route_reconciliation"]["status"] == "EXECUTION_OBSERVED"
    assert retry["simulation_route_reconciliation"]["strategy_ledger_event_committed"] is True
    assert retry["ledger_reconciled"] is False
    assert recovered._journal.strategy_positions(session)[0]["net_quantity"] == 1
    assert recovered.commands(token)["commands"] == []
    recovered.close()


def test_pre_purchase_candidate_restart_never_exposes_an_executable_envelope(tmp_path):
    def admission(request):
        return {key: value for key, value in request.items() if key not in {"intent", "payload"}} | {
            "admitted": True, "qualification_revision": "synthetic", "preflight_id": "synthetic-check",
        }

    bridge, token = _candidate_bridge(
        tmp_path, simulation_instruments={"MNQ": "MNQ 03-27"},
        simulation_route_enabled=True, simulation_admission=admission,
    )
    bridge.observe_intent(strategy_intent(intent_id="MNQ:pre-purchase:1"))
    candidate = bridge.status()["last_strategy_intent"]["simulation_candidate"]
    command_id = candidate["candidate_command_id"]
    session = bridge._account_session(bridge._profile)
    assert bridge._journal is not None
    stored = bridge._journal.get(session, command_id)
    assert stored["state"] == "CREATED"
    assert stored["automatic_replay_allowed"] is False
    envelope = bridge.commands(token)
    assert envelope["commands"] == []
    assert envelope["execution_authorized"] is False
    assert envelope["orders_blocked"] is True
    bridge.close()

    recovered, token = _candidate_bridge(tmp_path)
    stored_after_restart = recovered._journal.get(session, command_id)
    assert stored_after_restart["state"] == "CREATED"
    assert stored_after_restart["automatic_replay_allowed"] is False
    restarted_envelope = recovered.commands(token)
    assert restarted_envelope["commands"] == []
    assert restarted_envelope["execution_authorized"] is False
    assert restarted_envelope["orders_blocked"] is True
    recovered.close()


def test_callback_retries_strategy_ledger_commit_after_receipt_write_failure(tmp_path, monkeypatch):
    def admission(request):
        return {key: value for key, value in request.items() if key not in {"intent", "payload"}} | {
            "admitted": True, "qualification_revision": "fixture", "preflight_id": "fixture-check",
        }

    bridge, token = _candidate_bridge(tmp_path, simulation_instruments={"MNQ": "MNQ 03-27"},
                                     simulation_route_enabled=True, simulation_admission=admission)
    bridge.observe_intent(strategy_intent())
    command_id = bridge.status()["last_strategy_intent"]["simulation_candidate"]["candidate_command_id"]
    session = bridge._account_session(bridge._profile)
    bridge._journal.claim_for_dispatch(session, command_ids=[command_id])
    event = account_event("EXECUTION_UPDATE", schema_version="icarus.mffu-ninjatrader-event/2",
                          command_id=command_id, name_tag="ICARUS-CMD-" + command_id, order_type="Market")
    original_record = bridge._journal.record_observation
    failed = {"once": False}

    def fail_receipt_once(account_session, kind, external_id, payload):
        if kind == "simulation_ledger_commit" and not failed["once"]:
            failed["once"] = True
            raise OSError("simulated post-ledger receipt failure")
        return original_record(account_session, kind, external_id, payload)

    monkeypatch.setattr(bridge._journal, "record_observation", fail_receipt_once)
    first = bridge.ingest_event(token, event)
    assert first["ledger_reconciled"] is False
    assert first["reason"] == "DURABLE_BROKER_EVENT_JOURNAL_FAILURE"
    bridge.close()

    # Reconstruct the bridge from the durable journal before retrying the same callback.
    recovered, token = _candidate_bridge(
        tmp_path, simulation_instruments={"MNQ": "MNQ 03-27"},
        simulation_route_enabled=True, simulation_admission=admission,
    )
    retry = recovered.ingest_event(token, event)
    assert retry["duplicate"] is True
    assert retry["ledger_reconciled"] is False
    assert retry["simulation_route_reconciliation"]["strategy_ledger_event_committed"] is True
    assert retry["simulation_route_reconciliation"]["ledger_reconciled"] is False
    assert retry["simulation_route_reconciliation"]["baseline_reconciled"] is False
    account_key = recovered._journal._account_key(session)
    rows = recovered._journal._db.execute(
        "SELECT COUNT(*) FROM mffu_strategy_execution_events WHERE account_session=?",
        (account_key,),
    ).fetchone()
    assert rows[0] == 1
    commits = recovered._journal._db.execute(
        "SELECT COUNT(*) FROM mffu_observations WHERE account_session=? AND kind='simulation_ledger_commit'",
        (account_key,),
    ).fetchone()
    assert commits[0] == 1
    recovered.close()


def test_strategy_ledger_sink_revalidates_persisted_fact_and_replays_idempotently(tmp_path):
    def admission(request):
        return {key: value for key, value in request.items() if key not in {"intent", "payload"}} | {
            "admitted": True, "qualification_revision": "fixture", "preflight_id": "fixture-check",
        }

    bridge, token = _candidate_bridge(tmp_path, simulation_instruments={"MNQ": "MNQ 03-27"},
                                     simulation_route_enabled=True, simulation_admission=admission)
    bridge.observe_intent(strategy_intent())
    command_id = bridge.status()["last_strategy_intent"]["simulation_candidate"]["candidate_command_id"]
    session = bridge._account_session(bridge._profile)
    assert bridge._journal is not None
    bridge._journal.claim_for_dispatch(session, command_ids=[command_id])
    event = account_event(
        "EXECUTION_UPDATE", event_id="sink-integrity-event",
        schema_version="icarus.mffu-ninjatrader-event/2", command_id=command_id,
        name_tag="ICARUS-CMD-" + command_id, order_type="Market",
    )
    captured = []
    canonical_sink = bridge._commit_simulation_strategy_event

    def capture_only(request):
        captured.append(deepcopy(request))
        return {"committed": False}

    bridge._commit_simulation_strategy_event = capture_only
    observed = bridge.ingest_event(token, event)
    bridge._commit_simulation_strategy_event = canonical_sink
    assert observed["accepted"] is True
    assert len(captured) == 1
    request = captured[0]

    mutations = []
    bad_key = deepcopy(request); bad_key["idempotency_key"] = "mffu-event-forged"; mutations.append(bad_key)
    bad_digest = deepcopy(request); bad_digest["fact_sha256"] = "0" * 64; mutations.append(bad_digest)
    bad_event = deepcopy(request); bad_event["event_id"] = "different-event"; mutations.append(bad_event)
    bad_command = deepcopy(request); bad_command["command_id"] = "different-command"; mutations.append(bad_command)
    bad_session = deepcopy(request); bad_session["intent"]["account_session"] = "other-session"; mutations.append(bad_session)
    bad_fact = deepcopy(request); bad_fact["fact"]["action"] = "SellShort"; mutations.append(bad_fact)
    for forged in mutations:
        assert canonical_sink(forged) == {"committed": False}
    assert bridge._journal.strategy_positions(session) == []
    assert bridge._journal._db.execute(
        "SELECT COUNT(*) FROM mffu_strategy_execution_events WHERE account_session=?",
        (bridge._journal._account_key(session),),
    ).fetchone()[0] == 0

    committed = canonical_sink(request)
    replay = canonical_sink(request)
    assert committed["committed"] is True
    assert replay["committed"] is True
    assert replay["projection_status"] == "DUPLICATE"
    assert bridge._journal.strategy_positions(session)[0]["net_quantity"] == 1
    assert bridge._journal._db.execute(
        "SELECT COUNT(*) FROM mffu_strategy_execution_events WHERE account_session=?",
        (bridge._journal._account_key(session),),
    ).fetchone()[0] == 1
    assert bridge.commands(token)["commands"] == []
    assert bridge.commands(token)["execution_authorized"] is False
    bridge.close()


@pytest.mark.parametrize("changes", [{"instrument": "NQ 03-27"}, {"action": "SellShort"}, {"quantity": 2}])
def test_callback_mismatch_cannot_advance_candidate_or_persist_correlated_fact(tmp_path, changes):
    def admission(request):
        return {key: value for key, value in request.items() if key not in {"intent", "payload"}} | {
            "admitted": True, "qualification_revision": "fixture", "preflight_id": "fixture-check",
        }

    bridge, token = _candidate_bridge(tmp_path, simulation_instruments={"MNQ": "MNQ 03-27"},
                                     simulation_route_enabled=True, simulation_admission=admission)
    bridge.observe_intent(strategy_intent())
    command_id = bridge.status()["last_strategy_intent"]["simulation_candidate"]["candidate_command_id"]
    session = bridge._account_session(bridge._profile)
    assert bridge._journal is not None
    bridge._journal.claim_for_dispatch(session, command_ids=[command_id])
    event = account_event(schema_version="icarus.mffu-ninjatrader-event/2", command_id=command_id,
                          name_tag="ICARUS-CMD-" + command_id, order_type="Market", **changes)
    response = bridge.ingest_event(token, event)
    assert response["accepted"] is False
    assert response["reason"] == "SIMULATION_ROUTE_CALLBACK_MISMATCH"
    assert bridge._journal.get(session, command_id)["state"] == "ATTEMPTED"
    assert bridge._journal.broker_fact_count(session) == 0
    assert bridge.commands(token)["commands"] == []
    bridge.close()


def test_unmapped_legacy_journal_history_blocks_empty_v2_status_and_baseline(tmp_path):
    path = tmp_path / "legacy-profile-history.db"
    legacy_session = '["old-random-connection-id","Sim101"]'
    legacy = MffuBridge(clock=lambda: 1000.0, journal_path=path)
    assert legacy._journal is not None
    legacy_key = legacy._journal._account_key(legacy_session)
    legacy._journal.record_proposal(
        legacy_session, "old-proposal", sequence=1, bar_index=1, bar_ts=None,
        source="LegacyStrategy", asset="MNQ", method="entry", side="long", quantity=1,
    )
    legacy.close()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DELETE FROM mffu_meta WHERE key='mffu_profile_v2_history_quarantine_v1'")

    bridge = MffuBridge(clock=lambda: 1000.0, journal_path=path, readback_root=tmp_path)
    pairing = bridge.pair(config())
    token = bridge.exchange(pairing["pairing_code"])["bridge_token"]
    status = bridge.status()

    integrity = status["durable_command_journal_history_integrity"]
    assert integrity["status"] == "UNATTRIBUTED_LEGACY_HISTORY"
    assert integrity["legacy_session_history_unattributed"] is True
    assert integrity["history_complete"] is False
    assert integrity["baseline_reconciled"] is False
    assert status["durable_broker_fact_readback"]["facts"] == []
    assert status["durable_broker_fact_readback"]["facts_total"] is None
    assert status["durable_broker_fact_readback"]["truncated"] is None
    assert status["durable_broker_fact_readback"]["history_complete"] is False
    assert status["durable_broker_fact_readback"]["blocker"] == "MFFU_LEGACY_COMMAND_JOURNAL_HISTORY_UNATTRIBUTED"
    assert status["durable_strategy_intent_receipt_count"] is None
    assert status["durable_account_event_receipt_count"] is None
    assert status["strategy_intent_count"] is None
    assert status["account_lifecycle_event_count"] is None
    assert status["account_lifecycle_projection"]["observed_event_count"] is None
    assert status["durable_command_dispatch_readback"]["status"] == "UNATTRIBUTED_LEGACY_HISTORY"
    assert status["account_lifecycle_projection"]["history_complete"] is False
    assert "MFFU_LEGACY_COMMAND_JOURNAL_HISTORY_UNATTRIBUTED" in status["account_lifecycle_projection"]["blockers"]
    assert status["verified_lifecycle_baseline_required"] is True
    assert status["baseline_reconciled"] is False
    assert status["execution_authorized"] is False
    assert "MFFU_LEGACY_COMMAND_JOURNAL_HISTORY_UNATTRIBUTED" in status["blockers"]
    assert legacy_key not in json.dumps(status)
    assert "old-random-connection-id" not in json.dumps(status)
    assert bridge.commands(token)["commands"] == []
    assert bridge.commands(token)["execution_authorized"] is False
    bridge.close()
