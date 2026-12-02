# Continuous control-state index contract: fail closed, no coercion, pointer layer only.
import json
from copy import deepcopy
from pathlib import Path

import pytest

from icarus_control.cli import main
from icarus_control.state_index import validate_state_index

VALID = {
    "schema_version": "icarus-state-index-v1",
    "pipeline_policy_version": "icarus-control-v1",
    "policy_epoch": None,
    "repository_revision": "3db4db34a46c8e89b750326742b2a5fdb1422690",
    "config_digest": None,
    "active_cycle": None,
    "latest_handoff": "docs/icarus/handoffs/convergence/2026-12-01_CROSS_LOOP_CONVERGENCE.md",
    "evidence_manifest": "docs/icarus/research/COLLECTION_ARTIFACT_INTEGRITY_2026-12-01.json",
    "claims_manifest": "docs/icarus/research/S3_EMPIRICAL_EDGE_REGISTRY.md",
    "research_manifest": "docs/icarus/research/ATTEMPT_LEDGER.md",
    "verification_manifest": "docs/icarus/GOAL_COMPLETION_STATUS_2026-12-01.md",
    "updated_at": "2026-12-01T01:31:10Z",
}


def test_validator_matches_the_published_schema():
    """The validator is hand-written; without this test the schema could drift silently."""
    from icarus_control.state_index import (
        ALLOWED_KEYS, NULLABLE_STRING_KEYS, PIPELINE_POLICY_VERSION,
        REQUIRED_KEYS, STATE_INDEX_SCHEMA_VERSION,
    )

    schema = json.loads(Path("coordination/schemas/state-index.schema.json").read_text(encoding="utf-8"))
    assert set(schema["required"]) == set(REQUIRED_KEYS)
    assert set(schema["properties"]) == set(ALLOWED_KEYS)
    assert schema["properties"]["schema_version"]["const"] == STATE_INDEX_SCHEMA_VERSION
    assert schema["properties"]["pipeline_policy_version"]["const"] == PIPELINE_POLICY_VERSION
    assert schema["properties"]["repository_revision"]["type"] == "string"
    for key in NULLABLE_STRING_KEYS:
        declared = schema["properties"][key]["type"]
        assert "null" in (declared if isinstance(declared, list) else [declared])
    epoch = schema["properties"]["policy_epoch"]["type"]
    assert set(epoch if isinstance(epoch, list) else [epoch]) == {"string", "integer", "null"}


def test_repository_state_index_is_valid():
    document = json.loads(Path("state.json").read_text(encoding="utf-8"))
    assert validate_state_index(document) == {"status": "VALID", "errors": []}


def test_valid_index_accepts_optional_fields_absent():
    document = {key: deepcopy(VALID[key]) for key in (
        "schema_version", "pipeline_policy_version", "repository_revision",
        "active_cycle", "latest_handoff", "evidence_manifest", "claims_manifest",
    )}
    assert validate_state_index(document)["status"] == "VALID"


@pytest.mark.parametrize("mutation", [
    "not_object", "unknown_key", "missing_key", "schema_version", "policy_version",
    "blank_revision", "bool_epoch", "blank_epoch", "blank_pointer", "naive_updated_at",
    "bad_updated_at", "non_string_pointer",
])
def test_invalid_index_fails_closed(mutation):
    document = deepcopy(VALID)
    if mutation == "not_object":
        document = []
    elif mutation == "unknown_key":
        document["research_notes"] = "anything"
    elif mutation == "missing_key":
        del document["claims_manifest"]
    elif mutation == "schema_version":
        document["schema_version"] = "icarus-state-index-v2"
    elif mutation == "policy_version":
        document["pipeline_policy_version"] = "icarus-control-v2"
    elif mutation == "blank_revision":
        document["repository_revision"] = "   "
    elif mutation == "bool_epoch":
        document["policy_epoch"] = True
    elif mutation == "blank_epoch":
        document["policy_epoch"] = ""
    elif mutation == "blank_pointer":
        document["latest_handoff"] = "  "
    elif mutation == "naive_updated_at":
        document["updated_at"] = "2026-12-01T01:31:10"
    elif mutation == "bad_updated_at":
        document["updated_at"] = "yesterday"
    elif mutation == "non_string_pointer":
        document["evidence_manifest"] = 7
    result = validate_state_index(document)
    assert result["status"] == "INVALID" and result["errors"]


def test_cli_exit_codes_follow_validation(tmp_path, capsys):
    good = tmp_path / "state.json"
    good.write_text(json.dumps(VALID), encoding="utf-8")
    assert main(["state-index", str(good)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "VALID"

    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    assert main(["state-index", str(bad)]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "INVALID"
