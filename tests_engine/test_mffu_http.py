"""Actual loopback HTTP server; synthetic accounts only, no broker network."""
import json
import os
import sqlite3
from http.client import HTTPConnection
from pathlib import Path

from tests_engine.test_workspace_api import workspace_http  # noqa: F401
from tests_engine.test_mffu_ninjatrader_bridge import config, snapshot, account_event
from icarus_engine.account_connections import ConnectionManager
import pytest

PAIR="/admin/mffu-bridge/pair"
EXCHANGE="/api/mffu-bridge/pair"
SNAPSHOT="/api/mffu-bridge/snapshot"
EVENT="/api/mffu-bridge/event"
STATUS="/api/mffu-bridge"
COMMANDS="/api/mffu-bridge/commands"


@pytest.fixture(autouse=True)
def fixture_profile_binding_key(monkeypatch):
    monkeypatch.setattr(ConnectionManager, "mffu_profile_binding_key", lambda self: b"h" * 32)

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
    assert payload["orders_blocked"] is True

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

def test_storage_failure_returns_503_without_acknowledgement(workspace_http, monkeypatch):
    from icarus_engine.mffu_readback_journal import ReadbackJournal, ReadbackStorageError
    server, parent, request = workspace_http
    assert Path(server.mffu_bridge._journal.path) == Path(parent.base_dir) / "audit" / "mffu_bridge.sqlite3"
    token=connect(request)
    def fail_record(self, *args, **kwargs):
        raise ReadbackStorageError("private lifecycle receipt storage unavailable")
    event = account_event()
    with monkeypatch.context() as outage:
        outage.setattr(ReadbackJournal, "record", fail_record)
        code, payload, _ = request(EVENT, body=event, token=token)
    assert code==503 and not payload["execution_authorized"]
    assert "event_id" not in payload and "accepted" not in payload and "duplicate" not in payload
    assert request(STATUS)[1]["account"] is not None
    code, receipt, _ = request(EVENT, body=event, token=token)
    assert code == 200 and receipt["accepted"] is True
    assert receipt["event_id"] == event["event_id"]
    assert receipt["execution_authorized"] is False
    blocked(request,token)


@pytest.mark.skipif(os.name != "nt", reason="Windows readback security boundary")
def test_internal_readback_acl_failure_returns_503_without_clearing_session(workspace_http, monkeypatch):
    _, _, request = workspace_http
    token = connect(request)

    def deny_security_path(*args, **kwargs):
        raise ValueError("Windows user key ACL is not protected from inheritance")

    monkeypatch.setattr(ConnectionManager, "_windows_key_acl", staticmethod(deny_security_path))
    code, payload, _ = request(EVENT, body=account_event(), token=token)
    assert code == 503
    assert payload["execution_authorized"] is False
    assert request(STATUS)[1]["account"] is not None
    blocked(request, token)
    assert request(PAIR, body=config())[0] == 503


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


def test_key_rotation_between_pair_and_exchange_returns_unavailable_without_token(workspace_http):
    server, _, request = workspace_http
    code, pair, _ = request(PAIR, body=config())
    assert code == 200
    server.mffu_bridge._profile_binding_key_provider = lambda: b"r" * 32
    status, payload, _ = request(EXCHANGE, body={"pairing_code": pair["pairing_code"]}, token=None)
    assert status == 503
    assert payload["execution_authorized"] is False
    assert server.mffu_bridge._tokens == {}
    assert list(server.mffu_bridge._commands) == []


def test_missing_profile_identity_store_is_retryable_pair_unavailable(workspace_http):
    server, _, request = workspace_http
    server.mffu_bridge._profile_binding_key_provider = None
    status, payload, _ = request(PAIR, body=config())
    assert status == 503
    assert payload["execution_authorized"] is False
    assert "pairing_code" not in payload
    assert server.mffu_bridge._tokens == {}
    assert list(server.mffu_bridge._commands) == []


def test_process_restart_after_lost_acknowledgment_preserves_receipt_not_authority(tmp_path):
    """Kill the isolated HTTP process after commit; resend with a freshly paired token."""
    from contextlib import closing, contextmanager
    import os
    import socket
    import subprocess
    import sys
    import time

    script = r'''
import copy
import sys
from pathlib import Path
from tests_engine.test_workspace_api import _NoNetwork, _seed
from icarus_engine.runtime import Journal, Portfolio
from icarus_engine.assets import REGISTRY
from icarus_engine.server import serve
from icarus_engine.account_connections import ConnectionManager
ConnectionManager.mffu_profile_binding_key=lambda self: b"h"*32
from icarus_engine import paper_workspaces
paper_workspaces._PROFILE_DEFAULTS=tuple({**p,"assets":["NQ"]} for p in paper_workspaces._PROFILE_DEFAULTS)
root=Path(sys.argv[1])
feed=_NoNetwork()
parent=Portfolio(Journal(":memory:"),str(root),feeds={"yahoo":feed,"coinbase":feed})
parent.pts_ref_price=100
_seed(parent.add_asset(copy.deepcopy(REGISTRY["NQ"]),start=False),900,"fixture")
server=serve(parent,0,token="api-owner",start=False)
ready=Path(sys.argv[2])
temp=ready.with_suffix(".tmp")
temp.write_text(str(server.server_port),encoding="ascii")
temp.replace(ready)
server.serve_forever()
'''

    @contextmanager
    def process(index):
        ready=tmp_path/f"ready-{index}.txt"
        log=tmp_path/f"server-{index}.log"
        env={**os.environ,"ICARUS_FEED":"file","PYTHONUNBUFFERED":"1"}
        with log.open("wb") as output:
            p=subprocess.Popen([sys.executable,"-u","-c",script,str(tmp_path),str(ready)],
                               stdout=output,stderr=subprocess.STDOUT,env=env)
            try:
                deadline=time.monotonic()+45
                while not ready.is_file() and p.poll() is None and time.monotonic()<deadline:
                    time.sleep(.05)
                assert ready.is_file(), "isolated server did not start: "+log.read_text(errors="replace")[-2000:]
                port=int(ready.read_text(encoding="ascii"))
                def request(path,*,body=None,token="api-owner"):
                    headers={"Content-Type":"application/json"}
                    if token:headers["Authorization"]="Bearer "+token
                    conn=HTTPConnection("127.0.0.1",port,timeout=5)
                    try:
                        conn.request("GET" if body is None else "POST",path,
                                     body=None if body is None else json.dumps(body),headers=headers)
                        response=conn.getresponse()
                        return response.status,json.loads(response.read()),dict(response.getheaders())
                    finally:
                        conn.close()
                yield port,request
            finally:
                if p.poll() is None:p.terminate()
                try:p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    p.kill();p.wait(timeout=10)

    event=account_event(event_id="lost-ack-fixture")
    db=tmp_path/"mffu-lifecycle-readback.sqlite3"
    with process(1) as (port,request):
        old=connect(request)
        data=json.dumps(event).encode("utf-8")
        header=(f"POST {EVENT} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                f"Authorization: Bearer {old}\r\nContent-Type: application/json\r\n"
                f"Content-Length: {len(data)}\r\nConnection: close\r\n\r\n").encode("ascii")
        with socket.create_connection(("127.0.0.1",port),timeout=5) as sock:
            sock.sendall(header+data)
            # Deliberately discard the HTTP response. A lost acknowledgment
            # cannot be interpreted as a failed database commit.
            sock.shutdown(socket.SHUT_WR)
        deadline=time.monotonic()+5
        committed=False
        last_poll_error=None
        while time.monotonic()<deadline:
            try:
                if db.is_file():
                    with closing(sqlite3.connect(db,timeout=.1)) as conn:
                        committed=conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]==1
                if committed:break
            except sqlite3.Error as exc:
                last_poll_error=type(exc).__name__
            time.sleep(.025)
        assert committed,f"receipt not committed after response was abandoned; last polling error={last_poll_error}"
        blocked(request,old)
    with process(2) as (_,request):
        assert request(STATUS)[1]["account"] is None
        assert request(COMMANDS,token=old)[0]==401
        token=connect(request)
        code,receipt,_=request(EVENT,body=event,token=token)
        assert code==200 and receipt["duplicate"]
        assert request(STATUS)[1]["account_lifecycle_event_count"]==0
        blocked(request,token)
        with closing(sqlite3.connect(db)) as conn:
            assert conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]==1
            assert conn.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
