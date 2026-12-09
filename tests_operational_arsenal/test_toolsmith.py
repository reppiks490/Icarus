"""Executable declarative adapters compiled from explicit, bounded interface definitions."""
import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from icarus_operational_arsenal.toolsmith import compile_openapi_adapter, publish_candidate_manifest
from icarus_operational_arsenal.adapters import HttpApplicationAdapter
from icarus_operational_arsenal.contracts import Grant
from icarus_operational_arsenal.fixture_app import make_fixture_server
from icarus_operational_arsenal.__main__ import workflow
from icarus_operational_arsenal.runner import WorkflowRunner
from icarus_operational_arsenal.journal import OperationJournal


def doc():
    return {"openapi":"3.0.3", "info":{"title":"Fixture Interface","version":"2.0.0"},"paths":{
      "/v1/projects":{"post":{"operationId":"project.create","responses":{"200":{"description":"OK"}}}},
      "/v1/projects/{project_id}/artifact":{"post":{"operationId":"artifact.upload","parameters":[{"name":"project_id","in":"path","required":True,"schema":{"type":"string"}}]}},
      "/v2/jobs":{"post":{"operationId":"job.run"}},
      "/v2/jobs/{job_id}/artifact":{"get":{"operationId":"artifact.get","parameters":[{"name":"job_id","in":"path","required":True,"schema":{"type":"string"}}]}}
    }}


def test_compiles_versioned_manifest_and_executes_real_created_adapter(tmp_path):
    manifest=compile_openapi_adapter(doc(),adapter_id="owned-fixture")
    assert manifest["operations"]["job.run"]=={"method":"POST","path":"/v2/jobs"}
    assert manifest["operations"]["artifact.get"]=={"method":"GET","path":"/v2/jobs/{job_id}/artifact"}
    manifest_path=publish_candidate_manifest(manifest, tmp_path/"candidate.json")
    assert json.loads(manifest_path.read_text())==manifest
    server=make_fixture_server(tmp_path/"app.sqlite",api_key="k")
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        endpoint=f"http://127.0.0.1:{server.server_port}"
        grant=Grant("toolsmith-test",frozenset(manifest["operations"]),endpoint,
                    (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),10,True)
        runner=WorkflowRunner(OperationJournal(tmp_path/"runs.sqlite"),HttpApplicationAdapter(endpoint,"k",manifest),grant)
        try:
            result=runner.run("toolsmith-created",workflow(),{"name":"Generated Adapter","content":"works for real"})
            assert result["outputs"]["output"]["content"]=="WORKS FOR REAL"
        finally:runner.journal.close()
    finally:server.shutdown();server.server_close();worker.join(timeout=3)


def test_unsupported_methods_fail_closed():
    payload=doc()
    payload["paths"]["/v2/jobs"]["delete"]={"operationId":"job.remove"}
    with pytest.raises(ValueError,match="unsupported"):
        compile_openapi_adapter(payload,"owned-fixture")


def test_duplicate_operations_cannot_shadow_prior_tool():
    payload=doc()
    payload["paths"]["/v2/jobs"]["post"]["operationId"]="project.create"
    with pytest.raises(ValueError,match="duplicate"):
        compile_openapi_adapter(payload,"owned-fixture")


def test_external_target_and_unsafe_path_are_denied():
    payload=doc()
    payload["servers"]=[{"url":"https://untrusted.example"}]
    with pytest.raises(ValueError,match="server"):
        compile_openapi_adapter(payload,"owned-fixture")
    payload=doc()
    payload["paths"]["//evil.test/route"]={"get":{"operationId":"evil.read"}}
    with pytest.raises(ValueError,match="path"):
        compile_openapi_adapter(payload,"owned-fixture")


def test_path_parameters_must_be_declared_and_required():
    payload=doc()
    payload["paths"]["/v2/jobs/{job_id}/artifact"]["get"]["parameters"][0]["required"]=False
    with pytest.raises(ValueError,match="parameter"):
        compile_openapi_adapter(payload,"owned-fixture")


def test_atomic_candidate_refuses_overwrite_of_different_manifest(tmp_path):
    path=tmp_path/"manifest.json"
    first=compile_openapi_adapter(doc(),"owned-fixture")
    assert publish_candidate_manifest(first,path)==path
    altered=doc();altered["info"]["version"]="2.0.1"
    with pytest.raises(ValueError,match="exists"):
        publish_candidate_manifest(compile_openapi_adapter(altered,"owned-fixture"),path)
    assert json.loads(path.read_text())==first
