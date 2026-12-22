from __future__ import annotations

import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SessionStore:
    """Small SQLite persistence layer for API-owned sessions and tool events."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path or os.getenv("FLASHSLICE_DB_PATH", "data/flashslice.db"))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    name TEXT,
                    status TEXT NOT NULL,
                    user_request TEXT,
                    media_path TEXT,
                    final_text TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tool_calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    result_json TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(session_id)
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    metadata_json TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(session_id)
                );
                """
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(sessions)").fetchall()}
            if "media_path" not in columns:
                connection.execute("ALTER TABLE sessions ADD COLUMN media_path TEXT")
            if "name" not in columns:
                connection.execute("ALTER TABLE sessions ADD COLUMN name TEXT")

    @staticmethod
    def new_id() -> str:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"session_{stamp}_{secrets.token_hex(3)}"

    def create(self, user_request: str | None = None, name: str | None = None) -> dict[str, Any]:
        session_id = self.new_id()
        now = utc_now()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO sessions(session_id,name,status,user_request,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                (session_id, name or "新建会话", "created", user_request, now, now),
            )
        return self.get(session_id) or {"session_id": session_id, "status": "created"}

    def get(self, session_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        return dict(row) if row else None

    def list_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM sessions ORDER BY updated_at DESC, created_at DESC, rowid DESC LIMIT ?", (max(1, min(limit, 200)),)
            ).fetchall()
        return [dict(row) for row in rows]

    def update(self, session_id: str, *, status: str | None = None, user_request: str | None = None,
               media_path: str | None = None, final_text: str | None = None, error: str | None = None) -> None:
        fields: list[str] = []
        values: list[Any] = []
        for name, value in (("status", status), ("user_request", user_request), ("media_path", media_path), ("final_text", final_text), ("error", error)):
            if value is not None:
                fields.append(f"{name} = ?")
                values.append(value)
        if not fields:
            return
        fields.append("updated_at = ?")
        values.extend([utc_now(), session_id])
        with self._connect() as connection:
            connection.execute(f"UPDATE sessions SET {', '.join(fields)} WHERE session_id = ?", values)

    def rename(self, session_id: str, name: str) -> None:
        with self._connect() as connection:
            connection.execute("UPDATE sessions SET name = ?, updated_at = ? WHERE session_id = ?", (name, utc_now(), session_id))

    def delete(self, session_id: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            connection.execute("DELETE FROM tool_calls WHERE session_id = ?", (session_id,))
            connection.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))

    def record_tool_call(self, session_id: str, tool_name: str, arguments: dict[str, Any],
                         result: Any = None, status: str = "completed") -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                "INSERT INTO tool_calls(session_id,tool_name,arguments_json,result_json,status,created_at) VALUES(?,?,?,?,?,?)",
                (session_id, tool_name, json.dumps(arguments, ensure_ascii=False),
                 json.dumps(result, ensure_ascii=False) if result is not None else None, status, utc_now()),
            )
            return int(cursor.lastrowid)

    def list_tool_calls(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM tool_calls WHERE session_id = ? ORDER BY id", (session_id,)
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["arguments"] = json.loads(item.pop("arguments_json"))
            item["result"] = json.loads(item.pop("result_json")) if item.get("result_json") else None
            item.pop("result_json", None)
            result.append(item)
        return result

    def record_message(self, session_id: str, role: str, content: Any,
                       metadata: dict[str, Any] | None = None) -> int:
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)
        with self._connect() as connection:
            cursor = connection.execute(
                "INSERT INTO messages(session_id,role,content,metadata_json,created_at) VALUES(?,?,?,?,?)",
                (session_id, role, content,
                 json.dumps(metadata, ensure_ascii=False) if metadata is not None else None,
                 utc_now()),
            )
            return int(cursor.lastrowid)

    def list_messages(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM messages WHERE session_id = ? ORDER BY id", (session_id,)
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            metadata = item.pop("metadata_json", None)
            item["metadata"] = json.loads(metadata) if metadata else None
            result.append(item)
        return result

