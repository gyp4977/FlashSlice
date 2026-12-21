from __future__ import annotations

import json
from typing import Any

from ..config import ModelSettings


class OpenAICompatibleClient:
    """Chat Completions client for OpenAI, Bailian and compatible providers."""

    def __init__(self, settings: ModelSettings) -> None:
        settings.validate()
        try:
            from openai import OpenAI
        except ImportError as error:
            raise RuntimeError("缺少 openai 依赖，请运行 python -m pip install -e .[agent]") from error
        self.settings = settings
        self.client = OpenAI(api_key=settings.api_key, base_url=settings.base_url)

    def respond(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        response = self.client.chat.completions.create(
            model=self.settings.model,
            messages=messages,
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": item["name"],
                        "description": item["description"],
                        "parameters": item["inputSchema"],
                    },
                }
                for item in tools
            ],
            tool_choice="auto",
            temperature=self.settings.temperature,
        )
        message = response.choices[0].message
        result: dict[str, Any] = {"role": "assistant", "content": message.content or ""}
        tool_calls = []
        for tool_call in message.tool_calls or []:
            try:
                arguments = json.loads(tool_call.function.arguments or "{}")
            except json.JSONDecodeError as error:
                raise RuntimeError(f"模型返回了无效的工具参数：{tool_call.function.name}") from error
            tool_calls.append({
                "id": tool_call.id,
                "name": tool_call.function.name,
                "arguments": arguments,
            })
        if tool_calls:
            result["tool_calls"] = tool_calls
        return result

