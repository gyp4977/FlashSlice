from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_dotenv(path: str | Path = ".env") -> None:
    """Load simple KEY=VALUE entries without adding a dotenv dependency."""
    file_path = Path(path)
    if not file_path.is_file():
        return
    for raw_line in file_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass(frozen=True)
class ModelSettings:
    provider: str
    model: str
    api_key: str
    base_url: str
    temperature: float = 0.2

    @classmethod
    def from_env(cls, dotenv_path: str | Path = ".env") -> "ModelSettings":
        load_dotenv(dotenv_path)
        provider = os.getenv("FLASHSLICE_PROVIDER", "openai").strip().lower()
        model = os.getenv("FLASHSLICE_MODEL", "").strip()
        if not model:
            model = {"openai": "gpt-4o-mini", "bailian": "qwen-plus", "dashscope": "qwen-plus"}.get(provider, "")
        api_key = os.getenv("FLASHSLICE_API_KEY", "").strip()
        if not api_key:
            key_names = {
                "openai": "OPENAI_API_KEY",
                "bailian": "DASHSCOPE_API_KEY",
                "dashscope": "DASHSCOPE_API_KEY",
            }
            api_key = os.getenv(key_names.get(provider, "LLM_API_KEY"), "").strip()
        base_url = os.getenv("FLASHSLICE_BASE_URL", "").strip()
        if not base_url:
            base_url = {
                "openai": "https://api.openai.com/v1",
                "bailian": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                "dashscope": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            }.get(provider, "")
        temperature = float(os.getenv("FLASHSLICE_TEMPERATURE", "0.2"))
        return cls(provider=provider, model=model, api_key=api_key, base_url=base_url, temperature=temperature)

    def validate(self) -> None:
        if not self.model:
            raise ValueError("未配置 FLASHSLICE_MODEL")
        if not self.api_key:
            raise ValueError("未配置 FLASHSLICE_API_KEY，或对应平台的 API Key 环境变量")
        if not self.base_url:
            raise ValueError("未配置 FLASHSLICE_BASE_URL")

