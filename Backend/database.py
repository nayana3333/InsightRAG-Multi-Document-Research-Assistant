"""SQLite persistence. Every query is scoped to the owning user (tenant isolation)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime

from settings import get_settings

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL COLLATE NOCASE UNIQUE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    file_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_message TEXT NOT NULL DEFAULT '',
    message_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    file_name TEXT NOT NULL,
    stored_name TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    page_count INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (chat_id, content_hash)
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    type TEXT NOT NULL CHECK (type IN ('human', 'ai')),
    text TEXT NOT NULL,
    sources_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evaluation_runs (
    id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    metrics_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_conversations_owner ON conversations(owner_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_documents_chat ON documents(chat_id, owner_id, created_at);
CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, id);
CREATE INDEX IF NOT EXISTS idx_evaluations_owner ON evaluation_runs(owner_id, created_at);
"""


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


@contextmanager
def connect():
    connection = sqlite3.connect(get_settings().database_path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database() -> None:
    path = get_settings().database_path
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect() as connection:
        connection.execute("PRAGMA journal_mode=WAL")  # persistent; set once, not per query
        connection.executescript(SCHEMA)
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def database_is_ready() -> bool:
    try:
        with connect() as connection:
            connection.execute("SELECT 1 FROM users LIMIT 1").fetchall()
        return True
    except sqlite3.Error:
        return False


# --------------------------------------------------------------------------- users


def create_user(email: str, name: str, password_hash: str) -> dict:
    user_id = f"usr_{uuid.uuid4().hex}"
    with connect() as connection:
        connection.execute(
            "INSERT INTO users (id, email, name, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, email.lower(), name, password_hash, utc_now()),
        )
    return get_user_by_id(user_id)


def get_user_by_email(email: str) -> dict | None:
    with connect() as connection:
        row = connection.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    return dict(row) if row else None


def get_user_by_id(user_id: str) -> dict | None:
    with connect() as connection:
        row = connection.execute("SELECT id, email, name, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


# --------------------------------------------------------------------- workspaces


def create_workspace(owner_id: str, chat_id: str, file_name: str) -> None:
    now = utc_now()
    with connect() as connection:
        connection.execute(
            "INSERT INTO conversations (id, owner_id, file_name, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (chat_id, owner_id, file_name, now, now),
        )


def get_conversation(owner_id: str, chat_id: str) -> dict | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM conversations WHERE id = ? AND owner_id = ?", (chat_id, owner_id)
        ).fetchone()
    return dict(row) if row else None


def list_conversations(owner_id: str) -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT c.id, c.file_name, c.created_at, c.updated_at, c.last_message,
                   c.message_count, COUNT(d.id) AS document_count
            FROM conversations c LEFT JOIN documents d ON d.chat_id = c.id
            WHERE c.owner_id = ? GROUP BY c.id ORDER BY c.updated_at DESC
            """,
            (owner_id,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "fileName": row["file_name"],
            "timestamp": row["created_at"],
            "updatedAt": row["updated_at"],
            "lastMessage": row["last_message"],
            "messageCount": row["message_count"],
            "documentCount": row["document_count"],
        }
        for row in rows
    ]


def delete_conversation(owner_id: str, chat_id: str) -> bool:
    with connect() as connection:
        cursor = connection.execute("DELETE FROM conversations WHERE id = ? AND owner_id = ?", (chat_id, owner_id))
    return cursor.rowcount > 0


# ----------------------------------------------------------------------- documents


def _document_row(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "fileName": row["file_name"],
        "storedName": row["stored_name"],
        "createdAt": row["created_at"],
        "status": "ready",
        "contentHash": row["content_hash"],
        "byteSize": row["byte_size"],
        "pageCount": row["page_count"],
    }


def create_document(
    owner_id: str,
    chat_id: str,
    document_id: str,
    file_name: str,
    stored_name: str,
    content_hash: str,
    byte_size: int,
    page_count: int,
) -> None:
    with connect() as connection:
        owned = connection.execute(
            "SELECT 1 FROM conversations WHERE id = ? AND owner_id = ?", (chat_id, owner_id)
        ).fetchone()
        if not owned:
            raise LookupError("Workspace not found.")
        connection.execute(
            """
            INSERT INTO documents
            (id, chat_id, owner_id, file_name, stored_name, content_hash, byte_size, page_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                document_id,
                chat_id,
                owner_id,
                file_name,
                stored_name,
                content_hash,
                byte_size,
                page_count,
                utc_now(),
            ),
        )


def list_documents(owner_id: str, chat_id: str) -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM documents WHERE chat_id = ? AND owner_id = ? ORDER BY created_at, id",
            (chat_id, owner_id),
        ).fetchall()
    return [_document_row(row) for row in rows]


def document_hash_exists(owner_id: str, chat_id: str, content_hash: str) -> bool:
    with connect() as connection:
        row = connection.execute(
            "SELECT 1 FROM documents WHERE owner_id = ? AND chat_id = ? AND content_hash = ?",
            (owner_id, chat_id, content_hash),
        ).fetchone()
    return row is not None


def delete_document(owner_id: str, chat_id: str, document_id: str) -> bool:
    with connect() as connection:
        cursor = connection.execute(
            "DELETE FROM documents WHERE id = ? AND chat_id = ? AND owner_id = ?",
            (document_id, chat_id, owner_id),
        )
    return cursor.rowcount > 0


# ------------------------------------------------------------------------ messages


def append_messages(owner_id: str, chat_id: str, messages: list[tuple[str, str, list | None]]) -> None:
    """Persists several ``(type, text, sources)`` messages atomically.

    A question and its answer are stored together, so a failure can never leave
    a question without an answer in the history.
    """
    now = utc_now()
    with connect() as connection:
        owned = connection.execute(
            "SELECT 1 FROM conversations WHERE id = ? AND owner_id = ?", (chat_id, owner_id)
        ).fetchone()
        if not owned:
            raise LookupError("Workspace not found.")
        for message_type, text, sources in messages:
            connection.execute(
                "INSERT INTO messages (chat_id, type, text, sources_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (chat_id, message_type, text, json.dumps(sources or []), now),
            )
        connection.execute(
            """
            UPDATE conversations SET last_message = ?, message_count = message_count + ?, updated_at = ?
            WHERE id = ? AND owner_id = ?
            """,
            (messages[-1][1][:300], len(messages), now, chat_id, owner_id),
        )


def get_messages(owner_id: str, chat_id: str) -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT m.id, m.type, m.text, m.sources_json, m.created_at
            FROM messages m JOIN conversations c ON c.id = m.chat_id
            WHERE m.chat_id = ? AND c.owner_id = ? ORDER BY m.id
            """,
            (chat_id, owner_id),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "type": row["type"],
            "text": row["text"],
            "sources": json.loads(row["sources_json"]),
            "createdAt": row["created_at"],
        }
        for row in rows
    ]


# ------------------------------------------------------------------- evaluations


def save_evaluation(owner_id: str, chat_id: str, metrics: dict) -> str:
    evaluation_id = f"eval_{uuid.uuid4().hex}"
    with connect() as connection:
        connection.execute(
            "INSERT INTO evaluation_runs (id, chat_id, owner_id, metrics_json, created_at) VALUES (?, ?, ?, ?, ?)",
            (evaluation_id, chat_id, owner_id, json.dumps(metrics), utc_now()),
        )
    return evaluation_id


def list_evaluations(owner_id: str) -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT id, chat_id, metrics_json, created_at FROM evaluation_runs "
            "WHERE owner_id = ? ORDER BY created_at DESC",
            (owner_id,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "chatId": row["chat_id"],
            "createdAt": row["created_at"],
            **json.loads(row["metrics_json"]),
        }
        for row in rows
    ]
