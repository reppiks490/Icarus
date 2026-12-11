"""Submit and reconcile local NinjaTrader Sim101 practice orders through the desktop ATI."""
import argparse
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys


ACCOUNT = "Sim101"
TERMINAL = {"Filled", "Cancelled", "Rejected"}
INSTRUMENT = re.compile(r"(MES|MNQ) (03|06|09|12)-[0-9]{2}")
REQUEST_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
PRICE = re.compile(r"([0-9]{1,7})(?:\.(0{1,2}|25|50?|75))?")


def ati(request: dict) -> dict:
    if sys.platform != "win32":
        raise ValueError("NinjaTrader Desktop and 64-bit Windows are required.")
    # Windows PowerShell hosts the .NET Framework targeted by the vendor-managed DLL.
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    transport = Path(__file__).with_name("nt_sim101_transport.ps1")
    result = subprocess.run(
        [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(transport)],
        input=json.dumps(request), capture_output=True, text=True, encoding="utf-8", timeout=40, check=False,
        # Loading PowerShell 7 modules into the Framework host breaks signature verification.
        env={**os.environ, "PSModulePath": str(shell.parent / "Modules")},
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        reply = json.loads(result.stdout)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("The NinjaTrader adapter did not return a receipt. Check its installation and PowerShell script policy.") from exc
    if (not isinstance(reply, dict) or reply.get("account") != ACCOUNT
            or reply.get("action") != request["action"] or type(reply.get("ok")) is not bool
            or (reply["ok"] and result.returncode != 0)):
        raise RuntimeError("Invalid NinjaTrader adapter receipt.")
    return reply


def instrument_name(value: str) -> str:
    if not isinstance(value, str) or not INSTRUMENT.fullmatch(value):
        raise ValueError('Use an explicit MES or MNQ quarterly contract, for example "MES 03-27".')
    return value


def normalize_price(value: str) -> str:
    match = PRICE.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError("Enter a positive limit price on a 0.25 tick.")
    price = f"{int(match[1])}.{(match[2] or '').ljust(2, '0')}"
    if price == "0.00":
        raise ValueError("Limit price must be positive.")
    return price


def default_journal() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        raise ValueError("LOCALAPPDATA is required for the Sim101 order journal.")
    return Path(local) / "ICARUS" / "NinjaTrader" / "sim101.sqlite3"


def _open(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA synchronous=FULL")
    db.execute("""CREATE TABLE IF NOT EXISTS sim_orders (
        request_id TEXT PRIMARY KEY, order_id TEXT UNIQUE NOT NULL, instrument TEXT NOT NULL,
        side TEXT NOT NULL, limit_price TEXT NOT NULL, dispatch TEXT NOT NULL, cancel_dispatch TEXT,
        last_observation TEXT
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS sim_status_reads (
        request_id TEXT PRIMARY KEY, sequence INTEGER NOT NULL
    )""")
    return db


def _lookup(db: sqlite3.Connection, key: str) -> dict | None:
    row = db.execute("SELECT * FROM sim_orders WHERE request_id=?", (key,)).fetchone()
    if row is None:
        return None
    data = dict(row)
    if data["last_observation"] is not None:
        data["last_observation"] = json.loads(data["last_observation"])
    return data


def _reserve(db, action, key, args):
    # The committed intent survives process death before, during, or after vendor dispatch.
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = _lookup(db, key)
        if action == "place":
            terms = (instrument_name(args.instrument), args.side, normalize_price(args.limit_price))
            if terms[1] not in {"BUY", "SELL"}:
                raise ValueError("Side must be BUY or SELL.")
            if row is None:
                # The request key is local to this journal. Another installation can
                # reuse it without accidentally looking up or cancelling this order.
                order_id = "IC" + secrets.token_hex(15)
                db.execute("INSERT INTO sim_orders VALUES (?,?,?,?,?,'attempted',NULL,NULL)",
                           (key, order_id, *terms))
            elif terms != (row["instrument"], row["side"], row["limit_price"]):
                raise ValueError("This request ID already belongs to a different order.")
            elif row["dispatch"] != "not_sent":
                return row, False
            else:
                db.execute("UPDATE sim_orders SET dispatch='attempted' WHERE request_id=?", (key,))
        else:
            if row is None:
                raise ValueError("Unknown ICARUS request ID.")
            if row["dispatch"] == "id_conflict":
                raise ValueError("NinjaTrader already used this ID before placement. This ticket does not own that order.")
            if action == "status":
                db.execute("""INSERT INTO sim_status_reads VALUES (?,1)
                           ON CONFLICT(request_id) DO UPDATE SET sequence=sequence+1""", (key,))
                row["status_sequence"] = db.execute(
                    "SELECT sequence FROM sim_status_reads WHERE request_id=?", (key,)).fetchone()[0]
                return row, False
            prior = row["last_observation"] or {}
            if row["dispatch"] == "not_sent" or prior.get("broker_state") in TERMINAL:
                raise ValueError("The journal shows no cancellable order for this ticket.")
            if row["cancel_dispatch"] not in {None, "not_sent"}:
                return row, False
            db.execute("UPDATE sim_orders SET cancel_dispatch='attempted' WHERE request_id=?", (key,))
        return _lookup(db, key), True


def _record_status(db, key, sequence, reply):
    """Only the latest requested read can be published as current."""
    current = db.execute("SELECT sequence FROM sim_status_reads WHERE request_id=?", (key,)).fetchone()[0]
    if sequence != current:
        return {"ok": False, "error": "A newer status request superseded this response. Check status again."}
    if not reply.get("ok") or not reply.get("observed"):
        return reply
    prior = _lookup(db, key)["last_observation"]
    if prior and ((prior["broker_state"] in TERMINAL and prior["broker_state"] != reply["broker_state"])
                  or reply["filled"] < prior["filled"]):
        return {"ok": False, "error": "NinjaTrader returned a state inconsistent with the recorded fill or terminal state. Reconcile in NinjaTrader."}
    observation = {k: reply[k] for k in ("broker_state", "filled", "avg_fill_price", "position")}
    observation["captured_at"] = datetime.now(timezone.utc).isoformat()
    db.execute("UPDATE sim_orders SET last_observation=? WHERE request_id=?", (json.dumps(observation), key))
    return reply


def run(args, *, transport: Callable = ati, journal: Path | None = None) -> dict:
    action = args.action
    base = {"ok": True, "account": ACCOUNT, "action": action}
    if action == "preflight":
        return transport({"action": action})
    if action == "position":
        instrument = instrument_name(args.instrument)
        return {**base, **transport({"action": action, "instrument": instrument}), "instrument": instrument}
    if action not in {"place", "cancel", "status"}:
        raise ValueError("Unsupported action.")
    key = args.request_id
    if not isinstance(key, str) or not REQUEST_ID.fullmatch(key):
        raise ValueError("Use a stable request ID of 1 to 64 ASCII letters, numbers, dots, dashes or underscores.")
    if action in {"place","cancel"} and getattr(args, "submit", False) is not True:
        raise ValueError("Use --submit to confirm this local Sim101 operation.")
    with closing(_open(journal if journal is not None else default_journal())) as db:
        row, send = _reserve(db, action, key, args)
        if not send and action != "status":
            # Repetition only reads durable intent. 'sent' means API handoff; status reconciles outcome.
            return {**base, **row, "ok": row["dispatch" if action == "place" else "cancel_dispatch"] == "sent",
                    "duplicate": True, "message": "Request already recorded. Use status to reconcile."}
        request = {"action": action, **{k: row[k] for k in ("order_id","instrument","side","limit_price")}}
        try:
            reply = transport(request)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            reply = {"ok": False, "error": str(exc)}
        with db:
            db.execute("BEGIN IMMEDIATE")
            if send:
                # Only a structured pre-command failure establishes that a retry is safe.
                if reply["ok"]:
                    state = "sent"
                elif action == "place" and reply.get("id_conflict") is True:
                    state = "id_conflict"
                elif reply.get("attempted") is False:
                    state = "not_sent"
                else:
                    state = "unknown"
                if action == "place":
                    db.execute("UPDATE sim_orders SET dispatch=? WHERE request_id=?", (state, key))
                else:
                    db.execute("UPDATE sim_orders SET cancel_dispatch=? WHERE request_id=?", (state, key))
            if action == "status":
                reply = _record_status(db, key, row["status_sequence"], reply)
            result = {**base, **_lookup(db, key), **reply}
        return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("preflight", help="Check the signed client and local ATI connectivity")
    place = sub.add_parser("place", help="Place one DAY limit order on local Sim101")
    place.add_argument("--request-id", required=True)
    place.add_argument("--instrument", required=True)
    place.add_argument("--side", choices=("BUY", "SELL"), required=True)
    place.add_argument("--limit-price", required=True)
    place.add_argument("--submit", action="store_true", help="Confirm dispatch")
    cancel = sub.add_parser("cancel", help="Cancel a recorded Sim101 order by request ID")
    cancel.add_argument("--request-id", required=True)
    cancel.add_argument("--submit", action="store_true", help="Confirm cancellation")
    sub.add_parser("status").add_argument("--request-id", required=True)
    sub.add_parser("position").add_argument("--instrument", required=True)
    args = parser.parse_args(argv)
    try:
        reply = run(args)
    except (ValueError, OSError, sqlite3.Error, RuntimeError, subprocess.SubprocessError) as exc:
        reply = {"ok": False, "account": ACCOUNT, "action": args.action, "error": str(exc)}
    print(json.dumps(reply, allow_nan=False))
    return 0 if reply["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
