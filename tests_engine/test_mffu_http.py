"""Actual loopback HTTP server; synthetic accounts only, no broker network."""
import json
import sqlite3
from http.client import HTTPConnection
from pathlib import Path

from tests_engine.test_workspace_api import workspace_http  # noqa: F401
from tests_engine.test_mffu_ninjatrader_bridge import config, snapshot, account_event

PAIR="/admin/mffu-bridge/pair"
EXCHANGE="/api/mffu-bridge/pair"
SNAPSHOT="/api/mffu-bridge/snapshot"
EVENT="/api/mffu-bridge/event"
STATUS="/api/mffu-bridge"
COMMANDS="/api/mffu-bridge/commands"

def connect(request):
    code, pair, _=request(PAIR,body=config())
    assert code==200,pair
    code, exchange, _=request(EXCHANGE,body={"pairing_code":pair["pairing_code"]},token=None)
    assert code==200,exchange
    token=exchange["bridge_token"]
    assert request(EXCHANGE,body={"pairing_code":pair["pairing_code"]},token=None)[0]==400
    code, state, _=request(SNAPSHOT,body=snapshot(),token=token)
    assert code==200,state
    assert state["connection_status"]=="CONNECTED_SIMULATED"
    return token

def blocked(request, token):
    code, payload, _=request(COMMANDS,token=token)
    assert code==200
    assert payload["commands"]==[] and payload["execution_authorized"] is False

def test_owner_only_readback_and_legacy_workspace_privacy(workspace_http):
    _,_,request=workspace_http
    code, viewer, _=request("/admin/access/add",body={"label":"MFFU fixture viewer"})
    assert code==201
    v=viewer["user"]["token"]
    assert request(PAIR,body=config(),token=v)[0]==403
    token=connect(request)
    assert request(STATUS,token=v)[0]==403
    assert request(STATUS,token=None)[0]==401
    for auth in (None,v):
        code, payload, _=request("/api/command-centers/cc1",token=auth)
        assert code in (200,401,403,409)
        assert "Sim101" not in json.dumps(payload)
        assert not payload.get("propfirm_connection")
    blocked(request,token)

def test_durable_http_receipts_and_conflicting_replays(workspace_http):
    _,parent,request=workspace_http
    token=connect(request)
    event=account_event()
    code, receipt, _=request(EVENT,body=event,token=token)
    assert code==200 and receipt["accepted"] and not receipt["execution_authorized"]
    code, receipt, _=request(EVENT,body=event,token=token)
    assert code==200 and receipt["duplicate"]
    db=Path(parent.base_dir)/"mffu-lifecycle-readback.sqlite3"
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]==1
    assert request(EVENT,body=dict(event,filled=1),token=token)[0]==400
    assert request(STATUS)[1]["account"] is None
    blocked(request,token)

def test_storage_failure_returns_503_without_acknowledgement(workspace_http):
    _,parent,request=workspace_http
    token=connect(request)
    (Path(parent.base_dir)/"mffu-lifecycle-readback.sqlite3").mkdir()
    code, payload, _=request(EVENT,body=account_event(),token=token)
    assert code==503 and not payload["execution_authorized"]
    assert request(STATUS)[1]["account"] is None
    blocked(request,token)

def test_malformed_authenticated_callback_invalidates_but_bad_token_cannot(workspace_http):
    server,_,request=workspace_http
    token=connect(request)
    assert request(EVENT,body={},token="unknown-fixture")[0]==401
    assert request(STATUS)[1]["account"] is not None
    assert request(EVENT,body={},token=token)[0]==400
    assert request(STATUS)[1]["account"] is None
    assert request(SNAPSHOT,body=snapshot(),token=token)[0]==200
    conn=HTTPConnection("127.0.0.1",server.server_port,timeout=5)
    try:
        conn.request("POST",SNAPSHOT,body="{",headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
        response=conn.getresponse()
        assert response.status==400
        response.read()
    finally:
        conn.close()
    assert request(STATUS)[1]["account"] is None
    blocked(request,token)

def test_http_pair_supersedes_token_and_rejects_queries(workspace_http):
    _,_,request=workspace_http
    old=connect(request)
    new=connect(request)
    assert request(SNAPSHOT,body=snapshot(),token=old)[0]==401
    assert request(EVENT+"?x=1",body=account_event(),token=new)[0]==403
    assert request(COMMANDS+"?x=1",token=new)[0]==403
    assert request(STATUS)[1]["account"] is not None
    blocked(request,new)
