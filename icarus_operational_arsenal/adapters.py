"""Declarative HTTP adapter with loopback binding, denied redirects, and versioned operations."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Mapping
from .contracts import CAP, strict_json

PLACEHOLDER=re.compile(r"\{([a-z][a-z0-9_]*)\}")


class AdapterError(RuntimeError):
    pass


class UncertainExternalEffect(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise AdapterError("HTTP redirect refused")


class HttpApplicationAdapter:
    def __init__(self, base_url:str, api_key:str, manifest:Mapping[str,Any]):
        url=urllib.parse.urlsplit(base_url)
        if url.scheme!="http" or url.hostname!="127.0.0.1" or not url.port or url.path not in ("","/") or url.query or url.fragment or url.username:
            raise ValueError("adapter target must be exact loopback http://127.0.0.1:PORT")
        if not api_key or not isinstance(api_key,str):
            raise ValueError("API key required")
        if not isinstance(manifest,Mapping) or set(manifest)!={"schema_version","adapter_id","version","operations"}:
            raise ValueError("invalid adapter manifest")
        if manifest["schema_version"]!="icarus-app-adapter-v1":raise ValueError("adapter manifest version unsupported")
        if not isinstance(manifest["adapter_id"],str) or not CAP.fullmatch(manifest["adapter_id"]):raise ValueError("invalid adapter identity")
        version=manifest["version"]
        if not isinstance(version,str) or not re.fullmatch(r"\d+\.\d+\.\d+",version):raise ValueError("invalid adapter version")
        operations=manifest["operations"]
        if not isinstance(operations,dict) or not operations:raise ValueError("operations must be a nonempty object")
        for name,entry in operations.items():
            if not isinstance(name,str) or not CAP.fullmatch(name) or not isinstance(entry,dict) or set(entry)!={"method","path"}:
                raise ValueError("invalid operation")
            path=entry["path"]
            if entry["method"] not in ("GET","POST") or not isinstance(path,str) or not path.startswith("/") or path.startswith("//") or ".." in path or "?" in path or "#" in path or "%" in path or "\\" in path or not re.fullmatch(r"/[A-Za-z0-9_/{}/.-]+",path):
                raise ValueError("operation paths must be simple relative routes")
            if "{" in PLACEHOLDER.sub("",path) or "}" in PLACEHOLDER.sub("",path):
                raise ValueError("invalid path placeholder")
        self.base_url=base_url.rstrip("/")
        self.api_key=api_key
        self.manifest=dict(manifest)
        self.name=manifest["adapter_id"]+"@"+version
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def _route(self, capability:str,args:Mapping[str,Any])->tuple[str,str]:
        op=self.manifest["operations"].get(capability)
        if op is None:raise AdapterError("unknown adapter operation")
        def sub(match):
            value=args.get(match.group(1))
            if not isinstance(value,str) or not value or len(value)>128 or "/" in value or "\\" in value or value in (".",".."):
                raise AdapterError("missing or invalid path parameter")
            return urllib.parse.quote(value,safe="")
        path=PLACEHOLDER.sub(sub,op["path"])
        return op["method"], self.base_url+path

    def _request(self,method:str,url:str,data:dict|None,operation_id:str|None)->dict:
        body=strict_json(data).encode() if data is not None else None
        headers={"X-ICARUS-FIXTURE-KEY":self.api_key,"Accept":"application/json"}
        if body is not None:headers["Content-Type"]="application/json"
        if operation_id is not None:headers["Idempotency-Key"]=operation_id
        req=urllib.request.Request(url,data=body,method=method,headers=headers)
        try:
            with self.opener.open(req,timeout=4) as response:
                result=json.load(response)
                if not isinstance(result,dict):raise AdapterError("unexpected response")
                return result
        except urllib.error.HTTPError as exc:
            raise AdapterError("HTTP "+str(exc.code)) from exc
        except (urllib.error.URLError,TimeoutError,ConnectionError,OSError) as exc:
            raise UncertainExternalEffect("application request outcome was not verified") from exc

    def invoke(self,capability:str,args:dict,operation_id:str):
        method,url=self._route(capability,args)
        return self._request(method,url,args if method=="POST" else None,operation_id if method=="POST" else None)

    def reconcile(self,operation_id:str):
        # In a real provider adapter, this MUST be replaced by source-specific reconciliation.
        url=self.base_url+"/v1/receipts/"+urllib.parse.quote(operation_id,safe="")
        try:
            return self._request("GET",url,None,None)
        except AdapterError as exc:
            if str(exc)=="HTTP 404":return None
            raise
