"""Read-only operator view of retained AURA development evidence.

``build_projection`` verifies existing native receipts and worker artifacts; it
never constructs a worker, evaluator, ledger or scheduler. ``render_html`` is an
offline consumer of that sealed projection, not an installed dashboard route.
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import base64
import hashlib
import math
from pathlib import Path
import sqlite3
import time

from .aura_diagnostics import from_fitting_report, from_replay_report
from .aura_stage_worker import AuraStageWorker
from .aura_trial_ledger import AuraTrialLedger
from .aura_worker import AUTHORITY, canonical, digest, strict_json
from .aura_worker_adapter import AuraScientificWorker
from .evaluator import EvaluatorCascade, _normalize_receipt, evaluation_stage_catalog
from .foundry import normalize_candidate

SCHEMA_VERSION = "icarus-aura-operator-projection-v1"
MAX_CANDIDATES = MAX_RUNS = 128
MAX_RECEIPTS = 4096
MAX_STUDIES = MAX_JOBS = 32
MAX_PROJECTION_BYTES = 2_097_152
FILES = {"native": "ascendancy_evaluator.sqlite3", "contract": "ascendancy_native_validation.sqlite3",
         "smoke": "aura_scientific_runs.sqlite3", "stages": "aura_stage_runs.sqlite3",
         "trials": "aura_trials.sqlite3", "queue": "aura_experiment_queue.sqlite3"}
_ERRORS = (ValueError, TypeError, KeyError, OverflowError, RuntimeError, OSError, sqlite3.Error)


class _ReadLimit(ValueError):
    """Valid retained volume exceeds the deliberately bounded reader."""


@contextmanager
def _readonly(path):
    con = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        yield con
    finally:
        con.close()


class _RetainedSmoke(AuraScientificWorker):
    """Use the native artifact verifier with an exclusively read-only connection."""
    def _connect(self):
        return _readonly(self.path)


def _issue(issues, source, code, reason):
    item = {"source": source, "code": code, "reason": str(reason)[:800]}
    if item not in issues:
        issues.append(item)


def _section(sources, issues, name, path, reader):
    sources[name] = {"available": path.is_file(), "status": "MISSING", "reason": "No retained database exists."}
    if not path.exists():
        return None
    try:
        result, count, returned = reader()
        sources[name] = {"available": True, "status": "VERIFIED", "reason": None,
                         "count": count, "returned_count": returned, "truncated": count > returned}
        if count > returned:
            sources[name]["status"] = "TRUNCATED"
            sources[name]["reason"] = "The declared read limit leaves additional retained records unprojected."
            _issue(issues, name, "READ_LIMIT", sources[name]["reason"])
        return result
    except _ReadLimit as ex:
        sources[name] = {"available": True, "status": "LIMIT_EXCEEDED", "reason": str(ex), "truncated": True}
        _issue(issues, name, "READ_LIMIT", str(ex))
        return None
    except _ERRORS as ex:
        sources[name] = {"available": True, "status": "CORRUPT", "reason": str(ex)[:800] or type(ex).__name__}
        _issue(issues, name, "INTEGRITY_UNAVAILABLE", sources[name]["reason"])
        return None


def _native(path):
    """Check canonical definitions, receipts, progression and cumulative usage."""
    with _readonly(path) as con:
        count = con.execute("SELECT COUNT(*) FROM candidates").fetchone()[0]
        receipt_count = con.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
        if receipt_count > MAX_RECEIPTS:
            raise _ReadLimit("native receipt count exceeds the explicit 4096-record projection limit")
        rows = con.execute("SELECT * FROM candidates ORDER BY created_at,candidate_id LIMIT ?", (MAX_CANDIDATES,)).fetchall()
        receipt_rows = con.execute("SELECT * FROM receipts ORDER BY rowid LIMIT ?", (MAX_RECEIPTS,)).fetchall()
    receipts, by_candidate = {}, {}
    for row in receipt_rows:
        raw = strict_json(row["semantic_json"])
        receipt = _normalize_receipt(raw)
        if receipt != raw or any(receipt[key] != row[key] for key in
                ("receipt_id", "candidate_id", "stage", "outcome", "evaluation_contract_hash", "holdout_id", "observed_at")):
            raise ValueError("native receipt identity or stored columns differ")
        receipts[receipt["receipt_id"]] = receipt
        by_candidate.setdefault(receipt["candidate_id"], []).append(receipt)
    stages = [row["id"] for row in evaluation_stage_catalog()]
    output = []
    for row in rows:
        definition = strict_json(row["candidate_json"])
        candidate = normalize_candidate(definition)
        if (candidate != definition or any(candidate[key] != row[key] for key in ("candidate_id", "source_repo", "source_commit"))
                or candidate["evaluation_contract"]["contract_hash"] != row["evaluation_contract_hash"]
                or candidate["resource_budget"] != strict_json(row["resource_budget_json"])):
            raise ValueError("native candidate definition identity differs")
        retained = by_candidate.get(candidate["candidate_id"], [])
        index, state = 0, "EVALUATING"
        usage = {"evaluations": 0, "wall_seconds": 0.0, "cost_units": 0.0}
        for receipt in retained:
            if (state != "EVALUATING" or index >= len(stages) or receipt["stage"] != stages[index]
                    or any(receipt[key] != row[key] for key in ("source_repo", "source_commit", "evaluation_contract_hash"))):
                raise ValueError("native receipt chronology or candidate binding differs")
            for key in usage:
                usage[key] += receipt["resource_usage"][key]
            if receipt["outcome"] == "PASS":
                index += 1
                if index == len(stages):
                    state = "READY_FOR_PROTECTED_QUALIFICATION"
            elif receipt["outcome"] == "FAIL":
                state = "HALTED_FAILED"
        if (row["stage_index"] != index or row["completed_stage_count"] != index or row["state"] != state
                or row["receipt_count"] != len(retained)
                or any(row["used_" + key] != value for key, value in usage.items())):
            raise ValueError("native candidate progression or resource totals differ from retained receipts")
        status = EvaluatorCascade._decode_candidate(row)
        if any(usage[key] > candidate["resource_budget"]["max_" + key] for key in usage):
            raise ValueError("native receipt usage exceeds its frozen candidate budget")
        campaign = candidate.get("metadata", {}).get("aura_campaign")
        control = campaign.get("control") if isinstance(campaign, dict) else None
        if not isinstance(control, str) or len(control) > 128:
            control = None
        output.append({**status, "title": candidate["title"], "control": control,
                       "integrity_status": "VERIFIED", "receipts": retained,
                       "mechanism_sha256": digest(candidate["mechanism"]), "stages": [],
                       "remaining_gates": stages[index:], "created_at": row["created_at"],
                       "updated_at": row["updated_at"]})
    if count <= MAX_CANDIDATES and set(by_candidate) - {row["candidate_id"] for row in rows}:
        raise ValueError("native receipt refers to an absent candidate")
    return {"candidates": output, "receipts": receipts, "receipt_count": receipt_count}, count, len(output)


def _link_receipt(receipt_raw, submission_state, receipt_id, native, issues, source):
    if receipt_raw is None:
        return False, None
    normalized = _normalize_receipt(strict_json(receipt_raw))
    if receipt_id is not None and normalized["receipt_id"] != receipt_id:
        raise ValueError("retained submission receipt identity differs")
    if native is None:
        _issue(issues, source, "NATIVE_RECEIPTS_UNAVAILABLE", "Retained measurement is readable; native submission cannot be verified.")
        return False, normalized["receipt_id"]
    present = native["receipts"].get(normalized["receipt_id"])
    if present is not None and present != normalized:
        raise ValueError("retained measurement differs from native receipt")
    if present is None and submission_state == "SUBMITTED":
        raise ValueError("submitted measurement has no matching native receipt")
    return present is not None, normalized["receipt_id"]


def _metrics(metrics):
    small = {k: v for k, v in metrics.items() if v is None or isinstance(v, (bool, int, float))
             or isinstance(v, str) and len(v) <= 256}
    return small, sorted(set(metrics) - set(small))


def _source(manifest):
    entries = manifest.get("registrations")
    if entries is None:
        registration = manifest.get("dataset_registration")
        entries = {"signal_dataset": {"dataset_id": manifest.get("request", {}).get("dataset_id"),
                                      "registration": registration}} if registration else {}
    registrations = []
    for role, enrollment in sorted(entries.items()):
        registration = enrollment["registration"]
        admission = registration.get("admission", {})
        registrations.append({"role": role, "dataset_id": enrollment["dataset_id"],
            "sha256": registration["sha256"], "data_kind": registration.get("data_kind"),
            "partition": registration.get("partition"),
            "provenance_sha256": registration.get("provenance", {}).get("sha256"),
            "admission_sha256": digest(admission) if admission else None,
            "source_contracts": {k: v for k, v in admission.items() if k.endswith("_sha256")},
            "upstream_authenticity_established": False})
    return {"source_repo": manifest.get("source_repo"), "source_commit": manifest.get("source_commit"),
            "implementation_sha256": manifest.get("implementation_sha256"),
            "parameters_sha256": manifest.get("parameters_sha256"),
            "manifest_sha256": digest(manifest) if "schema_version" in manifest else None,
            "binding_kind": "retained_manifest" if "schema_version" in manifest else "retained_contract_receipt",
            "registrations": registrations}


def _artifacts(report):
    artifacts = report.get("evidence_artifacts", {})
    models = [{key: row[key] for key in ("model_sha256", "fold_id", "role", "arm", "fit_as_of", "split_sha256")
               if key in row} for row in artifacts.get("models", [])]
    hashes = {key: [next(value for name, value in row.items() if name == field) for row in artifacts.get(key, [])]
              for key, field in (("prediction_batches", "prediction_sha256"), ("outcome_cohorts", "outcome_sha256"),
                                 ("split_witnesses", "split_sha256"), ("scoring_cohorts", "scoring_sha256"))}
    return {"model_count": len(models), "models": models, "hashes": hashes,
            "fold_measurements": report.get("metrics", {}).get("per_fold", [])}


def _compact_report(report, manifest, receipt_raw, native, issues, source):
    if report["submission_state"] not in {"RUNNING", "PENDING", "SUBMITTED", "BLOCKED", "INTERRUPTED"}:
        raise ValueError("retained worker submission state is not recognized")
    if report["submission_state"] == "RUNNING" and (receipt_raw is not None or report.get("outcome") is not None):
        raise ValueError("running worker state contradicts retained terminal evidence")
    verified, receipt_id = _link_receipt(receipt_raw, report["submission_state"], report.get("receipt_id"), native, issues, source)
    metrics, omitted = _metrics(report.get("metrics", {}))
    result = {"run_id": report["run_id"], "candidate_id": report["candidate_id"], "stage": report["stage"],
              "state": report["state"], "assessment_state": report.get("assessment_state", "unmeasured"),
              "outcome": report.get("outcome"), "submission_state": report["submission_state"],
              "receipt_id": receipt_id, "native_receipt_verified": verified, "integrity_status": "VERIFIED",
              "metrics": metrics, "metrics_omitted_keys": omitted, "source": _source(manifest),
              "resource_usage": report.get("resource_usage", {"evaluations": None, "wall_seconds": None, "cost_units": None}),
              "resource_accounting_complete": report.get("resource_accounting_complete", report["submission_state"] != "RUNNING"),
              "created_at": report.get("created_at", report.get("started_at")), "finished_at": report.get("finished_at"),
              "error": report.get("error") or report.get("submission_error"), "diagnostics": {}, "artifacts": {},
              "limitations": report.get("limitations", []), "measurement_sha256": None, **AUTHORITY}
    measurement = report.get("measurement_report")
    if measurement is not None:
        result["measurement_sha256"] = digest(measurement)
        result["limitations"] = measurement.get("limitations", [])
        result["reason_codes"] = measurement.get("reason_codes", [])
        if report["stage"] == "LOW_FIDELITY_REPLAY" and measurement.get("assessment_state") == "measured":
            result["diagnostics"] = from_replay_report(measurement, manifest)
            result["native_replays_completed"] = measurement.get("native_replays_completed", 0)
        elif report["stage"] in {"ABLATION", "WALK_FORWARD"} and measurement.get("assessment_state") == "measured":
            fitting = measurement.get("fitting_report", measurement)
            result["diagnostics"] = from_fitting_report(fitting, manifest)
            result["artifacts"] = _artifacts(fitting)
            result["fits_completed"] = fitting["work_completed"]["fits_completed"]
            result["raw_fitting_outcome"] = fitting["outcome"]
    return result


def _worker_runs(base, source, native, issues):
    path = base / "research" / FILES[source]
    with _readonly(path) as con:
        count = con.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        columns = "run_id,candidate_id,stage" if source == "stages" else "run_id"
        ids = con.execute("SELECT " + columns + " FROM runs ORDER BY created_at,run_id LIMIT ?", (MAX_RUNS,)).fetchall()
    reader = _RetainedSmoke.__new__(_RetainedSmoke)
    reader.path = path
    results = []
    for row in ids:
        if source == "stages":
            retained = AuraStageWorker.read_retained_run(base, row["candidate_id"], stage=row["stage"])
            if retained is None or retained["run"]["run_id"] != row["run_id"]:
                raise ValueError("selected native stage identity disappeared during projection")
            report, manifest, receipt_raw = retained["run"], retained["manifest"], retained["receipt_json"]
        else:
            report, manifest, receipt_raw = reader._read_run(row["run_id"])
        results.append(_compact_report(report, manifest, receipt_raw, native, issues, source))
    return results, count, len(results)


def _contract_runs(path, native, issues):
    from .native_validation import _artifact_hash
    with _readonly(path) as con:
        count = con.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        rows = con.execute("SELECT * FROM runs ORDER BY created_at,run_id LIMIT ?", (MAX_RUNS,)).fetchall()
    output = []
    for row in rows:
        if row["report_json"] is None:
            if row["state"] != "RUNNING":
                raise ValueError("native contract result is absent")
            report = {"run_id": row["run_id"], "candidate_id": row["candidate_id"], "stage": "CONTRACT_VALIDATION",
                      "state": "running", "outcome": None, "metrics": {}, "submission_state": "RUNNING",
                      "resource_accounting_complete": False}
            manifest = {"run_id": row["run_id"]}
        else:
            if not row["receipt_json"] or _artifact_hash(row["report_json"], row["receipt_json"]) != row["artifact_sha256"]:
                raise ValueError("native contract artifact digest differs")
            report = strict_json(row["report_json"])
            receipt = _normalize_receipt(strict_json(row["receipt_json"]))
            if (report["run_id"] != row["run_id"] or report["candidate_id"] != row["candidate_id"]
                    or any(report[key] != receipt[key] for key in ("candidate_id", "stage", "outcome", "metrics", "resource_usage"))
                    or receipt["stage"] != "CONTRACT_VALIDATION" or any(report.get(key) is not False for key in AUTHORITY)
                    or report.get("evaluation_contract_hash", receipt["evaluation_contract_hash"]) != receipt["evaluation_contract_hash"]
                    or "native-contract-run:" + row["run_id"] not in receipt["evidence"]
                    or "worker-code-sha256:" + report["implementation_sha256"] not in receipt["evidence"]):
                raise ValueError("native contract report/receipt identity differs")
            if report["outcome"] == "PASS" and (report["metrics"].get("candidate_identity_valid") is not True
                    or report["metrics"].get("worker_implementation_matches") is not True
                    or report["metrics"].get("source_check") != {"local_remote_matches_declared_repo": True, "source_revision_present_locally": True}):
                raise ValueError("contract PASS lacks retained native source checks")
            manifest = {key: receipt[key] for key in ("source_repo", "source_commit")}
            manifest.update(run_id=row["run_id"], implementation_sha256=report["implementation_sha256"])
            report.update(state="completed", assessment_state="structural_only", submission_state=row["state"],
                          finished_at=receipt["observed_at"])
        report["created_at"], report["error"] = row["created_at"], row["error"]
        output.append(_compact_report(report, manifest, row["receipt_json"], native, issues, "contract"))
    return output, count, len(output)


def _trial_summary(study):
    trials = []
    for row in study["trials"]:
        refs = [ref for event in row["events"] for ref in event["artifact_refs"]]
        trials.append({key: row[key] for key in ("trial_id", "ordinal", "candidate_id", "proposal_sha256", "status", "worker_id")})
        trials[-1].update(event_count=len(row["events"]),
            final_event_id=row["events"][-1]["event_id"] if row["events"] else None,
            artifact_refs=refs[:8], artifact_reference_count=len(refs), artifact_refs_truncated=len(refs) > 8)
    return {**{key: study[key] for key in ("study_id", "protocol", "history_scope", "planned_count", "terminal_count",
                "resources", "final_event_id", "complete", "closure_sha256", "closure_schema_version")},
            "status_counts": dict(sorted(Counter(row["status"] for row in trials).items())), "trials": trials}


def _trials(base):
    path = base / "research" / FILES["trials"]
    with _readonly(path) as con:
        count = con.execute("SELECT COUNT(*) FROM studies").fetchone()[0]
        if count > MAX_STUDIES:
            raise _ReadLimit("trial study count exceeds the explicit 32-study projection limit")
        ids = [row[0] for row in con.execute("SELECT study_id FROM studies ORDER BY study_id")]
        result = [_trial_summary(AuraTrialLedger._snapshot(con, sid)) for sid in ids]
    return result, count, len(result)


def _queue(base):
    from .aura_experiment_queue import AuraExperimentQueue
    path = base / "research" / FILES["queue"]
    with _readonly(path) as con:
        count = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        if count > MAX_JOBS:
            raise _ReadLimit("queue job count exceeds the explicit 32-job projection limit")
    jobs = AuraExperimentQueue.read_snapshot(base)["jobs"]
    result = []
    for job in jobs:
        item = {key: job[key] for key in ("job_id", "study_id", "state", "created_at", "stages", "empty_attempts",
                "disabled_reason", "cancellation_reason", "event_count", "final_event_id", "resources", "reservations",
                "reserved_capacity", "resource_overrun", "resource_scope", "external_evaluator_writers_controlled",
                "lease_expiry_is_not_ownership_proof")}
        item["trials"] = [{key: trial[key] for key in ("trial_id", "ordinal", "candidate_id", "state", "owner_id",
                          "lease_until", "prior_native_usage", "reservation", "inflight", "stage_results", "terminal_result",
                          "terminal_artifact_id", "ledger_event_id")} for trial in job["trials"]]
        result.append(item)
    return result, count, len(result)


def _fingerprint(base):
    """Record file presence; absent and zero-byte WAL files have no frames."""
    result = {}
    for name in FILES.values():
        for suffix in ("", "-wal"):
            path = base / "research" / (name + suffix)
            try:
                stat = path.stat()
            except FileNotFoundError:
                result[name + suffix] = ("no_wal_frames",) if suffix else ("missing",)
            else:
                if suffix and not stat.st_size:
                    # SQLite can create an empty sidecar during a read-only open.
                    result[name + suffix] = ("no_wal_frames",)
                else:
                    result[name + suffix] = ("present", stat.st_size, stat.st_mtime_ns)
    return result


def build_projection(base_dir, *, graph=None, clock=None):
    """Return a bounded, sealed view; failures remain visible per evidence source."""
    base, sources, issues = Path(base_dir).resolve(), {}, []
    now = (clock or time.time)()
    if (isinstance(now, bool) or not isinstance(now, (int, float))
            or not 0 <= now <= 253_402_300_799 or not math.isfinite(now)):
        raise ValueError("projection clock must return finite epoch seconds")
    generated = datetime.fromtimestamp(now, timezone.utc).isoformat().replace("+00:00", "Z")
    before = _fingerprint(base)
    path = lambda key: base / "research" / FILES[key]
    native = _section(sources, issues, "native", path("native"), lambda: _native(path("native")))
    records = []
    records.extend(_section(sources, issues, "contract", path("contract"), lambda: _contract_runs(path("contract"), native, issues)) or [])
    for name in ("smoke", "stages"):
        records.extend(_section(sources, issues, name, path(name), lambda name=name: _worker_runs(base, name, native, issues)) or [])
    trials = _section(sources, issues, "trials", path("trials"), lambda: _trials(base)) or []
    queue = _section(sources, issues, "queue", path("queue"), lambda: _queue(base)) or []
    graph_view = None
    sources["graph"] = {"available": graph is not None, "status": "MISSING", "reason": "No source-bound graph was supplied."}
    if graph is not None:
        try:
            from .aura_capability_graph import validate_graph, analyze_gaps
            verified = validate_graph(graph)
            graph_view = {"graph_sha256": verified["graph_sha256"], "snapshot_label": verified["snapshot_label"],
                          "nodes": verified["nodes"], "gaps": analyze_gaps(verified), "limitations": verified["limitations"]}
            sources["graph"] = {"available": True, "status": "VERIFIED", "reason": None,
                                "count": len(verified["nodes"]), "returned_count": len(verified["nodes"]), "truncated": False}
        except ImportError:
            sources["graph"] = {"available": False, "status": "UNAVAILABLE", "reason": "The graph verifier is not installed in this source revision."}
            _issue(issues, "graph", "VERIFIER_UNAVAILABLE", sources["graph"]["reason"])
        except _ERRORS as ex:
            sources["graph"] = {"available": True, "status": "CORRUPT", "reason": str(ex)[:800]}
            _issue(issues, "graph", "INTEGRITY_UNAVAILABLE", sources["graph"]["reason"])
    candidates = native["candidates"] if native else []
    known_ids = {candidate["candidate_id"] for candidate in candidates}
    for candidate in candidates:
        receipts = candidate.pop("receipts")
        for catalog in evaluation_stage_catalog():
            stage = catalog["id"]
            retained = [row for row in records if row["candidate_id"] == candidate["candidate_id"] and row["stage"] == stage]
            native_rows = [row for row in receipts if row["stage"] == stage]
            status = native_rows[-1]["outcome"] if native_rows else retained[-1]["submission_state"] if retained else "NOT_RUN"
            candidate["stages"].append({"stage": stage, "status": status,
                "receipt_ids": [r["receipt_id"] for r in native_rows], "receipt_count": len(native_rows),
                "measurements": retained, "measurement_artifacts_available": bool(retained),
                "native_receipt_integrity_verified": bool(native_rows),
                "evidence_scope": "retained_development_evidence" if retained else "receipt_only" if native_rows else "not_run"})
        attempts = [row for row in records if row["candidate_id"] == candidate["candidate_id"]]
        complete = (all(row["resource_accounting_complete"] for row in attempts)
                    and all(sources[name]["status"] in {"VERIFIED", "MISSING"} for name in ("contract", "smoke", "stages")))
        candidate["resource_accounting_complete"] = complete
        candidate["resource_usage_scope"] = "native_submitted_receipts"
        unsubmitted = [row for row in attempts if not row["native_receipt_verified"]]
        known = {key: sum(row["resource_usage"][key] for row in unsubmitted if row["resource_usage"].get(key) is not None)
                 for key in ("evaluations", "wall_seconds", "cost_units")}
        candidate["unsubmitted_attempt_usage"] = {**{key: value if complete else None for key, value in known.items()},
            **{"known_" + key: value for key, value in known.items()}, "accounting_complete": complete}
    orphan_count = sum(row["candidate_id"] not in known_ids for row in records)
    if orphan_count:
        _issue(issues, "native", "MEASUREMENTS_WITHOUT_PROJECTED_CANDIDATE", f"{orphan_count} retained measurements have no verified candidate in this bounded view.")
    after = _fingerprint(base)
    changed = before != after
    if changed:
        _issue(issues, "snapshot", "SNAPSHOT_CHANGED_DURING_READ", "Retained state changed during collection; refresh before comparing this non-atomic cross-database view.")
    available = any(row["available"] for row in sources.values())
    status = "STALE" if changed else "DEGRADED" if issues else "READY" if available else "EMPTY"
    trials_complete = sources["trials"]["status"] in {"VERIFIED", "MISSING"}
    result = {"schema_version": SCHEMA_VERSION, "generated_at": generated, "status": status,
              "read_only": True, "automatic_execution_enabled": False, "market_performance_qualified": False,
              "freshness": {"state": "changed_during_read" if changed else "retained_snapshot", "live_feed_verified": False,
                            "cross_database_atomic_snapshot": False,
                            "reason": "Retained execution timestamps describe past work; this export does not verify current market data."},
              "limits": {"candidates": MAX_CANDIDATES, "runs_per_worker": MAX_RUNS, "native_receipts": MAX_RECEIPTS,
                         "studies": MAX_STUDIES, "queue_jobs": MAX_JOBS, "projection_bytes": MAX_PROJECTION_BYTES},
              "summary": {"candidate_count": sources["native"].get("count", 0) if native else None if sources["native"]["available"] else 0,
                          "returned_candidate_count": len(candidates), "receipt_count": native["receipt_count"] if native else None if sources["native"]["available"] else 0,
                          "verified_measurement_count": len(records), "unassigned_measurement_count": orphan_count,
                          "state_counts": dict(sorted(Counter(c["state"] for c in candidates).items())),
                          "state_counts_scope": "verified_candidates_read",
                          "planned_trial_count": sum(study["planned_count"] for study in trials) if trials_complete else None,
                          "terminal_trial_count": sum(study["terminal_count"] for study in trials) if trials_complete else None},
              "sources": sources, "issues": issues, "candidates": candidates, "trials": trials, "queue": queue,
              "graph": graph_view, "limitations": [
                  "Local hashes detect inconsistency against retained bindings; they do not attest external source authenticity.",
                  "A diagnostic or development PASS does not establish OOS, protected-holdout, production or execution qualification.",
                  "Queue resource totals cover its native stages; prior_native_usage is separately retained and must not be added twice.",
                  "No database, source artifact, worker, receipt, budget, queue or operational setting is changed by this projection.",
                  "This self-contained export is a read-only consumer interface, not a registered dashboard or HTTP route."], **AUTHORITY}
    try:
        canonical(result, max_bytes=MAX_PROJECTION_BYTES - 128)
    except ValueError as ex:
        if "exceeds its byte bound" not in str(ex):
            raise
        result["status"] = "DEGRADED"
        result["omitted_details"] = {"candidate_count": len(candidates), "study_count": len(trials),
                                     "queue_job_count": len(queue), "graph_present": graph_view is not None}
        result.update(candidates=[], trials=[], queue=[], graph=None)
        result["summary"]["returned_candidate_count"] = 0
        _issue(issues, "projection", "OUTPUT_BYTE_LIMIT", "Verified details exceed the explicit projection byte limit; only counts, source states and this refusal are exported.")
        for name in sources:
            if sources[name]["status"] in {"VERIFIED", "TRUNCATED"}:
                sources[name].update(status="LIMIT_EXCEEDED", returned_count=0, truncated=True,
                                     reason="Details omitted because the combined projection exceeded its byte limit.")
    canonical(result, max_bytes=MAX_PROJECTION_BYTES - 128)
    result["projection_sha256"] = digest(result)
    return result


_STYLE = """
:root{color-scheme:dark;--bg:#0c1320;--panel:#142135;--line:#32455e;--ink:#edf4fb;--muted:#b1c5d9;--accent:#72dfc7}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,sans-serif}main{max-width:1500px;margin:auto;padding:28px}
h1{font-size:32px;line-height:1.15;margin:8px 0}h2{font-size:22px}h3{font-size:17px}.eyebrow{color:var(--accent);letter-spacing:.13em;font-size:12px;font-weight:700}
p{max-width:100ch}section,.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:20px;margin:18px 0}.muted,.note{color:var(--muted)}
.summary{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}.summary div{border-left:3px solid var(--accent);padding-left:12px}.summary strong{display:block;font-size:25px}
.controls{display:flex;flex-wrap:wrap;gap:16px;align-items:end}.field{display:grid;gap:6px}label{font-weight:600}input,select,button{font:inherit;background:#0d192a;color:var(--ink);border:1px solid #8fa8c1;border-radius:6px;padding:9px;max-width:100%}
input{min-width:240px}button{cursor:pointer}button:focus-visible,select:focus-visible,input:focus-visible,summary:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-size:14px}caption{text-align:left;font-weight:600;margin:10px 0}th,td{text-align:left;padding:11px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted)}td code{overflow-wrap:anywhere;font-size:12px}
.compare-grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}.comparison{min-width:0;border:1px solid var(--line);border-radius:8px;padding:16px}.pill{display:inline-block;border-radius:4px;background:#263b53;padding:2px 7px;font-size:12px;font-weight:700}
.PASS{color:#9ff4cb}.FAIL,.CORRUPT,.DEGRADED{color:#ffb9b9}.INCONCLUSIVE,.INTERRUPTED,.PENDING,.RUNNING,.STALE{color:#ffe3a3}.warning{border-left:4px solid #ffe3a3;padding:8px 12px;background:#2b2b26}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:12px/1.45 ui-monospace,monospace;color:#c5d7e9}details{border-top:1px solid var(--line);margin-top:12px;padding-top:10px}summary{cursor:pointer;font-weight:600}.hash{overflow-wrap:anywhere;font:12px ui-monospace,monospace}
@media(max-width:760px){main{padding:14px}.summary{grid-template-columns:1fr 1fr}.compare-grid{grid-template-columns:1fr}section{padding:14px}h1{font-size:27px}.controls,.field,label,input,select{width:100%;min-width:0}}
"""

_SCRIPT = """
(() => {
  'use strict';
  const data=JSON.parse(document.getElementById('aura-projection-data').textContent);
  const $=id=>document.getElementById(id);
  const make=(tag,text,cls)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=String(text);if(cls)el.className=cls;return el;};
  const value=x=>x===null||x===undefined?'Unknown':typeof x==='number'?Number.isInteger(x)?String(x):Number(x.toPrecision(7)).toString():String(x);
  const detail=(parent,label,object)=>{const el=make('details');el.append(make('summary',label),make('pre',JSON.stringify(object,null,2)));parent.append(el);};
  const table=(parent,caption,heads,rows)=>{const wrap=make('div',undefined,'scroll'),t=make('table');t.append(make('caption',caption));const h=make('thead'),tr=make('tr');heads.forEach(x=>tr.append(make('th',x)));h.append(tr);t.append(h);const b=make('tbody');rows.forEach(row=>{const r=make('tr');row.forEach(x=>r.append(make('td',value(x))));b.append(r);});t.append(b);wrap.append(t);parent.append(wrap);return b;};
  $('snapshot-status').textContent=data.status; $('snapshot-status').className='pill '+data.status;
  $('generated-at').textContent=data.generated_at; $('projection-hash').textContent=data.projection_sha256;
  [['Candidates',data.summary.candidate_count],['Native receipts',data.summary.receipt_count],['Verified measurements',data.summary.verified_measurement_count],['Terminal / planned trials',value(data.summary.terminal_trial_count)+' / '+value(data.summary.planned_trial_count)]].forEach(([label,n])=>{const d=make('div');d.append(make('strong',value(n)),make('span',label));$('summary-counts').append(d);});
  data.issues.forEach(x=>$('issues').append(make('p',x.source+' · '+x.code+': '+x.reason,'warning')));
  table($('sources'),'Retained source verification',['Source','State','Read / retained','Reason'],Object.entries(data.sources).map(([k,s])=>[k,s.status,s.returned_count===undefined?'—':s.returned_count+' / '+s.count,s.reason||'Bindings verified']));
  const candidates=data.candidates;
  const compact=c=>({candidate_id:c.candidate_id,source_repo:c.source_repo,source_commit:c.source_commit,evaluation_contract_hash:c.evaluation_contract_hash,mechanism_sha256:c.mechanism_sha256,resource_budget:c.resource_budget,resource_used:c.resource_used,resource_usage_scope:c.resource_usage_scope,unsubmitted_attempt_usage:c.unsubmitted_attempt_usage,resource_remaining:c.resource_remaining,resource_accounting_complete:c.resource_accounting_complete,remaining_gates:c.remaining_gates});
  const renderCandidate=(target,c)=>{target.replaceChildren();if(!c){target.append(make('p','No verified candidate is available.'));return;}
    target.dataset.candidateId=c.candidate_id;target.append(make('h3',c.control||c.title),make('p',c.title),make('p','Native state: '+c.state+' · Next stage: '+(c.next_stage||'None')));
    table(target,'Native stage timeline',['Stage','Outcome / state','Receipts','Artifact'],c.stages.map(s=>[s.stage,s.status,s.receipt_count,s.measurements.length?'Verified retained measurement':s.receipt_count?'Receipt only':'Not run']));
    c.stages.filter(s=>s.measurements.length).forEach(s=>{const block=make('div');block.append(make('h3',s.stage));s.measurements.forEach(m=>{block.append(make('p','Outcome: '+value(m.outcome)+' · Submission: '+m.submission_state+' · Receipt bound: '+m.native_receipt_verified));table(block,'Measured values',['Metric','Value'],Object.entries(m.metrics));detail(block,'Source, artifacts, resources and diagnostic assumptions',m);});target.append(block);});
    detail(target,'Candidate identity, budget and remaining gates',compact(c));};
  ['compare-left','compare-right'].forEach((id,index)=>{const select=$(id);candidates.forEach(c=>{const o=make('option',c.control||c.title);o.value=c.candidate_id;select.append(o);});if(candidates.length)select.value=candidates[Math.min(index,candidates.length-1)].candidate_id;select.addEventListener('change',()=>renderCandidate($(index?'comparison-right':'comparison-left'),candidates.find(c=>c.candidate_id===select.value)));});
  const tbody=$('candidate-body');const renderRows=()=>{tbody.replaceChildren();const query=$('candidate-search').value.toLowerCase(),filter=$('candidate-state').value;const rows=candidates.filter(c=>(filter==='ALL'||c.state===filter)&&[c.title,c.control,c.candidate_id].some(x=>String(x||'').toLowerCase().includes(query)));rows.forEach(c=>{const tr=make('tr');tr.dataset.candidateId=c.candidate_id;[c.control||c.title,c.state,c.next_stage||'None',c.receipt_count,c.resource_used.evaluations].forEach(x=>tr.append(make('td',value(x))));const cell=make('td'),button=make('button','Inspect');button.type='button';button.setAttribute('aria-label','Inspect '+(c.control||c.title));button.addEventListener('click',()=>{$('compare-left').value=c.candidate_id;renderCandidate($('comparison-left'),c);$('comparison-heading').scrollIntoView({block:'start'});$('compare-left').focus();});cell.append(button);tr.append(cell);tbody.append(tr);});$('result-count').textContent=rows.length+' of '+candidates.length+' candidates shown';};
  [...new Set(candidates.map(c=>c.state))].sort().forEach(s=>{const option=make('option',s);option.value=s;$('candidate-state').append(option);});
  $('candidate-search').addEventListener('input',renderRows);$('candidate-state').addEventListener('change',renderRows);renderRows();
  renderCandidate($('comparison-left'),candidates.find(c=>c.candidate_id===$('compare-left').value));renderCandidate($('comparison-right'),candidates.find(c=>c.candidate_id===$('compare-right').value));
  if(!data.trials.length)$('trials').append(make('p','No verified trial study is retained in this view.','note'));
  data.trials.forEach(s=>{const d=make('div');d.append(make('h3',s.protocol.name),make('p','Terminal / planned: '+s.terminal_count+' / '+s.planned_count+' · Closure verified: '+s.complete));table(d,'Complete planned trial inventory',['Slot','Candidate','Status','Events'],s.trials.map(t=>[t.ordinal,t.candidate_id||'Unassigned',t.status,t.event_count]));detail(d,'Trial closure, resources and retained references',s);$('trials').append(d);});
  if(!data.queue.length)$('queue').append(make('p','No verified queue job is retained in this view.','note'));
  data.queue.forEach(q=>{const d=make('div');d.append(make('h3','Queue '+q.job_id.slice(0,12)+' · '+q.state),make('p','Queue stage evaluations: '+value(q.resources.evaluations)+' · Accounting complete: '+q.resources.accounting_complete));table(d,'Queue ownership and accounting',['Candidate','State','Prior native evaluations','Owner'],q.trials.map(t=>[t.candidate_id,t.state,t.prior_native_usage?.evaluations,t.owner_id||'None']));detail(d,'Reservations, outcomes and disable reasons',q);$('queue').append(d);});
  if(data.graph){table($('graph'),'Capability status',['Capability','Status','Blockers'],data.graph.nodes.map(n=>[n.title,n.status,n.blockers.join('; ')]));table($('graph'),'Deterministic integration gaps',['Priority','Capability','Gap'],data.graph.gaps.gaps.map(g=>[g.priority,g.node_id,g.reason]));detail($('graph'),'Graph identity and applicability',data.graph);}else $('graph').append(make('p',data.sources.graph.reason,'note'));
  data.limitations.forEach(x=>$('limitations').append(make('li',x)));
  document.documentElement.dataset.auraReady='true';
})();
"""


def render_html(projection):
    """Render sealed data with a CSP and text-only DOM consumers."""
    if (not isinstance(projection, dict) or projection.get("schema_version") != SCHEMA_VERSION
            or projection.get("read_only") is not True or projection.get("automatic_execution_enabled") is not False
            or projection.get("market_performance_qualified") is not False
            or any(projection.get(key) is not False for key in AUTHORITY)
            or projection.get("projection_sha256") != digest({k: v for k, v in projection.items() if k != "projection_sha256"})):
        raise ValueError("operator projection identity or read-only authority differs")
    payload = canonical(projection).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    script_hash = base64.b64encode(hashlib.sha256(_SCRIPT.encode()).digest()).decode()
    return """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-""" + script_hash + """'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; connect-src 'none'">
<title>Icarus AURA · Retained research evidence</title><style>""" + _STYLE + """</style></head><body><main>
<header><div class="eyebrow">ICARUS / AURA / RESEARCH EVIDENCE</div><h1>Measured work. Retained proof.</h1><p class="note">A read-only snapshot of native development experiments, complete planned trials, and integration gaps.</p>
<p><span id="snapshot-status" class="pill"></span> · Captured <time id="generated-at"></time></p><p class="note">Development evidence only. Market qualification, production decisions and execution authority: false. Automatic execution: disabled.</p></header>
<div id="summary-counts" class="summary" aria-label="Evidence summary"></div><div id="issues" role="status" aria-live="polite"></div>
<section id="sources"><h2>Evidence availability</h2><p class="note">Verified describes retained bindings. It does not establish current feed freshness. Missing and corrupt sources remain visible.</p></section>
<section><h2>Candidates</h2><div class="controls"><div class="field"><label for="candidate-search">Find a candidate</label><input id="candidate-search" type="search" placeholder="Control, title or full identity"></div><div class="field"><label for="candidate-state">Native state</label><select id="candidate-state"><option value="ALL">All states</option></select></div></div><p id="result-count" role="status" aria-live="polite"></p><div class="scroll"><table><caption>Registered candidates and native progression</caption><thead><tr><th>Candidate</th><th>State</th><th>Next stage</th><th>Receipts</th><th>Evaluations</th><th>Details</th></tr></thead><tbody id="candidate-body"></tbody></table></div></section>
<section><h2 id="comparison-heading">Compare retained evidence</h2><div class="controls"><div class="field"><label for="compare-left">First candidate</label><select id="compare-left"></select></div><div class="field"><label for="compare-right">Second candidate</label><select id="compare-right"></select></div></div><div class="compare-grid"><article id="comparison-left" class="comparison" aria-label="First candidate evidence"></article><article id="comparison-right" class="comparison" aria-label="Second candidate evidence"></article></div></section>
<section id="trials"><h2>Planned trial inventory</h2></section><section id="queue"><h2>Queue ownership and budgets</h2><p class="note">Prior native usage and queue stage usage are separate. Unknown usage remains unknown; an expired lease alone does not prove abandonment.</p></section>
<section id="graph"><h2>Capability and dependency gaps</h2></section><section><h2>Scope and assumptions</h2><ul id="limitations"></ul><p>Projection SHA-256</p><p id="projection-hash" class="hash"></p></section>
</main><script id="aura-projection-data" type="application/json">""" + payload + """</script><script>""" + _SCRIPT + """</script></body></html>"""
