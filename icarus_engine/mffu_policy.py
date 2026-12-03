"""Source-derived MFFU plan limits for display and fail-closed preflight.

These public parameters are not account qualification. Exact dated agreements,
account telemetry, execution routing and firm confirmation remain mandatory.
"""
from __future__ import annotations

from copy import deepcopy

_SIZES = {
    "Pro": {50000: (2000, 3, 30), 100000: (3000, 6, 60), 150000: (4500, 9, 90)},
    "Rapid": {25000: (1000, 3, 30), 50000: (2000, 5, 50), 100000: (3000, 8, 80), 150000: (4500, 10, 100)},
    "Rapid EOD": {25000: (1000, 2, 20), 50000: (2000, 3, 30)},
    "Builder": {25000: (1000, 2, 20), 50000: (2000, 4, 40), 100000: (3000, 6, 60), 150000: (4500, 9, 90)},
}


def resolve_mffu_program(profile: dict | None) -> dict:
    """Resolve public limits for an exact catalog selection; never qualifies it."""
    blocked = {
        "schema_version": "icarus.mffu-policy-preview/1",
        "status": "UNVERIFIED_DISPLAY_ONLY",
        "new_intents_blocked": True,
        "execution_authorized": False,
        "limits": None,
        "blockers": ["ACCOUNT_AGREEMENT_AND_STAGE_NOT_VERIFIED", "ORDER_ROUTE_NOT_IMPLEMENTED", "ACCOUNT_MARGIN_NOT_VERIFIED"],
    }
    if not isinstance(profile, dict):
        blocked["blockers"].insert(0, "EXACT_MFFU_PROGRAM_SELECTION_REQUIRED")
        return blocked
    program, stage, size = profile.get("program"), profile.get("stage"), profile.get("size_usd")
    variant = profile.get("variant")
    if program in {"Signature 5K", "Signature 10K", "Signature 20K"}:
        blocked["blockers"].insert(0, "SIGNATURE_REQUIRES_HYPERPROP_NOT_NINJATRADER")
        return blocked
    if stage == "Live":
        blocked["blockers"].insert(0, "LIVE_ACCOUNT_IS_INVITE_ONLY_AND_REQUIRES_ITS_OWN_AGREEMENT")
        return blocked
    if stage not in {"Evaluation", "Sim Funded"}:
        blocked["blockers"].insert(0, "UNSUPPORTED_OR_LEGACY_STAGE_REQUIRES_DATED_AGREEMENT")
        return blocked
    if program == "Pro 50K One Day":
        program, size = "Pro", 50000
        if stage != "Evaluation":
            program = "Pro"
    sizes = _SIZES.get(program)
    if not sizes or type(size) is not int or size not in sizes:
        blocked["blockers"].insert(0, "PROGRAM_SIZE_COMBINATION_NOT_IN_CURRENT_PUBLIC_RULES")
        return blocked
    mll, mini_cap, micro_cap = sizes[size]
    daily_loss = None
    loss_type = "EOD_TRAILING"
    consistency = None
    t1_allowed = True
    dll_variant_required = False
    if program == "Pro":
        consistency = 50 if stage == "Evaluation" and profile.get("program") != "Pro 50K One Day" else None
        t1_allowed = stage == "Evaluation"
        if stage == "Sim Funded":
            # Current Pro Sim Funded scaling differs from evaluation scaling.
            micro_cap = mini_cap
    elif program == "Rapid":
        consistency = 50 if stage == "Evaluation" else None
        if stage == "Sim Funded":
            loss_type = "INTRADAY_TRAILING"
            t1_allowed = False
    elif program == "Rapid EOD":
        consistency = 30 if stage == "Evaluation" else None
        dll_variant_required = True
        if variant and "Daily Loss Limit add-on" in variant:
            daily_loss = 500 if size == 25000 else 1000
            daily_loss_behavior = "SOFT_PAUSE"
        elif variant and ("Default" in variant or "no Daily Loss Limit" in variant):
            daily_loss_behavior = "NONE"
        else:
            blocked["blockers"].insert(0, "RAPID_EOD_DLL_VARIANT_MUST_MATCH_CHECKOUT_AGREEMENT")
            return blocked
        if stage == "Sim Funded":
            t1_allowed = False
    elif program == "Builder":
        daily_loss = {25000: 600, 50000: 1000, 100000: 1750, 150000: 2500}[size]
        daily_loss_behavior = "SOFT_PAUSE"
        if size == 50000:
            if variant == "Alternate MLL add-on: exact agreement required":
                mll = 1500
            elif variant not in {"Default MLL", "Default / no add-on"}:
                blocked["blockers"].insert(0, "BUILDER_50K_MLL_VARIANT_MUST_MATCH_CHECKOUT_AGREEMENT")
                return blocked
        consistency = 50 if stage == "Sim Funded" else None
    elif program == "Pro":
        daily_loss_behavior = "NONE"
    if program != "Rapid EOD" and program != "Builder":
        daily_loss_behavior = "NONE"
    limits = {
        "program": profile.get("program"), "stage": stage, "size_usd": size,
        "variant": variant, "drawdown_type": loss_type, "max_loss_usd": mll,
        "daily_loss_usd": daily_loss, "daily_loss_behavior": daily_loss_behavior,
        "max_minis": mini_cap, "max_micros": micro_cap,
        "micro_to_mini_weight": 0.1, "consistency_percent": consistency,
        "tier1_news_allowed": t1_allowed,
        "temporarily_restricted_instruments": ["SI", "HG", "PL", "NG", "QG"],
        "mbt_counts_as": "MINI",
        "micro_metal_size_cap": {25000: 3, 50000: 5, 100000: 10, 150000: 15}.get(size),
        "source_urls": [
            "https://help.myfundedfutures.com/en/articles/17573707-comprehensive-look-into-redesigned-pro-plan",
            "https://help.myfundedfutures.com/en/articles/11802636-traders-evaluation-simplified",
            "https://help.myfundedfutures.com/en/articles/18337038-rapid-eod-with-dll-a-detailed-look",
            "https://help.myfundedfutures.com/en/articles/9735811-futures-instrument-list",
            "https://help.myfundedfutures.com/en/articles/8230009-news-trading-policy",
        ],
    }
    # The figure is a public display preview only. No account readback makes it
    # a verified balance, trade permission, contract margin or executable cap.
    return {**blocked, "limits": limits}


def evaluate_mffu_intent(profile: dict | None, account: dict | None, intent: dict | None, *, now: float) -> dict:
    """Preflight order request. It intentionally cannot authorize execution yet."""
    preview = resolve_mffu_program(profile)
    blockers = list(preview["blockers"])
    blockers.append("FIRM_RULE_PROFILE_NOT_QUALIFIED_FOR_THIS_ACCOUNT")
    blockers.append("NINJATRADER_ORDER_AND_FILL_RECONCILIATION_NOT_IMPLEMENTED")
    if not isinstance(account, dict):
        blockers.append("FRESH_ACCOUNT_SNAPSHOT_REQUIRED")
    else:
        try:
            age = float(now) - float(account["received_at"])
            if age < 0 or age > 5:
                blockers.append("ACCOUNT_SNAPSHOT_STALE")
        except (KeyError, TypeError, ValueError, OverflowError):
            blockers.append("ACCOUNT_SNAPSHOT_INVALID")
        for field in ("daily_realized_pnl", "high_water_equity", "available_margin"):
            if field not in account or account[field] is None:
                blockers.append("ACCOUNT_RISK_FIELD_MISSING:" + field)
    if not isinstance(intent, dict):
        blockers.append("ORDER_INTENT_INVALID")
    elif preview["limits"]:
        symbol, quantity = intent.get("symbol"), intent.get("quantity")
        root = symbol.upper().split(" ", 1)[0] if isinstance(symbol, str) and symbol.strip() else None
        if root is None:
            blockers.append("INSTRUMENT_REQUIRED")
        elif root in preview["limits"]["temporarily_restricted_instruments"]:
            blockers.append("MFFU_TEMPORARY_INSTRUMENT_RESTRICTION")
        if type(quantity) is not int or quantity <= 0:
            blockers.append("POSITIVE_INTEGER_QUANTITY_REQUIRED")
        elif root and root.startswith("M") and root != "MBT":
            if root in {"MGC", "SIL"} and preview["limits"]["micro_metal_size_cap"] is not None and quantity > preview["limits"]["micro_metal_size_cap"]:
                blockers.append("MFFU_MICRO_METAL_CONTRACT_CAP")
            elif quantity > preview["limits"]["max_micros"]:
                blockers.append("MFFU_MICRO_CONTRACT_CAP")
        elif type(quantity) is int and quantity > preview["limits"]["max_minis"]:
            blockers.append("MFFU_MINI_CONTRACT_CAP")
    return {
        "new_intent_allowed": False,
        "execution_authorized": False,
        "blockers": list(dict.fromkeys(blockers)),
        "public_limits_preview": deepcopy(preview["limits"]),
    }
