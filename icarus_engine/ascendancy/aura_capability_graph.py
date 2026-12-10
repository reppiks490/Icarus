"""Content-bound capability graph; source inspection never implies execution.

The pinned federation catalog is an inspected 2026-12-10 source snapshot, not a
live repository census. Core functions are pure and do not fetch, import peer
code, launch workers, touch ledgers, or grant qualification/execution authority.
Native evidence attachment validates actual retained host/measurement/receipt
contracts and checks the full native Python dependency digest before promotion.
Self-contained graph summaries provide structural integrity, not external
signatures or independent proof of omitted artifacts/history.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import hashlib
import json
import re

from .aura_worker import AUTHORITY, canonical, strict_json

SCHEMA_VERSION = "icarus-aura-capability-graph-v1"
MAX_GRAPH_BYTES = 4_194_304
MAX_SOURCES, MAX_NODES, MAX_EDGES, MAX_EVIDENCE = 4096, 256, 2048, 512
NATIVE_REPOSITORY = "reppiks490/Icarus"
STAGE_NODES = {"LOW_FIDELITY_REPLAY": "native.replay", "ABLATION": "native.ablation", "WALK_FORWARD": "native.fitting"}
STATUS = frozenset({"unknown", "blocked", "implemented", "executed", "integrated", "qualified"})
FALSE_FLAGS = {**AUTHORITY, "external_authenticity_verified": False, "market_performance_qualified": False}
LIMITATIONS = [
    "Pinned source inspection and file identities do not establish execution or scientific validity.",
    "Native evidence summaries bind retained reports; validating a summary alone does not reopen its artifact bytes.",
    "Local hashes are not third-party authentication, complete historical-search proof, or authority.",
    "Synthetic development success cannot qualify market performance or protected stages.",
    "Independent qualification is recognized as a separate gate and cannot be minted by graph version 1.",
]

# repository, immutable revision, file, Git blob identity, exact-byte SHA-256.
FEDERATED_SOURCE_PINS = (
    ('reppiks490/aion-parallax-research', '341388e8efa6902a5416f46d5f52724ba964f65f', 'aion/contracts.py', 'a17dc5d942eefe0cdfca03bd64404edca4074295', '2552320d4a8868b3ea40e650275fc10c361d3cf23d285114352352f04bd850fe'),
    ('reppiks490/aion-parallax-research', '341388e8efa6902a5416f46d5f52724ba964f65f', 'aion/store.py', '08996aee0cf0bf9d3b459a337dd48dbdabc12d6d', '21a95d289aad96d55a9513dfba9316687fa068510db8191a9ff0cd48aef16162'),
    ('reppiks490/aion-parallax-research', '341388e8efa6902a5416f46d5f52724ba964f65f', 'aion/federation.py', 'ddff2833aa7321c5a11e4ae5b775842d96403c82', 'b76640db88990c2dec2232660208baa809086adae63c94a34d00de7a222b71ee'),
    ('reppiks490/daedalus-research-os', '2682e24ec4caf8a29a7a002685d3612848c64c06', 'src/daedalus/holdout_budget.py', 'c1e319677f497f1dd2f73e112bc7f5f356047592', 'f4c4fb2ba2ef5ae0e310ddc544a334a73cc2d6bde9de0aa9ff99e1dce7b3cf56'),
    ('reppiks490/daedalus-research-os', '2682e24ec4caf8a29a7a002685d3612848c64c06', 'src/daedalus/validation.py', '04d880f7f9021dfa74d0d405d83707694c8f823f', 'c33e719511575ca3dd2d7394cb876dc179a30324e90defe791e1234ccac57dea'),
    ('reppiks490/daedalus-research-os', '2682e24ec4caf8a29a7a002685d3612848c64c06', 'src/daedalus/drift.py', '366eb5f41a405b66181ebab867c93b27a584856a', 'a91bb3ccf7cf9ba8da31636a789be62bc4d94eb6bded5ee3aa2e9800b9f3314d'),
    ('reppiks490/icarus-causal-router', '878f8df78e0a872fd29b9c2d35e0393328e71549', 'causal_router/learning.py', '1ac4d5645f87b5d165f9f8f44514faa6c9faedd8', '4573c28c3006e2d5c6133e5b84523f0729b0a1be3e233e00a9fd912019501eef'),
    ('reppiks490/icarus-causal-router', '878f8df78e0a872fd29b9c2d35e0393328e71549', 'causal_router/journal.py', 'c033e6f509b617693eefd6977804b31e6fbaa877', '01088bb41da35182253cfaf6c8a5ef0d434b6900c96cb589033fa1492fe92783'),
    ('reppiks490/icarus-oracle-blackbox', '6f394537845e8d44eb3054c5963578f631926048', 'code/phase22.py', '1a8409c982e1da67ca8dcc40ba9db988f3cd7b79', 'dc6552dd95e8cdf6d923a82b7de347e28009a998f98ebc7c3e44a1fd084e7b54'),
    ('reppiks490/icarus-context-ledger', '0feca1e0324caf32b34658b2f07be844932ab06f', 'dispatch/RIOS_CHARTER.md', 'f4f78487bfc355ad93d32de19d2a3b689c66ddfd', '3272a026af4a40fc03b56647b2716f1970e05408ca2dbaab90cf09ef1337f09f'),
    ('reppiks490/umbra-sovereign-worlds', 'b18d8a1a68a46f634b7daf035ed07ff579b275e1', 'scripts/fleet_continuity.py', 'd8e03103ac28de56a8fca50f2361e90a7eb4c4b8', '2e819b16213026998910396afa6de4cf6bfe0ee769557b8acb2890915c7be8e6'),
)

# ID, title, kind, repo-relative required paths, produced contract names.
NATIVE_CAPABILITIES = (
    ("native.source_adapter", "Admitted synthetic source transformation", "producer",
     ("ascendancy/aura_source_adapter.py", "ascendancy/aura_source_contracts.py", "ascendancy/aura_dataset_io.py"), ("registered-signal-dataset", "consumed-source-provenance")),
    ("native.contract", "Native immutable candidate contract validation", "native_stage",
     ("ascendancy/native_validation.py", "ascendancy/contract_worker.py"), ("native-contract-receipt",)),
    ("native.smoke", "Measured association and permutation controls", "native_stage",
     ("ascendancy/aura_worker.py", "ascendancy/aura_worker_adapter.py", "ascendancy/aura_temporal.py"), ("smoke-null-receipt",)),
    ("native.replay", "Faithful candidate and baseline native replay", "native_stage",
     ("ascendancy/aura_replay_worker.py", "backtest.py", "runtime.py"), ("replay-decisions-fills", "replay-stage-receipt")),
    ("native.ablation", "Early feature-removal and refit comparison", "native_stage",
     ("ascendancy/aura_comparison_worker.py",), ("ablation-pairing-witness", "ablation-stage-receipt")),
    ("native.fitting", "Chronological native paired fitting", "native_stage",
     ("ascendancy/aura_fitting_worker.py", "trainers/logit.py"), ("frozen-models-predictions", "walk-forward-receipt")),
    ("native.stage_host", "Durable native execution for recorded stage paths", "producer",
     ("ascendancy/aura_stage_worker.py", "ascendancy/evaluator.py"), ("retained-native-stage-artifacts",)),
    ("native.trial_ledger", "Complete prospective trial inventory", "producer",
     ("ascendancy/aura_trial_ledger.py",), ("closed-prospective-trial-inventory",)),
    ("native.diagnostics", "Descriptive retained-evidence diagnostics", "producer",
     ("ascendancy/aura_diagnostics.py",), ("calibration-drift-risk-cost-diagnostics",)),
    ("native.queue", "Explicit bounded native experiment queue", "consumer",
     ("ascendancy/aura_experiment_queue.py",), ("durable-queue-outcomes",)),
    ("native.projection", "Read-only operator evidence projection", "consumer",
     ("ascendancy/aura_projection.py",), ("research-evidence-view",)),
    ("native.graph", "Source-bound capability and dependency graph", "producer",
     ("ascendancy/aura_capability_graph.py",), ("capability-graph", "prioritized-integration-gaps")),
)

FEDERATED_CAPABILITIES = (
    ("aion.observation_contract", "AION source capability and observation clocks", "producer", (0,), ("aion-source-observation-contract",)),
    ("aion.ledger", "AION immutable historical as-of event ledger", "producer", (1,), ("aion-asof-events", "aion-frozen-frame")),
    ("aion.federation_exports", "AION advisory federation views", "producer", (2,), ("aion-evidence-v1",)),
    ("daedalus.holdout_budget", "DAEDALUS development-ranked holdout exposure budget", "producer", (3,), ("bounded-holdout-selection",)),
    ("daedalus.validation", "DAEDALUS chronological development validation", "producer", (4,), ("development-fold-predictions",)),
    ("daedalus.drift", "DAEDALUS empirical feature drift distance", "producer", (5,), ("feature-drift-distance",)),
    ("causal_router.learning", "Causal router delayed-feedback regression", "producer", (6,), ("bounded-prequential-predictions",)),
    ("causal_router.journal", "Causal router deterministic event replay", "producer", (7,), ("verified-router-journal",)),
    ("oracle.anchors", "ORACLE contract-specific available-anchor selection", "producer", (8,), ("eligible-anchor-or-abstention",)),
    ("federation.rios_charter", "RIOS federation architecture charter", "design", (9,), ("architecture-requirements",)),
    ("umbra.continuity", "UMBRA complete synthetic partition recovery", "producer", (10,), ("verified-synthetic-parent-partition",)),
)

EDGES = (
    ("aion.observation_contract", "aion.ledger", "requires", "source/event clock and capability contract"),
    ("aion.ledger", "aion.federation_exports", "consumes", "frozen frame and evidence identities"),
    ("aion.federation_exports", "integration.aion_receiver", "requires", "explicit receiver and interval translation"),
    ("integration.aion_receiver", "native.source_adapter", "informs", "future admitted source profile; existing fixture path is independent"),
    ("daedalus.validation", "native.fitting", "informs", "chronological development-only selection pattern"),
    ("daedalus.holdout_budget", "native.protected_qualification", "informs", "future protected-exposure policy adapter"),
    ("daedalus.drift", "native.diagnostics", "informs", "empirical distances with explicit missing-data policy"),
    ("causal_router.learning", "causal_router.journal", "consumes", "frozen prediction and delayed-feedback transition"),
    ("causal_router.journal", "integration.delayed_feedback", "requires", "receiver-qualified outcome receipt"),
    ("integration.delayed_feedback", "native.queue", "informs", "future explicit feedback-admission consumer"),
    ("oracle.anchors", "native.source_adapter", "informs", "availability/contract/age/conflict abstention pattern"),
    ("umbra.continuity", "native.trial_ledger", "informs", "whole-inventory recovery and false authority flags"),
    ("federation.rios_charter", "native.graph", "informs", "producer-evidence-consumer architecture"),
    ("native.source_adapter", "native.smoke", "consumes", "icarus-aura-signal-dataset-v1 plus independent enrollment"),
    ("native.contract", "native.smoke", "requires", "real native contract receipt"),
    ("native.smoke", "native.replay", "requires", "retained native SMOKE_NULLS PASS"),
    ("native.replay", "native.ablation", "requires", "retained native LOW_FIDELITY_REPLAY PASS"),
    ("native.ablation", "native.fitting", "requires", "retained native ABLATION PASS"),
    ("native.replay", "native.stage_host", "consumes", "bounded native replay measurement"),
    ("native.ablation", "native.stage_host", "consumes", "bounded native removal/refit comparison measurement"),
    ("native.fitting", "native.stage_host", "consumes", "bounded fitting measurement and immutable artifacts"),
    ("native.stage_host", "native.queue", "requires", "fixed eligible-stage invocation and retained-run lookup"),
    ("native.trial_ledger", "native.queue", "consumes", "atomic trial claim and complete outcome inventory"),
    ("native.replay", "native.diagnostics", "consumes", "verified native fills and declared capital"),
    ("native.fitting", "native.diagnostics", "consumes", "paired held-out predictions and targets"),
    ("native.diagnostics", "native.projection", "consumes", "descriptive diagnostics and assumptions"),
    ("native.queue", "native.projection", "consumes", "active/terminal/unknown queue states"),
    ("native.graph", "native.projection", "consumes", "source-bound graph and gap analysis"),
    ("native.historical_admission", "native.protected_qualification", "requires", "independently governed historical source admission"),
)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _json(value):
    try:
        return canonical(value, max_bytes=MAX_GRAPH_BYTES)
    except (TypeError, RecursionError, OverflowError) as error:
        raise ValueError("graph JSON exceeds its supported type/depth bound") from error


def _digest(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _exact(value, fields, name):
    _require(type(value) is dict and set(value) == set(fields), name + " requires exact supported fields")
    return value


def _text(value, name, maximum=256):
    _require(type(value) is str and 0 < len(value) <= maximum and value.isprintable() and value == value.strip(),
             name + " must be bounded printable text")
    return value


def _sha(value, size=64):
    _require(type(value) is str and re.fullmatch("[0-9a-f]{" + str(size) + "}", value) is not None,
             "identity must be an exact lowercase digest")
    return value


def _items(value, name, limit):
    _require(type(value) is list and len(value) <= limit, name + " exceeds its finite list bound")
    return value


def _ids(value, name, limit):
    _items(value, name, limit)
    _require(len(value) == len(set(value)) if all(type(x) is str for x in value) else False,
             name + " must contain unique identities")
    return value


def _source(value, *, identified=False):
    fields = {"repository", "revision", "path", "git_blob_sha", "sha256"}
    _exact(value, fields | ({"id"} if identified else set()), "source")
    repository = _text(value["repository"], "repository", 180)
    _require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) is not None, "invalid source repository")
    path = _text(value["path"], "source path", 240)
    _require(not path.startswith("/") and "\\" not in path and ":" not in path
             and all(part not in {"", ".", ".."} for part in path.split("/")), "source path is not contained and canonical")
    body = {"repository": repository, "revision": _sha(value["revision"], 40), "path": path,
            "git_blob_sha": _sha(value["git_blob_sha"], 40), "sha256": _sha(value["sha256"])}
    identity = _digest(body)
    if identified:
        _require(value["id"] == identity, "source content identity differs")
    return {"id": identity, **body}


def _sources(values, *, identified=False):
    _items(values, "sources", MAX_SOURCES)
    output, keys, revisions = [], set(), {}
    for value in values:
        source = _source(value, identified=identified)
        key = source["repository"], source["path"]
        _require(key not in keys, "duplicate or conflicting source file identity")
        _require(source["repository"] not in revisions or revisions[source["repository"]] == source["revision"],
                 "repository source revisions conflict within one graph snapshot")
        keys.add(key)
        revisions[source["repository"]] = source["revision"]
        output.append(source)
    return sorted(output, key=lambda row: row["id"])


def native_implementation_hash(native_sources):
    """Reproduce the host's full dependency-byte digest from independent pins."""
    _items(native_sources, "native sources", MAX_SOURCES)
    identified = bool(native_sources and isinstance(native_sources[0], dict) and "id" in native_sources[0])
    sources = _sources(native_sources, identified=identified)
    result = hashlib.sha256()
    native = [row for row in sources if row["repository"] == NATIVE_REPOSITORY]
    _require(native, "full native source inventory is required")
    for row in sorted(native, key=lambda item: item["path"]):
        path = row["path"]
        _require(path.startswith("icarus_engine/") and path.endswith(".py") and "__pycache__" not in path.split("/"),
                 "native implementation inventory must contain only native Python source paths")
        result.update(path[len("icarus_engine/"):].encode("utf-8") + b"\0")
        result.update(bytes.fromhex(row["sha256"]))
    return result.hexdigest()


def _inspection(source, *, native=False):
    body = {"kind": "source_inspection", "source_ids": [source["id"]], "artifact_sha256": source["sha256"],
            "details": {"basis": "versioned_file_identity" if native else "inspected_source", "execution_verified": False}}
    return {"id": _digest(body), **body}


def _node(identity, title, kind, sources, evidence, outputs, *, status=None, blockers=()):
    return {"id": identity, "title": title, "kind": kind,
            "status": status or ("implemented" if sources else "unknown"),
            "source_ids": sorted(sources), "evidence_ids": sorted(evidence), "outputs": list(outputs),
            "blockers": list(blockers), "acceptance_gates": [
                "exact source identity", "actual bounded execution evidence", "retained consumer integration evidence",
                "independent qualification remains separate"]}


def _seal_graph(graph):
    result = deepcopy(graph)
    result["sources"] = sorted(result["sources"], key=lambda row: row["id"])
    result["nodes"] = sorted(result["nodes"], key=lambda row: row["id"])
    result["evidence"] = sorted(result["evidence"], key=lambda row: row["id"])
    result["edges"] = sorted(result["edges"], key=lambda row: (row["source"], row["target"], row["relation"], row["contract"]))
    result.pop("graph_sha256", None)
    result["graph_sha256"] = _digest(result)
    return result


def build_federation_graph(*, native_sources=None):
    """Build a pinned, conservative source graph. Does not execute or read files.

    Supply every native Python file to enable dependency-hash verification when
    attaching real stage artifacts. A partial inventory can show source presence
    but cannot establish the full native execution digest.
    """
    native_sources = [] if native_sources is None else native_sources
    _items(native_sources, "native_sources", MAX_SOURCES - len(FEDERATED_SOURCE_PINS))
    _require(all(type(row) is dict and row.get("repository") == NATIVE_REPOSITORY for row in native_sources),
             "native source inventory is restricted to the native repository")
    pins = [dict(zip(("repository", "revision", "path", "git_blob_sha", "sha256"), row)) for row in FEDERATED_SOURCE_PINS]
    sources = _sources(pins + native_sources)
    by_path = {(row["repository"], row["path"]): row for row in sources}
    relevant_native_paths = {"icarus_engine/" + path for _, _, _, paths, _ in NATIVE_CAPABILITIES for path in paths}
    evidence = [_inspection(row, native=row["repository"] == NATIVE_REPOSITORY) for row in sources
                if row["repository"] != NATIVE_REPOSITORY or row["path"] in relevant_native_paths]
    # The full dependency inventory binds execution. Node-level identity evidence
    # names only the relevant capability files and remains within a fixed bound.
    evidence_by_source = {row["source_ids"][0]: row["id"] for row in evidence}
    nodes = []
    for identity, title, kind, indexes, outputs in FEDERATED_CAPABILITIES:
        chosen = [by_path[FEDERATED_SOURCE_PINS[index][0], FEDERATED_SOURCE_PINS[index][2]]["id"] for index in indexes]
        nodes.append(_node(identity, title, kind, chosen, [evidence_by_source[sid] for sid in chosen], outputs,
                           status="unknown" if kind == "design" else "implemented"))
    for identity, title, kind, paths, outputs in NATIVE_CAPABILITIES:
        chosen = [by_path[NATIVE_REPOSITORY, "icarus_engine/" + path]["id"] for path in paths
                  if (NATIVE_REPOSITORY, "icarus_engine/" + path) in by_path]
        nodes.append(_node(identity, title, kind, chosen, [evidence_by_source[sid] for sid in chosen], outputs,
                           status="implemented" if len(chosen) == len(paths) else "unknown"))
    nodes.extend([
        _node("integration.aion_receiver", "AION to AURA receiver-profile adapter", "consumer", [], [], ("admitted-aion-signal-dataset",)),
        _node("integration.delayed_feedback", "Admitted delayed-feedback consumer", "consumer", [], [], ("native-feedback-outcome",)),
        _node("native.historical_admission", "Current December historical admission", "gate", [], [], ("governed-historical-dataset",),
              status="blocked", blockers=("NO_GOVERNING_DEVELOPMENT_ENROLLMENT", "IEX_INTERVAL_BOUNDARY_UNVERIFIED", "HISTORICAL_RECEIVER_MAPPING_UNAPPROVED")),
        _node("native.protected_qualification", "Independent protected and OOS qualification", "gate", [], [], ("independent-qualification",),
              status="blocked", blockers=("NO_INDEPENDENT_PROTECTED_PROTOCOL_EVIDENCE",)),
    ])
    graph = {"schema_version": SCHEMA_VERSION, "snapshot_label": "federation-source-inspection-2026-12-10",
             "sources": sources, "nodes": nodes,
             "edges": [dict(zip(("source", "target", "relation", "contract"), row)) for row in EDGES],
             "evidence": evidence, "limitations": list(LIMITATIONS), **FALSE_FLAGS}
    return validate_graph(_seal_graph(graph))


def _evidence(value, sources, native_hash):
    _exact(value, {"id", "kind", "source_ids", "artifact_sha256", "details"}, "evidence")
    _sha(value["id"])
    _sha(value["artifact_sha256"])
    _ids(value["source_ids"], "evidence source identities", MAX_SOURCES)
    _require(value["source_ids"] and set(value["source_ids"]) <= set(sources), "evidence has dangling source identities")
    _require(value["source_ids"] == sorted(value["source_ids"]), "evidence source identities must be canonical")
    _require(value["id"] == _digest({key: item for key, item in value.items() if key != "id"}), "evidence identity differs")
    if value["kind"] == "source_inspection":
        _exact(value["details"], {"basis", "execution_verified"}, "source inspection")
        _text(value["details"]["basis"], "source inspection basis")
        _require(value["details"]["basis"] in {"inspected_source", "versioned_file_identity"}
                 and value["details"]["execution_verified"] is False, "source inspection cannot claim execution")
        _require(len(value["source_ids"]) == 1 and value["artifact_sha256"] == sources[value["source_ids"][0]]["sha256"],
                 "source inspection artifact does not match the exact source")
    elif value["kind"] == "native_stage_attempt":
        details = value["details"]
        fields = {"stage", "capability_ids", "candidate_id", "run_id", "source_repo", "source_commit", "outcome",
                  "measurement_verified", "submission_verified", "submission_state", "data_kind", "implementation_sha256",
                  "protocol_sha256", "registration_sha256", "manifest_sha256", "report_sha256", "receipt_sha256", "receipt_id"}
        _exact(details, fields, "native evidence details")
        for key in ("stage", "submission_state", "data_kind"):
            _text(details[key], "native " + key)
        _require(details["stage"] in STAGE_NODES, "unsupported native stage evidence")
        _require(details["capability_ids"] == sorted([STAGE_NODES[details["stage"]], "native.stage_host"]),
                 "native evidence capability binding differs")
        _require(details["source_repo"] == NATIVE_REPOSITORY, "native evidence source repository differs")
        _sha(details["source_commit"], 40)
        for key in ("candidate_id", "run_id", "implementation_sha256", "protocol_sha256", "registration_sha256", "manifest_sha256", "report_sha256"):
            _sha(details[key])
        _require(details["implementation_sha256"] == native_hash, "native implementation inventory differs from evidence")
        native_ids = sorted(row["id"] for row in sources.values() if row["repository"] == NATIVE_REPOSITORY)
        _require(value["source_ids"] == native_ids and all(sources[sid]["revision"] == details["source_commit"] for sid in native_ids),
                 "native evidence source revision or file inventory differs")
        _require(type(details["measurement_verified"]) is bool and type(details["submission_verified"]) is bool,
                 "native evidence verification flags must be Boolean")
        _require(details["submission_state"] in {"PENDING", "SUBMITTED", "BLOCKED", "INTERRUPTED"}, "native attempt is not a retained terminal artifact")
        _require(details["outcome"] is None or type(details["outcome"]) is str
                 and details["outcome"] in {"PASS", "FAIL", "INCONCLUSIVE"}, "native outcome differs")
        _require(details["data_kind"] in {"synthetic_fixture", "historical_observations", "mixed_development", "unmeasured"}, "native data scope differs")
        _require(not details["measurement_verified"] or details["outcome"] is not None, "measured execution needs an outcome")
        for key in ("receipt_id", "receipt_sha256"):
            if details[key] is not None:
                _sha(details[key])
        _require(details["submission_verified"] == (details["submission_state"] == "SUBMITTED"), "native submission flags contradict state")
        _require(not details["submission_verified"] or details["receipt_id"] is not None and details["receipt_sha256"] is not None,
                 "native submitted evidence lacks a bound receipt")
    else:
        raise ValueError("unsupported evidence kind; independent qualification is not available in graph v1")


def validate_graph(graph):
    """Validate the compact graph's structure and bindings, not remote truth."""
    _json(graph)
    fields = {"schema_version", "snapshot_label", "sources", "nodes", "edges", "evidence", "limitations", "graph_sha256", *FALSE_FLAGS}
    _exact(graph, fields, "graph")
    _require(graph["schema_version"] == SCHEMA_VERSION, "unsupported graph schema")
    _require(all(graph[key] is False for key in FALSE_FLAGS), "graph cannot grant authority or authenticity")
    _require(graph["limitations"] == LIMITATIONS, "graph limitations cannot be removed or changed")
    _text(graph["snapshot_label"], "snapshot label", 128)
    sources = {row["id"]: row for row in _sources(graph["sources"], identified=True)}
    by_path = {(row["repository"], row["path"]): row["id"] for row in sources.values()}
    pins = [_source(dict(zip(("repository", "revision", "path", "git_blob_sha", "sha256"), row)))
            for row in FEDERATED_SOURCE_PINS]
    _require({row["id"] for row in pins} <= set(sources), "pinned federation source catalog differs from inspected revision/file identities")
    catalog = {}
    for identity, _, kind, indexes, _ in FEDERATED_CAPABILITIES:
        catalog[identity] = (kind, [pins[index]["id"] for index in indexes], len(indexes))
    for identity, _, kind, paths, _ in NATIVE_CAPABILITIES:
        chosen = [by_path[NATIVE_REPOSITORY, "icarus_engine/" + path] for path in paths
                  if (NATIVE_REPOSITORY, "icarus_engine/" + path) in by_path]
        catalog[identity] = (kind, chosen, len(paths))
    native = [row for row in sources.values() if row["repository"] == NATIVE_REPOSITORY]
    native_hash = native_implementation_hash(native) if native else None
    _items(graph["evidence"], "evidence", MAX_EVIDENCE)
    evidence = {}
    native_runs = set()
    for row in graph["evidence"]:
        _evidence(row, sources, native_hash)
        _require(row["id"] not in evidence, "duplicate evidence identity")
        if row["kind"] == "native_stage_attempt":
            run_id = row["details"]["run_id"]
            _require(run_id not in native_runs,
                     "same native run has different retained evidence; build a fresh graph snapshot")
            native_runs.add(run_id)
        evidence[row["id"]] = row
    _items(graph["nodes"], "nodes", MAX_NODES)
    nodes = {}
    for row in graph["nodes"]:
        _exact(row, {"id", "title", "kind", "status", "source_ids", "evidence_ids", "outputs", "blockers", "acceptance_gates"}, "node")
        identity = _text(row["id"], "node identity", 128)
        _require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", identity) is not None and identity not in nodes, "invalid or duplicate node identity")
        _text(row["title"], "node title")
        _text(row["kind"], "node kind")
        _text(row["status"], "node status")
        _require(row["kind"] in {"producer", "consumer", "native_stage", "gate", "design"}, "unsupported node kind")
        _require(row["status"] in STATUS, "unsupported capability status")
        _require(row["status"] != "qualified", "independent qualification cannot be minted by graph v1")
        for key, limit in (("source_ids", MAX_SOURCES), ("evidence_ids", MAX_EVIDENCE)):
            _ids(row[key], key, limit)
        _require(set(row["source_ids"]) <= set(sources), "node has dangling source identities")
        _require(set(row["evidence_ids"]) <= set(evidence), "node has dangling evidence identities")
        if identity in catalog:
            kind, chosen, required_count = catalog[identity]
            _require(row["kind"] == kind and set(row["source_ids"]) == set(chosen),
                     "capability source/kind differs from the versioned catalog")
            if row["status"] in {"implemented", "executed", "integrated"}:
                _require(len(chosen) == required_count, "implemented capability lacks its complete catalog source inventory")
        for key in ("outputs", "blockers", "acceptance_gates"):
            _ids(row[key], key, 32)
            for value in row[key]:
                _text(value, key, 512)
        _require(bool(row["blockers"]) == (row["status"] == "blocked"), "blocked state must retain its explicit blockers")
        _require(row["acceptance_gates"], "capability acceptance gates must be explicit")
        inspections, measurements, submissions = set(), [], []
        for eid in row["evidence_ids"]:
            item = evidence[eid]
            if item["kind"] == "source_inspection":
                _require(set(item["source_ids"]) <= set(row["source_ids"]), "node source inspection belongs to different source")
                inspections.update(item["source_ids"])
            else:
                _require(identity in item["details"]["capability_ids"] and set(row["source_ids"]) <= set(item["source_ids"]),
                         "native execution evidence belongs to a different capability/source")
                if item["details"]["measurement_verified"]:
                    measurements.append(item)
                    if item["details"]["submission_verified"]:
                        submissions.append(item)
        if row["status"] in {"implemented", "executed", "integrated"}:
            _require(row["kind"] != "design" and row["source_ids"] and set(row["source_ids"]) <= inspections,
                     "implemented capability requires exact implementation source evidence")
            _require(any(sources[sid]["path"].endswith(".py") for sid in row["source_ids"]), "documentation alone cannot establish implementation")
        if row["status"] in {"executed", "integrated"}:
            _require(measurements, row["status"] + " capability lacks actual measured execution evidence")
        if row["status"] == "integrated":
            _require(submissions, "integrated capability lacks retained native submission evidence")
        nodes[identity] = row
    _items(graph["edges"], "edges", MAX_EDGES)
    adjacency, indegree, seen = defaultdict(list), {key: 0 for key in nodes}, set()
    for edge in graph["edges"]:
        _exact(edge, {"source", "target", "relation", "contract"}, "edge")
        for key in ("source", "target", "relation"):
            _text(edge[key], "edge " + key)
        _require(edge["source"] in nodes and edge["target"] in nodes, "dangling graph edge")
        _require(edge["relation"] in {"requires", "consumes", "informs"}, "unsupported edge relation")
        _text(edge["contract"], "edge contract", 512)
        key = edge["source"], edge["target"], edge["relation"]
        _require(key not in seen, "duplicate graph edge")
        seen.add(key)
        adjacency[edge["source"]].append(edge["target"])
        indegree[edge["target"]] += 1
    frontier = sorted(key for key, value in indegree.items() if value == 0)
    count = 0
    while frontier:
        current = frontier.pop()
        count += 1
        for target in adjacency[current]:
            indegree[target] -= 1
            if indegree[target] == 0:
                frontier.append(target)
    _require(count == len(nodes), "capability dependency graph contains a cycle")
    normalized = _seal_graph(graph)
    _require(normalized["graph_sha256"] == graph["graph_sha256"], "graph content identity differs")
    return normalized


def attach_native_stage_evidence(graph, retained_runs):
    """Consume actual host-validated reports without rerunning measurements."""
    from .aura_stage_worker import AuraStageWorker
    from .evaluator import _normalize_receipt
    result = validate_graph(graph)
    _items(retained_runs, "retained runs", 128)
    if not retained_runs:
        return result
    native = [row for row in result["sources"] if row["repository"] == NATIVE_REPOSITORY]
    implementation = native_implementation_hash(native)
    source_ids = sorted(row["id"] for row in native)
    revisions = {row["revision"] for row in native}
    nodes = {row["id"]: row for row in result["nodes"]}
    existing = {row["id"]: row for row in result["evidence"]}
    seen_runs = {row["details"]["run_id"]: row["id"] for row in existing.values() if row["kind"] == "native_stage_attempt"}
    for retained in retained_runs:
        _exact(retained, {"run", "manifest", "receipt_json"}, "retained native run")
        run, manifest, receipt_raw = retained["run"], retained["manifest"], retained["receipt_json"]
        _require(type(run) is dict and type(manifest) is dict, "native retained report and manifest are required")
        _require(type(manifest.get("stage")) is str and manifest["stage"] in STAGE_NODES, "unsupported native attachment stage")
        _require(manifest.get("schema_version") == "icarus-aura-stage-manifest-v1", "native manifest schema differs")
        _require(manifest.get("run_id") == _digest({key: value for key, value in manifest.items() if key != "run_id"}), "native manifest identity differs")
        _require(manifest.get("parameters_sha256") == _digest(manifest.get("request"))
                 and manifest.get("registration_sha256") == _digest(manifest.get("registrations")), "native manifest parameter/registration binding differs")
        _sha(manifest.get("source_commit"), 40)
        _require(manifest.get("source_repo") == NATIVE_REPOSITORY and revisions == {manifest["source_commit"]},
                 "native evidence revision differs from independently supplied source inventory")
        _require(manifest.get("implementation_sha256") == implementation, "native implementation bytes differ from independently supplied source inventory")
        _require(type(run.get("submission_state")) is str and run["submission_state"] in {"PENDING", "SUBMITTED", "BLOCKED", "INTERRUPTED"},
                 "running or missing native artifact cannot establish retained evidence")
        AuraStageWorker._validate_host(run, manifest)
        receipt_id = None
        if receipt_raw is not None:
            _require(type(receipt_raw) is str and canonical(AuraStageWorker._receipt(run, manifest)) == receipt_raw,
                     "native retained receipt differs from measurement")
            receipt_id = _normalize_receipt(strict_json(receipt_raw))["receipt_id"]
        submitted = run["submission_state"] == "SUBMITTED"
        _require(not submitted or receipt_id is not None and receipt_id == run.get("receipt_id"), "native submitted receipt identity differs")
        _require(submitted or run.get("receipt_id") is None, "unsubmitted native report cannot claim an acknowledged receipt")
        measurement = run["measurement_report"]
        measured = bool(measurement and measurement.get("state") == "completed" and measurement.get("assessment_state") == "measured")
        kinds = {row["registration"]["data_kind"] for row in manifest["registrations"].values()}
        data_kind = next(iter(kinds)) if len(kinds) == 1 else "mixed_development" if kinds else "unmeasured"
        report = {key: value for key, value in run.items() if key not in {"submission_state", "submission_error", "receipt_id"}}
        report_raw = _json(report)
        details = {"stage": manifest["stage"], "capability_ids": sorted([STAGE_NODES[manifest["stage"]], "native.stage_host"]),
                   "candidate_id": manifest["candidate_id"], "run_id": manifest["run_id"],
                   "source_repo": manifest["source_repo"], "source_commit": manifest["source_commit"],
                   "outcome": run["outcome"], "measurement_verified": measured, "submission_verified": submitted,
                   "submission_state": run["submission_state"], "data_kind": data_kind,
                   "implementation_sha256": implementation, "protocol_sha256": manifest["protocol_sha256"],
                   "registration_sha256": manifest["registration_sha256"], "manifest_sha256": _digest(manifest),
                   "report_sha256": hashlib.sha256(report_raw.encode()).hexdigest(),
                   "receipt_sha256": hashlib.sha256(receipt_raw.encode()).hexdigest() if receipt_raw is not None else None,
                   "receipt_id": receipt_id}
        body = {"kind": "native_stage_attempt", "source_ids": source_ids,
                "artifact_sha256": _digest({"report": report_raw, "receipt": receipt_raw}), "details": details}
        eid = _digest(body)
        if manifest["run_id"] in seen_runs:
            _require(seen_runs[manifest["run_id"]] == eid, "same native run has different retained evidence; build a fresh graph snapshot")
        seen_runs[manifest["run_id"]] = eid
        existing[eid] = {"id": eid, **body}
        for capability_id in details["capability_ids"]:
            capability = nodes[capability_id]
            _require(capability["source_ids"] and capability["status"] not in {"unknown", "blocked"},
                     "native capability lacks its complete source inventory")
            capability["evidence_ids"] = sorted(set(capability["evidence_ids"] + [eid]))
            if measured:
                capability["status"] = "integrated" if submitted or capability["status"] == "integrated" else "executed"
    result["evidence"] = list(existing.values())
    return validate_graph(_seal_graph(result))


def analyze_gaps(graph):
    graph = validate_graph(graph)
    nodes = {row["id"]: row for row in graph["nodes"]}
    integrated_evidence = {row["id"] for row in graph["evidence"] if row["kind"] == "native_stage_attempt"
                           and row["details"]["measurement_verified"] and row["details"]["submission_verified"]}
    outgoing, gaps = defaultdict(list), []
    for edge in graph["edges"]:
        outgoing[edge["source"]].append(edge)
        if edge["relation"] == "requires" and nodes[edge["source"]]["status"] in {"blocked", "unknown"}:
            gaps.append({"priority": 0 if nodes[edge["source"]]["status"] == "blocked" else 1,
                         "node_id": edge["target"], "code": "BLOCKED_PREREQUISITE" if nodes[edge["source"]]["status"] == "blocked" else "UNIMPLEMENTED_PREREQUISITE",
                         "related_node_ids": [edge["source"]], "reason": edge["contract"]})
    for identity, capability in nodes.items():
        if capability["status"] == "blocked":
            gaps.append({"priority": 0, "node_id": identity, "code": "BLOCKED_CAPABILITY", "related_node_ids": [],
                         "reason": "; ".join(capability["blockers"])})
        elif capability["status"] == "unknown":
            gaps.append({"priority": 4 if capability["kind"] == "design" else 2, "node_id": identity,
                         "code": "DESIGN_IS_NOT_IMPLEMENTATION" if capability["kind"] == "design" else "IMPLEMENTATION_EVIDENCE_MISSING",
                         "related_node_ids": [], "reason": "No complete implementation source evidence for this capability."})
        if capability["kind"] in {"producer", "native_stage"} and capability["status"] in {"implemented", "executed", "integrated"}:
            consumers = sorted({edge["target"] for edge in outgoing[identity] if edge["relation"] in {"requires", "consumes"}})
            # A shared, validated producer/consumer receipt is required. A host
            # integrated for replay says nothing about its fitting consumer.
            if not any(nodes[target]["status"] == "integrated"
                       and set(capability["evidence_ids"]) & set(nodes[target]["evidence_ids"]) & integrated_evidence
                       for target in consumers):
                gaps.append({"priority": 1, "node_id": identity, "code": "MISSING_INTEGRATED_CONSUMER", "related_node_ids": consumers,
                             "reason": "Source presence or design influence does not establish an executed consumer contract."})
        if capability["status"] == "implemented":
            gaps.append({"priority": 3, "node_id": identity, "code": "EXECUTION_EVIDENCE_MISSING", "related_node_ids": [],
                         "reason": "No actual measured execution artifact is attached to this source-bound capability."})
    gaps.sort(key=lambda row: (row["priority"], row["node_id"], row["code"], row["related_node_ids"]))
    result = {"schema_version": "icarus-aura-capability-gap-analysis-v1", "graph_sha256": graph["graph_sha256"],
              "gaps": gaps, "gap_count": len(gaps), "capability_count": len(nodes),
              "status_counts": {status: sum(row["status"] == status for row in nodes.values()) for status in sorted(STATUS)},
              "prioritization": "blocked prerequisites; missing consumers; missing implementations; missing execution; design-only statements",
              **FALSE_FLAGS}
    result["analysis_sha256"] = _digest(result)
    return result
