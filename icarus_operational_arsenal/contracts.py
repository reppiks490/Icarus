"""Versioned operation scopes and executable-but-data-only workflow grammar."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping
import json
import re

CAP = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
STEP = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
MAX_STEPS = 64
MAX_DOCUMENT_BYTES = 65536


class ScopeDenied(PermissionError):
    """The trusted grant does not authorize the requested effect."""


def strict_json(value: Any, *, max_bytes: int = MAX_DOCUMENT_BYTES) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    if len(raw.encode("utf-8")) > max_bytes:
        raise ValueError("document exceeds byte budget")
    return raw


@dataclass(frozen=True)
class Grant:
    grant_id: str
    allowed_capabilities: frozenset[str]
    allowed_resource: str
    expires_at: str
    max_steps: int
    allow_mutation: bool

    def authorize(self, capability: str, resource: str, *, mutation: bool) -> None:
        if not self.grant_id or not isinstance(self.grant_id, str):
            raise ScopeDenied("missing grant identity")
        if not CAP.fullmatch(capability) or capability not in self.allowed_capabilities:
            raise ScopeDenied("capability not granted")
        if not resource or resource != self.allowed_resource:
            raise ScopeDenied("resource is not the explicitly granted target")
        if mutation and self.allow_mutation is not True:
            raise ScopeDenied("mutation not granted")
        if type(self.max_steps) is not int or not (1 <= self.max_steps <= MAX_STEPS):
            raise ScopeDenied("invalid step budget")
        try:
            stamp = datetime.fromisoformat(self.expires_at.replace("Z", "+00:00"))
            if stamp.tzinfo is None or stamp.utcoffset() is None or stamp <= datetime.now(timezone.utc):
                raise ScopeDenied("expired or naive grant expiry")
        except (ValueError, TypeError, AttributeError) as exc:
            raise ScopeDenied("invalid grant expiry") from exc


def _reference(value: Any, known: set[str]) -> None:
    if isinstance(value, dict):
        if "$input" in value:
            if set(value) != {"$input"} or not isinstance(value["$input"], str) or not STEP.fullmatch(value["$input"]):
                raise ValueError("invalid input reference")
        elif "$step" in value:
            if set(value) != {"$step", "field"} or value["$step"] not in known or not isinstance(value["field"], str) or not STEP.fullmatch(value["field"]):
                raise ValueError("step reference must target an earlier step and named result field")
        else:
            if any(str(k).startswith("$") for k in value):
                raise ValueError("unknown expression in workflow")
            for key, item in value.items():
                if not isinstance(key, str) or len(key) > 80:
                    raise ValueError("invalid argument key")
                _reference(item, known)
    elif isinstance(value, list):
        for item in value:
            _reference(item, known)
    elif value is None or type(value) in (str, bool, int, float):
        strict_json(value)
    else:
        raise ValueError("workflow arguments must be JSON data")


def normalize_workflow(workflow: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(workflow, Mapping) or set(workflow) != {"schema_version", "name", "steps"}:
        raise ValueError("workflow fields are invalid")
    if workflow["schema_version"] != "icarus-operational-workflow-v1":
        raise ValueError("unsupported workflow version")
    if not isinstance(workflow["name"], str) or not STEP.fullmatch(workflow["name"]):
        raise ValueError("invalid workflow name")
    steps = workflow["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise ValueError("steps must be a bounded list")
    known = set()
    material = []
    for entry in steps:
        if not isinstance(entry, dict) or set(entry) != {"id", "capability", "args"}:
            raise ValueError("workflow step fields are invalid")
        sid, capability, args = entry["id"], entry["capability"], entry["args"]
        if not isinstance(sid, str) or not STEP.fullmatch(sid):
            raise ValueError("invalid step id")
        if sid in known:
            raise ValueError("duplicate step id")
        if not isinstance(capability, str) or not CAP.fullmatch(capability):
            raise ValueError("invalid capability")
        if not isinstance(args, dict):
            raise ValueError("step args must be an object")
        _reference(args, known)
        material.append({"id":sid,"capability":capability,"args":args})
        known.add(sid)
    out = {"schema_version":"icarus-operational-workflow-v1","name":workflow["name"],"steps":material}
    strict_json(out)
    return out


def resolve(value: Any, inputs: Mapping[str, Any], outputs: Mapping[str, dict]) -> Any:
    if isinstance(value, dict):
        if set(value) == {"$input"}:
            key = value["$input"]
            if key not in inputs:
                raise ValueError("missing workflow input: " + key)
            return inputs[key]
        if set(value) == {"$step", "field"}:
            prev, field = value["$step"], value["field"]
            if prev not in outputs or field not in outputs[prev]:
                raise ValueError("missing earlier step result field")
            return outputs[prev][field]
        return {k:resolve(v,inputs,outputs) for k,v in value.items()}
    if isinstance(value, list):
        return [resolve(v,inputs,outputs) for v in value]
    return value
