"""Explicit finite native-stage queue with retained ownership and full inventory.

Only the fixed AuraStageWorker can dispatch work. Contract/smoke receipts are
prerequisites, not queue measurements. Cooperative reservations are serialized
locally; unrelated evaluator writers and actual wall overruns remain outside
that reservation guarantee. OS ownership, rather than a wall-clock lease alone,
distinguishes an active owner from abandoned work. Nothing starts in a constructor.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
import math
import os
from pathlib import Path
import re
import sqlite3
import time

from .aura_trial_ledger import AuraTrialLedger, TERMINAL, ZERO, _study_document
from .aura_worker import AUTHORITY, canonical, digest, strict_json
from .evaluator import EvaluatorCascade, _normalize_receipt
from .foundry import normalize_candidate

STAGES = ("LOW_FIDELITY_REPLAY", "ABLATION", "WALK_FORWARD")
PREREQUISITES = ("CONTRACT_VALIDATION", "SMOKE_NULLS")
MAX_ARTIFACT_BYTES = 65_536
SCHEMA = "icarus-aura-experiment-queue-v1"
USAGE_KEYS = {"evaluations", "wall_seconds", "cost_units"}


class QueueIntegrityError(RuntimeError):
    """Retained queue plans, events, artifacts or ledger acknowledgements differ."""


class _Busy(ValueError):
    pass


def _number(value, name, low=0, high=1e12, *, integer=False):
    try:
        valid = (not isinstance(value, bool) and isinstance(value, (int, float))
                 and math.isfinite(value) and low <= value <= high)
    except OverflowError:
        valid = False
    if not valid or (integer and type(value) is not int):
        raise ValueError(f"{name} must be a bounded finite {'integer' if integer else 'number'}")
    return value if integer else float(value)


def _text(value, name, bound=128):
    if not isinstance(value, str) or not 1 <= len(value) <= bound or not value.isprintable():
        raise ValueError(f"{name} must be bounded printable text")
    return value


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("queue identity must be an exact SHA-256")
    return value


def _usage(value, complete=True):
    if not isinstance(value, dict) or set(value) != USAGE_KEYS or type(complete) is not bool:
        raise ValueError("queue resource usage requires exact fields")
    return {key: None if item is None and not complete else
            _number(item, key, integer=key == "evaluations") for key, item in value.items()}


def _controls(stop_after_stage, max_trials_per_invocation, stage_wall_seconds, max_concurrent_trials):
    if stop_after_stage not in STAGES:
        raise ValueError("queue stop stage must be a fixed native development stage")
    return {"stop_after_stage": stop_after_stage,
            "max_trials_per_invocation": _number(max_trials_per_invocation, "max_trials_per_invocation", 1, 16, integer=True),
            "stage_wall_seconds": _number(stage_wall_seconds, "stage_wall_seconds", .000001, 30),
            "max_concurrent_trials": _number(max_concurrent_trials, "max_concurrent_trials", 1, 16, integer=True)}


def _validate_plan(plan):
    if not isinstance(plan, dict) or set(plan) != {"schema_version", "study_id", "protocol", "proposals", "controls"}:
        raise ValueError("queue plan requires exact fields")
    if plan["schema_version"] != SCHEMA:
        raise ValueError("unsupported queue schema")
    controls = _controls(**plan["controls"])
    if canonical(controls) != canonical(plan["controls"]):
        raise ValueError("queue controls must be normalized")
    proposals, seen = [], set()
    if not isinstance(plan["proposals"], list) or not 1 <= len(plan["proposals"]) <= 128:
        raise ValueError("queue needs one to 128 fixed candidate proposals")
    for item in plan["proposals"]:
        if not isinstance(item, dict) or set(item) != {"candidate_id", "proposal_sha256", "candidate"}:
            raise ValueError("queue candidate proposal binding differs")
        candidate = normalize_candidate(item["candidate"])
        if (canonical(candidate) != canonical(item["candidate"]) or candidate["candidate_id"] != item["candidate_id"]
                or digest(candidate) != item["proposal_sha256"] or item["candidate_id"] in seen):
            raise ValueError("queue candidate identity differs or is duplicated")
        if any(candidate[key] != plan["protocol"][key] for key in ("source_repo", "source_commit")):
            raise ValueError("queue candidates must share the declared study source identity")
        seen.add(item["candidate_id"])
        proposals.append({"candidate_id": item["candidate_id"], "proposal_sha256": item["proposal_sha256"]})
    document = _study_document(plan["protocol"], proposals)
    if canonical(document["protocol"]) != canonical(plan["protocol"]) or digest(document) != plan["study_id"]:
        raise ValueError("queue study binding differs")
    canonical(plan)
    return plan


def _known(results):
    return {key: sum(row["resource_usage"][key] for row in results if row["resource_usage"][key] is not None)
            for key in USAGE_KEYS}


def _accounting(results, *, interrupted=False):
    known = _known(results)
    complete = not interrupted and all(row["resource_accounting_complete"] for row in results)
    usage = known if complete else {key: known[key] if known[key] > 0 else None for key in USAGE_KEYS}
    return {"resource_usage": usage, "known_resource_usage": known,
            "resource_accounting_complete": complete,
            "usage_semantics": "exact_known_attempt_usage" if complete else "known_lower_bounds_with_unknown_remainder"}


class AuraExperimentQueue:
    """A finite operator invocation; no scheduler, background task or provider API."""

    def __init__(self, base_dir, *, evaluator, stage_worker=None):
        self.base_dir = Path(base_dir).resolve()
        if type(evaluator) is not EvaluatorCascade or evaluator.base_dir.resolve() != self.base_dir:
            raise ValueError("queue requires the native evaluator at the same base directory")
        self.evaluator, self.stage_worker = evaluator, stage_worker
        self._check_runner(required=False)
        self.path = self.base_dir / "research" / "aura_experiment_queue.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock_dir = self.path.parent / "aura_queue_locks"
        self.lock_dir.mkdir(exist_ok=True)
        self.ledger = AuraTrialLedger(self.base_dir)
        with self._connect() as con:
            con.executescript("""
              CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY, study_id TEXT NOT NULL UNIQUE, plan_json TEXT NOT NULL,
                created_at REAL NOT NULL);
              CREATE TABLE IF NOT EXISTS events (
                job_id TEXT NOT NULL, sequence INTEGER NOT NULL, event_id TEXT NOT NULL UNIQUE,
                previous_id TEXT NOT NULL, payload_json TEXT NOT NULL,
                PRIMARY KEY(job_id,sequence), FOREIGN KEY(job_id) REFERENCES jobs(job_id));
              CREATE TABLE IF NOT EXISTS artifacts (
                artifact_id TEXT PRIMARY KEY, payload_json TEXT NOT NULL);
              CREATE TRIGGER IF NOT EXISTS aura_queue_event_update BEFORE UPDATE ON events
                BEGIN SELECT RAISE(ABORT,'queue events are immutable'); END;
              CREATE TRIGGER IF NOT EXISTS aura_queue_event_delete BEFORE DELETE ON events
                BEGIN SELECT RAISE(ABORT,'queue events are immutable'); END;
              CREATE TRIGGER IF NOT EXISTS aura_queue_job_update BEFORE UPDATE ON jobs
                BEGIN SELECT RAISE(ABORT,'queue plans are immutable'); END;
              CREATE TRIGGER IF NOT EXISTS aura_queue_job_delete BEFORE DELETE ON jobs
                BEGIN SELECT RAISE(ABORT,'queue plans are immutable'); END;
              CREATE TRIGGER IF NOT EXISTS aura_queue_artifact_update BEFORE UPDATE ON artifacts
                BEGIN SELECT RAISE(ABORT,'queue artifacts are immutable'); END;
              CREATE TRIGGER IF NOT EXISTS aura_queue_artifact_delete BEFORE DELETE ON artifacts
                BEGIN SELECT RAISE(ABORT,'queue artifacts are immutable'); END;
            """)

    def _check_runner(self, *, required=True, controls=None):
        if self.stage_worker is None:
            if required:
                raise ValueError("dispatch requires the fixed native stage worker")
            return
        from .aura_stage_worker import AuraStageWorker
        if (type(self.stage_worker) is not AuraStageWorker or self.stage_worker.base_dir != self.base_dir
                or self.stage_worker.evaluator is not self.evaluator):
            raise ValueError("queue accepts only the native stage worker and its same evaluator")
        if controls and self.stage_worker.worker_timeout > controls["stage_wall_seconds"]:
            raise ValueError("native worker timeout exceeds the frozen queue stage wall bound")

    @contextmanager
    def _connect(self, *, readonly=False, transaction=False):
        con = sqlite3.connect(self.path.as_uri() + "?mode=ro" if readonly else self.path,
                              uri=readonly, timeout=30)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA foreign_keys=ON")
            if readonly:
                con.execute("PRAGMA query_only=ON")
                con.execute("BEGIN")
            else:
                con.execute("PRAGMA journal_mode=WAL")
                con.execute("PRAGMA synchronous=FULL")
                if transaction:
                    con.execute("BEGIN IMMEDIATE")
            yield con
            if not readonly:
                con.commit()
        except BaseException:
            if not readonly:
                con.rollback()
            raise
        finally:
            con.close()

    @contextmanager
    def _owned(self, trial_id):
        _sha(trial_id)
        with (self.lock_dir / (trial_id + ".lock")).open("a+b") as handle:
            if handle.seek(0, os.SEEK_END) == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as ex:
                raise _Busy("queue trial has an active OS owner") from ex
            try:
                yield
            finally:
                handle.seek(0)
                if os.name == "nt":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    @staticmethod
    def _artifact(con, artifact_id):
        _sha(artifact_id)
        row = con.execute("SELECT payload_json FROM artifacts WHERE artifact_id=?", (artifact_id,)).fetchone()
        if row is None or len(row[0].encode()) > MAX_ARTIFACT_BYTES:
            raise ValueError("queue artifact missing or outside bound")
        value = strict_json(row[0])
        if digest(value) != artifact_id:
            raise ValueError("queue artifact binding differs")
        return value

    @staticmethod
    def _save_artifact(con, value):
        raw = canonical(value, max_bytes=MAX_ARTIFACT_BYTES)
        artifact_id = digest(value)
        con.execute("INSERT OR IGNORE INTO artifacts VALUES (?,?)", (artifact_id, raw))
        if AuraExperimentQueue._artifact(con, artifact_id) != value:
            raise QueueIntegrityError("queue artifact integrity failure")
        return artifact_id

    @staticmethod
    def _append(con, snapshot, event, **fields):
        payload = {"event": event, "at": time.time(), **fields}
        sequence = snapshot["event_count"] + 1
        event_id = digest({"job_id": snapshot["job_id"], "sequence": sequence,
                           "previous_id": snapshot["final_event_id"], "payload": payload})
        con.execute("INSERT INTO events VALUES (?,?,?,?,?)", (snapshot["job_id"], sequence, event_id,
                    snapshot["final_event_id"], canonical(payload)))
        return event_id

    def create(self, protocol, candidate_ids, *, stop_after_stage="WALK_FORWARD", max_trials_per_invocation=4,
               stage_wall_seconds=20.0, max_concurrent_trials=4):
        if not isinstance(candidate_ids, list) or not 1 <= len(candidate_ids) <= 128:
            raise ValueError("queue requires one to 128 fixed candidate IDs")
        controls = _controls(stop_after_stage, max_trials_per_invocation, stage_wall_seconds, max_concurrent_trials)
        proposals = []
        for cid in candidate_ids:
            candidate = self.evaluator.candidate_definition(_sha(cid))
            proposals.append({"candidate_id": cid, "candidate": candidate, "proposal_sha256": digest(candidate)})
        declared = [{"candidate_id": row["candidate_id"], "proposal_sha256": row["proposal_sha256"]} for row in proposals]
        document = _study_document(protocol, declared)
        plan = _validate_plan({"schema_version": SCHEMA, "study_id": digest(document),
                               "protocol": document["protocol"], "proposals": proposals, "controls": controls})
        job_id = digest(plan)
        with self._connect(transaction=True) as con:
            for existing in con.execute("SELECT job_id,study_id,plan_json FROM jobs"):
                if existing["job_id"] == job_id:
                    self._snapshot(con, job_id)
                    break
                if existing["study_id"] == plan["study_id"]:
                    raise ValueError("fixed study already has a different queue plan")
                other = _validate_plan(strict_json(existing["plan_json"]))
                if set(candidate_ids) & {row["candidate_id"] for row in other["proposals"]}:
                    raise ValueError("candidate is already bound to another fixed queue")
            else:
                self.ledger.freeze_study(document["protocol"], declared)
                con.execute("INSERT INTO jobs VALUES (?,?,?,?)", (job_id, plan["study_id"], canonical(plan), time.time()))
        return self.snapshot(job_id)

    @classmethod
    def _snapshot(cls, con, job_id):
        row = con.execute("SELECT * FROM jobs WHERE job_id=?", (_sha(job_id),)).fetchone()
        if row is None:
            raise ValueError("unknown queue job")
        try:
            plan = _validate_plan(strict_json(row["plan_json"]))
            if digest(plan) != job_id or plan["study_id"] != row["study_id"]:
                raise ValueError("queue plan identity differs")
            stages = list(STAGES[:STAGES.index(plan["controls"]["stop_after_stage"]) + 1])
            trials = []
            for ordinal, proposal in enumerate(plan["proposals"]):
                trials.append({"ordinal": ordinal, "candidate_id": proposal["candidate_id"],
                    "proposal_sha256": proposal["proposal_sha256"],
                    "trial_id": digest({"study_id": plan["study_id"], "ordinal": ordinal,
                                        "proposal_sha256": proposal["proposal_sha256"]}),
                    "state": "PLANNED", "owner_id": None, "lease_until": None,
                    "prior_native_usage": None, "reservation": {"evaluations": 0, "wall_seconds": 0.0},
                    "inflight": None, "stage_results": [], "terminal_result": None, "terminal_artifact_id": None,
                    "ledger_event_id": None})
            sequence, previous, empty_attempts, cancelled, disabled = 0, "0" * 64, 0, None, None
            for event_row in con.execute("SELECT * FROM events WHERE job_id=? ORDER BY sequence", (job_id,)):
                sequence += 1
                event = strict_json(event_row["payload_json"])
                if (event_row["sequence"] != sequence or event_row["previous_id"] != previous
                        or digest({"job_id": job_id, "sequence": sequence, "previous_id": previous, "payload": event}) != event_row["event_id"]):
                    raise ValueError("queue event chain differs")
                _number(event["at"], "event time", 0, 253_402_300_799)
                kind = event["event"]
                keys = {"event", "at"}
                if kind in {"CLAIM", "RECOVER", "START", "RESULT", "TERMINAL", "LEDGER_ACK"}:
                    ordinal = _number(event.get("ordinal"), "ordinal", 0, len(trials) - 1, integer=True)
                    trial = trials[ordinal]
                    keys.add("ordinal")
                if kind == "CLAIM":
                    keys |= {"worker_id", "prior_native_usage", "reservation", "lease_until"}
                    if trial["state"] != "PLANNED" or cancelled or disabled:
                        raise ValueError("invalid queue claim transition")
                    expected_reservation = {"evaluations": len(stages),
                                            "wall_seconds": len(stages) * plan["controls"]["stage_wall_seconds"]}
                    if event["reservation"] != expected_reservation:
                        raise ValueError("queue claim reservation differs")
                    trial.update(state="CLAIMED", owner_id=_text(event["worker_id"], "worker_id"),
                                 prior_native_usage=_usage(event["prior_native_usage"]), reservation=event["reservation"],
                                 lease_until=_number(event["lease_until"], "lease expiry", event["at"], 253_402_300_799))
                    empty_attempts = 0
                elif kind == "RECOVER":
                    keys |= {"worker_id", "lease_until"}
                    if trial["state"] not in {"CLAIMED", "RUNNING"}:
                        raise ValueError("invalid recovery transition")
                    trial["owner_id"] = _text(event["worker_id"], "worker_id")
                    trial["lease_until"] = _number(event["lease_until"], "lease expiry", event["at"], 253_402_300_799)
                elif kind == "START":
                    keys |= {"stage", "attempt_id", "lease_until"}
                    index = len(trial["stage_results"])
                    if (trial["state"] not in {"CLAIMED", "RUNNING"} or trial["inflight"] is not None
                            or index >= len(stages) or event["stage"] != stages[index]
                            or any(r["outcome"] != "PASS" or r["submission_state"] != "SUBMITTED" for r in trial["stage_results"])):
                        raise ValueError("queue stage order differs")
                    expected = digest({"job_id": job_id, "trial_id": trial["trial_id"], "stage": event["stage"]})
                    if event["attempt_id"] != expected:
                        raise ValueError("queue stage attempt identity differs")
                    trial.update(state="RUNNING", inflight={"stage": event["stage"], "attempt_id": expected},
                                 lease_until=_number(event["lease_until"], "lease expiry", event["at"], 253_402_300_799))
                elif kind == "RESULT":
                    keys.add("artifact_id")
                    result = cls._artifact(con, event["artifact_id"])
                    cls._validate_stage_result(result, job_id, trial)
                    trial["stage_results"].append(result)
                    trial["inflight"] = None
                    empty_attempts = 0
                elif kind == "TERMINAL":
                    keys.add("artifact_id")
                    result = cls._artifact(con, event["artifact_id"])
                    cls._validate_terminal(result, job_id, trial, stages)
                    trial.update(state=result["status"], prior_native_usage=result["prior_native_usage"],
                                 terminal_result=result, terminal_artifact_id=event["artifact_id"], lease_until=None)
                    empty_attempts = 0
                elif kind == "LEDGER_ACK":
                    keys.add("ledger_event_id")
                    if trial["state"] not in TERMINAL or trial["ledger_event_id"] is not None:
                        raise ValueError("invalid ledger acknowledgement transition")
                    trial["ledger_event_id"] = _sha(event["ledger_event_id"])
                elif kind == "EMPTY":
                    keys.add("reason")
                    _text(event["reason"], "empty invocation reason")
                    if cancelled or disabled or any(t["state"] in {"CLAIMED", "RUNNING"} for t in trials):
                        raise ValueError("active or stopped work cannot count as an empty invocation")
                    empty_attempts += 1
                    if empty_attempts >= 3:
                        disabled = "THREE_EMPTY_INVOCATIONS"
                elif kind == "DISABLE":
                    keys.add("reason")
                    if disabled is not None:
                        raise ValueError("queue is already disabled")
                    disabled = _text(event["reason"], "disable reason")
                elif kind == "CANCEL":
                    keys.add("reason")
                    if cancelled is not None:
                        raise ValueError("queue is already cancelled")
                    cancelled = _text(event["reason"], "cancellation reason", 600)
                else:
                    raise ValueError("unsupported queue event")
                if set(event) != keys:
                    raise ValueError("queue event fields differ")
                previous = event_row["event_id"]
            known = {key: sum(_known(t["stage_results"])[key] for t in trials) for key in USAGE_KEYS}
            # RESULT is durable before TERMINAL. Derive the gate from retained
            # evidence too, while continuing to accept older explicit DISABLE
            # events after the terminal result.
            if disabled is None and any(
                    any(not r["resource_accounting_complete"] for r in t["stage_results"])
                    or t["terminal_result"] is not None and not t["terminal_result"]["resource_accounting_complete"]
                    for t in trials):
                disabled = "UNKNOWN_ACCOUNTING"
            complete = (not any(t["inflight"] is not None for t in trials)
                        and all(r["resource_accounting_complete"] for t in trials for r in t["stage_results"])
                        and all(t["terminal_result"] is None or t["terminal_result"]["resource_accounting_complete"] for t in trials))
            reserved = {"evaluations": 0, "wall_seconds": 0.0}
            capacity = {"evaluations": 0, "wall_seconds": 0.0}
            for trial in trials:
                active = trial["state"] in {"CLAIMED", "RUNNING"}
                usage = _known(trial["stage_results"])
                for key in reserved:
                    if active:
                        reserved[key] += max(0, trial["reservation"][key] - usage[key])
                        capacity[key] += max(trial["reservation"][key], usage[key])
                    else:
                        capacity[key] += usage[key]
            overrun = (known["evaluations"] > plan["protocol"]["maximum_evaluations"]
                       or known["wall_seconds"] > plan["protocol"]["maximum_wall_seconds"]
                       or any(t["reservation"]["evaluations"] and (
                           _known(t["stage_results"])["evaluations"] > t["reservation"]["evaluations"]
                           or _known(t["stage_results"])["wall_seconds"] > t["reservation"]["wall_seconds"])
                              for t in trials))
            all_done = all(t["state"] in TERMINAL and t["ledger_event_id"] is not None for t in trials)
            state = "DISABLED" if disabled else "CANCELLED" if cancelled else "COMPLETE" if all_done else "ACTIVE"
            return {"schema_version": SCHEMA, "available": True, "job_id": job_id, "study_id": plan["study_id"],
                    "plan": plan, "state": state, "created_at": row["created_at"], "stages": stages,
                    "trials": trials, "empty_attempts": empty_attempts, "disabled_reason": disabled,
                    "cancellation_reason": cancelled, "event_count": sequence, "final_event_id": previous,
                    "resources": {**{key: known[key] if complete else None for key in USAGE_KEYS},
                                  **{"known_" + key: value for key, value in known.items()}, "accounting_complete": complete},
                    "reservations": reserved, "reserved_capacity": capacity, "resource_overrun": overrun,
                    "resource_scope": "queued_native_stages_only", "automatic_execution_enabled": False,
                    "external_evaluator_writers_controlled": False, "lease_expiry_is_not_ownership_proof": True,
                    "market_performance_qualified": False, **AUTHORITY}
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as ex:
            raise QueueIntegrityError("queue retained integrity failure: " + str(ex)) from ex

    @staticmethod
    def _validate_stage_result(result, job_id, trial):
        keys = {"schema_version", "job_id", "trial_id", "candidate_id", "stage", "attempt_id", "run_id",
                "host_report_sha256", "receipt_id", "submission_state", "state", "assessment_state",
                "outcome", "resource_usage", "resource_accounting_complete", "native_replays_completed", "fits_completed",
                "execution_authorized", "production_decision_authorized"}
        if not isinstance(result, dict) or set(result) != keys or result["schema_version"] != "icarus-aura-queue-stage-v1":
            raise ValueError("queue native result schema differs")
        if (trial["state"] != "RUNNING" or trial["inflight"] is None or result["job_id"] != job_id
                or result["trial_id"] != trial["trial_id"] or result["candidate_id"] != trial["candidate_id"]
                or any(result[key] != trial["inflight"][key] for key in ("stage", "attempt_id"))
                or any(result[key] is not False for key in AUTHORITY)):
            raise ValueError("queue native result identity differs")
        for key in ("run_id", "host_report_sha256"):
            _sha(result[key])
        if result["receipt_id"] is not None:
            _sha(result["receipt_id"])
        if result["submission_state"] not in {"SUBMITTED", "BLOCKED", "INTERRUPTED"}:
            raise ValueError("queue cannot retain an unfinished native result as complete")
        if result["submission_state"] == "SUBMITTED" and result["receipt_id"] is None:
            raise ValueError("submitted queue stage lacks native receipt identity")
        if result["outcome"] not in {None, "PASS", "FAIL", "INCONCLUSIVE"}:
            raise ValueError("invalid native stage outcome")
        usage = _usage(result["resource_usage"], result["resource_accounting_complete"])
        if usage["evaluations"] is not None and usage["evaluations"] > 1:
            raise ValueError("one native stage may consume at most one declared evaluation unit")
        for key in ("native_replays_completed", "fits_completed"):
            if result[key] is not None:
                _number(result[key], key, 0, 16, integer=True)
        _text(result["state"], "native result state", 64)
        _text(result["assessment_state"], "native assessment state", 64)

    @staticmethod
    def _validate_terminal(result, job_id, trial, stages):
        keys = {"schema_version", "job_id", "trial_id", "candidate_id", "status", "reason", "prior_native_usage",
                "stage_run_ids", "resource_usage", "known_resource_usage", "resource_accounting_complete", "usage_semantics",
                "unresolved_inflight", "execution_authorized", "production_decision_authorized"}
        schema = result.get("schema_version") if isinstance(result, dict) else None
        if schema == "icarus-aura-queue-terminal-v2":
            keys.add("prerequisite_evidence")
        if (not isinstance(result, dict) or set(result) != keys
                or schema not in {"icarus-aura-queue-terminal-v1", "icarus-aura-queue-terminal-v2"}):
            raise ValueError("queue terminal artifact schema differs")
        if (trial["state"] in TERMINAL or result["status"] not in TERMINAL or result["job_id"] != job_id
                or result["trial_id"] != trial["trial_id"] or result["candidate_id"] != trial["candidate_id"]
                or any(result[key] is not False for key in AUTHORITY)):
            raise ValueError("queue terminal artifact identity differs")
        _text(result["reason"], "terminal reason", 600)
        _usage(result["prior_native_usage"])
        if trial["prior_native_usage"] is not None and result["prior_native_usage"] != trial["prior_native_usage"]:
            raise ValueError("prior native usage changed")
        if result["stage_run_ids"] != [r["run_id"] for r in trial["stage_results"]]:
            raise ValueError("terminal stage result inventory differs")
        if type(result["unresolved_inflight"]) is not bool or result["unresolved_inflight"] != (trial["inflight"] is not None):
            raise ValueError("terminal inflight accounting differs")
        accounting = _accounting(trial["stage_results"], interrupted=result["unresolved_inflight"])
        if any(canonical(result[key]) != canonical(value) for key, value in accounting.items()):
            raise ValueError("terminal resource accounting differs from retained stages")
        if result["status"] == "COMPLETED_PASS" and (len(trial["stage_results"]) != len(stages)
                or any(r["outcome"] != "PASS" or r["submission_state"] != "SUBMITTED" for r in trial["stage_results"])
                or not accounting["resource_accounting_complete"]):
            raise ValueError("terminal PASS lacks every native stage")
        if result["status"] == "COMPLETED_FAIL" and (not trial["stage_results"]
                or trial["stage_results"][-1]["outcome"] != "FAIL"
                or trial["stage_results"][-1]["submission_state"] != "SUBMITTED"
                or trial["stage_results"][-1]["assessment_state"] != "measured"):
            raise ValueError("terminal FAIL lacks a measured native failure")
        if trial["state"] == "PLANNED" and result["status"] not in {"REFUSED", "CANCELLED_RESOURCE_CAP"}:
            raise ValueError("unclaimed trial cannot acquire an executed outcome")
        if schema == "icarus-aura-queue-terminal-v2":
            evidence = result["prerequisite_evidence"]
            expected_keys = {"schema_version", "candidate_id", "stage", "run_id", "submission_state", "outcome",
                             "receipt_id", "native_report_sha256", "manifest_sha256", "artifact_sha256",
                             "resource_usage", "resource_accounting_complete"}
            if (not isinstance(evidence, dict) or set(evidence) != expected_keys
                    or evidence["schema_version"] != "icarus-aura-queue-prerequisite-v1"
                    or evidence["candidate_id"] != trial["candidate_id"] or evidence["stage"] not in PREREQUISITES
                    or evidence["submission_state"] != "SUBMITTED" or evidence["outcome"] not in {"FAIL", "INCONCLUSIVE"}
                    or evidence["resource_accounting_complete"] is not True
                    or trial["state"] != "PLANNED" or trial["stage_results"] or trial["inflight"] is not None
                    or result["status"] != "REFUSED"
                    or result["reason"] != ("PREREQUISITE_FAILED" if evidence["outcome"] == "FAIL"
                                            else "PREREQUISITE_INCONCLUSIVE")):
                raise ValueError("terminal prerequisite evidence differs")
            for key in ("run_id", "receipt_id", "native_report_sha256", "artifact_sha256"):
                _sha(evidence[key])
            if evidence["stage"] == "SMOKE_NULLS":
                _sha(evidence["manifest_sha256"])
            elif evidence["manifest_sha256"] is not None:
                raise ValueError("contract prerequisite has no native manifest")
            usage = _usage(evidence["resource_usage"])
            if any(usage[key] > result["prior_native_usage"][key] for key in USAGE_KEYS):
                raise ValueError("prerequisite usage exceeds separately retained prior usage")
        elif result["reason"] == "PREREQUISITE_INCONCLUSIVE":
            raise ValueError("inconclusive prerequisite requires retained evidence")

    def _raw_snapshot(self, job_id):
        with self._connect(readonly=True) as con:
            return self._snapshot(con, job_id)

    def snapshot(self, job_id):
        snap = self._raw_snapshot(job_id)
        inventory = self.ledger.snapshot(snap["study_id"])
        self._verify_ledger(snap, inventory)
        self._verify_native(self.base_dir, [snap])
        return {**snap, "trial_inventory": inventory}

    @staticmethod
    def _verify_ledger(snapshot, inventory):
        if inventory["study_id"] != snapshot["study_id"] or len(inventory["trials"]) != len(snapshot["trials"]):
            raise QueueIntegrityError("queue trial ledger integrity binding differs")
        for queue_trial, ledger_trial in zip(snapshot["trials"], inventory["trials"]):
            if any(queue_trial[key] != ledger_trial[key] for key in ("trial_id", "candidate_id", "proposal_sha256", "ordinal")):
                raise QueueIntegrityError("queue trial ledger identity integrity differs")
            if queue_trial["ledger_event_id"] is not None:
                if (ledger_trial["status"] != queue_trial["state"] or not ledger_trial["events"]
                        or ledger_trial["events"][-1]["event_id"] != queue_trial["ledger_event_id"]):
                    raise QueueIntegrityError("queue trial ledger acknowledgement integrity differs")
                event = ledger_trial["events"][-1]
                terminal = queue_trial["terminal_result"]
                if (event["execution_id"] != AuraExperimentQueue._execution_id(queue_trial["trial_id"])
                        or event["artifact_refs"] != ["queue-terminal-sha256:" + queue_trial["terminal_artifact_id"]]
                        or event["resource_usage"] != {**terminal["resource_usage"],
                            "accounting_complete": terminal["resource_accounting_complete"]}):
                    raise QueueIntegrityError("queue trial ledger terminal content integrity differs")

    @staticmethod
    def _verify_native(base_dir, snapshots):
        for snapshot in snapshots:
            for trial in snapshot["trials"]:
                evidence = (trial["terminal_result"] or {}).get("prerequisite_evidence")
                if evidence is not None:
                    candidate = snapshot["plan"]["proposals"][trial["ordinal"]]["candidate"]
                    retained = AuraExperimentQueue._prerequisite_evidence(
                        base_dir, candidate, evidence["stage"], receipt_id=evidence["receipt_id"])
                    if retained != evidence:
                        raise QueueIntegrityError("queue prerequisite evidence integrity differs or is absent")
        required = [(snapshot, trial, stage) for snapshot in snapshots for trial in snapshot["trials"]
                    for stage in trial["stage_results"]]
        if not required:
            return
        from .aura_stage_worker import AuraStageWorker
        path = Path(base_dir) / "research" / "ascendancy_evaluator.sqlite3"
        if not path.is_file():
            raise QueueIntegrityError("queue native receipt integrity failure: evaluator is absent")
        try:
            con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
            try:
                con.execute("PRAGMA query_only=ON")
                con.execute("BEGIN")
                for snapshot, trial, stage in required:
                    retained = AuraStageWorker.read_retained_run(base_dir, trial["candidate_id"], stage=stage["stage"])
                    report = retained["run"] if retained is not None else None
                    if (report is None or report["run_id"] != stage["run_id"]
                            or digest(report) != stage["host_report_sha256"]):
                        raise QueueIntegrityError("queue native artifact integrity differs or is absent")
                    if any(stage[key] != report[key] for key in (
                            "candidate_id", "stage", "receipt_id", "submission_state", "state", "assessment_state",
                            "outcome", "resource_usage", "resource_accounting_complete")):
                        raise QueueIntegrityError("queue native summary integrity differs")
                    if stage["submission_state"] != "SUBMITTED":
                        continue
                    row = con.execute("SELECT semantic_json FROM receipts WHERE receipt_id=?", (stage["receipt_id"],)).fetchone()
                    if row is None:
                        raise QueueIntegrityError("queue native receipt integrity failure: receipt absent")
                    raw = strict_json(row[0])
                    receipt = _normalize_receipt(raw)
                    candidate = snapshot["plan"]["proposals"][trial["ordinal"]]["candidate"]
                    if (canonical(receipt) != canonical(raw) or receipt["receipt_id"] != stage["receipt_id"]
                            or any(receipt[key] != stage[key] for key in ("candidate_id", "stage", "outcome", "resource_usage"))
                            or any(receipt[key] != candidate[key] for key in ("source_repo", "source_commit"))
                            or receipt["evaluation_contract_hash"] != candidate["evaluation_contract"]["contract_hash"]
                            or receipt["metrics"] != report["metrics"]):
                        raise QueueIntegrityError("queue native receipt content integrity differs")
            finally:
                con.close()
        except (sqlite3.DatabaseError, ValueError, KeyError, TypeError) as ex:
            raise QueueIntegrityError("queue native evidence integrity failure") from ex

    @staticmethod
    def _prerequisite_evidence(base_dir, candidate, stage, *, receipt_id=None):
        """Bind a submitted prior screen by receipt/run identity, without work.

        An unchanged evaluator stage can mean either no receipt or a completed
        INCONCLUSIVE screen. Read only the exact native artifact referenced by
        that stage's latest receipt (or the immutable retained receipt on retry).
        """
        if stage not in PREREQUISITES:
            raise ValueError("unsupported queue prerequisite stage")
        base = Path(base_dir).resolve() / "research"
        try:
            with closing(sqlite3.connect((base / "ascendancy_evaluator.sqlite3").as_uri() + "?mode=ro", uri=True)) as con:
                con.execute("PRAGMA query_only=ON")
                if receipt_id is None:
                    row = con.execute("SELECT receipt_id,semantic_json FROM receipts WHERE candidate_id=? AND stage=? "
                                      "ORDER BY observed_at DESC,receipt_id DESC LIMIT 1",
                                      (candidate["candidate_id"], stage)).fetchone()
                else:
                    row = con.execute("SELECT receipt_id,semantic_json FROM receipts WHERE receipt_id=?",
                                      (_sha(receipt_id),)).fetchone()
            if row is None:
                return None
            raw = strict_json(row[1])
            receipt = _normalize_receipt(raw)
            if (canonical(receipt) != canonical(raw) or receipt["receipt_id"] != row[0]
                    or receipt["candidate_id"] != candidate["candidate_id"] or receipt["stage"] != stage
                    or any(receipt[key] != candidate[key] for key in ("source_repo", "source_commit"))
                    or receipt["evaluation_contract_hash"] != candidate["evaluation_contract"]["contract_hash"]):
                raise ValueError("prerequisite evaluator receipt identity differs")
            prefix = "aura-native-run:" if stage == "SMOKE_NULLS" else "native-contract-run:"
            run_ids = [item[len(prefix):] for item in receipt["evidence"] if item.startswith(prefix)]
            if len(run_ids) != 1:
                raise ValueError("prerequisite lacks one exact native run reference")
            run_id = _sha(run_ids[0])
            filename = "aura_scientific_runs.sqlite3" if stage == "SMOKE_NULLS" else "ascendancy_native_validation.sqlite3"
            path = base / filename
            if not path.is_file():
                raise ValueError("retained prerequisite database is absent")
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as con:
                con.row_factory = sqlite3.Row
                con.execute("PRAGMA query_only=ON")
                con.execute("BEGIN")
                if stage == "SMOKE_NULLS":
                    prior = con.execute("SELECT runs.*,artifacts.report_json,artifacts.receipt_json,"
                                        "artifacts.artifact_sha256,artifacts.artifact_bytes FROM runs "
                                        "LEFT JOIN artifacts USING(run_id) WHERE run_id=?", (run_id,)).fetchone()
                else:
                    prior = con.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if prior is None or prior["candidate_id"] != candidate["candidate_id"]:
                raise ValueError("retained prerequisite identity is absent or differs")
            if prior["state"] != "SUBMITTED":
                # A lost native acknowledgement is still pending; this queue
                # does not submit prerequisite receipts or invent completion.
                return None
            report_raw, receipt_raw = prior["report_json"], prior["receipt_json"]
            if not report_raw or not receipt_raw:
                raise ValueError("submitted prerequisite lacks retained artifacts")
            measured = strict_json(report_raw)
            manifest_sha256 = None
            if stage == "SMOKE_NULLS":
                from .aura_worker_adapter import AuraScientificWorker, _artifact_hash
                manifest = strict_json(prior["manifest_json"])
                manifest_sha256 = digest(manifest)
                if (manifest_sha256 != prior["manifest_sha256"] or manifest["run_id"] != run_id
                        or digest({key: value for key, value in manifest.items() if key != "run_id"}) != run_id
                        or len(report_raw.encode()) + len(receipt_raw.encode()) != prior["artifact_bytes"]):
                    raise ValueError("retained prerequisite manifest/size differs")
                AuraScientificWorker._validate_report(measured, manifest)
                if canonical(AuraScientificWorker._receipt(measured, manifest)) != receipt_raw:
                    raise ValueError("retained prerequisite receipt differs from measurement")
            else:
                from .native_validation import _artifact_hash
            if (_artifact_hash(report_raw, receipt_raw) != prior["artifact_sha256"]
                    or canonical(_normalize_receipt(strict_json(receipt_raw))) != canonical(receipt)
                    or measured.get("run_id") != run_id
                    or any(measured.get(key) != receipt[key] for key in
                           ("candidate_id", "stage", "outcome", "metrics", "resource_usage"))
                    or any(measured.get(key) is not False for key in AUTHORITY)
                    or measured.get("resource_accounting_complete", True) is not True):
                raise ValueError("retained prerequisite report/receipt integrity differs")
            return {"schema_version": "icarus-aura-queue-prerequisite-v1", "candidate_id": candidate["candidate_id"],
                    "stage": stage, "run_id": run_id, "submission_state": "SUBMITTED", "outcome": receipt["outcome"],
                    "receipt_id": receipt["receipt_id"], "native_report_sha256": digest(measured),
                    "manifest_sha256": manifest_sha256, "artifact_sha256": prior["artifact_sha256"],
                    "resource_usage": _usage(receipt["resource_usage"]), "resource_accounting_complete": True}
        except (sqlite3.DatabaseError, ValueError, KeyError, TypeError, OverflowError) as ex:
            raise QueueIntegrityError("queue prerequisite evidence integrity failure: " + str(ex)) from ex

    @staticmethod
    def _ledger_owner(job_id):
        return "aura-queue:" + job_id

    @staticmethod
    def _execution_id(trial_id):
        return "queue-trial:" + trial_id

    def _ensure_ledger_running(self, snapshot, trial):
        inventory = self.ledger.snapshot(snapshot["study_id"])
        retained = inventory["trials"][trial["ordinal"]]
        owner = self._ledger_owner(snapshot["job_id"])
        if retained["status"] == "PLANNED":
            self.ledger.claim_trial(snapshot["study_id"], trial["ordinal"], trial["proposal_sha256"], worker_id=owner)
            retained = self.ledger.snapshot(snapshot["study_id"])["trials"][trial["ordinal"]]
        if retained["worker_id"] != owner:
            raise QueueIntegrityError("queue trial ledger owner integrity differs")
        if retained["status"] == "CLAIMED":
            self.ledger.record_event(trial["trial_id"], "RUNNING", self._execution_id(trial["trial_id"]),
                                     ["queue-job-sha256:" + snapshot["job_id"]], ZERO)

    def _sync_terminal(self, job_id, ordinal):
        snapshot = self._raw_snapshot(job_id)
        trial = snapshot["trials"][ordinal]
        if trial["state"] not in TERMINAL or trial["ledger_event_id"] is not None:
            return False
        if trial["reservation"]["evaluations"]:
            self._ensure_ledger_running(snapshot, trial)
        result = trial["terminal_result"]
        event = self.ledger.record_event(trial["trial_id"], result["status"], self._execution_id(trial["trial_id"]),
                    ["queue-terminal-sha256:" + trial["terminal_artifact_id"]],
                    {**result["resource_usage"], "accounting_complete": result["resource_accounting_complete"]})
        with self._connect(transaction=True) as con:
            current = self._snapshot(con, job_id)
            if current["trials"][ordinal]["ledger_event_id"] is None:
                self._append(con, current, "LEDGER_ACK", ordinal=ordinal, ledger_event_id=event["event_id"])
        return True

    def _maybe_close(self, job_id):
        snapshot = self._raw_snapshot(job_id)
        if all(t["state"] in TERMINAL and t["ledger_event_id"] is not None for t in snapshot["trials"]):
            self.ledger.close_study(snapshot["study_id"])

    def _disable(self, job_id, reason):
        with self._connect(transaction=True) as con:
            snapshot = self._snapshot(con, job_id)
            if snapshot["disabled_reason"] is None:
                self._append(con, snapshot, "DISABLE", reason=reason)

    def _finish(self, job_id, ordinal, status, reason, *, prior_usage=None, prerequisite_evidence=None):
        with self._connect(transaction=True) as con:
            snapshot = self._snapshot(con, job_id)
            trial = snapshot["trials"][ordinal]
            if trial["state"] not in TERMINAL:
                prior = trial["prior_native_usage"] if trial["prior_native_usage"] is not None else _usage(prior_usage)
                result = {"schema_version": "icarus-aura-queue-terminal-v1", "job_id": job_id,
                    "trial_id": trial["trial_id"], "candidate_id": trial["candidate_id"], "status": status,
                    "reason": reason, "prior_native_usage": prior,
                    "stage_run_ids": [r["run_id"] for r in trial["stage_results"]],
                    **_accounting(trial["stage_results"], interrupted=trial["inflight"] is not None),
                    "unresolved_inflight": trial["inflight"] is not None, **AUTHORITY}
                if prerequisite_evidence is not None:
                    result.update(schema_version="icarus-aura-queue-terminal-v2",
                                  prerequisite_evidence=prerequisite_evidence)
                self._validate_terminal(result, job_id, trial, snapshot["stages"])
                artifact_id = self._save_artifact(con, result)
                self._append(con, snapshot, "TERMINAL", ordinal=ordinal, artifact_id=artifact_id)
        snapshot = self._raw_snapshot(job_id)
        result = snapshot["trials"][ordinal]["terminal_result"]
        if not result["resource_accounting_complete"]:
            self._disable(job_id, "UNKNOWN_ACCOUNTING")
        elif snapshot["resource_overrun"]:
            self._disable(job_id, "RESOURCE_OVERRUN")
        self._sync_terminal(job_id, ordinal)
        self._maybe_close(job_id)
        return {"ordinal": ordinal, "candidate_id": snapshot["trials"][ordinal]["candidate_id"],
                "status": status, "reason": reason}

    def _claim(self, job_id, ordinal, worker_id, native):
        with self._connect(transaction=True) as con:
            snapshot = self._snapshot(con, job_id)
            trial = snapshot["trials"][ordinal]
            if snapshot["state"] != "ACTIVE" or trial["state"] != "PLANNED":
                return "CHANGED"
            controls = snapshot["plan"]["controls"]
            active = sum(t["state"] in {"CLAIMED", "RUNNING"} for t in snapshot["trials"])
            required = {"evaluations": len(snapshot["stages"]),
                        "wall_seconds": len(snapshot["stages"]) * controls["stage_wall_seconds"]}
            if active >= controls["max_concurrent_trials"]:
                return "BUSY"
            remaining = native["resource_remaining"]
            if any(remaining[key] < value for key, value in required.items()):
                return "CANDIDATE_RESOURCE_CAP"
            if any(snapshot["reserved_capacity"][key] + value > snapshot["plan"]["protocol"]["maximum_" + key]
                   for key, value in required.items()):
                return "BUSY" if active else "STUDY_RESOURCE_CAP"
            self._append(con, snapshot, "CLAIM", ordinal=ordinal, worker_id=worker_id,
                         prior_native_usage=_usage(native["resource_used"]), reservation=required,
                         lease_until=time.time() + required["wall_seconds"] + 30)
        return "CLAIMED"

    def _recover_owner(self, job_id, ordinal, worker_id):
        with self._connect(transaction=True) as con:
            snapshot = self._snapshot(con, job_id)
            trial = snapshot["trials"][ordinal]
            self._append(con, snapshot, "RECOVER", ordinal=ordinal, worker_id=worker_id,
                         lease_until=time.time() + trial["reservation"]["wall_seconds"] + 30)

    def _start_stage(self, job_id, ordinal):
        with self._connect(transaction=True) as con:
            snapshot = self._snapshot(con, job_id)
            trial = snapshot["trials"][ordinal]
            if snapshot["state"] != "ACTIVE":
                return None
            stage = snapshot["stages"][len(trial["stage_results"])]
            attempt_id = digest({"job_id": job_id, "trial_id": trial["trial_id"], "stage": stage})
            self._append(con, snapshot, "START", ordinal=ordinal, stage=stage, attempt_id=attempt_id,
                         lease_until=time.time() + snapshot["plan"]["controls"]["stage_wall_seconds"] + 30)
        return stage

    def _retain_stage(self, job_id, ordinal, run):
        snapshot = self._raw_snapshot(job_id)
        trial = snapshot["trials"][ordinal]
        if trial["inflight"] is None:
            raise QueueIntegrityError("queue result has no in-flight native identity")
        stage = trial["inflight"]["stage"]
        retained = self.stage_worker.retained_run(trial["candidate_id"], stage=stage)
        if retained is None or canonical(retained["run"]) != canonical(run):
            raise QueueIntegrityError("queue result does not match retained native evidence")
        candidate = snapshot["plan"]["proposals"][ordinal]["candidate"]
        manifest = retained["manifest"]
        if (manifest["candidate_id"] != trial["candidate_id"] or manifest["stage"] != stage
                or manifest["evaluation_contract_hash"] != candidate["evaluation_contract"]["contract_hash"]
                or any(manifest[key] != candidate[key] for key in ("source_repo", "source_commit"))):
            raise QueueIntegrityError("queue retained native manifest identity differs")
        measured = run.get("measurement_report") or {}
        work = measured.get("work_completed") or {}
        body = {"schema_version": "icarus-aura-queue-stage-v1", "job_id": job_id,
            "trial_id": trial["trial_id"], "candidate_id": trial["candidate_id"], "stage": stage,
            "attempt_id": trial["inflight"]["attempt_id"], "run_id": run["run_id"],
            "host_report_sha256": digest(run),
            "receipt_id": run["receipt_id"], "submission_state": run["submission_state"], "state": run["state"],
            "assessment_state": run["assessment_state"], "outcome": run["outcome"],
            "resource_usage": _usage(run["resource_usage"], run["resource_accounting_complete"]),
            "resource_accounting_complete": run["resource_accounting_complete"],
            "native_replays_completed": measured.get("native_replays_completed"), "fits_completed": work.get("fits_completed"),
            **AUTHORITY}
        with self._connect(transaction=True) as con:
            current = self._snapshot(con, job_id)
            self._validate_stage_result(body, job_id, current["trials"][ordinal])
            artifact_id = self._save_artifact(con, body)
            self._append(con, current, "RESULT", ordinal=ordinal, artifact_id=artifact_id)

    def _process_trial(self, job_id, ordinal, worker_id):
        snapshot = self._raw_snapshot(job_id)
        trial = snapshot["trials"][ordinal]
        if trial["state"] in TERMINAL:
            synced = self._sync_terminal(job_id, ordinal)
            self._maybe_close(job_id)
            return ({"ordinal": ordinal, "status": trial["state"], "reason": "RETAINED_LEDGER_RECOVERY"}, synced)
        if trial["state"] == "PLANNED":
            if snapshot["state"] != "ACTIVE":
                return None, False
            candidate = self.evaluator.candidate_definition(trial["candidate_id"])
            if digest(candidate) != trial["proposal_sha256"]:
                raise QueueIntegrityError("queue immutable candidate integrity differs")
            native = self.evaluator.candidate(trial["candidate_id"])
            if native["next_stage"] in PREREQUISITES:
                prior = self._prerequisite_evidence(self.base_dir, candidate, native["next_stage"])
                if prior is not None and prior["outcome"] in {"FAIL", "INCONCLUSIVE"}:
                    reason = "PREREQUISITE_FAILED" if prior["outcome"] == "FAIL" else "PREREQUISITE_INCONCLUSIVE"
                    return self._finish(job_id, ordinal, "REFUSED", reason, prior_usage=native["resource_used"],
                                        prerequisite_evidence=prior), True
            if native["state"] == "HALTED_FAILED":
                return self._finish(job_id, ordinal, "REFUSED", "PREREQUISITE_FAILED", prior_usage=native["resource_used"]), True
            if native["state"] == "EVALUATING" and native["next_stage"] in {"CONTRACT_VALIDATION", "SMOKE_NULLS"}:
                return {"ordinal": ordinal, "status": "WAITING", "reason": "PREREQUISITES_PENDING"}, False
            if native["state"] != "EVALUATING" or native["next_stage"] != STAGES[0]:
                return self._finish(job_id, ordinal, "REFUSED", "EXTERNAL_NATIVE_PROGRESS", prior_usage=native["resource_used"]), True
            claim = self._claim(job_id, ordinal, worker_id, native)
            if claim == "BUSY" or claim == "CHANGED":
                return {"ordinal": ordinal, "status": "BUSY", "reason": "ACTIVE_RESERVATIONS"}, False
            if claim in {"CANDIDATE_RESOURCE_CAP", "STUDY_RESOURCE_CAP"}:
                return self._finish(job_id, ordinal, "CANCELLED_RESOURCE_CAP", claim, prior_usage=native["resource_used"]), True
        else:
            self._recover_owner(job_id, ordinal, worker_id)
        snapshot = self._raw_snapshot(job_id)
        self._ensure_ledger_running(snapshot, snapshot["trials"][ordinal])
        recovered_ack = False
        for _ in range(2 * len(snapshot["stages"]) + 3):
            snapshot = self._raw_snapshot(job_id)
            trial = snapshot["trials"][ordinal]
            if trial["inflight"] is not None:
                stage = trial["inflight"]["stage"]
                retained = self.stage_worker.retained_run(trial["candidate_id"], stage=stage)
                if retained is None or retained["run"]["submission_state"] == "RUNNING":
                    return self._finish(job_id, ordinal, "INTERRUPTED", "UNKNOWN_NATIVE_ATTEMPT"), True
                if retained["run"]["submission_state"] == "PENDING":
                    if recovered_ack:
                        return {"ordinal": ordinal, "status": "WAITING", "reason": "NATIVE_ACK_PENDING"}, True
                    recovered_ack = True
                    try:
                        result = self.stage_worker.run_candidate(trial["candidate_id"], stage=stage)
                    except (OSError, ValueError, RuntimeError):
                        return {"ordinal": ordinal, "status": "WAITING", "reason": "NATIVE_ACK_PENDING"}, True
                    run = result["run"]
                else:
                    run = retained["run"]
                self._retain_stage(job_id, ordinal, run)
                continue
            if trial["stage_results"]:
                last = trial["stage_results"][-1]
                if not last["resource_accounting_complete"]:
                    return self._finish(job_id, ordinal, "INTERRUPTED", "UNKNOWN_NATIVE_ACCOUNTING"), True
                if last["submission_state"] != "SUBMITTED" or last["outcome"] is None:
                    return self._finish(job_id, ordinal, "REFUSED", "NATIVE_STAGE_REFUSED"), True
                if last["outcome"] == "FAIL":
                    status = "COMPLETED_FAIL" if last["assessment_state"] == "measured" else "INCONCLUSIVE"
                    return self._finish(job_id, ordinal, status, "NATIVE_STAGE_" + last["outcome"]), True
                if last["outcome"] == "INCONCLUSIVE":
                    return self._finish(job_id, ordinal, "INCONCLUSIVE", "NATIVE_STAGE_INCONCLUSIVE"), True
            if len(trial["stage_results"]) == len(snapshot["stages"]):
                return self._finish(job_id, ordinal, "COMPLETED_PASS", "ALL_DECLARED_NATIVE_STAGES_PASSED"), True
            if snapshot["cancellation_reason"] is not None:
                return self._finish(job_id, ordinal, "REFUSED", "OPERATOR_CANCELLED"), True
            if snapshot["resource_overrun"]:
                self._disable(job_id, "RESOURCE_OVERRUN")
                return self._finish(job_id, ordinal, "REFUSED", "RESOURCE_OVERRUN"), True
            if snapshot["disabled_reason"] is not None:
                return self._finish(job_id, ordinal, "REFUSED", "QUEUE_DISABLED"), True
            stage = snapshot["stages"][len(trial["stage_results"])]
            native = self.evaluator.candidate(trial["candidate_id"])
            if native["state"] != "EVALUATING" or native["next_stage"] != stage:
                return self._finish(job_id, ordinal, "REFUSED", "NATIVE_STATE_CHANGED_OUTSIDE_QUEUE"), True
            if native["resource_remaining"]["evaluations"] < 1 or native["resource_remaining"]["wall_seconds"] <= 0:
                return self._finish(job_id, ordinal, "REFUSED", "NATIVE_BUDGET_CHANGED_OUTSIDE_QUEUE"), True
            stage = self._start_stage(job_id, ordinal)
            if stage is None:
                continue
            try:
                result = self.stage_worker.run_candidate(trial["candidate_id"], stage=stage)
            except (OSError, ValueError, RuntimeError):
                # The already-durable START is inspected on the next loop. No
                # retry may compute again unless a retained PENDING receipt
                # proves that only exact submission remains.
                continue
            self._retain_stage(job_id, ordinal, result["run"])
        raise RuntimeError("finite queue progression bound exceeded")

    def run_once(self, job_id, *, worker_id, max_trials=None):
        _text(worker_id, "worker_id")
        initial = self._raw_snapshot(job_id)
        if (any(t["state"] in {"CLAIMED", "RUNNING"} for t in initial["trials"])
                or initial["state"] == "ACTIVE" and any(t["state"] == "PLANNED" for t in initial["trials"])):
            self._check_runner(controls=initial["plan"]["controls"])
        bound = initial["plan"]["controls"]["max_trials_per_invocation"]
        count = bound if max_trials is None else _number(max_trials, "max_trials", 1, bound, integer=True)
        results, processed, busy = [], 0, False
        for item in initial["trials"]:
            if processed >= count:
                break
            if item["state"] in TERMINAL and item["ledger_event_id"] is not None:
                continue
            if item["state"] == "PLANNED" and initial["state"] != "ACTIVE":
                continue
            try:
                with self._owned(item["trial_id"]):
                    outcome, changed = self._process_trial(job_id, item["ordinal"], worker_id)
            except _Busy:
                busy = True
                continue
            if outcome is not None:
                results.append(outcome)
                busy = busy or outcome["status"] == "BUSY"
            processed += int(changed)
        self._maybe_close(job_id)
        snapshot = self._raw_snapshot(job_id)
        if (processed == 0 and not busy and snapshot["state"] == "ACTIVE"
                and not any(t["state"] in {"CLAIMED", "RUNNING"} for t in snapshot["trials"])
                and any(t["state"] == "PLANNED" for t in snapshot["trials"])):
            with self._connect(transaction=True) as con:
                current = self._snapshot(con, job_id)
                if (current["state"] == "ACTIVE" and not any(t["state"] in {"CLAIMED", "RUNNING"} for t in current["trials"])
                        and any(t["state"] == "PLANNED" for t in current["trials"])):
                    self._append(con, current, "EMPTY", reason="PREREQUISITES_PENDING")
        snapshot = self.snapshot(job_id)
        return {"job_id": job_id, "processed_count": processed, "results": results, "snapshot": snapshot,
                "idempotent": initial["final_event_id"] == snapshot["final_event_id"],
                "automatic_execution_enabled": False, **AUTHORITY}

    def cancel(self, job_id, *, reason):
        _text(reason, "cancellation reason", 600)
        with self._connect(transaction=True) as con:
            snapshot = self._snapshot(con, job_id)
            if snapshot["state"] == "COMPLETE":
                return self.snapshot(job_id)
            if snapshot["cancellation_reason"] is None:
                self._append(con, snapshot, "CANCEL", reason=reason)
            elif snapshot["cancellation_reason"] != reason:
                raise ValueError("queue already has a different immutable cancellation reason")
        for trial in self._raw_snapshot(job_id)["trials"]:
            try:
                with self._owned(trial["trial_id"]):
                    current = self._raw_snapshot(job_id)["trials"][trial["ordinal"]]
                    if current["state"] == "PLANNED":
                        native = self.evaluator.candidate(current["candidate_id"])
                        self._finish(job_id, current["ordinal"], "REFUSED", "OPERATOR_CANCELLED",
                                     prior_usage=native["resource_used"])
                    elif current["state"] in TERMINAL:
                        self._sync_terminal(job_id, current["ordinal"])
            except _Busy:
                # A live owner completes its current bounded call and observes
                # the cancellation before any additional native stage starts.
                continue
        self._maybe_close(job_id)
        return self.snapshot(job_id)

    @classmethod
    def read_snapshot(cls, base_dir):
        instance = cls.__new__(cls)
        instance.base_dir = Path(base_dir).resolve()
        instance.path = instance.base_dir / "research" / "aura_experiment_queue.sqlite3"
        if not instance.path.exists():
            return {"available": False, "jobs": [], "automatic_execution_enabled": False, **AUTHORITY}
        try:
            with instance._connect(readonly=True) as con:
                jobs = [cls._snapshot(con, row[0]) for row in con.execute("SELECT job_id FROM jobs ORDER BY created_at,job_id")]
            ledgers = {row["study_id"]: row for row in AuraTrialLedger.read_snapshot(instance.base_dir)["studies"]}
            for job in jobs:
                if job["study_id"] not in ledgers:
                    raise QueueIntegrityError("queue trial ledger integrity failure: study absent")
                cls._verify_ledger(job, ledgers[job["study_id"]])
                job["trial_inventory"] = ledgers[job["study_id"]]
            cls._verify_native(instance.base_dir, jobs)
            return {"available": True, "jobs": jobs, "automatic_execution_enabled": False, **AUTHORITY}
        except sqlite3.DatabaseError as ex:
            raise QueueIntegrityError("queue database integrity failure") from ex
