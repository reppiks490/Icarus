"""Deterministic, scoped, resumable mission runner for registered adapters."""
from __future__ import annotations

import hashlib
from typing import Any, Mapping
from .contracts import Grant, ScopeDenied, normalize_workflow, resolve, strict_json
from .journal import OperationJournal
from .adapters import AdapterError, UncertainExternalEffect, HttpApplicationAdapter


class OutcomeUnknown(RuntimeError):
    pass


class OperationFailure(RuntimeError):
    pass


class WorkflowRunner:
    def __init__(self,journal:OperationJournal,adapter:HttpApplicationAdapter,grant:Grant):
        self.journal=journal
        self.adapter=adapter
        self.grant=grant

    def mission_signature(self,workflow:Mapping[str,Any],inputs:Mapping[str,Any])->str:
        material={"workflow":normalize_workflow(workflow),"inputs":dict(inputs),"adapter":self.adapter.name,"grant_id":self.grant.grant_id}
        return hashlib.sha256(strict_json(material).encode()).hexdigest()

    def run(self,mission_id:str,workflow:Mapping[str,Any],inputs:Mapping[str,Any])->dict:
        program=normalize_workflow(workflow)
        if not isinstance(inputs,Mapping):raise ValueError("inputs must be an object")
        strict_json(dict(inputs))
        if len(program["steps"])>self.grant.max_steps:
            raise ScopeDenied("step budget exceeded")
        # Preflight all requested authority before the first mutation.
        for step in program["steps"]:
            capability=step["capability"]
            operation=self.adapter.manifest["operations"].get(capability)
            if operation is None:raise ScopeDenied("no adapter binding for capability")
            self.grant.authorize(capability,self.adapter.base_url,mutation=operation["method"]!="GET")
        signature=self.mission_signature(program,inputs)
        self.journal.start_mission(mission_id,signature)
        outputs={}
        for entry in program["steps"]:
            sid,cap=entry["id"],entry["capability"]
            args=resolve(entry["args"],inputs,outputs)
            existing=self.journal.get_step(mission_id,sid)
            if existing:
                if existing["capability"]!=cap or existing["adapter"]!=self.adapter.name or existing["args"]!=args:
                    raise ValueError("step parameters changed during resume")
                if existing["state"]=="succeeded":
                    outputs[sid]=existing["result"]
                    continue
                if existing["state"]=="failed":
                    raise OperationFailure("prior step failed; repair in a new versioned mission")
                if existing["state"]=="outcome_unknown":
                    raise OutcomeUnknown("prior external effect remains unresolved")
                if existing["state"]=="running":
                    try:
                        reconciled = (self.adapter.invoke(cap, args, existing["operation_id"])
                            if self.adapter.manifest["operations"][cap]["method"] == "GET"
                            else self.adapter.reconcile(existing["operation_id"]))
                    except (AdapterError,UncertainExternalEffect) as exc:
                        self.journal.mark_unknown(mission_id,sid)
                        raise OutcomeUnknown("reconciliation failed") from exc
                    if reconciled is None:
                        self.journal.mark_unknown(mission_id,sid)
                        raise OutcomeUnknown("no durable receipt for interrupted operation")
                    self.journal.finish_step(mission_id,sid,"succeeded",reconciled)
                    outputs[sid]=reconciled
                    continue
            operation_id=hashlib.sha256((mission_id+"/"+sid+"/"+signature).encode()).hexdigest()
            self.journal.start_step(mission_id,sid,cap,self.adapter.name,operation_id,args)
            try:
                outcome=self.adapter.invoke(cap,args,operation_id)
            except AdapterError as exc:
                self.journal.finish_step(mission_id,sid,"failed",{"reason":str(exc)})
                raise OperationFailure("adapter step failed: "+sid+": "+str(exc)) from exc
            except UncertainExternalEffect as exc:
                self.journal.mark_unknown(mission_id,sid)
                raise OutcomeUnknown("external effect not verified") from exc
            self.journal.finish_step(mission_id,sid,"succeeded",outcome)
            outputs[sid]=outcome
        return {"state":"succeeded","mission_id":mission_id,"adapter":self.adapter.name,"workflow":program["name"],"outputs":outputs,
                "execution_authorized":False,"production_decision_authorized":False}
