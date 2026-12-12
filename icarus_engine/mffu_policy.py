"""Source-derived MFFU plan limits and fail-closed account exposure preflight.

This is a public-rule preview, not account qualification or order authorization.
Exact dated checkout terms, firm identity, stage, live telemetry, per-contract
margin and order/fill reconciliation remain separate requirements.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import math
import re

_SIZES = {
    "Pro": {50000: (2000, 3, 30, 3000), 100000: (3000, 6, 60, 6000), 150000: (4500, 9, 90, 9000)},
    "Rapid": {25000: (1000, 3, 30, 1500), 50000: (2000, 5, 50, 3000), 100000: (3000, 8, 80, 6000), 150000: (4500, 10, 100, 9000)},
    "Rapid EOD": {25000: (1000, 2, 20, 1500), 50000: (2000, 3, 30, 3000)},
    "Builder": {25000: (1000, 2, 20, 1500), 50000: (2000, 4, 40, 3000), 100000: (3000, 6, 60, 6000), 150000: (4500, 9, 90, 9000)},
}
_MICROS = {"MNQ", "MES", "M2K", "MYM", "MGC", "SIL", "MCL", "M6A", "M6E", "MET"}
_METAL_MICROS = {"MGC", "SIL"}
_LISTED_INSTRUMENTS = {
    "6A", "6B", "6C", "NQ", "RTY", "ES", "6E", "6J", "HE", "LE",
    "M6A", "MBT", "MNQ", "M2K", "MES", "M6E", "MET", "6N", "NKD", "6S",
    "HG", "GC", "MGC", "PL", "SI", "SIL",
    "ZC", "YM", "MYM", "ZS", "ZM", "ZL", "ZW",
    "CL", "QM", "HO", "MCL", "NG", "RB", "QG",
}
_RESTRICTED = {"SI", "HG", "PL", "NG", "QG"}
_SOURCE_URLS = [
    "https://help.myfundedfutures.com/en/articles/13745661-payout-policy-overview-best-and-fastest-prop-firm-payouts",
    "https://help.myfundedfutures.com/en/articles/17036130-builder-plan-25k-a-comprehensive-look",
    "https://help.myfundedfutures.com/en/articles/14290805-builder-plan-50k-a-comprehensive-guide",
    "https://help.myfundedfutures.com/en/articles/17005296-builder-plan-100k-comprehensive-guide",
    "https://help.myfundedfutures.com/en/articles/17035331-builder-plan-150k-comprehensive-guide",
    "https://help.myfundedfutures.com/en/articles/11802636-traders-evaluation-simplified",
    "https://help.myfundedfutures.com/en/articles/14116402-rapid-plan-25k-a-comprehensive-look",
    "https://help.myfundedfutures.com/en/articles/13134709-rapid-plan-50k-a-comprehensive-look",
    "https://help.myfundedfutures.com/en/articles/16158363-rapid-eod-50k-a-comprehensive-look",
    "https://help.myfundedfutures.com/en/articles/18337038-rapid-eod-with-dll-a-detailed-look",
    "https://help.myfundedfutures.com/en/articles/17573707-comprehensive-look-into-redesigned-pro-plan",
    "https://help.myfundedfutures.com/en/articles/9735811-futures-instrument-list",
    "https://help.myfundedfutures.com/en/articles/8230009-news-trading-policy",
    "https://help.myfundedfutures.com/en/articles/8444599-fair-play-and-prohibited-trading-practices",
    "https://help.myfundedfutures.com/en/articles/10244682-cross-instrument-policy",
]
_RAPID_50K_VARIANTS = {
    "Rapid 50K new purchase on/after 2026-12-08: default no DLL (4 mini / 40 micro Evaluation cap)":
        ("NEW_PURCHASE_ON_OR_AFTER_2026-12-08", False),
    "Rapid 50K new purchase on/after 2026-12-08: DLL $1,000 (4 mini / 40 micro Evaluation cap)":
        ("NEW_PURCHASE_ON_OR_AFTER_2026-12-08", True),
    "Rapid 50K legacy pre-2026-12-08: default no DLL (5 mini / 50 micro Evaluation cap)":
        ("LEGACY_ACCOUNT_PRE_2026-12-08", False),
    "Rapid 50K legacy pre-2026-12-08: DLL $1,000 (5 mini / 50 micro Evaluation cap)":
        ("LEGACY_ACCOUNT_PRE_2026-12-08", True),
}


def _blocked(blocker: str | None = None) -> dict:
    blockers = [
        "ACCOUNT_AGREEMENT_AND_STAGE_NOT_VERIFIED",
        "ORDER_ROUTE_AND_FILL_RECONCILIATION_NOT_IMPLEMENTED",
        "NINJATRADER_ORDER_AND_FILL_RECONCILIATION_NOT_IMPLEMENTED",
        "PER_CONTRACT_MARGIN_NOT_VERIFIED",
        "MFFU_NEWS_WINDOW_AND_REQUIRED_FLATTEN_RULES_NOT_ENFORCED",
    ]
    if blocker:
        blockers.insert(0, blocker)
    return {
        "schema_version": "icarus.mffu-policy-preview/1",
        "status": "UNVERIFIED_DISPLAY_ONLY",
        "new_intents_blocked": True,
        "execution_authorized": False,
        "limits": None,
        "blockers": blockers,
    }


def resolve_mffu_program(profile: dict | None) -> dict:
    """Resolve public limits for an exact catalog selection; never qualifies it."""
    if not isinstance(profile, dict):
        return _blocked("EXACT_MFFU_PROGRAM_SELECTION_REQUIRED")
    original_program = profile.get("program")
    program, stage, size, variant = original_program, profile.get("stage"), profile.get("size_usd"), profile.get("variant")
    purchase_cohort = profile.get("purchase_cohort")
    if original_program in {"Signature 5K", "Signature 10K", "Signature 20K"}:
        return _blocked("SIGNATURE_REQUIRES_HYPERPROP_NOT_NINJATRADER")
    if stage == "Live":
        return _blocked("LIVE_ACCOUNT_REQUIRES_ITS_OWN_DATED_AGREEMENT_AND_ROUTE")
    if stage not in {"Evaluation", "Sim Funded"}:
        return _blocked("UNSUPPORTED_OR_LEGACY_STAGE_REQUIRES_DATED_AGREEMENT")
    if program == "Pro 50K One Day":
        if type(size) is not int or size != 50000:
            return _blocked("PRO_ONE_DAY_SIZE_MUST_BE_50000")
        if variant != "Default / no add-on":
            return _blocked("PRO_ONE_DAY_VARIANT_MUST_MATCH_CHECKOUT_AGREEMENT")
        program, size = "Pro", 50000
        if stage != "Evaluation":
            return _blocked("PRO_ONE_DAY_VARIANT_IS_EVALUATION_ONLY")
    row = _SIZES.get(program, {}).get(size) if type(size) is int else None
    if row is None:
        return _blocked("PROGRAM_SIZE_COMBINATION_NOT_IN_CURRENT_PUBLIC_RULES")
    mll, mini_cap, micro_cap, target = row
    daily_loss = None
    daily_loss_behavior = "NONE"
    loss_type = "EOD_TRAILING"
    consistency = None
    min_days = None
    news_allowed = True
    scaling = None
    variant_required = False
    daily_loss_rule_status = "PUBLIC_PREVIEW"
    rule_conflicts = []

    if program == "Builder":
        # MFFU's plan-specific Builder pages list a soft-pause DLL, while its
        # current payout overview says Builder has no DLL. Keep both claims
        # visible and leave the enforceable preview unset until the exact
        # account agreement or a current firm clarification resolves the conflict.
        claimed_daily_loss = {25000: 600, 50000: 1000, 100000: 1750, 150000: 2500}[size]
        daily_loss = None
        daily_loss_behavior = "CONFLICTED"
        daily_loss_rule_status = "CONFLICTED"
        builder_source_by_size = {
            25000: "https://help.myfundedfutures.com/en/articles/17036130-builder-plan-25k-a-comprehensive-look",
            50000: "https://help.myfundedfutures.com/en/articles/14290805-builder-plan-50k-a-comprehensive-guide",
            100000: "https://help.myfundedfutures.com/en/articles/17005296-builder-plan-100k-comprehensive-guide",
            150000: "https://help.myfundedfutures.com/en/articles/17035331-builder-plan-150k-comprehensive-guide",
        }
        rule_conflicts.append({
            "rule": "daily_loss_limit",
            "status": "CONFLICTED",
            "claims": [
                {"value_usd": claimed_daily_loss, "behavior": "SOFT_PAUSE",
                 "source_url": builder_source_by_size[size]},
                {"value_usd": None, "behavior": "NONE",
                 "source_url": "https://help.myfundedfutures.com/en/articles/13745661-payout-policy-overview-best-and-fastest-prop-firm-payouts"},
            ],
            "resolution": "Exact dated account agreement or written MFFU clarification required; do not apply either claim.",
        })
        builder_default_variants = ("Default MLL", "Default / no add-on")
        if size == 50000:
            variant_required = True
            if variant == "Alternate MLL add-on: exact agreement required":
                mll = 1500
            elif variant not in builder_default_variants:
                return _blocked("BUILDER_50K_MLL_VARIANT_MUST_MATCH_CHECKOUT_AGREEMENT")
        elif variant not in (None, "", "Default MLL", "Default / no add-on"):
            return _blocked("BUILDER_MLL_VARIANT_UNSUPPORTED_FOR_SIZE")
        consistency = 50 if stage == "Sim Funded" else None
        min_days = 1
        scaling = "PUBLIC_MAXIMUM"
    elif program == "Rapid":
        rapid_has_dll = False
        variant_required = True
        if variant is not None and not isinstance(variant, str):
            return _blocked("RAPID_VARIANT_MUST_BE_STRING")
        if size == 25000:
            if variant not in {
                "Rapid 25K: default no DLL",
                "Rapid 25K: DLL add-on $500",
                "Default: no Daily Loss Limit",
                "Daily Loss Limit add-on: exact agreement required",
            }:
                return _blocked("RAPID_DLL_VARIANT_MUST_MATCH_CHECKOUT_AGREEMENT")
            rapid_has_dll = variant in {
                "Rapid 25K: DLL add-on $500",
                "Daily Loss Limit add-on: exact agreement required",
            }
        elif size == 50000:
            if purchase_cohort is not None and not isinstance(purchase_cohort, str):
                return _blocked("RAPID_50K_VARIANT_AND_PURCHASE_COHORT_CONFLICT")
            cohort_variant = _RAPID_50K_VARIANTS.get(variant)
            if cohort_variant is not None:
                selected_cohort, rapid_has_dll = cohort_variant
                if purchase_cohort is not None and purchase_cohort != selected_cohort:
                    return _blocked("RAPID_50K_VARIANT_AND_PURCHASE_COHORT_CONFLICT")
                purchase_cohort = selected_cohort
            elif variant in {
                "Default: no Daily Loss Limit",
                "Daily Loss Limit add-on: exact agreement required",
            }:
                if purchase_cohort not in {
                    None,
                    "NEW_PURCHASE_ON_OR_AFTER_2026-12-08",
                    "LEGACY_ACCOUNT_PRE_2026-12-08",
                }:
                    return _blocked("RAPID_50K_VARIANT_AND_PURCHASE_COHORT_CONFLICT")
                rapid_has_dll = variant == "Daily Loss Limit add-on: exact agreement required"
            else:
                return _blocked("RAPID_50K_VARIANT_AND_PURCHASE_COHORT_REQUIRED")
        elif size in {100000, 150000}:
            if variant != "Rapid 100K/150K: standard no-DLL plan":
                return _blocked("RAPID_HIGHER_SIZE_STANDARD_VARIANT_REQUIRED")
        else:
            return _blocked("RAPID_DLL_VARIANT_UNSUPPORTED_FOR_THIS_SIZE")

        if rapid_has_dll:
            daily_loss = {25000: 500, 50000: 1000}[size]
            # The current Rapid pages publish the limit value but not its
            # enforcement behavior. Show the value while keeping every
            # execution path blocked until the agreement or MFFU clarifies it.
            daily_loss_behavior = "UNSPECIFIED"
            daily_loss_rule_status = "UNRESOLVED_ENFORCEMENT_BEHAVIOR"
        if stage == "Evaluation" and size == 50000:
            if purchase_cohort == "NEW_PURCHASE_ON_OR_AFTER_2026-12-08":
                mini_cap, micro_cap = 4, 40
            elif purchase_cohort != "LEGACY_ACCOUNT_PRE_2026-12-08":
                return _blocked("RAPID_50K_PURCHASE_COHORT_REQUIRED_FOR_CONTRACT_CAP")
        consistency = 50 if stage == "Evaluation" else None
        min_days = 2 if stage == "Evaluation" else None
        if stage == "Sim Funded":
            loss_type = "INTRADAY_TRAILING"
            news_allowed = False
            scaling = "PUBLISHED_MAXIMUM; FUNDED_SCALING_SCHEDULE_REQUIRES_ACCOUNT_PROFILE"
            if size in {25000, 50000}:
                funded_account_cap = 5 if rapid_has_dll else 3
        else:
            scaling = "PUBLIC_MAXIMUM"
    elif program == "Rapid EOD":
        consistency = 30 if stage == "Evaluation" else None
        min_days = 4 if stage == "Evaluation" else None
        variant_required = True
        if variant not in {
            "Default: no Daily Loss Limit",
            "Daily Loss Limit add-on: exact agreement required",
        }:
            return _blocked("RAPID_EOD_DLL_VARIANT_MUST_MATCH_CHECKOUT_AGREEMENT")
        if variant == "Daily Loss Limit add-on: exact agreement required":
            daily_loss = {25000: 500, 50000: 1000}[size]
            daily_loss_behavior = "SOFT_PAUSE"
        loss_type = "EOD_TRAILING"
        if stage == "Sim Funded":
            news_allowed = False
        scaling = "PUBLIC_MAXIMUM"
    elif program == "Pro":
        if original_program == "Pro 50K One Day":
            target, consistency, min_days = 4000, None, 1
        elif stage == "Evaluation":
            consistency, min_days = 50, 2
        else:
            news_allowed = False
            # Current redesigned Pro funded schedule is stated as matching
            # the selected size in mini and micro contracts (e.g. 3/3, 6/6).
            micro_cap = mini_cap
        scaling = "PUBLIC_MAXIMUM"

    limits = {
        "program": original_program, "stage": stage, "size_usd": size, "variant": variant,
        "purchase_cohort": purchase_cohort,
        "profit_target_usd": target if stage == "Evaluation" else None,
        "drawdown_type": loss_type, "max_loss_usd": mll,
        "daily_loss_usd": daily_loss, "daily_loss_behavior": daily_loss_behavior,
        "daily_loss_rule_status": daily_loss_rule_status, "rule_conflicts": rule_conflicts,
        "max_minis": mini_cap, "max_micros": micro_cap,
        "max_combined_mini_equivalent": mini_cap, "micro_to_mini_weight": 0.1,
        "consistency_percent": consistency, "minimum_trading_days": min_days,
        "tier1_news_allowed": news_allowed, "all_news_flatten_minutes_before_after": 2,
        "listed_instruments": sorted(_LISTED_INSTRUMENTS),
        "publicly_tradeable_instruments": sorted(_LISTED_INSTRUMENTS - _RESTRICTED),
        "instrument_list_review_date": "2026-12-04",
        "restricted_instruments": sorted(_RESTRICTED),
        "micro_metal_roots": sorted(_METAL_MICROS),
        "micro_metal_total_cap": {25000: 3, 50000: 5, 100000: 10, 150000: 15}[size],
        "mbt_counts_as": "MINI", "scaling_schedule_status": scaling,
        "account_count_rules": "Portfolio-wide and plan/stage-dependent; not qualified by a single-account connection.",
        "conduct_rules": {
            "high_frequency_trading_allowed": False,
            "simulated_fill_exploitation_allowed": False,
            "same_price_order_manipulation_allowed": False,
            "hedging_allowed": False,
            "copy_trading_other_traders_allowed": False,
            "cross_account_collaboration_allowed": False,
            "shared_device_allowed": False,
        },
        "session_timezone": "America/New_York",
        "session_start": "18:00",
        "session_end": "16:10",
        "checkout_variant_must_match": variant_required,
        "source_review_date": "2026-12-11",
        "source_urls": list(_SOURCE_URLS),
    }
    if program == "Rapid" and stage == "Sim Funded" and size in {25000, 50000}:
        limits["public_plan_max_active_sim_funded_accounts"] = funded_account_cap
        limits["public_plan_account_cap_source_effective_date"] = "2026-12-08"
    blockers = [
        "ACCOUNT_AGREEMENT_AND_STAGE_NOT_VERIFIED",
        "FIRM_IDENTITY_NOT_VERIFIED",
        "ORDER_ROUTE_AND_FILL_RECONCILIATION_NOT_IMPLEMENTED",
        "NINJATRADER_ORDER_AND_FILL_RECONCILIATION_NOT_IMPLEMENTED",
        "PER_CONTRACT_MARGIN_AND_PRODUCT_ELIGIBILITY_NOT_VERIFIED",
        "ACCOUNT_LEVEL_AND_PORTFOLIO_WIDE_RULES_NOT_ENFORCED",
    ]
    if rule_conflicts:
        blockers.append("MFFU_BUILDER_DAILY_LOSS_RULE_CONFLICT")
    if daily_loss_rule_status == "UNRESOLVED_ENFORCEMENT_BEHAVIOR":
        blockers.append("MFFU_RAPID_DLL_ENFORCEMENT_BEHAVIOR_UNVERIFIED")
    return {
        "schema_version": "icarus.mffu-policy-preview/1",
        "status": "UNVERIFIED_DISPLAY_ONLY",
        "new_intents_blocked": True,
        "execution_authorized": False,
        "limits": limits,
        "blockers": blockers,
    }


def _mffu_session_open(timestamp: float) -> bool | None:
    """Check the published Sun 18:00–Fri 16:10 America/New_York window.

    Return None when the timestamp cannot be interpreted; this preflight does
    not model holiday-specific schedules.
    """
    try:
        if not _finite_number(timestamp):
            return None
        local = datetime.fromtimestamp(float(timestamp), ZoneInfo("America/New_York"))
    except (TypeError, ValueError, OverflowError, OSError, ZoneInfoNotFoundError):
        return None
    seconds = (
        local.hour * 3600 + local.minute * 60 + local.second
        + local.microsecond / 1_000_000
    )
    close = 16 * 3600 + 10 * 60
    reopen = 18 * 3600
    if local.weekday() == 5:  # Saturday
        return False
    if local.weekday() == 6:  # Sunday
        return seconds >= reopen
    if local.weekday() == 4:  # Friday
        return seconds < close
    return seconds < close or seconds >= reopen


def _finite_number(value):
    return type(value) in (int, float) and abs(value) < 1e15 and math.isfinite(value)


def _instrument_session_open(root, timestamp):
    """Additional published regular-hours preview; not holiday or account qualification.

    MFFU's source table lists HE/LE and ZC separately. Its other grain rows
    conflict with the corresponding exchange schedule: leave them unresolved.
    """
    if root in {"ZS", "ZM", "ZL", "ZW"}:
        return None
    if root not in {"HE", "LE", "ZC"}:
        return True
    try:
        if not _finite_number(timestamp):
            return None
        local = datetime.fromtimestamp(float(timestamp), ZoneInfo("America/Chicago"))
    except (TypeError, ValueError, OverflowError, OSError, ZoneInfoNotFoundError):
        return None
    minute = local.hour * 60 + local.minute
    weekday = local.weekday()
    if root in {"HE", "LE"}:
        return weekday < 5 and 510 <= minute < 785
    if weekday == 5:
        return False
    if weekday == 6:
        return minute >= 1140
    return minute < 465 or 510 <= minute < 800 or (weekday < 4 and minute >= 1140)


def _root(symbol: object) -> str | None:
    if not isinstance(symbol, str) or not symbol.strip():
        return None
    # NinjaTrader names normally use ROOT + expiry; accept only a leading
    # alphabetic futures root and do not let user-supplied suffixes alter it.
    match = re.match(r"^\s*([A-Za-z0-9]{1,4})(?:\s|$)", symbol)
    return match.group(1).upper() if match else None


def _side(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    word = value.strip().casefold()
    if word in {"long", "buy", "buytoopen", "buy to open"}:
        return "LONG"
    if word in {"short", "sell", "sellshort", "sell short"}:
        return "SHORT"
    return None


def _underlying(root: str) -> str:
    aliases = {"M2K": "RTY", "MGC": "GC", "SIL": "SI", "MCL": "CL", "MET": "ETH", "MBT": "BTC"}
    return aliases.get(root, root[1:] if root in _MICROS else root)


def _exposure_row(row: object, *, is_order: bool) -> tuple[str | None, int, str | None]:
    if not isinstance(row, dict):
        return None, 0, None
    root = _root(row.get("instrument") or row.get("symbol"))
    quantity = row.get("quantity")
    if type(quantity) is not int or quantity < 0:
        return root, 0, None
    state = row.get("state")
    if is_order and isinstance(state, str) and state.casefold() in {"filled", "cancelled", "canceled", "rejected"}:
        return root, 0, None
    side = _side(row.get("market_position") or row.get("side"))
    return root, quantity, side


def evaluate_mffu_intent(profile: dict | None, account: dict | None, intent: dict | None, *, now: float) -> dict:
    """Report public-rule blockers and projected exposure; never authorize an order."""
    preview = resolve_mffu_program(profile)
    blockers = list(preview["blockers"])
    limits = preview["limits"]
    blockers.extend([
        "FIRM_RULE_PROFILE_NOT_QUALIFIED_FOR_THIS_ACCOUNT",
        "NINJATRADER_ORDER_AND_FILL_RECONCILIATION_NOT_IMPLEMENTED",
        "PER_CONTRACT_MARGIN_NOT_VERIFIED",
        "MFFU_NEWS_WINDOW_AND_REQUIRED_FLATTEN_RULES_NOT_ENFORCED",
        "MFFU_ACCOUNT_SPECIFIC_INSTRUMENT_ELIGIBILITY_NOT_VERIFIED",
    ])
    if not isinstance(account, dict):
        blockers.append("FRESH_ACCOUNT_SNAPSHOT_REQUIRED")
        positions, orders = [], []
    else:
        try:
            if not _finite_number(now) or not _finite_number(account["received_at"]):
                raise ValueError("invalid account timestamp")
            age = float(now) - float(account["received_at"])
            if not math.isfinite(age) or age < 0 or age > 5:
                blockers.append("ACCOUNT_SNAPSHOT_STALE")
        except (KeyError, TypeError, ValueError, OverflowError):
            blockers.append("ACCOUNT_SNAPSHOT_INVALID")
        for field in ("daily_realized_pnl", "high_water_equity", "available_margin"):
            if field not in account or account[field] is None:
                blockers.append("ACCOUNT_RISK_FIELD_MISSING:" + field)
            elif not _finite_number(account[field]) or (field == "available_margin" and account[field] < 0):
                blockers.append("ACCOUNT_RISK_FIELD_INVALID:" + field)
        positions, orders = account.get("positions", []), account.get("open_orders", [])
        if not isinstance(positions, list) or not isinstance(orders, list):
            blockers.append("ACCOUNT_EXPOSURE_SNAPSHOT_INVALID")
            positions, orders = [], []

    if not isinstance(intent, dict):
        blockers.append("ORDER_INTENT_INVALID")
        root, quantity, side = None, 0, None
    else:
        root = _root(intent.get("symbol"))
        quantity = intent.get("quantity")
        side = _side(intent.get("side"))
        if root is None:
            blockers.append("SUPPORTED_FUTURES_INSTRUMENT_REQUIRED")
        if type(quantity) is not int or quantity <= 0:
            blockers.append("POSITIVE_INTEGER_QUANTITY_REQUIRED")
            quantity = 0
        if side is None:
            blockers.append("EXPLICIT_ORDER_SIDE_REQUIRED")

    session_open = _mffu_session_open(now)
    if session_open is None:
        blockers.append("MFFU_SESSION_TIME_UNVERIFIABLE")
    elif not session_open:
        blockers.append("MFFU_GENERAL_TRADING_WINDOW_CLOSED")

    if root in _LISTED_INSTRUMENTS:
        product_open = _instrument_session_open(root, now)
        if root in {"ZS", "ZM", "ZL", "ZW"}:
            blockers.append("MFFU_INSTRUMENT_SESSION_SOURCE_CONFLICT")
        elif product_open is None:
            blockers.append("MFFU_INSTRUMENT_SESSION_TIME_UNVERIFIABLE")
        elif not product_open:
            blockers.append("MFFU_INSTRUMENT_REGULAR_SESSION_CLOSED")

    projected = {"mini_equivalent": None, "micro_metal_contracts": None, "by_root": {}}
    if limits is not None and root is not None and quantity > 0:
        if root not in _LISTED_INSTRUMENTS:
            blockers.append("MFFU_INSTRUMENT_NOT_ON_CURRENT_FIRM_LIST")
        elif root in limits["restricted_instruments"]:
            blockers.append("MFFU_TEMPORARY_INSTRUMENT_RESTRICTION")
        rows = []
        malformed = False
        direction_unknown = False
        for is_order, collection in ((False, positions), (True, orders)):
            for item in collection:
                if not isinstance(item, dict):
                    malformed = True
                    continue
                state = item.get("state")
                if is_order and isinstance(state, str) and state.casefold() in {"filled", "cancelled", "canceled", "rejected"}:
                    continue
                row_root, row_qty, row_side = _exposure_row(item, is_order=is_order)
                if row_root is None or row_qty <= 0:
                    malformed = True
                    continue
                if row_root not in _LISTED_INSTRUMENTS:
                    blockers.append("MFFU_ACCOUNT_EXPOSURE_HAS_UNLISTED_INSTRUMENT")
                elif row_root in _RESTRICTED:
                    blockers.append("MFFU_ACCOUNT_EXPOSURE_HAS_RESTRICTED_INSTRUMENT")
                if row_side is None:
                    direction_unknown = True
                rows.append((row_root, row_qty, row_side))
        if direction_unknown:
            blockers.append("EXISTING_ACCOUNT_DIRECTION_UNVERIFIED")
        if malformed:
            blockers.append("EXISTING_ACCOUNT_EXPOSURE_REQUIRES_RECONCILIATION")
        totals = {}
        metal_micro_total = 0
        for old_root, old_qty, old_side in rows:
            totals[old_root] = totals.get(old_root, 0) + old_qty
            if old_root in _METAL_MICROS:
                metal_micro_total += old_qty
            if side and old_side and old_side != side:
                underlying = _underlying(old_root)
                incoming = _underlying(root)
                if underlying == incoming:
                    blockers.append("MFFU_HEDGING_PROHIBITED")
        if root in _METAL_MICROS:
            metal_micro_total += quantity
        totals[root] = totals.get(root, 0) + quantity
        equivalent = 0.0
        for contract_root, count in totals.items():
            if contract_root in _MICROS:
                equivalent += count / 10.0
            else:
                equivalent += count
        projected = {
            "mini_equivalent": round(equivalent, 4),
            "micro_metal_contracts": metal_micro_total,
            "by_root": dict(sorted(totals.items())),
        }
        max_for_root = limits["max_micros"] if root in _MICROS else limits["max_minis"]
        if totals[root] > max_for_root:
            blockers.append("MFFU_SINGLE_INSTRUMENT_CONTRACT_CAP")
        if equivalent > limits["max_combined_mini_equivalent"]:
            blockers.append("MFFU_CROSS_INSTRUMENT_EXPOSURE_CAP")
        if metal_micro_total > limits["micro_metal_total_cap"]:
            blockers.append("MFFU_MICRO_METAL_TOTAL_CAP")

    return {
        "new_intent_allowed": False,
        "execution_authorized": False,
        "blockers": list(dict.fromkeys(blockers)),
        "public_limits_preview": deepcopy(limits),
        "projected_exposure": projected,
    }
