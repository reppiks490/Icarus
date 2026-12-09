"""Pure, read-only Horizon observation-to-research admission gate.

A caller-supplied trusted_claim_sha256 is NOT a signature. Only an independent
backend authority may pass a digest it has already verified against the actual
research receipt and source ancestry. This module never authorizes execution.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re

MAX_JSON_BYTES = 4096
MAX_SAFE_MS = 2**53 - 1
OBSERVATION_FIELDS = frozenset({
    "version", "workspace", "engine_epoch", "configuration_sha256",
    "session_scope_sha256", "cursor_ms", "equity_observation_sha256",
})
CLAIM_FIELDS = frozenset({
    "version", "observation_sha256", "workspace", "engine_epoch",
    "configuration_sha256", "session_scope_sha256", "cursor_ms",
    "research_receipt_sha256", "research_repo", "research_commit",
    "decision_id", "decision_ms", "issued_ms", "expires_ms",
    "evidence_grade",
})
CONTEXT_FIELDS = ("workspace", "engine_epoch", "configuration_sha256", "session_scope_sha256", "cursor_ms")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
HEX40 = re.compile(r"[0-9a-f]{40}\Z")
OPAQUE = re.compile(r"[A-Za-z0-9_.:-]{1,80}\Z")
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
WORKSPACES = frozenset(("Main", "CC1", "CC2", "CC3", "CC4"))
REPOS = frozenset(("reppiks490/Icarus", "reppiks490/Icarus-engine"))
EVIDENCE_GRADES = frozenset(("SYNTHETIC_FIXTURE", "SOURCE_QUALIFIED_HISTORICAL"))


def canonical_sha256(value: object) -> str:
    """Digest compact deterministic UTF-8 JSON, rejecting ambiguous input."""
    def inspect(obj, depth=0):
        if depth > 20:
            raise ValueError("JSON nesting too deep")
        if isinstance(obj, dict):
            if not all(type(k) is str for k in obj):
                raise ValueError("non-string JSON key")
            for item in obj.values():
                inspect(item, depth + 1)
        elif isinstance(obj, (list, tuple)):
            for item in obj:
                inspect(item, depth + 1)
    try:
        inspect(value)
        raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                         allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ValueError("noncanonical JSON payload") from exc
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError("canonical JSON size exceeded")
    return hashlib.sha256(raw).hexdigest()


def _hex(text, length=64):
    return type(text) is str and bool((HEX64 if length == 64 else HEX40).fullmatch(text))


def _ms(value):
    return type(value) is int and 0 <= value <= MAX_SAFE_MS


def _valid_observation(o):
    return (
        type(o) is dict and o.keys() == OBSERVATION_FIELDS
        and o["version"] == "icarus-observation-v1"
        and type(o["workspace"]) is str and o["workspace"] in WORKSPACES
        and type(o["engine_epoch"]) is str and bool(OPAQUE.fullmatch(o["engine_epoch"]))
        and _hex(o["configuration_sha256"]) and _hex(o["session_scope_sha256"])
        and _hex(o["equity_observation_sha256"]) and _ms(o["cursor_ms"])
    )


def _valid_claim(c):
    return (
        type(c) is dict and c.keys() == CLAIM_FIELDS
        and c["version"] == "icarus-research-link-v1"
        and _hex(c["observation_sha256"])
        and type(c["workspace"]) is str and c["workspace"] in WORKSPACES
        and type(c["engine_epoch"]) is str and bool(OPAQUE.fullmatch(c["engine_epoch"]))
        and _hex(c["configuration_sha256"]) and _hex(c["session_scope_sha256"])
        and _ms(c["cursor_ms"]) and _hex(c["research_receipt_sha256"])
        and type(c["research_repo"]) is str and c["research_repo"] in REPOS
        and _hex(c["research_commit"], 40)
        and type(c["decision_id"]) is str and bool(IDENTIFIER.fullmatch(c["decision_id"]))
        and _ms(c["decision_ms"]) and _ms(c["issued_ms"]) and _ms(c["expires_ms"])
        and c["issued_ms"] <= c["expires_ms"]
        and type(c["evidence_grade"]) is str and c["evidence_grade"] in EVIDENCE_GRADES
    )


def _verdict(status, *, observation_sha256=None, **linked):
    result = {"status": status, "execution_authorized": False,
              "production_decision_authorized": False}
    if observation_sha256 is not None:
        result["observation_sha256"] = observation_sha256
    result.update(linked)
    return result


def evaluate(observation, claim=None, *, trusted_claim_sha256=None, now_ms=None):
    """Classify a relation claim without granting research or trading authority.

    The external, independently trusted SHA-256 must identify the complete
    claim; calculating it from the same untrusted claim defeats the trust gate.
    """
    if not _valid_observation(observation):
        return _verdict("INVALID_OBSERVATION")
    try:
        observation_sha = canonical_sha256(observation)
    except ValueError:
        return _verdict("INVALID_OBSERVATION")
    if claim is None:
        return _verdict("UNLINKED_OBSERVATION", observation_sha256=observation_sha)
    if not _valid_claim(claim):
        return _verdict("INVALID_CLAIM", observation_sha256=observation_sha)
    try:
        claim_sha = canonical_sha256(claim)
    except ValueError:
        return _verdict("INVALID_CLAIM", observation_sha256=observation_sha)
    if any(claim[k] != observation[k] for k in CONTEXT_FIELDS):
        return _verdict("CONTEXT_MISMATCH", observation_sha256=observation_sha)
    if claim["observation_sha256"] != observation_sha:
        return _verdict("OBSERVATION_MISMATCH", observation_sha256=observation_sha)
    if claim["decision_ms"] > observation["cursor_ms"]:
        return _verdict("TEMPORAL_MISMATCH", observation_sha256=observation_sha)
    if not _ms(now_ms):
        return _verdict("CLOCK_UNAVAILABLE", observation_sha256=observation_sha)
    if claim["issued_ms"] > now_ms:
        return _verdict("NOT_YET_ISSUED", observation_sha256=observation_sha)
    if claim["expires_ms"] < now_ms:
        return _verdict("EXPIRED_CLAIM", observation_sha256=observation_sha)
    if trusted_claim_sha256 is None:
        return _verdict("UNVERIFIED_CANDIDATE", observation_sha256=observation_sha)
    if not _hex(trusted_claim_sha256) or not hmac.compare_digest(claim_sha, trusted_claim_sha256):
        return _verdict("UNTRUSTED_CLAIM", observation_sha256=observation_sha)
    return _verdict(
        "LINKED_RESEARCH_ONLY", observation_sha256=observation_sha,
        research_receipt_sha256=claim["research_receipt_sha256"],
        research_repo=claim["research_repo"], research_commit=claim["research_commit"],
        decision_id=claim["decision_id"], evidence_grade=claim["evidence_grade"],
    )
