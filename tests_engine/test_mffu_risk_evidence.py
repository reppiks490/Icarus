from icarus_engine.mffu_risk_evidence import assess_evidence

def fixture():
    return {"account":"Sim101","observed_at":1000,"agreement_verified":True,"session_verified":True,
            "margin_verified":True,"eligibility_verified":True,"calendar_verified":True,
            "reconciliation_verified":True,"available_margin":1200,"required_margin":1000,
            "equity":50500,"loss_floor":49000,"daily_pnl":-200,"daily_loss_limit":500,
            "news_windows":[[1200,1260]],"session_start":900,"session_end":2000,
            "daily_loss_mode":"LIMIT","calendar_coverage_start":800,"calendar_coverage_end":2100,
            "margin_currency":"USD","account_currency":"USD"}

def test_complete_synthetic_evidence_never_authorizes():
    r=assess_evidence(fixture(),account="Sim101",now=1001)
    assert r["evidence_blockers"]==[]
    assert r["execution_authorized"] is False

def test_missing_stale_wrong_account_invalid_margin_and_loss():
    d=fixture();d.update(observed_at=990,account="Other",required_margin=1300,equity=49000,daily_pnl=-500)
    r=assess_evidence(d,account="Sim101",now=1001)
    assert set(["STALE_EVIDENCE","ACCOUNT_MISMATCH","INSUFFICIENT_MARGIN","LOSS_FLOOR_REACHED","DAILY_LOSS_LIMIT_REACHED"]) <= set(r["evidence_blockers"])
    d=fixture();d.pop("calendar_verified")
    assert "UNVERIFIED:calendar_verified" in assess_evidence(d,account="Sim101",now=1001)["evidence_blockers"]

def test_news_and_session_boundaries_and_invalid_values():
    d=fixture();d["observed_at"]=1200
    assert "NEWS_WINDOW_ACTIVE" in assess_evidence(d,account="Sim101",now=1200)["evidence_blockers"]
    d=fixture();d["observed_at"]=2000
    assert "SESSION_CLOSED" in assess_evidence(d,account="Sim101",now=2000)["evidence_blockers"]
    d=fixture();d["required_margin"]=float("nan");d["news_windows"]=[[1260,1200]]
    r=assess_evidence(d,account="Sim101",now=1001)
    assert "INVALID:required_margin" in r["evidence_blockers"]
    assert "INVALID_NEWS_WINDOWS" in r["evidence_blockers"]
    assert not r["execution_authorized"]


def test_explicit_no_daily_loss_limit_is_distinct_from_missing_or_conflicting_rule():
    d=fixture();d.update(daily_loss_mode="NONE",daily_loss_limit=None)
    assert assess_evidence(d,account="Sim101",now=1001)["evidence_blockers"]==[]
    d.pop("daily_loss_limit")
    assert "INVALID:daily_loss_limit" in assess_evidence(d,account="Sim101",now=1001)["evidence_blockers"]
    d=fixture();d["daily_loss_mode"]="CONFLICTED"
    assert "DAILY_LOSS_RULE_UNQUALIFIED" in assess_evidence(d,account="Sim101",now=1001)["evidence_blockers"]

def test_calendar_empty_list_is_not_proof_of_complete_coverage():
    d=fixture();d["news_windows"]=[];d["calendar_coverage_end"]=1002
    assert "NEWS_CALENDAR_COVERAGE_INCOMPLETE" in assess_evidence(d,account="Sim101",now=1001)["evidence_blockers"]
    d["calendar_coverage_end"]=2100
    assert assess_evidence(d,account="Sim101",now=1001)["evidence_blockers"]==[]
    d.pop("calendar_coverage_start")
    assert "NEWS_CALENDAR_COVERAGE_INCOMPLETE" in assess_evidence(d,account="Sim101",now=1001)["evidence_blockers"]

def test_session_start_and_margin_currency_require_exact_evidence():
    d=fixture();d.update(session_start=1002,margin_currency="EUR")
    r=assess_evidence(d,account="Sim101",now=1001)
    assert "SESSION_CLOSED" in r["evidence_blockers"]
    assert "MARGIN_CURRENCY_UNQUALIFIED" in r["evidence_blockers"]
    assert r["execution_authorized"] is False
