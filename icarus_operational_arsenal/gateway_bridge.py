"""Bounded client for ICARUS's authenticated /v1/work command contract.

This is an optional *development* transport. Collaboration state is not an
operation grant: WorkflowRunner still enforces the separate resource scope.
No Plant admin token, broker API, or production runtime is accessed here.
"""
from __future__ import annotations
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Mapping
from .adapters import NoRedirect
from .contracts import strict_json
from .runner import WorkflowRunner

WORK_ID=re.compile(r"^[a-f0-9]{64}$")


class GatewayBridgeError(RuntimeError):
    pass


class CommandGatewayClient:
    def __init__(self,base_url:str,bearer_token:str):
        parsed=urllib.parse.urlsplit(base_url)
        if parsed.scheme!="http" or parsed.hostname!="127.0.0.1" or not parsed.port or parsed.path not in ("","/") or parsed.query or parsed.fragment or parsed.username or parsed.password:
            raise ValueError("gateway address must be a loopback http://127.0.0.1:PORT endpoint")
        if not isinstance(bearer_token,str) or not bearer_token.strip():
            raise ValueError("authenticated command token required")
        self.base_url=base_url.rstrip("/")
        self._bearer=bearer_token
        self._opener=urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def _request(self,method:str,path:str,body:Mapping[str,Any]|None=None)->dict:
        if not path.startswith("/v1/") or ".." in path or "?" in path or "#" in path or "//" in path:
            raise ValueError("invalid gateway route")
        data=strict_json(dict(body),max_bytes=30*1024).encode() if body is not None else None
        headers={"Authorization":"Bearer "+self._bearer,"Accept":"application/json"}
        if data is not None:headers["Content-Type"]="application/json"
        req=urllib.request.Request(self.base_url+path,data=data,headers=headers,method=method)
        try:
            with self._opener.open(req,timeout=5) as response:
                payload=json.load(response)
        except urllib.error.HTTPError as exc:
            raise GatewayBridgeError("command gateway rejected request (HTTP "+str(exc.code)+")") from exc
        except (urllib.error.URLError,TimeoutError,OSError) as exc:
            raise GatewayBridgeError("command gateway transport unavailable") from exc
        except (ValueError,UnicodeDecodeError,TypeError) as exc:
            raise GatewayBridgeError("command gateway invalid JSON response") from exc
        if not isinstance(payload,dict):raise GatewayBridgeError("command gateway response must be an object")
        return payload

    def identity(self)->dict:
        identity=self._request("GET","/v1/identity")
        if not isinstance(identity.get("principal_id"),str) or not identity["principal_id"]:
            raise GatewayBridgeError("command identity not bound")
        return identity

    def create_work(self,target_principal:str,idempotency_key:str,objective:str)->dict:
        if not isinstance(target_principal,str) or not 1<=len(target_principal)<=64:
            raise ValueError("invalid worker principal")
        if not isinstance(idempotency_key,str) or not 1<=len(idempotency_key)<=128:
            raise ValueError("invalid work idempotency key")
        if not isinstance(objective,str) or not 1<=len(objective.strip())<=2000:
            raise ValueError("invalid work objective")
        out=self._request("POST","/v1/work",{
            "target_kind":"principal","target_id":target_principal,"work_kind":"delegation",
            "idempotency_key":idempotency_key,"objective":objective,
            "priority":0,"constraints":{"operational_adapter_version":"icarus-operational-gateway-bridge-v1", "trading_execution_authorized":False},
            "required_capabilities":[],"reviewer_principals":[]})
        return self._work(out)

    @staticmethod
    def _work(response:dict)->dict:
        item=response.get("work")
        if not isinstance(item,dict) or not isinstance(item.get("work_id"),str) or not WORK_ID.fullmatch(item["work_id"]):
            raise GatewayBridgeError("work identity missing or invalid")
        if item.get("state") not in {"OPEN","ACCEPTED","IN_PROGRESS","PARTIAL","COMPLETED","FAILED","REJECTED","EXPIRED","CANCELLED"}:
            raise GatewayBridgeError("work state missing or invalid")
        if not isinstance(item.get("head_event_id"),str) or not item["head_event_id"]:
            raise GatewayBridgeError("work head missing")
        return item

    def get_work(self,work_id:str)->dict:
        if not WORK_ID.fullmatch(work_id):raise ValueError("invalid work ID")
        return self._work(self._request("GET","/v1/work/"+work_id))

    def transition(self,work:dict,transition:str,*,result:dict|None=None)->dict:
        if transition not in {"accepted","started","completed"}:
            raise ValueError("unsupported operation bridge transition")
        work_id=work.get("work_id")
        if not isinstance(work_id,str) or not WORK_ID.fullmatch(work_id):raise ValueError("invalid work ID")
        if not isinstance(work.get("head_event_id"),str) or not work["head_event_id"]:
            raise ValueError("invalid head event ID")
        data={}
        if transition=="completed":
            if not isinstance(result,dict):raise ValueError("completion requires result")
            data={"result":result,"unresolved_challenge_ids":[]}
        out=self._request("POST","/v1/work/"+work_id+"/transitions",{
            "transition":transition,
            "operation_id":"arsenal-"+work_id[:24]+"-"+transition,
            "expected_head_event_id":work["head_event_id"],"data":data})
        if out.get("result",{}).get("applied") is not True:
            raise GatewayBridgeError("gateway did not apply work transition")
        return self._work(out)


class OperationalWorkBridge:
    """Create/accept/start/execute/complete a real Icarus v1 work item.

    If the gateway is unavailable or the local effect is uncertain, do not
    claim completed work. Another invocation may resume from the same work ID.
    """
    def __init__(self,author:CommandGatewayClient,worker:CommandGatewayClient,runner:WorkflowRunner):
        self.author=author
        self.worker=worker
        self.runner=runner

    def run(self,idempotency_key:str,workflow:Mapping[str,Any],inputs:Mapping[str,Any],*,objective:str="Run a scoped operational development workflow") -> dict:
        owner=self.author.identity()["principal_id"]
        principal=self.worker.identity()["principal_id"]
        if owner==principal:
            raise GatewayBridgeError("requester and worker must have different authenticated identities")
        work=self.author.create_work(principal,idempotency_key,objective)
        wid=work["work_id"]
        if work.get("target_id")!=principal or work.get("work_kind")!="delegation":
            raise GatewayBridgeError("work is not bound to the expected operational worker")
        current=self.worker.get_work(wid)
        if current["state"]=="OPEN":
            current=self.worker.transition(current,"accepted")
        if current["state"]=="ACCEPTED":
            current=self.worker.transition(current,"started")
        if current["state"] not in {"IN_PROGRESS","COMPLETED"}:
            raise GatewayBridgeError("work cannot be executed in the current state")
        result=self.runner.run(wid,workflow,inputs)
        if current["state"]!="COMPLETED":
            digest=hashlib.sha256(strict_json(result).encode()).hexdigest()
            result_record={"operation_status":"succeeded","operation_digest":digest,"adapter":result["adapter"],
                "workflow":result["workflow"],"mission_id":wid,"execution_authorized":False,"production_decision_authorized":False}
            current=self.worker.transition(current,"completed",result=result_record)
        current=self.worker.get_work(wid)
        if current["state"]!="COMPLETED":raise GatewayBridgeError("work completion not confirmed")
        return {"work_id":wid,"gateway_work_state":current["state"],"operation":result,
                "execution_authorized":False,"production_decision_authorized":False}
