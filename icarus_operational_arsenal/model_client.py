"""Explicit local OpenAI-compatible chat-completion model transport.

Models only propose JSON operations. They never create grants or act without
WorkflowRunner preflight. This adapter contacts ONLY configured loopback and
assumes no remote provider entitlement or billing authority.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Mapping

from .adapters import NoRedirect
from .contracts import strict_json
from .agent_loop import AgentProtocolError


class ModelTransportError(RuntimeError):
    pass


class LocalChatCompletionsBackend:
    """Decision backend for a separately started local chat-completions server."""

    def __init__(self, base_url: str, *, model: str, bearer: str | None = None, timeout_seconds: float = 8.0):
        parsed = urllib.parse.urlsplit(base_url)
        if (not isinstance(base_url,str) or parsed.scheme != "http"
                or parsed.hostname != "127.0.0.1" or not parsed.port
                or parsed.path not in ("", "/") or parsed.query or parsed.fragment
                or parsed.username or parsed.password):
            raise ValueError("model server must be exact loopback http://127.0.0.1:PORT")
        if not isinstance(model,str) or not 1 <= len(model) <= 128 or any(ord(ch)<32 for ch in model):
            raise ValueError("invalid configured model name")
        if bearer is not None and (not isinstance(bearer,str) or not bearer.strip()):
            raise ValueError("invalid model credential")
        if type(timeout_seconds) not in (float,int) or not 0.1 <= timeout_seconds <= 30:
            raise ValueError("model timeout must be 0.1..30 seconds")
        self.base_url=base_url.rstrip("/")
        self.model=model
        self._bearer=bearer
        self._timeout=timeout_seconds
        self._opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())

    def next_action(self,context:Mapping[str,Any])->Mapping[str,Any]:
        if not isinstance(context,Mapping):
            raise AgentProtocolError("model context must be a mapping")
        # Context is provided by the trusted orchestration layer, not a webpage.
        context_text=strict_json(dict(context),max_bytes=128*1024)
        prompt=("You are the decision component of a permission-scoped ICARUS worker. "
                "Produce a single pure JSON object with action run_workflow or finish, "
                "following the JSON protocol in the user context. You cannot issue credentials, "
                "expand permissions, run shell commands, or assert completion without proof. "
                "Do not include Markdown or commentary.")
        request_body={"model":self.model,"messages":[
            {"role":"system","content":prompt},
            {"role":"user","content":context_text}],
            "temperature":0,"max_tokens":4096}
        body=strict_json(request_body,max_bytes=140*1024).encode("utf-8")
        headers={"Content-Type":"application/json","Accept":"application/json"}
        if self._bearer:
            headers["Authorization"]="Bearer "+self._bearer
        req=urllib.request.Request(self.base_url+"/v1/chat/completions",data=body,headers=headers,method="POST")
        try:
            with self._opener.open(req,timeout=self._timeout) as response:
                raw=response.read(256*1024+1)
            if len(raw)>256*1024:
                raise ModelTransportError("model result exceeds byte limit")
            payload=json.loads(raw.decode("utf-8"))
            message=payload["choices"][0]["message"]
            value=message["content"]
            if not isinstance(value,str) or len(value.encode("utf-8"))>128*1024:
                raise ValueError("model answer not a bounded string")
            decision=json.loads(value)
            if not isinstance(decision,dict):
                raise ValueError("model decision not a JSON object")
            strict_json(decision,max_bytes=128*1024)
            return decision
        except (urllib.error.HTTPError,urllib.error.URLError,TimeoutError,OSError) as exc:
            raise ModelTransportError("configured local model service unavailable") from exc
        except (KeyError,IndexError,TypeError,ValueError,UnicodeError) as exc:
            raise AgentProtocolError("model service did not return a valid JSON decision") from exc
