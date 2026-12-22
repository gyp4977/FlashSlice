from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any, Callable, Protocol

from ..tools import call_tool, tool_schemas
from ..session import SessionContext


class ModelClient(Protocol):
    def respond(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]: ...


@dataclass
class AgentState:
    session_id: str = ""
    messages: list[dict[str, Any]] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)


class ToolCallingAgent:
    """Minimal model/tool loop with a provider-neutral client boundary."""

    def __init__(self, model_client: ModelClient, max_steps: int = 12, system_prompt: str | None = None,
                 event_callback: Callable[[dict[str, Any]], None] | None = None) -> None:
        self.model_client = model_client
        self.max_steps = max_steps
        self.event_callback = event_callback
        self.system_prompt = system_prompt or (
            "你是 FlashSlice 游戏视频剪辑 Agent。用户要求自动剪辑时，先调用 probe_video，"
            "再调用 detect_wangzhe_events 获取粗候选，对候选调用 refine_event_window 进行密集视觉复核，"
            "然后根据有证据的事件调用 create_edit_plan，最后在用户要求出片时调用 render_video。"
            "inspect_frames 和 refine_event_window 返回的帧会作为真正的视觉输入发送给你。"
            "不得把音频候选直接称为击杀或团战。没有足够证据时应说明不确定，不要创建虚假的高光。"
            "当用户要求分析精彩片段、剪辑或生成剪辑计划时，不能只调用探测工具后结束，必须继续到 create_edit_plan。"
            "当用户明确要求输出视频、渲染、导出或成片时，必须在 create_edit_plan 之后继续调用 render_video。"
        )

    @staticmethod
    def _completion_needs(user_request: str) -> tuple[bool, bool]:
        text = user_request.lower()
        read_only = any(word in text for word in ("只检查", "只读取", "不要剪辑", "不剪辑", "仅查看"))
        plan_words = ("剪辑", "精彩", "高光", "团战", "战斗", "击杀", "五杀", "片段", "事件", "editplan", "edit plan", "剪辑计划", "分析视频", "分析当前")
        render_words = ("成片", "输出视频", "生成视频", "渲染", "导出", "mp4", "剪出来")
        return (not read_only and any(word in text for word in plan_words),
                not read_only and any(word in text for word in render_words))

    def run(self, user_request: str, session_id: str) -> AgentState:
        if not session_id:
            raise ValueError("Agent.run 必须接收由 API 或 CLI 创建的 session_id")
        session = SessionContext.from_id(session_id)
        state = AgentState(session_id=session_id, messages=[
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_request},
        ])
        needs_plan, needs_render = self._completion_needs(user_request)
        called_tools: set[str] = set()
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
                if needs_render and "render_video" not in called_tools and "create_edit_plan" in called_tools:
                    state.messages.append({"role": "user", "content": "你还没有完成用户要求的成片输出。请继续调用 render_video，完成后再总结。"})
                    continue
                if needs_plan and "create_edit_plan" not in called_tools:
                    state.messages.append({"role": "user", "content": "你还没有完成用户要求的剪辑计划。请继续分析证据并调用 create_edit_plan，完成后再总结。"})
                    continue
                return state
            for tool_call in tool_calls:
                name = tool_call["name"]
                called_tools.add(name)
                arguments = tool_call.get("arguments", {})
                arguments = {**arguments, "_session_id": session.session_id}
                result = call_tool(name, arguments)
                state.tool_results.append({"name": name, "result": result})
                if self.event_callback:
                    self.event_callback({"type": "tool_call", "name": name, "arguments": arguments, "result": result, "status": "completed"})
                vision_images = result.get("vision_images", []) if isinstance(result, dict) else []
                tool_result_for_model = (
                    {key: value for key, value in result.items() if key != "vision_images"}
                    if isinstance(result, dict) else result
                )
                tool_message = {
                    "role": "tool",
                    "name": name,
                    "content": json.dumps(tool_result_for_model, ensure_ascii=False),
                }
                if tool_call.get("id"):
                    tool_message["tool_call_id"] = tool_call["id"]
                state.messages.append(tool_message)
                if vision_images:
                    content: list[dict[str, Any]] = [{
                        "type": "text",
                        "text": "请查看上一工具返回的视觉帧。工具结果中包含每张图片的时间戳。",
                    }]
                    for image in vision_images:
                        content.append({"type": "image_url", "image_url": {"url": image["data_url"]}})
                    state.messages.append({"role": "user", "content": content})
        raise RuntimeError("agent reached max_steps without completing")

