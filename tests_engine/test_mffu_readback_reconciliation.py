"""Order/execution readback comparison uses only observed callback windows."""
from icarus_engine.mffu_readback_reconciliation import compare_readback
from tests_engine.test_mffu_ninjatrader_bridge import account_event, paired, snapshot

def order(event_id, filled):
    return account_event(event_id=event_id, quantity=3, filled=filled)

def execution(event_id, execution_id, quantity, operation="Add", **kwargs):
    return account_event("EXECUTION_UPDATE",event_id=event_id,
                         execution_id=execution_id,execution_quantity=quantity,
                         execution_operation=operation,quantity=3,**kwargs)

def test_partial_corrections_and_removal_use_execution_identity():
    rows=[order("o",2),execution("a","f1",1),execution("b","f2",2),
          execution("c","f2",1,"Update")]
    r=compare_readback(rows)
    assert r["observed_quantity_match_count"]==1
    assert r["active_execution_count"]==2
    rows.append(execution("d","f1",0,"Remove"))
    r=compare_readback(rows)
    assert r["observed_quantity_mismatch_count"]==1
    assert r["active_execution_count"]==1
    assert not r["complete_history_verified"]
    assert not r["execution_authorized"]

def test_orphan_corrections_and_conflicts_never_certify():
    rows=[order("o",1),execution("a","f1",1,"Update"),
          execution("b","f2",1,order_id="missing"),
          execution("c","f2",1,order_id="different")]
    r=compare_readback(rows)
    assert r["orphan_correction_count"]==1
    assert r["identity_conflict_count"]==1
    assert r["unmatched_execution_count"]==1
    assert r["strategy_ledger_reconciled"] is False

def test_duplicate_execution_add_not_double_counted():
    r=compare_readback([order("o",1),execution("a","f1",1),execution("b","f1",1)])
    assert r["active_execution_count"]==1
    assert r["duplicate_execution_add_count"]==1
    assert r["observed_quantity_match_count"]==1

def test_bridge_reports_only_current_fresh_window():
    now=[1000.]
    b,t=paired(lambda: now[0])
    b.ingest(t,snapshot())
    b.ingest_event(t,order("o",1))
    b.ingest_event(t,execution("a","f1",1))
    assert b.status()["readback_comparison"]["observed_quantity_match_count"]==1
    now[0]+=6
    assert b.status()["readback_comparison"] is None
    assert b.commands(t)["commands"]==[]
