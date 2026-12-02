# Claude (Opus 5.5) — 2026-09-27. Holdout-consumption ledger. A terminal interval one study has scored cannot
# be presented as untouched evidence for a different study. Any doubt fails closed.
from __future__ import annotations
import math, os, sqlite3
from datetime import datetime, timezone
from pathlib import Path
NEW, REPLAY, OVERLAP = "NEW", "REPLAY", "OVERLAP_SAME_STUDY"
REUSE, UNAVAILABLE = "BLOCKED_HOLDOUT_REUSE", "LEDGER_UNAVAILABLE"
SCORED = (NEW, REPLAY, OVERLAP)      # the holdout may be scored; only NEW and REPLAY can qualify

# slot: each model slot answers its own question, so slots keep separate claims on the same interval.
_SCHEMA = """CREATE TABLE IF NOT EXISTS holdout (
    slot TEXT NOT NULL, symbol TEXT NOT NULL, family TEXT NOT NULL, hold_start REAL NOT NULL,
    hold_end REAL NOT NULL, rows_sha256 TEXT NOT NULL, study_sha256 TEXT NOT NULL, n_hold INTEGER NOT NULL,
    first_seen_utc TEXT NOT NULL, study_start REAL, observed_end REAL,
    PRIMARY KEY (slot, symbol, family, hold_start, hold_end, rows_sha256, study_sha256))"""

def canonical() -> Path:
    """The one ledger every trainer claims in and every validator trusts: $ICARUS_LEDGER, else
    ~/.icarus/holdout_ledger.sqlite3. A path relative to the working directory let a run from another folder or
    worktree start a fresh ledger and call a spent holdout NEW."""
    env = os.environ.get("ICARUS_LEDGER", "").strip()
    if env and not Path(env).is_absolute():
        raise ValueError(f"ICARUS_LEDGER must be an absolute path, got {env!r}")
    return (Path(env) if env else Path.home() / ".icarus" / "holdout_ledger.sqlite3").resolve()

def _finite(value, name):
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a finite number") from None
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return value

def label_horizon(rows):
    """Latest provable label availability, or None if any row lacks a finite witness.

    A missing terminal witness is not evidence that the label resolved at the
    last decision timestamp. Returning None keeps the ledger from asserting a
    narrower outcome window than the rows prove.
    """
    latest = None
    for row in rows:
        value = row.get("label_available_ts")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return None
        value = float(value)
        latest = value if latest is None else max(latest, value)
    return latest

def _migrate(db):
    """Add containment columns without inventing a horizon for legacy claims."""
    columns = {row[1] for row in db.execute("PRAGMA table_info(holdout)").fetchall()}
    if "study_start" not in columns:
        db.execute("ALTER TABLE holdout ADD COLUMN study_start REAL")
    if "observed_end" not in columns:
        db.execute("ALTER TABLE holdout ADD COLUMN observed_end REAL")
    # Legacy rows stay NULL: their training start and outcome horizon were not
    # recorded, so a later different study cannot prove it is clean. The overlap
    # query treats NULL observed_end as unresolved and refuses.

def claim_holdout(path, symbol, family, start, end, rows_sha256, study_sha256, n_hold, slot="xgb", *,
                  study_start, observed_end):
    """Record the claim before the holdout is scored. Returns NEW, REPLAY, OVERLAP_SAME_STUDY,
    BLOCKED_HOLDOUT_REUSE (a different study already scored an overlapping interval, or its
    training span reaches an earlier study's outcome window) or LEDGER_UNAVAILABLE.

    ``study_start`` is the earliest decision row used by this study and is required.
    ``observed_end`` is the last time a holdout label is provably available; pass None
    when any holdout row lacks a witness. Unknown is not treated as resolved.
    """
    start = _finite(start, "holdout start")
    end = _finite(end, "holdout end")
    study_start = _finite(study_start, "study start")
    if observed_end is not None:
        observed_end = _finite(observed_end, "observed end")
    if end < start:
        raise ValueError("holdout end precedes holdout start")
    if study_start > start:
        raise ValueError("study start follows holdout start")
    if observed_end is not None and observed_end < end:
        raise ValueError("observed end precedes holdout end")
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(str(path), timeout=30, isolation_level=None)
        try:
            db.execute(_SCHEMA)
            db.execute("BEGIN IMMEDIATE")      # read-decide-write under one write lock: concurrent claims serialize
            try:
                _migrate(db)
                # A new study may neither re-score an earlier holdout nor train on the
                # rows whose labels that holdout consumed. An unknown horizon blocks a
                # later study: there is no point after which cleanliness is provable.
                seen = db.execute(
                    "SELECT hold_start, hold_end, rows_sha256, study_sha256, study_start, observed_end "
                    "FROM holdout WHERE slot = ? AND symbol = ? AND family = ? AND ("
                    "(hold_start <= ? AND ? <= COALESCE(observed_end, hold_end)) OR "
                    "(hold_start <= ? AND (observed_end IS NULL OR ? <= observed_end)))",
                    (slot, symbol, family, end, start, start, study_start)).fetchall()
                if any(row[3] != study_sha256 for row in seen):
                    status = REUSE
                elif (start, end, rows_sha256, study_sha256) in [row[:4] for row in seen]:
                    status = REPLAY
                    prior = next(row for row in seen if row[:4] == (start, end, rows_sha256, study_sha256))
                    stored_start = prior[4] if prior[4] is not None else study_start
                    # Never narrow a recorded horizon on replay; an unknown horizon stays
                    # unknown. A wider supplied horizon is retained for later claims.
                    stored_end = None if prior[5] is None or observed_end is None else max(prior[5], observed_end)
                    db.execute(
                        "UPDATE holdout SET study_start = ?, observed_end = ? WHERE slot = ? AND symbol = ? "
                        "AND family = ? AND hold_start = ? AND hold_end = ? AND rows_sha256 = ? AND study_sha256 = ?",
                        (min(stored_start, study_start), stored_end, slot, symbol, family, start, end,
                         rows_sha256, study_sha256))
                else:
                    db.execute(
                        "INSERT INTO holdout (slot, symbol, family, hold_start, hold_end, rows_sha256, "
                        "study_sha256, n_hold, first_seen_utc, study_start, observed_end) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (slot, symbol, family, start, end, rows_sha256, study_sha256, int(n_hold),
                         datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), study_start, observed_end))
                    status = OVERLAP if seen else NEW
                db.execute("COMMIT")
                return status
            except BaseException:
                db.execute("ROLLBACK")
                raise
        finally:
            db.close()
    except (sqlite3.Error, OSError, ValueError):
        return UNAVAILABLE

def holdout_recorded(path, symbol, family, start, end, rows_sha256, study_sha256, slot="xgb"):
    """True if exactly this claim is in the ledger, False if not, None if the ledger cannot be read."""
    try:
        path = Path(path)
        if not path.is_file():
            return None
        db = sqlite3.connect(str(path))      # a file: URI breaks on UNC shares; query_only keeps it read-only
        try:
            db.execute("PRAGMA query_only = ON")
            row = db.execute(
                "SELECT 1 FROM holdout WHERE slot = ? AND symbol = ? AND family = ? AND hold_start = ? "
                "AND hold_end = ? AND rows_sha256 = ? AND study_sha256 = ?",
                (slot, symbol, family, float(start), float(end), rows_sha256, study_sha256)).fetchone()
        finally:
            db.close()
    except (sqlite3.Error, OSError, ValueError, TypeError):
        return None
    return row is not None
