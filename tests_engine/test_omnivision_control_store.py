import pytest
import sqlite3
import threading

from icarus_engine.omnivision.capabilities import SourceCapability
from icarus_engine.omnivision.control_store import ControlPlaneError, ControlPlaneStore
from icarus_engine.omnivision.provenance import ProvenanceDAG, ProvenanceEdge, ProvenanceNode
from icarus_engine.omnivision.trials import TrialRecord

NOW = 1789560000


def capability(**changes):
    values = dict(
        source_id="cftc",
        provider="CFTC",
        version=1,
        domain_classes=("cot",),
        access_class="public",
        epistemic_role="primary_observation",
        auth_mode="public",
        entitlement_state="active",
        health_state="healthy",
        rate_limit_state="within_limit",
        cost_class="free",
        reliability_evidence=("official-report",),
        timing_semantics="publication_time",
        revision_semantics="append_revision",
        freshness_policy="until_superseded",
        allowed_entities=("NQ",),
        forbidden_uses=("live_execution",),
        valid_from=NOW - 1000,
        review_after=NOW + 1000,
        upstream_source_ids=(),
    )
    values.update(changes)
    return SourceCapability(**values)


def node(kind, external_id, content_hash, as_of=NOW):
    return ProvenanceNode.build(
        kind=kind,
        external_id=external_id,
        as_of=as_of,
        content_hash=content_hash,
        metadata=(("source_id", "cftc"),),
    )


def produced_by(cap_node, raw_node, **changes):
    values = dict(
        kind="produced_by",
        source_node_id=cap_node.node_id,
        target_node_id=raw_node.node_id,
        run_id="run-1",
        created_at=NOW,
        transform_id="gateway-v1",
        evidence_hashes=("e" * 64,),
    )
    values.update(changes)
    return ProvenanceEdge.build(**values)


def trial(**changes):
    values = dict(
        hypothesis_id="a" * 64,
        hypothesis_family_id="b" * 64,
        parent_trial_ids=(),
        generation_method="pre_registered_grid",
        feature_config_hash="c" * 64,
        dataset_snapshot_hashes=("d" * 64,),
        train_start=100,
        train_end=200,
        validation_start=200,
        validation_end=300,
        holdout_start=300,
        holdout_end=400,
        code_hash="e" * 64,
        config_hash="f" * 64,
        decision_at=500,
        metrics=(("sharpe", 1.5),),
        cost_assumptions=(("slippage_bps", 2.0),),
        status="passed",
        rejection_reason=None,
        family_memberships=("g" * 64,),
    )
    values.update(changes)
    return TrialRecord.build(**values)


def test_trial_history_is_shared_with_the_append_only_trial_ledger(tmp_path):
    path = tmp_path / "control.sqlite3"
    store = ControlPlaneStore(path)
    item = trial()
    assert store.put_trial(item) == item.trial_id
    assert store.put_trial(item) == item.trial_id
    assert store.trial(item.trial_id) == item
    assert store.trials_for_family(item.hypothesis_family_id) == (item,)
    assert store.trial_family_count(item.hypothesis_family_id) == 1
    trial_node = ProvenanceNode.build(
        kind="trial",
        external_id=item.trial_id,
        as_of=item.decision_at,
        content_hash=item.trial_id,
        metadata=(
            ("hypothesis_family_id", item.hypothesis_family_id),
            ("status", item.status),
            ("dataset_snapshot_count", "1"),
        ),
    )
    assert store.node(trial_node.node_id) == trial_node
    hypothesis_node = ProvenanceNode.build(
        kind="hypothesis",
        external_id=item.hypothesis_id,
        as_of=item.decision_at,
        content_hash=item.hypothesis_id,
        metadata=(("hypothesis_family_id", item.hypothesis_family_id),),
    )
    dataset_node = ProvenanceNode.build(
        kind="dataset_snapshot",
        external_id=item.dataset_snapshot_hashes[0],
        as_of=item.decision_at,
        content_hash=item.dataset_snapshot_hashes[0],
        metadata=(("hypothesis_family_id", item.hypothesis_family_id),),
    )
    assert store.node(hypothesis_node.node_id) == hypothesis_node
    assert store.node(dataset_node.node_id) == dataset_node
    assert hypothesis_node.node_id in store.ancestors(trial_node.node_id)
    assert dataset_node.node_id in store.ancestors(trial_node.node_id)
    assert trial_node.node_id in store.descendants(hypothesis_node.node_id)

    reopened = ControlPlaneStore(path)
    assert reopened.trial(item.trial_id) == item
    assert reopened.trial_family_count(item.hypothesis_family_id) == 1


def test_capability_history_is_append_only_and_as_of(tmp_path):
    store = ControlPlaneStore(tmp_path / "control.sqlite3")
    first = capability()
    second = capability(
        version=2,
        health_state="rate_limited",
        valid_from=NOW - 500,
    )

    assert store.put_capability(first) == first.capability_id
    assert store.put_capability(second) == second.capability_id
    assert store.put_capability(first) == first.capability_id

    assert store.capability_as_of("cftc", NOW - 700).capability_id == first.capability_id
    assert store.capability_as_of("cftc", NOW).capability_id == second.capability_id
    assert [item.capability_id for item in store.capability_versions("cftc")] == [
        first.capability_id,
        second.capability_id,
    ]


def test_capability_history_and_capability_survive_restart(tmp_path):
    path = tmp_path / "control.sqlite3"
    first = capability()
    second = capability(version=2, valid_from=NOW - 500)
    ControlPlaneStore(path).put_capability(first)
    ControlPlaneStore(path).put_capability(second)

    reopened = ControlPlaneStore(path)
    assert reopened.capability_as_of("cftc", NOW).capability_id == second.capability_id
    assert reopened.capability_as_of("cftc", NOW - 700).capability_id == first.capability_id


def test_provenance_nodes_edges_traversal_and_cycle_survive_restart(tmp_path):
    path = tmp_path / "control.sqlite3"
    store = ControlPlaneStore(path)
    cap_node = node("source_capability", "cap", "a" * 64)
    raw_node = node("raw_evidence", "raw", "b" * 64)
    trial_node = node("trial", "trial", "c" * 64)
    for item in (cap_node, raw_node, trial_node):
        store.put_node(item)
    forward = ProvenanceEdge.build(
        kind="produced_by",
        source_node_id=cap_node.node_id,
        target_node_id=raw_node.node_id,
        run_id="run-1",
        created_at=NOW,
        transform_id="gateway-v1",
        evidence_hashes=("a" * 64,),
    )
    downstream = ProvenanceEdge.build(
        kind="tests",
        source_node_id=raw_node.node_id,
        target_node_id=trial_node.node_id,
        run_id="run-1",
        created_at=NOW,
        transform_id="trial-v1",
        evidence_hashes=("b" * 64,),
    )
    store.put_edge(forward)
    store.put_edge(downstream)

    reopened = ControlPlaneStore(path)
    assert reopened.node(cap_node.node_id) == cap_node
    assert reopened.ancestors(trial_node.node_id) == (cap_node.node_id, raw_node.node_id)
    assert reopened.descendants(cap_node.node_id) == (raw_node.node_id, trial_node.node_id)

    backwards = ProvenanceEdge.build(
        kind="depends_on",
        source_node_id=trial_node.node_id,
        target_node_id=cap_node.node_id,
        run_id="run-1",
        created_at=NOW,
        transform_id="bad-v1",
        evidence_hashes=("c" * 64,),
    )
    with pytest.raises(ValueError, match="cycle"):
        reopened.put_edge(backwards)


def test_admissions_are_durable_idempotent_and_point_in_time(tmp_path):
    path = tmp_path / "control.sqlite3"
    store = ControlPlaneStore(path)
    cap = capability()
    store.put_capability(cap)
    cap_node = node("source_capability", cap.capability_id, cap.capability_id)
    raw = node("raw_evidence", "e" * 64, "d" * 64)
    store.put_node(cap_node)
    store.put_node(raw)
    store.put_edge(produced_by(cap_node, raw))
    admission_id = store.put_admission(
        event_id="e" * 64,
        capability_version_id=cap.capability_id,
        raw_node_id=raw.node_id,
        run_id="run-1",
        admitted_at=NOW,
        purpose="factual_world_state",
    )
    assert admission_id == store.put_admission(
        event_id="e" * 64,
        capability_version_id=cap.capability_id,
        raw_node_id=raw.node_id,
        run_id="run-1",
        admitted_at=NOW,
        purpose="factual_world_state",
    )
    assert store.admission_for_event("e" * 64, as_of=NOW - 1) is None
    admission = store.admission_for_event("e" * 64, as_of=NOW)
    assert admission["admission_id"] == admission_id
    assert admission["event_id"] == "e" * 64
    assert admission["capability_version_id"] == cap.capability_id

    reopened = ControlPlaneStore(path)
    assert reopened.admission_for_event("e" * 64, as_of=NOW)["admission_id"] == admission_id
    with pytest.raises(ValueError, match="capability"):
        reopened.put_admission(
            event_id="e" * 64,
            capability_version_id="f" * 64,
            raw_node_id=raw.node_id,
            run_id="run-1",
            admitted_at=NOW,
            purpose="factual_world_state",
        )


def test_admission_requires_the_complete_capability_provenance_path(tmp_path):
    store = ControlPlaneStore(tmp_path / "control.sqlite3")
    cap = capability()
    store.put_capability(cap)
    cap_node = node("source_capability", cap.capability_id, cap.capability_id)
    raw = node("raw_evidence", "e" * 64, "d" * 64)
    store.put_node(cap_node)
    store.put_node(raw)
    with pytest.raises(ValueError, match="produced_by"):
        store.put_admission(
            event_id="e" * 64,
            capability_version_id=cap.capability_id,
            raw_node_id=raw.node_id,
            run_id="run-1",
            admitted_at=NOW,
            purpose="factual_world_state",
        )
    store.put_edge(produced_by(cap_node, raw))
    admission_id = store.put_admission(
        event_id="e" * 64,
        capability_version_id=cap.capability_id,
        raw_node_id=raw.node_id,
        run_id="run-1",
        admitted_at=NOW,
        purpose="factual_world_state",
    )
    edge = store.provenance_binding(cap.capability_id, raw.node_id)
    assert edge.source_node_id == cap_node.node_id
    assert edge.target_node_id == raw.node_id
    assert store.admission_for_event("e" * 64, as_of=NOW)["admission_id"] == admission_id


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"created_at": NOW + 1}, "precede"),
        ({"run_id": "other-run"}, "run_id"),
        ({"evidence_hashes": ("b" * 64,)}, "evidence"),
    ],
)
def test_admission_requires_matching_production_edge(tmp_path, changes, message):
    store = ControlPlaneStore(tmp_path / "control.sqlite3")
    cap = capability()
    cap_node = node("source_capability", cap.capability_id, cap.capability_id)
    raw = node("raw_evidence", "e" * 64, "d" * 64)
    store.put_node(cap_node)
    store.put_node(raw)
    store.put_edge(produced_by(cap_node, raw, **changes))
    with pytest.raises(ValueError, match=message):
        store.put_admission(
            event_id="e" * 64,
            capability_version_id=cap.capability_id,
            raw_node_id=raw.node_id,
            run_id="run-1",
            admitted_at=NOW,
            purpose="factual_world_state",
        )


def test_ambiguous_production_edges_are_not_admitted(tmp_path):
    store = ControlPlaneStore(tmp_path / "control.sqlite3")
    cap = capability()
    cap_node = node("source_capability", cap.capability_id, cap.capability_id)
    raw = node("raw_evidence", "e" * 64, "d" * 64)
    store.put_node(cap_node)
    store.put_node(raw)
    store.put_edge(produced_by(cap_node, raw))
    store.put_edge(produced_by(cap_node, raw, transform_id="gateway-v2"))
    assert store.provenance_binding(
        cap.capability_id, raw.node_id, run_id="run-1", event_id="e" * 64
    ) is None
    with pytest.raises(ValueError, match="ambiguous"):
        store.put_admission(
            event_id="e" * 64,
            capability_version_id=cap.capability_id,
            raw_node_id=raw.node_id,
            run_id="run-1",
            admitted_at=NOW,
            purpose="factual_world_state",
        )


def test_admission_cannot_precede_its_provenance(tmp_path):
    store = ControlPlaneStore(tmp_path / "control.sqlite3")
    cap = capability()
    store.put_capability(cap)
    cap_node = node("source_capability", cap.capability_id, cap.capability_id, NOW + 1)
    raw = node("raw_evidence", "e" * 64, "d" * 64, NOW)
    store.put_node(cap_node)
    store.put_node(raw)
    store.put_edge(produced_by(cap_node, raw))
    with pytest.raises(ValueError, match="precede"):
        store.put_admission(
            event_id="e" * 64,
            capability_version_id=cap.capability_id,
            raw_node_id=raw.node_id,
            run_id="run-1",
            admitted_at=NOW,
            purpose="factual_world_state",
        )


def test_invalidation_is_append_only_recursive_and_not_retroactive(tmp_path):
    store = ControlPlaneStore(tmp_path / "control.sqlite3")
    upstream = node("source_capability", "cap", "a" * 64)
    raw = node("raw_evidence", "raw", "b" * 64)
    trial = node("trial", "trial", "c" * 64)
    for item in (upstream, raw, trial):
        store.put_node(item)
    store.put_edge(ProvenanceEdge.build(
        kind="produced_by",
        source_node_id=upstream.node_id,
        target_node_id=raw.node_id,
        run_id="run-1",
        created_at=NOW,
        transform_id="gateway-v1",
        evidence_hashes=("a" * 64,),
    ))
    store.put_edge(ProvenanceEdge.build(
        kind="tests",
        source_node_id=raw.node_id,
        target_node_id=trial.node_id,
        run_id="run-1",
        created_at=NOW,
        transform_id="trial-v1",
        evidence_hashes=("b" * 64,),
    ))

    closure = store.invalidate(upstream.node_id, reason="source withdrawn", run_id="retract-1", as_of=NOW + 50)
    assert closure == (upstream.node_id, raw.node_id, trial.node_id)
    assert not store.invalidated(upstream.node_id, as_of=NOW + 49)
    assert store.invalidated(upstream.node_id, as_of=NOW + 50)
    assert store.invalidated(raw.node_id, as_of=NOW + 50)
    assert store.invalidated(trial.node_id, as_of=NOW + 50)

    later = node("trial", "later", "d" * 64)
    reopened = ControlPlaneStore(store.path)
    reopened.put_node(later)
    reopened.put_edge(ProvenanceEdge.build(
        kind="tests",
        source_node_id=raw.node_id,
        target_node_id=later.node_id,
        run_id="run-2",
        created_at=NOW + 60,
        transform_id="trial-v2",
        evidence_hashes=("d" * 64,),
    ))
    assert reopened.invalidated(later.node_id, as_of=NOW + 50)

    assert reopened.invalidated(trial.node_id, as_of=NOW + 50)
    with pytest.raises(ValueError, match="unknown provenance node"):
        reopened.invalidate("9" * 64, reason="bad", run_id="bad", as_of=NOW)


def test_control_store_fails_closed_on_a_partial_provenance_edge(tmp_path):
    path = tmp_path / "control.sqlite3"
    store = ControlPlaneStore(path)
    cap_node = node("source_capability", "cap", "a" * 64)
    raw_node = node("raw_evidence", "raw", "b" * 64)
    store.put_node(cap_node)
    store.put_node(raw_node)
    edge = ProvenanceEdge.build(
        kind="produced_by",
        source_node_id=cap_node.node_id,
        target_node_id="f" * 64,
        run_id="run-1",
        created_at=NOW,
        transform_id="gateway-v1",
        evidence_hashes=("a" * 64,),
    )
    import hashlib
    import json
    import sqlite3

    body = json.dumps(
        {
            "edge_id": edge.edge_id,
            "kind": edge.kind,
            "source_node_id": edge.source_node_id,
            "target_node_id": edge.target_node_id,
            "run_id": edge.run_id,
            "created_at": edge.created_at,
            "transform_id": edge.transform_id,
            "evidence_hashes": list(edge.evidence_hashes),
            "code_hash": edge.code_hash,
            "config_hash": edge.config_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
    )

    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO control_provenance_edges"
            "(edge_id,source_node_id,target_node_id,as_of,body,digest) "
            "VALUES (?,?,?,?,?,?)",
            (edge.edge_id, edge.source_node_id, "f" * 64, NOW, body,
             hashlib.sha256(body.encode()).hexdigest()),
        )
    with pytest.raises(ValueError, match="endpoint|missing"):
        ControlPlaneStore(path)


def test_second_store_sees_new_provenance_without_restart(tmp_path):
    path = tmp_path / "control.sqlite3"
    first = ControlPlaneStore(path)
    second = ControlPlaneStore(path)
    cap_node = node("source_capability", "cap", "a" * 64)
    raw_node = node("raw_evidence", "e" * 64, "b" * 64)
    first.put_node(cap_node)
    first.put_node(raw_node)
    first.put_edge(produced_by(cap_node, raw_node))

    assert second.node(cap_node.node_id) == cap_node
    assert second.node(raw_node.node_id) == raw_node
    assert second.descendants(cap_node.node_id) == (raw_node.node_id,)
    first.invalidate(cap_node.node_id, reason="withdrawn", run_id="retract", as_of=NOW)
    assert second.invalidated(raw_node.node_id, as_of=NOW)


def test_graph_write_loads_committed_external_nodes_before_validating(tmp_path):
    path = tmp_path / "control.sqlite3"
    first = ControlPlaneStore(path)
    second = ControlPlaneStore(path)
    external = node("raw_evidence", "external", "c" * 64)
    local = node("raw_evidence", "local", "d" * 64)
    first.put_node(external)
    second.put_node(local)
    assert second.node(external.node_id) == external
    assert second.node(local.node_id) == local


def test_graph_write_checks_the_database_not_a_stale_local_dag(tmp_path):
    path = tmp_path / "control.sqlite3"
    first = ControlPlaneStore(path)
    cap_node = node("source_capability", "cap", "a" * 64)
    raw_node = node("raw_evidence", "raw", "b" * 64)
    first.put_node(cap_node)
    first.put_node(raw_node)

    second = ControlPlaneStore(path)
    second._dag = ProvenanceDAG()
    second._generation = first._generation
    edge = produced_by(cap_node, raw_node)
    assert second.put_edge(edge) == edge.edge_id
    assert second.node(cap_node.node_id) == cap_node

    third = ControlPlaneStore(path)
    third._dag = ProvenanceDAG()
    third._generation = second._generation
    backwards = ProvenanceEdge.build(
        kind="depends_on",
        source_node_id=raw_node.node_id,
        target_node_id=cap_node.node_id,
        run_id="run-1",
        created_at=NOW,
        transform_id="bad-v1",
        evidence_hashes=("c" * 64,),
    )
    with pytest.raises(ValueError, match="cycle"):
        third.put_edge(backwards)


def test_concurrent_cycle_attempts_keep_the_journal_loadable(tmp_path):
    path = tmp_path / "control.sqlite3"
    seed = ControlPlaneStore(path)
    left = node("hypothesis", "left", "a" * 64)
    right = node("trial", "right", "b" * 64)
    seed.put_node(left)
    seed.put_node(right)
    first = ControlPlaneStore(path)
    second = ControlPlaneStore(path)
    barrier = threading.Barrier(2)
    outcomes = []

    def add(store, source, target, char):
        edge = ProvenanceEdge.build(
            kind="depends_on",
            source_node_id=source.node_id,
            target_node_id=target.node_id,
            run_id="race",
            created_at=NOW,
            transform_id="race-v1",
            evidence_hashes=(char * 64,),
        )
        barrier.wait()
        try:
            store.put_edge(edge)
            outcomes.append("accepted")
        except ControlPlaneError:
            outcomes.append("rejected")

    threads = [
        threading.Thread(target=add, args=(first, left, right, "c")),
        threading.Thread(target=add, args=(second, right, left, "d")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert sorted(outcomes) == ["accepted", "rejected"]
    reopened = ControlPlaneStore(path)
    assert len(reopened.descendants(left.node_id)) + len(reopened.descendants(right.node_id)) == 1


def test_graph_write_lock_failure_is_a_control_plane_error(tmp_path, monkeypatch):
    store = ControlPlaneStore(tmp_path / "control.sqlite3")
    item = node("raw_evidence", "locked", "a" * 64)

    def unavailable(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(
        "icarus_engine.omnivision.control_store.sqlite3.connect", unavailable
    )
    with pytest.raises(ControlPlaneError, match="unavailable"):
        store.put_node(item)


def test_concurrent_duplicate_admissions_are_serialized_and_idempotent(tmp_path):
    path = tmp_path / "control.sqlite3"
    seed = ControlPlaneStore(path)
    cap = capability()
    seed.put_capability(cap)
    event_id = "e" * 64
    cap_node = node("source_capability", cap.capability_id, cap.capability_id)
    raw_node = node("raw_evidence", event_id, "b" * 64)
    seed.put_node(cap_node)
    seed.put_node(raw_node)
    seed.put_edge(produced_by(cap_node, raw_node))
    first = ControlPlaneStore(path)
    second = ControlPlaneStore(path)
    barrier = threading.Barrier(2)
    outcomes = []

    def admit(store):
        barrier.wait()
        try:
            outcomes.append(store.put_admission(
                event_id=event_id,
                capability_version_id=cap.capability_id,
                raw_node_id=raw_node.node_id,
                run_id="run-1",
                admitted_at=NOW,
                purpose="factual_world_state",
            ))
        except ControlPlaneError as error:
            outcomes.append(error)

    threads = [
        threading.Thread(target=admit, args=(first,)),
        threading.Thread(target=admit, args=(second,)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert all(isinstance(item, str) for item in outcomes)
    assert len(outcomes) == 2
    assert len(set(outcomes)) == 1
    assert ControlPlaneStore(path).admission_for_event(event_id, as_of=NOW) is not None


def test_trial_lineage_can_be_repaired_after_a_partial_write(tmp_path, monkeypatch):
    store = ControlPlaneStore(tmp_path / "control.sqlite3")
    item = trial()
    original = store.put_node
    calls = []

    def fail_once(node):
        if not calls:
            calls.append(True)
            raise RuntimeError("simulated graph write failure")
        return original(node)

    monkeypatch.setattr(store, "put_node", fail_once)
    with pytest.raises(RuntimeError, match="simulated"):
        store.put_trial(item)
    assert store.trial(item.trial_id) == item
    store.repair_trial_lineage(item.trial_id)
    trial_node = ProvenanceNode.build(
        kind="trial",
        external_id=item.trial_id,
        as_of=item.decision_at,
        content_hash=item.trial_id,
        metadata=(
            ("hypothesis_family_id", item.hypothesis_family_id),
            ("status", item.status),
            ("dataset_snapshot_count", "1"),
        ),
    )
    assert store.node(trial_node.node_id) == trial_node


def test_control_store_rejects_tampered_persisted_payload(tmp_path):
    path = tmp_path / "control.sqlite3"
    store = ControlPlaneStore(path)
    item = node("source_capability", "cap", "a" * 64)
    store.put_node(item)
    import sqlite3

    with sqlite3.connect(path) as connection:
        connection.execute("DROP TRIGGER control_provenance_nodes_no_update")
        connection.execute(
            "UPDATE control_provenance_nodes SET body='{\"kind\":\"trial\"}' WHERE node_id=?",
            (item.node_id,),
        )
    # A corrupt journal must fail closed rather than silently omit provenance.
    with pytest.raises(ValueError, match="corrupt|digest|invalid"):
        ControlPlaneStore(path)
