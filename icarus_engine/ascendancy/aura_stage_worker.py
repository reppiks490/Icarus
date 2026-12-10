"""Durable, explicitly invoked native development-stage execution.

The host owns files, clocks, subprocess limits, immutable reports and evaluator
submission. Trusted fixed measurement modules receive data only. Retained results
are retried before consulting current inputs; abandoned work is never rerun.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib
import math
import os
from pathlib import Path
import platform
import re
import sqlite3
import subprocess
import sys
import time

from ..process_launch import background_kwargs
from .aura_worker import AUTHORITY, canonical, digest, strict_json, _memory_controls, _peak_rss
from .evaluator import _normalize_receipt

HANDLERS = {"LOW_FIDELITY_REPLAY": "aura_replay_worker", "ABLATION": "aura_comparison_worker",
            "WALK_FORWARD": "aura_fitting_worker"}
ORDER = ("CONTRACT_VALIDATION", "SMOKE_NULLS", *HANDLERS)
MAX_INPUT_BYTES = 6_291_456
MAX_REPORT_BYTES = 3_145_728
HOST_SCHEMA = "icarus-aura-stage-host-result-v1"


def implementation_hash(package_root=None):
    """Bind all native Python dependencies, including backtest/runtime/trainer."""
    root = Path(package_root or Path(__file__).resolve().parents[1])
    result = hashlib.sha256()
    paths = sorted(root.rglob("*.py"), key=lambda p: p.relative_to(root).as_posix())
    for path in paths:
        relative = path.relative_to(root).as_posix()
        if "__pycache__" in path.parts:
            continue
        result.update(relative.encode("utf-8") + b"\0")
        result.update(hashlib.sha256(path.read_bytes()).digest())
    return result.hexdigest()


def _handler(stage):
    if stage not in HANDLERS:
        raise ValueError("unsupported native AURA stage")
    return importlib.import_module("." + HANDLERS[stage], __package__)


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("candidate/run identifier must be an exact digest")
    return value


def _error(ex):
    return {"type": type(ex).__name__, "message": str(ex)[:600],
            "reason_code": getattr(ex, "reason_code", None)}


def _artifact_digest(report_raw, receipt_raw):
    # Retained JSON strings require additional escaping in this binding object.
    # The larger explicit serialization allowance does not enlarge worker input
    # or report limits, and preserves hashes of previously accepted artifacts.
    raw = canonical({"report": report_raw, "receipt": receipt_raw},
                    max_bytes=MAX_REPORT_BYTES * 2 + 262_144)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _host_report(manifest, *, state, started_at, finished_at, measurement=None,
                 resource_usage=None, complete=True, error=None, child=None):
    return {"schema_version": HOST_SCHEMA,
            **{key: manifest[key] for key in ("run_id", "candidate_id", "stage", "evaluation_contract_hash",
                                              "implementation_sha256", "parameters_sha256", "registration_sha256")},
            "state": state, "assessment_state": measurement.get("assessment_state") if measurement else "unmeasured",
            "outcome": measurement.get("outcome") if measurement else ("INCONCLUSIVE" if state == "interrupted" and complete else None),
            "metrics": measurement.get("metrics", {}) if measurement else {},
            "measurement_report": measurement, "child_execution": child,
            "started_at": started_at, "finished_at": finished_at,
            "resource_usage": resource_usage, "resource_accounting_complete": complete,
            "error": error, "claim_scope": "bounded development research only",
            "market_performance_qualified": False, **AUTHORITY}


class AuraStageWorker:
    def __init__(self, base_dir, *, evaluator, data_root, dataset_allowlist, worker_timeout=20.0, clock=None):
        if (isinstance(worker_timeout, bool) or not isinstance(worker_timeout, (int, float))
                or not math.isfinite(worker_timeout) or not 0 < worker_timeout <= 30):
            raise ValueError("worker_timeout must be finite and between zero and thirty seconds")
        self.base_dir = Path(base_dir).resolve()
        if evaluator.base_dir.resolve() != self.base_dir:
            raise ValueError("stage worker and evaluator must share a base directory")
        if not isinstance(dataset_allowlist, dict) or len(dataset_allowlist) > 128:
            raise ValueError("dataset allowlist must be a bounded independent mapping")
        self.evaluator = evaluator
        self.data_root = Path(data_root).resolve()
        self.dataset_allowlist = strict_json(canonical(dataset_allowlist))
        self.worker_timeout = float(worker_timeout)
        self._clock = clock or time.time
        self.package_root = Path(__file__).resolve().parents[2]
        self.path = self.base_dir / "research" / "aura_stage_runs.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.locks = self.path.parent / "aura_stage_locks"
        self.locks.mkdir(exist_ok=True)
        with self._connect() as con:
            con.executescript("""
              CREATE TABLE IF NOT EXISTS runs(
                run_id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL, stage TEXT NOT NULL,
                manifest_json TEXT NOT NULL, manifest_sha256 TEXT NOT NULL,
                state TEXT NOT NULL, created_at TEXT NOT NULL, receipt_id TEXT, error TEXT,
                UNIQUE(candidate_id,stage));
              CREATE TABLE IF NOT EXISTS artifacts(
                run_id TEXT PRIMARY KEY, report_json TEXT NOT NULL, receipt_json TEXT,
                artifact_sha256 TEXT NOT NULL, FOREIGN KEY(run_id) REFERENCES runs(run_id));
              CREATE TRIGGER IF NOT EXISTS aura_stage_manifest_update
                BEFORE UPDATE OF run_id,candidate_id,stage,manifest_json,manifest_sha256,created_at ON runs
                BEGIN SELECT RAISE(ABORT,'immutable AURA stage manifest'); END;
              CREATE TRIGGER IF NOT EXISTS aura_stage_run_delete BEFORE DELETE ON runs
                BEGIN SELECT RAISE(ABORT,'immutable AURA stage run'); END;
              CREATE TRIGGER IF NOT EXISTS aura_stage_artifact_update BEFORE UPDATE ON artifacts
                BEGIN SELECT RAISE(ABORT,'immutable AURA stage artifact'); END;
              CREATE TRIGGER IF NOT EXISTS aura_stage_artifact_delete BEFORE DELETE ON artifacts
                BEGIN SELECT RAISE(ABORT,'immutable AURA stage artifact'); END;
            """)

    @contextmanager
    def _connect(self, *, readonly=False):
        con = sqlite3.connect(self.path.as_uri() + "?mode=ro" if readonly else self.path,
                              uri=readonly, timeout=15)
        con.row_factory = sqlite3.Row
        try:
            if readonly:
                con.execute("PRAGMA query_only=ON")
            else:
                con.execute("PRAGMA journal_mode=WAL")
                con.execute("PRAGMA synchronous=FULL")
                con.execute("PRAGMA foreign_keys=ON")
            yield con
            if not readonly:
                con.commit()
        except BaseException:
            if not readonly:
                con.rollback()
            raise
        finally:
            con.close()

    def _now(self):
        return datetime.fromtimestamp(self._clock(), timezone.utc).isoformat().replace("+00:00", "Z")

    @contextmanager
    def _exclusive(self, candidate_id):
        _sha(candidate_id)
        with (self.locks / (candidate_id + ".lock")).open("a+b") as handle:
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
                raise ValueError("another native stage worker is active for this candidate") from ex
            try:
                yield
            finally:
                handle.seek(0)
                if os.name == "nt":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    @staticmethod
    def _receipt(report, manifest):
        evidence = ["aura-stage-run:" + manifest["run_id"],
                    "worker-code-sha256:" + manifest["implementation_sha256"],
                    "protocol-sha256:" + manifest["protocol_sha256"],
                    "registration-sha256:" + manifest["registration_sha256"],
                    "measurement-sha256:" + digest(report["measurement_report"])]
        return {"candidate_id": manifest["candidate_id"],
                "evaluation_contract_hash": manifest["evaluation_contract_hash"],
                "source_repo": manifest["source_repo"], "source_commit": manifest["source_commit"],
                "stage": manifest["stage"], "outcome": report["outcome"],
                "metrics": report["metrics"], "evidence": evidence,
                "resource_usage": report["resource_usage"], "observed_at": report["finished_at"], **AUTHORITY}

    @staticmethod
    def _validate_host(report, manifest):
        if not isinstance(report, dict) or report.get("schema_version") != HOST_SCHEMA:
            raise ValueError("host result schema mismatch")
        for key in ("run_id", "candidate_id", "stage", "evaluation_contract_hash", "implementation_sha256",
                    "parameters_sha256", "registration_sha256"):
            if report.get(key) != manifest[key]:
                raise ValueError("host result identity mismatch")
        if any(report.get(key) is not False for key in AUTHORITY) or report.get("market_performance_qualified") is not False:
            raise ValueError("host result cannot grant authority")
        if report.get("outcome") not in {None, "PASS", "FAIL", "INCONCLUSIVE"}:
            raise ValueError("host result outcome is invalid")
        complete = report.get("resource_accounting_complete")
        if type(complete) is not bool or not isinstance(report.get("resource_usage"), dict):
            raise ValueError("host accounting fields are invalid")
        usage = report["resource_usage"]
        if set(usage) != {"evaluations", "wall_seconds", "cost_units"}:
            raise ValueError("host usage fields differ")
        for key, value in usage.items():
            if value is None and not complete:
                continue
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or value < 0
                    or (key == "evaluations" and (type(value) is not int or value > 1))):
                raise ValueError("host usage is not valid measured accounting")
        measured = report.get("measurement_report")
        if measured is None:
            if report["outcome"] in {"PASS", "FAIL"} or report.get("metrics") != {}:
                raise ValueError("missing child evidence cannot become a measured outcome")
        else:
            _handler(manifest["stage"]).validate_report(measured, manifest)
            if report["metrics"] != measured["metrics"] or report["outcome"] != measured["outcome"]:
                raise ValueError("host changed child measurement")
        canonical(report, max_bytes=MAX_REPORT_BYTES)

    def _read_run(self, run_id):
        with self._connect(readonly=True) as con:
            con.execute("BEGIN")
            row = con.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            artifact = con.execute("SELECT * FROM artifacts WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise RuntimeError("native stage artifact integrity failure: missing run")
        try:
            manifest = strict_json(row["manifest_json"])
            semantic = {k: v for k, v in manifest.items() if k != "run_id"}
            if (digest(manifest) != row["manifest_sha256"] or digest(semantic) != run_id
                    or manifest["run_id"] != run_id or manifest["candidate_id"] != row["candidate_id"]
                    or manifest["stage"] != row["stage"]):
                raise ValueError("manifest binding")
            receipt_raw = None
            if artifact is None:
                if row["state"] != "RUNNING":
                    raise ValueError("missing terminal artifact")
                report = _host_report(manifest, state="running", started_at=row["created_at"], finished_at=None,
                                      resource_usage={"evaluations": None, "wall_seconds": None, "cost_units": None}, complete=False)
            else:
                receipt_raw = artifact["receipt_json"]
                if _artifact_digest(artifact["report_json"], receipt_raw) != artifact["artifact_sha256"]:
                    raise ValueError("retained artifact hash")
                report = strict_json(artifact["report_json"])
                self._validate_host(report, manifest)
                if receipt_raw is not None and canonical(self._receipt(report, manifest)) != receipt_raw:
                    raise ValueError("retained report/receipt binding")
                if row["state"] in {"PENDING", "SUBMITTED"} and receipt_raw is None:
                    raise ValueError("missing retained receipt")
                if row["state"] == "SUBMITTED" and _normalize_receipt(strict_json(receipt_raw))["receipt_id"] != row["receipt_id"]:
                    raise ValueError("submitted receipt identity")
        except (ValueError, KeyError, TypeError, OverflowError) as ex:
            raise RuntimeError("native stage artifact integrity failure") from ex
        report.update(submission_state=row["state"], submission_error=row["error"], receipt_id=row["receipt_id"])
        return report, manifest, receipt_raw

    def _persist(self, manifest, report, state, receipt=None):
        self._validate_host(report, manifest)
        raw = canonical(report, max_bytes=MAX_REPORT_BYTES)
        receipt_raw = canonical(receipt) if receipt is not None else None
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("INSERT INTO artifacts VALUES (?,?,?,?)", (manifest["run_id"], raw, receipt_raw,
                        _artifact_digest(raw, receipt_raw)))
            con.execute("UPDATE runs SET state=? WHERE run_id=?", (state, manifest["run_id"]))

    def _result(self, run_id, *, idempotent, submitted):
        report, manifest, _ = self._read_run(run_id)
        return {"run": report, "candidate": self.evaluator.candidate(manifest["candidate_id"]),
                "idempotent": idempotent, "submitted": submitted, **AUTHORITY}

    def retained_run(self, candidate_id, *, stage):
        """Inspect existing evidence without creating or executing an attempt."""
        _sha(candidate_id)
        if stage not in HANDLERS:
            raise ValueError("unsupported native AURA stage")
        with self._connect(readonly=True) as con:
            row = con.execute("SELECT run_id FROM runs WHERE candidate_id=? AND stage=?",
                              (candidate_id, stage)).fetchone()
        if row is None:
            return None
        report, manifest, receipt_raw = self._read_run(row[0])
        return {"run": report, "manifest": manifest, "receipt_json": receipt_raw}

    @classmethod
    def read_retained_run(cls, base_dir, candidate_id, *, stage):
        """Verify one existing identity without initializing or executing work.

        Display inventories are deliberately bounded. Consumers of a retained
        reference must use this exact lookup, independent of unrelated history.
        """
        _sha(candidate_id)
        if stage not in HANDLERS:
            raise ValueError("unsupported native AURA stage")
        instance = cls.__new__(cls)
        instance.path = Path(base_dir).resolve() / "research" / "aura_stage_runs.sqlite3"
        if not instance.path.exists():
            return None
        try:
            return instance.retained_run(candidate_id, stage=stage)
        except sqlite3.DatabaseError as ex:
            raise RuntimeError("native stage artifact integrity failure: unreadable database") from ex

    def _submit(self, run_id, *, idempotent):
        report, _, raw = self._read_run(run_id)
        if report["submission_state"] != "PENDING" or raw is None:
            raise RuntimeError("native stage submission requires a verified pending receipt")
        try:
            result = self.evaluator.record(strict_json(raw))
        except ValueError as ex:
            with self._connect() as con:
                con.execute("UPDATE runs SET state='BLOCKED',error=? WHERE run_id=?", (str(ex)[:600], run_id))
            return self._result(run_id, idempotent=idempotent, submitted=False)
        with self._connect() as con:
            con.execute("UPDATE runs SET state='SUBMITTED',receipt_id=?,error=NULL WHERE run_id=?",
                        (result["receipt"]["receipt_id"], run_id))
        return self._result(run_id, idempotent=idempotent, submitted=not result["idempotent"])

    def _prerequisites(self, candidate, stage):
        """Require actual retained native artifacts, not a bare earlier PASS."""
        receipts = {}
        for item in self.evaluator.snapshot()["receipts"]:
            if item["candidate_id"] != candidate["candidate_id"]:
                continue
            semantic = {k: v for k, v in item.items() if k != "recorded_at"}
            normalized = _normalize_receipt(semantic)
            if canonical(normalized) != canonical(semantic):
                raise ValueError("retained evaluator receipt integrity differs")
            if item["outcome"] == "PASS":
                receipts[item["stage"]] = normalized
        for required in ORDER[:ORDER.index(stage)]:
            if required not in receipts:
                raise ValueError("required retained native stage PASS is absent")
            expected = receipts[required]
            if required in HANDLERS:
                with self._connect(readonly=True) as con:
                    row = con.execute("SELECT run_id FROM runs WHERE candidate_id=? AND stage=?",
                                      (candidate["candidate_id"], required)).fetchone()
                if row is None:
                    raise ValueError("required retained native stage artifact is absent")
                prior, _, receipt_raw = self._read_run(row[0])
                if prior["submission_state"] != "SUBMITTED" or prior["outcome"] != "PASS":
                    raise ValueError("required retained native stage artifact is not submitted PASS")
            else:
                filename = ("ascendancy_native_validation.sqlite3" if required == "CONTRACT_VALIDATION"
                            else "aura_scientific_runs.sqlite3")
                path = self.base_dir / "research" / filename
                if not path.is_file():
                    raise ValueError("required retained native prerequisite database is absent")
                with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as con:
                    con.row_factory = sqlite3.Row
                    con.execute("PRAGMA query_only=ON")
                    con.execute("BEGIN")
                    if required == "CONTRACT_VALIDATION":
                        rows = con.execute("SELECT * FROM runs WHERE candidate_id=? AND state='SUBMITTED'",
                                           (candidate["candidate_id"],)).fetchall()
                    else:
                        rows = con.execute("SELECT runs.*,artifacts.report_json,artifacts.receipt_json,"
                                           "artifacts.artifact_sha256 FROM runs JOIN artifacts USING(run_id) "
                                           "WHERE candidate_id=? AND state='SUBMITTED'",
                                           (candidate["candidate_id"],)).fetchall()
                matching = [r for r in rows if r["receipt_json"] and
                            _normalize_receipt(strict_json(r["receipt_json"]))["receipt_id"] == expected["receipt_id"]]
                if len(matching) != 1:
                    raise ValueError("required retained native prerequisite artifact is absent or ambiguous")
                prior = matching[0]
                receipt_raw = prior["receipt_json"]
                if digest({"report": prior["report_json"], "receipt": receipt_raw}) != prior["artifact_sha256"]:
                    raise ValueError("retained prerequisite artifact integrity differs")
                measured = strict_json(prior["report_json"])
                if required == "SMOKE_NULLS":
                    from .aura_worker_adapter import AuraScientificWorker
                    manifest = strict_json(prior["manifest_json"])
                    if (digest(manifest) != prior["manifest_sha256"]
                            or digest({k: v for k, v in manifest.items() if k != "run_id"}) != prior["run_id"]):
                        raise ValueError("retained smoke manifest integrity differs")
                    AuraScientificWorker._validate_report(measured, manifest)
                    if canonical(AuraScientificWorker._receipt(measured, manifest)) != receipt_raw:
                        raise ValueError("retained smoke receipt differs from measurement")
                elif (measured.get("metrics", {}).get("candidate_identity_valid") is not True
                      or measured.get("metrics", {}).get("worker_implementation_matches") is not True
                      or measured.get("metrics", {}).get("source_check") != {
                          "local_remote_matches_declared_repo": True, "source_revision_present_locally": True}):
                    raise ValueError("retained contract did not verify declared native source")
                if (measured.get("candidate_id") != candidate["candidate_id"] or measured.get("outcome") != "PASS"
                        or measured.get("stage") != required
                        or measured.get("metrics") != strict_json(receipt_raw)["metrics"]
                        or any(measured.get(key) is not False for key in AUTHORITY)):
                    raise ValueError("retained prerequisite measurement identity differs")
            if canonical(_normalize_receipt(strict_json(receipt_raw))) != canonical(expected):
                raise ValueError("retained native artifact does not bind the evaluator receipt")

    def _manifest(self, candidate, stage):
        from .aura_source_contracts import normalize_registration
        handler = _handler(stage)
        request = candidate["metadata"].get(handler.REQUEST_KEY)
        registrations, error = {}, None
        try:
            request = handler.normalize_request(request)
            for role, spec in handler.required_artifacts(candidate, request).items():
                registration = normalize_registration(self.dataset_allowlist.get(spec["dataset_id"]))
                if registration["sha256"] != spec["sha256"]:
                    raise ValueError("requested artifact differs from independent operator registration")
                registrations[role] = {"dataset_id": spec["dataset_id"], "registration": registration}
        except (ValueError, KeyError, TypeError) as ex:
            error = ex
        bounds = dict(getattr(handler, "DEFAULT_BOUNDS", {
            "max_rows": 4096, "max_folds": 8, "max_features": 8, "max_iterations": 100,
            "max_artifact_bytes": 2_097_152, "max_report_bytes": 2_097_152, "max_wall_seconds": 30}))
        manifest = {"schema_version": "icarus-aura-stage-manifest-v1", "stage": stage,
                    "candidate_id": candidate["candidate_id"],
                    "evaluation_contract_hash": candidate["evaluation_contract"]["contract_hash"],
                    "source_repo": candidate["source_repo"], "source_commit": candidate["source_commit"],
                    "mechanism_sha256": digest(candidate["mechanism"]), "request": request,
                    "parameters_sha256": digest(request), "registrations": registrations,
                    "registration_sha256": digest(registrations),
                    "protocol_sha256": request.get("protocol_sha256", digest(request)) if isinstance(request, dict) else digest(request),
                    "implementation_sha256": implementation_hash(), "bounds": bounds}
        manifest["run_id"] = digest(manifest)
        return manifest, error

    def _execute(self, payload, timeout):
        env = {key: os.environ[key] for key in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL")
               if key in os.environ}
        result = subprocess.run([sys.executable, "-s", "-E", "-m", "icarus_engine.ascendancy.aura_stage_worker"],
                                input=canonical(payload, max_bytes=MAX_INPUT_BYTES), capture_output=True,
                                text=True, encoding="utf-8", errors="strict", env=env, cwd=self.package_root,
                                timeout=timeout, **background_kwargs())
        if result.returncode or len(result.stdout.encode("utf-8")) > MAX_REPORT_BYTES:
            raise ValueError("native stage child did not return a bounded report")
        child = strict_json(result.stdout)
        if not isinstance(child, dict) or set(child) != {"measurement_report", "error", "work_completed", "worker_resources", "runtime"}:
            raise ValueError("native stage child envelope differs")
        if child["measurement_report"] is not None:
            _handler(payload["manifest"]["stage"]).validate_report(child["measurement_report"], payload["manifest"])
        elif child["error"] is None:
            raise ValueError("child omitted both result and error")
        return child

    def run_candidate(self, candidate_id, *, stage):
        _sha(candidate_id)
        if stage not in HANDLERS:
            raise ValueError("unsupported native AURA stage")
        with self._exclusive(candidate_id):
            with self._connect(readonly=True) as con:
                existing = con.execute("SELECT run_id FROM runs WHERE candidate_id=? AND stage=?",
                                       (candidate_id, stage)).fetchone()
            if existing is not None:
                run_id = existing[0]
                previous, manifest, _ = self._read_run(run_id)
                if previous["submission_state"] == "PENDING":
                    return self._submit(run_id, idempotent=True)
                if previous["submission_state"] == "RUNNING":
                    interrupted = _host_report(manifest, state="interrupted", started_at=previous["started_at"],
                        finished_at=self._now(), complete=False,
                        resource_usage={"evaluations": None, "wall_seconds": None, "cost_units": None},
                        error={"type": "AbandonedHost", "message": "Prior owner stopped before retaining child evidence; no automatic rerun.", "reason_code": "UNKNOWN_ACCOUNTING"})
                    self._persist(manifest, interrupted, "INTERRUPTED")
                return self._result(run_id, idempotent=True, submitted=False)
            candidate = self.evaluator.candidate_definition(candidate_id)
            current = self.evaluator.candidate(candidate_id)
            if current["state"] != "EVALUATING" or current["next_stage"] != stage:
                raise ValueError("native stage is not the candidate's eligible evaluator stage")
            started, started_at = time.monotonic(), self._now()
            manifest, admission_error = self._manifest(candidate, stage)
            with self._connect() as con:
                con.execute("INSERT INTO runs VALUES (?,?,?,?,?,'RUNNING',?,NULL,NULL)",
                            (manifest["run_id"], candidate_id, stage, canonical(manifest), digest(manifest), started_at))
            try:
                if admission_error is not None:
                    raise admission_error
                try:
                    self._prerequisites(candidate, stage)
                except RuntimeError as ex:
                    # Native retained-evidence readers report integrity failures
                    # as RuntimeError. At this boundary the child has not been
                    # invoked, so the observed refusal has known zero work.
                    raise ValueError("native prerequisite integrity verification failed: " + str(ex)) from ex
                remaining = current["resource_remaining"]
                if remaining["evaluations"] < 1 or remaining["wall_seconds"] <= 0:
                    raise ValueError("candidate has no remaining native stage budget")
                from .aura_dataset_io import RegisteredDatasetReader
                reader = RegisteredDatasetReader(self.data_root)
                artifacts, provenance = {}, {}
                evaluation_clock = int(self._clock())
                for role, binding in manifest["registrations"].items():
                    registration = binding["registration"]
                    if registration["evaluation_as_of"] > evaluation_clock:
                        raise ValueError("independent registered cutoff is in the future")
                    admitted = reader.read(registration)
                    artifacts[role], provenance[role] = admitted.dataset_json, admitted.provenance_json
                timeout = min(self.worker_timeout, remaining["wall_seconds"], manifest["bounds"]["max_wall_seconds"]) - (time.monotonic() - started)
                if timeout <= 0:
                    raise ValueError("native stage wall budget exhausted during admission")
                payload = {"candidate": candidate, "manifest": manifest, "artifact_json": artifacts,
                           "artifact_provenance_json": provenance, "evaluation_clock": evaluation_clock}
            except (OSError, ValueError, TypeError, UnicodeError, KeyError, sqlite3.DatabaseError) as ex:
                report = _host_report(manifest, state="blocked", started_at=started_at, finished_at=self._now(),
                    resource_usage={"evaluations": 0, "wall_seconds": time.monotonic() - started, "cost_units": 0.0}, error=_error(ex))
                self._persist(manifest, report, "BLOCKED")
                return self._result(manifest["run_id"], idempotent=False, submitted=False)
            child, measured, error = None, None, None
            try:
                child = self._execute(payload, timeout)
                measured, error = child["measurement_report"], child["error"]
                state = measured["state"] if measured is not None else "interrupted"
            except (OSError, ValueError, TypeError, UnicodeError, subprocess.TimeoutExpired, ArithmeticError) as ex:
                state, error = "interrupted", _error(ex)
            usage = {"evaluations": 1, "wall_seconds": time.monotonic() - started, "cost_units": 0.0}
            report = _host_report(manifest, state=state, started_at=started_at, finished_at=self._now(),
                                  measurement=measured, resource_usage=usage, error=error,
                                  child={"envelope": {k: v for k, v in child.items() if k != "measurement_report"} if child else None,
                                         "timeout_seconds": timeout,
                                         "native_work_known": child is not None and child.get("work_completed") is not None})
            receipt = self._receipt(report, manifest) if report["outcome"] is not None else None
            self._persist(manifest, report, "PENDING" if receipt is not None else "BLOCKED", receipt)
            if receipt is not None:
                return self._submit(manifest["run_id"], idempotent=False)
            return self._result(manifest["run_id"], idempotent=False, submitted=False)

    @classmethod
    def read_snapshot(cls, base_dir, *, limit=128):
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("snapshot limit must be an integer between one and 128")
        instance = cls.__new__(cls)
        instance.path = Path(base_dir).resolve() / "research" / "aura_stage_runs.sqlite3"
        if not instance.path.exists():
            return {"available": False, "run_count": 0, "returned_count": 0, "truncated": False,
                    "runs": [], "automatic_execution_enabled": False, **AUTHORITY}
        try:
            with instance._connect(readonly=True) as con:
                con.execute("BEGIN")
                count = con.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
                ids = [r[0] for r in con.execute("SELECT run_id FROM runs ORDER BY created_at,run_id LIMIT ?", (limit,))]
            return {"available": True, "run_count": count, "returned_count": len(ids),
                    "truncated": count > len(ids), "runs": [instance._read_run(r)[0] for r in ids],
                    "automatic_execution_enabled": False, **AUTHORITY}
        except sqlite3.DatabaseError as ex:
            raise RuntimeError("native stage artifact integrity failure: unreadable database") from ex


def main():
    cpu_start = time.process_time()
    limit, resource, memory_reason = _memory_controls()
    report, error, work, raw = None, None, None, b""
    try:
        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("stage input exceeds byte bound")
        payload = strict_json(raw.decode("utf-8"))
        if payload["manifest"]["implementation_sha256"] != implementation_hash():
            raise ValueError("native dependency implementation hash changed before execution")
        handler = _handler(payload["manifest"]["stage"])
        report = handler.evaluate_payload(payload)
        handler.validate_report(report, payload["manifest"])
        work = report.get("work_completed")
        if work is None and "native_replays_started" in report:
            work = {key: report[key] for key in ("native_replays_started", "native_replays_completed")}
    except (ValueError, TypeError, KeyError, ArithmeticError, UnicodeError) as ex:
        report, error, work = None, _error(ex), getattr(ex, "work_completed", None)
    peak, peak_reason = _peak_rss(resource)
    child = {"measurement_report": report, "error": error, "work_completed": work,
             "worker_resources": {"cpu_seconds": time.process_time() - cpu_start, "peak_rss_bytes": peak,
                 "memory_limit_enforced": limit is not None, "memory_limit_bytes": limit,
                 "memory_limit_unavailable_reason": memory_reason, "peak_rss_unavailable_reason": peak_reason,
                 "payload_bytes": len(raw)}, "runtime": {"python": platform.python_version(), "platform": sys.platform}}
    print(canonical(child, max_bytes=MAX_REPORT_BYTES))


if __name__ == "__main__":
    main()
