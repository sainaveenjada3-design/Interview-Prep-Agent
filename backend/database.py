import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _database_path() -> Path:
    if os.getenv("VERCEL"):
        return Path("/tmp/interview_coach.db")

    return Path(os.getenv("DATABASE_PATH", "./interview_coach.db"))


def _connect() -> sqlite3.Connection:
    database_path = _database_path()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def initialize_database() -> None:
    with _connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT 'New practice session',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                feedback_json TEXT
            );
            CREATE TABLE IF NOT EXISTS user_context (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                target_role TEXT NOT NULL DEFAULT '',
                topics_json TEXT NOT NULL DEFAULT '[]',
                weak_areas_json TEXT NOT NULL DEFAULT '[]',
                updated_at TEXT NOT NULL
            );
            INSERT OR IGNORE INTO user_context (id, updated_at) VALUES (1, CURRENT_TIMESTAMP);
            """
        )


def create_session(title: str = "New practice session") -> dict[str, Any]:
    now = _now()
    with _connect() as connection:
        cursor = connection.execute(
            "INSERT INTO sessions (title, created_at, updated_at) VALUES (?, ?, ?)",
            (title, now, now),
        )
        return dict(connection.execute("SELECT * FROM sessions WHERE id = ?", (cursor.lastrowid,)).fetchone())


def list_sessions() -> list[dict[str, Any]]:
    with _connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                """
                SELECT s.*, COUNT(m.id) AS message_count
                FROM sessions s LEFT JOIN messages m ON m.session_id = s.id
                GROUP BY s.id ORDER BY s.updated_at DESC
                """
            )
        ]


def get_session(session_id: int) -> dict[str, Any] | None:
    with _connect() as connection:
        session = connection.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if session is None:
            return None
        result = dict(session)
        result["messages"] = [
            _message_dict(row)
            for row in connection.execute(
                "SELECT * FROM messages WHERE session_id = ? ORDER BY id", (session_id,)
            )
        ]
        return result


def delete_session(session_id: int) -> bool:
    with _connect() as connection:
        cursor = connection.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        return cursor.rowcount > 0


def get_context() -> dict[str, Any]:
    with _connect() as connection:
        row = connection.execute("SELECT * FROM user_context WHERE id = 1").fetchone()
        if row is None:
            return {"target_role": "", "topics": [], "weak_areas": []}
        return {
            "target_role": row["target_role"],
            "topics": json.loads(row["topics_json"]),
            "weak_areas": json.loads(row["weak_areas_json"]),
        }


def update_context(
    target_role: str | None = None,
    topic: str | None = None,
    weak_areas: list[str] | None = None,
) -> None:
    context = get_context()
    if target_role is not None:
        context["target_role"] = target_role.strip()
    if topic:
        topic = topic.strip()
        if topic and topic.lower() not in {item.lower() for item in context["topics"]}:
            context["topics"] = (context["topics"] + [topic])[-30:]
    if weak_areas:
        known = {item.lower() for item in context["weak_areas"]}
        context["weak_areas"] = (
            context["weak_areas"]
            + [item.strip() for item in weak_areas if item.strip() and item.lower() not in known]
        )[-30:]
    with _connect() as connection:
        connection.execute(
            """
            UPDATE user_context
            SET target_role = ?, topics_json = ?, weak_areas_json = ?, updated_at = ?
            WHERE id = 1
            """,
            (
                context["target_role"],
                json.dumps(context["topics"]),
                json.dumps(context["weak_areas"]),
                _now(),
            ),
        )


def add_message(
    session_id: int, role: str, content: str, feedback: dict[str, Any] | None = None
) -> dict[str, Any]:
    now = _now()
    with _connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO messages (session_id, role, content, created_at, feedback_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, role, content, now, json.dumps(feedback) if feedback else None),
        )
        connection.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))
        if role == "user":
            title = content.strip().replace("\n", " ")[:64]
            connection.execute(
                """
                UPDATE sessions SET title = ?
                WHERE id = ? AND title = 'New practice session'
                """,
                (title or "New practice session", session_id),
            )
        row = connection.execute("SELECT * FROM messages WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return _message_dict(row)


def get_recent_messages(session_id: int, limit: int = 20) -> list[dict[str, str]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT role, content FROM messages
            WHERE session_id = ? ORDER BY id DESC LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
    return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]


def get_full_transcript() -> list[dict[str, Any]]:
    with _connect() as connection:
        return [
            {**_message_dict(row), "session_title": row["session_title"]}
            for row in connection.execute(
                """
                SELECT m.*, s.title AS session_title
                FROM messages m JOIN sessions s ON s.id = m.session_id
                ORDER BY m.created_at, m.id
                """
            )
        ]


def reset_memory() -> None:
    with _connect() as connection:
        connection.execute("DELETE FROM sessions")
        connection.execute(
            """
            UPDATE user_context
            SET target_role = '', topics_json = '[]', weak_areas_json = '[]', updated_at = ?
            WHERE id = 1
            """,
            (_now(),),
        )


def _message_dict(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    feedback = result.pop("feedback_json", None)
    result["feedback"] = json.loads(feedback) if feedback else None
    return result
