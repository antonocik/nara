"""SQLite persistence for conversations, messages, documents and memory."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from typing import Any

from .config import DB_PATH

_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'general',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    meta TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, created_at);
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    text TEXT NOT NULL,
    chars INTEGER NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at REAL NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(_SCHEMA)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


# ---------------------------------------------------------------- conversations
def list_conversations(limit: int = 50) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count
            FROM conversations c ORDER BY c.updated_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def create_conversation(title: str, mode: str) -> dict[str, Any]:
    conv = {
        "id": new_id("conv"),
        "title": title,
        "mode": mode,
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    with connect() as conn:
        conn.execute(
            "INSERT INTO conversations (id, title, mode, created_at, updated_at) VALUES (?,?,?,?,?)",
            (conv["id"], conv["title"], conv["mode"], conv["created_at"], conv["updated_at"]),
        )
    return conv


def get_conversation(conv_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    return dict(row) if row else None


def update_conversation(conv_id: str, **fields: Any) -> None:
    if not fields:
        return
    fields["updated_at"] = time.time()
    cols = ", ".join(f"{k} = ?" for k in fields)
    with connect() as conn:
        conn.execute(f"UPDATE conversations SET {cols} WHERE id = ?", (*fields.values(), conv_id))


def delete_conversation(conv_id: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conv_id,))
        conn.execute("DELETE FROM documents WHERE conversation_id = ?", (conv_id,))
        conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))


# --------------------------------------------------------------------- messages
def add_message(
    conv_id: str, role: str, content: str, meta: dict[str, Any] | None = None
) -> dict[str, Any]:
    msg = {
        "id": new_id("msg"),
        "conversation_id": conv_id,
        "role": role,
        "content": content,
        "meta": json.dumps(meta or {}, ensure_ascii=False),
        "created_at": time.time(),
    }
    with connect() as conn:
        conn.execute(
            "INSERT INTO messages (id, conversation_id, role, content, meta, created_at) VALUES (?,?,?,?,?,?)",
            (msg["id"], conv_id, role, content, msg["meta"], msg["created_at"]),
        )
    update_conversation(conv_id)
    return msg


def list_messages(conv_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at", (conv_id,)
        ).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        try:
            item["meta"] = json.loads(item["meta"])
        except json.JSONDecodeError:
            item["meta"] = {}
        out.append(item)
    return out


# -------------------------------------------------------------------- documents
def add_document(conv_id: str, filename: str, text: str) -> dict[str, Any]:
    doc = {
        "id": new_id("doc"),
        "conversation_id": conv_id,
        "filename": filename,
        "text": text,
        "chars": len(text),
        "created_at": time.time(),
    }
    with connect() as conn:
        conn.execute(
            "INSERT INTO documents (id, conversation_id, filename, text, chars, created_at) VALUES (?,?,?,?,?,?)",
            (doc["id"], conv_id, filename, text, doc["chars"], doc["created_at"]),
        )
    return doc


def get_documents(conv_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, conversation_id, filename, chars, created_at FROM documents WHERE conversation_id = ? ORDER BY created_at",
            (conv_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_document_text(doc_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    return dict(row) if row else None


def delete_document(doc_id: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))


# ---------------------------------------------------------------------- memory
def memory_set(key: str, value: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO memories (key, value, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, value, time.time()),
        )


def list_memories(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT key, value, updated_at FROM memories ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def delete_memory(key: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM memories WHERE key = ?", (key,))


def memory_search(query: str, limit: int = 8) -> list[dict[str, Any]]:
    like = f"%{query.strip()}%"
    with connect() as conn:
        rows = conn.execute(
            "SELECT key, value, updated_at FROM memories WHERE key LIKE ? OR value LIKE ? "
            "ORDER BY updated_at DESC LIMIT ?",
            (like, like, limit),
        ).fetchall()
    return [dict(r) for r in rows]
