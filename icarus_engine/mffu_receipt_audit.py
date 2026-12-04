"""Bounded offline audit of a private, quiescent MFFU receipt database copy.

Consistency is not authenticity or completeness. Never point this tool at the
running engine's database; use an owner-authorized, checkpointed offline copy.
The output contains aggregate counts and fixed blocker codes only.
"""
from contextlib import closing
from datetime import datetime, timezone
import argparse
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import stat
import time

_FIELDS = frozenset(("event_id","kind","account_name","instrument","order_id",
    "execution_id","observed_at_utc","order_state","action","order_type",
    "quantity","filled","execution_quantity","execution_operation","price",
    "average_fill_price","limit_price","stop_price"))
_COLS = [("scope","TEXT",1,1),("event_id","TEXT",1,2),
         ("payload","TEXT",1,0),("received_at","REAL",1,0)]

def _label(x, maximum=128):
    return isinstance(x,str) and bool(x) and x==x.strip() and len(x)<=maximum and all(ord(c)>=32 for c in x)

def _number(x):
    return type(x) in (int,float) and abs(x)<1e15 and math.isfinite(x)

def _valid(scope, event_id, payload, stamp):
    if not isinstance(payload,str) or len(payload.encode("utf-8"))>8192 or not _number(stamp):
        return False
    try:
        row=json.loads(payload)
        if not isinstance(row,dict) or set(row)!=_FIELDS:
            return False
        if json.dumps(row,sort_keys=True,separators=(",",":"),allow_nan=False)!=payload:
            return False
        if not all(_label(row[k]) for k in ("event_id","account_name","instrument")) or event_id!=row["event_id"]:
            return False
        if scope!=hashlib.sha256(("MFFU|NinjaTrader|Simulation|"+row["account_name"]).encode("utf-8")).hexdigest():
            return False
        if not _label(row["observed_at_utc"],64):
            return False
        dt=datetime.fromisoformat(row["observed_at_utc"].replace("Z","+00:00"))
        if dt.tzinfo is None or dt.utcoffset()!=timezone.utc.utcoffset(dt):
            return False
        for k,limit in (("order_id",128),("execution_id",128),("order_state",32),("action",32),("order_type",32)):
            if row[k] is not None and not _label(row[k],limit):
                return False
        for k in ("price","average_fill_price","limit_price","stop_price"):
            if row[k] is not None and not _number(row[k]):
                return False
        q,f=row["quantity"],row["filled"]
        if q is not None and (type(q) is not int or q<=0):
            return False
        if f is not None and (type(f) is not int or f<0):
            return False
        if (q is None)!=(f is None) or (q is not None and f>q):
            return False
        eq,op=row["execution_quantity"],row["execution_operation"]
        if row["kind"]=="ORDER_UPDATE":
            if q is None or eq is not None or op is not None:
                return False
        elif row["kind"]=="EXECUTION_UPDATE":
            if not row["execution_id"] or op not in ("Add","Update","Remove") or type(eq) is not int or eq<0:
                return False
            if op!="Remove" and (eq==0 or row["price"] is None):
                return False
        else:
            return False
        return row["kind"]
    except (ValueError,TypeError,OverflowError,UnicodeError,RecursionError):
        return False

def _fingerprint(p):
    s=p.lstat()
    if not stat.S_ISREG(s.st_mode) or getattr(s,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0):
        raise ValueError("UNSAFE_FILE_TYPE")
    return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns

def _sidecar(p):
    return any(p.with_name(p.name+suffix).exists() or p.with_name(p.name+suffix).is_symlink()
               for suffix in ("-wal","-shm","-journal"))

def audit_receipts(path, *, max_records=100000, max_bytes=1024**3):
    result={"schema":"icarus.mffu-offline-receipt-audit/1","archive_consistent":False,
            "receipt_count":None,"scope_count":None,"kind_counts":None,"blockers":[],
            "complete_history_verified":False,"authenticity_verified":False,
            "execution_authorized":False,"offline_only":True}
    try:
        if type(max_records) is not int or not 1<=max_records<=100000 or type(max_bytes) is not int or not 1<=max_bytes<=1024**3:
            raise ValueError("INVALID_AUDIT_LIMITS")
        p=Path(path).absolute()
        before=_fingerprint(p)
        if before[2]>max_bytes:
            raise ValueError("FILE_SIZE_LIMIT_EXCEEDED")
        if _sidecar(p):
            raise ValueError("ACTIVE_OR_UNCHECKPOINTED_SIDECAR")
        deadline=time.monotonic()+10
        # Immutable is safe only for an offline copy. No journal creation,
        # checkpoint, repair or change to an owner database is attempted.
        with closing(sqlite3.connect(p.as_uri()+"?mode=ro&immutable=1",uri=True,timeout=.2)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.set_progress_handler(lambda: int(time.monotonic()>deadline),1000)
            objects=db.execute("SELECT type,name FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' LIMIT 3").fetchall()
            if objects!=[("table","receipts")]:
                raise ValueError("UNEXPECTED_ARCHIVE_SCHEMA")
            cols=[(r[1],r[2],r[3],r[5]) for r in db.execute("PRAGMA table_info(receipts)")]
            if cols!=_COLS:
                raise ValueError("UNEXPECTED_ARCHIVE_SCHEMA")
            if db.execute("PRAGMA integrity_check(1)").fetchone()!=("ok",):
                raise ValueError("SQLITE_INTEGRITY_FAILED")
            count=db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
            if count>max_records:
                raise ValueError("RECORD_LIMIT_EXCEEDED")
            if db.execute("""SELECT 1 FROM receipts WHERE typeof(scope)!='text'
                         OR length(CAST(scope AS BLOB))!=64 OR typeof(event_id)!='text'
                         OR length(CAST(event_id AS BLOB))>512 OR typeof(payload)!='text'
                         OR length(CAST(payload AS BLOB))>8192 LIMIT 1""").fetchone():
                raise ValueError("INVALID_RECEIPT")
            scopes=set()
            counts={"ORDER_UPDATE":0,"EXECUTION_UPDATE":0}
            seen=0
            for scope,event_id,payload,stamp in db.execute("SELECT scope,event_id,payload,received_at FROM receipts"):
                if time.monotonic()>deadline:
                    raise ValueError("AUDIT_TIME_LIMIT_EXCEEDED")
                kind=_valid(scope,event_id,payload,stamp)
                if not kind:
                    raise ValueError("INVALID_RECEIPT")
                scopes.add(scope);counts[kind]+=1;seen+=1
            if seen!=count:
                raise ValueError("RECEIPT_COUNT_MISMATCH")
        if _sidecar(p) or _fingerprint(p)!=before:
            raise ValueError("ARCHIVE_CHANGED_DURING_AUDIT")
        result.update(archive_consistent=True,receipt_count=count,scope_count=len(scopes),kind_counts=counts)
    except ValueError as exc:
        codes={"INVALID_AUDIT_LIMITS","FILE_SIZE_LIMIT_EXCEEDED","UNSAFE_FILE_TYPE",
               "ACTIVE_OR_UNCHECKPOINTED_SIDECAR","UNEXPECTED_ARCHIVE_SCHEMA","SQLITE_INTEGRITY_FAILED",
               "RECORD_LIMIT_EXCEEDED","INVALID_RECEIPT","AUDIT_TIME_LIMIT_EXCEEDED",
               "RECEIPT_COUNT_MISMATCH","ARCHIVE_CHANGED_DURING_AUDIT"}
        result["blockers"].append(str(exc) if str(exc) in codes else "ARCHIVE_UNAVAILABLE")
    except (OSError,sqlite3.Error,TypeError,OverflowError,UnicodeError):
        result["blockers"].append("ARCHIVE_UNAVAILABLE")
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("offline_copy")
    a=p.parse_args()
    result=audit_receipts(a.offline_copy)
    print(json.dumps(result,sort_keys=True))
    return 0 if result["archive_consistent"] else 2

if __name__=="__main__":
    raise SystemExit(main())
