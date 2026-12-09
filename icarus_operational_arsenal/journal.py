"""SQLite mission and step ledger with stable idempotency and crash visibility."""
from __future__ import annotations
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from .contracts import strict_json


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class OperationJournal:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self.db = sqlite3.connect(self.path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=10000")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS missions(
          mission_id TEXT PRIMARY KEY, signature TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS steps(
          mission_id TEXT NOT NULL, step_id TEXT NOT NULL,
          capability TEXT NOT NULL, adapter TEXT NOT NULL,
          operation_id TEXT NOT NULL, args_json TEXT NOT NULL,
          state TEXT NOT NULL, result_json TEXT, attempts INTEGER NOT NULL,
          updated_at TEXT NOT NULL, PRIMARY KEY(mission_id,step_id),
          FOREIGN KEY(mission_id) REFERENCES missions(mission_id));
        """)
        self.db.commit()

    def start_mission(self, mission_id: str, signature: str) -> None:
        if not isinstance(mission_id,str) or not 1 <= len(mission_id) <= 128:
            raise ValueError("invalid mission id")
        if not isinstance(signature,str) or len(signature)!=64:
            raise ValueError("invalid mission signature")
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO missions VALUES(?,?,?)",(mission_id,signature,_now()))
            row=self.db.execute("SELECT signature FROM missions WHERE mission_id=?",(mission_id,)).fetchone()
            if row["signature"] != signature:
                raise ValueError("mission id reused with different workflow, inputs or adapter")

    def get_step(self, mission_id: str, step_id: str):
        row=self.db.execute("SELECT * FROM steps WHERE mission_id=? AND step_id=?",(mission_id,step_id)).fetchone()
        if row is None:return None
        item=dict(row)
        item["args"]=json.loads(item.pop("args_json"))
        item["result"]=json.loads(item.pop("result_json")) if item["result_json"] is not None else None
        return item

    def list_steps(self, mission_id: str):
        rows=self.db.execute("SELECT step_id FROM steps WHERE mission_id=? ORDER BY rowid",(mission_id,)).fetchall()
        return [self.get_step(mission_id,row[0]) for row in rows]

    def start_step(self, mission_id: str, step_id: str, capability: str, adapter: str, operation_id: str, args: dict) -> None:
        material=strict_json(args)
        with self.db:
            row=self.db.execute("SELECT * FROM steps WHERE mission_id=? AND step_id=?",(mission_id,step_id)).fetchone()
            if row is not None:
                if (row["args_json"],row["adapter"],row["capability"],row["operation_id"]) != (material,adapter,capability,operation_id):
                    raise ValueError("step changed during replay")
                return
            self.db.execute("INSERT INTO steps VALUES(?,?,?,?,?,?,?,?,?,?)",
                (mission_id,step_id,capability,adapter,operation_id,material,"running",None,1,_now()))

    def finish_step(self,mission_id:str,step_id:str,state:str,result:dict|None):
        if state not in ("succeeded","failed","outcome_unknown"):
            raise ValueError("invalid terminal step state")
        with self.db:
            cur=self.db.execute("UPDATE steps SET state=?,result_json=?,updated_at=? WHERE mission_id=? AND step_id=? AND state='running'",
                 (state,strict_json(result) if result is not None else None,_now(),mission_id,step_id))
            if cur.rowcount != 1:
                raise ValueError("cannot transition nonrunning step")

    def mark_unknown(self,mission_id:str,step_id:str):
        self.finish_step(mission_id,step_id,"outcome_unknown",{"reason":"worker interrupted while side effect outcome was not reconciled"})

    def close(self):
        self.db.close()
