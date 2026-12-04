"""Append-only ledger for ICARUS whole-system evolution proposals and decisions."""
from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from .contracts import EvolutionDecision, EvolutionProposal

SCHEMA_VERSION = "icarus-evolution-ledger-v1"


def _sha256_payload(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class EvolutionLedger:
    """Immutable proposal/decision storage with explicit dependency edges.

    The ledger is not an authority source. Its ``integrity`` method is an
    audit read; it never repairs or rewrites rows.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._memory_connection: sqlite3.Connection | None = None
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        else:
            self._memory_connection = sqlite3.connect(":memory:", isolation_level=None)
        with self._session() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS evolution_proposals (
                    proposal_id TEXT PRIMARY KEY,
                    lane TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    source_revision TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    recorded_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_evolution_proposal_lane
                ON evolution_proposals(lane, recorded_at, proposal_id);
                CREATE TABLE IF NOT EXISTS evolution_dependencies (
                    proposal_id TEXT NOT NULL,
                    depends_on TEXT NOT NULL,
                    PRIMARY KEY (proposal_id, depends_on)
                );
                CREATE INDEX IF NOT EXISTS idx_evolution_dependency_target
                ON evolution_dependencies(depends_on, proposal_id);
                CREATE TABLE IF NOT EXISTS evolution_decisions (
                    decision_id TEXT PRIMARY KEY,
                    proposal_id TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    reasons_json TEXT NOT NULL,
                    policy_id TEXT NOT NULL,
                    policy_version INTEGER NOT NULL,
                    payload_json TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    evaluated_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_evolution_decision_latest
                ON evolution_decisions(proposal_id, evaluated_at, decision_id);
                CREATE TRIGGER IF NOT EXISTS evolution_proposals_no_update
                BEFORE UPDATE ON evolution_proposals
                BEGIN
                    SELECT RAISE(ABORT, 'evolution_proposals is append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS evolution_proposals_no_delete
                BEFORE DELETE ON evolution_proposals
                BEGIN
                    SELECT RAISE(ABORT, 'evolution_proposals is append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS evolution_dependencies_no_update
                BEFORE UPDATE ON evolution_dependencies
                BEGIN
                    SELECT RAISE(ABORT, 'evolution_dependencies is append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS evolution_dependencies_no_delete
                BEFORE DELETE ON evolution_dependencies
                BEGIN
                    SELECT RAISE(ABORT, 'evolution_dependencies is append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS evolution_decisions_no_update
                BEFORE UPDATE ON evolution_decisions
                BEGIN
                    SELECT RAISE(ABORT, 'evolution_decisions is append-only');
                END;
                CREATE TRIGGER IF NOT EXISTS evolution_decisions_no_delete
                BEFORE DELETE ON evolution_decisions
                BEGIN
                    SELECT RAISE(ABORT, 'evolution_decisions is append-only');
                END;
                """
            )

    def _connect(self) -> sqlite3.Connection:
        connection = self._memory_connection
        if connection is None:
            connection = sqlite3.connect(self.path)
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    @contextmanager
    def _session(self):
        connection = self._connect()
        try:
            yield connection
        except Exception:
            connection.rollback()
            raise
        else:
            connection.commit()
        finally:
            if self._memory_connection is None:
                connection.close()

    @staticmethod
    def _ensure_proposal(
        connection: sqlite3.Connection,
        proposal: EvolutionProposal,
        recorded_at: int,
    ) -> bool:
        payload = proposal.to_json()
        payload_sha256 = _sha256_payload(payload)
        existing = connection.execute(
            "SELECT payload_json, payload_sha256 FROM evolution_proposals "
            "WHERE proposal_id=?",
            (proposal.proposal_id,),
        ).fetchone()
        if existing is not None:
            if existing[0] == payload and existing[1] == payload_sha256:
                return False
            raise ValueError("proposal_id already exists with different content")
        connection.execute(
            "INSERT INTO evolution_proposals "
            "(proposal_id, lane, stage, source_revision, payload_json, payload_sha256, recorded_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                proposal.proposal_id,
                proposal.lane,
                proposal.stage,
                proposal.source_revision,
                payload,
                payload_sha256,
                recorded_at,
            ),
        )
        for target in proposal.depends_on:
            connection.execute(
                "INSERT OR IGNORE INTO evolution_dependencies (proposal_id, depends_on) "
                "VALUES (?, ?)",
                (proposal.proposal_id, target),
            )
        return True

    @staticmethod
    def _ensure_decision(
        connection: sqlite3.Connection,
        decision: EvolutionDecision,
    ) -> bool:
        if connection.execute(
            "SELECT 1 FROM evolution_proposals WHERE proposal_id=?",
            (decision.proposal_id,),
        ).fetchone() is None:
            raise KeyError("decision references an unknown proposal")
        payload = decision.to_json()
        payload_sha256 = _sha256_payload(payload)
        existing = connection.execute(
            "SELECT payload_json, payload_sha256 FROM evolution_decisions "
            "WHERE decision_id=?",
            (decision.decision_id,),
        ).fetchone()
        if existing is not None:
            if existing[0] == payload and existing[1] == payload_sha256:
                return False
            raise ValueError("decision_id already exists with different content")
        connection.execute(
            "INSERT INTO evolution_decisions "
            "(decision_id, proposal_id, decision, reasons_json, policy_id, "
            "policy_version, payload_json, payload_sha256, evaluated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                decision.decision_id,
                decision.proposal_id,
                decision.decision,
                json.dumps(decision.reasons, separators=(",", ":")),
                decision.policy_id,
                decision.policy_version,
                payload,
                payload_sha256,
                decision.evaluated_at,
            ),
        )
        return True

    def record_proposal(self, proposal: EvolutionProposal, *, recorded_at: int) -> bool:
        if not isinstance(proposal, EvolutionProposal):
            raise TypeError("proposal must be an EvolutionProposal")
        if type(recorded_at) is not int or recorded_at < 0:
            raise ValueError("recorded_at must be a non-negative integer")
        with self._session() as connection:
            return self._ensure_proposal(connection, proposal, recorded_at)

    def _record_bundle(
        self,
        proposal: EvolutionProposal,
        decision: EvolutionDecision,
        *,
        recorded_at: int,
    ) -> tuple[bool, bool]:
        """Append proposal and decision in one transaction, or neither."""
        if not isinstance(proposal, EvolutionProposal):
            raise TypeError("proposal must be an EvolutionProposal")
        if not isinstance(decision, EvolutionDecision):
            raise TypeError("decision must be an EvolutionDecision")
        if decision.proposal_id != proposal.proposal_id:
            raise ValueError("decision does not belong to the proposal")
        if type(recorded_at) is not int or recorded_at < 0:
            raise ValueError("recorded_at must be a non-negative integer")
        with self._session() as connection:
            proposal_created = self._ensure_proposal(connection, proposal, recorded_at)
            decision_created = self._ensure_decision(connection, decision)
        return proposal_created, decision_created

    def _record_decision(self, decision: EvolutionDecision) -> bool:
        """Append a board-computed decision. Not a public authority surface."""
        if not isinstance(decision, EvolutionDecision):
            raise TypeError("decision must be an EvolutionDecision")
        with self._session() as connection:
            return self._ensure_decision(connection, decision)

    def proposal(self, proposal_id: str) -> EvolutionProposal | None:
        with self._session() as connection:
            row = connection.execute(
                "SELECT payload_json, payload_sha256 FROM evolution_proposals "
                "WHERE proposal_id=?",
                (proposal_id,),
            ).fetchone()
        if row is None:
            return None
        if _sha256_payload(row[0]) != row[1]:
            raise ValueError("stored proposal payload failed its digest")
        return EvolutionProposal.from_dict(json.loads(row[0]))

    def latest_decision(self, proposal_id: str) -> EvolutionDecision | None:
        with self._session() as connection:
            row = connection.execute(
                "SELECT payload_json, payload_sha256 FROM evolution_decisions "
                "WHERE proposal_id=? ORDER BY rowid DESC LIMIT 1",
                (proposal_id,),
            ).fetchone()
        if row is None:
            return None
        if _sha256_payload(row[0]) != row[1]:
            raise ValueError("stored decision payload failed its digest")
        return EvolutionDecision.from_dict(json.loads(row[0]))

    def decisions(self, proposal_id: str) -> tuple[EvolutionDecision, ...]:
        with self._session() as connection:
            rows = connection.execute(
                "SELECT payload_json, payload_sha256 FROM evolution_decisions "
                "WHERE proposal_id=? ORDER BY rowid ASC",
                (proposal_id,),
            ).fetchall()
        out = []
        for payload, digest in rows:
            if _sha256_payload(payload) != digest:
                raise ValueError("stored decision payload failed its digest")
            out.append(EvolutionDecision.from_dict(json.loads(payload)))
        return tuple(out)

    def dependencies(self, proposal_id: str) -> tuple[str, ...]:
        with self._session() as connection:
            rows = connection.execute(
                "SELECT depends_on FROM evolution_dependencies "
                "WHERE proposal_id=? ORDER BY depends_on ASC",
                (proposal_id,),
            ).fetchall()
        return tuple(row[0] for row in rows)

    def all_proposals(self) -> tuple[EvolutionProposal, ...]:
        with self._session() as connection:
            rows = connection.execute(
                "SELECT payload_json, payload_sha256 FROM evolution_proposals "
                "ORDER BY recorded_at ASC, proposal_id ASC"
            ).fetchall()
        out = []
        for payload, digest in rows:
            if _sha256_payload(payload) != digest:
                raise ValueError("stored proposal payload failed its digest")
            out.append(EvolutionProposal.from_dict(json.loads(payload)))
        return tuple(out)

    def integrity(self) -> dict[str, object]:
        errors: list[str] = []
        with self._session() as connection:
            proposal_rows = connection.execute(
                "SELECT proposal_id, payload_json, payload_sha256, lane, stage, source_revision "
                "FROM evolution_proposals ORDER BY proposal_id"
            ).fetchall()
            decision_rows = connection.execute(
                "SELECT decision_id, proposal_id, payload_json, payload_sha256, decision, reasons_json "
                "FROM evolution_decisions ORDER BY decision_id"
            ).fetchall()
            dependency_rows = connection.execute(
                "SELECT proposal_id, depends_on FROM evolution_dependencies "
                "ORDER BY proposal_id, depends_on"
            ).fetchall()
            triggers = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='trigger'"
                ).fetchall()
            }
        proposal_ids = set()
        proposal_by_id: dict[str, EvolutionProposal] = {}
        for proposal_id, payload, digest, lane, stage, revision in proposal_rows:
            proposal_ids.add(proposal_id)
            if _sha256_payload(payload) != digest:
                errors.append(f"proposal digest mismatch: {proposal_id}")
                continue
            try:
                proposal = EvolutionProposal.from_dict(json.loads(payload))
            except (KeyError, TypeError, ValueError) as ex:
                errors.append(f"proposal parse failure: {proposal_id}: {type(ex).__name__}")
                continue
            if proposal.proposal_id != proposal_id:
                errors.append(f"proposal identity mismatch: {proposal_id}")
            proposal_by_id[proposal_id] = proposal
            if proposal.lane != lane or proposal.stage != stage:
                errors.append(f"proposal index mismatch: {proposal_id}")
            if proposal.source_revision != revision:
                errors.append(f"proposal revision mismatch: {proposal_id}")
        decision_ids = set()
        for decision_id, proposal_id, payload, digest, decision, reasons_json in decision_rows:
            decision_ids.add(decision_id)
            if proposal_id not in proposal_ids:
                errors.append(f"decision references unknown proposal: {decision_id}")
            if _sha256_payload(payload) != digest:
                errors.append(f"decision digest mismatch: {decision_id}")
                continue
            try:
                parsed = EvolutionDecision.from_dict(json.loads(payload))
            except (KeyError, TypeError, ValueError) as ex:
                errors.append(f"decision parse failure: {decision_id}: {type(ex).__name__}")
                continue
            if parsed.decision_id != decision_id:
                errors.append(f"decision identity mismatch: {decision_id}")
            if parsed.proposal_id != proposal_id or parsed.decision != decision:
                errors.append(f"decision index mismatch: {decision_id}")
            if json.dumps(parsed.reasons, separators=(",", ":")) != reasons_json:
                errors.append(f"decision reasons mismatch: {decision_id}")
            proposal = proposal_by_id.get(parsed.proposal_id)
            if proposal is not None and parsed.decision in {
                "READY_FOR_SANDBOX",
                "QUALIFIED_FOR_REVIEW",
            }:
                if proposal.execution_impact == "live":
                    errors.append(f"decision authorizes a live proposal: {decision_id}")
                if proposal.requested_authority != "research_only":
                    errors.append(f"decision escalates proposal authority: {decision_id}")
                if proposal.reversible is not True:
                    errors.append(f"decision promotes an irreversible proposal: {decision_id}")
        for proposal_id, depends_on in dependency_rows:
            if proposal_id not in proposal_ids:
                errors.append(f"dependency references unknown proposal: {proposal_id}")
            if (
                not isinstance(depends_on, str)
                or len(depends_on) != 64
                or any(ch not in "0123456789abcdef" for ch in depends_on)
            ):
                errors.append(f"dependency target is not text: {proposal_id}")
                continue
            if depends_on not in proposal_ids:
                errors.append(f"dependency target is missing: {proposal_id}")
            if depends_on == proposal_id:
                errors.append(f"dependency target is self-referential: {proposal_id}")
        graph: dict[str, set[str]] = {}
        for proposal_id, depends_on in dependency_rows:
            if isinstance(depends_on, str):
                graph.setdefault(proposal_id, set()).add(depends_on)
        color: dict[str, int] = {}

        def visit(node: str) -> None:
            state = color.get(node, 0)
            if state == 1:
                errors.append(f"dependency cycle includes: {node}")
                return
            if state == 2:
                return
            color[node] = 1
            for target in graph.get(node, ()):
                visit(target)
            color[node] = 2

        for node in graph:
            visit(node)
        for trigger in (
            "evolution_proposals_no_update",
            "evolution_proposals_no_delete",
            "evolution_dependencies_no_update",
            "evolution_dependencies_no_delete",
            "evolution_decisions_no_update",
            "evolution_decisions_no_delete",
        ):
            if trigger not in triggers:
                errors.append(f"missing append-only trigger: {trigger}")
        return {
            "schema_version": SCHEMA_VERSION,
            "ok": not errors,
            "proposal_count": len(proposal_rows),
            "decision_count": len(decision_rows),
            "dependency_count": len(dependency_rows),
            "errors": errors,
            "execution_authorized": False,
            "production_decision_authorized": False,
        }


__all__ = ["SCHEMA_VERSION", "EvolutionLedger"]
