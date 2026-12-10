"""Explicit, retry-safe SMOKE_NULLS execution through the existing evaluator.

The operator supplies the dataset registry independently of candidate metadata.
This adapter never adds an executor permission, starts a background service,
collects data, trains a model, or reads a protected partition. Only the bounded
native declarative worker can produce a submission through this interface.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time
from typing import Any, Mapping

from ..process_launch import background_kwargs
from .aura_worker import (
    AUTHORITY, MAX_DATASET_BYTES, MAX_REPORT_BYTES, MAX_ROWS, SCHEMA_VERSION, STAGE,
    canonical, digest, implementation_hash, normalize_allowlist, normalize_mechanism,
    normalize_request, report_base, run_manifest, strict_json,
)
from .evaluator import EvaluatorCascade
from .aura_dataset_io import RegisteredDatasetReader, _WindowsDatasetHandles
from .aura_source_contracts import validate_bound_provenance, validate_retained_source_binding
from .aura_temporal import validate_observation_rows

_LOCK = threading.RLock()



def _artifact_hash(report_raw: str, receipt_raw: str | None) -> str:
    return digest({"report": report_raw, "receipt": receipt_raw})


class AuraScientificWorker:
    """Run one immutable candidate once; preserve its exact result on retry.

    ``dataset_allowlist`` maps dataset IDs to operator-controlled registrations
    with exact ``relative_path``, ``sha256``, ``partition='development'``,
    ``data_kind`` and integer ``evaluation_as_of``. No directory is scanned and
    candidates cannot enroll files. Iteration requires a new candidate identity.
    """

    def __init__(self, base_dir, *, evaluator: EvaluatorCascade, data_root,
                 dataset_allowlist, worker_timeout=5.0, max_rows=MAX_ROWS, clock=None):
        if (isinstance(worker_timeout, bool) or not isinstance(worker_timeout, (int, float))
                or not math.isfinite(worker_timeout) or not 0 < worker_timeout <= 5):
            raise ValueError("worker_timeout must be between zero and five seconds")
        if isinstance(max_rows, bool) or not isinstance(max_rows, int) or not 16 <= max_rows <= MAX_ROWS:
            raise ValueError(f"max_rows must be between 16 and {MAX_ROWS}")
        self.base_dir = Path(base_dir).resolve()
        if evaluator.base_dir.resolve() != self.base_dir:
            raise ValueError("worker and evaluator must share a base directory")
        self._dataset_reader = RegisteredDatasetReader(data_root)
        self.data_root = self._dataset_reader.data_root
        self.dataset_allowlist = normalize_allowlist(dataset_allowlist)
        self.evaluator = evaluator
        self.worker_timeout = float(worker_timeout)
        self.max_rows = max_rows
        self._clock = clock or time.time
        self.package_root = Path(__file__).resolve().parents[2]
        self.path = self.base_dir / "research" / "aura_scientific_runs.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock_path = self.path.with_suffix(".lock")
        with self._connect() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL UNIQUE,
                    manifest_json TEXT NOT NULL, manifest_sha256 TEXT NOT NULL,
                    state TEXT NOT NULL, created_at TEXT NOT NULL,
                    error TEXT, receipt_id TEXT);
                CREATE TABLE IF NOT EXISTS artifacts (
                    run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
                    report_json TEXT NOT NULL, receipt_json TEXT,
                    artifact_sha256 TEXT NOT NULL, artifact_bytes INTEGER NOT NULL);
                CREATE TRIGGER IF NOT EXISTS aura_artifact_update BEFORE UPDATE ON artifacts
                    BEGIN SELECT RAISE(ABORT, 'immutable AURA artifact'); END;
                CREATE TRIGGER IF NOT EXISTS aura_artifact_delete BEFORE DELETE ON artifacts
                    BEGIN SELECT RAISE(ABORT, 'immutable AURA artifact'); END;
                CREATE TRIGGER IF NOT EXISTS aura_manifest_update
                    BEFORE UPDATE OF run_id,candidate_id,manifest_json,manifest_sha256 ON runs
                    BEGIN SELECT RAISE(ABORT, 'immutable AURA run manifest'); END;
            """)

    def _now(self) -> str:
        return datetime.fromtimestamp(self._clock(), timezone.utc).isoformat().replace("+00:00", "Z")

    @contextmanager
    def _connect(self):
        con = sqlite3.connect(self.path, timeout=15)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=FULL")
            con.execute("PRAGMA foreign_keys=ON")
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    @contextmanager
    def _exclusive(self):
        # An OS lock distinguishes an abandoned RUNNING claim from an active
        # worker in another process. A crash releases the lock automatically.
        with _LOCK, self.lock_path.open("a+b") as handle:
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
                raise ValueError("another AURA scientific worker is active") from ex
            try:
                yield
            finally:
                handle.seek(0)
                if os.name == "nt":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    @property
    def _data_root_identity(self):
        return self._dataset_reader._data_root_identity

    @_data_root_identity.setter
    def _data_root_identity(self, value):
        self._dataset_reader._data_root_identity = value

    @property
    def _windows_handles(self):
        return self._dataset_reader._windows_handles

    @_windows_handles.setter
    def _windows_handles(self, value):
        self._dataset_reader._windows_handles = value

    @property
    def _windows_root_identity(self):
        return self._dataset_reader._windows_root_identity

    @_windows_root_identity.setter
    def _windows_root_identity(self, value):
        self._dataset_reader._windows_root_identity = value

    def _read_dataset(self, registration: Mapping[str, Any]) -> str:
        return self._dataset_reader.read(registration).dataset_json

    @staticmethod
    def _receipt(report: Mapping[str, Any], manifest: Mapping[str, Any]) -> dict[str, Any]:
        evidence = [
            "aura-native-run:" + manifest["run_id"],
            "worker-code-sha256:" + manifest["implementation_sha256"],
            "dataset-sha256:" + manifest["dataset_registration"]["sha256"],
            "mechanism-sha256:" + manifest["mechanism_sha256"],
            "parameters-sha256:" + manifest["parameters_sha256"],
        ]
        registration = manifest["dataset_registration"]
        if registration and "schema_version" in registration:
            evidence.extend(["source-provenance-sha256:" + registration["provenance"]["sha256"],
                             "source-admission-sha256:" + digest(registration["admission"])])
            for name in ("plan", "source_set", "transform", "clock_contract"):
                evidence.append("source-" + name.replace("_", "-") + "-sha256:" + registration["admission"][name + "_sha256"])
            binding = report["metrics"].get("source_binding")
            if binding:
                evidence.append("source-binding-witness-sha256:" + binding["witness_sha256"])
        witness = report["metrics"].get("timing_witness")
        if witness:
            evidence.append("temporal-witness-sha256:" + witness["witness_sha256"])
        return {
            "candidate_id": manifest["candidate_id"],
            "evaluation_contract_hash": manifest["evaluation_contract_hash"],
            "source_repo": manifest["source_repo"], "source_commit": manifest["source_commit"],
            "stage": STAGE, "outcome": report["outcome"], "metrics": report["metrics"],
            "evidence": evidence, "resource_usage": report["resource_usage"],
            "observed_at": report["finished_at"], **AUTHORITY,
        }

    @staticmethod
    def _validate_report(report: Any, manifest: Mapping[str, Any]) -> None:
        if not isinstance(report, dict) or report.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("worker report schema mismatch")
        for name in ("run_id", "candidate_id", "evaluation_contract_hash", "stage",
                     "implementation_sha256", "mechanism_sha256", "parameters_sha256", "registration_sha256"):
            if report.get(name) != manifest.get(name):
                raise ValueError("worker report identity mismatch")
        if report.get("dataset_sha256") != (manifest.get("dataset_registration") or {}).get("sha256"):
            raise ValueError("worker report dataset identity mismatch")
        if any(report.get(name) is not False for name in AUTHORITY):
            raise ValueError("worker report cannot grant authority")
        if report.get("outcome") not in {"PASS", "FAIL", "INCONCLUSIVE", None} or not isinstance(report.get("metrics"), dict):
            raise ValueError("worker report outcome/metrics mismatch")
        canonical(report, max_bytes=MAX_REPORT_BYTES)
        registration = manifest.get("dataset_registration") or {}
        if "schema_version" in registration:
            measured = (report.get("assessment_state") == "measured"
                        or report["metrics"].get("mechanism_executed") is True
                        or report["metrics"].get("scientific_performance_evaluated") is True)
            if measured or "provenance_json" in report or "source_binding" in report["metrics"]:
                validate_retained_source_binding(registration, report.get("provenance_json"),
                                                 report["metrics"].get("source_binding"),
                                                 report["metrics"].get("timing_witness"))
                if strict_json(report["provenance_json"])["dataset"]["dataset_id"] != manifest["request"]["dataset_id"]:
                    raise ValueError("retained source dataset differs from candidate request")
        elif "provenance_json" in report or "source_binding" in report["metrics"]:
            raise ValueError("legacy worker report cannot claim v2 source qualification")
        if report.get("outcome") == "PASS":
            metrics = report["metrics"]
            request = normalize_request(manifest["request"])
            if (report.get("state") != "completed" or report.get("assessment_state") != "measured"
                    or report.get("evaluation_kind") != "statistical"
                    or metrics.get("mechanism_executed") is not True
                    or metrics.get("scientific_performance_evaluated") is not True
                    or metrics.get("market_performance_evaluated") is not False
                    or metrics.get("permutations") != request["permutations"]
                    or metrics.get("mean_rank_ic", -2) < request["minimum_effect"]
                    or not 0 < metrics.get("permutation_p_value", 2) <= .05
                    or not isinstance(metrics.get("computed_scores_sha256"), str)
                    or not isinstance(metrics.get("timing_witness"), dict)):
                raise ValueError("worker passing report lacks measured mechanism/null evidence")

    def _read_run(self, run_id: str) -> tuple[dict[str, Any], dict[str, Any], str | None]:
        with self._connect() as con:
            row = con.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            artifact = con.execute("SELECT * FROM artifacts WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise RuntimeError("AURA run artifact integrity failure: missing manifest")
        try:
            manifest = strict_json(row["manifest_json"])
            if digest(manifest) != row["manifest_sha256"]:
                raise ValueError("manifest digest")
            semantic = dict(manifest)
            semantic.pop("run_id", None)
            if digest(semantic) != run_id or manifest["candidate_id"] != row["candidate_id"]:
                raise ValueError("run identity")
            if artifact is None:
                if row["state"] != "RUNNING":
                    raise ValueError("missing completed artifact")
                report = report_base(manifest)
                report.update(state="running", assessment_state="unmeasured", outcome=None, metrics={})
                receipt_raw, artifact_bytes = None, 0
            else:
                receipt_raw = artifact["receipt_json"]
                if _artifact_hash(artifact["report_json"], receipt_raw) != artifact["artifact_sha256"]:
                    raise ValueError("artifact digest")
                artifact_bytes = len(artifact["report_json"].encode()) + len((receipt_raw or "").encode())
                if artifact_bytes != artifact["artifact_bytes"]:
                    raise ValueError("artifact size")
                report = strict_json(artifact["report_json"])
                self._validate_report(report, manifest)
                if receipt_raw is not None and canonical(self._receipt(report, manifest)) != receipt_raw:
                    raise ValueError("report/receipt binding")
                if row["state"] in {"PENDING", "SUBMITTED"} and receipt_raw is None:
                    raise ValueError("missing receipt")
        except (ValueError, TypeError, KeyError, OverflowError) as ex:
            raise RuntimeError("AURA run artifact integrity failure") from ex
        report.update(submission_state=row["state"], submission_error=row["error"],
                      receipt_id=row["receipt_id"], artifact_bytes=artifact_bytes, created_at=row["created_at"])
        return report, manifest, receipt_raw

    def _persist(self, manifest: Mapping[str, Any], report: dict[str, Any], *, state: str,
                 receipt: Mapping[str, Any] | None = None) -> None:
        self._validate_report(report, manifest)
        report_raw = canonical(report, max_bytes=MAX_REPORT_BYTES)
        receipt_raw = canonical(receipt, max_bytes=MAX_REPORT_BYTES) if receipt is not None else None
        with self._connect() as con:
            con.execute("INSERT INTO artifacts VALUES(?,?,?,?,?)", (
                manifest["run_id"], report_raw, receipt_raw, _artifact_hash(report_raw, receipt_raw),
                len(report_raw.encode()) + len((receipt_raw or "").encode()),
            ))
            con.execute("UPDATE runs SET state=? WHERE run_id=?", (state, manifest["run_id"]))

    def _result(self, run_id: str, *, idempotent: bool, submitted: bool) -> dict[str, Any]:
        run, manifest, _ = self._read_run(run_id)
        return {"idempotent": idempotent, "submitted": submitted, "run": run,
                "candidate": self.evaluator.candidate(manifest["candidate_id"]), **AUTHORITY}

    def _submit(self, run_id: str, *, idempotent: bool) -> dict[str, Any]:
        report, _, receipt_raw = self._read_run(run_id)
        if report["submission_state"] != "PENDING" or receipt_raw is None:
            raise RuntimeError("AURA receipt submission requires a verified pending artifact")
        try:
            result = self.evaluator.record(strict_json(receipt_raw))
        except ValueError as ex:
            with self._connect() as con:
                con.execute("UPDATE runs SET state='BLOCKED',error=? WHERE run_id=?", (str(ex), run_id))
            return self._result(run_id, idempotent=idempotent, submitted=False)
        with self._connect() as con:
            con.execute("UPDATE runs SET state='SUBMITTED',error=NULL,receipt_id=? WHERE run_id=?",
                        (result["receipt"]["receipt_id"], run_id))
        return self._result(run_id, idempotent=idempotent, submitted=not result["idempotent"])

    def _execute(self, candidate, manifest, dataset_json, timeout, evaluation_clock, provenance_json=None):
        payload = {"candidate": candidate, "manifest": manifest, "dataset_json": dataset_json,
                   "evaluation_clock": evaluation_clock}
        if provenance_json is not None:
            payload["provenance_json"] = provenance_json
        # Keep the fixed module's environment narrow and ignore Python startup
        # customizations; the trusted checkout is the only project search root.
        env = {name: os.environ[name] for name in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL") if name in os.environ}
        try:
            process = subprocess.run(
                [sys.executable, "-s", "-E", "-m", "icarus_engine.ascendancy.aura_worker"],
                input=canonical(payload), capture_output=True, text=True, encoding="utf-8", errors="strict",
                env=env, cwd=self.package_root, timeout=timeout, **background_kwargs(),
            )
            if process.returncode or len(process.stdout.encode("utf-8")) > MAX_REPORT_BYTES:
                raise ValueError("native scientific worker did not return a bounded report")
            report = strict_json(process.stdout)
            self._validate_report(report, manifest)
            return report
        except (OSError, ValueError, TypeError, UnicodeError, subprocess.TimeoutExpired) as ex:
            report = report_base(manifest)
            if isinstance(ex, subprocess.TimeoutExpired):
                report.update(state="interrupted", verdict="inconclusive")
            report["error"] = {"type": type(ex).__name__, "message": str(ex)[:600]}
            report["worker_resources"] = {"cpu_seconds": None, "peak_rss_bytes": None,
                                          "peak_rss_measurement": "unavailable", "memory_limit_enforced": False,
                                          "memory_limit_bytes": None,
                                          "memory_limit_unavailable_reason": "worker report unavailable: " + type(ex).__name__,
                                          "peak_rss_unavailable_reason": "worker report unavailable: " + type(ex).__name__}
            return report

    def run_candidate(self, candidate_id: str) -> dict[str, Any]:
        """Run the candidate's exact SMOKE_NULLS request, or recover its receipt."""
        with self._exclusive():
            candidate = self.evaluator.candidate_definition(candidate_id)
            with self._connect() as con:
                existing = con.execute("SELECT run_id FROM runs WHERE candidate_id=?", (candidate_id,)).fetchone()
            if existing:
                run_id = existing["run_id"]
                report, manifest, _ = self._read_run(run_id)
                if report["submission_state"] == "PENDING":
                    return self._submit(run_id, idempotent=True)
                if report["submission_state"] == "RUNNING":
                    # Acquiring the OS lock proves no earlier host still owns
                    # this claim. Unknown resource use is never fabricated.
                    interrupted = report_base(manifest)
                    interrupted.update(state="interrupted", assessment_state="invalid", verdict="inconclusive",
                                       started_at=report["created_at"], finished_at=self._now(),
                                       reason="Previous host stopped before persisting its result; explicit new candidate required.",
                                       resource_usage={"evaluations": 1, "wall_seconds": None, "cost_units": 0.0},
                                       resource_accounting_complete=False)
                    self._persist(manifest, interrupted, state="INTERRUPTED")
                return self._result(run_id, idempotent=True, submitted=False)

            current = self.evaluator.candidate(candidate_id)
            if current["state"] != "EVALUATING" or current["next_stage"] != STAGE:
                raise ValueError("AURA worker requires the existing evaluator's SMOKE_NULLS stage")
            started = time.monotonic()
            started_at = self._now()
            raw_request = candidate["metadata"].get("aura_smoke_nulls")
            dataset_id = raw_request.get("dataset_id") if isinstance(raw_request, Mapping) else None
            registration = self.dataset_allowlist.get(dataset_id) if isinstance(dataset_id, str) else None
            manifest = run_manifest(candidate, raw_request, registration, code_hash=implementation_hash(),
                                    max_rows=self.max_rows, worker_timeout=self.worker_timeout)
            run_id = manifest["run_id"]
            with self._connect() as con:
                con.execute("INSERT INTO runs(run_id,candidate_id,manifest_json,manifest_sha256,state,created_at) VALUES(?,?,?,?,?,?)",
                            (run_id, candidate_id, canonical(manifest), digest(manifest), "RUNNING", started_at))
            try:
                request = normalize_request(raw_request)
                normalize_mechanism(candidate["mechanism"])
                if registration is None or registration["sha256"] != request["dataset_sha256"]:
                    raise ValueError("candidate dataset is not enrolled in the independent operator allowlist")
                evaluation_clock = int(self._clock())
                if registration["evaluation_as_of"] > evaluation_clock:
                    raise ValueError("operator dataset cutoff is in the future")
                remaining = current["resource_remaining"]
                if remaining["evaluations"] < 1 or remaining["wall_seconds"] <= 0:
                    raise ValueError("candidate has no remaining scientific evaluation budget")
                provenance_json = None
                if "schema_version" in registration:
                    loaded = self._dataset_reader.read(registration)
                    dataset_json, provenance_json = loaded.dataset_json, loaded.provenance_json
                    dataset = strict_json(dataset_json)
                    witness = validate_observation_rows(dataset["rows"], evaluation_as_of=registration["evaluation_as_of"],
                                                        embargo_seconds=request["embargo_seconds"])
                    validate_bound_provenance(registration, provenance_json, dataset_id=request["dataset_id"],
                                              dataset=dataset, timing_witness=witness)
                else:
                    dataset_json = self._read_dataset(registration)
                deadline = started + min(self.worker_timeout, remaining["wall_seconds"])
                timeout = deadline - time.monotonic()
                if timeout <= 0:
                    raise ValueError("candidate wall budget exhausted during input admission")
            except (OSError, ValueError, TypeError, KeyError, UnicodeError) as ex:
                blocked = report_base(manifest)
                blocked.update(state="blocked", assessment_state="blocked", outcome=None, verdict="not_evaluated",
                               started_at=started_at, finished_at=self._now(),
                               error={"type": type(ex).__name__, "message": str(ex)[:600]},
                               resource_usage={"evaluations": 0, "wall_seconds": time.monotonic() - started, "cost_units": 0.0})
                self._persist(manifest, blocked, state="BLOCKED")
                return self._result(run_id, idempotent=False, submitted=False)

            if provenance_json is None:
                report = self._execute(candidate, manifest, dataset_json, timeout, evaluation_clock)
            else:
                report = self._execute(candidate, manifest, dataset_json, timeout, evaluation_clock, provenance_json=provenance_json)
            report.update(started_at=started_at, finished_at=self._now(),
                          resource_usage={"evaluations": 1, "wall_seconds": max(0.0, time.monotonic() - started), "cost_units": 0.0},
                          resource_accounting_complete=True)
            receipt = self._receipt(report, manifest)
            # One atomic local commit precedes the separate evaluator ledger.
            self._persist(manifest, report, state="PENDING", receipt=receipt)
            return self._submit(run_id, idempotent=False)

    def snapshot(self, *, limit: int = 32) -> dict[str, Any]:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 128:
            raise ValueError("snapshot limit must be between 1 and 128")
        with self._connect() as con:
            count = con.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            rows = con.execute("SELECT run_id FROM runs ORDER BY created_at DESC,run_id LIMIT ?", (limit,)).fetchall()
        runs = [self._read_run(row["run_id"])[0] for row in rows]
        return {"schema_version": "icarus-aura-scientific-worker-snapshot-v1", "run_count": count,
                "returned_count": len(runs), "runs": runs, "automatic_execution_enabled": False, **AUTHORITY}

    def close(self) -> None:
        """Connections and process locks are scoped to individual operations."""
        return None
