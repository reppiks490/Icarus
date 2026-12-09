"""Compose five pinned research subsystems on one synthetic, frozen cohort."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import importlib
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from icarus_engine.blackbox_horizon import digest, paired_bounds


REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE_PINS = {
    "reppiks490/Icarus": "402544ac403820012770e961d872f6a6f04dc43b",
    "reppiks490/aion-parallax-research": "341388e8efa6902a5416f46d5f52724ba964f65f",
    "reppiks490/daedalus-research-os": "2682e24ec4caf8a29a7a002685d3612848c64c06",
    "reppiks490/icarus-causal-router": "878f8df78e0a872fd29b9c2d35e0393328e71549",
    "reppiks490/icarus-csv-evidence-lab": "feb89ea6ff7c5bc9cfc4212dd5e4d2ff20a8ea00",
}
MODULES = (
    ("aion-parallax-research", "aion", "aion.contracts", "aion.store"),
    ("daedalus-research-os", "src/daedalus", "daedalus.splits"),
    ("icarus-causal-router", "causal_router", "causal_router.engine"),
    ("icarus-csv-evidence-lab", "src/csv_evidence", "csv_evidence.audit"),
)
HORIZON_BLOB = "d2b08fd86fda9c67181bc1be8dfa7089c57bed0a"
FIXTURE_BARS = 79
START = 1_790_000_000
INTERVAL = 60
NS = 1_000_000_000
FIELDS = ("open", "high", "low", "close", "volume")
FEATURE_NAMES = ("lagged_direction",)
FAMILIES = ("trend", "reverse")
COHORT = tuple(range(27, 51)) + tuple(range(54, 78))
CUTOFF = START + 77 * INTERVAL + 65
RESEARCH_THRESHOLDS = (.0, .20, .40)
ARTIFACT = REPO_ROOT / "icarus_engine" / "unified-replay.json"


def _git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True, encoding="utf-8").strip()


def _load_native_apis(siblings):
    horizon_file = REPO_ROOT / "icarus_engine" / "blackbox_horizon.py"
    if _git(REPO_ROOT, "hash-object", "--no-filters", str(horizon_file)) != HORIZON_BLOB:
        # Git for Windows may check out source as CRLF.
        normalized = horizon_file.read_bytes().replace(b"\r\n", b"\n")
        git_blob = b"blob " + str(len(normalized)).encode("ascii") + b"\0" + normalized
        if hashlib.sha1(git_blob).hexdigest() != HORIZON_BLOB:
            raise ValueError("Icarus Horizon does not match the pinned source blob")
    api = []
    for repo, package, *modules in MODULES:
        checkout = siblings / repo
        if (_git(checkout, "rev-parse", "HEAD") != SOURCE_PINS["reppiks490/" + repo]
                or _git(checkout, "status", "--porcelain", "--untracked-files=all", "--", package)):
            raise ValueError(f"{repo} does not match the pinned source checkout")
        source = checkout / package
        sys.path.insert(0, str(source.parent))
        try:
            for name in modules:
                module = importlib.import_module(name)
                if source.resolve() not in Path(module.__file__).resolve().parents:
                    raise ValueError(f"{name} resolved outside the pinned checkout")
                api.append(module)
        finally:
            sys.path.remove(str(source.parent))
    return api


def _bar_time(index):
    return START + index * INTERVAL


def _issue(index):
    return _bar_time(index) + 5


def _arrival(index):
    return _bar_time(index) + (25 if index % 11 == 0 else 2)


def _label_receipt(index):
    # Delays are committed by index alone. They do not inspect the label.
    return _arrival(index + 1) + (370 if index % 7 == 0 or index % 19 == 0 else 12)


def _csv_bytes():
    target = io.StringIO(newline="")
    writer = csv.writer(target, lineterminator="\n")
    writer.writerow(("time", *FIELDS))
    close, direction = 1000, 1
    for index in range(FIXTURE_BARS):
        previous = close
        if index and (index % 4 == 0 or 35 <= index < 46 or index >= 70):
            direction = -direction
        close = previous + direction * (1 + index % 3)
        timestamp = datetime.fromtimestamp(_bar_time(index), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        writer.writerow((timestamp, previous, max(previous, close) + 1, min(previous, close) - 1,
                         close, 20 + index % 7))
    return target.getvalue().encode("ascii")


def _populate_ledger(path, contract, event_store, audit, *, arrival=_arrival):
    source_bytes = _csv_bytes()
    path.write_bytes(source_bytes)
    structure = audit.audit_file(path, delimiter=",")
    source_hash = hashlib.sha256(source_bytes).hexdigest()
    if (structure["sha256"] != source_hash or structure["rows"] != FIXTURE_BARS
            or not structure["parse_complete"] or structure["finding_counts"]):
        raise ValueError("synthetic fixture failed structural audit")
    store = event_store.EventStore(path.with_suffix(".sqlite3"))
    source = contract.SourceSpec("UNIFIED:CANDLES", "synthetic-clock:1m", "SYNTH",
                                 ("bar",), contract.EvidenceTier.CANDLE_PROXY, source_hash,
                                 origin="synthetic", evidence_reference="unified-replay-v1")
    store.register(source)
    bars = []
    for index, row in enumerate(csv.DictReader(io.StringIO(source_bytes.decode("ascii")))):
        event_ns = int(datetime.fromisoformat(row["time"]).timestamp()) * NS
        arrival_ns = arrival(index) * NS
        payload = {name: int(row[name]) for name in FIELDS}
        bars.append(payload)
        store.append(contract.Observation(
            source.source_id, f"bar-{index}", 1, "bar", event_ns, arrival_ns, arrival_ns,
            contract.EvidenceTier.CANDLE_PROXY, payload,
            quality_flags=("synthetic",), availability_basis="synthetic",
        ))
    return structure, store, bars


def _direction(current, previous):
    return 1 if current > previous else -1


def _features(store, index):
    rows = {row["event"]["event_ns"] // NS: row
            for row in store.asof(_issue(index) * NS, symbol="SYNTH")}
    current, previous = rows.get(_bar_time(index)), rows.get(_bar_time(index - 1))
    if not current or not previous:
        return None
    events = (current["event"], previous["event"])
    feature = _direction(events[0]["payload"]["close"], events[1]["payload"]["close"])
    return feature, max(event["available_ns"] for event in events) // NS, current["event_hash"]


def _decision(index, feature, source, split):
    direction, available_time, _ = feature
    return {"type": "decision", "id": f"d-{index}", "observed_at": _issue(index),
            "decided_at": _issue(index), "asset": "SYNTH", "timeframe": "1m",
            "source_digest": source, "feature_names": list(FEATURE_NAMES), "features": [direction],
            "event_time": _bar_time(index), "available_at": available_time, "split": split}


def _setup_router(router, source, *, min_score=.20):
    reviews = {
        family + "@v1": {"asset": "SYNTH", "timeframe": "1m", "source_digest": source,
                         "evidence_digest": digest([source, family])}
        for family in FAMILIES
    }
    engine = router.Engine(router.Policy(feature_names=FEATURE_NAMES, reviewed=reviews, sources=(source,),
                                         min_feedback=4, uncertainty_penalty=.12, switch_penalty=.03,
                                         min_score=min_score))
    for key, review in reviews.items():
        family, version = key.split("@")
        engine.apply({"type": "candidate", "id": "register-" + family, "observed_at": 0,
                      "candidate_id": family, "version": version, **review,
                      "feature_names": list(FEATURE_NAMES), "expires_at": CUTOFF + 1,
                      "split": "development"})
    return engine


def _target(bars, index):
    return _direction(bars[index + 1]["close"], bars[index]["close"])


def _train(engine, train_indices, available_features, bars, source, test_start):
    events = []
    for index in train_indices:
        features = available_features[index]
        if index in COHORT or features is None or _label_receipt(index) >= test_start:
            continue
        events.append(_decision(index, features, source, "development"))
        correct = features[0] == _target(bars, index)
        events.append({"type": "outcome", "id": f"o-{index}", "decision_id": f"d-{index}",
                       "event_time": _bar_time(index + 1), "observed_at": _label_receipt(index),
                       "rewards": {"trend@v1": .45 if correct else -.55,
                                   "reverse@v1": -.55 if correct else .45},
                       "split": "development", "reward_basis": "net_risk_units"})
    for event in sorted(events, key=lambda event: (event["observed_at"], event["id"])):
        engine.apply(event)
    return len(events) // 2


def _inspect(engine, index, feature, control_feature, bars, source, fold):
    label_known = _label_receipt(index) <= CUTOFF
    selected, rival, candidate = None, None, None
    state = "FEATURE_UNAVAILABLE"
    if feature is not None:
        result = engine.apply(_decision(index, feature, source, "shadow"))
        selected = result["selected"]
        state = "SELECTED" if selected else "ABSTAINED"
        if label_known:
            rival = int(feature[0] == _target(bars, index))
            if selected:
                candidate = rival if selected == "trend@v1" else 1 - rival
    timely = (int(control_feature[0] == _target(bars, index))
              if label_known and control_feature is not None else None)
    return {"id": f"bar-{index}", "fold": fold, "bar": index, "state": state, "selected": selected,
            "candidate_correct": candidate, "rival_correct": rival,
            "timely_control_rival_correct": timely,
            "label_available_at_cutoff": label_known, "decision_at": _issue(index),
            "feature_available_at": feature[1] if feature is not None else None,
            "feature_event_hash": feature[2] if feature is not None else None,
            "feedback_delay_seconds": _label_receipt(index) - _issue(index) if label_known else None}


def _route(router, source, folds, features, timely_features, bars, *, threshold, development_features=None):
    timeline, fold_rows = [], []
    for number, fold in enumerate(folds, 1):
        first, last = int(fold.test_idx[0]), int(fold.test_idx[-1])
        engine = _setup_router(router, source, min_score=threshold)
        training = features if development_features is None else development_features
        train_size = _train(engine, map(int, fold.train_idx), training, bars, source, _issue(first))
        for index in map(int, fold.test_idx):
            timeline.append(_inspect(engine, index, features[index], timely_features[index],
                                     bars, source, number))
        if engine.summary()["metrics"]["settled"] != train_size:
            raise ValueError("held-out outcomes crossed the router training boundary")
        fold_rows.append({"fold": number, "first_bar": first, "last_bar": last,
                          "development_labels": train_size, "heldout_updates": 0})
    return timeline, fold_rows


def _pairs(timeline, *, operational):
    return [
        [row["id"], 0 if operational and row["selected"] is None else row["candidate_correct"],
         row["rival_correct"]]
        for row in timeline
    ]


def _measure(timeline):
    pairs = _pairs(timeline, operational=False)
    operational = _pairs(timeline, operational=True)
    return {
        "features_missing": sum(row["state"] == "FEATURE_UNAVAILABLE" for row in timeline),
        "selected": sum(row["state"] == "SELECTED" for row in timeline),
        "abstained": sum(row["state"] == "ABSTAINED" for row in timeline),
        "pending": sum(not row["label_available_at_cutoff"] for row in timeline),
        "latent": paired_bounds(pairs, digest(pairs)),
        "operational": paired_bounds(operational, digest(operational)),
    }


def _sweep(router, source, folds, schedules, timely_features, bars):
    cells = []
    for schedule, features in schedules.items():
        for threshold in RESEARCH_THRESHOLDS:
            timeline, _ = _route(router, source, folds, features, timely_features, bars, threshold=threshold)
            cells.append({"schedule": schedule, "threshold": format(threshold, ".2f"), **_measure(timeline)})
    return cells


def _separate_timing(router, source, folds, original, timely, bars):
    inputs = {"original": original, "timely": timely}
    cells = []
    for development, training in inputs.items():
        for holdout, features in inputs.items():
            timeline, rows = _route(router, source, folds, features, timely, bars, threshold=.20,
                                    development_features=training)
            cells.append({"development": development, "holdout": holdout,
                          "development_labels": sum(row["development_labels"] for row in rows),
                          **_measure(timeline)})
    return cells


def run_replay(siblings: Path) -> dict:
    """Execute with temporary fixtures and return a receipt with no local paths."""
    contracts, store_module, splits, router, csv_audit = _load_native_apis(Path(siblings).resolve())
    with TemporaryDirectory(prefix="icarus-unified-replay-") as directory:
        structure, ledger, bars = _populate_ledger(Path(directory) / "synthetic.csv", contracts,
                                                  store_module, csv_audit)
        _, timely_ledger, _ = _populate_ledger(Path(directory) / "timely-control.csv", contracts,
                                               store_module, csv_audit,
                                               arrival=lambda index: _bar_time(index) + 2)
        source = structure["sha256"]
        integrity = ledger.verify_chain()
        timely_integrity = timely_ledger.verify_chain()
        features = [_features(ledger, index) for index in range(FIXTURE_BARS)]
        timely_features = [_features(timely_ledger, index) for index in range(FIXTURE_BARS)]
        _, stress_ledger, _ = _populate_ledger(Path(directory) / "stress-delay.csv", contracts,
                                              store_module, csv_audit,
                                              arrival=lambda index: _bar_time(index) + (25 if index % 5 == 0 else 2))
        stress_ledger.verify_chain()
        stress_features = [_features(stress_ledger, index) for index in range(FIXTURE_BARS)]
        folds = splits.PurgedWalkForwardSplit(n_splits=2, min_train_size=24, test_size=24,
                                             purge_bars=3, embargo_bars=3).split(len(bars))
        actual_cohort = tuple(int(index) for fold in folds for index in fold.test_idx)
        if actual_cohort != COHORT:
            raise ValueError("DAEDALUS folds no longer match the frozen cohort")
        timeline, fold_rows = _route(router, source, folds, features, timely_features, bars, threshold=.20)
        sweep = _sweep(router, source, folds, {"timely": timely_features, "original": features,
                                               "stress": stress_features}, timely_features, bars)
        timing = _separate_timing(router, source, folds, features, timely_features, bars)
    paired = _pairs(timeline, operational=False)
    operational = _pairs(timeline, operational=True)
    timely_pairs = [[row["id"], row["timely_control_rival_correct"], row["rival_correct"]] for row in timeline]
    horizon = paired_bounds(paired, digest(paired))
    counts = {
        "source_rows": structure["rows"], "folds": len(fold_rows), "opportunities": len(COHORT),
        "feature_unavailable": sum(row["state"] == "FEATURE_UNAVAILABLE" for row in timeline),
        "abstained": sum(row["state"] == "ABSTAINED" for row in timeline),
        "selected": sum(row["state"] == "SELECTED" for row in timeline),
        "pending_labels": sum(not row["label_available_at_cutoff"] for row in timeline),
        "complete_pairs": horizon["paired"],
        "timely_control_extra_scored": sum(row["rival_correct"] is None
                                           and row["timely_control_rival_correct"] is not None for row in timeline),
    }
    stages = [
        {"id": "csv", "title": "CSV Evidence Lab",
         "detail": f"Scanned {structure['rows']} synthetic rows and verified the exact fixture hash."},
        {"id": "aion", "title": "AION",
         "detail": f"Verified {integrity['events']} ledger entries. {counts['feature_unavailable']} opportunities lacked an exact bar pair at issuance."},
        {"id": "daedalus", "title": "DAEDALUS",
         "detail": f"Produced {len(fold_rows)} purged, embargoed folds with {len(COHORT)} frozen opportunities."},
        {"id": "router", "title": "Causal Router",
         "detail": f"Selected a candidate at {counts['selected']} opportunities and learned from zero held-out outcomes."},
        {"id": "horizon", "title": "Horizon",
         "detail": f"Retained all {len(COHORT)} opportunities in the paired bounds despite {counts['pending_labels']} pending labels."},
    ]
    receipt = {"schema": "icarus-unified-replay-v1", "evidence_grade": "SYNTHETIC_REPLAY",
               "execution_authorized": False, "production_decision_authorized": False,
               "market_validation": False, "statistical_independence_proven": False,
               "sources": SOURCE_PINS, "fixture_sha256": source, "aion_head": integrity["head_hash"],
               "cutoff": CUTOFF, "counts": counts, "stages": stages, "timeline": timeline,
               "folds": fold_rows, "horizon": horizon, "sensitivity": sweep, "timing_decomposition": timing,
               "horizon_operational": paired_bounds(operational, digest(operational)),
               "timely_control": {"aion_head": timely_integrity["head_hash"],
                                  "feature_unavailable": sum(timely_features[index] is None for index in COHORT),
                                  "paired": paired_bounds(timely_pairs, digest(timely_pairs))}}
    return {**receipt, "receipt_id": digest(receipt)}


def receipt_bytes(receipt):
    return (json.dumps(receipt, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--siblings", type=Path, default=REPO_ROOT.parent,
                        help="directory holding the four pinned sibling checkouts")
    parser.add_argument("--check", action="store_true", help="check the packaged receipt byte for byte")
    args = parser.parse_args(argv)
    payload = receipt_bytes(run_replay(args.siblings))
    if args.check:
        if ARTIFACT.read_bytes().replace(b"\r\n", b"\n") != payload:
            parser.exit(1, "Packaged receipt does not match the replay.\n")
        return
    sys.stdout.buffer.write(payload)


if __name__ == "__main__":
    main()
