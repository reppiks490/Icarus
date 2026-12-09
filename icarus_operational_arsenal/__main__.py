"""Offline demonstration: real application mutation, repair, and skill qualification.

Usage: python -m icarus_operational_arsenal demo --state-dir /tmp/arsenal-demo
"""
from __future__ import annotations
import argparse
import json
import tempfile
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path
from .adapters import HttpApplicationAdapter
from .contracts import Grant
from .fixture_app import make_fixture_server
from .journal import OperationJournal
from .runner import OperationFailure, WorkflowRunner
from .skills import SkillRegistry


def manifest(version="2.0.0",job_path="/v2/jobs"):
    return {"schema_version":"icarus-app-adapter-v1","adapter_id":"owned-fixture","version":version,
        "operations":{"project.create":{"method":"POST","path":"/v1/projects"},
        "artifact.upload":{"method":"POST","path":"/v1/projects/{project_id}/artifact"},
        "job.run":{"method":"POST","path":job_path},
        "artifact.get":{"method":"GET","path":"/v2/jobs/{job_id}/artifact"}}}


def workflow():
    return {"schema_version":"icarus-operational-workflow-v1","name":"fixture-transform","steps":[
        {"id":"project","capability":"project.create","args":{"name":{"$input":"name"}}},
        {"id":"upload","capability":"artifact.upload","args":{"project_id":{"$step":"project","field":"project_id"},"content":{"$input":"content"}}},
        {"id":"job","capability":"job.run","args":{"project_id":{"$step":"project","field":"project_id"}}},
        {"id":"output","capability":"artifact.get","args":{"job_id":{"$step":"job","field":"job_id"}}}]}


def run_demo(root:Path):
    root.mkdir(parents=True,exist_ok=True)
    server=make_fixture_server(root/"application.sqlite",api_key="ephemeral-owned-demo-key")
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    endpoint=f"http://127.0.0.1:{server.server_port}"
    scope=Grant("local-demo",frozenset(manifest()["operations"]),endpoint,
        (datetime.now(timezone.utc)+timedelta(minutes=10)).isoformat(),10,True)
    journal=OperationJournal(root/"missions.sqlite")
    program=workflow()
    try:
        broken=WorkflowRunner(journal,HttpApplicationAdapter(endpoint,"ephemeral-owned-demo-key",manifest("1.0.0","/v1/jobs")),scope)
        failure="unexpected_success"
        try:broken.run("demo-broken",program,{"name":"Initial project","content":"before"})
        except OperationFailure:failure="expected_failure"
        repaired=WorkflowRunner(journal,HttpApplicationAdapter(endpoint,"ephemeral-owned-demo-key",manifest()),scope)
        first=repaired.run("demo-qualified-a",program,{"name":"Project Alpha","content":"Icarus Alpha"})
        second=repaired.run("demo-qualified-b",program,{"name":"Project Bravo","content":"Icarus Bravo"})
        registry=SkillRegistry(root/"skills")
        qualified=registry.qualify("fixture-transform",program,manifest(),[first,second])
        return {"schema_version":"icarus-operational-demo-v1","first_attempt":failure,
                "first_output":first["outputs"]["output"]["content"],
                "second_output":second["outputs"]["output"]["content"],
                "qualified_skill":qualified["name"],"qualification_state":qualified["state"],
                "tests_only":True,"execution_authorized":False,"production_decision_authorized":False}
    finally:
        journal.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=4)


def main(argv=None):
    parser=argparse.ArgumentParser(description="ICARUS Operational Arsenal offline slice")
    commands=parser.add_subparsers(dest="command",required=True)
    demo=commands.add_parser("demo",help="run an owned local application repair/qualification demo")
    demo.add_argument("--state-dir",required=True)
    args=parser.parse_args(argv)
    if args.command=="demo":
        receipt=run_demo(Path(args.state_dir))
        print(json.dumps(receipt,sort_keys=True))
        return 0 if receipt["first_attempt"]=="expected_failure" and receipt["qualification_state"]=="qualified" else 1
    return 2


if __name__=="__main__":
    raise SystemExit(main())
