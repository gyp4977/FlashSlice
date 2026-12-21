from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid
from typing import Any

from ..config import ModelSettings


class OpenAICompatibleClient:
    """OpenAI-compatible Chat Completions client for GPT, Bailian and other providers.

    Raw JSON is parsed directly because compatible providers can return equivalent
    tool calls with slightly different response models.
    """

    def __init__(self, settings: ModelSettings) -> None:
        settings.validate()
        self.settings = settings

    @staticmethod
    def _tool_payload(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": item["name"],
                    "description": item["description"],
                    "parameters": item["inputSchema"],
                },
            }
            for item in tools
        ]

    def respond(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        payload = {
            "model": self.settings.model,
            "messages": messages,
            "tools": self._tool_payload(tools),
            "tool_choice": "auto",
            "temperature": self.settings.temperature,
        }
        request = urllib.request.Request(
            self.settings.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.settings.api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                raw = json.loads(response.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:1000]
            raise RuntimeError(f"模型接口返回 HTTP {error.code}: {detail}") from error
        except urllib.error.URLError as error:
            raise RuntimeError(f"无法连接模型接口 {self.settings.base_url}: {error.reason}") from error
        except json.JSONDecodeError as error:
            raise RuntimeError("模型接口返回的内容不是有效 JSON") from error

        try:
            message = raw["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as error:
            raise RuntimeError(f"模型接口返回缺少 choices.message: {json.dumps(raw, ensure_ascii=False)[:1000]}") from error

        result: dict[str, Any] = {"role": "assistant", "content": message.get("content") or ""}
        normalized_calls: list[dict[str, Any]] = []
        for index, item in enumerate(message.get("tool_calls") or []):
            function = item.get("function") if isinstance(item, dict) else None
            if isinstance(function, dict):
                name = function.get("name")
                arguments = function.get("arguments", {})
            else:
                name = item.get("name") if isinstance(item, dict) else None
                arguments = item.get("arguments", {}) if isinstance(item, dict) else {}
            if not name:
                raise RuntimeError("模型返回的工具调用缺少工具名称")
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments or "{}")
                except json.JSONDecodeError as error:
                    raise RuntimeError(f"模型返回了无效的工具参数：{name}") from error
            if not isinstance(arguments, dict):
                raise RuntimeError(f"模型返回的工具参数不是对象：{name}")
            normalized_calls.append({
                "id": (item.get("id") if isinstance(item, dict) else None) or f"call_{uuid.uuid4().hex[:12]}_{index}",
                "name": name,
                "arguments": arguments,
            })
        if normalized_calls:
            result["tool_calls"] = normalized_calls
        return result

