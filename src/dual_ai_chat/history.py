"""
对话历史持久化（SQLite）
========================

存放位置：~/Library/Application Support/DualAIChat/history.db
（macOS 标准应用数据目录）

表结构：
  conversations(id, started_at, title)
  messages(id, conversation_id, ts, slot, role, content, model)

slot ∈ {"A", "B", "user", "relay"}   "user"=原始用户输入；"relay"=接力上下文
role ∈ {"user", "assistant", "system"}
"""
from __future__ import annotations

import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable, List, Optional, Tuple


APP_DIR = Path.home() / "Library" / "Application Support" / "DualAIChat"
DB_PATH = APP_DIR / "history.db"


SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  REAL    NOT NULL,
    title       TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    ts              REAL    NOT NULL,
    slot            TEXT    NOT NULL,   -- A | B | user | relay
    role            TEXT    NOT NULL,   -- user | assistant | system
    model           TEXT,               -- 对 AI 消息记录模型名
    content         TEXT    NOT NULL,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_messages_conv
    ON messages(conversation_id, ts);
"""


def _ensure_dir() -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)


@contextmanager
def connect():
    _ensure_dir()
    conn = sqlite3.connect(str(DB_PATH), timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        conn.commit()
        yield conn
    finally:
        conn.close()


# ──────────────── 公共 API ────────────────

def new_conversation(title: str = "") -> int:
    """创建一条新会话，返回 conversation_id。"""
    if not title:
        title = time.strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO conversations(started_at, title) VALUES (?, ?)",
            (time.time(), title),
        )
        conn.commit()
        return int(cur.lastrowid)


def add_message(conversation_id: int, slot: str, role: str,
                content: str, model: Optional[str] = None) -> int:
    """插入一条消息，返回 message_id。"""
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO messages(conversation_id, ts, slot, role, model, content) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (conversation_id, time.time(), slot, role, model, content),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_conversations(limit: int = 200) -> List[sqlite3.Row]:
    with connect() as conn:
        cur = conn.execute(
            "SELECT id, started_at, title, "
            "       (SELECT COUNT(*) FROM messages WHERE conversation_id = c.id) AS n "
            "FROM conversations c ORDER BY started_at DESC LIMIT ?",
            (limit,),
        )
        return list(cur.fetchall())


def get_messages(conversation_id: int) -> List[sqlite3.Row]:
    with connect() as conn:
        cur = conn.execute(
            "SELECT slot, role, model, content, ts FROM messages "
            "WHERE conversation_id = ? ORDER BY id ASC",
            (conversation_id,),
        )
        return list(cur.fetchall())


def delete_conversation(conversation_id: int) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        conn.commit()


def clear_all() -> None:
    with connect() as conn:
        conn.execute("DELETE FROM messages")
        conn.execute("DELETE FROM conversations")
        conn.commit()


def export_to_markdown(conversation_id: int) -> str:
    """把一个会话导出为 Markdown 文本。"""
    convs = list_conversations(limit=10_000)
    conv = next((c for c in convs if c["id"] == conversation_id), None)
    if not conv:
        return ""
    title = conv["title"]
    started = time.strftime("%Y-%m-%d %H:%M:%S",
                            time.localtime(conv["started_at"]))
    out: List[str] = [f"# {title}", "", f"_开始时间：{started}_", ""]
    cur_slot = None
    for m in get_messages(conversation_id):
        slot = m["slot"]
        role = m["role"]
        if slot != cur_slot:
            cur_slot = slot
            label = {
                "user":  "👤 用户",
                "A":     "🤖 AI A",
                "B":     "🤖 AI B",
                "relay": "🔁 接力",
            }.get(slot, slot)
            out.append(f"\n## {label}\n")
        out.append(m["content"])
        out.append("")
    return "\n".join(out)
