import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def database_path() -> Path:
    if os.getenv("VERCEL"):
        return Path("/tmp/interview_coach.db")

    return Path(os.getenv("DATABASE_PATH", "./interview_coach.db"))


def connect_database() -> sqlite3.Connection:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
