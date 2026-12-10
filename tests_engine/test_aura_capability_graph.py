"""Evidence-bound capability states and deterministic dependency gaps."""
from copy import deepcopy
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import subprocess

import pytest

from icarus_engine.ascendancy.aura_worker import canonical, digest


def graph_module():
    assert importlib.util.find_spec("icarus_engine.ascendancy.aura_capability_graph") is not None, "capability graph is not implemented"
    return importlib.import_module("icarus_engine.ascendancy.aura_capability_graph")


def sealed(graph):
    graph = deepcopy(graph)
    graph["graph_sha256"] = digest({key: value for key, value in graph.items() if key != "graph_sha256"})
    return graph


def node(graph, node_id):
    return next(row for row in graph["nodes"] if row["id"] == node_id)


def native_inventory(revision):
    root = Path(__file__).resolve().parents[1]
    result = []
    for path in sorted((root / "icarus_engine").rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        raw = path.read_bytes()
        result.append({"repository": "reppiks490/Icarus", "revision": revision,
                       "path": path.relative_to(root).as_posix(),
                       "git_blob_sha": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest(),
                       "sha256": hashlib.sha256(raw).hexdigest()})
    return result


@pytest.fixture
def actual_replay(tmp_path, request, monkeypatch):
    from tests_engine.test_aura_replay_worker import replay_payload
    from icarus_engine.ascendancy.aura_stage_worker import AuraStageWorker
    from icarus_engine.ascendancy.aura_worker_adapter import AuraScientificWorker
    from icarus_engine.ascendancy.evaluator import EvaluatorCascade
    from icarus_engine.ascendancy.foundry import normalize_candidate
    from icarus_engine.ascendancy.native_validation import NativeContractValidator
    root = Path(__file__).resolve().parents[1]
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True,
                              capture_output=True, text=True).stdout.strip()
    mode = getattr(request, "param", "positive")
    payload = replay_payload(declining=mode == "declining")
    body = deepcopy(payload["candidate"])
    body["source_commit"] = revision
    candidate = normalize_candidate(body)
    data = tmp_path / "data"
    data.mkdir()
    registry = {}
    for role, entry in payload["manifest"]["registrations"].items():
        registry[entry["dataset_id"]] = entry["registration"]
        (data / entry["registration"]["relative_path"]).write_text(payload["artifact_json"][role], encoding="utf-8")
    evaluator = EvaluatorCascade(tmp_path)
    evaluator.register_candidate(candidate)
    NativeContractValidator(tmp_path, evaluator=evaluator, checkout_root=root).run_once()
    assert evaluator.candidate(candidate["candidate_id"])["next_stage"] == "SMOKE_NULLS"
    smoke = AuraScientificWorker(tmp_path, evaluator=evaluator, data_root=data, dataset_allowlist=registry)
    assert smoke.run_candidate(candidate["candidate_id"])["run"]["outcome"] == "PASS"
    worker = AuraStageWorker(tmp_path, evaluator=evaluator, data_root=data, dataset_allowlist=registry)
    if mode == "pending":
        record = evaluator.record
        def lose_acknowledgement(receipt):
            record(receipt)
            raise OSError("acknowledgement unavailable")
        monkeypatch.setattr(evaluator, "record", lose_acknowledgement)
        with pytest.raises(OSError, match="acknowledgement unavailable"):
            worker.run_candidate(candidate["candidate_id"], stage="LOW_FIDELITY_REPLAY")
    elif mode == "interrupted":
        def interrupted(*args, **kwargs):
            raise KeyboardInterrupt("child evidence unavailable")
        monkeypatch.setattr(worker, "_execute", interrupted)
        with pytest.raises(KeyboardInterrupt, match="child evidence unavailable"):
            worker.run_candidate(candidate["candidate_id"], stage="LOW_FIDELITY_REPLAY")
        assert worker.run_candidate(candidate["candidate_id"], stage="LOW_FIDELITY_REPLAY")["run"]["submission_state"] == "INTERRUPTED"
    else:
        expected = "FAIL" if mode == "declining" else "PASS"
        assert worker.run_candidate(candidate["candidate_id"], stage="LOW_FIDELITY_REPLAY")["run"]["outcome"] == expected
    return revision, worker.retained_run(candidate["candidate_id"], stage="LOW_FIDELITY_REPLAY")


def test_pinned_federation_inspection_does_not_claim_execution_or_qualification():
    module = graph_module()
    graph = module.build_federation_graph()
    assert len(graph["sources"]) == 11
    assert {row["repository"] for row in graph["sources"]} == {
        "reppiks490/aion-parallax-research", "reppiks490/daedalus-research-os", "reppiks490/icarus-causal-router",
        "reppiks490/icarus-oracle-blackbox", "reppiks490/icarus-context-ledger", "reppiks490/umbra-sovereign-worlds"}
    assert not {"executed", "integrated", "qualified"} & {row["status"] for row in graph["nodes"]}
    assert node(graph, "federation.rios_charter")["status"] == "unknown"
    assert node(graph, "aion.observation_contract")["status"] == "implemented"
    assert graph["execution_authorized"] is graph["production_decision_authorized"] is False
    assert graph["external_authenticity_verified"] is False
    assert module.validate_graph(graph) == graph


def test_native_source_inventory_is_deterministic_and_never_runs_code(tmp_path):
    module = graph_module()
    source = {"repository": "reppiks490/Icarus", "revision": "a" * 40,
              "path": "icarus_engine/ascendancy/aura_trial_ledger.py", "git_blob_sha": "b" * 40, "sha256": "c" * 64}
    before = set(tmp_path.rglob("*"))
    first = module.build_federation_graph(native_sources=[source])
    second = module.build_federation_graph(native_sources=[deepcopy(source)])
    assert first == second
    assert node(first, "native.trial_ledger")["status"] == "implemented"
    assert node(first, "native.replay")["status"] == "unknown"
    assert set(tmp_path.rglob("*")) == before


def test_duplicate_or_conflicting_source_identity_is_rejected():
    module = graph_module()
    source = {"repository": "reppiks490/Icarus", "revision": "a" * 40,
              "path": "icarus_engine/ascendancy/aura_trial_ledger.py", "git_blob_sha": "b" * 40, "sha256": "c" * 64}
    for second in (dict(source), {**source, "sha256": "d" * 64}, {**source, "revision": "e" * 40}):
        with pytest.raises(ValueError, match="source|duplicate|revision"):
            module.build_federation_graph(native_sources=[source, second])


@pytest.mark.parametrize("change,match", [
    (lambda g: g["edges"].append({"source": "missing.node", "target": "native.replay", "relation": "requires", "contract": "missing"}), "dangling"),
    (lambda g: g["edges"].append({"source": "aion.federation_exports", "target": "aion.observation_contract", "relation": "requires", "contract": "cyclic"}), "cycle"),
    (lambda g: node(g, "native.replay")["evidence_ids"].append("f" * 64), "evidence"),
    (lambda g: node(g, "aion.observation_contract").update(status="executed"), "execution|executed"),
    (lambda g: node(g, "aion.observation_contract").update(status="integrated"), "integration|integrated"),
    (lambda g: node(g, "aion.observation_contract").update(status="qualified"), "qualification|qualified"),
    (lambda g: g.update(execution_authorized=True), "authority"),
    (lambda g: node(g, "native.replay").update(execution_authorized=True), "fields|authority"),
])
def test_rehashed_invalid_graph_cannot_promote_or_hide_contract_failures(change, match):
    module = graph_module()
    graph = module.build_federation_graph()
    change(graph)
    with pytest.raises(ValueError, match=match):
        module.validate_graph(sealed(graph))


def test_evidence_source_binding_cannot_be_swapped_after_rehash():
    module = graph_module()
    graph = module.build_federation_graph()
    item = graph["evidence"][0]
    original_id = item["id"]
    item["source_ids"] = [graph["sources"][-1]["id"]]
    item["id"] = digest({key: value for key, value in item.items() if key != "id"})
    for capability in graph["nodes"]:
        capability["evidence_ids"] = [item["id"] if value == original_id else value for value in capability["evidence_ids"]]
    with pytest.raises(ValueError, match="source|artifact"):
        module.validate_graph(sealed(graph))


def test_known_native_capability_cannot_relabel_partial_or_unrelated_source():
    module = graph_module()
    source = {"repository": "reppiks490/Icarus", "revision": "a" * 40,
              "path": "icarus_engine/ascendancy/aura_replay_worker.py", "git_blob_sha": "b" * 40, "sha256": "c" * 64}
    graph = module.build_federation_graph(native_sources=[source])
    assert node(graph, "native.replay")["status"] == "unknown"
    node(graph, "native.replay")["status"] = "implemented"
    with pytest.raises(ValueError, match="complete|catalog|implementation"):
        module.validate_graph(sealed(graph))
    graph = module.build_federation_graph()
    unrelated = node(graph, "aion.observation_contract")
    node(graph, "native.replay").update(source_ids=unrelated["source_ids"], evidence_ids=unrelated["evidence_ids"], status="implemented")
    with pytest.raises(ValueError, match="catalog|source|implementation"):
        module.validate_graph(sealed(graph))


def test_rehashed_source_catalog_cannot_replace_an_inspected_revision():
    module = graph_module()
    graph = module.build_federation_graph()
    source = graph["sources"][0]
    old = source["id"]
    source["revision"] = "0" * 40
    source["id"] = digest({key: value for key, value in source.items() if key != "id"})
    for item in graph["evidence"]:
        if old in item["source_ids"]:
            previous = item["id"]
            item["source_ids"] = [source["id"]]
            item["id"] = digest({key: value for key, value in item.items() if key != "id"})
            for capability in graph["nodes"]:
                capability["evidence_ids"] = [item["id"] if eid == previous else eid for eid in capability["evidence_ids"]]
    for capability in graph["nodes"]:
        capability["source_ids"] = [source["id"] if sid == old else sid for sid in capability["source_ids"]]
    with pytest.raises(ValueError, match="catalog|revision"):
        module.validate_graph(sealed(graph))


def test_gap_analysis_prioritizes_blocked_dependencies_and_missing_consumers():
    module = graph_module()
    graph = module.build_federation_graph()
    analysis = module.analyze_gaps(graph)
    assert analysis == module.analyze_gaps(deepcopy(graph))
    assert analysis["graph_sha256"] == graph["graph_sha256"]
    assert analysis["gaps"] == sorted(analysis["gaps"], key=lambda row: (row["priority"], row["node_id"], row["code"], row["related_node_ids"]))
    assert any(row["code"] == "BLOCKED_PREREQUISITE" and row["priority"] == 0 for row in analysis["gaps"])
    assert any(row["code"] == "MISSING_INTEGRATED_CONSUMER" for row in analysis["gaps"])
    assert analysis["production_decision_authorized"] is False


def test_actual_retained_native_submission_promotes_only_the_executed_capability(actual_replay, monkeypatch):
    module = graph_module()
    revision, retained = actual_replay
    from icarus_engine.ascendancy import aura_replay_worker
    def forbidden(*args, **kwargs):
        raise AssertionError("graph evidence attachment must not replay native science")
    monkeypatch.setattr(aura_replay_worker, "run_backtest", forbidden)
    graph = module.build_federation_graph(native_sources=native_inventory(revision))
    before = deepcopy(graph)
    result = module.attach_native_stage_evidence(graph, [retained])
    assert graph == before
    assert node(result, "native.replay")["status"] == "integrated"
    assert node(result, "native.ablation")["status"] == "implemented"
    assert all(row["status"] != "qualified" for row in result["nodes"])
    evidence = [row for row in result["evidence"] if row["kind"] == "native_stage_attempt"]
    assert len(evidence) == 1
    assert evidence[0]["details"]["outcome"] == "PASS"
    assert evidence[0]["details"]["data_kind"] == "synthetic_fixture"
    assert evidence[0]["details"]["receipt_id"] == retained["run"]["receipt_id"]
    assert module.attach_native_stage_evidence(result, [retained]) == result
    assert module.validate_graph(result) == result
    gaps = module.analyze_gaps(result)["gaps"]
    assert not any(row["node_id"] == "native.replay" and row["code"] == "MISSING_INTEGRATED_CONSUMER" for row in gaps)
    assert any(row["node_id"] == "native.fitting" and row["code"] == "MISSING_INTEGRATED_CONSUMER" for row in gaps)


def test_empty_attachment_is_read_only_without_an_execution_inventory():
    module = graph_module()
    graph = module.build_federation_graph()
    assert module.attach_native_stage_evidence(graph, []) == graph


def test_rehashed_graph_refuses_conflicting_retained_states_of_one_actual_run(tmp_path, monkeypatch):
    from tests_engine.test_aura_stage_worker import setup_replay
    module = graph_module()
    root = Path(__file__).resolve().parents[1]
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True,
                              capture_output=True, text=True).stdout.strip()
    worker, evaluator, candidate, _, _ = setup_replay(tmp_path, (root, revision))
    candidate_id = candidate["candidate_id"]
    record = evaluator.record
    def lose_acknowledgement(receipt):
        record(receipt)
        raise OSError("acknowledgement unavailable after real receipt commit")
    monkeypatch.setattr(evaluator, "record", lose_acknowledgement)
    with pytest.raises(OSError, match="acknowledgement unavailable"):
        worker.run_candidate(candidate_id, stage="LOW_FIDELITY_REPLAY")
    pending = worker.retained_run(candidate_id, stage="LOW_FIDELITY_REPLAY")
    assert pending["run"]["submission_state"] == "PENDING"
    monkeypatch.setattr(evaluator, "record", record)
    def forbidden(*args, **kwargs):
        raise AssertionError("acknowledgement retry must not reexecute native science")
    monkeypatch.setattr(worker, "_execute", forbidden)
    worker.run_candidate(candidate_id, stage="LOW_FIDELITY_REPLAY")
    submitted = worker.retained_run(candidate_id, stage="LOW_FIDELITY_REPLAY")
    assert submitted["run"]["submission_state"] == "SUBMITTED"
    assert submitted["manifest"]["run_id"] == pending["manifest"]["run_id"]
    assert evaluator.candidate(candidate_id)["receipt_count"] == 3

    source_graph = module.build_federation_graph(native_sources=native_inventory(revision))
    pending_graph = module.attach_native_stage_evidence(source_graph, [pending])
    submitted_graph = module.attach_native_stage_evidence(source_graph, [submitted])
    for graph, retained, status in ((pending_graph, pending, "executed"),
                                    (submitted_graph, submitted, "integrated")):
        assert node(graph, "native.replay")["status"] == status
        assert module.validate_graph(graph) == graph
        assert module.attach_native_stage_evidence(graph, [retained]) == graph
    with pytest.raises(ValueError, match="same native run"):
        module.attach_native_stage_evidence(pending_graph, [submitted])

    pending_evidence = next(row for row in pending_graph["evidence"] if row["kind"] == "native_stage_attempt")
    combined = deepcopy(submitted_graph)
    combined["evidence"] = sorted(combined["evidence"] + [pending_evidence], key=lambda row: row["id"])
    for capability_id in pending_evidence["details"]["capability_ids"]:
        capability = node(combined, capability_id)
        capability["evidence_ids"] = sorted(capability["evidence_ids"] + [pending_evidence["id"]])
    with pytest.raises(ValueError, match="same native run"):
        module.validate_graph(sealed(combined))


@pytest.mark.parametrize("actual_replay,status,outcome,submission", [
    ("declining", "integrated", "FAIL", "SUBMITTED"),
    ("pending", "executed", "PASS", "PENDING"),
    ("interrupted", "implemented", None, "INTERRUPTED"),
], indirect=["actual_replay"])
def test_retained_negative_pending_and_interrupted_attempts_keep_distinct_gates(actual_replay, status, outcome, submission):
    module = graph_module()
    revision, retained = actual_replay
    graph = module.build_federation_graph(native_sources=native_inventory(revision))
    result = module.attach_native_stage_evidence(graph, [retained])
    assert node(result, "native.replay")["status"] == status
    evidence = [row for row in result["evidence"] if row["kind"] == "native_stage_attempt"]
    assert len(evidence) == 1
    details = evidence[0]["details"]
    assert (details["outcome"], details["submission_state"]) == (outcome, submission)
    assert details["measurement_verified"] is (outcome is not None)
    assert details["submission_verified"] is (submission == "SUBMITTED")
    assert result["market_performance_qualified"] is False


@pytest.mark.parametrize("mutation", ["implementation", "revision", "receipt", "unmeasured", "authority"])
def test_native_attachment_refuses_inconsistent_or_unqualified_evidence(actual_replay, mutation):
    module = graph_module()
    revision, retained = actual_replay
    records = native_inventory(revision)
    if mutation == "implementation":
        records[0]["sha256"] = "0" * 64
    elif mutation == "revision":
        for record in records:
            record["revision"] = "0" * 40
    graph = module.build_federation_graph(native_sources=records)
    value = deepcopy(retained)
    if mutation == "receipt":
        receipt = json.loads(value["receipt_json"])
        receipt["metrics"]["candidate_net_profit"] += 1
        value["receipt_json"] = canonical(receipt)
    elif mutation == "unmeasured":
        value["run"]["measurement_report"] = None
    elif mutation == "authority":
        value["run"]["execution_authorized"] = True
    with pytest.raises(ValueError):
        module.attach_native_stage_evidence(graph, [value])


def test_native_source_hash_matches_host_order_and_byte_contract(actual_replay):
    module = graph_module()
    revision, retained = actual_replay
    records = native_inventory(revision)
    assert module.native_implementation_hash(records) == retained["manifest"]["implementation_sha256"]
    assert module.native_implementation_hash(list(reversed(records))) == module.native_implementation_hash(records)


def test_finite_graph_bounds_and_path_safety():
    module = graph_module()
    source = {"repository": "reppiks490/Icarus", "revision": "a" * 40,
              "path": "../outside.py", "git_blob_sha": "b" * 40, "sha256": "c" * 64}
    with pytest.raises(ValueError, match="path"):
        module.build_federation_graph(native_sources=[source])
    with pytest.raises(ValueError, match="bound"):
        module.build_federation_graph(native_sources=[source] * 4097)


@pytest.mark.parametrize("change", [
    lambda graph: node(graph, "native.replay").update(status=[]),
    lambda graph: node(graph, "native.replay").update(kind={}),
    lambda graph: graph["edges"][0].update(source=[]),
    lambda graph: graph["edges"][0].update(relation={}),
])
def test_malformed_graph_values_have_structured_validation_errors(change):
    module = graph_module()
    graph = module.build_federation_graph()
    change(graph)
    with pytest.raises(ValueError):
        module.validate_graph(sealed(graph))
