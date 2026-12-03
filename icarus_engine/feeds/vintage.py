"""Append-only market-data observation provenance.

The canonical history CSV remains the latest captured view for compatibility.
This ledger preserves what ICARUS observed before later imports revise that view.

A first capture is not claimed to be the venue's original publication. It means only
"first version captured by this ICARUS ledger".
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from collections.abc import Mapping
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from ..pine.timeframe import Bar


# SQLite header marker for databases that have entered the chain era. It survives
# dropping the chain tables, so a full table erasure cannot be reclassified as a
# legal pre-chain ledger. It does not survive a whole-database replacement.
_CHAIN_APPLICATION_ID = 0x49434152


def _sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _canonical_hash(value) -> str:
    raw = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return _sha256_bytes(raw)


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def ledger_path(root: str) -> str:
    return os.path.join(os.path.abspath(root), "history", "vintage.sqlite3")


def _readonly_connection(path: str) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True, timeout=10)


def _application_id(con: sqlite3.Connection) -> int:
    """Read the SQLite header marker without assuming the database is writable."""
    row = con.execute("PRAGMA application_id").fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def vintage_as_of(
    root: str,
    *,
    symbol: str,
    minutes: int,
    cutoff_ns: int,
) -> dict:
    """Reconstruct the latest observation visible at ``cutoff_ns``.

    This is a read-only research view. The caller must not treat the returned
    bars as live, execution-ready, or newly authoritative evidence.
    """
    if not symbol or not str(symbol).strip():
        raise ValueError("symbol is required")
    if type(minutes) is not int or minutes <= 0:
        raise ValueError("minutes must be a positive integer")
    if type(cutoff_ns) is not int or not 0 <= cutoff_ns <= 9_223_372_036_854_775_807:
        raise ValueError("cutoff_ns must be an integer between 0 and 9223372036854775807")

    path = ledger_path(root)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"market-data vintage ledger does not exist: {path}")
    symbol = str(symbol).strip().upper()
    sec, rem = divmod(cutoff_ns, 1_000_000_000)
    observed_at = datetime.fromtimestamp(sec, tz=timezone.utc).replace(
        microsecond=rem // 1_000
    )
    con = None
    try:
        con = _readonly_connection(path)
        # Verification and reconstruction share one read snapshot. A writer
        # cannot change the rows between the chain check and this query.
        con.execute("BEGIN")
        try:
            verification = _verify_ledger_connection(con, path)
        except (sqlite3.DatabaseError, ValueError, TypeError, OverflowError) as exc:
            raise ValueError(
                f"market-data vintage ledger cannot be read: {exc}"
            ) from None
        if verification["status"] == "INVALID":
            detail = "; ".join(verification.get("errors") or ["unknown chain error"])
            raise ValueError(f"market-data vintage ledger failed integrity check: {detail}")

        report = {
            "schema_version": "icarus.vintage-as-of.v1",
            "status": "NO_OBSERVATIONS",
            "symbol": symbol,
            "minutes": minutes,
            "cutoff_ns": cutoff_ns,
            "cutoff_utc": observed_at.isoformat().replace("+00:00", "Z"),
            "bar_count": 0,
            "revision_count": 0,
            "provenance_status": verification["status"],
            "chain_head_sha256": verification.get("last_chain_sha256"),
            "ledger_path": path,
            "view_sha256": None,
            "view_chain_seq_max": 0,
            "bars": [],
            "execution_authorized": False,
            "note": (
                "As-of reconstruction from observed revisions only; not live data "
                "and not execution authority."
            ),
        }
        if verification["status"] == "EMPTY":
            report["view_sha256"] = _canonical_hash(
                {
                    "schema_version": report["schema_version"],
                    "symbol": symbol,
                    "minutes": minutes,
                    "cutoff_ns": cutoff_ns,
                    "rows": [],
                }
            )
            return report

        use_chain = int(verification.get("chain_entries") or 0) > 0
        chain_join = (
            "LEFT JOIN ledger_chain lc "
            "ON lc.entity_kind='OBSERVATION' AND lc.entity_id=o.observation_id"
            if use_chain
            else ""
        )
        chain_seq = "COALESCE(lc.seq, 0)" if use_chain else "0"
        query = f"""
            WITH visible AS (
                SELECT o.event_ts, o.open, o.high, o.low, o.close, o.volume,
                       o.observed_ns, o.disposition, o.observation_id,
                       o.rowid AS row_id, {chain_seq} AS chain_seq
                FROM bar_observations o
                {chain_join}
                WHERE o.symbol=? AND o.minutes=? AND o.observed_ns<=?
                  AND o.event_ts<=?
            ),
            ranked AS (
                SELECT *,
                       ROW_NUMBER() OVER (
                           PARTITION BY event_ts
                           ORDER BY observed_ns DESC, chain_seq DESC, row_id DESC
                       ) AS rn
                FROM visible
            )
            SELECT event_ts, open, high, low, close, volume, disposition,
                   observation_id, observed_ns, chain_seq
            FROM ranked
            WHERE rn=1
            ORDER BY event_ts
        """
        rows = list(con.execute(query, (symbol, minutes, cutoff_ns, cutoff_ns)))
    except sqlite3.Error as exc:
        raise ValueError(f"market-data vintage replay cannot be read: {exc}") from None
    finally:
        if con is not None:
            con.close()

    bars = [
        Bar(
            int(row[0]), float(row[1]), float(row[2]), float(row[3]),
            float(row[4]), float(row[5]),
        )
        for row in rows
    ]
    revision_count = sum(1 for row in rows if row[6] == "REVISION")
    view_rows = [
        {
            "event_ts": int(row[0]),
            "open": float(row[1]),
            "high": float(row[2]),
            "low": float(row[3]),
            "close": float(row[4]),
            "volume": float(row[5]),
            "disposition": str(row[6]),
            "observation_id": str(row[7]),
            "observed_ns": int(row[8]),
            "chain_seq": int(row[9]),
        }
        for row in rows
    ]
    if not bars:
        view_status = "NO_OBSERVATIONS"
    elif verification["status"] == "VALID":
        view_status = "VALID"
    else:
        view_status = "UNVERIFIED_LEGACY"
    report.update(
        {
            "status": view_status,
            "bar_count": len(bars),
            "revision_count": revision_count,
            "view_sha256": _canonical_hash(
                {
                    "schema_version": report["schema_version"],
                    "symbol": symbol,
                    "minutes": minutes,
                    "cutoff_ns": cutoff_ns,
                    "rows": view_rows,
                }
            ),
            "view_chain_seq_max": max((row[9] for row in rows), default=0),
            "bars": bars,
        }
    )
    return report


def _verify_ledger_connection(con: sqlite3.Connection, path: str) -> dict:
    """Schema and chain checks for an already-open read-only connection."""
    tables = {
        str(row[0])
        for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    app_id = _application_id(con)
    source_tables = {"ingest_batches", "bar_observations"} & tables
    if source_tables and source_tables != {"ingest_batches", "bar_observations"}:
        return {
            "status": "INVALID",
            "ledger_path": path,
            "errors": ["market-data vintage source schema is incomplete"],
            "note": "No integrity claim is made for a partial source schema.",
        }
    if not source_tables:
        if app_id == _CHAIN_APPLICATION_ID:
            return {
                "status": "INVALID",
                "ledger_path": path,
                "errors": ["market-data vintage source tables are missing from a chain-era ledger"],
                "note": "No integrity claim is made for a chain-era database without its source tables.",
            }
        if {"ledger_chain", "ledger_meta", "legacy_entities"} & tables:
            return {
                "status": "INVALID",
                "ledger_path": path,
                "errors": ["market-data vintage source tables are missing"],
                "note": "No integrity claim is made for a chain or marker without its source rows.",
            }
        return {
            "status": "EMPTY",
            "ledger_path": path,
            "chain_entries": 0,
            "batch_count": 0,
            "observation_count": 0,
            "legacy_unchained": 0,
            "last_chain_sha256": None,
            "errors": [],
            "note": "The database contains no market-data vintage tables.",
        }
    chain_tables = {"ledger_chain", "ledger_meta"} & tables
    if chain_tables and chain_tables != {"ledger_chain", "ledger_meta"}:
        return {
            "status": "INVALID",
            "ledger_path": path,
            "errors": ["market-data vintage chain schema is incomplete"],
            "note": "No integrity claim is made for a partial chain schema.",
        }
    if not chain_tables:
        if app_id == _CHAIN_APPLICATION_ID or "legacy_entities" in tables:
            return {
                "status": "INVALID",
                "ledger_path": path,
                "errors": ["chain tables are missing after chain initialization"],
                "note": "Legal legacy rows are not a reason to remove a chain schema.",
            }
        batch_count = con.execute(
            "SELECT COUNT(*) FROM ingest_batches"
        ).fetchone()[0] if "ingest_batches" in tables else 0
        observation_count = con.execute(
            "SELECT COUNT(*) FROM bar_observations"
        ).fetchone()[0] if "bar_observations" in tables else 0
        return {
            "status": "UNVERIFIED_LEGACY" if batch_count or observation_count else "EMPTY",
            "ledger_path": path,
            "chain_entries": 0,
            "batch_count": batch_count,
            "observation_count": observation_count,
            "legacy_unchained": batch_count + observation_count,
            "last_chain_sha256": None,
            "errors": [],
            "note": "Rows predate the hash chain; verification did not modify the ledger.",
        }
    return MarketDataVintageLedger._verify_connection(con, path)

def verify_vintage_ledger(root: str) -> dict:
    """Verify the ledger without creating a missing database."""
    path = ledger_path(root)
    if not os.path.isfile(path):
        return {
            "status": "MISSING",
            "ledger_path": path,
            "errors": ["market-data vintage ledger does not exist"],
            "note": "No integrity claim is made for absent provenance.",
        }
    try:
        con = _readonly_connection(path)
    except sqlite3.Error as exc:
        return {
            "status": "INVALID",
            "ledger_path": path,
            "errors": [f"market-data vintage ledger cannot be opened read-only: {exc}"],
            "note": "No integrity claim is made for an unreadable ledger.",
        }
    try:
        with con:
            return _verify_ledger_connection(con, path)
    except (sqlite3.DatabaseError, ValueError, TypeError, OverflowError) as exc:
        return {
            "status": "INVALID",
            "ledger_path": path,
            "errors": [f"market-data vintage ledger cannot be read: {exc}"],
            "note": "No integrity claim is made for an unreadable ledger.",
        }
    finally:
        con.close()


class MarketDataVintageLedger:
    """Append-only provenance ledger for owner-observed OHLCV source batches."""

    def __init__(self, root: str):
        self.root = os.path.abspath(root)
        self.path = ledger_path(self.root)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=10)
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def _init(self) -> None:
        with closing(self._connect()) as con, con:
            pre_tables = {
                str(row[0])
                for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS ingest_batches (
                    batch_id TEXT PRIMARY KEY,
                    observed_ns INTEGER NOT NULL,
                    source_sha256 TEXT NOT NULL,
                    source_kind TEXT NOT NULL,
                    source_path TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    minutes INTEGER NOT NULL,
                    row_count INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS bar_observations (
                    observation_id TEXT PRIMARY KEY,
                    batch_id TEXT NOT NULL REFERENCES ingest_batches(batch_id),
                    symbol TEXT NOT NULL,
                    minutes INTEGER NOT NULL,
                    event_ts INTEGER NOT NULL,
                    observed_ns INTEGER NOT NULL,
                    disposition TEXT NOT NULL,
                    value_sha256 TEXT NOT NULL,
                    open REAL NOT NULL,
                    high REAL NOT NULL,
                    low REAL NOT NULL,
                    close REAL NOT NULL,
                    volume REAL NOT NULL,
                    supersedes_observation_id TEXT,
                    UNIQUE(batch_id, event_ts)
                );

                CREATE INDEX IF NOT EXISTS idx_bar_observations_asof
                    ON bar_observations(symbol, minutes, event_ts, observed_ns);
                CREATE INDEX IF NOT EXISTS idx_bar_observations_visible
                    ON bar_observations(symbol, minutes, observed_ns, event_ts);

                CREATE TABLE IF NOT EXISTS legacy_entities (
                    entity_kind TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    PRIMARY KEY (entity_kind, entity_id)
                );

                CREATE TABLE IF NOT EXISTS ledger_chain (
                    seq INTEGER PRIMARY KEY,
                    entity_kind TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    prev_chain_sha256 TEXT,
                    chain_sha256 TEXT NOT NULL,
                    recorded_ns INTEGER NOT NULL,
                    UNIQUE(entity_kind, entity_id)
                );

                CREATE TABLE IF NOT EXISTS ledger_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );

                CREATE TRIGGER IF NOT EXISTS ingest_batches_no_update
                    BEFORE UPDATE ON ingest_batches
                    BEGIN SELECT RAISE(ABORT, 'immutable ingest batch'); END;
                CREATE TRIGGER IF NOT EXISTS ingest_batches_no_delete
                    BEFORE DELETE ON ingest_batches
                    BEGIN SELECT RAISE(ABORT, 'immutable ingest batch'); END;
                CREATE TRIGGER IF NOT EXISTS bar_observations_no_update
                    BEFORE UPDATE ON bar_observations
                    BEGIN SELECT RAISE(ABORT, 'immutable bar observation'); END;
                CREATE TRIGGER IF NOT EXISTS bar_observations_no_delete
                    BEFORE DELETE ON bar_observations
                    BEGIN SELECT RAISE(ABORT, 'immutable bar observation'); END;
                CREATE TRIGGER IF NOT EXISTS ledger_chain_no_update
                    BEFORE UPDATE ON ledger_chain
                    BEGIN SELECT RAISE(ABORT, 'immutable ledger chain'); END;
                CREATE TRIGGER IF NOT EXISTS ledger_chain_no_delete
                    BEFORE DELETE ON ledger_chain
                    BEGIN SELECT RAISE(ABORT, 'immutable ledger chain'); END;
                CREATE TRIGGER IF NOT EXISTS legacy_entities_no_update
                    BEFORE UPDATE ON legacy_entities
                    BEGIN SELECT RAISE(ABORT, 'immutable legacy marker'); END;
                CREATE TRIGGER IF NOT EXISTS legacy_entities_no_delete
                    BEFORE DELETE ON legacy_entities
                    BEGIN SELECT RAISE(ABORT, 'immutable legacy marker'); END;
                """
            )
            application_id = _application_id(con)
            marker = con.execute(
                "SELECT value FROM ledger_meta WHERE key='chain_started'"
            ).fetchone()
            if marker is None:
                chain_count = con.execute("SELECT COUNT(*) FROM ledger_chain").fetchone()[0]
                prior_chain_tables = pre_tables & {
                    "ledger_chain", "ledger_meta", "legacy_entities"
                }
                chain_era = application_id == _CHAIN_APPLICATION_ID
                if not chain_count and not prior_chain_tables and not chain_era:
                    # A ledger created before the chain existed must remain readable,
                    # but its old rows can never become chain-verified retroactively.
                    con.execute(
                        "INSERT OR IGNORE INTO legacy_entities(entity_kind, entity_id) "
                        "SELECT 'BATCH', batch_id FROM ingest_batches"
                    )
                    con.execute(
                        "INSERT OR IGNORE INTO legacy_entities(entity_kind, entity_id) "
                        "SELECT 'OBSERVATION', observation_id FROM bar_observations"
                    )
                    con.execute(
                        "INSERT OR REPLACE INTO ledger_meta(key, value) VALUES ('chain_started', '1')"
                    )
                    con.execute(
                        "INSERT OR REPLACE INTO ledger_meta(key, value) VALUES ('head_seq', '0')"
                    )
                    con.execute(
                        "INSERT OR REPLACE INTO ledger_meta(key, value) VALUES ('head_sha256', NULL)"
                    )
                if not chain_count and not prior_chain_tables:
                    # Persist chain-era identity outside the droppable chain tables.
                    con.execute(f"PRAGMA application_id = {_CHAIN_APPLICATION_ID}")
                # Otherwise leave the metadata unanchored. Reconstructing a head from
                # the last remaining row would launder a tampered/truncated chain.
            elif application_id != _CHAIN_APPLICATION_ID:
                # Upgrade a previously chained database so a later full table drop
                # remains distinguishable from a genuinely pre-chain ledger.
                con.execute(f"PRAGMA application_id = {_CHAIN_APPLICATION_ID}")

    @staticmethod
    def _value_hash(bar: Bar) -> str:
        return _canonical_hash(
            {
                "ts": int(bar.ts),
                "open": float(bar.o),
                "high": float(bar.h),
                "low": float(bar.l),
                "close": float(bar.c),
                "volume": float(bar.v),
            }
        )

    @staticmethod
    def _batch_payload(
        *, batch_id: str, observed_ns: int, source_sha256: str, source_kind: str,
        source_path: str, symbol: str, minutes: int, row_count: int,
    ) -> dict:
        return {
            "batch_id": batch_id,
            "observed_ns": observed_ns,
            "source_sha256": source_sha256,
            "source_kind": source_kind,
            "source_path": source_path,
            "symbol": symbol,
            "minutes": minutes,
            "row_count": row_count,
        }

    @staticmethod
    def _observation_payload(
        *, observation_id: str, batch_id: str, symbol: str, minutes: int,
        event_ts: int, observed_ns: int, disposition: str, value_sha256: str,
        open_: float, high: float, low: float, close: float, volume: float,
        supersedes_observation_id: str | None,
    ) -> dict:
        return {
            "observation_id": observation_id,
            "batch_id": batch_id,
            "symbol": symbol,
            "minutes": minutes,
            "event_ts": event_ts,
            "observed_ns": observed_ns,
            "disposition": disposition,
            "value_sha256": value_sha256,
            "open": float(open_),
            "high": float(high),
            "low": float(low),
            "close": float(close),
            "volume": float(volume),
            "supersedes_observation_id": supersedes_observation_id,
        }

    def _append_chain(
        self,
        con: sqlite3.Connection,
        *,
        entity_kind: str,
        entity_id: str,
        payload: Mapping,
        recorded_ns: int,
    ) -> str:
        payload_sha256 = _canonical_hash(dict(payload))
        meta = dict(
            con.execute("SELECT key, value FROM ledger_meta WHERE key IN ('head_seq','head_sha256')")
        )
        if "head_seq" not in meta:
            raise ValueError("market-data vintage chain head marker is missing")
        head_seq = int(meta["head_seq"])
        head_sha256 = meta.get("head_sha256")
        previous = con.execute(
            "SELECT seq, chain_sha256 FROM ledger_chain ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        if previous is None:
            if head_seq != 0 or head_sha256 is not None:
                raise ValueError("market-data vintage chain is missing its recorded head")
        elif int(previous[0]) != head_seq or str(previous[1]) != head_sha256:
            raise ValueError("market-data vintage chain head does not match its last entry")
        seq = head_seq + 1
        prev_chain_sha256 = None if previous is None else str(previous[1])
        chain_sha256 = _canonical_hash(
            {
                "seq": seq,
                "entity_kind": entity_kind,
                "entity_id": entity_id,
                "payload_sha256": payload_sha256,
                "prev_chain_sha256": prev_chain_sha256,
                "recorded_ns": recorded_ns,
            }
        )
        con.execute(
            """
            INSERT INTO ledger_chain(
                seq, entity_kind, entity_id, payload_sha256,
                prev_chain_sha256, chain_sha256, recorded_ns
            ) VALUES (?,?,?,?,?,?,?)
            """,
            (
                seq, entity_kind, entity_id, payload_sha256,
                prev_chain_sha256, chain_sha256, recorded_ns,
            ),
        )
        con.execute(
            "UPDATE ledger_meta SET value=? WHERE key='head_seq'", (str(seq),)
        )
        con.execute(
            "UPDATE ledger_meta SET value=? WHERE key='head_sha256'", (chain_sha256,)
        )
        return chain_sha256

    def record_source(
        self,
        source_path: str,
        *,
        symbol: str,
        minutes: int,
        bars: Iterable[Bar],
        source_kind: str = "OWNER_CSV",
        observed_ns: int | None = None,
    ) -> dict:
        """Record an observed source batch before canonical-history mutation.

        The batch identity excludes path and arrival time so re-processing the exact
        same bytes for the same stream/source kind is idempotent.
        """
        rows = list(bars)
        source_hash = file_sha256(source_path)
        batch_id = _canonical_hash(
            {
                "source_sha256": source_hash,
                "source_kind": source_kind,
                "symbol": str(symbol).upper(),
                "minutes": int(minutes),
            }
        )
        seen_ns = int(time.time_ns() if observed_ns is None else observed_ns)
        source_abs = os.path.abspath(source_path)
        inserted = 0
        future = next((bar for bar in rows if int(bar.ts) > seen_ns), None)
        if future is not None:
            raise ValueError(
                "source contains a bar timestamp later than its observation time: "
                f"{int(future.ts)} > {seen_ns}"
            )

        integrity = self.verify_chain()
        if integrity["status"] == "INVALID":
            detail = "; ".join(integrity.get("errors") or ["unknown chain error"])
            raise ValueError(f"market-data vintage ledger failed integrity check: {detail}")

        with closing(self._connect()) as con, con:
            exists = con.execute(
                "SELECT 1 FROM ingest_batches WHERE batch_id=?",
                (batch_id,),
            ).fetchone()
            if exists:
                batch_chain = con.execute(
                    "SELECT chain_sha256 FROM ledger_chain WHERE entity_kind='BATCH' AND entity_id=?",
                    (batch_id,),
                ).fetchone()
                return {
                    "batch_id": batch_id,
                    "source_sha256": source_hash,
                    "observations_inserted": 0,
                    "duplicate_batch": True,
                    "chain_sha256": None if batch_chain is None else str(batch_chain[0]),
                }

            con.execute(
                """
                INSERT INTO ingest_batches(
                    batch_id, observed_ns, source_sha256, source_kind,
                    source_path, symbol, minutes, row_count
                ) VALUES (?,?,?,?,?,?,?,?)
                """,
                (
                    batch_id,
                    seen_ns,
                    source_hash,
                    source_kind,
                    source_abs,
                    str(symbol).upper(),
                    int(minutes),
                    len(rows),
                ),
            )
            batch_chain = self._append_chain(
                con,
                entity_kind="BATCH",
                entity_id=batch_id,
                payload=self._batch_payload(
                    batch_id=batch_id, observed_ns=seen_ns, source_sha256=source_hash,
                    source_kind=source_kind, source_path=source_abs,
                    symbol=str(symbol).upper(), minutes=int(minutes), row_count=len(rows),
                ),
                recorded_ns=seen_ns,
            )
            for bar in rows:
                value_hash = self._value_hash(bar)
                prior = con.execute(
                    """
                    SELECT o.observation_id, o.value_sha256
                    FROM bar_observations o
                    LEFT JOIN ledger_chain lc
                      ON lc.entity_kind='OBSERVATION' AND lc.entity_id=o.observation_id
                    WHERE o.symbol=? AND o.minutes=? AND o.event_ts=?
                    ORDER BY o.observed_ns DESC, COALESCE(lc.seq, 0) DESC, o.rowid DESC
                    LIMIT 1
                    """,
                    (str(symbol).upper(), int(minutes), int(bar.ts)),
                ).fetchone()
                if prior is None:
                    disposition = "FIRST_CAPTURED"
                    supersedes = None
                elif prior[1] == value_hash:
                    disposition = "SAME_AS_PRIOR"
                    supersedes = prior[0]
                else:
                    disposition = "REVISION"
                    supersedes = prior[0]

                observation_id = _canonical_hash(
                    {
                        "batch_id": batch_id,
                        "event_ts": int(bar.ts),
                    }
                )
                con.execute(
                    """
                    INSERT INTO bar_observations(
                        observation_id, batch_id, symbol, minutes, event_ts,
                        observed_ns, disposition, value_sha256,
                        open, high, low, close, volume, supersedes_observation_id
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        observation_id,
                        batch_id,
                        str(symbol).upper(),
                        int(minutes),
                        int(bar.ts),
                        seen_ns,
                        disposition,
                        value_hash,
                        float(bar.o),
                        float(bar.h),
                        float(bar.l),
                        float(bar.c),
                        float(bar.v),
                        supersedes,
                    ),
                )
                self._append_chain(
                    con,
                    entity_kind="OBSERVATION",
                    entity_id=observation_id,
                    payload=self._observation_payload(
                        observation_id=observation_id, batch_id=batch_id,
                        symbol=str(symbol).upper(), minutes=int(minutes),
                        event_ts=int(bar.ts), observed_ns=seen_ns,
                        disposition=disposition, value_sha256=value_hash,
                        open_=float(bar.o), high=float(bar.h), low=float(bar.l),
                        close=float(bar.c), volume=float(bar.v),
                        supersedes_observation_id=supersedes,
                    ),
                    recorded_ns=seen_ns,
                )
                inserted += 1

        return {
            "batch_id": batch_id,
            "source_sha256": source_hash,
            "observations_inserted": inserted,
            "duplicate_batch": False,
            "chain_sha256": batch_chain,
        }

    def verify_chain(self) -> dict:
        """Recompute the append-only hash chain and every referenced entity.

        This proves that the current SQLite rows agree with the recorded chain. It
        does not prove that an external attacker did not replace the whole database,
        and it does not prove venue publication or trading authority.
        """
        with closing(self._connect()) as con:
            return self._verify_connection(con, self.path)

    @classmethod
    def _verify_connection(cls, con: sqlite3.Connection, path: str) -> dict:
        errors: list[str] = []
        batches = {
            str(row[0]): row
            for row in con.execute(
                "SELECT batch_id, observed_ns, source_sha256, source_kind, "
                "source_path, symbol, minutes, row_count FROM ingest_batches"
            )
        }
        observations = {
            str(row[0]): row
            for row in con.execute(
                "SELECT observation_id, batch_id, symbol, minutes, event_ts, "
                "observed_ns, disposition, value_sha256, open, high, low, close, "
                "volume, supersedes_observation_id FROM bar_observations"
            )
        }
        chain = list(
            con.execute(
                "SELECT seq, entity_kind, entity_id, payload_sha256, "
                "prev_chain_sha256, chain_sha256, recorded_ns "
                "FROM ledger_chain ORDER BY seq"
            )
        )
        legacy = {
            (str(kind), str(entity_id))
            for kind, entity_id in con.execute(
                "SELECT entity_kind, entity_id FROM legacy_entities"
            )
        }
        meta = {str(key): value for key, value in con.execute("SELECT key, value FROM ledger_meta")}

        chained: set[tuple[str, str]] = set()
        previous_chain = None
        for expected_seq, row in enumerate(chain, start=1):
            seq, kind, entity_id, payload_sha256, prev, chain_sha256, recorded_ns = row
            key = (str(kind), str(entity_id))
            if int(seq) != expected_seq:
                errors.append(f"chain sequence gap: expected {expected_seq}, got {seq}")
            if (prev is None) != (expected_seq == 1):
                errors.append(f"chain row {seq}: invalid first/later predecessor")
            elif prev != previous_chain:
                errors.append(f"chain row {seq}: predecessor digest mismatch")
            if key in chained:
                errors.append(f"chain row {seq}: duplicate entity reference {key[0]}:{key[1]}")
            chained.add(key)

            payload = None
            if kind == "BATCH":
                source = batches.get(str(entity_id))
                if source is not None:
                    payload = cls._batch_payload(
                        batch_id=str(source[0]), observed_ns=int(source[1]),
                        source_sha256=str(source[2]), source_kind=str(source[3]),
                        source_path=str(source[4]), symbol=str(source[5]),
                        minutes=int(source[6]), row_count=int(source[7]),
                    )
            elif kind == "OBSERVATION":
                source = observations.get(str(entity_id))
                if source is not None:
                    payload = cls._observation_payload(
                        observation_id=str(source[0]), batch_id=str(source[1]),
                        symbol=str(source[2]), minutes=int(source[3]),
                        event_ts=int(source[4]), observed_ns=int(source[5]),
                        disposition=str(source[6]), value_sha256=str(source[7]),
                        open_=float(source[8]), high=float(source[9]),
                        low=float(source[10]), close=float(source[11]),
                        volume=float(source[12]),
                        supersedes_observation_id=source[13],
                    )
            else:
                errors.append(f"chain row {seq}: unknown entity kind {kind!r}")

            if payload is None:
                errors.append(f"chain row {seq}: referenced {kind}:{entity_id} is missing")
            elif _canonical_hash(payload) != payload_sha256:
                errors.append(f"chain row {seq}: {kind}:{entity_id} payload digest mismatch")

            expected_chain = _canonical_hash(
                {
                    "seq": int(seq),
                    "entity_kind": str(kind),
                    "entity_id": str(entity_id),
                    "payload_sha256": str(payload_sha256),
                    "prev_chain_sha256": prev,
                    "recorded_ns": int(recorded_ns),
                }
            )
            if expected_chain != chain_sha256:
                errors.append(f"chain row {seq}: chain digest mismatch")
            previous_chain = str(chain_sha256)

        head_seq_text = meta.get("head_seq")
        head_sha = meta.get("head_sha256")
        if head_seq_text is None:
            errors.append("chain head marker is missing")
        else:
            try:
                head_seq = int(head_seq_text)
            except (TypeError, ValueError):
                errors.append("chain head sequence is invalid")
            else:
                if head_seq != len(chain):
                    errors.append(
                        f"chain head records {head_seq} entries but {len(chain)} remain"
                    )
                if previous_chain != head_sha:
                    errors.append("chain head digest does not match the last remaining entry")

        legacy_count = 0
        for kind, rows in (("BATCH", batches), ("OBSERVATION", observations)):
            for entity_id in rows:
                if (kind, str(entity_id)) in chained:
                    continue
                if (kind, str(entity_id)) in legacy:
                    legacy_count += 1
                else:
                    errors.append(f"unchained {kind}:{entity_id} was recorded after the chain began")

        if errors:
            status = "INVALID"
        elif not chain and not batches and not observations:
            status = "EMPTY"
        elif legacy_count:
            status = "UNVERIFIED_LEGACY"
        else:
            status = "VALID"
        return {
            "status": status,
            "ledger_path": path,
            "chain_entries": len(chain),
            "batch_count": len(batches),
            "observation_count": len(observations),
            "legacy_unchained": legacy_count,
            "last_chain_sha256": previous_chain,
            "recorded_head_sha256": head_sha,
            "errors": errors,
            "note": (
                "Append-only chain integrity only; this does not prove venue "
                "publication, entitlement, or execution authority."
            ),
        }
