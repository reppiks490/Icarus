"""Mission-scoped browser operation queue for a user-bound MV3 extension.

The extension controls a tab only after the owner has explicitly bound it.
A lost response is UNKNOWN, not a reason to repeat an external click.
"""
from __future__ import annotations
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from .contracts import Grant, strict_json

ACTIONS={"dom.read","dom.fill","dom.click","dom.verify"}
MUTATIONS={"dom.fill","dom.click"}


def _origin(value:str)->str:
    if not isinstance(value,str):raise ValueError("invalid origin")
    p=urlsplit(value)
    if p.scheme not in ("http","https") or not p.hostname or p.path not in ("","/") or p.query or p.fragment or p.username or p.password:
        raise ValueError("invalid browser origin")
    if p.scheme=="http" and p.hostname not in ("127.0.0.1","localhost"):
        raise ValueError("browser origin must be HTTPS or loopback")
    return p.scheme+"://"+p.netloc.lower()


class BrowserJobQueue:
    def __init__(self,path:str|Path):
        self.db=sqlite3.connect(str(path),timeout=10)
        self.db.row_factory=sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS browser_jobs(
            operation_id TEXT PRIMARY KEY, mission_id TEXT NOT NULL, origin TEXT NOT NULL,
            action TEXT NOT NULL, selector TEXT NOT NULL, value_json TEXT, args_digest TEXT NOT NULL,
            state TEXT NOT NULL, result_json TEXT, created_at TEXT NOT NULL)""")
        self.db.commit()

    def get(self,operation_id:str):
        row=self.db.execute("SELECT * FROM browser_jobs WHERE operation_id=?",(operation_id,)).fetchone()
        if row is None:return None
        item=dict(row)
        item["value"]=json.loads(item.pop("value_json")) if item["value_json"] is not None else None
        item["result"]=json.loads(item.pop("result_json")) if item["result_json"] is not None else None
        return item

    def enqueue(self,mission_id:str,operation_id:str,origin:str,action:str,selector:str,value,grant:Grant):
        import hashlib
        normalized=_origin(origin)
        if action not in ACTIONS:raise ValueError("unsupported browser action")
        if not isinstance(selector,str) or not selector.strip() or len(selector)>300 or "\x00" in selector:
            raise ValueError("invalid DOM selector")
        if not isinstance(operation_id,str) or not 1<=len(operation_id)<=128 or not isinstance(mission_id,str) or not 1<=len(mission_id)<=128:
            raise ValueError("invalid operation identity")
        grant.authorize(action,normalized,mutation=action in MUTATIONS)
        digest=hashlib.sha256(strict_json([mission_id,normalized,action,selector,value]).encode()).hexdigest()
        with self.db:
            row=self.db.execute("SELECT args_digest FROM browser_jobs WHERE operation_id=?",(operation_id,)).fetchone()
            if row:
                if row[0]!=digest:raise ValueError("conflicting idempotency key")
                return self.get(operation_id)
            self.db.execute("INSERT INTO browser_jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
                 (operation_id,mission_id,normalized,action,selector,strict_json(value) if value is not None else None,
                  digest,"queued",None,datetime.now(timezone.utc).isoformat()))
        return self.get(operation_id)

    def claim(self,origin:str):
        normalized=_origin(origin)
        with self.db:
            row=self.db.execute("SELECT operation_id FROM browser_jobs WHERE origin=? AND state='queued' ORDER BY created_at LIMIT 1",(normalized,)).fetchone()
            if row is None:return None
            self.db.execute("UPDATE browser_jobs SET state='leased' WHERE operation_id=? AND state='queued'",(row[0],))
        return self.get(row[0])

    def complete(self,operation_id:str,result:dict):
        if not isinstance(result,dict):raise ValueError("invalid result")
        with self.db:
            row=self.get(operation_id)
            if row is None or row["state"]!="leased":raise ValueError("operation not leased")
            self.db.execute("UPDATE browser_jobs SET state=?,result_json=? WHERE operation_id=?",
                 ("succeeded" if result.get("status")=="ok" else "failed",strict_json(result),operation_id))
        return self.get(operation_id)

    def interrupt(self,operation_id:str):
        with self.db:
            row=self.get(operation_id)
            if row is None or row["state"]!="leased":raise ValueError("operation not leased")
            self.db.execute("UPDATE browser_jobs SET state='outcome_unknown',result_json=? WHERE operation_id=?",
                 (strict_json({"reason":"worker disconnected before action verification"}),operation_id))
        return self.get(operation_id)

    def close(self):self.db.close()
