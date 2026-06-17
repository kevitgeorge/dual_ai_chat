"""
配置管理
========

把 API key、base_url、模型名等持久化到 ~/.dual_ai_config.json。
文件权限设为 0600（仅当前用户可读写），避免 key 泄露。
"""
from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Dict


CONFIG_PATH = Path.home() / ".dual_ai_config.json"


@dataclass
class ProviderConfig:
    """单个 AI 服务商的配置。"""
    name: str = ""
    base_url: str = "https://api.example.com/v1"
    api_key: str = ""
    model: str = ""
    enabled: bool = True


@dataclass
class AppConfig:
    """全局配置。"""
    providers: Dict[str, ProviderConfig] = field(default_factory=dict)
    mode: str = "parallel"          # parallel | relay
    system_prompt: str = "你是一个有帮助的助手。"
    temperature: float = 0.7
    max_tokens: int = 2048

    @classmethod
    def default(cls) -> "AppConfig":
        return cls(
            providers={
                "A": ProviderConfig(
                    name="DeepSeek",
                    base_url="https://api.deepseek.com/v1",
                    api_key="",
                    model="deepseek-chat",
                ),
                "B": ProviderConfig(
                    name="MiniMax",
                    base_url="https://api.MiniMax.chat/v1",
                    api_key="",
                    model="MiniMax-Text-01",
                ),
            },
        )


def load_config() -> AppConfig:
    """从磁盘读取配置，失败则返回默认配置。"""
    if not CONFIG_PATH.exists():
        return AppConfig.default()
    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
        cfg = AppConfig.default()
        for slot, pdata in (data.get("providers") or {}).items():
            if slot in cfg.providers and isinstance(pdata, dict):
                cfg.providers[slot].name = pdata.get("name", cfg.providers[slot].name)
                cfg.providers[slot].base_url = pdata.get("base_url", cfg.providers[slot].base_url)
                cfg.providers[slot].api_key = pdata.get("api_key", "")
                cfg.providers[slot].model = pdata.get("model", cfg.providers[slot].model)
                cfg.providers[slot].enabled = pdata.get("enabled", True)
        cfg.mode = data.get("mode", cfg.mode)
        cfg.system_prompt = data.get("system_prompt", cfg.system_prompt)
        cfg.temperature = float(data.get("temperature", cfg.temperature))
        cfg.max_tokens = int(data.get("max_tokens", cfg.max_tokens))
        return cfg
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
        return AppConfig.default()


def save_config(cfg: AppConfig) -> None:
    """写入磁盘，权限 0600。"""
    data = {
        "providers": {slot: asdict(p) for slot, p in cfg.providers.items()},
        "mode": cfg.mode,
        "system_prompt": cfg.system_prompt,
        "temperature": cfg.temperature,
        "max_tokens": cfg.max_tokens,
    }
    tmp_path = CONFIG_PATH.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    # 权限 0600
    try:
        os.chmod(tmp_path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    os.replace(tmp_path, CONFIG_PATH)
    try:
        os.chmod(CONFIG_PATH, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
