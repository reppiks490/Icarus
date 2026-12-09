"""Bounded agent decision loop that executes only scoped deterministic workflows.

A configured model adapter supplies decisions; this module does not provide a
model, spend provider tokens, access credentials, or dynamically run Python.
The model cannot add capabilities: WorkflowRunner preflights every action.
"""
from __future__ import annotations
from typing import Any, Mapping, Protocol
from .contracts import strict_json
from .runner import WorkflowRunner


class AgentProtocolError(ValueError):
    """Untrusted model output violated the bounded decision protocol."""


class DecisionBackend(Protocol):
    def next_action(self, context: Mapping[str, Any]) -> Mapping[str, Any]: ...


class OperationalAgent:
    def __init__(self, runner: WorkflowRunner, *, max_rounds: int = 8):
        if type(max_rounds) is not int or not 1 <= max_rounds <= 32:
            raise ValueError("agent round budget must be 1..32")
        self.runner = runner
        self.max_rounds = max_rounds

    def run(self, mission_id: str, objective: str, model: DecisionBackend) -> dict[str, Any]:
        if not isinstance(mission_id, str) or not mission_id or len(mission_id) > 100 or any(ord(c) < 32 for c in mission_id):
            raise ValueError("invalid agent mission identity")
        if not isinstance(objective, str) or not 1 <= len(objective.strip()) <= 2000:
            raise ValueError("objective required, max 2000 characters")
        if not callable(getattr(model, "next_action", None)):
            raise ValueError("a configured decision backend is required")
        completed: dict[str, dict] = {}
        transcript = []
        for round_number in range(1, self.max_rounds + 1):
            context = {
                "protocol": "icarus-operational-agent-v1",
                "objective": objective,
                "round": round_number,
                "round_budget": self.max_rounds,
                "allowed_capabilities": sorted(self.runner.grant.allowed_capabilities),
                "resource": self.runner.grant.allowed_resource,
                "adapter": self.runner.adapter.name,
                "prior_results": transcript,
                "instructions": "Return JSON: {action:run_workflow, workflow, inputs} or {action:finish, mission_id, summary}. Finish only by citing a completed mission."
            }
            # An injected backend is a decision service, never an authority issuer.
            proposed = model.next_action(context)
            if not isinstance(proposed, Mapping):
                raise AgentProtocolError("agent response must be an object")
            command = dict(proposed)
            try:strict_json(command)
            except (ValueError,TypeError) as exc:
                raise AgentProtocolError("agent response must be bounded finite JSON") from exc
            action = command.get("action")
            if action == "run_workflow":
                if set(command) != {"action", "workflow", "inputs"} or not isinstance(command["inputs"], dict):
                    raise AgentProtocolError("run_workflow requires workflow and inputs")
                child_id = mission_id + ":" + str(round_number)
                receipt = self.runner.run(child_id, command["workflow"], command["inputs"])
                if receipt.get("state") != "succeeded":
                    raise AgentProtocolError("workflow did not complete")
                completed[child_id] = receipt
                # Return real execution outputs, not model-authored success claims.
                transcript.append({"mission_id":child_id,"state":"succeeded","result":receipt})
            elif action == "finish":
                if set(command) != {"action", "mission_id", "summary"} or not isinstance(command["summary"],str) or not command["summary"].strip() or len(command["summary"]) > 2000:
                    raise AgentProtocolError("invalid finish request")
                reference = command["mission_id"]
                if reference not in completed:
                    raise AgentProtocolError("finish must cite an actually verified completed mission")
                return {"state":"succeeded","agent_mission_id":mission_id,"summary":command["summary"],
                        "result":completed[reference],"completed_missions":list(completed),
                        "execution_authorized":False,"production_decision_authorized":False}
            else:
                raise AgentProtocolError("unsupported model operation")
        raise AgentProtocolError("agent round budget exhausted without verified completion")
