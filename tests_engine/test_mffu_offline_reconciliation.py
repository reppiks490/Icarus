"""Explicit complete synthetic execution fixtures; never live broker data."""
import copy
import pytest
from icarus_engine.mffu_offline_reconciliation import reconcile_fixture

def fixture():
    return {
        "schema":"icarus.synthetic-fill-fixture/1","account":"SimFixture",
        "baseline":{"sequence":10,"positions":{"MNQ 03-27":2}},
        "end_sequence":14,"complete_fixture":True,
        "events":[
            {"sequence":11,"execution_id":"a","operation":"Add","instrument":"MNQ 03-27","side":"SELL","quantity":1,"fee":"0.62"},
            {"sequence":12,"execution_id":"b","operation":"Add","instrument":"MES 03-27","side":"BUY","quantity":2,"fee":"1.24"},
            {"sequence":13,"execution_id":"b","operation":"Update","instrument":"MES 03-27","side":"BUY","quantity":1,"fee":"0.62"},
            {"sequence":14,"execution_id":"a","operation":"Remove","instrument":"MNQ 03-27","side":"SELL","quantity":0,"fee":"0"},
        ],
        "expected":{"positions":{"MNQ 03-27":2,"MES 03-27":1},"fees":"0.62"},
    }

def test_explicit_baseline_correction_removal_and_fees():
    r=reconcile_fixture(fixture())
    assert r["matches"] is True
    assert r["positions"]=={"MES 03-27":1,"MNQ 03-27":2}
    assert r["fees"]=="0.62"
    assert r["execution_authorized"] is False
    assert r["broker_reconciled"] is False

def test_empty_complete_fixture_can_verify_only_synthetic_baseline():
    f=fixture()
    f.update(events=[],end_sequence=10,expected={"positions":{"MNQ 03-27":2},"fees":"0"})
    assert reconcile_fixture(f)["matches"]

def test_gap_reorder_or_missing_complete_marker_never_certifies():
    for kind in ("gap","reorder","incomplete","wrong-end"):
        f=fixture()
        if kind=="gap": f["events"].pop(1)
        elif kind=="reorder": f["events"][0],f["events"][1]=f["events"][1],f["events"][0]
        elif kind=="incomplete": f["complete_fixture"]=False
        else: f["end_sequence"]=15
        assert not reconcile_fixture(f)["matches"]

@pytest.mark.parametrize("change",["duplicate-add","orphan-update","identity-change","bad-fee","bad-quantity","remove-nonzero"])
def test_invalid_execution_history_is_blocked(change):
    f=fixture()
    if change=="duplicate-add":f["events"][2]["operation"]="Add"
    elif change=="orphan-update":f["events"][0]["operation"]="Update"
    elif change=="identity-change":f["events"][2]["instrument"]="ES 03-27"
    elif change=="bad-fee":f["events"][1]["fee"]="NaN"
    elif change=="bad-quantity":f["events"][1]["quantity"]=True
    else:f["events"][3]["quantity"]=1
    result=reconcile_fixture(f)
    assert not result["matches"] and result["positions"] is None

def test_expected_mismatches_are_explicit_and_inputs_unchanged():
    f=fixture();f["expected"]={"positions":{"MNQ 03-27":1},"fees":"1.00"}
    copy_before=copy.deepcopy(f)
    r=reconcile_fixture(f)
    assert not r["matches"]
    assert r["position_differences"]=={"MES 03-27":1,"MNQ 03-27":1}
    assert r["fee_difference"]=="-0.38"
    assert f==copy_before

def test_untrusted_schema_and_unknown_fields_fail_closed():
    for mutate in (lambda f:f.update(schema="icarus.live"),lambda f:f.update(account=""),lambda f:f["events"][0].update(token="not-accepted"),lambda f:f["baseline"].update(sequence=True)):
        f=fixture();mutate(f)
        assert not reconcile_fixture(f)["matches"]
