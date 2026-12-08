"""Synthetic controls for source-qualified research, not market evidence."""
from copy import deepcopy
import json
import pytest
from icarus_engine.apex.contracts import normalize_evidence, evidence_id
from icarus_engine import blackbox_science as s

def ts(n): return "2026-01-01T00:00:%02dZ" % n

def record(name,value,*,obs=1,recv=2,calc=3,local=4,subject="fixture:dated-1",commit="a"*40,subsystem="fixture",kind="observed",deps=(),until=None):
    x=normalize_evidence(dict(kind=kind,subject=subject,value=value,
        source=dict(subsystem=subsystem,source_repo="fixture/source",source_commit=commit,source_record_id=name),
        observed_at=ts(obs),received_at=ts(recv),calculated_at=ts(calc),valid_from=ts(obs),
        valid_until=until,confidence=1.,quality=1.,dependencies=list(deps),contradictions=[],falsifiers=[]))
    return dict(x,evidence_id=evidence_id(x),local_received_at=ts(local))

def test_anchor_causality_and_scope():
    a=record("a","100.25")
    future=record("late","999",obs=5,recv=6,calc=7,local=8)
    other=record("other","999",subject="fixture:dated-2")
    assert s.anchor_state([a,future,other],ts(5),a["subject"],10)["value"]=="401/4"
    assert s.anchor_state([future],ts(5),a["subject"],10)["status"]=="UNAVAILABLE"
    assert s.anchor_state([a],ts(12),a["subject"],10)["status"]=="UNAVAILABLE"
    assert s.anchor_state([record("old","1",until=ts(4))],ts(5),a["subject"],10)["status"]=="UNAVAILABLE"

def test_anchor_copies_and_conflict():
    a=record("a","100")
    b=record("a","100",commit="b"*40,subsystem="copy")
    c=record("c","101")
    assert s.anchor_state([a,b],ts(5),a["subject"],10)["root_families"]==1
    r=s.anchor_state([a,b,c],ts(5),a["subject"],10)
    assert r["status"]=="CONFLICT" and r["value"] is None
    with pytest.raises(ValueError): s.anchor_state([a,a],ts(5),a["subject"],10)

def test_anchor_forgery_and_derived_leaf():
    a=record("a","100"); bad=deepcopy(a);bad["value"]="1000"
    with pytest.raises(ValueError): s.anchor_state([bad],ts(5),a["subject"],10)
    bad=deepcopy(a);bad["local_received_at"]=ts(2)
    with pytest.raises(ValueError): s.anchor_state([bad],ts(5),a["subject"],10)
    d=record("d","100",kind="derived",deps=(a["evidence_id"],))
    assert s.anchor_state([d],ts(5),d["subject"],10)["status"]=="UNAVAILABLE"

def test_independence_transitive_overlap_and_revision():
    a=record("a",1);b=record("b",2);c=record("c",3);d=record("d",4)
    copy=record("a",1,commit="b"*40,subsystem="copy")
    ab=record("ab",4,kind="derived",deps=(a["evidence_id"],b["evidence_id"]),obs=4,recv=5,calc=6,local=7)
    bc=record("bc",5,kind="derived",deps=(b["evidence_id"],c["evidence_id"]),obs=4,recv=5,calc=6,local=7)
    r=s.independence_report([a,b,c,d,copy,ab,bc],[x["evidence_id"] for x in [copy,ab,bc,d]],ts(8))
    assert (r["nominal_claims"],r["disjoint_components"],r["root_families"])==(4,2,4)
    assert sorted(map(len,r["components"]))==[1,3]

def test_independence_denies_unavailable_and_future_dependencies():
    a=record("a",1)
    missing=record("missing",3,kind="derived",deps=("f"*64,))
    late=record("late",1,obs=5,recv=6,calc=7,local=8)
    early=record("early",2,kind="derived",deps=(late["evidence_id"],))
    leaf=record("leaf",1,kind="inferred")
    for rows,sel,cut in [([missing],missing,5),([late,early],early,9),([leaf],leaf,5),([a],a,3)]:
        with pytest.raises(ValueError): s.independence_report(rows,[sel["evidence_id"]],ts(cut))

def test_sampled_adverse_bounds_preserve_uncertainty():
    r=s.sampled_adverse_bounds("100","long",[(1,"98","99"),(2,"95","96")],[1,2])
    assert (r["lower"],r["upper"],r["coverage"])==("4","5","COMPLETE_SAMPLES")
    r=s.sampled_adverse_bounds("100","long",[(1,"98","99")],[1,2])
    assert (r["lower"],r["upper"],r["coverage"])==("1",None,"MISSING_SAMPLES")
    r=s.sampled_adverse_bounds("100","short",[(1,"101.25","102.50")],[1])
    assert (r["lower"],r["upper"],r["continuous_path_bound"])==("5/4","5/2",False)
    assert s.sampled_adverse_bounds("100","long",[],[1])["lower"] is None

@pytest.mark.parametrize("rows,expected", [([(1,9,8)],[1]), ([(1,1,2),(1,1,2)],[1]), ([(2,1,2)],[1]), ([(1,1,2)],[1,1]), ([(1,True,2)],[1])])
def test_path_invalid(rows,expected):
    with pytest.raises(ValueError): s.sampled_adverse_bounds("10","long",rows,expected)

def test_pinned_receipt(tmp_path):
    r=s.science_demo()
    assert r==s.science_demo()
    assert r["execution_authorized"] is False and r["production_decision_authorized"] is False
    assert r["evidence_grade"]=="SYNTHETIC_FIXTURE"
    assert s.science_snapshot()["receipt"]==r
    p=tmp_path/"science.json";p.write_text(json.dumps(r))
    assert s.science_snapshot(p)["status"]=="UNAVAILABLE"


def test_dense_ancestry_uses_bounded_replay():
    # Many diamond paths share the same two roots. Replaying every path
    # independently would grow exponentially despite only 42 records.
    a=record("a",1); b=record("b",2); rows=[a,b]; parents=[a,b]
    for i in range(20):
        now=4+i
        children=[record(f"layer-{i}-{j}",i,kind="derived",
                         deps=tuple(x["evidence_id"] for x in parents),
                         obs=now,recv=now,calc=now,local=now) for j in range(2)]
        rows.extend(children);parents=children
    calls=0
    original=s._valid
    def counted(*args):
        nonlocal calls
        calls+=1
        if calls>2000:
            raise AssertionError("ancestry replay exceeded bounded work")
        return original(*args)
    from unittest.mock import patch
    with patch.object(s,"_valid",counted):
        r=s.independence_report(rows,[x["evidence_id"] for x in parents],ts(30))
    assert r["disjoint_components"]==1 and r["root_families"]==2

def test_science_receipt_separately_projected():
    from icarus_engine.blackbox import snapshot
    s0=snapshot()
    assert s0["rios_audit_status"]=="AVAILABLE"
    assert s0["science"]["status"]=="AVAILABLE"
    assert s0["science"]["receipt"]["evidence_grade"]=="SYNTHETIC_FIXTURE"
    assert s0["science"]["receipt"]["independence"]["disjoint_components"]==2
