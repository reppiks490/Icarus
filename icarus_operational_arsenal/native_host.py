"""Chrome native-messaging transport to the local, persistent browser job queue.

Host launches only when a user-bound extension connects; no remote listener.
Environment must supply ICARUS_BROWSER_QUEUE_DB; do not store secrets in repo.
"""
from __future__ import annotations
import json
import os
import queue
import struct
import sys
import threading
import time
from .browser_queue import BrowserJobQueue, _origin

MAX_FRAME=256*1024


def read_frame(stream):
    header=stream.read(4)
    if not header:return None
    if len(header)!=4:raise ValueError("truncated native message")
    size=struct.unpack("<I",header)[0]
    if size>MAX_FRAME:raise ValueError("native message too large")
    raw=stream.read(size)
    if len(raw)!=size:raise ValueError("truncated native message")
    msg=json.loads(raw.decode("utf-8"))
    if not isinstance(msg,dict):raise ValueError("native message must be an object")
    return msg


def write_frame(stream,payload):
    raw=json.dumps(payload,separators=(",", ":"),allow_nan=False).encode("utf-8")
    if len(raw)>MAX_FRAME:raise ValueError("native outbound frame too large")
    stream.write(struct.pack("<I",len(raw))+raw)
    stream.flush()


def serve(stdin=None,stdout=None,*,db_path=None,poll_seconds=0.1):
    incoming=queue.Queue()
    source=stdin or sys.stdin.buffer
    sink=stdout or sys.stdout.buffer
    db_path=db_path or os.environ.get("ICARUS_BROWSER_QUEUE_DB")
    if not db_path:raise ValueError("ICARUS_BROWSER_QUEUE_DB must select owner-approved local queue")
    journal=BrowserJobQueue(db_path)
    def reader():
        try:
            while True:
                event=read_frame(source)
                incoming.put(event)
                if event is None:return
        except Exception:
            incoming.put(None)
    threading.Thread(target=reader,daemon=True).start()
    current=None
    bound_origin=None
    try:
        while True:
            try:frame=incoming.get(timeout=poll_seconds)
            except queue.Empty:frame={}
            if frame is None:
                if current:journal.interrupt(current)
                return 0
            if frame.get("type")=="hello":
                try:bound_origin=_origin(frame["origin"])
                except (KeyError,ValueError):return 2
                # This origin must also be matched by an owner-issued queued grant.
                write_frame(sink,{"type":"ready","origin":bound_origin})
            elif frame.get("type")=="result" and current and frame.get("operation_id")==current:
                result=frame.get("result")
                if not isinstance(result,dict):result={"status":"error","error":"invalid_extension_result"}
                journal.complete(current,result)
                current=None
            if bound_origin and not current:
                claimed=journal.claim(bound_origin)
                if claimed:
                    current=claimed["operation_id"]
                    write_frame(sink,{"type":"operation","operation_id":current,"origin":claimed["origin"],
                        "action":claimed["action"],"selector":claimed["selector"],"value":claimed["value"]})
    finally:
        journal.close()


if __name__=="__main__":
    raise SystemExit(serve())
