"""Synthetic fixtures only; no broker transport or account credentials."""
import pytest
from icarus_engine.mffu_simulation_lifecycle import SimulationLifecycle

def test_partial_fill_cancel_and_replay():
    book=SimulationLifecycle()
    book.submit("order-1","MNQ 03-27","BUY",3)
    assert book.fill("order-1","fill-1",1,20000)["filled"] == 1
    assert book.fill("order-1","fill-1",1,20000)["filled"] == 1
    with pytest.raises(ValueError):
        book.fill("order-1","fill-1",2,20000)
    assert book.cancel("order-1")["state"] == "CANCELLED"
    with pytest.raises(ValueError):
        book.fill("order-1","fill-2",1,20001)
    assert book.snapshot()["positions"] == {"MNQ 03-27":1}

def test_replace_and_overfill_rejected():
    book=SimulationLifecycle()
    book.submit("a","MNQ 03-27","BUY",4)
    book.fill("a","f",2,20000)
    with pytest.raises(ValueError):
        book.replace("a",1)
    assert book.replace("a",3)["quantity"] == 3
    with pytest.raises(ValueError):
        book.fill("a","g",2,20000)
    assert book.fill("a","g",1,20001)["state"] == "FILLED"
    with pytest.raises(ValueError):
        book.replace("a",5)

def test_flatten_requires_explicit_synthetic_fill_and_cancels_working():
    book=SimulationLifecycle()
    book.submit("a","MNQ 03-27","BUY",3)
    book.fill("a","f",2,20000)
    exits=book.flatten()
    assert len(exits)==1
    assert book.snapshot()["positions"]=={"MNQ 03-27":2}
    assert book.snapshot()["orders"]["a"]["state"]=="CANCELLED"
    assert exits[0]["side"]=="SELL"
    book.fill(exits[0]["id"],"exit-fill",2,20001)
    assert book.snapshot()["positions"]=={}
    assert book.snapshot()["execution_authorized"] is False

def test_protective_pair_cancels_sibling_after_full_fill():
    book=SimulationLifecycle()
    book.submit("a","MNQ 03-27","BUY",2)
    book.fill("a","f",2,20000)
    book.protect("a","stop","target",19990,20020)
    assert book.fill("target","tp",1,20020)["state"]=="PART_FILLED"
    assert book.snapshot()["orders"]["stop"]["quantity"]==1
    book.fill("target","tp2",1,20020)
    assert book.snapshot()["orders"]["stop"]["state"]=="CANCELLED"
    assert book.snapshot()["positions"]=={}

def test_restore_replays_without_duplicate_positions():
    book=SimulationLifecycle()
    book.submit("a","MNQ 03-27","SELL",2)
    book.fill("a","f",1,20000)
    restored=SimulationLifecycle.replay(book.events())
    assert restored.snapshot()==book.snapshot()
    restored.fill("a","f",1,20000)
    assert restored.snapshot()==book.snapshot()
    assert restored.reconcile({"MNQ 03-27":-1})["matches"] is True
    assert restored.reconcile({"MNQ 03-27":0})["matches"] is False
    assert restored.reconcile({"MNQ 03-27":-1})["execution_authorized"] is False

def test_invalid_quantities_and_duplicate_ids():
    book=SimulationLifecycle()
    for qty in (0,-1,True,1.5):
        with pytest.raises(ValueError):
            book.submit("a","MNQ 03-27","BUY",qty)
    book.submit("a","MNQ 03-27","BUY",1)
    assert book.submit("a","MNQ 03-27","BUY",1)["quantity"]==1
    with pytest.raises(ValueError):
        book.submit("a","MNQ 03-27","SELL",1)
    for price in (float("nan"),float("inf"),True,0):
        with pytest.raises(ValueError):
            book.fill("a","f",1,price)
