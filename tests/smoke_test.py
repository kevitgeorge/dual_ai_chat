"""
冒烟测试（不需要 GUI 窗口、不发起真实网络请求）
================================================

覆盖：
  - config 往返
  - SSE chunk 解析逻辑
  - history SQLite 增删查 + 导出 Markdown
  - 缺 API key 报错路径

运行：
  cd src
  python3 ../tests/smoke_test.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(HERE, "..", "src"))
sys.path.insert(0, SRC)

from dual_ai_chat import config, api_client, history  # noqa: E402


def test_config_roundtrip():
    cfg = config.AppConfig.default()
    cfg.providers["A"].api_key = "sk-test-A"
    cfg.providers["B"].api_key = "sk-test-B"
    cfg.providers["B"].model = "custom-model"
    cfg.system_prompt = "你是测试助手"
    cfg.temperature = 1.23
    cfg.max_tokens = 4096
    cfg.mode = "relay"

    # 用临时文件避免污染 ~/.dual_ai_config.json
    with tempfile.TemporaryDirectory() as tmp:
        orig = config.CONFIG_PATH
        config.CONFIG_PATH = os.path.join(tmp, "cfg.json")
        try:
            config.save_config(cfg)
            loaded = config.load_config()
            assert loaded.providers["A"].api_key == "sk-test-A"
            assert loaded.providers["B"].model == "custom-model"
            assert loaded.system_prompt == "你是测试助手"
            assert abs(loaded.temperature - 1.23) < 1e-6
            assert loaded.max_tokens == 4096
            assert loaded.mode == "relay"
        finally:
            config.CONFIG_PATH = orig
    print("[OK] config roundtrip")


def test_sse_parsing_logic():
    sse = (
        b'data: {"choices":[{"delta":{"content":"你"}}]}\n\n'
        b'data: {"choices":[{"delta":{"content":"好"}}]}\n\n'
        b'data: [DONE]\n\n'
    )
    decoded = sse.decode("utf-8")
    parts = []
    for line in decoded.splitlines():
        if line.startswith("data:"):
            data_str = line[5:].lstrip()
            if data_str == "[DONE]":
                break
            obj = json.loads(data_str)
            try:
                delta = obj["choices"][0].get("delta", {}).get("content") or ""
            except (KeyError, IndexError, TypeError):
                delta = ""
            if delta:
                parts.append(delta)
    assert "".join(parts) == "你好"
    print("[OK] SSE parsing")


def test_missing_api_key():
    p = config.ProviderConfig(name="x", base_url="https://x", api_key="", model="m")
    got = []
    try:
        api_client.stream_chat(p, [api_client.ChatMessage("user", "hi")],
                               on_error=lambda m: got.append(m))
    except api_client.APIError as e:
        assert "API Key" in str(e)
    assert got
    print("[OK] missing api key error")


def test_history_db():
    """SQLite 历史增删查 + 导出 Markdown。"""
    with tempfile.TemporaryDirectory() as tmp:
        # 临时把 DB_PATH 指向 tmp
        orig = history.DB_PATH
        history.DB_PATH = os.path.join(tmp, "h.db")
        try:
            cid = history.new_conversation("测试会话 1")
            history.add_message(cid, "user", "user", "你好")
            history.add_message(cid, "A", "assistant", "我好", "deepseek-chat")
            history.add_message(cid, "B", "assistant", "Hello", "MiniMax-Text-01")
            history.add_message(cid, "relay", "user", "评审指令…", None)

            rows = history.get_messages(cid)
            assert len(rows) == 4
            assert rows[0]["slot"] == "user"
            assert rows[1]["role"] == "assistant"
            assert rows[3]["slot"] == "relay"

            convs = history.list_conversations()
            assert len(convs) == 1
            assert convs[0]["n"] == 4

            md = history.export_to_markdown(cid)
            assert "# 测试会话 1" in md
            assert "你好" in md
            assert "deepseek-chat" in md
            assert "## 🤖 AI A" in md
            assert "## 🤖 AI B" in md
            assert "## 🔁 接力" in md

            history.delete_conversation(cid)
            assert history.list_conversations() == []
        finally:
            history.DB_PATH = orig
    print("[OK] history db + markdown export")


def main():
    test_config_roundtrip()
    test_sse_parsing_logic()
    test_missing_api_key()
    test_history_db()
    print("\nAll smoke tests passed.")


if __name__ == "__main__":
    main()
