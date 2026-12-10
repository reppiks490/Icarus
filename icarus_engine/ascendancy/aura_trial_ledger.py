"""Append-only prospective trial inventory and explicitly conditional arithmetic.

The local hash chain detects alteration against its retained bindings. It is not
an external signature, proof of undisclosed search history, or market authority.
Every planned slot remains in the family, including refusals and interruptions.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import math
from pathlib import Path
import re
import sqlite3

from .aura_worker import canonical, digest, strict_json

TERMINAL = frozenset({"COMPLETED_PASS", "COMPLETED_FAIL", "INCONCLUSIVE", "REFUSED",
                      "ERROR", "INTERRUPTED", "CANCELLED_RESOURCE_CAP"})
TRANSITIONS = {
    "PLANNED": {"CLAIMED", "REFUSED", "CANCELLED_RESOURCE_CAP"},
    "CLAIMED": {"RUNNING", "REFUSED", "ERROR", "INTERRUPTED", "CANCELLED_RESOURCE_CAP"},
    "RUNNING": set(TERMINAL) - {"CANCELLED_RESOURCE_CAP"},
}
ZERO = {"evaluations": 0, "wall_seconds": 0.0, "cost_units": 0.0, "accounting_complete": True}
AUTHORITY = {"external_history_verified": False, "market_performance_qualified": False,
             "execution_authorized": False, "production_decision_authorized": False}
_LEGACY_CLOSURE_SCHEMA = "icarus-aura-trial-closure-v1"
_CLOSURE_SCHEMA = "icarus-aura-trial-closure-v2"


class TrialLedgerIntegrityError(RuntimeError):
    """The retained study, event chain, or closure no longer verifies."""


def _text(value, name, limit=256):
    if not isinstance(value, str) or not value or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError(f"{name} must be bounded nonempty text")
    return value


def _sha(value, length=64):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{" + str(length) + r"}", value):
        raise ValueError("invalid exact digest")
    return value


def _number(value, name, *, minimum=0, maximum=1e12, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    try:
        valid = math.isfinite(value) and minimum <= value <= maximum
    except OverflowError:
        valid = False
    if not valid or (integer and not isinstance(value, int)):
        raise ValueError(f"{name} is outside its finite bound")
    return value if integer else float(value)


def _usage(value):
    if not isinstance(value, dict) or set(value) != set(ZERO) or type(value["accounting_complete"]) is not bool:
        raise ValueError("resource usage requires exact accounting fields")
    result = {"accounting_complete": value["accounting_complete"]}
    for key in ("evaluations", "wall_seconds", "cost_units"):
        item = value[key]
        if item is None and not value["accounting_complete"]:
            result[key] = None
        else:
            result[key] = _number(item, key, integer=key == "evaluations")
    return result


def _study_document(protocol, proposals):
    keys = {"schema_version", "name", "source_repo", "source_commit", "dataset_sha256", "alpha",
            "history_scope", "stopping_rule", "maximum_evaluations", "maximum_wall_seconds"}
    if not isinstance(protocol, dict) or set(protocol) != keys:
        raise ValueError("study protocol requires exact preregistered fields")
    if (protocol["schema_version"] != "icarus-aura-fixed-study-v1"
            or protocol["history_scope"] != "prospective_controlled_runner"
            or protocol["stopping_rule"] != "all_planned_or_resource_cap"):
        raise ValueError("unsupported prospective study contract")
    normalized = dict(protocol)
    _text(protocol["name"], "study name", 128)
    _text(protocol["source_repo"], "source repository", 256)
    _sha(protocol["source_commit"], 40)
    _sha(protocol["dataset_sha256"])
    normalized["alpha"] = _number(protocol["alpha"], "alpha", minimum=1e-12, maximum=1 - 1e-12)
    normalized["maximum_evaluations"] = _number(protocol["maximum_evaluations"], "maximum_evaluations", integer=True, maximum=100_000)
    normalized["maximum_wall_seconds"] = _number(protocol["maximum_wall_seconds"], "maximum_wall_seconds", maximum=604_800)
    if not isinstance(proposals, list) or not 1 <= len(proposals) <= 128:
        raise ValueError("study requires one to 128 fixed proposal slots")
    planned = []
    for proposal in proposals:
        if not isinstance(proposal, dict) or set(proposal) != {"proposal_sha256", "candidate_id"}:
            raise ValueError("proposal requires exact binding fields")
        _sha(proposal["proposal_sha256"])
        if proposal["candidate_id"] is not None:
            _text(proposal["candidate_id"], "candidate_id", 128)
        planned.append(dict(proposal))
    if len({p["proposal_sha256"] for p in planned}) != len(planned):
        raise ValueError("duplicate proposal digests are not separate planned hypotheses")
    return {"protocol": normalized, "planned_proposals": planned}


def _closure_payload(inventory, *, schema_version=_CLOSURE_SCHEMA):
    if schema_version == _LEGACY_CLOSURE_SCHEMA:
        # Existing immutable closures are verified in their original format,
        # without rewriting their bytes or changing their retained identity.
        return {key: inventory[key] for key in ("study_id", "final_event_id", "trials", "resources")}
    if schema_version != _CLOSURE_SCHEMA:
        raise ValueError("unsupported closure schema")
    # Each admitted event fits the canonical byte bound, but their aggregate
    # need not. Preserve full history in the ledger/inventory and bind its
    # ordered per-event digests here instead of serializing that history again.
    # Hash complete event records rather than trusting their supplied event_id:
    # fixed_family_adjustments also receives detached inventories.
    trials = []
    for trial in inventory["trials"]:
        events = trial["events"]
        trials.append({**{key: value for key, value in trial.items() if key != "events"},
                       "event_count": len(events),
                       "terminal_event_id": events[-1]["event_id"] if events else None,
                       "events_sha256": digest([digest(event) for event in events])})
    return {"schema_version": _CLOSURE_SCHEMA, "study_id": inventory["study_id"],
            "protocol_sha256": digest(inventory["protocol"]),
            "final_event_id": inventory["final_event_id"], "trials": trials,
            "resources": inventory["resources"]}


class AuraTrialLedger:
    """Transactional ownership and immutable events for explicitly invoked work."""

    def __init__(self, base_dir):
        self.path = Path(base_dir).resolve() / "research" / "aura_trials.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.executescript("""
              CREATE TABLE IF NOT EXISTS studies (
                study_id TEXT PRIMARY KEY, document_json TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS events (
                study_id TEXT NOT NULL, trial_id TEXT NOT NULL, sequence INTEGER NOT NULL,
                event_id TEXT NOT NULL UNIQUE, previous_id TEXT NOT NULL, payload_json TEXT NOT NULL,
                PRIMARY KEY(study_id,sequence), FOREIGN KEY(study_id) REFERENCES studies(study_id));
              CREATE TABLE IF NOT EXISTS closures (
                study_id TEXT PRIMARY KEY, closure_sha256 TEXT NOT NULL, payload_json TEXT NOT NULL,
                FOREIGN KEY(study_id) REFERENCES studies(study_id));
              CREATE TRIGGER IF NOT EXISTS aura_trial_event_update BEFORE UPDATE ON events
                BEGIN SELECT RAISE(ABORT,'trial events are immutable'); END;
              CREATE TRIGGER IF NOT EXISTS aura_trial_event_delete BEFORE DELETE ON events
                BEGIN SELECT RAISE(ABORT,'trial events are immutable'); END;
              CREATE TRIGGER IF NOT EXISTS aura_trial_study_update BEFORE UPDATE ON studies
                BEGIN SELECT RAISE(ABORT,'trial studies are immutable'); END;
              CREATE TRIGGER IF NOT EXISTS aura_trial_study_delete BEFORE DELETE ON studies
                BEGIN SELECT RAISE(ABORT,'trial studies are immutable'); END;
              CREATE TRIGGER IF NOT EXISTS aura_trial_closure_update BEFORE UPDATE ON closures
                BEGIN SELECT RAISE(ABORT,'trial closures are immutable'); END;
              CREATE TRIGGER IF NOT EXISTS aura_trial_closure_delete BEFORE DELETE ON closures
                BEGIN SELECT RAISE(ABORT,'trial closures are immutable'); END;
            """)

    def _connect(self, *, readonly=False):
        con = sqlite3.connect(self.path.as_uri() + "?mode=ro" if readonly else self.path,
                              uri=readonly, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        if readonly:
            con.execute("PRAGMA query_only=ON")
        return con

    @contextmanager
    def _transaction(self):
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    def freeze_study(self, protocol, planned_proposals):
        document = _study_document(protocol, planned_proposals)
        study_id = digest(document)
        raw = canonical(document)
        with self._transaction() as con:
            con.execute("INSERT OR IGNORE INTO studies VALUES (?,?)", (study_id, raw))
            return self._snapshot(con, study_id)

    @staticmethod
    def _snapshot(con, study_id):
        row = con.execute("SELECT * FROM studies WHERE study_id=?", (study_id,)).fetchone()
        if row is None:
            raise ValueError("unknown study")
        try:
            document = strict_json(row["document_json"])
            normalized = _study_document(document["protocol"], document["planned_proposals"])
            if document != normalized or digest(document) != study_id:
                raise ValueError("study binding differs")
            trials = []
            for ordinal, proposal in enumerate(document["planned_proposals"]):
                trials.append({"trial_id": digest({"study_id": study_id, "ordinal": ordinal,
                                                    "proposal_sha256": proposal["proposal_sha256"]}),
                               "ordinal": ordinal, **proposal, "status": "PLANNED", "worker_id": None,
                               "events": []})
            by_id = {t["trial_id"]: t for t in trials}
            previous, sequence = "0" * 64, 0
            usage_rows = []
            for event in con.execute("SELECT * FROM events WHERE study_id=? ORDER BY sequence", (study_id,)):
                sequence += 1
                payload = strict_json(event["payload_json"])
                if (set(payload) != {"trial_id", "event", "execution_id", "artifact_refs", "resource_usage", "worker_id"}
                        or event["sequence"] != sequence or event["previous_id"] != previous
                        or payload["trial_id"] != event["trial_id"] or event["trial_id"] not in by_id):
                    raise ValueError("event chain binding differs")
                expected = digest({"study_id": study_id, "sequence": sequence,
                                   "previous_id": previous, "payload": payload})
                if event["event_id"] != expected:
                    raise ValueError("event hash differs")
                trial = by_id[event["trial_id"]]
                if payload["event"] not in TRANSITIONS.get(trial["status"], set()):
                    raise ValueError("invalid retained transition")
                _text(payload["execution_id"], "execution_id")
                if not isinstance(payload["artifact_refs"], list) or len(payload["artifact_refs"]) > 128:
                    raise ValueError("invalid artifact references")
                for ref in payload["artifact_refs"]:
                    _text(ref, "artifact reference", 1024)
                usage = _usage(payload["resource_usage"])
                if payload["event"] not in TERMINAL and usage != ZERO:
                    raise ValueError("nonterminal events cannot charge resources")
                if payload["event"] == "CLAIMED":
                    trial["worker_id"] = _text(payload["worker_id"], "worker_id", 128)
                elif payload["worker_id"] != trial["worker_id"]:
                    raise ValueError("event owner differs")
                trial["status"] = payload["event"]
                trial["events"].append({"event_id": expected, "sequence": sequence, **payload})
                usage_rows.append(usage)
                previous = expected
            resources = {"accounting_complete": all(u["accounting_complete"] for u in usage_rows)}
            for key in ("evaluations", "wall_seconds", "cost_units"):
                resources["known_" + key] = sum(u[key] for u in usage_rows if u[key] is not None)
                resources[key] = resources["known_" + key] if resources["accounting_complete"] else None
            result = {"schema_version": "icarus-aura-trial-inventory-v1", "available": True,
                      "study_id": study_id, "protocol": document["protocol"],
                      "history_scope": document["protocol"]["history_scope"], "planned_count": len(trials),
                      "terminal_count": sum(t["status"] in TERMINAL for t in trials), "trials": trials,
                      "resources": resources, "final_event_id": previous, "complete": False,
                      "closure_sha256": None, "closure_schema_version": None, **AUTHORITY}
            closure = con.execute("SELECT * FROM closures WHERE study_id=?", (study_id,)).fetchone()
            if closure is not None:
                retained_payload = strict_json(closure["payload_json"])
                if not isinstance(retained_payload, dict):
                    raise ValueError("closure payload must be an object")
                closure_schema = retained_payload.get("schema_version", _LEGACY_CLOSURE_SCHEMA)
                expected_payload = _closure_payload(result, schema_version=closure_schema)
                if (result["terminal_count"] != len(trials)
                        or retained_payload != expected_payload
                        or closure["closure_sha256"] != digest(expected_payload)):
                    raise ValueError("closure binding differs")
                result.update(complete=True, closure_sha256=closure["closure_sha256"],
                              closure_schema_version=closure_schema)
            return result
        except (ValueError, KeyError, TypeError, OverflowError) as ex:
            raise TrialLedgerIntegrityError("trial ledger verification failed: " + str(ex)) from ex

    def snapshot(self, study_id):
        with self._connect(readonly=True) as con:
            con.execute("BEGIN")
            return self._snapshot(con, study_id)

    @classmethod
    def read_snapshot(cls, base_dir):
        instance = cls.__new__(cls)
        instance.path = Path(base_dir).resolve() / "research" / "aura_trials.sqlite3"
        if not instance.path.exists():
            return {"available": False, "studies": [], **AUTHORITY}
        try:
            with instance._connect(readonly=True) as con:
                con.execute("BEGIN")
                ids = [r[0] for r in con.execute("SELECT study_id FROM studies ORDER BY study_id")]
                return {"available": True, "studies": [cls._snapshot(con, sid) for sid in ids], **AUTHORITY}
        except sqlite3.DatabaseError as ex:
            raise TrialLedgerIntegrityError("trial ledger is unreadable") from ex

    @staticmethod
    def _append(con, inventory, trial, event, execution_id, artifact_refs, resource_usage, worker_id):
        _text(execution_id, "execution_id")
        if not isinstance(artifact_refs, list) or len(artifact_refs) > 128:
            raise ValueError("artifact_refs must be a bounded list")
        for ref in artifact_refs:
            _text(ref, "artifact reference", 1024)
        payload = {"trial_id": trial["trial_id"], "event": event, "execution_id": execution_id,
                   "artifact_refs": list(artifact_refs), "resource_usage": _usage(resource_usage),
                   "worker_id": worker_id}
        for old in trial["events"]:
            if old["event"] == event and old["execution_id"] == execution_id:
                if {k: old[k] for k in payload} != payload:
                    raise ValueError("event identity already has different content")
                return {**old, "idempotent": True}
        if inventory["complete"] or event not in TRANSITIONS.get(trial["status"], set()):
            raise ValueError("invalid trial transition or closed study")
        if event not in TERMINAL and payload["resource_usage"] != ZERO:
            raise ValueError("nonterminal events cannot charge resources")
        sequence = sum(len(t["events"]) for t in inventory["trials"]) + 1
        event_id = digest({"study_id": inventory["study_id"], "sequence": sequence,
                           "previous_id": inventory["final_event_id"], "payload": payload})
        con.execute("INSERT INTO events VALUES (?,?,?,?,?,?)", (inventory["study_id"], trial["trial_id"],
                    sequence, event_id, inventory["final_event_id"], canonical(payload)))
        return {"event_id": event_id, "sequence": sequence, **payload, "idempotent": False}

    def claim_trial(self, study_id, ordinal, proposal_sha256, *, worker_id):
        _text(worker_id, "worker_id", 128)
        _number(ordinal, "ordinal", integer=True, maximum=127)
        with self._transaction() as con:
            inventory = self._snapshot(con, study_id)
            if ordinal >= len(inventory["trials"]):
                raise ValueError("unknown proposal ordinal")
            trial = inventory["trials"][ordinal]
            if trial["proposal_sha256"] != proposal_sha256:
                raise ValueError("proposal digest differs from the frozen study")
            if trial["status"] == "CLAIMED" and trial["worker_id"] == worker_id:
                return {**trial, "idempotent": True}
            if trial["status"] != "PLANNED":
                raise ValueError("trial is already owned or terminal")
            self._append(con, inventory, trial, "CLAIMED", "claim:" + worker_id, [], ZERO, worker_id)
            return {**trial, "status": "CLAIMED", "worker_id": worker_id, "idempotent": False}

    def record_event(self, trial_id, event, execution_id, artifact_refs, resource_usage):
        with self._transaction() as con:
            found = None
            for row in con.execute("SELECT study_id FROM studies ORDER BY study_id"):
                inventory = self._snapshot(con, row[0])
                for trial in inventory["trials"]:
                    if trial["trial_id"] == trial_id:
                        found = inventory, trial
                        break
                if found:
                    break
            if found is None:
                raise ValueError("unknown trial")
            inventory, trial = found
            return self._append(con, inventory, trial, event, execution_id, artifact_refs,
                                resource_usage, trial["worker_id"])

    def close_study(self, study_id):
        with self._transaction() as con:
            inventory = self._snapshot(con, study_id)
            if inventory["complete"]:
                return inventory
            if inventory["terminal_count"] != inventory["planned_count"]:
                raise ValueError("every planned trial must be terminal before closure")
            payload = _closure_payload(inventory)
            con.execute("INSERT INTO closures VALUES (?,?,?)", (study_id, digest(payload), canonical(payload)))
            return self._snapshot(con, study_id)


def exact_positive_group_tail(successes, groups):
    """One-sided binomial tail; validity requires declared independent fair signs.

    Ties count as failures. This addresses positive-group probability, not mean
    gain, profitability, temporal dependence, or an adaptive stopping rule.
    """
    _number(groups, "groups", minimum=1, maximum=512, integer=True)
    _number(successes, "successes", maximum=groups, integer=True)
    numerator = sum(math.comb(groups, j) for j in range(successes, groups + 1))
    return {"p_value": numerator / 2 ** groups, "successes": successes, "groups": groups,
            "method": "exact_one_sided_binomial_positive_group_tail_v1",
            "assumptions": ["independent group signs", "null positive probability at most one half",
                            "fixed group count and analysis", "ties count as failures"],
            "assumptions_verified": False}


def fixed_family_adjustments(inventory, raw_p_values):
    """Arithmetic only; all preregistered slots count and missing tests receive 1."""
    if (not isinstance(inventory, dict) or inventory.get("complete") is not True
            or not inventory.get("closure_sha256")):
        raise ValueError("a complete closed study is required")
    document = _study_document(inventory["protocol"], [
        {key: trial[key] for key in ("proposal_sha256", "candidate_id")} for trial in inventory["trials"]])
    if digest(document) != inventory["study_id"]:
        raise ValueError("closed study protocol/proposal binding differs")
    closure_schema = inventory.get("closure_schema_version", _LEGACY_CLOSURE_SCHEMA)
    if inventory["closure_sha256"] != digest(_closure_payload(inventory, schema_version=closure_schema)):
        raise ValueError("closed inventory binding differs")
    ids = [t["trial_id"] for t in inventory["trials"]]
    if (not ids or len(ids) != len(set(ids)) or len(ids) != inventory["planned_count"]
            or any(t["status"] not in TERMINAL for t in inventory["trials"])):
        raise ValueError("closed family must retain every terminal planned slot")
    if not isinstance(raw_p_values, dict) or set(raw_p_values) - set(ids):
        raise ValueError("p-values include an unknown trial")
    values = {tid: _number(raw_p_values.get(tid, 1.0), "p_value", maximum=1) for tid in ids}
    size = len(ids)
    bonferroni = {tid: min(1.0, size * value) for tid, value in values.items()}
    holm, running = {}, 0.0
    for rank, tid in enumerate(sorted(ids, key=lambda key: (values[key], key))):
        running = min(1.0, max(running, (size - rank) * values[tid]))
        holm[tid] = running
    return {"family_size": size, "raw_p_values": values, "bonferroni": bonferroni, "holm": holm,
            "formal_error_control_established": False, "external_history_verified": False,
            "limitations": ["Validity of individual p-values is not established by multiplication.",
                            "Unlogged or adaptive external search is outside this prospective inventory.",
                            "A local hash chain is not external authenticity."], **AUTHORITY}
