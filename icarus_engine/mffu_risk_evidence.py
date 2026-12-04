"""Pure synthetic risk-evidence contract, never a broker approval.

Caller-supplied booleans are test inputs, not authority or provider receipts.
No account agreement, margin schedule, news source or session is inferred.
"""
import math

_FLAGS = ("agreement_verified","session_verified","margin_verified",
          "eligibility_verified","calendar_verified","reconciliation_verified")
_NUMS = ("available_margin","required_margin","equity","loss_floor",
         "daily_pnl","daily_loss_limit","session_end")

def _finite(x):
    return type(x) in (int,float) and abs(x) < 1e15 and math.isfinite(x)

def assess_evidence(evidence, *, account, now):
    blockers=[]
    e=evidence if isinstance(evidence,dict) else {}
    if not isinstance(account,str) or not account or e.get("account") != account:
        blockers.append("ACCOUNT_MISMATCH")
    stamp=e.get("observed_at")
    if not _finite(now) or not _finite(stamp) or not 0 <= now-stamp <= 5:
        blockers.append("STALE_EVIDENCE")
    for flag in _FLAGS:
        if e.get(flag) is not True:
            blockers.append("UNVERIFIED:"+flag)
    valid={}
    for key in _NUMS:
        value=e.get(key)
        if not _finite(value) or (key in ("required_margin","daily_loss_limit") and value<=0):
            blockers.append("INVALID:"+key)
        else:
            valid[key]=value
    if "available_margin" in valid and "required_margin" in valid and valid["available_margin"] < valid["required_margin"]:
        blockers.append("INSUFFICIENT_MARGIN")
    if "equity" in valid and "loss_floor" in valid and valid["equity"] <= valid["loss_floor"]:
        blockers.append("LOSS_FLOOR_REACHED")
    if "daily_pnl" in valid and "daily_loss_limit" in valid and valid["daily_pnl"] <= -valid["daily_loss_limit"]:
        blockers.append("DAILY_LOSS_LIMIT_REACHED")
    if "session_end" in valid and _finite(now) and now >= valid["session_end"]:
        blockers.append("SESSION_CLOSED")
    windows=e.get("news_windows")
    if not isinstance(windows,list) or len(windows)>4096 or any(
            not isinstance(w,(list,tuple)) or len(w)!=2 or not all(_finite(x) for x in w)
            or w[0]>=w[1] for w in windows):
        blockers.append("INVALID_NEWS_WINDOWS")
    elif _finite(now) and any(start<=now<=end for start,end in windows):
        blockers.append("NEWS_WINDOW_ACTIVE")
    return {"evidence_blockers": blockers, "synthetic_only":True,
            "account_qualified":False,"new_intents_blocked":True,
            "execution_authorized":False}
