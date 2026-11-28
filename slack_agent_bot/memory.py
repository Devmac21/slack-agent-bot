"""SQLite-backed per-thread conversation memory and uploaded-document store."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_key TEXT NOT NULL,
    role TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_messages_thread ON messages(thread_key, id);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_key TEXT NOT NULL,
    filename TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_documents_thread ON documents(thread_key, id);
"""


def thread_key(channel: str, thread_ts: str) -> str:
    return f"{channel}:{thread_ts}"


class Memory:
    """Stores chat messages (OpenAI chat format) and extracted document text per Slack thread."""

    def __init__(self, path: str = ":memory:") -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(SCHEMA)

    def add_message(self, key: str, message: dict) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO messages (thread_key, role, payload) VALUES (?, ?, ?)",
                (key, message["role"], json.dumps(message)),
            )

    def get_history(self, key: str, limit: int = 30) -> list[dict]:
        """Return the most recent `limit` messages, oldest first.

        The window never starts with an orphaned tool result, which chat APIs reject.
        """
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload FROM messages WHERE thread_key = ? ORDER BY id DESC LIMIT ?",
                (key, limit),
            ).fetchall()
        messages = [json.loads(r[0]) for r in reversed(rows)]
        while messages and messages[0]["role"] == "tool":
            messages.pop(0)
        return messages

    def add_document(self, key: str, filename: str, text: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO documents (thread_key, filename, text) VALUES (?, ?, ?)",
                (key, filename, text),
            )

    def get_documents(self, key: str) -> list[tuple[str, str]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT filename, text FROM documents WHERE thread_key = ? ORDER BY id", (key,)
            ).fetchall()
        return [(r[0], r[1]) for r in rows]

    def clear_thread(self, key: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM messages WHERE thread_key = ?", (key,))
            self._conn.execute("DELETE FROM documents WHERE thread_key = ?", (key,))
