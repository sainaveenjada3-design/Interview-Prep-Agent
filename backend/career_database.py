import json
import sqlite3
from typing import Any

from database_support import connect_database, now_iso


def save_career_analysis(
    visitor_id: str, input_data: dict[str, Any], result: dict[str, Any]
) -> int:
    with connect_database() as connection:
        cursor = connection.execute(
            """
            INSERT INTO career_analyses
                (visitor_id, input_json, result_json, match_score, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                visitor_id,
                json.dumps(input_data),
                json.dumps(result),
                result["match_score"],
                now_iso(),
            ),
        )
        if cursor.lastrowid is None:
            raise sqlite3.DatabaseError("Could not retrieve the career analysis ID.")
        return cursor.lastrowid


def get_latest_career_analysis(visitor_id: str) -> dict[str, Any] | None:
    with connect_database() as connection:
        row = connection.execute(
            """
            SELECT id, input_json, result_json, match_score, created_at
            FROM career_analyses WHERE visitor_id = ? ORDER BY id DESC LIMIT 1
            """,
            (visitor_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "input": json.loads(row["input_json"]),
        "result": json.loads(row["result_json"]),
        "match_score": row["match_score"],
        "created_at": row["created_at"],
    }


def save_career_recommendations(
    visitor_id: str, analysis_id: int, result: dict[str, Any]
) -> int:
    with connect_database() as connection:
        cursor = connection.execute(
            """
            INSERT INTO career_recommendations
                (visitor_id, analysis_id, result_json, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (visitor_id, analysis_id, json.dumps(result), now_iso()),
        )
        if cursor.lastrowid is None:
            raise sqlite3.DatabaseError("Could not retrieve the course recommendation ID.")
        return cursor.lastrowid


def get_latest_career_recommendations(visitor_id: str) -> dict[str, Any] | None:
    with connect_database() as connection:
        row = connection.execute(
            """
            SELECT cr.id, cr.analysis_id, cr.result_json, cr.created_at
            FROM career_recommendations cr
            JOIN career_analyses ca ON ca.id = cr.analysis_id
            WHERE cr.visitor_id = ? AND ca.visitor_id = ?
                AND cr.analysis_id = (
                    SELECT MAX(id) FROM career_analyses WHERE visitor_id = ?
                )
            ORDER BY cr.id DESC LIMIT 1
            """,
            (visitor_id, visitor_id, visitor_id),
        ).fetchone()
    if row is None:
        return None
    result = json.loads(row["result_json"])
    return {
        "id": row["id"],
        "analysis_id": row["analysis_id"],
        "created_at": row["created_at"],
        **result,
    }


def save_career_roadmap(
    visitor_id: str,
    analysis_id: int,
    duration_days: int,
    available_hours_per_week: float,
    title: str,
    milestones: list[dict[str, Any]],
) -> int:
    now = now_iso()
    with connect_database() as connection:
        cursor = connection.execute(
            """
            INSERT INTO career_roadmaps
                (visitor_id, analysis_id, duration_days, available_hours_per_week,
                 title, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                visitor_id,
                analysis_id,
                duration_days,
                available_hours_per_week,
                title,
                now,
                now,
            ),
        )
        if cursor.lastrowid is None:
            raise sqlite3.DatabaseError("Could not retrieve the roadmap ID.")
        roadmap_id = cursor.lastrowid
        connection.executemany(
            """
            INSERT INTO roadmap_milestones
                (roadmap_id, week, content_json, completed, updated_at)
            VALUES (?, ?, ?, 0, ?)
            """,
            [
                (roadmap_id, index, json.dumps(milestone), now)
                for index, milestone in enumerate(milestones, start=1)
            ],
        )
        return roadmap_id


def get_latest_career_roadmap(visitor_id: str) -> dict[str, Any] | None:
    with connect_database() as connection:
        roadmap = connection.execute(
            """
            SELECT * FROM career_roadmaps
            WHERE visitor_id = ? AND analysis_id = (
                SELECT MAX(id) FROM career_analyses WHERE visitor_id = ?
            )
            ORDER BY id DESC LIMIT 1
            """,
            (visitor_id, visitor_id),
        ).fetchone()
        if roadmap is None:
            return None
        milestones = connection.execute(
            """
            SELECT id, week, content_json, completed
            FROM roadmap_milestones WHERE roadmap_id = ? ORDER BY week
            """,
            (roadmap["id"],),
        ).fetchall()
    return _roadmap_dict(roadmap, milestones)


def update_roadmap_milestone(
    visitor_id: str, milestone_id: int, completed: bool
) -> dict[str, Any] | None:
    now = now_iso()
    with connect_database() as connection:
        row = connection.execute(
            """
            SELECT m.roadmap_id
            FROM roadmap_milestones m
            JOIN career_roadmaps r ON r.id = m.roadmap_id
            WHERE m.id = ? AND r.visitor_id = ?
                AND r.analysis_id = (
                    SELECT MAX(id) FROM career_analyses WHERE visitor_id = ?
                )
            """,
            (milestone_id, visitor_id, visitor_id),
        ).fetchone()
        if row is None:
            return None
        roadmap_id = row["roadmap_id"]
        connection.execute(
            "UPDATE roadmap_milestones SET completed = ?, updated_at = ? WHERE id = ?",
            (int(completed), now, milestone_id),
        )
        connection.execute(
            "UPDATE career_roadmaps SET updated_at = ? WHERE id = ?",
            (now, roadmap_id),
        )
        roadmap_row = connection.execute(
            "SELECT * FROM career_roadmaps WHERE id = ?", (roadmap_id,)
        ).fetchone()
        rows = connection.execute(
            """
            SELECT id, week, content_json, completed
            FROM roadmap_milestones WHERE roadmap_id = ? ORDER BY week
            """,
            (roadmap_id,),
        ).fetchall()
    return _roadmap_dict(roadmap_row, rows)


def _roadmap_dict(
    roadmap: sqlite3.Row, milestones: list[sqlite3.Row]
) -> dict[str, Any]:
    return {
        "id": roadmap["id"],
        "analysis_id": roadmap["analysis_id"],
        "duration_days": roadmap["duration_days"],
        "available_hours_per_week": roadmap["available_hours_per_week"],
        "title": roadmap["title"],
        "created_at": roadmap["created_at"],
        "updated_at": roadmap["updated_at"],
        "progress_percentage": round(
            100 * sum(milestone["completed"] for milestone in milestones) / len(milestones)
        ) if milestones else 0,
        "milestones": [
            {
                "id": milestone["id"],
                "week": milestone["week"],
                **json.loads(milestone["content_json"]),
                "completed": bool(milestone["completed"]),
            }
            for milestone in milestones
        ],
    }
