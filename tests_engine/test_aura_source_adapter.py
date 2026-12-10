from copy import deepcopy
import gzip
import hashlib
import json
from pathlib import Path

import pytest

from icarus_engine.ascendancy import aura_source_adapter as source
from icarus_engine.ascendancy.aura_source_contracts import ceil_utc, utc_fraction


def materialize(tmp_path, **options):
    bundle = source.fixture_source_bundle(**options)
    roots = []
    for kind in ("snapshots", "cache"):
        root = tmp_path / kind
        root.mkdir(parents=True)
        for name, raw in bundle[kind].items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        roots.append(root)
    return bundle, roots


def export(tmp_path, **options):
    bundle, roots = materialize(tmp_path, **options)
    result = source.build_fixture_export(bundle["plan"], snapshots_root=roots[0], cache_root=roots[1],
                                         fixture_admission=bundle["fixture_admission"])
    assert result["state"] == "exported", result
    return result, bundle, roots


@pytest.mark.parametrize("convention", ["interval_start", "interval_end"])
@pytest.mark.parametrize("variant", ["positive", "null", "degenerate"])
def test_source_export_is_deterministic_and_matches_independent_numeric_oracle(tmp_path, convention, variant):
    result, bundle, roots = export(tmp_path, variant=variant, interval_convention=convention)
    again = source.build_fixture_export(bundle["plan"], snapshots_root=roots[0], cache_root=roots[1],
                                        fixture_admission=bundle["fixture_admission"])
    assert result == again
    dataset = json.loads(result["dataset_json"])
    assert len(dataset["rows"]) == 24
    expected = ([1, 2, 3, 4, 5, 6] if variant == "positive" else
                [6, 5, 4, 3, 2, 1] if variant == "null" else [2] * 6)
    for row in dataset["rows"]:
        symbol_index = bundle["plan"]["symbols"].index(row["instrument"])
        # Source endpoint is independently declared as (64 + n) / 64.
        assert row["label"] == expected[symbol_index] / 64
        assert row["features"] == {"realized_vol_20d_pct": symbol_index + 1}
        assert row["label_end_at"] - row["decision_at"] == 3600
    assert hashlib.sha256(result["dataset_json"].encode()).hexdigest() == result["dataset_sha256"]
    assert hashlib.sha256(result["provenance_json"].encode()).hexdigest() == result["provenance_sha256"]
    provenance = json.loads(result["provenance_json"])
    assert provenance["plan_original_file_sha256"] is None
    assert provenance["producer"]["source_revision"]["kind"] == "content-addressed-module-set"
    assert provenance["receipts"]["features"][0]["completed_at"].endswith(".0000001Z")
    assert provenance["scope"]["execution_authorized"] is False


@pytest.mark.parametrize("groups", [4, 8, 16])
def test_frozen_protocol_supports_bounded_ordered_groups(tmp_path, groups):
    result, _, _ = export(tmp_path, group_count=groups)
    dataset = json.loads(result["dataset_json"])
    assert len(dataset["rows"]) == groups * 6
    assert len(result["provenance_json"].encode()) <= 65_536


@pytest.mark.parametrize("mutation", ["plan", "admission", "missing-feature", "missing-cache", "changed-cache"])
def test_bad_inputs_refuse_before_any_label_construction(tmp_path, monkeypatch, mutation):
    bundle, roots = materialize(tmp_path)
    if mutation == "plan":
        bundle["plan"]["interval_convention"] = "unverified"
    elif mutation == "admission":
        bundle["fixture_admission"]["source_set_sha256"] = "0" * 64
    elif mutation == "missing-feature":
        (roots[0] / next(iter(bundle["snapshots"]))).unlink()
    elif mutation == "missing-cache":
        (roots[1] / next(iter(bundle["cache"]))).unlink()
    else:
        (roots[1] / next(iter(bundle["cache"]))).write_bytes(b"changed")
    monkeypatch.setattr(source, "_construct_labels", lambda *a: pytest.fail("refused source reached labels"))
    result = source.build_fixture_export(bundle["plan"], snapshots_root=roots[0], cache_root=roots[1],
                                         fixture_admission=bundle["fixture_admission"])
    assert result["state"] == "refused"
    assert result["labels_exported"] is False
    assert "dataset_json" not in result


def test_actual_december_and_historical_relabel_never_construct_labels(tmp_path, monkeypatch):
    bundle, roots = materialize(tmp_path)
    plan = deepcopy(bundle["plan"])
    plan["case_id"] = "aura-iex-cache-20261209"
    plan["data_kind"] = "synthetic_fixture"
    monkeypatch.setattr(source, "_construct_labels", lambda *a: pytest.fail("historical labels forbidden"))
    result = source.build_fixture_export(plan, snapshots_root=roots[0], cache_root=roots[1],
                                         fixture_admission=bundle["fixture_admission"])
    assert result["scientific_admission_blockers"] == source.DECEMBER_BLOCKERS
    assert result["scientific_evaluation_performed"] is False
    assert "dataset_json" not in result


def test_fractional_upper_bound_does_not_truncate_submicroseconds():
    assert ceil_utc("2025-01-06T12:00:00.0000001Z") == int(utc_fraction("2025-01-06T12:00:00Z")) + 1
    with pytest.raises(ValueError):
        utc_fraction("2025-01-06T12:00:00+01:00")


def _cache_case():
    bundle = source.fixture_source_bundle()
    group = bundle["plan"]["groups"][0]
    manifest = json.loads(bundle["snapshots"][group["outcome_manifest"] + ".json"])
    expected = manifest["providers"]["tiingo"]["datasets"]["iex_5m"]["symbols"]["QQQ"]
    raw = bundle["cache"]["g01/tiingo/iex/QQQ.json.gz"]
    required = [group["decision_at"] + step * 300 for step in range(13)]
    return json.loads(gzip.decompress(raw)), expected, required


@pytest.mark.parametrize("mutation,code", [
    ("missing", "GRID_INCOMPLETE"), ("duplicate", "DUPLICATE_CACHE_TIMESTAMP"),
    ("unordered", "UNORDERED_CACHE_TIMESTAMPS"), ("bool", "INVALID_NUMERIC_FIELD"),
    ("infinite", "INVALID_NUMERIC_FIELD"), ("zero", "NONPOSITIVE_PRICE"),
    ("geometry", "INVALID_OHLC_GEOMETRY"), ("volume", "NEGATIVE_VOLUME"),
    ("extra", "UNEXPECTED_CACHE_ROW_SCHEMA"), ("fractional", "INVALID_FIVE_MINUTE_TIMESTAMP"),
])
def test_real_gzip_parser_refuses_invalid_grid_prices_and_numeric_types(mutation, code):
    rows, expected, required = _cache_case()
    if mutation == "missing": rows.pop(5)
    if mutation == "duplicate": rows[5]["date"] = rows[4]["date"]
    if mutation == "unordered": rows[4], rows[5] = rows[5], rows[4]
    if mutation == "bool": rows[5]["open"] = True
    if mutation == "infinite": rows[5]["open"] = 1e999
    if mutation == "zero": rows[5]["open"] = 0
    if mutation == "geometry": rows[5]["high"] = rows[5]["low"]
    if mutation == "volume": rows[5]["volume"] = -1
    if mutation == "extra": rows[5]["ignored"] = 1
    if mutation == "fractional": rows[5]["date"] = rows[5]["date"].replace("Z", ".0000001Z")
    # Use an overflowing valid JSON number, exercising finite checking after JSON parsing.
    expanded = json.dumps(rows).replace("Infinity", "1e999").encode()
    raw = gzip.compress(expanded, mtime=0)
    expected["cache"] = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    expected["bars"] = len(rows)
    with pytest.raises(ValueError, match=code):
        source._parse_cache(raw, expected, required)


def test_duplicate_json_keys_and_gzip_expansion_are_bounded():
    _, expected, required = _cache_case()
    raw = gzip.compress(b'[{"date":"x","date":"y"}]', mtime=0)
    expected["cache"] = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    with pytest.raises(ValueError, match="DUPLICATE_SOURCE_JSON"):
        source._parse_cache(raw, expected, required)
    raw = gzip.compress(b" " * (source.MAX_EXPANDED_BYTES + 1), mtime=0)
    expected["cache"] = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    with pytest.raises(ValueError, match="EXPANDED_INPUT_TOO_LARGE"):
        source._parse_cache(raw, expected, required)


def test_manifest_blob_and_fractional_chronology_cannot_be_forged():
    bundle = source.fixture_source_bundle()
    identity = bundle["source_inventory"]["manifests"]["f01"]
    raw = bundle["snapshots"]["f01.json"]
    generated_at = source.fixture_receipts(bundle["plan"])["features"][0]["generated_at"]
    with pytest.raises(ValueError, match="BLOB_MISMATCH"):
        source._parse_manifest(raw, {**identity, "git_blob_sha1": "0" * 40}, generated_at=generated_at)
    with pytest.raises(ValueError, match="CLOCK_MISMATCH"):
        source._parse_manifest(raw, identity, generated_at=generated_at.replace("0000004", "0000005"))


@pytest.mark.parametrize("field,value", [("embargo_seconds", 0), ("evaluation_as_of", 1),
                                         ("interval_convention", "unverified"), ("approved", True)])
def test_frozen_plan_semantics_are_not_caller_overrides(tmp_path, monkeypatch, field, value):
    bundle, roots = materialize(tmp_path)
    bundle["plan"][field] = value
    monkeypatch.setattr(source, "_construct_labels", lambda *a: pytest.fail("changed source clock contract reached labels"))
    result = source.build_fixture_export(bundle["plan"], snapshots_root=roots[0], cache_root=roots[1],
                                         fixture_admission=bundle["fixture_admission"])
    assert result["state"] == "refused"
    assert result["labels_exported"] is False


def test_boundary_bars_are_selected_by_contract_not_price_behavior(tmp_path):
    for convention in ("interval_start", "interval_end"):
        result, bundle, _ = export(tmp_path / convention, interval_convention=convention)
        bars = json.loads(gzip.decompress(bundle["cache"]["g01/tiingo/iex/QQQ.json.gz"]))
        unused = bars[-1] if convention == "interval_start" else bars[0]
        assert unused["open"] == 256 and unused["close"] == 512
        assert all(row["label"] == 1 / 64 for row in json.loads(result["dataset_json"])["rows"] if row["instrument"] == "QQQ")


@pytest.mark.parametrize("variant", ["positive", "null", "degenerate"])
def test_checked_original_fixtures_export_against_independent_oracle(variant):
    root = Path(__file__).parent / "fixtures" / "aura" / "source_adapter"
    folder = root / variant
    plan = json.loads((folder / "plan.json").read_text())
    admission = json.loads((folder / "fixture_admission.json").read_text())
    result = source.build_fixture_export(plan, snapshots_root=folder / "snapshots", cache_root=folder / "cache",
                                         fixture_admission=admission)
    assert result["state"] == "exported", result
    oracle = json.loads((root / "expected.json").read_text())
    rows = json.loads(result["dataset_json"])["rows"]
    assert len(rows) == oracle["standard_row_count"]
    for row in rows:
        assert row["label"] == oracle[variant][row["instrument"]]


@pytest.mark.parametrize("mutation,code", [("feature-after-decision", "FEATURE_RECEIPT_AFTER_DECISION"),
                                         ("fractional-feature-crossing", "FEATURE_RECEIPT_AFTER_DECISION"),
                                         ("outcome-after-cutoff", "OUTCOME_RECEIPT_AFTER_CUTOFF"),
                                         ("overlapping-groups", "OVERLAPPING_DECISION_GROUPS")])
def test_receipt_admission_refuses_chronology_before_labels(monkeypatch, mutation, code):
    plan = source.fixture_source_bundle()["plan"]
    receipts = source.fixture_receipts(plan)
    if mutation == "overlapping-groups":
        plan["groups"][1]["decision_at"] = plan["groups"][0]["decision_at"] + 3500
        receipts = source.fixture_receipts(plan)
    elif mutation == "outcome-after-cutoff":
        receipts["outcomes"][-1]["pushed_at"] = source._utc(plan["evaluation_as_of"] + 1)
    else:
        decision = plan["groups"][0]["decision_at"]
        receipts["features"][0]["pushed_at"] = source._utc(decision + 1) if mutation == "feature-after-decision" else source._utc(decision, "0000001")
    monkeypatch.setattr(source, "fixture_receipts", lambda p: receipts)
    monkeypatch.setattr(source, "_construct_labels", lambda *a: pytest.fail("invalid chronology reached labels"))
    with pytest.raises(ValueError, match=code):
        source._validate_fixture_receipts(plan)
