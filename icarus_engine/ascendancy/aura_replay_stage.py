"""Bounded synthetic-only AURA next-bar replay and durable native receipt bridge.

No provider retrieval, broker commands, model execution or execution authority.
Data arrival must precede the next bar's actual open. A synthetic PASS is a
stage-local regression control, not trading performance or qualification.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any, Mapping

STAGE = "LOW_FIDELITY_REPLAY"
TAPE_SCHEMA = "icarus-aura-replay-tape-v1"
REQUEST_SCHEMA = "icarus-aura-replay-request-v1"
REPORT_SCHEMA = "icarus-aura-replay-measurement-v1"
MAX_TAPE_BYTES = 2_097_152
MAX_REPORT_BYTES = 262_144
MAX_ROWS = 512
MAX_TIME = 253_402_300_799
AUTHORITY = {"execution_authorized": False, "production_decision_authorized": False}
_ROW_FIELDS = frozenset({"instrument", "open_at", "close_at", "available_at", "received_at",
                         "open", "high", "low", "close", "features"})
_REQUEST_FIELDS = frozenset({"schema_version", "dataset_id", "dataset_sha256", "quantity", "signal_threshold",
                             "slippage_bps", "fee_bps", "min_trades", "min_excess_pnl",
                             "max_drawdown_dollars", "initial_equity"})


def canonical(value: Any, *, max_bytes: int = MAX_REPORT_BYTES) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(raw.encode("utf-8")) > max_bytes:
        raise ValueError("AURA replay JSON exceeds bound")
    return raw


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value, max_bytes=MAX_TAPE_BYTES).encode("utf-8")).hexdigest()


def strict_json(raw: str) -> Any:
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ValueError("duplicate JSON key")
            obj[key] = value
        return obj
    def reject(value):
        raise ValueError(f"nonfinite JSON token {value}")
    if len(raw.encode("utf-8")) > MAX_TAPE_BYTES:
        raise ValueError("replay input exceeds bound")
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=reject)


def _num(value: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be finite number")
    try:
        x = float(value)
    except (OverflowError, ValueError) as ex:
        raise ValueError(f"{name} must be finite number") from ex
    if not math.isfinite(x) or not lo <= x <= hi:
        raise ValueError(f"{name} outside finite range [{lo}, {hi}]")
    return x


def _int(value: Any, name: str, lo: int, hi: int) -> int:
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"{name} must be integer in range [{lo}, {hi}]")
    return value


def _id(value: Any, name: str) -> str:
    if not isinstance(value, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value) is None:
        raise ValueError(f"{name} invalid")
    return value


def normalize_replay_request(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, Mapping) or set(raw) != _REQUEST_FIELDS:
        raise ValueError("replay request requires exact fields")
    if raw["schema_version"] != REQUEST_SCHEMA:
        raise ValueError("unsupported replay request version")
    sha = raw["dataset_sha256"]
    if not isinstance(sha, str) or re.fullmatch(r"[a-f0-9]{64}", sha) is None:
        raise ValueError("replay request requires a lowercase SHA-256")
    return {
        "schema_version": REQUEST_SCHEMA,
        "dataset_id": _id(raw["dataset_id"], "dataset_id"),
        "dataset_sha256": sha,
        "quantity": _num(raw["quantity"], "quantity", 0.000001, 1_000),
        "signal_threshold": _num(raw["signal_threshold"], "signal_threshold", 0, 1_000_000),
        "slippage_bps": _num(raw["slippage_bps"], "slippage_bps", 0, 500),
        "fee_bps": _num(raw["fee_bps"], "fee_bps", 0, 500),
        "min_trades": _int(raw["min_trades"], "min_trades", 1, MAX_ROWS),
        "min_excess_pnl": _num(raw["min_excess_pnl"], "min_excess_pnl", 0, 1e10),
        "max_drawdown_dollars": _num(raw["max_drawdown_dollars"], "max_drawdown_dollars", 0, 1e12),
        "initial_equity": _num(raw["initial_equity"], "initial_equity", 0.000001, 1e12),
    }


def _mechanism(raw: Any) -> dict[str, Any]:
    if (not isinstance(raw, Mapping) or set(raw) != {"type", "operator", "inputs", "weights", "outputs"}
            or raw["type"] != "aura_cross_sectional_signal_v1" or raw["operator"] != "weighted_sum"
            or raw["outputs"] != ["score"]):
        raise ValueError("replay requires native allowlisted weighted_sum mechanism")
    inputs, weights = raw["inputs"], raw["weights"]
    if (not isinstance(inputs, list) or not 1 <= len(inputs) <= 8 or len(set(inputs)) != len(inputs)
            or any(not isinstance(n, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", n)
                   for n in inputs) or not isinstance(weights, Mapping) or set(weights) != set(inputs)):
        raise ValueError("invalid native mechanism inputs and weights")
    result = {n: _num(weights[n], f"weight {n}", -1e6, 1e6) for n in sorted(inputs)}
    if not any(result.values()):
        raise ValueError("mechanism requires nonzero weight")
    return {"type": "aura_cross_sectional_signal_v1", "operator": "weighted_sum",
            "inputs": sorted(inputs), "weights": result, "outputs": ["score"]}


def _normalize_tape(tape: Any, mechanism: dict[str, Any], request: dict[str, Any]) -> list[dict[str, Any]]:
    if (not isinstance(tape, dict) or set(tape) != {"schema_version", "dataset_id", "data_kind", "rows"}
            or tape["schema_version"] != TAPE_SCHEMA or tape["dataset_id"] != request["dataset_id"]):
        raise ValueError("replay tape schema/identity mismatch")
    if tape["data_kind"] != "synthetic_fixture":
        raise ValueError("historical or unverified data cannot be replay-enrolled")
    raw_rows = tape["rows"]
    if not isinstance(raw_rows, list) or not 6 <= len(raw_rows) <= MAX_ROWS:
        raise ValueError("replay row count out of bounds")
    rows, seen = [], set()
    for raw in raw_rows:
        if not isinstance(raw, dict) or set(raw) != _ROW_FIELDS:
            raise ValueError("replay tape row has missing/extra fields")
        instrument = _id(raw["instrument"], "instrument")
        start = _int(raw["open_at"], "open_at", 0, MAX_TIME)
        close = _int(raw["close_at"], "close_at", 0, MAX_TIME)
        available = _int(raw["available_at"], "available_at", 0, MAX_TIME)
        received = _int(raw["received_at"], "received_at", 0, MAX_TIME)
        if not start < close <= available <= received:
            raise ValueError("bar or source receipt chronology is invalid")
        identity = (instrument.casefold(), start)
        if identity in seen:
            raise ValueError("duplicated instrument/open_at bar")
        seen.add(identity)
        open_price = _num(raw["open"], "open", 1e-9, 1e9)
        high = _num(raw["high"], "high", 1e-9, 1e9)
        low = _num(raw["low"], "low", 1e-9, 1e9)
        close_price = _num(raw["close"], "close", 1e-9, 1e9)
        if not low <= min(open_price, close_price) <= max(open_price, close_price) <= high:
            raise ValueError("bar OHLC values are inconsistent")
        features = raw["features"]
        if (not isinstance(features, dict) or not set(mechanism["inputs"]) <= set(features)
                or len(features) > 8 or any(not isinstance(k, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", k) for k in features)):
            raise ValueError("missing or invalid source features")
        normalized = {name: _num(value, "feature " + name, -1e6, 1e6) for name, value in features.items()}
        rows.append({"instrument": instrument, "open_at": start, "close_at": close,
                     "available_at": available, "received_at": received, "open": open_price,
                     "high": high, "low": low, "close": close_price, "features": normalized})
    return rows


def _fill(direction: int, bar: dict[str, Any], *, quantity: float, slippage_bps: float,
          fee_bps: float) -> dict[str, float]:
    open_mid, close_mid = bar["open"], bar["close"]
    open_exec = open_mid * (1 + direction * slippage_bps / 10_000)
    close_exec = close_mid * (1 - direction * slippage_bps / 10_000)
    slip = quantity * (open_mid + close_mid) * slippage_bps / 10_000
    entry_slip = quantity * open_mid * slippage_bps / 10_000
    fee = quantity * (open_exec + close_exec) * fee_bps / 10_000
    entry_fee = quantity * open_exec * fee_bps / 10_000
    gross = direction * quantity * (close_mid - open_mid)
    net = gross - slip - fee
    for value in (open_exec, close_exec, slip, entry_slip, fee, entry_fee, gross, net):
        if not math.isfinite(value):
            raise ValueError("nonfinite replay fill or costs")
    return {"fill_mid": open_mid, "exit_mid": close_mid, "fill_price": open_exec,
            "exit_price": close_exec, "gross_pnl": gross, "slippage_dollars": slip,
            "fees_dollars": fee, "net_pnl": net,
            "entry_cost_dollars": entry_slip + entry_fee}


def _account(fills: list[dict[str, Any]], initial: float) -> dict[str, float]:
    equity, peak, trough, drawdown = initial, initial, initial, 0.0
    for trade in fills:
        # Charge the actual opening costs before the realized closing mark.
        intraday = equity - trade["entry_cost_dollars"]
        trough = min(trough, intraday)
        drawdown = max(drawdown, peak - intraday)
        equity += trade["net_pnl"]
        if not math.isfinite(equity):
            raise ValueError("replay equity not finite")
        trough = min(trough, equity)
        drawdown = max(drawdown, peak - equity)
        peak = max(peak, equity)
    return {"final_equity": equity, "minimum_equity": trough, "max_drawdown_dollars": drawdown}


def measure_replay(tape: Any, mechanism: Any, request: Any) -> dict[str, Any]:
    """Measure a deterministic, synthetic-only one-bar-hold next-open replay.

    This is a deliberately modest, bar-proxy fill model. It does not model
    order-book liquidity, asynchronous cancellations or intrabar excursions.
    """
    req, mech = normalize_replay_request(request), _mechanism(mechanism)
    rows = _normalize_tape(tape, mech, req)
    by_instrument = defaultdict(list)
    for row in rows:
        by_instrument[row["instrument"].casefold()].append(row)
    if len(by_instrument) < 2 or any(len(group) < 3 for group in by_instrument.values()):
        raise ValueError("replay requires at least two instruments and three complete bars each")

    candidate, baseline, decisions = [], [], []
    for key, group in sorted(by_instrument.items()):
        group.sort(key=lambda r: r["open_at"])
        for prior, nxt in zip(group[:-1], group[1:]):
            if nxt["open_at"] < prior["close_at"]:
                raise ValueError("overlapping bars are forbidden")
            if nxt["open_at"] > prior["close_at"]:
                raise ValueError("missing contiguous next bar interval (gap)")
            if prior["received_at"] > nxt["open_at"]:
                raise ValueError("signal arrived after next bar already opened")
            score = math.fsum(mech["weights"][name] * prior["features"][name] for name in mech["inputs"])
            if not math.isfinite(score):
                raise ValueError("replay mechanism produced nonfinite score")
            direction = 1 if score > req["signal_threshold"] else -1 if score < -req["signal_threshold"] else 0
            decision = {"instrument": prior["instrument"], "decision_at": prior["received_at"],
                        "bar_close_at": prior["close_at"], "fill_at": nxt["open_at"],
                        "exit_at": nxt["close_at"], "score": score,
                        "side": "LONG" if direction == 1 else "SHORT" if direction == -1 else "FLAT"}
            decisions.append(decision)
            for store, side in ((baseline, 1), (candidate, direction)):
                if side == 0:
                    continue
                fill = _fill(side, nxt, quantity=req["quantity"],
                             slippage_bps=req["slippage_bps"], fee_bps=req["fee_bps"])
                store.append({"instrument": prior["instrument"], "decision_at": prior["received_at"],
                              "fill_at": nxt["open_at"], "exit_at": nxt["close_at"],
                              "side": "LONG" if side == 1 else "SHORT", **fill})
    for records in (candidate, baseline, decisions):
        records.sort(key=lambda row: (row["fill_at"], row["instrument"].casefold(), row["decision_at"]))
    account = _account(candidate, req["initial_equity"])
    baseline_account = _account(baseline, req["initial_equity"])
    cand_pnl = math.fsum(row["net_pnl"] for row in candidate)
    base_pnl = math.fsum(row["net_pnl"] for row in baseline)
    excess = cand_pnl - base_pnl
    if not all(math.isfinite(x) for x in (cand_pnl, base_pnl, excess)):
        raise ValueError("replay aggregate not finite")
    metrics = {
        "data_kind": "synthetic_fixture", "market_performance_evaluated": False,
        "sample_bars": len(rows), "decision_count": len(decisions), "trade_count": len(candidate),
        "candidate_net_pnl": cand_pnl, "always_long_net_pnl": base_pnl,
        "net_excess_over_always_long": excess,
        "candidate_gross_pnl": math.fsum(row["gross_pnl"] for row in candidate),
        "candidate_total_slippage": math.fsum(row["slippage_dollars"] for row in candidate),
        "candidate_total_fees": math.fsum(row["fees_dollars"] for row in candidate),
        **account, "always_long_final_equity": baseline_account["final_equity"],
        "minimum_required_trades": req["min_trades"], "minimum_required_excess": req["min_excess_pnl"],
        "maximum_permitted_drawdown": req["max_drawdown_dollars"],
    }
    passed = (len(candidate) >= req["min_trades"] and excess >= req["min_excess_pnl"]
              and account["max_drawdown_dollars"] <= req["max_drawdown_dollars"])
    result = {
        "schema_version": REPORT_SCHEMA, "stage": STAGE,
        "outcome": "PASS" if passed else "FAIL", "metrics": metrics,
        "request_sha256": digest(req), "mechanism_sha256": digest(mech),
        "tape_sha256": digest(tape), "decisions": decisions, "fills": candidate,
        "baseline_fills": baseline,
        "limitations": [
            "Only registered synthetic fixtures are eligible; never market or trading performance.",
            "Bar open/close proxies, no depth, queue position, partial fills or intrabar drawdown.",
            "Source clocks are checked for order, not independently authenticated.",
            "A stage PASS cannot grant OOS qualification, deployment or broker authority.",
        ], **AUTHORITY,
    }
    result["trace_sha256"] = digest({"decisions": decisions, "fills": candidate, "baseline_fills": baseline})
    canonical(result)
    return result


def _native_candidate(candidate: Mapping[str, Any]) -> dict[str, Any]:
    """Use the same immutable candidate identity as native ASCENDANCY."""
    from .foundry import normalize_candidate
    normalized = normalize_candidate(candidate)
    if normalized.get("candidate_id") != candidate.get("candidate_id"):
        raise RuntimeError("AURA candidate identity integrity failure")
    return normalized


def _read_operator_tape(*, base_dir, evaluator, data_root, dataset_allowlist,
                        registration) -> str:
    """Reuse native POSIX/Windows descriptor-relative admission; no naive Path.read_text."""
    from .aura_worker_adapter import AuraScientificWorker
    reader = AuraScientificWorker(base_dir, evaluator=evaluator, data_root=data_root,
                                  dataset_allowlist=dataset_allowlist)
    return reader._read_dataset(registration)  # Existing guarded source-reader seam.


def _registered_entry(allowlist: Any, request: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(allowlist, dict) or not 1 <= len(allowlist) <= 128:
        raise ValueError("an independent operator source registry is required")
    item = allowlist.get(request["dataset_id"])
    if not isinstance(item, dict) or set(item) != {"relative_path", "sha256", "partition", "data_kind", "evaluation_as_of"}:
        raise ValueError("replay dataset is not independently operator-registered")
    if item["data_kind"] != "synthetic_fixture":
        raise ValueError("historical research source must pass a separate scientific admission review")
    if item["partition"] != "development":
        raise ValueError("replay cannot consume protected or unqualified partitions")
    if item["sha256"] != request["dataset_sha256"]:
        raise ValueError("dataset sha256 does not match the frozen replay request")
    # The native reader validates the path, remaining fields, file containment,
    # the actual bytes and the platform-specific handle identity.
    return dict(item)


def _db_path(base_dir) -> Path:
    root = Path(base_dir)
    return root / "research" / "aura_replay_runs.sqlite3"


def _open_store(base_dir) -> sqlite3.Connection:
    path = _db_path(base_dir)
    # Reject a symlinked state directory or database. This does not claim an
    # adversarial filesystem sandbox; operator base_dir remains trusted.
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError("replay state must not use symlinked research paths")
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=15, isolation_level=None)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=15000")
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=FULL")
        con.execute("""CREATE TABLE IF NOT EXISTS artifacts (
            candidate_id TEXT PRIMARY KEY, candidate_sha256 TEXT NOT NULL,
            request_sha256 TEXT NOT NULL, registration_sha256 TEXT NOT NULL,
            report_json TEXT NOT NULL, receipt_json TEXT NOT NULL,
            artifact_sha256 TEXT NOT NULL, recorded_at TEXT NOT NULL)""")
        con.execute("""CREATE TRIGGER IF NOT EXISTS replay_artifact_no_update
                       BEFORE UPDATE ON artifacts BEGIN SELECT RAISE(ABORT, 'immutable AURA replay artifact'); END""")
        con.execute("""CREATE TRIGGER IF NOT EXISTS replay_artifact_no_delete
                       BEFORE DELETE ON artifacts BEGIN SELECT RAISE(ABORT, 'immutable AURA replay artifact'); END""")
    except BaseException:
        con.close()
        raise
    return con


def _artifact_digest(candidate_id, candidate_sha, request_sha, registration_sha, report_raw, receipt_raw):
    return digest({"candidate_id": candidate_id, "candidate_sha256": candidate_sha,
                   "request_sha256": request_sha, "registration_sha256": registration_sha,
                   "report_json": report_raw, "receipt_json": receipt_raw})


def _read_artifact(con, candidate_id, candidate_sha, request_sha, registration_sha):
    row = con.execute("SELECT * FROM artifacts WHERE candidate_id=?", (candidate_id,)).fetchone()
    if row is None:
        return None
    try:
        if (row["candidate_sha256"] != candidate_sha or row["request_sha256"] != request_sha
                or row["registration_sha256"] != registration_sha):
            raise ValueError("immutable candidate, request or enrollment changed")
        expected = _artifact_digest(candidate_id, candidate_sha, request_sha, registration_sha,
                                    row["report_json"], row["receipt_json"])
        if expected != row["artifact_sha256"]:
            raise ValueError("artifact digest mismatch")
        report, receipt = strict_json(row["report_json"]), strict_json(row["receipt_json"])
        if (not isinstance(report, dict) or not isinstance(receipt, dict)
                or report.get("stage") != STAGE or receipt.get("stage") != STAGE
                or report.get("outcome") != receipt.get("outcome")
                or receipt.get("candidate_id") != candidate_id
                or report.get("request_sha256") != request_sha
                or receipt.get("metrics", {}).get("measurement_sha256") != digest(report)):
            raise ValueError("artifact internal binding mismatch")
        return {"report": report, "receipt": receipt, "artifact_sha256": expected}
    except (TypeError, ValueError, KeyError, UnicodeError) as ex:
        raise RuntimeError("AURA replay retained artifact integrity failure") from ex


def _store_artifact(con, candidate_id, candidate_sha, request_sha, registration_sha, report, receipt):
    report_raw = canonical(report)
    receipt_raw = canonical(receipt)
    artifact_hash = _artifact_digest(candidate_id, candidate_sha, request_sha, registration_sha,
                                     report_raw, receipt_raw)
    observed = receipt["observed_at"]
    con.execute("BEGIN IMMEDIATE")
    try:
        existing = _read_artifact(con, candidate_id, candidate_sha, request_sha, registration_sha)
        if existing is None:
            con.execute("""INSERT INTO artifacts VALUES(?,?,?,?,?,?,?,?)""",
                        (candidate_id, candidate_sha, request_sha, registration_sha,
                         report_raw, receipt_raw, artifact_hash, observed))
            con.execute("COMMIT")
            return {"report": report, "receipt": receipt,
                    "artifact_sha256": artifact_hash, "idempotent": False}
        con.execute("COMMIT")
        return {**existing, "idempotent": True}
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise


def run_candidate(base_dir, *, evaluator, data_root, dataset_allowlist,
                  candidate_id: str) -> dict[str, Any]:
    """Submit one measured replay receipt to the *existing* evaluator cascade.

    A committed artifact precedes evaluator submission so an interrupted ACK
    retries its exact receipt without reopening the dataset or spending again.
    """
    _id(candidate_id, "candidate_id")
    if not re.fullmatch(r"[a-f0-9]{64}", candidate_id):
        raise ValueError("native evaluator candidate_id must be 64-hex SHA")
    candidate = _native_candidate(evaluator.candidate_definition(candidate_id))
    if candidate["candidate_id"] != candidate_id:
        raise RuntimeError("AURA replay native candidate identity integrity failure")
    req = normalize_replay_request(candidate["metadata"].get("aura_replay"))
    registered = _registered_entry(dataset_allowlist, req)
    candidate_sha = digest(candidate)
    request_sha = digest(req)
    registration_sha = digest(registered)
    con = _open_store(base_dir)
    try:
        existing = _read_artifact(con, candidate_id, candidate_sha, request_sha, registration_sha)
        if existing is None:
            current = evaluator.candidate(candidate_id)
            if current["state"] != "EVALUATING" or current["next_stage"] != STAGE:
                raise ValueError("AURA replay requires the existing evaluator's LOW_FIDELITY_REPLAY stage")
            started = time.monotonic()
            raw = _read_operator_tape(base_dir=base_dir, evaluator=evaluator, data_root=data_root,
                                      dataset_allowlist=dataset_allowlist, registration=registered)
            if not isinstance(raw, str):
                raise ValueError("source reader must supply exact UTF-8 text")
            raw_bytes = raw.encode("utf-8")
            if len(raw_bytes) > MAX_TAPE_BYTES or hashlib.sha256(raw_bytes).hexdigest() != registered["sha256"]:
                raise ValueError("replay source bytes or registered sha256 mismatch")
            tape = strict_json(raw)
            report = measure_replay(tape, candidate["mechanism"], req)
            report["raw_source_sha256"] = registered["sha256"]
            canonical(report)
            wall_seconds = max(0.0, time.monotonic() - started)
            evidence_hash = digest(report)
            observed = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            receipt = {
                "candidate_id": candidate_id, "evaluation_contract_hash": candidate["evaluation_contract"]["contract_hash"],
                "source_repo": candidate["source_repo"], "source_commit": candidate["source_commit"],
                "stage": STAGE, "outcome": report["outcome"],
                "metrics": {**report["metrics"], "measurement_sha256": evidence_hash,
                            "raw_source_sha256": registered["sha256"],
                            "synthetic_fixture": True},
                "evidence": ["aura-replay-measurement:" + evidence_hash,
                             "dataset-sha256:" + registered["sha256"],
                             "policy:synthetic-only-next-bar-no-live-authority"],
                "resource_usage": {"evaluations": 1, "wall_seconds": wall_seconds, "cost_units": 0.0},
                "observed_at": observed, **AUTHORITY,
            }
            canonical(receipt, max_bytes=65536)
            stored = _store_artifact(con, candidate_id, candidate_sha, request_sha, registration_sha,
                                     report, receipt)
        else:
            stored = {**existing, "idempotent": True}
    finally:
        con.close()
    # Exact native retry is safe even if a previous PASS/FAIL advanced the stage.
    evaluation = evaluator.record(stored["receipt"])
    return {"schema_version": "icarus-aura-replay-submission-v1", "candidate_id": candidate_id,
            "report": stored["report"], "artifact_sha256": stored["artifact_sha256"],
            "evaluation": evaluation, "idempotent": bool(stored["idempotent"] or evaluation["idempotent"]),
            **AUTHORITY}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ICARUS AURA bounded research-only native replay")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="execute one registered synthetic candidate after SMOKE_NULLS PASS")
    run.add_argument("--base-dir", type=Path, required=True)
    run.add_argument("--data-root", type=Path, required=True)
    run.add_argument("--registry", type=Path, required=True)
    run.add_argument("--candidate-id", required=True)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        from .evaluator import EvaluatorCascade
        with args.registry.open("rb") as stream:
            raw = stream.read(MAX_TAPE_BYTES + 1)
        registry = strict_json(raw.decode("utf-8"))
        evaluator = EvaluatorCascade(args.base_dir)
        result = run_candidate(args.base_dir, evaluator=evaluator, data_root=args.data_root,
                               dataset_allowlist=registry, candidate_id=args.candidate_id)
        print(canonical(result, max_bytes=MAX_TAPE_BYTES))
        return 0
    except (ValueError, TypeError, RuntimeError, UnicodeError, KeyError, OSError, sqlite3.DatabaseError) as ex:
        print(canonical({"status": "BLOCKED", "error_type": type(ex).__name__,
                         "message": str(ex)[:500], **AUTHORITY}), file=sys.stdout)
        return 2


if __name__ == "__main__":
    sys.exit(main())