"""Finite-population uncertainty, counterfactual regret, and causal calibration.

Research-only exact arithmetic. No market inputs, workers, or execution authority.
A pinned retrospective population is not proof of prospective registration.
"""
from __future__ import annotations

import hashlib
import json
import re
from fractions import Fraction
from pathlib import Path

FLAGS = {"execution_authorized": False, "production_decision_authorized": False}
MAX_ROWS = 128
MAX_BYTES = 65536
RELEASE_SHA256 = "10cc3080ff047be3cf6fa6cbc1423bbc8623b8877fd91c3827dc082586bd8316"


def canonical(value):
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf8")
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ValueError("noncanonical population") from exc


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("invalid identifier")
    return value


def _clock(value):
    if type(value) is not int or not 0 <= value <= 10**12:
        raise ValueError("invalid logical clock")
    return value


def _number(value):
    if type(value) is int:
        if abs(value) > 10**12:
            raise ValueError("numeric bound exceeded")
    elif type(value) is not str or len(value) > 40 or not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+|/[1-9][0-9]*)?", value):
        raise ValueError("bounded integer or rational text required")
    n = Fraction(value)
    if abs(n) > 10**12 or n.denominator > 10**9:
        raise ValueError("rational bound exceeded")
    return n


def _population(rows, pin, width):
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError("invalid population size")
    seen = set()
    for row in rows:
        if not isinstance(row, list) or len(row) != width:
            raise ValueError("invalid row shape")
        key = _id(row[0])
        if key in seen:
            raise ValueError("duplicate population member")
        seen.add(key)
    data = canonical(rows)
    if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != pin:
        raise ValueError("population identity or size mismatch")


def paired_bounds(rows, pin):
    """Sharp bounds for mean candidate-minus-rival correctness on a fixed set.

    Each missing binary outcome may be 0 or 1. No independence assumption,
    sampling inference, or trading significance follows from these bounds.
    """
    _population(rows, pin, 3)
    lo = hi = paired = 0
    for _, candidate, rival in rows:
        for x in (candidate, rival):
            if x is not None and (type(x) is not int or x not in (0, 1)):
                raise ValueError("binary outcome or explicit missing required")
        lo += (0 if candidate is None else candidate) - (1 if rival is None else rival)
        hi += (1 if candidate is None else candidate) - (0 if rival is None else rival)
        paired += int(candidate is not None and rival is not None)
    n = len(rows)
    status = "POSITIVE_WITHIN_POPULATION" if lo > 0 else "NEGATIVE_WITHIN_POPULATION" if hi < 0 else "TIED_WITHIN_POPULATION" if lo == hi == 0 else "AMBIGUOUS"
    return {"status": status, "lower": str(Fraction(lo, n)), "upper": str(Fraction(hi, n)),
            "population": n, "paired": paired, "incomplete": n-paired,
            "population_sha256": pin, "statistical_independence_proven": False, **FLAGS}


def minimax_regret(actions, rows, pin):
    """Finite declared scenario set; maximize utility, minimize worst regret.

    Unknown utilities and ties cause abstention. No claim that the declared
    worlds are exhaustive or that a selected action has production authority.
    """
    if not isinstance(actions, list) or not 2 <= len(actions) <= 12:
        raise ValueError("invalid action set")
    keys = [_id(a) for a in actions]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate action")
    _population(rows, pin, 2)
    worst = dict.fromkeys(keys, Fraction(0))
    unknown = []
    for name, utilities in rows:
        if not isinstance(utilities, dict) or set(utilities) != set(keys):
            raise ValueError("explicit utilities for every declared action required")
        vals = {k: None if v is None else _number(v) for k, v in utilities.items()}
        if any(v is None for v in vals.values()):
            unknown.append(name)
            continue
        best = max(vals.values())
        for k, val in vals.items():
            worst[k] = max(worst[k], best-val)
    winners = [k for k in keys if worst[k] == min(worst.values())]
    status = "UNKNOWN_WORLD" if unknown else "TIED" if len(winners) != 1 else "UNIQUE_WITHIN_DECLARED_WORLDS"
    return {"status": status, "selected": winners[0] if not unknown and len(winners)==1 else None,
            "maximum_regrets": {k: None if unknown else str(v) for k,v in sorted(worst.items())},
            "unknown_worlds": sorted(unknown), "worlds": len(rows), "population_sha256": pin,
            "scenario_exhaustiveness_proven": False, **FLAGS}


def prequential(rows, pin, *, cutoff, alpha):
    """Expanding-window absolute-residual conformal diagnostic.

    At each issue only outcomes strictly available BEFORE that issue enter
    calibration. Finite-sample rank ceil((n+1)*(1-alpha)); no finite radius
    if rank exceeds n. Score issued intervals only on labels available by cutoff.
    Serial dependence/drift are not exchangeability; coverage is not guaranteed.
    """
    _population(rows, pin, 5)
    cut, a = _clock(cutoff), _number(alpha)
    if not 0 < a < 1:
        raise ValueError("alpha must be between zero and one")
    normalized = []
    for name, issue, pred, received, actual in rows:
        issue, pred = _clock(issue), _number(pred)
        if (received is None) != (actual is None):
            raise ValueError("outcome and availability must be paired")
        if received is not None:
            received, actual = _clock(received), _number(actual)
            if received <= issue:
                raise ValueError("outcome availability must follow forecast issue")
        normalized.append((name, issue, pred, received, actual))
    normalized.sort(key=lambda x:(x[1],x[0]))
    output = []
    for name, issue, pred, received, actual in normalized:
        if issue > cut:
            continue
        calibration = sorted(abs(y-p) for _,t,p,r,y in normalized if t < issue and r is not None and r < issue)
        n = len(calibration)
        rank = (n+1)*(1-a)
        k = -(-rank.numerator//rank.denominator)
        radius = calibration[k-1] if 1 <= k <= n else None
        outcome = "PENDING" if received is None or received > cut else "NO_INTERVAL" if radius is None else "COVERED" if abs(actual-pred) <= radius else "MISSED"
        output.append({"id":name,"issue":issue,"calibration_count":n,"rank":k,
                       "radius":None if radius is None else str(radius),"outcome_status":outcome})
    covered=sum(x["outcome_status"]=="COVERED" for x in output)
    misses=sum(x["outcome_status"]=="MISSED" for x in output)
    issued=len(output)
    pending_with_interval=sum(x["outcome_status"]=="PENDING" and x["radius"] is not None for x in output)
    bounds={"lower":str(Fraction(covered,issued)), "upper":str(Fraction(covered+pending_with_interval,issued))} if issued else None
    return {"forecasts":output,"scored":covered+misses,"covered":covered,"misses":misses,
            "issued":issued,"abstained_issuance":sum(x["radius"] is None for x in output),
            "issued_coverage_bounds":bounds,
            "pending":sum(x["outcome_status"]=="PENDING" for x in output),
            "no_interval":sum(x["outcome_status"]=="NO_INTERVAL" for x in output),
            "coverage":str(Fraction(covered,covered+misses)) if covered+misses else None,
            "alpha":str(a),"cutoff":cut,"population_sha256":pin,"coverage_guaranteed":False,**FLAGS}


def affine_signature(reference, observed):
    """Exact positive-affine equivalence of two jointly transformed sequences."""
    if (not isinstance(reference,(list,tuple)) or not isinstance(observed,(list,tuple))
            or not 1<=len(reference)<=256 or not 1<=len(observed)<=256):
        raise ValueError("invalid sequence size")
    values=[_number(x) for x in [*reference,*observed]]
    offsets=[v-values[0] for v in values]
    scale=max(abs(v) for v in offsets)
    normalized=[str(v/scale) if scale else "0" for v in offsets]
    return digest({"reference_length":len(reference),"observed_length":len(observed),
                   "normalized":normalized})


def transfer_family_audit(cases, receipt):
    """Reconcile the actual original fixture receipt and collapse affine copies.

    Deliberately limited to the exact original frozen synthetic experiment.
    A family is a structural equivalence class, not proof of independent data.
    """
    from .blackbox import demo_cases, verify_demo, identity
    if cases != demo_cases() or not verify_demo(receipt):
        raise ValueError("original fixture replay mismatch")
    if identity(cases)!=receipt["population_sha256"]:
        raise ValueError("population mismatch")
    outcomes={}
    for domain in receipt["domains"]:
        for candidate,rival in zip(domain["candidate"]["results"],domain["rival"]["results"]):
            if candidate["case_id"]!=rival["case_id"]:
                raise ValueError("pair mismatch")
            outcomes[candidate["case_id"]]=(candidate["outcome"],rival["outcome"])
    groups={}
    for case in cases:
        sig=affine_signature(case["reference"],case["observed"])
        g=groups.setdefault(sig,{"family":sig,"members":[],"truths":set(),"outcomes":set()})
        g["members"].append(case["id"]);g["truths"].add(case["truth"])
        g["outcomes"].add(outcomes[case["id"]])
    rows=[]; operational=[]; latent=[]; conflict=False
    for sig,g in sorted(groups.items()):
        disagree=len(g["truths"])!=1 or len(g["outcomes"])!=1
        conflict=conflict or disagree
        rows.append({"family":sig,"members":sorted(g["members"]),
                     "status":"CONFLICT" if disagree else "CONSISTENT"})
        if not disagree:
            a,b=next(iter(g["outcomes"]))
            latent.append([sig,None if a=="abstained" else int(a=="correct"),
                           None if b=="abstained" else int(b=="correct")])
            operational.append([sig,int(a=="correct"),int(b=="correct")])
    return {"parent_receipt_id":receipt["receipt_id"],"nominal_cases":len(cases),
            "families":len(groups),"groups":rows,
            "operational":None if conflict else paired_bounds(operational,digest(operational)),
            "latent":None if conflict else paired_bounds(latent,digest(latent)),
            "adoption_status":"RESEARCH_ONLY","independence_proven":False,
            "reason":"SYNTHETIC_AND_AFFINE_RELATED_NOT_INDEPENDENT_VALIDATION",**FLAGS}


def horizon_demo():
    paired_cases = [["a",1,0],["b",1,1],["c",None,1],["d",0,None]]
    worlds = [["w1",{"a":8,"b":6}],["w2",{"a":0,"b":5}]]
    unknown = [["w1",{"a":2,"b":0}],["w2",{"a":None,"b":2}]]
    forecasts = [["a",1,0,2,1],["b",3,0,4,2],["c",5,0,8,9],["d",6,0,7,3],["e",9,0,10,20]]
    from .blackbox import demo_cases, demo_receipt
    transfer=transfer_family_audit(demo_cases(),demo_receipt())
    result = {"schema":"icarus-blackbox-horizon-v1","evidence_grade":"SYNTHETIC_FIXTURE",
              "research_active":False,**FLAGS,
              "paired":paired_bounds(paired_cases,digest(paired_cases)),
              "source_transfer":transfer,
              "regret":minimax_regret(["a","b"],worlds,digest(worlds)),
              "unknown_regret":minimax_regret(["a","b"],unknown,digest(unknown)),
              "calibration":prequential(forecasts,digest(forecasts),cutoff=9,alpha="1/2"),
              "applications":[{"method":"paired_bounds","subsystems":["Blackbox","APEX","Adaptive Brain"]},
                              {"method":"minimax_regret","subsystems":["DREAMSTATE","PARALLAX","RIOS"]},
                              {"method":"prequential","subsystems":["Data Federation","Blackbox","Adaptive Brain"]}],
              "application_status":"CANDIDATE_CALLABLES_NOT_NATIVE_CONSUMERS"}
    return {**result,"receipt_id":digest(result)}


def horizon_snapshot(path=None):
    """Only load an immutable released result; never execute a study in HTTP."""
    source=Path(path) if path is not None else Path(__file__).with_name("blackbox-horizon-release.json")
    denied={"status":"UNAVAILABLE","receipt":None,**FLAGS}
    try:
        if source.is_symlink() or not source.is_file() or source.stat().st_size>MAX_BYTES:
            return denied
        with source.open("rb") as handle:
            raw=handle.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES or hashlib.sha256(raw.replace(b"\r\n",b"\n")).hexdigest()!=RELEASE_SHA256:
            return denied
        data=json.loads(raw)
        if (data["receipt_id"]!=digest({k:v for k,v in data.items() if k!="receipt_id"})
                or data["schema"]!="icarus-blackbox-horizon-v1" or data["evidence_grade"]!="SYNTHETIC_FIXTURE"
                or data["research_active"] is not False or any(data[k] is not False for k in FLAGS)):
            return denied
        return {"status":"AVAILABLE","receipt":data,**FLAGS}
    except (OSError,ValueError,TypeError,KeyError,UnicodeError):
        return denied
