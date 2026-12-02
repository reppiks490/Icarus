"""Immutable gate receipts for rigorous ICARUS candidate qualification.

A receipt can prove or falsify one gate for one exact candidate source revision.
The store never mutates strategy state or grants production/execution authority.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

from .brain import REQUIRED_CANDIDATE_GATES


_ALLOWED = {
    "candidate_id",
    "candidate_source_repo",
    "candidate_source_commit",
    "gate",
    "passed",
    "verifier_id",
    "verifier_source_repo",
    "verifier_source_commit",
    "observed_at",
    "evidence_hash",
}


def _text(value: Any, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} is required")
    out = value.strip()
    if len(out) > limit:
        raise ValueError(f"{name} exceeds {limit} characters")
    return out


def _sha(value: Any, name: str, length: int) -> str:
    out = _text(value, name, length).lower()
    if len(out) != length or any(ch not in "0123456789abcdef" for ch in out):
        raise ValueError(f"{name} must be an exact {length}-character lowercase hex digest")
    return out


def _iso(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a timezone-aware ISO-8601 timestamp")
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as ex:
        raise ValueError(f"{name} must be a timezone-aware ISO-8601 timestamp") from ex
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    utc = dt.astimezone(timezone.utc)
    if utc > datetime.now(timezone.utc):
        raise ValueError(f"{name} cannot be in the future")
    return utc.isoformat().replace("+00:00", "Z")


def _semantic_hash(value: Mapping[str, Any]) -> str:
    raw = json.dumps(dict(value), sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_shadow_promotion_event(
    candidate: Mapping[str, Any],
    qualification: Mapping[str, Any],
) -> dict[str, Any]:
    """Build one deterministic qualified-shadow Brain event from exact receipts.

    This helper does not write the event. It proves that the durable candidate
    revision and receipt scope match, then returns an event suitable for
    record_brain_event(). The resulting event remains research/shadow-only.
    """
    if not isinstance(candidate, Mapping) or not isinstance(qualification, Mapping):
        raise ValueError("candidate and qualification must be objects")
    candidate_id = _text(candidate.get("candidate_id"), "candidate.candidate_id", 180)
    source_repo = _text(candidate.get("source_repo"), "candidate.source_repo", 180)
    source_commit = _sha(candidate.get("source_commit"), "candidate.source_commit", 40)
    if qualification.get("qualification_ready") is not True:
        blockers = qualification.get("blockers")
        detail = "; ".join(str(x) for x in blockers) if isinstance(blockers, list) else "qualification gates incomplete"
        raise ValueError("candidate is not qualification-ready: " + detail)
    if qualification.get("receipt_errors") not in (None, []):
        raise ValueError("qualification receipt integrity errors prevent promotion")
    if _text(qualification.get("candidate_id"), "qualification.candidate_id", 180) != candidate_id:
        raise ValueError("qualification candidate_id does not match candidate")
    q_repo = _text(qualification.get("candidate_source_repo"), "qualification.candidate_source_repo", 180)
    q_commit = _sha(qualification.get("candidate_source_commit"), "qualification.candidate_source_commit", 40)
    if (q_repo, q_commit) != (source_repo, source_commit):
        raise ValueError("qualification source revision does not match candidate")

    stage = _text(candidate.get("stage"), "candidate.stage", 40)
    if stage not in {"validated", "qualified_shadow"}:
        raise ValueError("candidate must be validated before qualified-shadow promotion")
    regimes = candidate.get("regimes")
    if not isinstance(regimes, list) or not regimes:
        raise ValueError("candidate regimes are required")
    metrics = candidate.get("metrics")
    if not isinstance(metrics, Mapping):
        raise ValueError("candidate metrics are required")
    validation = qualification.get("validation")
    required_gates = qualification.get("required_gates")
    if (not isinstance(required_gates, (list, tuple)) or not required_gates
            or any(not isinstance(gate, str) or not gate.strip() for gate in required_gates)
            or len(set(required_gates)) != len(required_gates)
            or set(required_gates) != set(REQUIRED_CANDIDATE_GATES)):
        raise ValueError("qualification required_gates must match the canonical candidate gate set")
    required_gates = [gate.strip() for gate in required_gates]
    if (not isinstance(validation, Mapping)
            or set(validation) != set(required_gates)
            or not all(value is True for value in validation.values())):
        raise ValueError("qualification validation map must cover every required gate as verified")

    receipts = qualification.get("latest_gate_receipts")
    if not isinstance(receipts, list) or len(receipts) != len(required_gates):
        raise ValueError("qualification must carry one latest receipt per required gate")
    receipt_count = qualification.get("receipt_count")
    if (isinstance(receipt_count, bool) or not isinstance(receipt_count, int)
            or receipt_count < len(receipts)):
        raise ValueError("qualification receipt_count is invalid")
    receipt_ids = []
    receipt_provenance = []
    receipt_gates = []
    for row in receipts:
        if not isinstance(row, Mapping) or row.get("passed") is not True:
            raise ValueError("every latest qualification receipt must pass")
        gate = _text(row.get("gate"), "receipt.gate", 96)
        receipt_gates.append(gate)
        receipt_id = _sha(row.get("receipt_id"), "receipt_id", 64)
        receipt_ids.append(receipt_id)
        receipt_provenance.append({
            "gate": gate,
            "receipt_id": receipt_id,
            "verifier_id": _text(row.get("verifier_id"), "receipt.verifier_id", 180),
            "verifier_source_revision": _text(
                row.get("verifier_source_revision"), "receipt.verifier_source_revision", 260
            ),
            "evidence_hash": _sha(row.get("evidence_hash"), "receipt.evidence_hash", 64),
        })
    if len(set(receipt_gates)) != len(receipt_gates) or set(receipt_gates) != set(required_gates):
        raise ValueError("qualification receipts must cover each required gate exactly once")
    # A single receipt cannot stand in for several gates, even if every row
    # claims the same pass. The event's evidence list must preserve distinct
    # gate provenance.
    if len(set(receipt_ids)) != len(receipt_ids):
        raise ValueError("qualification receipt ids must be unique across gates")

    independent_ids = []
    independent_provenance = []
    if "independent_verification" in required_gates:
        required_reviewers = qualification.get("required_independent_reviewers")
        reviewers = qualification.get("independent_reviewers")
        if (isinstance(required_reviewers, bool) or not isinstance(required_reviewers, int)
                or required_reviewers < 2):
            raise ValueError("qualification must require at least two independent reviewers")
        if (not isinstance(reviewers, list)
                or any(not isinstance(reviewer, str) or not reviewer.strip() for reviewer in reviewers)
                or len(set(reviewers)) < required_reviewers):
            raise ValueError("qualification lacks the required independent reviewers")
        independent_receipts = qualification.get("independent_receipts")
        if (not isinstance(independent_receipts, list)
                or len(independent_receipts) < required_reviewers):
            raise ValueError("qualification lacks independent receipt evidence for every reviewer")
        seen_verifiers = set()
        for row in independent_receipts:
            if not isinstance(row, Mapping) or row.get("passed") is not True:
                raise ValueError("every independent reviewer receipt must pass")
            if _text(row.get("gate"), "receipt.gate", 96) != "independent_verification":
                raise ValueError("independent receipt has the wrong gate")
            verifier = _text(row.get("verifier_id"), "receipt.verifier_id", 180)
            if verifier not in set(reviewers) or verifier in seen_verifiers:
                raise ValueError("independent receipt reviewer is duplicated or unlisted")
            seen_verifiers.add(verifier)
            receipt_id = _sha(row.get("receipt_id"), "receipt_id", 64)
            if receipt_id in independent_ids:
                raise ValueError("independent receipt ids must be unique")
            independent_ids.append(receipt_id)
            independent_provenance.append({
                "gate": "independent_verification",
                "receipt_id": receipt_id,
                "verifier_id": verifier,
                "verifier_source_revision": _text(
                    row.get("verifier_source_revision"), "receipt.verifier_source_revision", 260
                ),
                "evidence_hash": _sha(row.get("evidence_hash"), "receipt.evidence_hash", 64),
            })
        if not set(reviewers).issubset(seen_verifiers):
            raise ValueError("a listed independent reviewer has no passing receipt")
        # The independent-gate row may be one of the two reviewer receipts, but
        # it cannot also impersonate a different gate.
        gate_by_receipt = dict(zip(receipt_ids, receipt_gates))
        if any(gate_by_receipt.get(receipt_id, "independent_verification") != "independent_verification"
               for receipt_id in independent_ids):
            raise ValueError("independent receipt id collides with another gate receipt")

    evidence_ids = list(dict.fromkeys([*receipt_ids, *independent_ids]))
    return {
        "kind": "candidate",
        "subject": candidate_id,
        "summary": "candidate qualified for regime-specific shadow routing by immutable gate receipts",
        "status": "qualified",
        "evidence": [f"qualification-receipt:{receipt_id}" for receipt_id in evidence_ids],
        "details": {
            "promotion_plane": "QUALIFICATION_RECEIPTS",
            "candidate_source_revision": f"{source_repo}@{source_commit}",
            "gate_receipts": receipt_provenance,
            "independent_reviewers": list(reviewers),
            "independent_gate_receipts": independent_provenance,
            "execution_authorized": False,
            "production_decision_authorized": False,
        },
        "candidate_id": candidate_id,
        "stage": "qualified_shadow",
        "regimes": list(regimes),
        "metrics": dict(metrics),
        "validation": dict(validation),
        "source_repo": source_repo,
        "source_commit": source_commit,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }


def build_shadow_revocation_event(
    candidate: Mapping[str, Any],
    qualification: Mapping[str, Any],
) -> dict[str, Any]:
    """Build a deterministic event that removes a no-longer-qualified shadow candidate."""
    if not isinstance(candidate, Mapping) or not isinstance(qualification, Mapping):
        raise ValueError("candidate and qualification must be objects")
    candidate_id = _text(candidate.get("candidate_id"), "candidate.candidate_id", 180)
    source_repo = _text(candidate.get("source_repo"), "candidate.source_repo", 180)
    source_commit = _sha(candidate.get("source_commit"), "candidate.source_commit", 40)
    if qualification.get("qualification_ready") is True:
        raise ValueError("qualification is still ready; revocation is not allowed")
    if _text(qualification.get("candidate_id"), "qualification.candidate_id", 180) != candidate_id:
        raise ValueError("qualification candidate_id does not match candidate")
    q_repo = _text(qualification.get("candidate_source_repo"), "qualification.candidate_source_repo", 180)
    q_commit = _sha(qualification.get("candidate_source_commit"), "qualification.candidate_source_commit", 40)
    if (q_repo, q_commit) != (source_repo, source_commit):
        raise ValueError("qualification source revision does not match candidate")
    if _text(candidate.get("stage"), "candidate.stage", 40) != "qualified_shadow":
        raise ValueError("only a qualified_shadow candidate can be revoked by this transition")

    regimes = candidate.get("regimes")
    metrics = candidate.get("metrics")
    validation = qualification.get("validation")
    blockers = qualification.get("blockers")
    receipts = qualification.get("latest_gate_receipts")
    if not isinstance(regimes, list) or not regimes:
        raise ValueError("candidate regimes are required")
    if not isinstance(metrics, Mapping):
        raise ValueError("candidate metrics are required")
    if not isinstance(validation, Mapping):
        raise ValueError("qualification validation map is required")
    if not isinstance(blockers, list) or not blockers:
        raise ValueError("qualification blockers are required")
    if not isinstance(receipts, list):
        raise ValueError("qualification receipts must be a list")

    evidence = []
    receipt_provenance = []
    for row in receipts:
        if not isinstance(row, Mapping):
            continue
        receipt_id = row.get("receipt_id")
        if receipt_id:
            rid = _sha(receipt_id, "receipt_id", 64)
            evidence.append(f"qualification-receipt:{rid}")
            receipt_provenance.append({
                "gate": _text(row.get("gate"), "receipt.gate", 96),
                "passed": row.get("passed") is True,
                "receipt_id": rid,
                "verifier_id": row.get("verifier_id"),
                "verifier_source_revision": row.get("verifier_source_revision"),
                "evidence_hash": row.get("evidence_hash"),
            })

    return {
        "kind": "candidate",
        "subject": candidate_id,
        "summary": "candidate removed from shadow eligibility after qualification evidence changed",
        "status": "blocked",
        "evidence": evidence,
        "details": {
            "promotion_plane": "QUALIFICATION_RECEIPTS",
            "candidate_source_revision": f"{source_repo}@{source_commit}",
            "blockers": list(blockers),
            "gate_receipts": receipt_provenance,
            "execution_authorized": False,
            "production_decision_authorized": False,
        },
        "candidate_id": candidate_id,
        "stage": "validated",
        "regimes": list(regimes),
        "metrics": dict(metrics),
        "validation": dict(validation),
        "source_repo": source_repo,
        "source_commit": source_commit,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }


class QualificationReceiptStore:
    """Append-only verification receipts keyed to exact candidate revisions."""

    def __init__(self, base_dir: str | Path, required_gates: Iterable[str]):
        gates = tuple(dict.fromkeys(str(x).strip() for x in required_gates if str(x).strip()))
        if not gates:
            raise ValueError("required_gates cannot be empty")
        self.required_gates = gates
        self.required_gate_set = set(gates)
        self.root = Path(base_dir) / "audit"
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "candidate_qualification.sqlite3"
        self._lock = threading.RLock()
        with self._connect() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS receipts (
                    receipt_id TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    candidate_source_repo TEXT NOT NULL,
                    candidate_source_commit TEXT NOT NULL,
                    gate_name TEXT NOT NULL,
                    passed INTEGER NOT NULL CHECK(passed IN (0,1)),
                    verifier_id TEXT NOT NULL,
                    verifier_source_repo TEXT NOT NULL,
                    verifier_source_commit TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    evidence_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS qualification_candidate_scope
                    ON receipts(candidate_id, candidate_source_repo, candidate_source_commit, gate_name, observed_at);
                """
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(str(self.path), timeout=10)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA journal_mode=WAL")
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def record(self, body: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(body, Mapping) or set(body) != _ALLOWED:
            raise ValueError("qualification receipt requires exactly: " + ", ".join(sorted(_ALLOWED)))

        gate = _text(body["gate"], "gate", 96)
        if gate not in self.required_gate_set:
            raise ValueError(f"unknown qualification gate: {gate}")
        if type(body["passed"]) is not bool:
            raise ValueError("passed must be Boolean")

        semantic = {
            "candidate_id": _text(body["candidate_id"], "candidate_id", 180),
            "candidate_source_repo": _text(body["candidate_source_repo"], "candidate_source_repo", 180),
            "candidate_source_commit": _sha(body["candidate_source_commit"], "candidate_source_commit", 40),
            "gate": gate,
            "passed": body["passed"],
            "verifier_id": _text(body["verifier_id"], "verifier_id", 180),
            "verifier_source_repo": _text(body["verifier_source_repo"], "verifier_source_repo", 180),
            "verifier_source_commit": _sha(body["verifier_source_commit"], "verifier_source_commit", 40),
            "observed_at": _iso(body["observed_at"], "observed_at"),
            "evidence_hash": _sha(body["evidence_hash"], "evidence_hash", 64),
        }
        if "/" not in semantic["candidate_source_repo"] or "/" not in semantic["verifier_source_repo"]:
            raise ValueError("source repositories must use owner/repository form")

        candidate_revision = semantic["candidate_source_repo"] + "@" + semantic["candidate_source_commit"]
        verifier_revision = semantic["verifier_source_repo"] + "@" + semantic["verifier_source_commit"]
        if gate == "independent_verification" and semantic["passed"] and verifier_revision == candidate_revision:
            raise ValueError("independent_verification cannot be proved by the candidate's exact source revision")

        receipt_id = _semantic_hash(semantic)
        created = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        with self._lock, self._connect() as con:
            prior = con.execute("SELECT receipt_id FROM receipts WHERE receipt_id=?", (receipt_id,)).fetchone()
            if prior is None:
                con.execute(
                    "INSERT INTO receipts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        receipt_id,
                        semantic["candidate_id"],
                        semantic["candidate_source_repo"],
                        semantic["candidate_source_commit"],
                        gate,
                        1 if semantic["passed"] else 0,
                        semantic["verifier_id"],
                        semantic["verifier_source_repo"],
                        semantic["verifier_source_commit"],
                        semantic["observed_at"],
                        semantic["evidence_hash"],
                        created,
                    ),
                )
                idempotent = False
            else:
                idempotent = True

        return {
            "ok": True,
            "receipt_id": receipt_id,
            "idempotent": idempotent,
            "gate": gate,
            "passed": semantic["passed"],
            "execution_authorized": False,
            "production_decision_authorized": False,
        }

    def candidate_status(
        self,
        candidate_id: str,
        candidate_source_repo: str,
        candidate_source_commit: str,
    ) -> dict[str, Any]:
        cid = _text(candidate_id, "candidate_id", 180)
        repo = _text(candidate_source_repo, "candidate_source_repo", 180)
        commit = _sha(candidate_source_commit, "candidate_source_commit", 40)

        with self._lock, self._connect() as con:
            rows = [dict(x) for x in con.execute(
                "SELECT * FROM receipts WHERE candidate_id=? AND candidate_source_repo=? "
                "AND candidate_source_commit=? ORDER BY observed_at, rowid",
                (cid, repo, commit),
            ).fetchall()]

        latest: dict[str, dict[str, Any]] = {}
        independent_latest: dict[str, dict[str, Any]] = {}
        receipt_errors = []
        for row in rows:
            try:
                semantic = {
                    "candidate_id": row["candidate_id"],
                    "candidate_source_repo": row["candidate_source_repo"],
                    "candidate_source_commit": row["candidate_source_commit"],
                    "gate": row["gate_name"],
                    "passed": bool(row["passed"]),
                    "verifier_id": row["verifier_id"],
                    "verifier_source_repo": row["verifier_source_repo"],
                    "verifier_source_commit": row["verifier_source_commit"],
                    "observed_at": row["observed_at"],
                    "evidence_hash": row["evidence_hash"],
                }
                if row["receipt_id"] != _semantic_hash(semantic):
                    receipt_errors.append(f"receipt {row['receipt_id']} does not match its semantic payload")
            except (KeyError, TypeError, ValueError) as ex:
                receipt_errors.append(f"receipt {row.get('receipt_id')!r} is malformed: {ex}")
            latest[row["gate_name"]] = row
            if row["gate_name"] == "independent_verification":
                independent_latest[row["verifier_id"]] = row
        independent_reviewers = sorted(
            verifier for verifier, row in independent_latest.items() if bool(row["passed"])
        )
        independent_receipts = [
            {
                "gate": row["gate_name"],
                "passed": True,
                "receipt_id": row["receipt_id"],
                "observed_at": row["observed_at"],
                "verifier_id": row["verifier_id"],
                "verifier_source_revision": row["verifier_source_repo"] + "@" + row["verifier_source_commit"],
                "evidence_hash": row["evidence_hash"],
            }
            for verifier in independent_reviewers
            for row in [independent_latest[verifier]]
        ]

        validation = {}
        gate_receipts = []
        blockers = []
        for gate in self.required_gates:
            row = latest.get(gate)
            passed = bool(row and row["passed"])
            if gate == "independent_verification" and passed:
                # The server path must not be weaker than the JSONL manifest path:
                # one verifier cannot satisfy independent verification.
                passed = len(independent_reviewers) >= 2
            validation[gate] = passed
            if not passed:
                blockers.append(f"{gate} gate not verified")
            gate_receipts.append({
                "gate": gate,
                "passed": passed,
                "receipt_id": row["receipt_id"] if row else None,
                "observed_at": row["observed_at"] if row else None,
                "verifier_id": row["verifier_id"] if row else None,
                "verifier_source_revision": (
                    row["verifier_source_repo"] + "@" + row["verifier_source_commit"]
                    if row else None
                ),
                "evidence_hash": row["evidence_hash"] if row else None,
            })

        if receipt_errors:
            blockers.append("qualification receipt integrity failure")
        ready = not blockers
        return {
            "candidate_id": cid,
            "candidate_source_repo": repo,
            "candidate_source_commit": commit,
            "candidate_source_revision": repo + "@" + commit,
            "required_gates": list(self.required_gates),
            "receipt_count": len(rows),
            "latest_gate_receipts": gate_receipts,
            "independent_receipts": independent_receipts,
            "validation": validation,
            "independent_reviewers": independent_reviewers,
            "required_independent_reviewers": 2,
            "receipt_errors": receipt_errors,
            "qualification_ready": ready,
            "recommended_stage": "qualified_shadow" if ready else "validated",
            "blockers": blockers,
            "execution_authorized": False,
            "production_decision_authorized": False,
            "rule": "Qualification readiness is evidence-only. Promotion must be recorded separately and cannot authorize production or execution.",
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock, self._connect() as con:
            scopes = con.execute(
                "SELECT DISTINCT candidate_id, candidate_source_repo, candidate_source_commit "
                "FROM receipts ORDER BY candidate_id, candidate_source_repo, candidate_source_commit"
            ).fetchall()

        candidates = [
            self.candidate_status(row["candidate_id"], row["candidate_source_repo"], row["candidate_source_commit"])
            for row in scopes
        ]
        return {
            "schema_version": "icarus-qualification-receipts-v1",
            "required_gates": list(self.required_gates),
            "candidate_revision_count": len(candidates),
            "qualification_ready_count": sum(1 for x in candidates if x["qualification_ready"]),
            "candidates": candidates,
            "execution_authorized": False,
            "production_decision_authorized": False,
        }
