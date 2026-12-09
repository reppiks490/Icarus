"""Behavioral contract for the isolated ICARUS Operational Arsenal slice."""
import json
import threading
from datetime import datetime, timedelta, timezone

import pytest

from icarus_operational_arsenal.contracts import Grant, normalize_workflow, ScopeDenied
from icarus_operational_arsenal.journal import OperationJournal
from icarus_operational_arsenal.fixture_app import make_fixture_server
from icarus_operational_arsenal.adapters import HttpApplicationAdapter
from icarus_operational_arsenal.runner import WorkflowRunner, OutcomeUnknown, OperationFailure
from icarus_operational_arsenal.skills import SkillRegistry


def grant(endpoint, *caps):
    return Grant(grant_id="local-test", allowed_capabilities=frozenset(caps),
                 allowed_resource=endpoint, expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),
                 max_steps=10, allow_mutation=True)


@pytest.fixture
def app(tmp_path):
    server = make_fixture_server(tmp_path / "fixture.sqlite", api_key="test-only-key")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


@pytest.fixture
def manifest():
    return {"schema_version":"icarus-app-adapter-v1", "adapter_id":"owned-fixture", "version":"2.0.0", "operations":{
        "project.create":{"method":"POST","path":"/v1/projects"},
        "artifact.upload":{"method":"POST","path":"/v1/projects/{project_id}/artifact"},
        "job.run":{"method":"POST","path":"/v2/jobs"},
        "artifact.get":{"method":"GET","path":"/v2/jobs/{job_id}/artifact"}
    }}


@pytest.fixture
def workflow():
    return {"schema_version":"icarus-operational-workflow-v1","name":"build-file", "steps":[
       {"id":"create","capability":"project.create", "args":{"name":{"$input":"project_name"}}},
       {"id":"upload","capability":"artifact.upload", "args":{"project_id":{"$step":"create","field":"project_id"},"content":{"$input":"content"}}},
       {"id":"run","capability":"job.run", "args":{"project_id":{"$step":"create","field":"project_id"}}},
       {"id":"get","capability":"artifact.get", "args":{"job_id":{"$step":"run","field":"job_id"}}}
    ]}


def test_scope_denial_prevents_mutation(app, manifest, workflow, tmp_path):
    g=grant(app,"project.create")
    worker=WorkflowRunner(OperationJournal(tmp_path/"j.sqlite"),HttpApplicationAdapter(app,"test-only-key", manifest),g)
    with pytest.raises(ScopeDenied):
        worker.run("mission-1",workflow,{"project_name":"A", "content":"red"})
    assert worker.journal.list_steps("mission-1") == []


def test_reject_expired_grant_and_overbroad_resource(app):
    expired=Grant("expired",frozenset({"project.create"}),app,"2000-01-01T00:00:00+00:00",10,True)
    with pytest.raises(ScopeDenied):expired.authorize("project.create",app,mutation=True)
    with pytest.raises(ScopeDenied):grant(app,"project.create").authorize("project.create","http://127.0.0.1:9998",mutation=True)


def test_reject_future_step_reference(workflow):
    workflow["steps"][0]["args"]["name"]={"$step":"run","field":"job_id"}
    with pytest.raises(ValueError,match="earlier"):
        normalize_workflow(workflow)


def test_reject_duplicate_ids_and_non_data_expressions(workflow):
    workflow["steps"][1]["id"]="create"
    with pytest.raises(ValueError,match="duplicate"):
        normalize_workflow(workflow)
    workflow["steps"][1]["id"]="upload"
    workflow["steps"][2]["args"]["shell"]={"$eval":"os.system"}
    with pytest.raises(ValueError):normalize_workflow(workflow)


def test_end_to_end_mutates_owned_application_and_resumes(app,manifest,workflow,tmp_path):
    journal=OperationJournal(tmp_path/"ops.sqlite")
    w=WorkflowRunner(journal,HttpApplicationAdapter(app,"test-only-key",manifest),grant(app,*manifest["operations"]))
    first=w.run("mission-2",workflow,{"project_name":"Actual Project","content":"hello Icarus"})
    assert first["state"]=="succeeded"
    assert first["outputs"]["get"]["content"]=="HELLO ICARUS"
    assert first["outputs"]["create"]["project_id"]
    assert len(journal.list_steps("mission-2"))==4
    # Re-running a completed mission must not create a second project or job.
    assert w.run("mission-2",workflow,{"project_name":"Actual Project","content":"hello Icarus"})==first
    assert journal.list_steps("mission-2")[0]["attempts"]==1
    with pytest.raises(ValueError,match="different"):
        w.run("mission-2",workflow,{"project_name":"Changed","content":"hello Icarus"})


def test_repair_wrong_endpoint_and_qualify_reusable_skill(app,manifest,workflow,tmp_path):
    broken=json.loads(json.dumps(manifest));broken["version"]="1.0.0"
    broken["operations"]["job.run"]["path"]="/v1/jobs"
    journal=OperationJournal(tmp_path/"ops.sqlite")
    with pytest.raises(OperationFailure):
        WorkflowRunner(journal,HttpApplicationAdapter(app,"test-only-key",broken),grant(app,*manifest["operations"])).run("repair-attempt",workflow,{"project_name":"Fix","content":"before"})
    assert journal.list_steps("repair-attempt")[-1]["state"]=="failed"
    # Changed adapter version creates a separate mission; passed workflow is then reusable.
    runner=WorkflowRunner(journal,HttpApplicationAdapter(app,"test-only-key",manifest),grant(app,*manifest["operations"]))
    a=runner.run("qualified-a",workflow,{"project_name":"Fix","content":"first"})
    b=runner.run("qualified-b",workflow,{"project_name":"Fix two","content":"second"})
    assert a["outputs"]["get"]["content"]=="FIRST"
    assert b["outputs"]["get"]["content"]=="SECOND"
    skills=SkillRegistry(tmp_path/"skills")
    published=skills.qualify("fixture-transform",workflow,manifest,[a,b])
    assert published["state"]=="qualified"
    assert len(published["verification_missions"])==2
    assert skills.get("fixture-transform")["workflow"]["name"]=="build-file"


def test_crashed_inflight_step_without_reconciliation_is_unknown(app,manifest,workflow,tmp_path):
    journal=OperationJournal(tmp_path/"ops.sqlite")
    worker=WorkflowRunner(journal,HttpApplicationAdapter(app,"test-only-key",manifest),grant(app,*manifest["operations"]))
    # Simulate an interrupted mutation after the outgoing request may have happened.
    normalized=normalize_workflow(workflow)
    signature=worker.mission_signature(normalized,{"project_name":"P","content":"x"})
    journal.start_mission("crash",signature)
    journal.start_step("crash","create", "project.create", "owned-fixture@2.0.0", "crash:create", {"name":"P"})
    with pytest.raises(OutcomeUnknown):
        worker.run("crash",workflow,{"project_name":"P","content":"x"})
    assert journal.list_steps("crash")[0]["state"]=="outcome_unknown"


def test_remote_cannot_redirect_to_untrusted_target(app,manifest,workflow,tmp_path):
    with pytest.raises(ValueError,match="loopback"):
        HttpApplicationAdapter("https://example.com","key",manifest)
    hostile=json.loads(json.dumps(manifest))
    hostile["operations"]["job.run"]["path"]="https://elsewhere.invalid/evil"
    with pytest.raises(ValueError,match="relative"):
        HttpApplicationAdapter(app,"test-only-key",hostile)


def test_read_only_grant_refuses_side_effects(app, manifest, workflow, tmp_path):
    g=Grant("read",frozenset(manifest["operations"]),app,(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),10,False)
    with pytest.raises(ScopeDenied):
        WorkflowRunner(OperationJournal(tmp_path/"ops.sqlite"),HttpApplicationAdapter(app,"test-only-key",manifest),g).run("not-allowed",workflow,{"project_name":"no", "content":"no"})


def test_result_provenance_includes_adapter_version(app,manifest,workflow,tmp_path):
    runner=WorkflowRunner(OperationJournal(tmp_path/"ops.sqlite"),HttpApplicationAdapter(app,"test-only-key",manifest),grant(app,*manifest["operations"]))
    result=runner.run("provenance",workflow,{"project_name":"V","content":"source"})
    assert result["adapter"]=="owned-fixture@2.0.0"
    assert result["mission_id"]=="provenance"
    assert result["outputs"]["get"]["content"]=="SOURCE"


def test_interrupted_read_only_step_may_be_replayed_safely(app,manifest,workflow,tmp_path):
    from icarus_operational_arsenal.contracts import resolve
    journal=OperationJournal(tmp_path/"read-recovery.sqlite")
    adapter=HttpApplicationAdapter(app,"test-only-key",manifest)
    worker=WorkflowRunner(journal,adapter,grant(app,*manifest["operations"]))
    inputs={"project_name":"R","content":"recover"}
    program=normalize_workflow(workflow)
    signature=worker.mission_signature(program,inputs)
    journal.start_mission("readonly-crash",signature)
    outputs={}
    for item in program["steps"][:3]:
        args=resolve(item["args"],inputs,outputs)
        op_id="recovery-"+item["id"]
        journal.start_step("readonly-crash",item["id"],item["capability"],adapter.name,op_id,args)
        result=adapter.invoke(item["capability"],args,op_id)
        journal.finish_step("readonly-crash",item["id"],"succeeded",result)
        outputs[item["id"]]=result
    get_item=program["steps"][3]
    get_args=resolve(get_item["args"],inputs,outputs)
    journal.start_step("readonly-crash","get","artifact.get",adapter.name,"read-1",get_args)
    result=worker.run("readonly-crash",workflow,inputs)
    assert result["outputs"]["get"]["content"]=="RECOVER"
    assert journal.get_step("readonly-crash","get")["state"]=="succeeded"
