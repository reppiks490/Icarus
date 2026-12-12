import json
from pathlib import Path

import pytest

from icarus_engine.mffu_policy import evaluate_mffu_intent, resolve_mffu_program


def profile(program: str = "Builder", stage: str = "Evaluation", size: object = 50000, variant: object = "Default MLL") -> dict:
    return {"program": program, "stage": stage, "size_usd": size, "variant": variant}


def test_builder_50k_alternate_mll_preview_keeps_soft_dll_and_contract_caps():
    result = resolve_mffu_program(profile(variant="Alternate MLL add-on: exact agreement required"))
    assert result["status"] == "UNVERIFIED_DISPLAY_ONLY"
    assert result["new_intents_blocked"] is True
    assert result["execution_authorized"] is False
    assert result["limits"]["max_loss_usd"] == 1500
    assert result["limits"]["daily_loss_usd"] is None
    assert result["limits"]["daily_loss_behavior"] == "CONFLICTED"
    assert result["limits"]["daily_loss_rule_status"] == "CONFLICTED"
    assert result["blockers"].count("MFFU_BUILDER_DAILY_LOSS_RULE_CONFLICT") == 1
    assert result["limits"]["rule_conflicts"][0]["claims"][0]["value_usd"] == 1000
    assert result["limits"]["max_minis"] == 4
    assert result["limits"]["profit_target_usd"] == 3000


def test_current_builder_public_limits_include_100k_and_150k_evaluation_rules():
    for size, mll, dll, max_mini in ((100000, 3000, 1750, 6), (150000, 4500, 2500, 9)):
        result = resolve_mffu_program(profile(size=size))
        assert result["limits"]["max_loss_usd"] == mll
        assert result["limits"]["daily_loss_usd"] is None
        assert result["limits"]["daily_loss_behavior"] == "CONFLICTED"
        assert result["limits"]["daily_loss_rule_status"] == "CONFLICTED"
        assert result["limits"]["rule_conflicts"][0]["claims"][0]["value_usd"] == dll
        assert result["limits"]["max_minis"] == max_mini
        assert result["limits"]["minimum_trading_days"] == 1


def test_builder_daily_loss_conflict_is_reported_and_blocks_preflight():
    result = resolve_mffu_program(profile())
    conflict = result["limits"]["rule_conflicts"][0]
    assert conflict["rule"] == "daily_loss_limit"
    assert conflict["status"] == "CONFLICTED"
    assert conflict["claims"][0]["behavior"] == "SOFT_PAUSE"
    assert conflict["claims"][1]["behavior"] == "NONE"
    assert result["limits"]["daily_loss_usd"] is None
    assert "MFFU_BUILDER_DAILY_LOSS_RULE_CONFLICT" in result["blockers"]

    intent = evaluate_mffu_intent(
        profile(),
        {"received_at": 1000, "daily_realized_pnl": 0, "high_water_equity": 50000,
         "available_margin": 50000, "positions": [], "open_orders": []},
        {"symbol": "MNQ 03-27", "side": "buy", "quantity": 1},
        now=1001,
    )
    assert "MFFU_BUILDER_DAILY_LOSS_RULE_CONFLICT" in intent["blockers"]
    assert intent["execution_authorized"] is False


def test_rapid_eod_requires_exact_checkout_variant():
    result = resolve_mffu_program(profile("Rapid EOD", "Evaluation", 25000, None))
    assert result["limits"] is None
    assert "RAPID_EOD_DLL_VARIANT_MUST_MATCH_CHECKOUT_AGREEMENT" in result["blockers"]


def test_pro_sim_funded_uses_mini_and_micro_size_cap_and_blocks_tier1_news():
    result = resolve_mffu_program(profile("Pro", "Sim Funded", 100000, "Default / no add-on"))
    assert result["limits"]["max_minis"] == 6
    assert result["limits"]["max_micros"] == 6
    assert result["limits"]["tier1_news_allowed"] is False
    assert result["limits"]["all_news_flatten_minutes_before_after"] == 2
    assert result["execution_authorized"] is False


def test_pro_evaluation_and_one_day_variant_are_distinct():
    regular = resolve_mffu_program(profile("Pro", "Evaluation", 50000, None))
    one_day = resolve_mffu_program(profile(
        "Pro 50K One Day", "Evaluation", 50000, "Default / no add-on"
    ))
    assert regular["limits"]["profit_target_usd"] == 3000
    assert regular["limits"]["consistency_percent"] == 50
    assert one_day["limits"]["profit_target_usd"] == 4000
    assert one_day["limits"]["consistency_percent"] is None
    assert one_day["limits"]["minimum_trading_days"] == 1


def test_pro_one_day_requires_explicit_50k_size():
    for size in (None, 25000, 100000):
        result = resolve_mffu_program(profile(
            "Pro 50K One Day", "Evaluation", size, "Default / no add-on"
        ))
        assert result["limits"] is None
        assert "PRO_ONE_DAY_SIZE_MUST_BE_50000" in result["blockers"]
        assert result["new_intents_blocked"] is True
        assert result["execution_authorized"] is False

    valid = resolve_mffu_program(profile(
        "Pro 50K One Day", "Evaluation", 50000, "Default / no add-on"
    ))
    assert valid["limits"]["size_usd"] == 50000
    assert valid["limits"]["profit_target_usd"] == 4000
    assert valid["limits"]["minimum_trading_days"] == 1


def test_pro_one_day_requires_exact_checkout_variant():
    for variant in (None, "", "One Day", "Unexpected"):
        result = resolve_mffu_program(profile("Pro 50K One Day", "Evaluation", 50000, variant))
        assert result["limits"] is None
        assert "PRO_ONE_DAY_VARIANT_MUST_MATCH_CHECKOUT_AGREEMENT" in result["blockers"]
        assert result["execution_authorized"] is False


@pytest.mark.parametrize("size", [25000, 50000])
@pytest.mark.parametrize("variant", [[], {}])
def test_rapid_malformed_json_variants_fail_closed_in_resolver_and_preflight(size, variant):
    result = resolve_mffu_program(profile("Rapid", "Evaluation", size, variant))
    assert result["limits"] is None
    assert "RAPID_VARIANT_MUST_BE_STRING" in result["blockers"]
    assert result["execution_authorized"] is False

    account = {"received_at": 1000, "daily_realized_pnl": 0,
               "high_water_equity": 50000, "available_margin": 50000}
    intent = {"symbol": "MNQ 03-27", "side": "buy", "quantity": 1}
    preflight = evaluate_mffu_intent(
        profile("Rapid", "Evaluation", size, variant), account, intent, now=1001
    )
    assert "RAPID_VARIANT_MUST_BE_STRING" in preflight["blockers"]
    assert preflight["execution_authorized"] is False


@pytest.mark.parametrize("cohort", [[], {}, False])
def test_rapid_50k_malformed_purchase_cohort_fails_closed(cohort):
    selected = profile("Rapid", "Evaluation", 50000, "Default: no Daily Loss Limit")
    selected["purchase_cohort"] = cohort
    result = resolve_mffu_program(selected)
    assert result["limits"] is None
    assert "RAPID_50K_VARIANT_AND_PURCHASE_COHORT_CONFLICT" in result["blockers"]
    assert result["execution_authorized"] is False


def test_builder_mll_variants_must_match_selected_size():
    for size in (25000, 100000, 150000):
        for variant in (
            "Alternate MLL add-on: exact agreement required",
            "Unknown MLL option",
        ):
            result = resolve_mffu_program(profile(size=size, variant=variant))
            assert result["limits"] is None
            assert "BUILDER_MLL_VARIANT_UNSUPPORTED_FOR_SIZE" in result["blockers"]
            assert result["execution_authorized"] is False

    for variant in (None, "", "Default MLL"):
        result = resolve_mffu_program(profile(size=25000, variant=variant))
        assert result["limits"]["max_loss_usd"] == 1000
        assert result["execution_authorized"] is False

    for variant in (None, "", "Unknown MLL option"):
        result = resolve_mffu_program(profile(size=50000, variant=variant))
        assert result["limits"] is None
        assert "BUILDER_50K_MLL_VARIANT_MUST_MATCH_CHECKOUT_AGREEMENT" in result["blockers"]
        assert result["execution_authorized"] is False


def test_builder_malformed_json_variants_fail_closed_in_resolver_and_preflight():
    account = {"received_at": 1000, "daily_realized_pnl": 0, "high_water_equity": 50000, "available_margin": 50000}
    intent = {"symbol": "MNQ 03-27", "side": "buy", "quantity": 1}
    for size in (25000, 50000, 100000, 150000):
        blocker = (
            "BUILDER_50K_MLL_VARIANT_MUST_MATCH_CHECKOUT_AGREEMENT"
            if size == 50000 else "BUILDER_MLL_VARIANT_UNSUPPORTED_FOR_SIZE"
        )
        for variant in ([], {}):
            result = resolve_mffu_program(profile(size=size, variant=variant))
            assert result["limits"] is None
            assert blocker in result["blockers"]
            assert result["execution_authorized"] is False

            preflight = evaluate_mffu_intent(
                profile(size=size, variant=variant), account, intent, now=1001
            )
            assert blocker in preflight["blockers"]
            assert preflight["execution_authorized"] is False


def test_signature_is_not_routed_through_ninjatrader():
    result = resolve_mffu_program(profile("Signature 10K", "Evaluation", 10000, None))
    assert result["limits"] is None
    assert "SIGNATURE_REQUIRES_HYPERPROP_NOT_NINJATRADER" in result["blockers"]


def test_current_public_news_and_conduct_rules_are_exposed():
    result = resolve_mffu_program(profile())
    limits = result["limits"]
    assert limits["tier1_news_allowed"] is True
    assert limits["all_news_flatten_minutes_before_after"] == 2
    assert limits["conduct_rules"]["high_frequency_trading_allowed"] is False
    assert limits["conduct_rules"]["simulated_fill_exploitation_allowed"] is False
    assert limits["conduct_rules"]["hedging_allowed"] is False
    assert limits["conduct_rules"]["copy_trading_other_traders_allowed"] is False
    assert limits["conduct_rules"]["cross_account_collaboration_allowed"] is False
    assert limits["conduct_rules"]["shared_device_allowed"] is False
    assert "SI" in limits["restricted_instruments"]
    assert limits["micro_metal_total_cap"] == 5


def test_preflight_blocks_currently_restricted_products_and_micro_metals():
    account = {"received_at": 1000, "daily_realized_pnl": 0, "high_water_equity": 50000, "available_margin": 50000}
    restricted = evaluate_mffu_intent(profile(), account, {"symbol": "SI 03-27", "side": "buy", "quantity": 1}, now=1001)
    metal = evaluate_mffu_intent(profile(), account, {"symbol": "MGC 02-27", "side": "buy", "quantity": 6}, now=1001)
    assert "MFFU_TEMPORARY_INSTRUMENT_RESTRICTION" in restricted["blockers"]
    assert "MFFU_MICRO_METAL_TOTAL_CAP" in metal["blockers"]
    assert "MFFU_MICRO_METAL_TOTAL_CAP" in metal["blockers"]
    assert restricted["execution_authorized"] is False
    assert metal["execution_authorized"] is False


def test_preflight_counts_open_positions_and_orders_in_combined_contract_cap():
    account = {
        "received_at": 1000, "daily_realized_pnl": 0, "high_water_equity": 50000,
        "available_margin": 50000,
        "positions": [{"instrument": "NQ 03-27", "quantity": 3, "market_position": "Long"}],
        "open_orders": [{"instrument": "MNQ 03-27", "quantity": 11, "side": "Buy", "state": "Working"}],
    }
    result = evaluate_mffu_intent(profile(), account, {"symbol": "ES 03-27", "side": "buy", "quantity": 1}, now=1001)
    assert result["projected_exposure"]["mini_equivalent"] == 5.1
    assert "MFFU_CROSS_INSTRUMENT_EXPOSURE_CAP" in result["blockers"]
    assert result["new_intent_allowed"] is False


def test_preflight_blocks_hedging_between_mini_and_micro_of_same_underlying():
    account = {
        "received_at": 1000, "daily_realized_pnl": 0, "high_water_equity": 50000,
        "available_margin": 50000,
        "positions": [{"instrument": "NQ 03-27", "quantity": 1, "market_position": "Long"}],
        "open_orders": [],
    }
    result = evaluate_mffu_intent(profile(), account, {"symbol": "MNQ 03-27", "side": "sell", "quantity": 1}, now=1001)
    assert "MFFU_HEDGING_PROHIBITED" in result["blockers"]


def test_preflight_never_authorizes_an_order_even_with_fresh_account_data():
    result = evaluate_mffu_intent(
        profile(),
        {"received_at": 1000, "daily_realized_pnl": 0, "high_water_equity": 50000, "available_margin": 50000},
        {"symbol": "MNQ 03-27", "side": "buy", "quantity": 1},
        now=1001,
    )
    assert result["new_intent_allowed"] is False
    assert result["execution_authorized"] is False
    assert "FIRM_RULE_PROFILE_NOT_QUALIFIED_FOR_THIS_ACCOUNT" in result["blockers"]
    assert "NINJATRADER_ORDER_AND_FILL_RECONCILIATION_NOT_IMPLEMENTED" in result["blockers"]

def test_numeric_prefix_and_micro_underlying_aliases_are_normalized():
    account = {
        "received_at": 1000, "daily_realized_pnl": 0, "high_water_equity": 50000,
        "available_margin": 50000,
        "positions": [{"instrument": "RTY 03-27", "quantity": 1, "market_position": "Long"}],
        "open_orders": [],
    }
    result = evaluate_mffu_intent(profile(), account, {"symbol": "M2K 03-27", "side": "sell", "quantity": 1}, now=1001)
    assert "MFFU_HEDGING_PROHIBITED" in result["blockers"]
    currency = evaluate_mffu_intent(profile(), {"received_at": 1000}, {"symbol": "6A 03-27", "side": "buy", "quantity": 1}, now=1001)
    assert "SUPPORTED_FUTURES_INSTRUMENT_REQUIRED" not in currency["blockers"]

def test_rapid_eod_default_and_dll_variants_have_distinct_daily_loss_previews():
    default = resolve_mffu_program(profile(
        "Rapid EOD", "Evaluation", 25000, "Default: no Daily Loss Limit"
    ))
    assert default["limits"]["daily_loss_usd"] is None
    assert default["limits"]["daily_loss_behavior"] == "NONE"

    for stage in ("Evaluation", "Sim Funded"):
        for size, expected_dll in ((25000, 500), (50000, 1000)):
            result = resolve_mffu_program(profile(
                "Rapid EOD", stage, size, "Daily Loss Limit add-on: exact agreement required"
            ))
            assert result["limits"]["daily_loss_usd"] == expected_dll
            assert result["limits"]["daily_loss_behavior"] == "SOFT_PAUSE"
            assert result["execution_authorized"] is False
            assert any("18337038-rapid-eod-with-dll-a-detailed-look" in url for url in result["limits"]["source_urls"])


def test_rapid_eod_unknown_variant_fails_closed():
    result = resolve_mffu_program(profile("Rapid EOD", "Evaluation", 50000, "Unknown add-on"))
    assert result["limits"] is None
    assert "RAPID_EOD_DLL_VARIANT_MUST_MATCH_CHECKOUT_AGREEMENT" in result["blockers"]


def test_rapid_25k_dll_variant_is_visible_but_enforcement_remains_unverified():
    no_dll = resolve_mffu_program(profile(
        "Rapid", "Evaluation", 25000, "Default: no Daily Loss Limit"
    ))
    dll = resolve_mffu_program(profile(
        "Rapid", "Evaluation", 25000, "Daily Loss Limit add-on: exact agreement required"
    ))

    assert no_dll["limits"]["daily_loss_usd"] is None
    assert no_dll["limits"]["variant"] == "Default: no Daily Loss Limit"
    assert dll["limits"]["daily_loss_usd"] == 500
    assert dll["limits"]["daily_loss_behavior"] == "UNSPECIFIED"
    assert dll["limits"]["daily_loss_rule_status"] == "UNRESOLVED_ENFORCEMENT_BEHAVIOR"
    assert "MFFU_RAPID_DLL_ENFORCEMENT_BEHAVIOR_UNVERIFIED" in dll["blockers"]
    assert dll["execution_authorized"] is False


def test_rapid_50k_evaluation_requires_purchase_cohort_and_applies_new_purchase_cap():
    missing = resolve_mffu_program(profile(
        "Rapid", "Evaluation", 50000, "Default: no Daily Loss Limit"
    ))
    new = resolve_mffu_program({
        **profile("Rapid", "Evaluation", 50000, "Daily Loss Limit add-on: exact agreement required"),
        "purchase_cohort": "NEW_PURCHASE_ON_OR_AFTER_2026-12-08",
    })
    legacy = resolve_mffu_program({
        **profile("Rapid", "Evaluation", 50000, "Default: no Daily Loss Limit"),
        "purchase_cohort": "LEGACY_ACCOUNT_PRE_2026-12-08",
    })

    assert missing["limits"] is None
    assert "RAPID_50K_PURCHASE_COHORT_REQUIRED_FOR_CONTRACT_CAP" in missing["blockers"]
    assert (new["limits"]["max_minis"], new["limits"]["max_micros"]) == (4, 40)
    assert new["limits"]["daily_loss_usd"] == 1000
    assert new["limits"]["purchase_cohort"] == "NEW_PURCHASE_ON_OR_AFTER_2026-12-08"
    assert (legacy["limits"]["max_minis"], legacy["limits"]["max_micros"]) == (5, 50)
    assert new["execution_authorized"] is False
    assert legacy["execution_authorized"] is False


def test_rapid_funded_account_count_preview_tracks_dll_variant():
    no_dll = resolve_mffu_program(profile(
        "Rapid", "Sim Funded", 50000, "Default: no Daily Loss Limit"
    ))
    dll = resolve_mffu_program(profile(
        "Rapid", "Sim Funded", 25000, "Daily Loss Limit add-on: exact agreement required"
    ))

    assert no_dll["limits"]["public_plan_max_active_sim_funded_accounts"] == 3
    assert dll["limits"]["public_plan_max_active_sim_funded_accounts"] == 5
    assert no_dll["execution_authorized"] is False
    assert dll["execution_authorized"] is False


def test_rapid_catalog_variants_reach_policy_without_crossing_into_pro():
    rules = json.loads((Path(__file__).parents[1] / "icarus_engine" / "propfirm-rules.json").read_text(encoding="utf-8"))
    mffu = next(firm for firm in rules["firms"] if firm["id"] == "myfundedfutures")
    account_types = {item["name"]: item for item in mffu["account_types"]}
    rapid = account_types["Rapid"]
    variants = rapid["variants"]

    assert "variants" not in account_types["Pro"]
    cases = (
        (variants[0], 25000, (3, 30), None, None),
        (variants[1], 25000, (3, 30), None, 500),
        (variants[2], 50000, (4, 40), "NEW_PURCHASE_ON_OR_AFTER_2026-12-08", None),
        (variants[3], 50000, (4, 40), "NEW_PURCHASE_ON_OR_AFTER_2026-12-08", 1000),
        (variants[4], 50000, (5, 50), "LEGACY_ACCOUNT_PRE_2026-12-08", None),
        (variants[5], 50000, (5, 50), "LEGACY_ACCOUNT_PRE_2026-12-08", 1000),
        (variants[6], 100000, (8, 80), None, None),
        (variants[6], 150000, (10, 100), None, None),
    )

    assert len(variants) == 7
    for variant, size, expected_contract_cap, expected_cohort, expected_daily_loss in cases:
        result = resolve_mffu_program({
            "program": "Rapid", "stage": "Evaluation", "size_usd": size, "variant": variant,
        })

        assert result["limits"] is not None, (variant, size, result["blockers"])
        assert (result["limits"]["max_minis"], result["limits"]["max_micros"]) == expected_contract_cap
        assert result["limits"]["purchase_cohort"] == expected_cohort
        assert result["limits"]["daily_loss_usd"] == expected_daily_loss
        assert result["execution_authorized"] is False
        if expected_daily_loss is not None:
            assert "MFFU_RAPID_DLL_ENFORCEMENT_BEHAVIOR_UNVERIFIED" in result["blockers"]



def test_current_mffu_instrument_catalog_is_explicit_and_restrictions_are_removed():
    result = resolve_mffu_program(profile())
    limits = result["limits"]
    listed = {
        "6A", "6B", "6C", "NQ", "RTY", "ES", "6E", "6J", "HE", "LE",
        "M6A", "MBT", "MNQ", "M2K", "MES", "M6E", "MET", "6N", "NKD", "6S",
        "HG", "GC", "MGC", "PL", "SI", "SIL",
        "ZC", "YM", "MYM", "ZS", "ZM", "ZL", "ZW",
        "CL", "QM", "HO", "MCL", "NG", "RB", "QG",
    }
    restricted = {"SI", "HG", "PL", "NG", "QG"}
    assert set(limits["listed_instruments"]) == listed
    assert set(limits["restricted_instruments"]) == restricted
    assert set(limits["publicly_tradeable_instruments"]) == listed - restricted
    assert limits["instrument_list_review_date"] == "2026-12-04"


def test_preflight_fails_closed_for_unlisted_instrument_roots():
    account = {
        "received_at": 1000, "daily_realized_pnl": 0, "high_water_equity": 50000,
        "available_margin": 50000, "positions": [], "open_orders": [],
    }
    incoming = evaluate_mffu_intent(
        profile(), account, {"symbol": "ZB 03-27", "side": "buy", "quantity": 1}, now=1001
    )
    assert "MFFU_INSTRUMENT_NOT_ON_CURRENT_FIRM_LIST" in incoming["blockers"]
    assert incoming["execution_authorized"] is False

    held = evaluate_mffu_intent(
        profile(),
        {**account, "positions": [{"instrument": "ZB 03-27", "quantity": 1, "market_position": "Long"}]},
        {"symbol": "MNQ 03-27", "side": "buy", "quantity": 1},
        now=1001,
    )
    assert "MFFU_ACCOUNT_EXPOSURE_HAS_UNLISTED_INSTRUMENT" in held["blockers"]


def test_preflight_recognizes_listed_contract_and_blocks_every_current_restriction():
    account = {
        "received_at": 1000, "daily_realized_pnl": 0, "high_water_equity": 50000,
        "available_margin": 50000, "positions": [], "open_orders": [],
    }
    allowed = evaluate_mffu_intent(
        profile(), account, {"symbol": "MNQ 03-27", "side": "buy", "quantity": 1}, now=1001
    )
    assert "MFFU_INSTRUMENT_NOT_ON_CURRENT_FIRM_LIST" not in allowed["blockers"]

    for root in ("SI", "HG", "PL", "NG", "QG"):
        result = evaluate_mffu_intent(
            profile(), account, {"symbol": f"{root} 03-27", "side": "buy", "quantity": 1}, now=1001
        )
        assert "MFFU_TEMPORARY_INSTRUMENT_RESTRICTION" in result["blockers"]



def test_preflight_enforces_the_published_mffu_session_window_and_dst():
    from datetime import datetime, timezone

    account = {
        "received_at": 0, "daily_realized_pnl": 0, "high_water_equity": 50000,
        "available_margin": 50000, "positions": [], "open_orders": [],
    }

    def check(utc_text):
        timestamp = datetime.fromisoformat(utc_text).replace(tzinfo=timezone.utc).timestamp()
        return evaluate_mffu_intent(
            profile(), {**account, "received_at": timestamp},
            {"symbol": "MNQ 03-27", "side": "buy", "quantity": 1},
            now=timestamp,
        )

    assert "MFFU_GENERAL_TRADING_WINDOW_CLOSED" in check("2026-12-06T22:59:00").get("blockers", [])
    assert "MFFU_GENERAL_TRADING_WINDOW_CLOSED" not in check("2026-12-06T23:00:00").get("blockers", [])
    assert "MFFU_GENERAL_TRADING_WINDOW_CLOSED" in check("2026-12-05T17:00:00").get("blockers", [])
    assert "MFFU_GENERAL_TRADING_WINDOW_CLOSED" not in check("2026-12-04T21:09:00").get("blockers", [])
    assert "MFFU_GENERAL_TRADING_WINDOW_CLOSED" in check("2026-12-04T21:10:00").get("blockers", [])
    assert "MFFU_GENERAL_TRADING_WINDOW_CLOSED" not in check("2026-07-05T22:00:00").get("blockers", [])


def test_preflight_blocks_until_mffu_news_window_and_flatten_controls_exist():
    account = {
        "received_at": 1000,
        "daily_realized_pnl": 0,
        "high_water_equity": 50000,
        "available_margin": 50000,
    }
    result = evaluate_mffu_intent(
        profile(), account,
        {"symbol": "MNQ 03-27", "side": "buy", "quantity": 1},
        now=1001,
    )

    assert "MFFU_NEWS_WINDOW_AND_REQUIRED_FLATTEN_RULES_NOT_ENFORCED" in result["blockers"]
    assert result["new_intent_allowed"] is False
    assert result["execution_authorized"] is False


def test_product_session_preview_respects_livestock_and_corn_windows():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    def check(root, text):
        ts=datetime.fromisoformat(text).replace(tzinfo=ZoneInfo("America/Chicago")).timestamp()
        result=evaluate_mffu_intent(profile(),{"received_at":ts},
                                    {"symbol":root,"side":"buy","quantity":1},now=ts)
        assert result["execution_authorized"] is False
        return result["blockers"]

    closed="MFFU_INSTRUMENT_REGULAR_SESSION_CLOSED"
    for root in ("HE","LE"):
        assert closed in check(root,"2026-12-03T08:29:59")
        assert closed not in check(root,"2026-12-03T08:30:00")
        assert closed in check(root,"2026-12-03T13:05:00")
        assert closed in check(root,"2026-12-06T19:00:00")
    assert closed in check("ZC","2026-12-03T07:45:00")
    assert closed not in check("ZC","2026-12-03T08:30:00")
    assert closed in check("ZC","2026-12-03T13:20:00")
    assert closed in check("ZC","2026-12-06T18:59:59")
    assert closed not in check("ZC","2026-12-06T19:00:00")
    assert closed in check("ZC","2026-12-04T19:00:00")

def test_conflicting_grain_hours_cannot_be_interpreted_as_open():
    from datetime import datetime, timezone
    ts=datetime(2026,12,3,16,tzinfo=timezone.utc).timestamp()
    for root in ("ZS","ZM","ZL","ZW"):
        result=evaluate_mffu_intent(profile(),{"received_at":ts},
                                    {"symbol":root,"side":"buy","quantity":1},now=ts)
        assert "MFFU_INSTRUMENT_SESSION_SOURCE_CONFLICT" in result["blockers"]
        assert not result["execution_authorized"]

def test_invalid_account_risk_values_and_snapshot_time_are_flagged():
    account={"received_at":True,"daily_realized_pnl":float("nan"),
             "high_water_equity":"50000","available_margin":False}
    result=evaluate_mffu_intent(profile(),account,{"symbol":"MNQ","side":"buy","quantity":1},now=1000)
    assert "ACCOUNT_SNAPSHOT_INVALID" in result["blockers"]
    for field in ("daily_realized_pnl","high_water_equity","available_margin"):
        assert "ACCOUNT_RISK_FIELD_INVALID:"+field in result["blockers"]
    assert not result["execution_authorized"]
