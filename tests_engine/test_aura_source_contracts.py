from copy import deepcopy
import hashlib
import json

import pytest

from icarus_engine.ascendancy.aura_source_contracts import normalize_registration, validate_bound_provenance, canonical
from icarus_engine.ascendancy.aura_temporal import validate_observation_rows
from tests_engine.test_aura_source_adapter import export


def verify(result, *, provenance=None, registration=None, dataset=None):
    dataset = dataset or json.loads(result["dataset_json"])
    witness = validate_observation_rows(dataset["rows"], evaluation_as_of=dataset["evaluation_as_of"], embargo_seconds=300)
    return validate_bound_provenance(registration or result["enrollment_proposal"],
                                     result["provenance_json"] if provenance is None else provenance,
                                     dataset_id=dataset["dataset_id"], dataset=dataset, timing_witness=witness)


def test_independently_installed_v2_binds_exact_source_semantics(tmp_path):
    result, _, _ = export(tmp_path)
    witness = verify(result)
    assert witness["source_binding_verified"] is True
    assert witness["source_authenticity_verified"] is False
    assert witness["statistical_independence_verified"] is False
    assert witness["dataset_sha256"] == result["dataset_sha256"]
    assert witness["provenance_sha256"] == result["provenance_sha256"]


@pytest.mark.parametrize("mutation", ["dataset", "rows", "source", "transform", "clocks", "grid", "lineage", "authority", "producer"])
def test_tampered_semantics_fail_even_with_updated_sidecar_byte_hash(tmp_path, mutation):
    result, _, _ = export(tmp_path)
    registration = deepcopy(result["enrollment_proposal"])
    provenance = json.loads(result["provenance_json"])
    if mutation == "dataset": provenance["dataset"]["sha256"] = "0" * 64
    if mutation == "rows": provenance["dataset"]["rows_sha256"] = "0" * 64
    if mutation == "source": provenance["source_inventory"]["repository"] = "reppiks490/Icarus-engine"
    if mutation == "transform": provenance["transform"]["horizon_seconds"] = 30
    if mutation == "clocks": provenance["clock_contract"]["receiver"] = "present_process_ingestion_v1"
    if mutation == "grid": provenance["plan"]["groups"][0]["decision_at"] += 1
    if mutation == "lineage": provenance["lineage"][0]["clocks"][2] += 1
    if mutation == "authority": provenance["scope"]["execution_authorized"] = True
    if mutation == "producer": provenance["producer"]["source_revision"]["sha256"] = "0" * 64
    raw = canonical(provenance)
    registration["provenance"]["sha256"] = hashlib.sha256(raw.encode()).hexdigest()
    with pytest.raises(ValueError):
        verify(result, provenance=raw, registration=registration)


def test_v1_shape_is_unchanged_and_v2_never_falls_back(tmp_path):
    old = {"relative_path": "old.json", "sha256": "a" * 64, "partition": "development",
           "data_kind": "historical_observations", "evaluation_as_of": 1}
    assert normalize_registration(old) == old
    assert validate_bound_provenance(old, None, dataset_id="legacy", dataset={}, timing_witness={}) is None
    for changes in ({"schema_version": "unknown"}, {"approved": True}, {"provenance": None}):
        with pytest.raises(ValueError): normalize_registration({**old, **changes})
    result, _, _ = export(tmp_path)
    reg = result["enrollment_proposal"]
    with pytest.raises(ValueError, match="historical"):
        normalize_registration({**reg, "data_kind": "historical_observations"})
    with pytest.raises(ValueError, match="requires consumed"):
        validate_bound_provenance(reg, None, dataset_id="x", dataset={}, timing_witness={})


def test_independent_binding_cannot_be_replaced_by_adapter_flags(tmp_path):
    result, _, _ = export(tmp_path)
    reg = deepcopy(result["enrollment_proposal"])
    reg["admission"]["source_set_sha256"] = "a" * 64
    with pytest.raises(ValueError, match="operator admission"):
        verify(result, registration=reg)


@pytest.mark.parametrize("field", ["label", "feature"])
def test_rebound_dataset_cannot_claim_a_transform_it_did_not_apply(tmp_path, field):
    result, _, _ = export(tmp_path)
    dataset = json.loads(result["dataset_json"])
    if field == "label": dataset["rows"][0]["label"] = 99.0
    else: dataset["rows"][0]["features"]["realized_vol_20d_pct"] = 99
    registration = deepcopy(result["enrollment_proposal"])
    registration["sha256"] = hashlib.sha256(canonical(dataset).encode()).hexdigest()
    provenance = json.loads(result["provenance_json"])
    provenance["dataset"]["sha256"] = registration["sha256"]
    witness = validate_observation_rows(dataset["rows"], evaluation_as_of=dataset["evaluation_as_of"], embargo_seconds=300)
    provenance["dataset"]["rows_sha256"] = witness["rows_sha256"]
    raw = canonical(provenance)
    registration["provenance"]["sha256"] = hashlib.sha256(raw.encode()).hexdigest()
    with pytest.raises(ValueError, match="transform"):
        verify(result, dataset=dataset, registration=registration, provenance=raw)


@pytest.mark.parametrize("parser_module", ["aura_source_contracts", "aura_worker"])
def test_excessively_nested_json_is_a_typed_admission_error(parser_module):
    from importlib import import_module
    parser = import_module("icarus_engine.ascendancy." + parser_module).strict_json
    raw = "[" * 12_000 + "0" + "]" * 12_000
    assert len(raw.encode()) == 24_001 < 65_536
    with pytest.raises(ValueError, match="JSON nesting exceeds parser limit"):
        parser(raw)
