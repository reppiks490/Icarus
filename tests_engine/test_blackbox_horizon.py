"""Horizon mathematical controls. No real market evidence."""
from fractions import Fraction
import pytest
from icarus_engine import blackbox_horizon as h

def test_partial_identification_keeps_missing_in_denominator():
    rows=[["a",1,0],["b",1,1],["c",None,1],["d",0,None]]
    r=h.paired_bounds(rows,h.digest(rows))
    assert (r["lower"],r["upper"],r["population"],r["paired"])==("-1/4","1/4",4,2)
    assert r["status"]=="AMBIGUOUS"
    assert r["statistical_independence_proven"] is False

def test_partial_identification_all_missing_and_strict_positive():
    for rows,expected in [([["a",None,None]],("-1","1","AMBIGUOUS")),
                          ([["a",1,0],["b",1,0],["c",None,1]],("1/3","2/3","POSITIVE_WITHIN_POPULATION"))]:
        r=h.paired_bounds(rows,h.digest(rows))
        assert (r["lower"],r["upper"],r["status"])==expected

def test_paired_rejects_tampering_duplicates_and_boolean_scores():
    for rows in [[["a",True,0]],[["a",1,0],["a",0,1]],[["a",2,0]]]:
        with pytest.raises(ValueError):h.paired_bounds(rows,h.digest(rows))
    with pytest.raises(ValueError):h.paired_bounds([["a",1,0]],"0"*64)

def test_regret_uses_all_worlds_and_abstains_on_tie():
    rows=[["w1",{"a":8,"b":6}],["w2",{"a":0,"b":5}]]
    r=h.minimax_regret(["a","b"],rows,h.digest(rows))
    assert r["maximum_regrets"]=={"a":"5","b":"2"} and r["selected"]=="b"
    rows=[["w1",{"a":2,"b":0}],["w2",{"a":0,"b":2}]]
    assert h.minimax_regret(["a","b"],rows,h.digest(rows))["selected"] is None

def test_regret_unknown_world_and_ineligible_action():
    rows=[["w1",{"a":2,"b":0}],["w2",{"a":None,"b":2}]]
    r=h.minimax_regret(["a","b"],rows,h.digest(rows))
    assert r["status"]=="UNKNOWN_WORLD" and r["selected"] is None
    with pytest.raises(ValueError):h.minimax_regret(["a"],rows,h.digest(rows))
    with pytest.raises(ValueError):h.minimax_regret(["a","a"],rows,h.digest(rows))

def test_prequential_delayed_labels_and_no_future_leakage():
    # id, forecast issue, predicted point, outcome availability, actual
    rows=[["a",1,0,2,1],["b",3,0,4,2],["c",5,0,8,9],
          ["d",6,0,7,3],["e",9,0,10,20]]
    r=h.prequential(rows,h.digest(rows),cutoff=9,alpha="1/2")
    d=next(x for x in r["forecasts"] if x["id"]=="d")
    e=next(x for x in r["forecasts"] if x["id"]=="e")
    assert d["calibration_count"]==2 and d["radius"]=="2"
    assert e["calibration_count"]==4 and e["radius"]=="3"
    assert e["outcome_status"]=="PENDING"
    assert r["scored"]==3 and r["misses"]==3 and r["pending"]==1
    assert r["coverage_guaranteed"] is False

def test_prequential_small_calibration_abstention_and_equal_clock():
    rows=[["a",1,0,3,2],["b",3,0,4,1],["c",5,0,6,1]]
    r=h.prequential(rows,h.digest(rows),cutoff=5,alpha="1/10")
    assert r["forecasts"][1]["calibration_count"]==0
    assert r["forecasts"][2]["radius"] is None
    assert r["scored"]==0
    with pytest.raises(ValueError):h.prequential([["x",1,0,1,2]],h.digest([["x",1,0,1,2]]),cutoff=2,alpha="1/2")

def test_prequential_future_forecasts_excluded_and_unknown_never_zero():
    rows=[["a",1,0,None,None],["b",5,0,6,1]]
    r=h.prequential(rows,h.digest(rows),cutoff=3,alpha="1/2")
    assert len(r["forecasts"])==1 and r["pending"]==1 and r["coverage"] is None
    with pytest.raises(ValueError):h.prequential([["x",1,0,None,1]],h.digest([["x",1,0,None,1]]),cutoff=2,alpha="1/2")

def test_release_snapshot_preserves_separate_earlier_evidence(tmp_path):
    from icarus_engine.blackbox import snapshot
    s=snapshot()
    assert s["science"]["status"]=="AVAILABLE" and s["rios_audit_status"]=="AVAILABLE"
    r=h.horizon_demo()
    assert s["horizon"]["receipt"]==r and r["evidence_grade"]=="SYNTHETIC_FIXTURE"
    assert r["execution_authorized"] is False and r["research_active"] is False
    p=tmp_path/"bad.json";p.write_text("{}")
    assert h.horizon_snapshot(p)["status"]=="UNAVAILABLE"

def test_partial_bounds_equal_exhaustive_completion_oracle():
    from itertools import product
    for pair in product([0,1,None],repeat=4):
        rows=[["a",*pair[:2]],["b",*pair[2:]]]
        possibilities=[(x,) if x is not None else (0,1) for x in pair]
        actual=[Fraction(a-b+c-d,2) for a,b,c,d in product(*possibilities)]
        r=h.paired_bounds(rows,h.digest(rows))
        assert (Fraction(r["lower"]),Fraction(r["upper"]))==(min(actual),max(actual))

def test_future_outcome_changes_never_rewrite_earlier_intervals():
    rows=[["a",1,0,2,1],["b",3,0,4,2],["c",5,0,8,9],["d",6,0,7,3]]
    modified=[list(x) for x in rows];modified[2][-1]=999
    a=h.prequential(rows,h.digest(rows),cutoff=6,alpha="1/2")
    b=h.prequential(modified,h.digest(modified),cutoff=6,alpha="1/2")
    assert a["forecasts"]==b["forecasts"]
    assert a["scored"]==b["scored"]

def test_full_issuance_denominator_retains_abstention_and_pending():
    r=h.horizon_demo()["calibration"]
    assert r["issued"]==5 and r["abstained_issuance"]==1
    assert r["issued_coverage_bounds"]=={"lower":"0","upper":"1/5"}
    rows=[["a",1,0,None,None]]
    a=h.prequential(rows,h.digest(rows),cutoff=2,alpha="1/2")
    assert a["coverage"] is None and a["issued_coverage_bounds"]=={"lower":"0","upper":"0"}

def test_regret_invariant_to_common_world_offset_and_order():
    a=[["w1",{"a":8,"b":6}],["w2",{"a":0,"b":5}]]
    b=[["w2",{"a":100,"b":105}],["w1",{"a":-2,"b":-4}]]
    x=h.minimax_regret(["a","b"],a,h.digest(a))
    y=h.minimax_regret(["b","a"],b,h.digest(b))
    assert x["selected"]==y["selected"]=="b"
    assert x["maximum_regrets"]==y["maximum_regrets"]

def test_affine_family_collapse_reconciles_actual_original_receipt():
    from icarus_engine.blackbox import demo_cases,demo_receipt
    r=h.transfer_family_audit(demo_cases(),demo_receipt())
    assert r["nominal_cases"]==12 and r["families"]==5
    assert sorted(len(g["members"]) for g in r["groups"])==[1,2,3,3,3]
    assert r["operational"]["lower"]==r["operational"]["upper"]=="1/5"
    assert r["latent"]["lower"]=="0" and r["latent"]["upper"]=="2/5"
    assert r["adoption_status"]=="RESEARCH_ONLY"
    assert r["parent_receipt_id"]==demo_receipt()["receipt_id"]

def test_affine_signature_is_translation_scale_invariant_but_not_sign_invariant():
    ref=[-2,-1,0,1]; obs=[1,2,3,4]
    assert h.affine_signature(ref,obs)==h.affine_signature([10*x+7 for x in ref],[10*x+7 for x in obs])
    assert h.affine_signature(ref,obs)!=h.affine_signature([-x for x in ref],[-x for x in obs])
    assert h.affine_signature([1,1],[2,2])!=h.affine_signature([1,1],[1,1])

def test_transfer_family_audit_rejects_rehashed_or_wrong_population():
    from icarus_engine.blackbox import demo_cases,demo_receipt,identity
    receipt=demo_receipt()
    receipt["domains"][0]["candidate"]["results"][0]["outcome"]="incorrect"
    receipt["receipt_id"]=identity({k:v for k,v in receipt.items() if k!="receipt_id"})
    with pytest.raises(ValueError):h.transfer_family_audit(demo_cases(),receipt)
    cases=demo_cases();cases[0]["truth"]=False
    with pytest.raises(ValueError):h.transfer_family_audit(cases,demo_receipt())
