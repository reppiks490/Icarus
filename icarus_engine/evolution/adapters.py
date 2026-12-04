"""Adapters from existing ICARUS evolution producers into the shared board.

Adapters preserve the producer's decision as evidence; they do not invent a
PASS, a qualified result, or an execution authority.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

from .contracts import (
    EVOLUTION_LANES,
    EvolutionEvidence,
    EvolutionProposal,
    _digest,
)


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be numeric")
    out = float(value)
    if not math.isfinite(out) or out < 0.0:
        raise ValueError(f"{name} must be finite and non-negative")
    return out


def _evidence_or_design(
    evidence: tuple[EvolutionEvidence, ...] | None,
    *,
    source_revision: str,
    observed_at: int,
    digest: str,
    summary: str,
) -> tuple[EvolutionEvidence, ...]:
    if evidence is not None:
        if type(evidence) is not tuple or not evidence:
            raise ValueError("adapter evidence must be a non-empty tuple")
        if any(not isinstance(item, EvolutionEvidence) for item in evidence):
            raise ValueError("adapter evidence must contain EvolutionEvidence")
        return evidence
    return (
        EvolutionEvidence(
            evidence_id=f"adapter-{digest[:24]}",
            kind="design",
            source_revision=source_revision,
            sha256=digest,
            observed_at=observed_at,
            summary=summary,
        ),
    )


def proposal_from_apex(
    body: Mapping[str, Any],
    result: Mapping[str, Any],
    *,
    source_revision: str,
    created_at: int,
    evidence: tuple[EvolutionEvidence, ...] | None = None,
) -> EvolutionProposal:
    """Translate one APEX bounded-architecture decision into a proposal.

    The APEX result is recorded as design evidence, not as empirical proof. An
    APEX ``REJECT``/``WITHHOLD`` is preserved as an OBSERVE-stage proposal so the
    negative result remains visible to the whole-system frontier.
    """
    if not isinstance(body, Mapping) or not isinstance(result, Mapping):
        raise ValueError("APEX body and result must be objects")
    decision = str(result.get("decision") or "").strip()
    if decision not in {"ACCEPT_FOR_SANDBOX", "REJECT", "WITHHOLD"}:
        raise ValueError("unsupported APEX decision")
    proposal_ref = str(body.get("proposal_id") or "").strip()
    if not proposal_ref:
        raise ValueError("APEX proposal_id is required")
    lane = str(body.get("lane") or "epistemic").strip()
    if lane not in EVOLUTION_LANES:
        raise ValueError("unsupported evolution lane")
    stage = "HYPOTHESIS" if decision == "ACCEPT_FOR_SANDBOX" else "OBSERVE"
    digest = _digest({"body": body, "result": result})
    evidence_items = _evidence_or_design(
        evidence,
        source_revision=source_revision,
        observed_at=created_at,
        digest=digest,
        summary=f"APEX decision: {decision}",
    )
    rollback = str(
        body.get("rollback_plan")
        or "research sandbox only; discard the sandbox artifact"
    ).strip()
    return EvolutionProposal(
        lane=lane,
        stage=stage,
        title=str(body.get("title") or f"APEX proposal {proposal_ref}")[:512],
        claim=str(
            body.get("claim")
            or f"Evaluate APEX architecture proposal {proposal_ref}"
        )[:4096],
        source_revision=source_revision,
        execution_impact=str(body.get("execution_impact") or "none"),
        requested_authority=str(body.get("requested_authority") or "research_only"),
        reversible=body.get("reversible") is True,
        rollback_plan=rollback,
        information_gain=_number(
            body.get("independent_information_gain", body.get("information_gain")),
            "independent_information_gain",
        ),
        reliability_gain=_number(body.get("reliability_gain"), "reliability_gain"),
        compute_cost=_number(body.get("compute_cost"), "compute_cost"),
        dependency_cost=_number(body.get("dependency_cost"), "dependency_cost"),
        failure_surface_cost=_number(
            body.get("failure_surface_cost"),
            "failure_surface_cost",
        ),
        evidence=evidence_items,
        depends_on=tuple(body.get("depends_on") or ()),
        supersedes=body.get("supersedes"),
        created_at=created_at,
    )


def proposal_from_ascendancy(
    action: Mapping[str, Any],
    *,
    source_revision: str,
    created_at: int,
) -> EvolutionProposal:
    """Translate one ASCENDANCY governor action into a hypothesis proposal.

    The governor's priority is a scheduler prior, not an edge estimate. The
    resulting proposal is therefore HYPOTHESIS stage and carries design evidence
    only; it cannot become a qualified candidate without independent tests.
    """
    if not isinstance(action, Mapping):
        raise ValueError("ASCENDANCY action must be an object")
    action_id = str(action.get("action_id") or "").strip()
    if not action_id:
        raise ValueError("ASCENDANCY action_id is required")
    raw_lane = str(action.get("lane") or "research").strip().lower()
    if raw_lane in EVOLUTION_LANES:
        lane = raw_lane
    else:
        lane = {
            "explore": "research",
            "exploit": "research",
            "governance": "coordination",
        }.get(raw_lane, "")
        if not lane:
            raise ValueError("unsupported ASCENDANCY lane")
    priority = _number(action.get("priority_score"), "priority_score")
    cost = _number(action.get("estimated_cost_units"), "estimated_cost_units")
    digest = _digest(action)
    summary = f"ASCENDANCY action: {str(action.get('kind') or 'unknown')}"
    return EvolutionProposal(
        lane=lane,
        stage="HYPOTHESIS",
        title=f"ASCENDANCY action {action_id}"[:512],
        claim=str(
            action.get("reason") or f"Evaluate ASCENDANCY action {action_id}"
        )[:4096],
        source_revision=source_revision,
        execution_impact="none",
        requested_authority="research_only",
        reversible=True,
        rollback_plan="scheduler action only; discard the queued study",
        information_gain=priority,
        reliability_gain=1.0,
        compute_cost=cost,
        dependency_cost=0.0,
        failure_surface_cost=0.01,
        evidence=(
            EvolutionEvidence(
                evidence_id=f"ascendancy-{digest[:24]}",
                kind="design",
                source_revision=source_revision,
                sha256=digest,
                observed_at=created_at,
                summary=summary,
            ),
        ),
        depends_on=tuple(action.get("depends_on") or ()),
        created_at=created_at,
    )


def proposal_from_mcp_event(
    event: Mapping[str, Any],
    *,
    created_at: int,
) -> EvolutionProposal:
    """Translate a repository-native MCP evolution receipt into an OBSERVE item.

    Receipts are evidence of an event, not proof that the event changed the
    world. They therefore enter at ``OBSERVE`` and remain deferred until a
    separate proposal supplies test/replay evidence.
    """
    if not isinstance(event, Mapping):
        raise ValueError("MCP event must be an object")
    if event.get("schema_version") != "icarus-interface-event-v1":
        raise ValueError("unsupported MCP event schema")
    category = str(event.get("category") or "").strip().upper()
    if category not in {"REPAIR", "AUDIT", "EVOLUTION", "INTEGRATION", "FINDING"}:
        raise ValueError("unsupported MCP event category")
    if event.get("execution_authorized") is not False:
        raise ValueError("MCP event authority escalation is forbidden")
    if event.get("production_decision_authorized") is not False:
        raise ValueError("MCP event production authority is forbidden")
    source_revision = str(event.get("source_commit") or "")
    event_id = str(event.get("event_id") or "").strip()
    title = str(event.get("title") or "").strip()
    summary = str(event.get("summary") or "").strip()
    if not event_id or not title or not summary:
        raise ValueError("MCP event id, title, and summary are required")
    digest = _digest(event)
    subsystems = {
        str(item).strip().lower()
        for item in (event.get("subsystems") or ())
        if isinstance(item, str)
    }
    if subsystems & {"data", "provenance", "provider"}:
        lane = "data"
    elif subsystems & {"infrastructure", "engine", "runtime"}:
        lane = "runtime"
    elif subsystems & {"ui", "interface", "dashboard"}:
        lane = "interface"
    elif subsystems & {"ml", "research", "ascendancy", "apex", "aion"}:
        lane = "research"
    else:
        lane = "coordination"
    evidence = EvolutionEvidence(
        evidence_id=f"mcp-{digest[:24]}",
        kind="coordination",
        source_revision=source_revision,
        sha256=digest,
        observed_at=created_at,
        summary=summary[:2048],
    )
    return EvolutionProposal(
        lane=lane,
        stage="OBSERVE",
        title=title[:512],
        claim=summary[:4096],
        source_revision=source_revision,
        execution_impact=str(event.get("execution_impact") or "none"),
        requested_authority=str(event.get("requested_authority") or "research_only"),
        reversible=True,
        rollback_plan="repository receipt only; no ICARUS runtime mutation",
        information_gain=1.0,
        reliability_gain=1.0,
        compute_cost=0.01,
        dependency_cost=0.0,
        failure_surface_cost=0.01,
        evidence=(evidence,),
        created_at=created_at,
    )


__all__ = [
    "proposal_from_apex",
    "proposal_from_ascendancy",
    "proposal_from_mcp_event",
]
