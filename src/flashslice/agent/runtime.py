from __future__ import annotations

from dataclasses import dataclass, field
import json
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

    def __init__(self, model_client: ModelClient, max_steps: int = 12, system_prompt: str | None = None) -> None:
        self.model_client = model_client
        self.max_steps = max_steps
        self.system_prompt = system_prompt or (
            "你是 FlashSlice 游戏视频剪辑 Agent。先读取视频信息，再按需要调用分析工具。"
            "不得把音频候选直接称为击杀或团战。只有证据足够时才创建剪辑计划。"
        )

    def run(self, user_request: str) -> AgentState:
        state = AgentState(messages=[
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_request},
        ])
        for _ in range(self.max_steps):
            response = self.model_client.respond(state.messages, tool_schemas())
            assistant_message = {key: value for key, value in response.items() if key in {"role", "content", "tool_calls"}}
            tool_calls = response.get("tool_calls", [])
            if not tool_calls and response.get("tool_call"):
                tool_calls = [response["tool_call"]]
            if tool_calls:
                assistant_message["tool_calls"] = [
                    {
                        "id": item.get("id", f"call_{index}"),
                        "type": "function",
                        "function": {
                            "name": item["name"],
                            "arguments": json.dumps(item.get("arguments", {}), ensure_ascii=False),
                        },
                    }
                    for index, item in enumerate(tool_calls)
                ]
            state.messages.append(assistant_message)
            if not tool_calls:
                return state
            for tool_call in tool_calls:
                name = tool_call["name"]
                arguments = tool_call.get("arguments", {})
                result = call_tool(name, arguments)
                state.tool_results.append({"name": name, "result": result})
                tool_message = {
                    "role": "tool",
                    "name": name,
                    "content": json.dumps(result, ensure_ascii=False),
                }
                if tool_call.get("id"):
                    tool_message["tool_call_id"] = tool_call["id"]
                state.messages.append(tool_message)
        raise RuntimeError("agent reached max_steps without completing")

