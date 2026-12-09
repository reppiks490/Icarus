"""Native-message framing and browser worker handoff with owned queue."""
import io
import struct
from datetime import datetime, timedelta, timezone
from icarus_operational_arsenal.native_host import read_frame, write_frame, serve
from icarus_operational_arsenal.browser_queue import BrowserJobQueue
from icarus_operational_arsenal.contracts import Grant


def grant():
    return Grant("test",frozenset({"dom.click"}),"https://example.test",
                 (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),3,True)


def test_native_frame_round_trip():
    out=io.BytesIO()
    write_frame(out,{"operation_id":"one","type":"hello"})
    out.seek(0)
    assert read_frame(out)=={"operation_id":"one","type":"hello"}
    assert read_frame(out) is None


def test_native_message_runs_queued_click_once(tmp_path):
    path=tmp_path/"queue.sqlite"
    q=BrowserJobQueue(path)
    q.enqueue("m","one","https://example.test","dom.click","#launch",None,grant())
    q.close()
    payload=io.BytesIO()
    write_frame(payload,{"type":"hello","origin":"https://example.test","tab_id":8})
    write_frame(payload,{"type":"result","operation_id":"one","result":{"status":"ok","clicked":True}})
    payload.seek(0)
    output=io.BytesIO()
    assert serve(payload,output,db_path=path,poll_seconds=0.001)==0
    output.seek(0)
    assert read_frame(output)=={"type":"ready","origin":"https://example.test"}
    cmd=read_frame(output)
    assert cmd["action"]=="dom.click"
    assert cmd["selector"]=="#launch"
    assert cmd["operation_id"]=="one"
    assert read_frame(output) is None
    q=BrowserJobQueue(path)
    assert q.get("one")["state"]=="succeeded"
    q.close()
