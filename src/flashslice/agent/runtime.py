from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from ..tools import call_tool, tool_schemas


class ModelClient(Protocol):
    def respond(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]: ...


@dataclass
class AgentState:
    messages: list[dict[str, Any]] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)


class ToolCallingAgent:
    """Minimal model/tool loop with a provider-neutral client boundary."""

    def __init__(self, model_client: ModelClient, max_steps: int = 12) -> None:
        self.model_client = model_client
        self.max_steps = max_steps

    def run(self, user_request: str) -> AgentState:
        state = AgentState(messages=[{"role": "user", "content": user_request}])
        for _ in range(self.max_steps):
            response = self.model_client.respond(state.messages, tool_schemas())
            state.messages.append(response)
            tool_call = response.get("tool_call")
            if not tool_call:
                return state
            name = tool_call["name"]
            arguments = tool_call.get("arguments", {})
            result = call_tool(name, arguments)
            state.tool_results.append({"name": name, "result": result})
            state.messages.append({"role": "tool", "name": name, "content": result})
        raise RuntimeError("agent reached max_steps without completing")

