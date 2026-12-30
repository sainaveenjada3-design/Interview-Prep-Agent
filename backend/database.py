import json
import hashlib
import secrets
import sqlite3
from typing import Any

import career_database
from database_support import connect_database as _connect, now_iso as _now

get_latest_career_analysis = career_database.get_latest_career_analysis
get_latest_career_recommendations = career_database.get_latest_career_recommendations
get_latest_career_roadmap = career_database.get_latest_career_roadmap
save_career_analysis = career_database.save_career_analysis
save_career_recommendations = career_database.save_career_recommendations
save_career_roadmap = career_database.save_career_roadmap
update_roadmap_milestone = career_database.update_roadmap_milestone


def initialize_database() -> None:
    with _connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT 'New practice session',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                visitor_id TEXT NOT NULL DEFAULT 'legacy'
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                feedback_json TEXT
            );
            CREATE TABLE IF NOT EXISTS browser_visitors (
                visitor_id TEXT PRIMARY KEY,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS user_context (
                visitor_id TEXT PRIMARY KEY,
                target_role TEXT NOT NULL DEFAULT '',
                topics_json TEXT NOT NULL DEFAULT '[]',
                weak_areas_json TEXT NOT NULL DEFAULT '[]',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS career_analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                visitor_id TEXT NOT NULL,
                input_json TEXT NOT NULL,
                result_json TEXT NOT NULL,
                match_score INTEGER NOT NULL CHECK (match_score BETWEEN 0 AND 100),
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS career_recommendations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                visitor_id TEXT NOT NULL,
                analysis_id INTEGER NOT NULL REFERENCES career_analyses(id) ON DELETE CASCADE,
                result_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS career_roadmaps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                visitor_id TEXT NOT NULL,
                analysis_id INTEGER NOT NULL REFERENCES career_analyses(id) ON DELETE CASCADE,
                duration_days INTEGER NOT NULL CHECK (duration_days IN (7, 15, 30, 60, 90)),
                available_hours_per_week REAL NOT NULL CHECK (available_hours_per_week > 0),
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS roadmap_milestones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                roadmap_id INTEGER NOT NULL REFERENCES career_roadmaps(id) ON DELETE CASCADE,
                week INTEGER NOT NULL,
                content_json TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1)),
                updated_at TEXT NOT NULL,
                UNIQUE (roadmap_id, week)
            );
            """
        )
        session_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(sessions)")
        }
        if "visitor_id" not in session_columns:
            connection.execute(
                "ALTER TABLE sessions ADD COLUMN visitor_id TEXT NOT NULL DEFAULT 'legacy'"
            )
        context_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(user_context)")
        }
        if context_columns and "visitor_id" not in context_columns:
            connection.execute("ALTER TABLE user_context RENAME TO legacy_user_context")
            connection.execute(
                """
                CREATE TABLE user_context (
                    visitor_id TEXT PRIMARY KEY,
                    target_role TEXT NOT NULL DEFAULT '',
                    topics_json TEXT NOT NULL DEFAULT '[]',
                    weak_areas_json TEXT NOT NULL DEFAULT '[]',
                    updated_at TEXT NOT NULL
                )
                """
            )


def create_browser_visitor(token: str) -> str:
    visitor_id = secrets.token_urlsafe(24)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with _connect() as connection:
        connection.execute(
            "INSERT INTO browser_visitors (visitor_id, token_hash, created_at) VALUES (?, ?, ?)",
            (visitor_id, token_hash, _now()),
        )
    return visitor_id


def get_browser_visitor(token: str) -> str | None:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with _connect() as connection:
        row = connection.execute(
            "SELECT visitor_id FROM browser_visitors WHERE token_hash = ?", (token_hash,)
        ).fetchone()
    return row["visitor_id"] if row else None


def create_session(visitor_id: str, title: str = "New practice session") -> dict[str, Any]:
    now = _now()
    with _connect() as connection:
        cursor = connection.execute(
            "INSERT INTO sessions (title, created_at, updated_at, visitor_id) VALUES (?, ?, ?, ?)",
            (title, now, now, visitor_id),
        )
        result = dict(connection.execute("SELECT * FROM sessions WHERE id = ?", (cursor.lastrowid,)).fetchone())
        result.pop("visitor_id", None)
        return result


def list_sessions(visitor_id: str) -> list[dict[str, Any]]:
    with _connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                """
                SELECT s.id, s.title, s.created_at, s.updated_at, COUNT(m.id) AS message_count
                FROM sessions s LEFT JOIN messages m ON m.session_id = s.id
                WHERE s.visitor_id = ?
                GROUP BY s.id ORDER BY s.updated_at DESC
                """,
                (visitor_id,),
            )
        ]


def get_session(session_id: int, visitor_id: str) -> dict[str, Any] | None:
    with _connect() as connection:
        session = connection.execute(
            "SELECT * FROM sessions WHERE id = ? AND visitor_id = ?",
            (session_id, visitor_id),
        ).fetchone()
        if session is None:
            return None
        result = dict(session)
        result.pop("visitor_id", None)
        result["messages"] = [
            _message_dict(row)
            for row in connection.execute(
                "SELECT * FROM messages WHERE session_id = ? ORDER BY id", (session_id,)
            )
        ]
        return result


def delete_session(session_id: int, visitor_id: str) -> bool:
    with _connect() as connection:
        cursor = connection.execute(
            "DELETE FROM sessions WHERE id = ? AND visitor_id = ?", (session_id, visitor_id)
        )
        return cursor.rowcount > 0


def get_context(visitor_id: str) -> dict[str, Any]:
    with _connect() as connection:
        row = connection.execute(
            "SELECT * FROM user_context WHERE visitor_id = ?", (visitor_id,)
        ).fetchone()
        if row is None:
            return {"target_role": "", "topics": [], "weak_areas": []}
        return {
            "target_role": row["target_role"],
            "topics": json.loads(row["topics_json"]),
            "weak_areas": json.loads(row["weak_areas_json"]),
        }


def update_context(
    visitor_id: str,
    target_role: str | None = None,
    topic: str | None = None,
    weak_areas: list[str] | None = None,
) -> None:
    context = get_context(visitor_id)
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
            INSERT INTO user_context
                (visitor_id, target_role, topics_json, weak_areas_json, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(visitor_id) DO UPDATE SET
                target_role = excluded.target_role,
                topics_json = excluded.topics_json,
                weak_areas_json = excluded.weak_areas_json,
                updated_at = excluded.updated_at
            """,
            (
                visitor_id,
                context["target_role"],
                json.dumps(context["topics"]),
                json.dumps(context["weak_areas"]),
                _now(),
            ),
        )


def add_message(
    visitor_id: str,
    session_id: int,
    role: str,
    content: str,
    feedback: dict[str, Any] | None = None,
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
        connection.execute(
            "UPDATE sessions SET updated_at = ? WHERE id = ? AND visitor_id = ?",
            (now, session_id, visitor_id),
        )
        if role == "user":
            title = content.strip().replace("\n", " ")[:64]
            connection.execute(
                """
                UPDATE sessions SET title = ?
                WHERE id = ? AND visitor_id = ? AND title = 'New practice session'
                """,
                (title or "New practice session", session_id, visitor_id),
            )
        row = connection.execute("SELECT * FROM messages WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return _message_dict(row)


def get_recent_messages(session_id: int, visitor_id: str, limit: int = 20) -> list[dict[str, str]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT role, content FROM messages
            WHERE session_id = ? AND EXISTS (
                SELECT 1 FROM sessions
                WHERE sessions.id = messages.session_id AND sessions.visitor_id = ?
            )
            ORDER BY id DESC LIMIT ?
            """,
            (session_id, visitor_id, limit),
        ).fetchall()
    return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]


def get_full_transcript(visitor_id: str) -> list[dict[str, Any]]:
    with _connect() as connection:
        return [
            {**_message_dict(row), "session_title": row["session_title"]}
            for row in connection.execute(
                """
                SELECT m.*, s.title AS session_title
                FROM messages m JOIN sessions s ON s.id = m.session_id
                WHERE s.visitor_id = ? ORDER BY m.created_at, m.id
                """,
                (visitor_id,),
            )
        ]


def get_interview_evidence(visitor_id: str) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT m.role, m.content, m.feedback_json, m.created_at
            FROM messages m JOIN sessions s ON s.id = m.session_id
            WHERE s.visitor_id = ? ORDER BY m.id DESC LIMIT 60
            """,
            (visitor_id,),
        ).fetchall()
    evidence = []
    for row in reversed(rows):
        item: dict[str, Any] = {
            "role": row["role"],
            "content": row["content"][:1800],
            "created_at": row["created_at"],
        }
        if row["feedback_json"]:
            item["feedback"] = json.loads(row["feedback_json"])
        evidence.append(item)
    return evidence


def get_scored_interview_count(visitor_id: str) -> int:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT m.feedback_json
            FROM messages m JOIN sessions s ON s.id = m.session_id
            WHERE s.visitor_id = ? AND m.role = 'assistant'
            AND m.feedback_json IS NOT NULL
            """,
            (visitor_id,),
        ).fetchall()
    return sum(
        1
        for row in rows
        if json.loads(row["feedback_json"]).get("score") is not None
    )


def reset_memory(visitor_id: str) -> None:
    with _connect() as connection:
        connection.execute("DELETE FROM sessions WHERE visitor_id = ?", (visitor_id,))
        connection.execute("DELETE FROM user_context WHERE visitor_id = ?", (visitor_id,))
        connection.execute("DELETE FROM career_recommendations WHERE visitor_id = ?", (visitor_id,))
        connection.execute("DELETE FROM career_roadmaps WHERE visitor_id = ?", (visitor_id,))
        connection.execute("DELETE FROM career_analyses WHERE visitor_id = ?", (visitor_id,))


def _message_dict(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    feedback = result.pop("feedback_json", None)
    result["feedback"] = json.loads(feedback) if feedback else None
    return result
