"""Persistent research-attempt ledger and the search-adjusted gate that reads it.

The S3 contract in ``docs/icarus/research/ATTEMPT_LEDGER.md`` says every trial,
including failures and abandoned parameter families, must be counted before any
multiple-testing correction; a correction computed only over surviving winners is
not a correction.  This module is the code side of that contract:

* ``record_attempt`` appends one trial's identity and per-period track-record
  Sharpe to a sealed JSONL ledger, idempotently (re-recording the same identity
  returns the existing row instead of counting the trial twice);
* ``load_attempts`` verifies every row's own digest, the previous-row chain and
  the identity digest before returning rows;
* ``multiple_testing_gate`` validates its return matrix against the prospective
  family *before* it writes anything, then computes the Deflated Sharpe Ratio
  over the whole recorded family, the CSCV probability of backtest overfitting
  and a seeded bootstrap interval for the candidate.

The ledger is local and unauthenticated.  Sealing detects edits and reordering
inside the recorded prefix; it cannot stop truncation to an older valid prefix,
so an external witness is still required for that.  Nothing here promotes a
strategy, grants execution or broker authority, or replaces the receipt-based
qualification gates; the result is research evidence only.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

from .multiple_testing import (
    MultipleTestingError,
    bootstrap_sharpe_interval,
    deflated_sharpe_ratio,
    probability_of_backtest_overfitting,
    sharpe_ratio,
)

__all__ = [
    "AttemptLedgerError",
    "GATE_RECEIPT_RELATIVE",
    "LEDGER_RELATIVE",
    "load_attempts",
    "load_gate_receipts",
    "multiple_testing_gate",
    "record_attempt",
    "verify_gate_receipt",
]

SCHEMA_VERSION = "icarus-research-attempt-v1"
GATE_CHECK_KEYS = frozenset({
    "at_least_two_family_trials",
    "dsr_at_least_min",
    "pbo_at_most_max",
    "bootstrap_defined",
})
GATE_RECEIPT_SCHEMA = "icarus-multiple-testing-gate-receipt-v1"
LEDGER_RELATIVE = os.path.join("audit", "research_attempts.jsonl")
GATE_RECEIPT_RELATIVE = os.path.join("audit", "research_gate_receipts.jsonl")
_GENESIS = "0" * 64
_AUTHORITY = "research_attempt_log_only"
_LOCK = threading.Lock()

# Identity is the row body minus structural fields.  Deriving it from the row
# itself means a new evidence field is covered automatically, and the timestamp is
# excluded so a retry after a crash is idempotent.
_NON_IDENTITY_FIELDS = frozenset({"attempt_id", "prev_sha256", "authority", "row_sha256", "recorded_at"})


class AttemptLedgerError(ValueError):
    """Raised when an attempt cannot be recorded without inventing evidence."""


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _ledger_path(base_dir: str | os.PathLike[str]) -> Path:
    return Path(base_dir) / LEDGER_RELATIVE


def _text(value: Any, name: str, limit: int = 240, *, required: bool = True) -> str:
    if value is None or value == "":
        if required:
            raise AttemptLedgerError(f"{name} is required")
        return ""
    if not isinstance(value, str):
        raise AttemptLedgerError(f"{name} must be a string")
    out = value.strip()
    if required and not out:
        raise AttemptLedgerError(f"{name} is required")
    if len(out) > limit:
        raise AttemptLedgerError(f"{name} exceeds {limit} characters")
    return out


def _timestamp(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AttemptLedgerError(f"{name} is required")
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise AttemptLedgerError(f"{name} must be ISO-8601") from exc
    if moment.tzinfo is None:
        raise AttemptLedgerError(f"{name} must include a timezone")
    moment = moment.astimezone(timezone.utc)
    if moment > datetime.now(timezone.utc):
        raise AttemptLedgerError(f"{name} cannot be in the future")
    return moment.isoformat().replace("+00:00", "Z")


def _returns(values: Iterable[float]) -> list[float]:
    try:
        out = [float(value) for value in values]
    except (TypeError, ValueError) as exc:
        raise AttemptLedgerError("returns must be a numeric sequence") from exc
    if any(not math.isfinite(value) for value in out):
        raise AttemptLedgerError("returns contain a non-finite value")
    try:
        sharpe_ratio(out)
    except MultipleTestingError as exc:
        raise AttemptLedgerError(str(exc)) from exc
    return out


def _returns_digest(values: Sequence[float]) -> str:
    return hashlib.sha256(_canonical([float(value) for value in values])).hexdigest()


def _links(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)) or len(value) > 16:
        raise AttemptLedgerError("links must be a list of at most 16 strings")
    return [_text(item, "link", 180) for item in value]


def _identity(row: Mapping[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in row.items() if name not in _NON_IDENTITY_FIELDS}


def _seal(row: Mapping[str, Any], previous: str) -> dict[str, Any]:
    sealed = {**row, "prev_sha256": previous, "authority": _AUTHORITY}
    sealed["row_sha256"] = _digest(sealed)
    return sealed


def _read_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise AttemptLedgerError(f"research attempt ledger is unreadable: {exc}") from exc
    rows: list[dict[str, Any]] = []
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise AttemptLedgerError(f"research attempt ledger line {number} is not JSON") from exc
        if not isinstance(row, dict) or row.get("schema_version") != SCHEMA_VERSION:
            raise AttemptLedgerError(f"research attempt ledger line {number} has an unknown schema")
        rows.append(row)
    return rows


@contextmanager
def _ledger_lock(path: Path):
    """Serialize read-verify-append across processes where the OS supports it.

    ``fcntl`` is POSIX; elsewhere the process-local lock still keeps threads
    apart, and a single-writer process is the supported deployment.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import fcntl
    except ImportError:  # pragma: no cover - Windows only
        with _LOCK:
            yield
        return
    with open(path.with_name(path.name + ".lock"), "a+b") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _append(path: Path, row: Mapping[str, Any]) -> None:
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def load_attempts(base_dir: str | os.PathLike[str], *, hypothesis_id: Optional[str] = None) -> dict[str, Any]:
    """Load the ledger and verify each row's seal, chain link and identity digest.

    ``chain_ok`` False means the recorded prefix was edited, reordered, has a row
    whose fields changed after the fact, or contains an unreadable line; rows
    after the first bad one are not returned, and a malformed line returns no
    rows plus an ``error`` string.  Reads are not locked: a reader racing a
    concurrent append can see a torn tail and must treat ``chain_ok`` False as
    retryable in that case.  Truncation to an older prefix is invisible to a local ledger
    and is not claimed to be detected.
    """
    path = _ledger_path(base_dir)
    try:
        rows = _read_rows(path)
    except AttemptLedgerError as exc:
        # A malformed line is a damaged ledger, not a programming error: report
        # it through the same chain_ok contract every caller already checks.
        return {"attempts": [], "chain_ok": False, "broken_at": 0, "error": str(exc)}
    previous = _GENESIS
    broken_at: Optional[int] = None
    for index, row in enumerate(rows):
        stored = row.get("row_sha256")
        body = {name: value for name, value in row.items() if name != "row_sha256"}
        try:
            intact = (
                isinstance(stored, str)
                and stored == _digest(body)
                and row.get("prev_sha256") == previous
                and isinstance(row.get("attempt_id"), str)
                and row.get("attempt_id") == _digest(_identity(row))
            )
        except (TypeError, ValueError):
            intact = False
        if not intact:
            broken_at = index
            break
        previous = stored
    if broken_at is not None:
        rows = rows[:broken_at]
    wanted = _text(hypothesis_id, "hypothesis_id", required=False).lower() if hypothesis_id else ""
    if wanted:
        rows = [row for row in rows if str(row.get("hypothesis_id") or "").lower() == wanted]
    return {"attempts": rows, "chain_ok": broken_at is None, "broken_at": broken_at}


def _build_attempt(
    *,
    hypothesis_id: str,
    family: str,
    returns: Iterable[float],
    market: Optional[str] = None,
    sample_horizon: Optional[str] = None,
    data_revision: Optional[str] = None,
    estimator: Optional[str] = None,
    outcome: str = "completed",
    failure_reason: Optional[str] = None,
    oos_status: str = "untouched_holdout",
    cost_model: Optional[str] = None,
    links: Any = None,
    recorded_at: Optional[str] = None,
) -> dict[str, Any]:
    """Validate and normalize one attempt without touching the ledger."""
    values = _returns(returns)
    moment = _timestamp(recorded_at, "recorded_at") if recorded_at else datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    body = {
        "schema_version": SCHEMA_VERSION,
        "hypothesis_id": _text(hypothesis_id, "hypothesis_id", 120).upper(),
        "family": _text(family, "family", 120).upper(),
        "market": _text(market, "market", 120, required=False),
        "sample_horizon": _text(sample_horizon, "sample_horizon", 120, required=False),
        "data_revision": _text(data_revision, "data_revision", 180, required=False),
        "estimator": _text(estimator, "estimator", 180, required=False),
        "outcome": _text(outcome, "outcome", 80),
        "failure_reason": _text(failure_reason, "failure_reason", 400, required=False),
        "oos_status": _text(oos_status, "oos_status", 120),
        "cost_model": _text(cost_model, "cost_model", 240, required=False),
        "links": _links(links),
        "returns_sha256": _returns_digest(values),
        "observations": len(values),
        "sharpe_per_period": sharpe_ratio(values),
        "recorded_at": moment,
    }
    return {"attempt_id": _digest(_identity(body)), **body}


def _submit(base_dir: str | os.PathLike[str], row: Mapping[str, Any], validate=None) -> dict[str, Any]:
    """One locked read-verify(-validate)-append path for every caller.

    ``validate`` receives the prospective family (existing rows in ledger order,
    plus the candidate when it is new) and runs *before* any append, so a caller
    that rejects its own evidence cannot mutate the trial universe.
    """
    path = _ledger_path(base_dir)
    with _ledger_lock(path):
        loaded = load_attempts(base_dir)
        if not loaded["chain_ok"]:
            raise AttemptLedgerError(
                f"research attempt ledger chain is broken at row {loaded['broken_at']}; "
                "repair or restore it instead of appending over corruption"
            )
        rows = loaded["attempts"]
        existing = next((item for item in rows if item.get("attempt_id") == row["attempt_id"]), None)
        if existing is None:
            clash = next((item for item in rows if item.get("hypothesis_id") == row["hypothesis_id"]), None)
            if clash is not None:
                raise AttemptLedgerError(
                    f"hypothesis_id {row['hypothesis_id']!r} is already recorded with a different "
                    "identity; use a new attempt id for a distinct trial"
                )
        family_existing = [item for item in rows if item.get("family") == row["family"]]
        family_rows = family_existing if existing is not None else family_existing + [row]
        if validate is not None:
            validate(family_rows)
        created = False
        if existing is None:
            existing = _seal(row, rows[-1]["row_sha256"] if rows else _GENESIS)
            _append(path, existing)
            rows = rows + [existing]
            family_rows = family_existing + [existing]
            created = True
        return {
            "attempt": existing,
            "created": created,
            "attempts": len(rows),
            "family_rows": family_rows,
        }


def record_attempt(
    base_dir: str | os.PathLike[str],
    *,
    hypothesis_id: str,
    family: str,
    returns: Iterable[float],
    market: Optional[str] = None,
    sample_horizon: Optional[str] = None,
    data_revision: Optional[str] = None,
    estimator: Optional[str] = None,
    outcome: str = "completed",
    failure_reason: Optional[str] = None,
    oos_status: str = "untouched_holdout",
    cost_model: Optional[str] = None,
    links: Any = None,
    recorded_at: Optional[str] = None,
) -> dict[str, Any]:
    """Append one research trial, or return the existing row for the same identity."""
    row = _build_attempt(
        hypothesis_id=hypothesis_id, family=family, returns=returns, market=market,
        sample_horizon=sample_horizon, data_revision=data_revision, estimator=estimator,
        outcome=outcome, failure_reason=failure_reason, oos_status=oos_status,
        cost_model=cost_model, links=links, recorded_at=recorded_at,
    )
    result = _submit(base_dir, row)
    return {"attempt": result["attempt"], "created": result["created"], "attempts": result["attempts"]}


def _gate_receipt_path(base_dir: str | os.PathLike[str]) -> Path:
    return Path(base_dir) / GATE_RECEIPT_RELATIVE


def _candidate_identity(
    candidate_id: Optional[str],
    source_repo: Optional[str],
    source_commit: Optional[str],
) -> Optional[dict[str, str]]:
    """All-or-none candidate binding for a gate receipt; absent means unbound."""
    supplied = (candidate_id, source_repo, source_commit)
    if all(value is None or value == "" for value in supplied):
        return None
    if any(value is None or value == "" for value in supplied):
        raise AttemptLedgerError(
            "candidate_id, candidate_source_repo and candidate_source_commit must be supplied together"
        )
    cid = _text(candidate_id, "candidate_id", 180)
    repo = _text(source_repo, "candidate_source_repo", 180)
    if "/" not in repo:
        raise AttemptLedgerError("candidate_source_repo must be owner/repository")
    commit = _text(source_commit, "candidate_source_commit", 40).lower()
    if len(commit) != 40 or any(ch not in "0123456789abcdef" for ch in commit):
        raise AttemptLedgerError("candidate_source_commit must be an exact 40-character Git SHA")
    return {
        "candidate_id": cid,
        "candidate_source_repo": repo,
        "candidate_source_commit": commit,
    }


def _result_digest(result: Mapping[str, Any]) -> str:
    return _digest({name: value for name, value in result.items() if name != "receipt_sha256"})


def _append_gate_receipt(base_dir: str | os.PathLike[str], result: Mapping[str, Any]) -> dict[str, Any]:
    """Seal one gate outcome so a qualification receipt can cite it later."""
    path = _gate_receipt_path(base_dir)
    with _ledger_lock(path):
        rows = _read_gate_receipts(path)
        row = {
            "schema_version": GATE_RECEIPT_SCHEMA,
            "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "result": dict(result),
            "prev_sha256": rows[-1]["row_sha256"] if rows else _GENESIS,
        }
        row["row_sha256"] = _digest(row)
        _append(path, row)
    return row


def _read_gate_receipts(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise AttemptLedgerError(f"research gate receipt storage is unreadable: {exc}") from exc
    rows: list[dict[str, Any]] = []
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise AttemptLedgerError(f"research gate receipt line {number} is not JSON") from exc
        if not isinstance(row, dict) or row.get("schema_version") != GATE_RECEIPT_SCHEMA:
            raise AttemptLedgerError(f"research gate receipt line {number} has an unknown schema")
        result = row.get("result")
        if not isinstance(result, Mapping):
            raise AttemptLedgerError(f"research gate receipt line {number} has no result object")
        try:
            body = {name: value for name, value in row.items() if name != "row_sha256"}
            seal_ok = row.get("row_sha256") == _digest(body)
            result_ok = result.get("receipt_sha256") == _result_digest(result)
        except (TypeError, ValueError) as exc:
            raise AttemptLedgerError(
                f"research gate receipt line {number} could not be verified: {exc}"
            ) from exc
        if row.get("prev_sha256") != (rows[-1]["row_sha256"] if rows else _GENESIS):
            raise AttemptLedgerError(f"research gate receipt line {number} breaks the chain")
        if not seal_ok:
            raise AttemptLedgerError(f"research gate receipt line {number} failed its seal")
        if not result_ok:
            raise AttemptLedgerError(f"research gate receipt line {number} failed its result digest")
        rows.append(row)
    return rows


def load_gate_receipts(base_dir: str | os.PathLike[str]) -> dict[str, Any]:
    """Read the sealed gate-receipt chain; damage is reported, never hidden."""
    path = _gate_receipt_path(base_dir)
    try:
        rows = _read_gate_receipts(path)
    except AttemptLedgerError as exc:
        return {"receipts": [], "chain_ok": False, "error": str(exc)}
    return {"receipts": rows, "chain_ok": True, "error": None}


def verify_gate_receipt(
    base_dir: str | os.PathLike[str],
    evidence_sha256: str,
    *,
    candidate_id: str,
    candidate_source_repo: str,
    candidate_source_commit: str,
) -> dict[str, Any]:
    """Prove that a passing, candidate-bound gate ran over the *current* family.

    The receipt must be sealed, eligible, bound to exactly this candidate
    revision, and its recorded trial universe must still match the ledger: a new
    attempt in the family invalidates the earlier correction instead of silently
    leaving a stale pass in place.
    """
    digest = _text(evidence_sha256, "evidence_hash", 64).lower()
    if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
        raise AttemptLedgerError("evidence_hash must be an exact 64-character hex digest")
    identity = _candidate_identity(candidate_id, candidate_source_repo, candidate_source_commit)
    assert identity is not None
    rows = _read_gate_receipts(_gate_receipt_path(base_dir))
    receipt = next(
        (
            row for row in rows
            if row["result"].get("receipt_sha256") == digest
            and row["result"].get("candidate") == identity
        ),
        None,
    )
    if receipt is None:
        raise AttemptLedgerError(
            "no sealed, candidate-bound multiple-testing gate receipt matches this evidence hash"
        )
    result = receipt["result"]
    if result.get("eligible_for_research_influence") is not True:
        raise AttemptLedgerError("the cited gate receipt did not pass the multiple-testing gate")
    checks = result.get("checks")
    if (
        not isinstance(checks, Mapping)
        or set(checks) != GATE_CHECK_KEYS
        or not all(value is True for value in checks.values())
    ):
        raise AttemptLedgerError("the cited gate receipt has an incomplete check set")
    if (
        result.get("execution_authorized") is not False
        or result.get("production_decision_authorized") is not False
        or result.get("broker_authority") is not False
    ):
        raise AttemptLedgerError("the cited gate receipt carries authority it may not carry")

    loaded = load_attempts(base_dir)
    if not loaded["chain_ok"]:
        raise AttemptLedgerError("the research attempt ledger is damaged; the cited gate cannot be current")
    family = str(result.get("family") or "")
    family_rows = [row for row in loaded["attempts"] if row.get("family") == family]
    evidence = result.get("evidence") if isinstance(result.get("evidence"), Mapping) else {}
    if not family or len(family_rows) != evidence.get("family_trials"):
        raise AttemptLedgerError(
            "the trial family changed after this gate receipt; re-run the gate over the current family"
        )
    universe = _digest([row["attempt_id"] for row in family_rows])
    if universe != evidence.get("trial_universe_sha256"):
        raise AttemptLedgerError(
            "the trial-universe digest changed after this gate receipt; re-run the gate"
        )
    return receipt


def _partition_count(value: Optional[int], length: int) -> int:
    """Explicit CSCV block count, or the largest even divisor <= 16 the record allows."""
    if value is not None:
        return value
    candidates = [p for p in range(4, min(17, length), 2) if length % p == 0]
    return max(candidates) if candidates else 4


def _threshold(value: Any, name: str, *, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise AttemptLedgerError(f"{name} must be a finite number")
    if not low <= float(value) <= high:
        raise AttemptLedgerError(f"{name} must be between {low} and {high}")
    return float(value)


def multiple_testing_gate(
    base_dir: str | os.PathLike[str],
    *,
    hypothesis_id: str,
    family: str,
    returns: Iterable[float],
    trial_returns: Optional[Sequence[Sequence[float]]] = None,
    min_dsr: float = 0.95,
    max_pbo: float = 0.5,
    partitions: Optional[int] = None,
    n_boot: int = 2000,
    seed: int = 0,
    candidate_id: Optional[str] = None,
    candidate_source_repo: Optional[str] = None,
    candidate_source_commit: Optional[str] = None,
    **metadata: Any,
) -> dict[str, Any]:
    """Record the candidate and report search-adjusted evidence for its family.

    ``trial_returns`` must list every family track record in ledger order; the
    candidate may already be recorded (an idempotent re-run) or be the new final
    row.  Every series is hash-checked against its ledger row, and the matrix is
    validated *before* the candidate is appended, so a rejected call cannot
    inflate the trial universe.  Thresholds are caller policy defaults, not
    values derived from the data.  A check that cannot be computed is False.
    """
    candidate = _returns(returns)
    identity = _candidate_identity(candidate_id, candidate_source_repo, candidate_source_commit)
    dsr_floor = _threshold(min_dsr, "min_dsr", low=0.0, high=1.0)
    pbo_ceiling = _threshold(max_pbo, "max_pbo", low=0.0, high=1.0)
    if partitions is not None and (type(partitions) is not int or partitions < 4 or partitions % 2):
        raise AttemptLedgerError("partitions must be an even integer >= 4")
    if type(n_boot) is not int or n_boot < 100:
        raise AttemptLedgerError("n_boot must be an integer >= 100")
    if type(seed) is not int:
        raise AttemptLedgerError("seed must be an integer")
    allowed = {"market", "sample_horizon", "data_revision", "estimator", "outcome",
               "failure_reason", "oos_status", "cost_model", "links", "recorded_at"}
    unknown = set(metadata) - allowed
    if unknown:
        raise AttemptLedgerError(f"unknown attempt fields {sorted(unknown)}")

    row = _build_attempt(hypothesis_id=hypothesis_id, family=family, returns=candidate, **metadata)
    matrix: Optional[list[list[float]]] = None

    def _check(family_rows) -> None:
        nonlocal matrix
        if trial_returns is None:
            return
        matrix = [_returns(series) for series in trial_returns]
        if len(matrix) != len(family_rows):
            raise AttemptLedgerError(
                f"trial_returns has {len(matrix)} series but the family records {len(family_rows)} trials"
            )
        for recorded_row, series in zip(family_rows, matrix):
            if _returns_digest(series) != recorded_row.get("returns_sha256"):
                raise AttemptLedgerError(
                    f"trial_returns series for {recorded_row.get('hypothesis_id')!r} "
                    "does not match the recorded track record"
                )

    chosen_partitions = _partition_count(partitions, len(candidate))
    submitted = _submit(base_dir, row, _check)
    existing = submitted["attempt"]
    created = submitted["created"]
    family_rows = submitted["family_rows"]

    checks: dict[str, bool] = {
        "at_least_two_family_trials": len(family_rows) >= 2,
        "dsr_at_least_min": False,
        "pbo_at_most_max": False,
        "bootstrap_defined": False,
    }
    evidence: dict[str, Any] = {
        "candidate_attempt": existing["attempt_id"],
        "candidate_recorded": created,
        "family_trials": len(family_rows),
        "ledger_trials": submitted["attempts"],
        "trial_universe_sha256": _digest([item["attempt_id"] for item in family_rows]),
    }

    if checks["at_least_two_family_trials"]:
        sharpes = [float(item["sharpe_per_period"]) for item in family_rows]
        try:
            dsr = deflated_sharpe_ratio(candidate, trials=len(sharpes), trial_sharpes=sharpes)
        except MultipleTestingError as exc:
            evidence["dsr_error"] = str(exc)
        else:
            evidence["deflated_sharpe"] = dsr
            checks["dsr_at_least_min"] = dsr["deflated_sharpe_ratio"] >= dsr_floor

    if matrix is None:
        evidence["pbo_error"] = "trial_returns were not supplied; the ranking cannot be tested out of sample"
    else:
        try:
            pbo = probability_of_backtest_overfitting(matrix, partitions=chosen_partitions)
        except MultipleTestingError as exc:
            evidence["pbo_error"] = str(exc)
        else:
            evidence["pbo"] = pbo
            checks["pbo_at_most_max"] = pbo["pbo"] <= pbo_ceiling

    try:
        bootstrap = bootstrap_sharpe_interval(candidate, n_boot=n_boot, seed=seed)
    except MultipleTestingError as exc:
        evidence["bootstrap_error"] = str(exc)
    else:
        evidence["bootstrap"] = bootstrap
        checks["bootstrap_defined"] = True

    result = {
        "schema_version": "icarus-multiple-testing-gate-v1",
        "hypothesis_id": existing["hypothesis_id"],
        "family": existing["family"],
        "eligible_for_research_influence": all(checks.values()),
        "checks": checks,
        "thresholds": {"min_dsr": dsr_floor, "max_pbo": pbo_ceiling, "partitions": chosen_partitions},
        "evidence": evidence,
        "policy": (
            "Thresholds are caller policy defaults. A pass may increase shadow/research "
            "influence only; it never authorizes a production decision, execution or broker access."
        ),
        "authority": "advisory_research_evidence_only",
        "execution_authorized": False,
        "production_decision_authorized": False,
        "broker_authority": False,
    }
    if identity is not None:
        result["candidate"] = identity
        result["receipt_sha256"] = _result_digest(result)
        _append_gate_receipt(base_dir, result)
    return result
