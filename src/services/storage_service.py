"""
SQLite-backed local persistence for LockIn.

This is the single local database file for the app (also shared by
src/services/lock_service.py for its crash-recovery lock_state table).
Every method opens and closes a short-lived connection — this is a
single-process desktop app with small, infrequent writes, so a
connection pool would be unwarranted complexity.
"""

import datetime
import json
import sqlite3
from dataclasses import dataclass
from typing import List, Optional

from src.models.todo_model import Task
from src.utils.helpers import get_app_base_dir

DB_PATH = get_app_base_dir() / "lockin.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS todos (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    is_completed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    duration_seconds INTEGER NOT NULL,
    ended_at TEXT,
    completed_normally INTEGER
);
"""


@dataclass
class SessionStats:
    total_completed: int = 0
    total_focus_seconds: int = 0
    current_streak_days: int = 0


class StorageService:
    """Local SQLite persistence for app settings and the todo list."""

    @staticmethod
    def _connect() -> sqlite3.Connection:
        return sqlite3.connect(str(DB_PATH))

    @classmethod
    def init_db(cls):
        """Creates all tables this service owns if they don't already exist.
        Must be called once at application startup before any other method."""
        conn = cls._connect()
        try:
            conn.executescript(_SCHEMA)
            conn.commit()
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Settings (key-value)
    # ------------------------------------------------------------------
    @classmethod
    def get_setting(cls, key: str, default: Optional[str] = None) -> Optional[str]:
        conn = cls._connect()
        try:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row[0] if row else default
        finally:
            conn.close()

    @classmethod
    def set_setting(cls, key: str, value: str):
        conn = cls._connect()
        try:
            with conn:
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, value),
                )
        finally:
            conn.close()

    @classmethod
    def get_setting_list(cls, key: str) -> List[str]:
        """Reads a settings value stored as a JSON array of strings."""
        raw = cls.get_setting(key)
        if not raw:
            return []
        try:
            data = json.loads(raw)
            return [str(v) for v in data] if isinstance(data, list) else []
        except (json.JSONDecodeError, TypeError):
            return []

    @classmethod
    def set_setting_list(cls, key: str, values: List[str]):
        cls.set_setting(key, json.dumps(list(values)))

    # ------------------------------------------------------------------
    # Todos
    # ------------------------------------------------------------------
    @classmethod
    def load_todos(cls) -> List[Task]:
        conn = cls._connect()
        try:
            rows = conn.execute(
                "SELECT id, title, is_completed, created_at FROM todos "
                "ORDER BY sort_order ASC, created_at ASC"
            ).fetchall()
            return [
                Task(id=r[0], title=r[1], is_completed=bool(r[2]), created_at=r[3])
                for r in rows
            ]
        finally:
            conn.close()

    @classmethod
    def replace_all_todos(cls, tasks: List[Task]):
        """Overwrites the todos table with the given list, preserving order.
        The list is always small (a per-user focus checklist), so a full
        replace on every change is simpler and safe than diffing rows."""
        conn = cls._connect()
        try:
            with conn:
                conn.execute("DELETE FROM todos")
                conn.executemany(
                    "INSERT INTO todos (id, title, is_completed, created_at, sort_order) "
                    "VALUES (?, ?, ?, ?, ?)",
                    [
                        (t.id, t.title, int(t.is_completed), t.created_at, idx)
                        for idx, t in enumerate(tasks)
                    ],
                )
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Session history
    # ------------------------------------------------------------------
    @classmethod
    def start_session_record(cls, duration_seconds: int) -> int:
        """Logs the start of a focus session and returns its row id."""
        conn = cls._connect()
        try:
            with conn:
                cursor = conn.execute(
                    "INSERT INTO sessions (started_at, duration_seconds, ended_at, completed_normally) "
                    "VALUES (?, ?, NULL, NULL)",
                    (datetime.datetime.now().isoformat(), duration_seconds),
                )
                return cursor.lastrowid
        finally:
            conn.close()

    @classmethod
    def complete_session_record(cls, session_id: int):
        """Marks a session as having completed its full countdown normally."""
        conn = cls._connect()
        try:
            with conn:
                conn.execute(
                    "UPDATE sessions SET ended_at = ?, completed_normally = 1 WHERE id = ?",
                    (datetime.datetime.now().isoformat(), session_id),
                )
        finally:
            conn.close()

    @classmethod
    def recover_abandoned_sessions(cls):
        """
        Must be called once at application startup. Any session row still
        missing an end time is one whose process died before it could
        complete or be marked — self-heals it as 'interrupted' rather than
        leaving it open forever, mirroring the crash-recovery pattern used
        by lock_service and block_service.
        """
        conn = cls._connect()
        try:
            with conn:
                conn.execute(
                    "UPDATE sessions SET ended_at = ?, completed_normally = 0 "
                    "WHERE ended_at IS NULL",
                    (datetime.datetime.now().isoformat(),),
                )
        finally:
            conn.close()

    @classmethod
    def get_session_stats(cls) -> SessionStats:
        conn = cls._connect()
        try:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(duration_seconds), 0) "
                "FROM sessions WHERE completed_normally = 1"
            ).fetchone()
            total_completed, total_focus_seconds = row[0], row[1]

            date_rows = conn.execute(
                "SELECT DISTINCT date(started_at) FROM sessions "
                "WHERE completed_normally = 1 ORDER BY date(started_at) DESC"
            ).fetchall()
        finally:
            conn.close()

        completed_dates = {datetime.date.fromisoformat(r[0]) for r in date_rows}
        streak = 0
        cursor_date = datetime.date.today()
        while cursor_date in completed_dates:
            streak += 1
            cursor_date -= datetime.timedelta(days=1)

        return SessionStats(
            total_completed=total_completed,
            total_focus_seconds=total_focus_seconds,
            current_streak_days=streak,
        )

    @classmethod
    def clear_session_history(cls):
        conn = cls._connect()
        try:
            with conn:
                conn.execute("DELETE FROM sessions")
        finally:
            conn.close()
