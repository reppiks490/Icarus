"""Run pinned Qlib conversion, readback and model fitting on a synthetic fixture.

This explicitly invoked interoperability check never reads provider data or
changes the ICARUS engine.  A successful receipt proves this synthetic run, not
forecasting ability, market performance, owner-machine readiness or trading
authority.  Native dependencies are required; absence is a failure, not a skip.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
import hashlib
from importlib import metadata, util
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

from .external_qlib_prepare import prepare_qlib_csv
from .external_qlib_verify import verify_qlib_binary
from .external_research import export_qlib_staging, emit_quarantined_handoff


QLIB_REVISION = "da920b7f954f48ab1bb64117c976710de198373e"
QLIB_VERSION = "0.9.7"
PRODUCER_REPOSITORY = "reppiks490/Icarus"
FIXTURE_ID = "icarus-qlib-synthetic-bars-v1"
CONTRACT_ID = "NQH2026"
FREQUENCY = "5min"
ROW_COUNT = 24
TRAIN_COUNT = 16
NUMERIC_TOLERANCE = 1e-5
SOURCE_PATHS = (
    "icarus_engine/__init__.py",
    "icarus_engine/external_qlib_native.py",
    "icarus_engine/external_qlib_prepare.py",
    "icarus_engine/external_qlib_verify.py",
    "icarus_engine/external_research.py",
    "icarus_engine/external_research_verify.py",
)
CHECK_NAMES = (
    "upstream_dump_executed",
    "structural_binary_parity",
    "native_calendar_readback",
    "native_instrument_readback",
    "native_feature_readback",
    "native_expression_readback",
    "native_model_fit",
    "native_model_predict",
    "chronological_split_verified",
)


class NativeExecutionRejected(ValueError):
    """Native execution or its evidence did not satisfy the fixed contract."""

    def __init__(self, reason: str, *, diagnostic: str | None = None):
        super().__init__(reason)
        # Library callers receive structured failure data. Only the CLI emits it.
        self.diagnostic = diagnostic[-6000:] if diagnostic else None


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise NativeExecutionRejected(reason)


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _git(root: Path, *args: str) -> bytes:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args], check=True, capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise NativeExecutionRejected("GIT_IDENTITY_UNAVAILABLE") from exc
    return result.stdout


def _check_checkout(root: Path, expected_revision: str | None) -> str:
    """Require an actual clean Git checkout, not a caller-attested revision."""
    _require(root.is_dir() and not root.is_symlink(), "SOURCE_DIRECTORY_INVALID")
    actual_root = Path(_git(root, "rev-parse", "--show-toplevel").decode().strip())
    _require(actual_root.resolve() == root.resolve(), "SOURCE_NOT_REPOSITORY_ROOT")
    actual = _git(root, "rev-parse", "--verify", "HEAD").decode().strip()
    _require(re.fullmatch(r"[0-9a-f]{40}", actual) is not None, "SOURCE_REVISION_INVALID")
    if expected_revision is not None:
        _require(
            re.fullmatch(r"[0-9a-f]{40}", expected_revision) is not None
            and actual == expected_revision,
            "SOURCE_REVISION_MISMATCH",
        )
    _require(
        not _git(root, "status", "--porcelain", "--untracked-files=no").strip(),
        "TRACKED_SOURCE_DIRTY",
    )
    return actual


def _source_identity(root: Path, revision: str) -> list[dict[str, object]]:
    records = []
    for relative in SOURCE_PATHS:
        path = root / relative
        _require(path.is_file() and not path.is_symlink(), "PRODUCER_SOURCE_MISSING")
        committed = _git(root, "show", f"{revision}:{relative}")
        digest = _hash(path)
        _require(
            hashlib.sha256(committed).hexdigest() == digest,
            "PRODUCER_SOURCE_NOT_REVISION_BOUND",
        )
        records.append({"path": relative, "sha256": digest})
    return records


def _check_qlib_install(qlib_source: Path) -> dict[str, object]:
    try:
        version = metadata.version("pyqlib")
    except metadata.PackageNotFoundError as exc:
        raise NativeExecutionRejected("NATIVE_QLIB_NOT_INSTALLED") from exc
    _require(version == QLIB_VERSION, "NATIVE_QLIB_VERSION_MISMATCH")
    spec = util.find_spec("qlib")
    _require(spec is not None and spec.origin is not None, "NATIVE_QLIB_IMPORT_MISSING")
    origin = Path(spec.origin)
    _require(
        not origin.is_symlink()
        and origin.resolve() == (qlib_source / "qlib" / "__init__.py").resolve(),
        "NATIVE_QLIB_IMPORT_SOURCE_MISMATCH",
    )
    dump = qlib_source / "scripts" / "dump_bin.py"
    _require(dump.is_file() and not dump.is_symlink(), "NATIVE_QLIB_DUMP_MISSING")
    _require(
        hashlib.sha256(_git(qlib_source, "show", f"{QLIB_REVISION}:scripts/dump_bin.py")).hexdigest()
        == _hash(dump),
        "NATIVE_QLIB_DUMP_SOURCE_MISMATCH",
    )
    return {"qlib_version": version, "qlib_dump_sha256": _hash(dump)}


def _output_path(output: Path, producer_root: Path, qlib_source: Path) -> Path:
    output = output.expanduser().absolute()
    _require(not output.exists() and not output.is_symlink(), "OUTPUT_ALREADY_EXISTS")
    _require(output.parent.is_dir(), "OUTPUT_PARENT_MISSING")
    for path in (output.parent, *output.parent.parents):
        _require(not path.is_symlink(), "OUTPUT_PARENT_SYMLINK")
    for source in (producer_root, qlib_source):
        _require(not output.is_relative_to(source.resolve()), "OUTPUT_INSIDE_SOURCE_CHECKOUT")
    return output


def synthetic_rows() -> list[dict[str, object]]:
    """Fixed quarter-point numbers; no exchange observations or market claims."""
    start = datetime(2026, 1, 5, 14, 30, tzinfo=timezone.utc)
    rows = []
    for index in range(ROW_COUNT):
        opened = 100.0 + index * 0.25
        delta = (index % 7 + 1) * 0.25
        closed = opened + delta
        rows.append({
            "timestamp": (start + timedelta(minutes=5 * index)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "contract_id": CONTRACT_ID,
            "open": opened,
            "high": closed + 1.0,
            "low": opened - 1.0,
            "close": closed,
            "volume": index * 11,
        })
    return rows


def experiment_plan(rows: list[dict[str, object]]) -> dict[str, object]:
    times = [row["timestamp"] for row in rows]
    return {
        "schema_version": "icarus-qlib-synthetic-plan-v1",
        "fixture_id": FIXTURE_ID,
        "claim_scope": "synthetic_api_interoperability",
        "feature": "same_bar_close_minus_open",
        "label": "same_bar_high_minus_low",
        "feature_expression": "$close-$open",
        "label_expression": "$high-$low",
        "rows": ROW_COUNT,
        "train_rows": TRAIN_COUNT,
        "test_rows": ROW_COUNT - TRAIN_COUNT,
        "frequency": FREQUENCY,
        "contract_id": CONTRACT_ID,
        "train_timestamps": times[:TRAIN_COUNT],
        "test_timestamps": times[TRAIN_COUNT:],
        "expected_relation": {"slope": 1.0, "intercept": 2.0},
        "model_parameters": {
            "estimator": "ols", "alpha": 0.0,
            "fit_intercept": True, "include_valid": False,
        },
        "no_hyperparameter_search": True,
        "test_used_for_fit": False,
        "forecasting_validated": False,
    }


def _write_fixture(root: Path, rows: list[dict[str, object]]) -> None:
    (root / "raw").mkdir()
    with (root / "raw" / "synthetic-bars.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    # This immutable plan precedes conversion, dataset loading, fitting and prediction.
    _write_json(root / "experiment_plan.json", experiment_plan(rows))


def _run_dump(source: Path, root: Path, runtime: Path) -> None:
    command = [
        sys.executable, str(source / "scripts" / "dump_bin.py"), "dump_all",
        "--data_path", str(root / "prepared" / "qlib_input"),
        "--qlib_dir", str(root / "native"), "--freq", FREQUENCY,
        "--include_fields", "open,high,low,close,volume,factor", "--max_workers", "1",
    ]
    environment = dict(os.environ)
    environment.update({
        "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1", "PYTHONNOUSERSITE": "1", "PYTHONHASHSEED": "0",
    })
    try:
        subprocess.run(
            command, check=True, capture_output=True, text=True, encoding="utf-8", timeout=120,
            cwd=runtime, env=environment,
        )
    except subprocess.CalledProcessError as exc:
        raise NativeExecutionRejected(
            "NATIVE_QLIB_DUMP_FAILED", diagnostic=exc.stderr,
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise NativeExecutionRejected("NATIVE_QLIB_DUMP_TIMEOUT") from exc


def _numeric_equal(actual: object, expected: float, reason: str) -> None:
    try:
        value = float(actual)
    except (TypeError, ValueError, OverflowError) as exc:
        raise NativeExecutionRejected(reason) from exc
    _require(math.isfinite(value) and math.isclose(value, expected, rel_tol=0, abs_tol=NUMERIC_TOLERANCE), reason)


def _native_readback_and_fit(root: Path, runtime: Path, rows: list[dict[str, object]]) -> None:
    # Imports occur only after exact-source and installed-distribution validation.
    import qlib
    import pandas as pd
    from qlib.data import D
    from qlib.data.dataset import DatasetH
    from qlib.data.dataset.handler import DataHandlerLP
    from qlib.data.dataset.loader import QlibDataLoader
    from qlib.contrib.model.linear import LinearModel

    _require(qlib.__version__ == QLIB_VERSION, "NATIVE_QLIB_RUNTIME_VERSION_MISMATCH")
    qlib.init(
        provider_uri=str(root / "native"), region="us", kernels=1,
        expression_cache=None, dataset_cache=None,
        exp_manager={
            "class": "MLflowExpManager", "module_path": "qlib.workflow.expm",
            "kwargs": {"uri": (runtime / "mlruns").as_uri(), "default_exp_name": "synthetic_interoperability"},
        },
    )

    def utc(value: object) -> str:
        stamp = pd.Timestamp(value)
        _require(stamp.tzinfo is None, "UNEXPECTED_NATIVE_TIMESTAMP_ZONE")
        return stamp.strftime("%Y-%m-%dT%H:%M:%SZ")

    times = [str(row["timestamp"]) for row in rows]
    naive = [value.replace("T", " ").removesuffix("Z") for value in times]
    calendar = [utc(value) for value in D.calendar(freq=FREQUENCY)]
    _require(calendar == times, "NATIVE_CALENDAR_MISMATCH")
    instruments = D.list_instruments(D.instruments("all"), freq=FREQUENCY, as_list=True)
    _require(instruments == [CONTRACT_ID], "NATIVE_INSTRUMENT_MISMATCH")
    fields = ["$open", "$high", "$low", "$close", "$volume", "$factor", "Ref($close,1)"]
    frame = D.features(
        [CONTRACT_ID], fields, start_time=naive[0], end_time=naive[-1],
        freq=FREQUENCY, disk_cache=0,
    )
    _require(frame.shape == (ROW_COUNT, len(fields)) and list(frame.columns) == fields, "NATIVE_FEATURE_SHAPE_MISMATCH")
    _require(list(frame.index.names) == ["instrument", "datetime"], "NATIVE_FEATURE_INDEX_MISMATCH")
    observations = []
    for index, ((instrument, timestamp), values) in enumerate(frame.iterrows()):
        _require(instrument == CONTRACT_ID and utc(timestamp) == times[index], "NATIVE_FEATURE_TIME_MISMATCH")
        expected = rows[index]
        record = {"timestamp": times[index], "contract_id": CONTRACT_ID}
        for name in ("open", "high", "low", "close", "volume", "factor"):
            expected_value = 1.0 if name == "factor" else float(expected[name])
            _numeric_equal(values[f"${name}"], expected_value, "NATIVE_FEATURE_VALUE_MISMATCH")
            record[name] = float(values[f"${name}"])
        lag = values["Ref($close,1)"]
        if index == 0:
            _require(pd.isna(lag), "NATIVE_LAG_BOUNDARY_MISMATCH")
            record["lag_close"] = None
        else:
            _numeric_equal(lag, float(rows[index - 1]["close"]), "NATIVE_LAG_VALUE_MISMATCH")
            record["lag_close"] = float(lag)
        observations.append(record)
    _write_json(root / "readback.json", {
        "schema_version": "icarus-qlib-native-readback-v1",
        "calendar": calendar, "instruments": instruments, "observations": observations,
    })

    loader = QlibDataLoader(
        config={
            "feature": (["$close-$open"], ["synthetic_delta"]),
            "label": (["$high-$low"], ["synthetic_range"]),
        },
        freq=FREQUENCY,
    )
    handler = DataHandlerLP(
        instruments=[CONTRACT_ID], start_time=naive[0], end_time=naive[-1],
        data_loader=loader, infer_processors=[], learn_processors=[], shared_processors=[],
    )
    dataset = DatasetH(handler=handler, segments={
        "train": (naive[0], naive[TRAIN_COUNT - 1]),
        "test": (naive[TRAIN_COUNT], naive[-1]),
    })
    observed_segments = {}
    for segment, expected_rows in (("train", rows[:TRAIN_COUNT]), ("test", rows[TRAIN_COUNT:])):
        data = dataset.prepare(segment, col_set=["feature", "label"], data_key=DataHandlerLP.DK_L)
        _require(len(data) == len(expected_rows), "NATIVE_SPLIT_LENGTH_MISMATCH")
        _require(list(data.index.names) == ["datetime", "instrument"], "NATIVE_DATASET_INDEX_MISMATCH")
        seen = []
        for ((timestamp, instrument), item), expected in zip(data.iterrows(), expected_rows):
            _require(instrument == CONTRACT_ID and utc(timestamp) == expected["timestamp"], "NATIVE_SPLIT_TIME_MISMATCH")
            delta = float(expected["close"]) - float(expected["open"])
            _numeric_equal(item[("feature", "synthetic_delta")], delta, "NATIVE_DATASET_FEATURE_MISMATCH")
            _numeric_equal(item[("label", "synthetic_range")], delta + 2, "NATIVE_DATASET_LABEL_MISMATCH")
            seen.append(utc(timestamp))
        observed_segments[segment] = seen
    _require(
        observed_segments["train"][-1] < observed_segments["test"][0]
        and not set(observed_segments["train"]) & set(observed_segments["test"]),
        "NATIVE_SPLITS_OVERLAP",
    )
    model = LinearModel(estimator="ols", alpha=0.0, fit_intercept=True, include_valid=False)
    model.fit(dataset)
    predictions = model.predict(dataset, segment="test")
    _require(len(predictions) == ROW_COUNT - TRAIN_COUNT, "NATIVE_PREDICTION_COUNT_MISMATCH")
    coefficients = [float(value) for value in model.coef_]
    _require(len(coefficients) == 1, "NATIVE_MODEL_COEFFICIENT_COUNT_MISMATCH")
    _numeric_equal(coefficients[0], 1.0, "NATIVE_MODEL_COEFFICIENT_MISMATCH")
    _numeric_equal(model.intercept_, 2.0, "NATIVE_MODEL_INTERCEPT_MISMATCH")
    with (root / "predictions.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=["timestamp", "contract_id", "feature", "label", "prediction"],
            lineterminator="\n",
        )
        writer.writeheader()
        for ((timestamp, instrument), predicted), expected in zip(predictions.items(), rows[TRAIN_COUNT:]):
            _require(instrument == CONTRACT_ID and utc(timestamp) == expected["timestamp"], "NATIVE_PREDICTION_TIME_MISMATCH")
            delta = float(expected["close"]) - float(expected["open"])
            _numeric_equal(predicted, delta + 2, "NATIVE_PREDICTION_VALUE_MISMATCH")
            writer.writerow({
                "timestamp": expected["timestamp"], "contract_id": CONTRACT_ID,
                "feature": delta, "label": delta + 2, "prediction": float(predicted),
            })
    _write_json(root / "model.json", {
        "schema_version": "icarus-qlib-native-model-v1",
        "model_class": "qlib.contrib.model.linear.LinearModel",
        "parameters": experiment_plan(rows)["model_parameters"],
        "coefficients": coefficients, "intercept": float(model.intercept_),
        "train_timestamps": observed_segments["train"], "test_timestamps": observed_segments["test"],
        "feature_expressions": ["$close-$open"], "label_expression": "$high-$low",
    })


def _artifact_manifest(root: Path) -> list[dict[str, object]]:
    entries = []
    for path in sorted(root.rglob("*")):
        _require(not path.is_symlink(), "OUTPUT_CONTAINS_SYMLINK")
        if path.is_dir():
            continue
        _require(path.is_file(), "OUTPUT_NOT_REGULAR_FILE")
        entries.append({
            "path": path.relative_to(root).as_posix(),
            "sha256": _hash(path), "size_bytes": path.stat().st_size,
        })
    return entries


def run_native(output: Path, qlib_source: Path, *, producer_revision: str | None = None) -> dict[str, object]:
    """Execute the complete fixed synthetic experiment and publish only on pass."""
    producer_root = Path(__file__).resolve().parents[1]
    qlib_source = Path(qlib_source).expanduser().absolute()
    output = _output_path(Path(output), producer_root, qlib_source)
    revision = _check_checkout(producer_root, producer_revision)
    source_files = _source_identity(producer_root, revision)
    _check_checkout(qlib_source, QLIB_REVISION)
    install = _check_qlib_install(qlib_source)
    work = Path(tempfile.mkdtemp(prefix=".icarus-native-qlib-", dir=output.parent))
    try:
        with tempfile.TemporaryDirectory(prefix=".icarus-qlib-runtime-", dir=output.parent) as runtime_name:
            runtime = Path(runtime_name)
            rows = synthetic_rows()
            _write_fixture(work, rows)
            plan_digest = _hash(work / "experiment_plan.json")
            export_qlib_staging(
                work / "raw" / "synthetic-bars.csv", work / "staged", instrument="NQ",
                contract_id=CONTRACT_ID, bar_seconds=300, source_id=FIXTURE_ID, price_basis="raw",
            )
            handoff = emit_quarantined_handoff(
                work / "staged", producer_repository=PRODUCER_REPOSITORY,
                producer_revision=revision, available_at="2026-01-05T16:30:00Z",
            )
            prepare_qlib_csv(
                work / "staged", work / "prepared", expected_producer_repository=PRODUCER_REPOSITORY,
                expected_producer_revision=revision,
            )
            _run_dump(qlib_source, work, runtime)
            structural = verify_qlib_binary(
                work / "prepared", work / "native", expected_contract_id=CONTRACT_ID,
                expected_producer_revision=revision, expected_producer_repository=PRODUCER_REPOSITORY,
                expected_handoff_id=handoff["handoff_id"],
            )
            _write_json(work / "structural_verification.json", structural)
            _native_readback_and_fit(work, runtime, rows)
            _require(_hash(work / "experiment_plan.json") == plan_digest, "EXPERIMENT_PLAN_CHANGED")
            # Source is checked again after execution, before granting a pass receipt.
            _check_checkout(producer_root, revision)
            _require(_source_identity(producer_root, revision) == source_files, "PRODUCER_SOURCE_CHANGED")
            _check_checkout(qlib_source, QLIB_REVISION)
            _require(_check_qlib_install(qlib_source) == install, "NATIVE_QLIB_SOURCE_CHANGED")
            dependencies = sorted(
                ({"name": dist.metadata["Name"], "version": dist.version} for dist in metadata.distributions()),
                key=lambda item: (str(item["name"]).lower(), item["version"]),
            )
            _write_json(work / "environment.json", {
                "schema_version": "icarus-qlib-native-environment-v1",
                "python_version": platform.python_version(), "platform": platform.platform(),
                "dependencies": dependencies, "dependencies_hash_locked": False,
                "qlib_revision": QLIB_REVISION, "qlib_version": QLIB_VERSION,
                "qlib_editable_source_verified": True,
            })
        receipt = {
            "schema_version": "icarus-qlib-native-execution-v1", "status": "PASS",
            "evidence_kind": "SYNTHETIC_INTEROPERABILITY", "data_kind": "synthetic",
            "producer_repository": PRODUCER_REPOSITORY, "producer_revision": revision,
            "qlib_repository": "microsoft/qlib", "qlib_revision": QLIB_REVISION,
            "qlib_version": QLIB_VERSION, "fixture_id": FIXTURE_ID, "synthetic_data": True,
            "contract_id": CONTRACT_ID, "frequency": FREQUENCY,
            "rows": ROW_COUNT, "train_rows": TRAIN_COUNT, "test_rows": ROW_COUNT - TRAIN_COUNT,
            "checks": {name: True for name in CHECK_NAMES},
            "model_trained": True, "model_approved": False, "forecasting_validated": False,
            "market_validated": False, "execution_authorized": False, "authority_granted": "NONE",
            "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "handoff_id": handoff["handoff_id"], "runner_sha256": _hash(Path(__file__)),
            "qlib_dump_sha256": install["qlib_dump_sha256"], "producer_tree_clean": True,
            "qlib_tree_clean": True, "qlib_import_verified": True, "source_files": source_files,
            "artifacts": _artifact_manifest(work),
        }
        _write_json(work / "native_receipt.json", receipt)
        _require(not output.exists() and not output.is_symlink(), "OUTPUT_APPEARED_DURING_RUN")
        work.rename(output)
        return receipt
    finally:
        if work.exists():
            shutil.rmtree(work)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="new directory outside both source checkouts")
    parser.add_argument("--qlib-source", required=True, type=Path, help="clean editable Qlib checkout at the pinned commit")
    parser.add_argument("--producer-revision", help="optional full SHA assertion, checked against actual Git HEAD")
    args = parser.parse_args(argv)
    try:
        receipt = run_native(args.output, args.qlib_source, producer_revision=args.producer_revision)
    except Exception as exc:
        # Every native failure propagates as a failing command and no published receipt.
        if isinstance(exc, NativeExecutionRejected) and exc.diagnostic:
            print(exc.diagnostic, file=sys.stderr)
        print(json.dumps({
            "schema_version": "icarus-qlib-native-failure-v1", "status": "FAIL",
            "error_type": type(exc).__name__, "reason": str(exc), "execution_authorized": False,
        }, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps({
        "status": "PASS", "evidence_kind": receipt["evidence_kind"],
        "producer_revision": receipt["producer_revision"], "qlib_revision": QLIB_REVISION,
        "native_receipt_sha256": _hash(args.output / "native_receipt.json"),
        "model_trained": True, "forecasting_validated": False, "execution_authorized": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
