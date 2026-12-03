from icarus_engine.mffu_policy import evaluate_mffu_intent, resolve_mffu_program


def profile(program="Builder", stage="Evaluation", size=50000, variant="Default MLL"):
    return {"program": program, "stage": stage, "size_usd": size, "variant": variant}


def test_builder_50k_alternate_mll_preview_keeps_soft_dll_and_contract_caps():
    result = resolve_mffu_program(profile(variant="Alternate MLL add-on: exact agreement required"))
    assert result["status"] == "UNVERIFIED_DISPLAY_ONLY"
    assert result["new_intents_blocked"] is True
    assert result["execution_authorized"] is False
    assert result["limits"]["max_loss_usd"] == 1500
    assert result["limits"]["daily_loss_usd"] == 1000
    assert result["limits"]["max_minis"] == 4


def test_rapid_eod_requires_exact_dll_variant():
    result = resolve_mffu_program(profile("Rapid EOD", "Evaluation", 25000, None))
    assert result["limits"] is None
    assert "RAPID_EOD_DLL_VARIANT_MUST_MATCH_CHECKOUT_AGREEMENT" in result["blockers"]


def test_pro_sim_funded_uses_published_micro_cap_and_blocks_news():
    result = resolve_mffu_program(profile("Pro", "Sim Funded", 100000, "Default / no add-on"))
    assert result["limits"]["max_minis"] == 6
    assert result["limits"]["max_micros"] == 6
    assert result["limits"]["tier1_news_allowed"] is False
    assert result["execution_authorized"] is False


def test_signature_is_not_routed_through_ninjatrader():
    result = resolve_mffu_program(profile("Signature 10K", "Evaluation", 10000, None))
    assert result["limits"] is None
    assert "SIGNATURE_REQUIRES_HYPERPROP_NOT_NINJATRADER" in result["blockers"]


def test_preflight_blocks_currently_restricted_products_and_micro_metals():
    account = {"received_at": 1000, "daily_realized_pnl": 0, "high_water_equity": 50000, "available_margin": 50000}
    restricted = evaluate_mffu_intent(profile(), account, {"symbol": "SI 03-27", "quantity": 1}, now=1001)
    metal = evaluate_mffu_intent(profile(size=50000), account, {"symbol": "MGC 02-27", "quantity": 6}, now=1001)
    assert "MFFU_TEMPORARY_INSTRUMENT_RESTRICTION" in restricted["blockers"]
    assert "MFFU_MICRO_METAL_CONTRACT_CAP" in metal["blockers"]
    assert restricted["execution_authorized"] is False
    assert metal["execution_authorized"] is False


def test_preflight_never_authorizes_an_order_even_with_fresh_account_data():
    result = evaluate_mffu_intent(
        profile(),
        {"received_at": 1000, "daily_realized_pnl": 0, "high_water_equity": 50000, "available_margin": 50000},
        {"symbol": "MNQ 03-27", "quantity": 1},
        now=1001,
    )
    assert result["new_intent_allowed"] is False
    assert result["execution_authorized"] is False
    assert "FIRM_RULE_PROFILE_NOT_QUALIFIED_FOR_THIS_ACCOUNT" in result["blockers"]
    assert "NINJATRADER_ORDER_AND_FILL_RECONCILIATION_NOT_IMPLEMENTED" in result["blockers"]
