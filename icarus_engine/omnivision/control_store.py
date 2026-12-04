"""Durable OMNIVISION control-plane state: capabilities, provenance and admissions.

The store composes the existing capability registry and provenance DAG. It adds an
append-only SQLite journal for provenance and governed admissions so a restart
cannot silently widen the governed evidence path. It never calls a provider and
never authorizes execution.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading

from .capabilities import SourceCapability, SourceCapabilityRegistry
from .provenance import (
    DEPENDENCY_EDGES,
    ProvenanceDAG,
    ProvenanceEdge,
    ProvenanceNode,
)
from .trials import TrialLedger, TrialRecord

_ID = re.compile(r"^[A-Za-z0-9_.:/-]{1,160}$")
_HASH = re.compile(r"^[0-9a-f]{64}$")


class ControlPlaneError(ValueError):
    """A closed gate, corruption, or unsupported control-plane transition."""


def _canon(value) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise ControlPlaneError("control-plane payload is not canonical JSON") from None


def _digest(value) -> str:
    return hashlib.sha256(_canon(value).encode("utf-8")).hexdigest()


def _identity(value, name: str) -> str:
    if type(value) is not str or not _ID.fullmatch(value):
        raise ControlPlaneError(f"invalid {name}")
    return value


def _text(value, name: str) -> str:
    if type(value) is not str or not value.strip() or len(value) > 4096:
        raise ControlPlaneError(f"invalid {name}")
    return value


def _hash(value, name: str) -> str:
    if type(value) is not str or not _HASH.fullmatch(value):
        raise ControlPlaneError(f"invalid {name}")
    return value


def _time(value, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ControlPlaneError(f"invalid {name}")
    return value


def _stored_json(row, name: str):
    try:
        body = json.loads(row["body"])
        encoded = _canon(body)
        if hashlib.sha256(encoded.encode("utf-8")).hexdigest() != row["digest"]:
            raise ControlPlaneError(f"{name} digest mismatch")
        return body
    except ControlPlaneError:
        raise
    except (TypeError, ValueError, KeyError):
        raise ControlPlaneError(f"{name} payload is corrupt") from None


def _node_from_body(body) -> ProvenanceNode:
    try:
        values = dict(body)
        values["metadata"] = tuple(tuple(item) for item in values["metadata"])
        return ProvenanceNode(**values)
    except (TypeError, ValueError, KeyError):
        raise ControlPlaneError("corrupt provenance node") from None


def _edge_from_body(body) -> ProvenanceEdge:
    try:
        values = dict(body)
        values["evidence_hashes"] = tuple(values["evidence_hashes"])
        return ProvenanceEdge(**values)
    except (TypeError, ValueError, KeyError):
        raise ControlPlaneError("corrupt provenance edge") from None


class ControlPlaneStore:
    """Append-only control-plane journal with deterministic point-in-time reads.

    Capability versions are delegated to ``SourceCapabilityRegistry`` so there is
    one trusted implementation of capability identity and validity. Provenance is
    validated by ``ProvenanceDAG`` and then journalled for restart durability.
    Trial history is delegated to the append-only ``TrialLedger``.
    """

    def __init__(self, path: str | Path):
        self.path = str(Path(path).resolve())
        self.capabilities = SourceCapabilityRegistry(self.path)
        self.trials = TrialLedger(self.path)
        self._lock = threading.RLock()
        self._generation = 0
        self._dag = ProvenanceDAG()
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS control_provenance_nodes (
                    node_id TEXT PRIMARY KEY,
                    as_of INTEGER NOT NULL,
                    body TEXT NOT NULL,
                    digest TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS control_provenance_edges (
                    edge_id TEXT PRIMARY KEY,
                    source_node_id TEXT NOT NULL,
                    target_node_id TEXT NOT NULL,
                    as_of INTEGER NOT NULL,
                    body TEXT NOT NULL,
                    digest TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS control_admissions (
                    admission_id TEXT PRIMARY KEY,
                    event_id TEXT NOT NULL UNIQUE,
                    capability_version_id TEXT NOT NULL,
                    raw_node_id TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    admitted_at INTEGER NOT NULL,
                    purpose TEXT NOT NULL,
                    body TEXT NOT NULL,
                    digest TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS control_invalidations (
                    invalidation_id TEXT PRIMARY KEY,
                    node_id TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    as_of INTEGER NOT NULL,
                    body TEXT NOT NULL,
                    digest TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS control_generation (
                    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
                    generation INTEGER NOT NULL
                );
                INSERT OR IGNORE INTO control_generation(singleton,generation)
                VALUES (1,0);
                CREATE INDEX IF NOT EXISTS control_admission_event_time
                ON control_admissions(event_id, admitted_at);
                CREATE INDEX IF NOT EXISTS control_invalidation_node_time
                ON control_invalidations(node_id, as_of);
                CREATE TRIGGER IF NOT EXISTS control_provenance_nodes_no_update
                BEFORE UPDATE ON control_provenance_nodes
                BEGIN SELECT RAISE(ABORT, 'control_provenance_nodes is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS control_provenance_nodes_no_delete
                BEFORE DELETE ON control_provenance_nodes
                BEGIN SELECT RAISE(ABORT, 'control_provenance_nodes is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS control_provenance_edges_no_update
                BEFORE UPDATE ON control_provenance_edges
                BEGIN SELECT RAISE(ABORT, 'control_provenance_edges is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS control_provenance_edges_no_delete
                BEFORE DELETE ON control_provenance_edges
                BEGIN SELECT RAISE(ABORT, 'control_provenance_edges is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS control_admissions_no_update
                BEFORE UPDATE ON control_admissions
                BEGIN SELECT RAISE(ABORT, 'control_admissions is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS control_admissions_no_delete
                BEFORE DELETE ON control_admissions
                BEGIN SELECT RAISE(ABORT, 'control_admissions is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS control_invalidations_no_update
                BEFORE UPDATE ON control_invalidations
                BEGIN SELECT RAISE(ABORT, 'control_invalidations is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS control_invalidations_no_delete
                BEFORE DELETE ON control_invalidations
                BEGIN SELECT RAISE(ABORT, 'control_invalidations is append-only'); END;
                """
            )
        self._load()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _generation_from(self, connection) -> int:
        row = connection.execute(
            "SELECT generation FROM control_generation WHERE singleton=1"
        ).fetchone()
        return int(row[0]) if row is not None else 0

    def _bump_generation(self, connection) -> int:
        connection.execute(
            "UPDATE control_generation SET generation=generation+1 WHERE singleton=1"
        )
        return self._generation_from(connection)

    def _graph_from(self, connection) -> tuple[ProvenanceDAG, int]:
        nodes = connection.execute(
            "SELECT body,digest FROM control_provenance_nodes ORDER BY rowid"
        ).fetchall()
        edges = connection.execute(
            "SELECT body,digest FROM control_provenance_edges ORDER BY rowid"
        ).fetchall()
        generation = self._generation_from(connection)
        graph = ProvenanceDAG()
        for row in nodes:
            node = _node_from_body(_stored_json(row, "provenance node"))
            graph.add_node(node)
        for row in edges:
            edge = _edge_from_body(_stored_json(row, "provenance edge"))
            try:
                graph.add_edge(edge)
            except (KeyError, ValueError):
                raise ControlPlaneError(
                    "provenance journal has a missing endpoint or invalid edge"
                ) from None
        return graph, generation

    def _load(self):
        with self._connect() as connection:
            graph, generation = self._graph_from(connection)
        self._dag = graph
        self._generation = generation

    def _ensure_current(self):
        with self._connect() as connection:
            generation = self._generation_from(connection)
        if generation != self._generation:
            self._load()

    def put_capability(self, capability: SourceCapability) -> str:
        if not isinstance(capability, SourceCapability):
            raise TypeError("capability must be SourceCapability")
        try:
            return self.capabilities.register(capability, recorded_at=capability.valid_from)
        except ValueError as error:
            raise ControlPlaneError(str(error)) from None

    def capability_as_of(self, source_id: str, as_of: int) -> SourceCapability | None:
        _identity(source_id, "source_id")
        _time(as_of, "as_of")
        try:
            return self.capabilities.as_of(source_id, as_of)
        except ValueError as error:
            raise ControlPlaneError(str(error)) from None

    def capability_versions(self, source_id: str) -> tuple[SourceCapability, ...]:
        _identity(source_id, "source_id")
        try:
            return self.capabilities.history(source_id)
        except ValueError as error:
            raise ControlPlaneError(str(error)) from None

    def capability_by_id(
        self, source_id: str, capability_version_id: str
    ) -> SourceCapability | None:
        _identity(source_id, "source_id")
        _hash(capability_version_id, "capability_version_id")
        for capability in self.capability_versions(source_id):
            if capability.capability_id == capability_version_id:
                return capability
        return None

    def put_node(self, node: ProvenanceNode) -> str:
        if not isinstance(node, ProvenanceNode):
            raise TypeError("node must be ProvenanceNode")
        _node_from_body(asdict(node))
        body = _canon(asdict(node))
        digest = _digest(asdict(node))
        expected = _digest({k: v for k, v in asdict(node).items() if k != "node_id"})
        if expected != node.node_id:
            raise ControlPlaneError("provenance node identity mismatch")
        with self._lock:
            try:
                with self._connect() as connection:
                    connection.execute("BEGIN IMMEDIATE")
                    graph, generation = self._graph_from(connection)
                    existing = connection.execute(
                        "SELECT body,digest FROM control_provenance_nodes WHERE node_id=?",
                        (node.node_id,),
                    ).fetchone()
                    if existing is not None:
                        if existing["digest"] != digest or existing["body"] != body:
                            raise ControlPlaneError("provenance node identity collision")
                    else:
                        connection.execute(
                            "INSERT INTO control_provenance_nodes(node_id,as_of,body,digest) "
                            "VALUES (?,?,?,?)",
                            (node.node_id, node.as_of, body, digest),
                        )
                        generation = self._bump_generation(connection)
                    graph.add_node(node)
            except sqlite3.OperationalError:
                raise ControlPlaneError("provenance graph write is unavailable") from None
            self._dag = graph
            self._generation = generation
        return node.node_id

    def put_edge(self, edge: ProvenanceEdge) -> str:
        if not isinstance(edge, ProvenanceEdge):
            raise TypeError("edge must be ProvenanceEdge")
        _edge_from_body(asdict(edge))
        body = _canon(asdict(edge))
        digest = _digest(asdict(edge))
        expected = _digest({k: v for k, v in asdict(edge).items() if k != "edge_id"})
        if expected != edge.edge_id:
            raise ControlPlaneError("provenance edge identity mismatch")
        with self._lock:
            try:
                with self._connect() as connection:
                    connection.execute("BEGIN IMMEDIATE")
                    graph, generation = self._graph_from(connection)
                    if edge.source_node_id not in graph.nodes or edge.target_node_id not in graph.nodes:
                        raise ControlPlaneError("edge endpoints must already exist")
                    if edge.kind in DEPENDENCY_EDGES:
                        if edge.source_node_id in graph.descendants(edge.target_node_id):
                            raise ControlPlaneError("dependency edge would create a cycle")
                    existing = connection.execute(
                        "SELECT body,digest FROM control_provenance_edges WHERE edge_id=?",
                        (edge.edge_id,),
                    ).fetchone()
                    if existing is not None:
                        if existing["digest"] != digest or existing["body"] != body:
                            raise ControlPlaneError("provenance edge identity collision")
                    else:
                        connection.execute(
                            "INSERT INTO control_provenance_edges"
                            "(edge_id,source_node_id,target_node_id,as_of,body,digest) "
                            "VALUES (?,?,?,?,?,?)",
                            (edge.edge_id, edge.source_node_id, edge.target_node_id,
                             edge.created_at, body, digest),
                        )
                        generation = self._bump_generation(connection)
                    graph.add_edge(edge)
            except sqlite3.OperationalError:
                raise ControlPlaneError("provenance graph write is unavailable") from None
            self._dag = graph
            self._generation = generation
        return edge.edge_id

    def node(self, node_id: str) -> ProvenanceNode | None:
        _hash(node_id, "node_id")
        with self._lock:
            self._ensure_current()
            return self._dag.nodes.get(node_id)

    def ancestors(self, node_id: str) -> tuple[str, ...]:
        _hash(node_id, "node_id")
        with self._lock:
            self._ensure_current()
            try:
                return self._dag.ancestors(node_id)
            except KeyError:
                return ()

    def descendants(self, node_id: str) -> tuple[str, ...]:
        _hash(node_id, "node_id")
        with self._lock:
            self._ensure_current()
            try:
                return self._dag.descendants(node_id)
            except KeyError:
                return ()

    def _produced_by(
        self,
        raw_node_id: str,
        capability_version_id: str,
        graph: ProvenanceDAG | None = None,
    ) -> tuple[ProvenanceEdge, ...]:
        graph = self._dag if graph is None else graph
        matches = []
        for edge in graph.edges.values():
            if edge.kind != "produced_by" or edge.target_node_id != raw_node_id:
                continue
            source = graph.nodes.get(edge.source_node_id)
            if (source is not None and source.kind == "source_capability"
                    and source.external_id == capability_version_id):
                matches.append(edge)
        return tuple(matches)

    def provenance_binding(
        self,
        capability_version_id: str,
        raw_node_id: str,
        *,
        run_id: str | None = None,
        event_id: str | None = None,
    ) -> ProvenanceEdge | None:
        _hash(capability_version_id, "capability_version_id")
        _hash(raw_node_id, "raw_node_id")
        if run_id is not None:
            _text(run_id, "run_id")
        if event_id is not None:
            _hash(event_id, "event_id")
        with self._lock:
            self._ensure_current()
            matches = [
                edge for edge in self._produced_by(raw_node_id, capability_version_id)
                if (run_id is None or edge.run_id == run_id)
                and (event_id is None or event_id in edge.evidence_hashes)
            ]
            return matches[0] if len(matches) == 1 else None

    def put_trial(self, trial: TrialRecord) -> str:
        if not isinstance(trial, TrialRecord):
            raise TypeError("trial must be TrialRecord")
        recorded = self.trials.record(trial, recorded_at=trial.decision_at)
        self._write_trial_lineage(trial)
        return recorded

    def _write_trial_lineage(self, trial: TrialRecord):
        trial_node = ProvenanceNode.build(
            kind="trial",
            external_id=trial.trial_id,
            as_of=trial.decision_at,
            content_hash=trial.trial_id,
            metadata=(
                ("hypothesis_family_id", trial.hypothesis_family_id),
                ("status", trial.status),
                ("dataset_snapshot_count", str(len(trial.dataset_snapshot_hashes))),
            ),
        )
        hypothesis_node = ProvenanceNode.build(
            kind="hypothesis",
            external_id=trial.hypothesis_id,
            as_of=trial.decision_at,
            content_hash=trial.hypothesis_id,
            metadata=(
                ("hypothesis_family_id", trial.hypothesis_family_id),
            ),
        )
        self.put_node(trial_node)
        self.put_node(hypothesis_node)
        self.put_edge(ProvenanceEdge.build(
            kind="tests",
            source_node_id=hypothesis_node.node_id,
            target_node_id=trial_node.node_id,
            run_id="trial:" + trial.trial_id,
            created_at=trial.decision_at,
            transform_id="omnivision-trial-lineage-v1",
            evidence_hashes=(trial.trial_id,),
        ))
        for snapshot_hash in trial.dataset_snapshot_hashes:
            snapshot_node = ProvenanceNode.build(
                kind="dataset_snapshot",
                external_id=snapshot_hash,
                as_of=trial.decision_at,
                content_hash=snapshot_hash,
                metadata=(("hypothesis_family_id", trial.hypothesis_family_id),),
            )
            self.put_node(snapshot_node)
            self.put_edge(ProvenanceEdge.build(
                kind="depends_on",
                source_node_id=snapshot_node.node_id,
                target_node_id=trial_node.node_id,
                run_id="trial:" + trial.trial_id,
                created_at=trial.decision_at,
                transform_id="omnivision-trial-lineage-v1",
                evidence_hashes=(snapshot_hash,),
            ))

    def repair_trial_lineage(self, trial_id: str) -> TrialRecord:
        """Idempotently complete a trial graph after a partial write."""
        trial = self.trial(trial_id)
        if trial is None:
            raise ControlPlaneError("unknown trial")
        self._write_trial_lineage(trial)
        return trial

    def trial(self, trial_id: str) -> TrialRecord | None:
        _hash(trial_id, "trial_id")
        try:
            return self.trials.get(trial_id)
        except ValueError as error:
            raise ControlPlaneError(str(error)) from None

    def trials_for_family(self, hypothesis_family_id: str) -> tuple[TrialRecord, ...]:
        _hash(hypothesis_family_id, "hypothesis_family_id")
        try:
            return self.trials.family(hypothesis_family_id)
        except ValueError as error:
            raise ControlPlaneError(str(error)) from None

    def trial_family_count(self, hypothesis_family_id: str) -> int:
        return len(self.trials_for_family(hypothesis_family_id))

    def put_admission(
        self,
        *,
        event_id: str,
        capability_version_id: str,
        raw_node_id: str,
        run_id: str,
        admitted_at: int,
        purpose: str,
    ) -> str:
        _hash(event_id, "event_id")
        _hash(capability_version_id, "capability_version_id")
        _hash(raw_node_id, "raw_node_id")
        _text(run_id, "run_id")
        _time(admitted_at, "admitted_at")
        _text(purpose, "purpose")
        body = {
            "event_id": event_id,
            "capability_version_id": capability_version_id,
            "raw_node_id": raw_node_id,
            "run_id": run_id,
            "admitted_at": admitted_at,
            "purpose": purpose,
        }
        admission_id = _digest(body)
        encoded = _canon(body)
        with self._lock:
            try:
                with self._connect() as connection:
                    connection.execute("BEGIN IMMEDIATE")
                    graph, _ = self._graph_from(connection)
                    raw = graph.nodes.get(raw_node_id)
                    if (raw is None or raw.kind != "raw_evidence"
                            or raw.external_id != event_id):
                        raise ControlPlaneError(
                            "admission raw provenance node is missing or mismatched"
                        )
                    candidates = self._produced_by(
                        raw_node_id, capability_version_id, graph
                    )
                    if not candidates:
                        raise ControlPlaneError(
                            "admission requires a produced_by edge from the exact capability"
                        )
                    candidates = [edge for edge in candidates if edge.run_id == run_id]
                    if not candidates:
                        raise ControlPlaneError(
                            "provenance edge run_id does not match the admission"
                        )
                    candidates = [
                        edge for edge in candidates if event_id in edge.evidence_hashes
                    ]
                    if not candidates:
                        raise ControlPlaneError(
                            "provenance edge evidence does not include the event"
                        )
                    if len(candidates) != 1:
                        raise ControlPlaneError("admission has ambiguous provenance edges")
                    produced_by = candidates[0]
                    capability_node = graph.nodes.get(produced_by.source_node_id)
                    if capability_node is None:
                        raise ControlPlaneError("admission capability provenance is missing")
                    if (raw.as_of > admitted_at or capability_node.as_of > admitted_at
                            or produced_by.created_at > admitted_at
                            or produced_by.created_at < raw.as_of
                            or produced_by.created_at < capability_node.as_of):
                        raise ControlPlaneError("admission cannot precede its provenance")
                    existing = connection.execute(
                        "SELECT body,digest FROM control_admissions WHERE event_id=?",
                        (event_id,),
                    ).fetchone()
                    if existing is not None:
                        if existing["body"] == encoded and existing["digest"] == admission_id:
                            return existing["digest"]
                        raise ControlPlaneError(
                            "event already has a different capability or admission"
                        )
                    connection.execute(
                        "INSERT INTO control_admissions"
                        "(admission_id,event_id,capability_version_id,raw_node_id,run_id,admitted_at,purpose,body,digest) "
                        "VALUES (?,?,?,?,?,?,?,?,?)",
                        (admission_id, event_id, capability_version_id, raw_node_id,
                         run_id, admitted_at, purpose, encoded, admission_id),
                    )
            except sqlite3.IntegrityError:
                raise ControlPlaneError(
                    "event already has a different capability or admission"
                ) from None
            except sqlite3.OperationalError:
                raise ControlPlaneError("admission write is unavailable") from None
        return admission_id

    def admission_for_event(self, event_id: str, *, as_of: int) -> dict | None:
        _hash(event_id, "event_id")
        _time(as_of, "as_of")
        with self._connect() as connection:
            row = connection.execute(
                "SELECT body,digest FROM control_admissions "
                "WHERE event_id=? AND admitted_at<=? "
                "ORDER BY admitted_at DESC,rowid DESC LIMIT 1",
                (event_id, as_of),
            ).fetchone()
        if row is None:
            return None
        body = _stored_json(row, "admission")
        if _digest(body) != row["digest"]:
            raise ControlPlaneError("admission identity mismatch")
        body["admission_id"] = row["digest"]
        return body

    def invalidate(
        self, node_id: str, *, reason: str, run_id: str, as_of: int
    ) -> tuple[str, ...]:
        _hash(node_id, "node_id")
        _text(reason, "reason")
        _text(run_id, "run_id")
        _time(as_of, "as_of")
        with self._lock:
            self._ensure_current()
            if node_id not in self._dag.nodes:
                raise ControlPlaneError("unknown provenance node")
            closure = (node_id, *self._dag.descendants(node_id))
            with self._connect() as connection:
                for affected in closure:
                    body = {
                        "node_id": affected,
                        "reason": reason,
                        "run_id": run_id,
                        "as_of": as_of,
                        "invalidates": node_id,
                    }
                    invalidation_id = _digest(body)
                    encoded = _canon(body)
                    existing = connection.execute(
                        "SELECT body,digest FROM control_invalidations WHERE invalidation_id=?",
                        (invalidation_id,),
                    ).fetchone()
                    if existing is not None:
                        if existing["body"] != encoded or existing["digest"] != invalidation_id:
                            raise ControlPlaneError("invalidation identity collision")
                        continue
                    connection.execute(
                        "INSERT INTO control_invalidations"
                        "(invalidation_id,node_id,reason,run_id,as_of,body,digest) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (invalidation_id, affected, reason, run_id, as_of, encoded,
                         invalidation_id),
                    )
        return closure

    def invalidated(self, node_id: str, *, as_of: int) -> bool:
        _hash(node_id, "node_id")
        _time(as_of, "as_of")
        with self._lock:
            self._ensure_current()
            if node_id not in self._dag.nodes:
                return False
            affected = (node_id, *self._dag.ancestors(node_id))
            placeholders = ",".join("?" for _ in affected)
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT 1 FROM control_invalidations "
                    f"WHERE node_id IN ({placeholders}) AND as_of<=? LIMIT 1",
                    (*affected, as_of),
                ).fetchone()
            return row is not None
