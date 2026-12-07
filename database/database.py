"""Database initialization and connection helpers (PostgreSQL via DATABASE_URL or SQLite)."""

import os
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any

from config import Config


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_postgres_url(url: str | None) -> bool:
    return bool(url and url.startswith(("postgres://", "postgresql://")))


def _normalize_pg_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://") :]
    return url


def _translate_sql_for_postgres(sql: str) -> tuple[str, bool]:
    """Translate SQLite parameter placeholders and minor syntax to PostgreSQL."""
    translated = sql.replace("?", "%s")
    if "INSERT OR IGNORE INTO settings" in translated:
        translated = translated.replace("INSERT OR IGNORE INTO settings", "INSERT INTO settings")
        translated = translated.rstrip().rstrip(";") + " ON CONFLICT (key) DO NOTHING"

    needs_returning = False
    stripped = translated.lstrip().upper()
    if stripped.startswith("INSERT INTO ") and "RETURNING " not in stripped:
        if re.match(r"^\s*INSERT\s+INTO\s+(detections|alerts)\b", translated, re.IGNORECASE):
            translated = translated.rstrip().rstrip(";") + " RETURNING id"
            needs_returning = True

    return translated, needs_returning


class _PgCursorWrapper:
    """Wraps a psycopg cursor to provide sqlite3-compatible lastrowid and fetch methods."""

    def __init__(self, cursor: Any, lastrowid: int | None = None) -> None:
        self._cursor = cursor
        self.lastrowid = lastrowid

    def fetchone(self) -> Any:
        return self._cursor.fetchone()

    def fetchall(self) -> list[Any]:
        return self._cursor.fetchall()


class _PgConnectionWrapper:
    """Wraps a psycopg connection to match the sqlite3.Connection API used by services."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> _PgCursorWrapper:
        pg_sql, needs_returning = _translate_sql_for_postgres(sql)
        cur = self._conn.cursor()
        cur.execute(pg_sql, params or ())
        last_id = None
        if needs_returning:
            row = cur.fetchone()
            if row and "id" in row:
                last_id = row["id"]
        return _PgCursorWrapper(cur, lastrowid=last_id)

    def cursor(self) -> Any:
        return self._conn.cursor()

    def commit(self) -> None:
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()


def get_db_connection(db_path: str | None = None) -> Any:
    """Open a PostgreSQL connection if DATABASE_URL is set, otherwise SQLite."""
    db_url = (Config.DATABASE_URL or "").strip()
    if _is_postgres_url(db_url):
        import psycopg
        from psycopg.rows import dict_row

        conn = psycopg.connect(_normalize_pg_url(db_url), row_factory=dict_row)
        return _PgConnectionWrapper(conn)

    target_path = db_path or Config.DATABASE_PATH
    conn = sqlite3.connect(target_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str | None = None) -> None:
    """Create database tables and seed initial defaults if empty."""
    db_url = (Config.DATABASE_URL or "").strip()
    is_pg = _is_postgres_url(db_url)

    if not is_pg:
        target_path = db_path or Config.DATABASE_PATH
        os.makedirs(os.path.dirname(target_path), exist_ok=True)

    conn = get_db_connection(db_path)
    try:
        if is_pg:
            pg_statements = [
                """
                CREATE TABLE IF NOT EXISTS cameras (
                    id SERIAL PRIMARY KEY,
                    camera_id TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    ip_address TEXT NOT NULL DEFAULT '',
                    homepage_url TEXT NOT NULL DEFAULT '',
                    stream_url TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'NOT_CONFIGURED',
                    is_configured INTEGER NOT NULL DEFAULT 0,
                    last_seen TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS detections (
                    id SERIAL PRIMARY KEY,
                    camera_id TEXT NOT NULL,
                    object_class TEXT NOT NULL,
                    confidence REAL,
                    status TEXT NOT NULL DEFAULT 'DETECTED',
                    bbox_json TEXT NOT NULL DEFAULT '',
                    evidence_image TEXT NOT NULL DEFAULT '',
                    detected_at TEXT NOT NULL
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS alerts (
                    id SERIAL PRIMARY KEY,
                    camera_id TEXT NOT NULL,
                    alert_type TEXT NOT NULL,
                    severity TEXT NOT NULL DEFAULT 'MEDIUM',
                    message TEXT NOT NULL DEFAULT '',
                    acknowledged INTEGER NOT NULL DEFAULT 0,
                    acknowledged_at TEXT,
                    created_at TEXT NOT NULL
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS event_history (
                    id SERIAL PRIMARY KEY,
                    camera_id TEXT NOT NULL,
                    event_category TEXT NOT NULL,
                    object_detected TEXT NOT NULL DEFAULT '',
                    details TEXT NOT NULL DEFAULT '',
                    evidence_image TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS gateways (
                    id SERIAL PRIMARY KEY,
                    device_id TEXT UNIQUE NOT NULL,
                    camera_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    token_hash TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'OFFLINE',
                    ai_status TEXT NOT NULL DEFAULT 'AI Detection Not Configured',
                    ai_model TEXT NOT NULL DEFAULT '',
                    last_heartbeat TEXT,
                    last_frame_at TEXT,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """,
                "CREATE INDEX IF NOT EXISTS idx_detections_detected_at ON detections (detected_at DESC)",
                "CREATE INDEX IF NOT EXISTS idx_alerts_created_at ON alerts (created_at DESC)",
                "CREATE INDEX IF NOT EXISTS idx_history_created_at ON event_history (created_at DESC)",
            ]
            for stmt in pg_statements:
                conn.execute(stmt)
        else:
            cursor = conn.cursor()
            cursor.executescript(
                """
                CREATE TABLE IF NOT EXISTS cameras (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    camera_id TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    ip_address TEXT NOT NULL DEFAULT '',
                    homepage_url TEXT NOT NULL DEFAULT '',
                    stream_url TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'NOT_CONFIGURED',
                    is_configured INTEGER NOT NULL DEFAULT 0,
                    last_seen TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS detections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    camera_id TEXT NOT NULL,
                    object_class TEXT NOT NULL,
                    confidence REAL,
                    status TEXT NOT NULL DEFAULT 'DETECTED',
                    bbox_json TEXT NOT NULL DEFAULT '',
                    evidence_image TEXT NOT NULL DEFAULT '',
                    detected_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    camera_id TEXT NOT NULL,
                    alert_type TEXT NOT NULL,
                    severity TEXT NOT NULL DEFAULT 'MEDIUM',
                    message TEXT NOT NULL DEFAULT '',
                    acknowledged INTEGER NOT NULL DEFAULT 0,
                    acknowledged_at TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS event_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    camera_id TEXT NOT NULL,
                    event_category TEXT NOT NULL,
                    object_detected TEXT NOT NULL DEFAULT '',
                    details TEXT NOT NULL DEFAULT '',
                    evidence_image TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS gateways (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT UNIQUE NOT NULL,
                    camera_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    token_hash TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'OFFLINE',
                    ai_status TEXT NOT NULL DEFAULT 'AI Detection Not Configured',
                    ai_model TEXT NOT NULL DEFAULT '',
                    last_heartbeat TEXT,
                    last_frame_at TEXT,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_detections_detected_at
                    ON detections (detected_at DESC);
                CREATE INDEX IF NOT EXISTS idx_alerts_created_at
                    ON alerts (created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_history_created_at
                    ON event_history (created_at DESC);
                """
            )
            cam_cols = {
                row["name"]
                for row in cursor.execute("PRAGMA table_info(cameras)").fetchall()
            }
            if "homepage_url" not in cam_cols:
                cursor.execute(
                    "ALTER TABLE cameras ADD COLUMN homepage_url TEXT NOT NULL DEFAULT ''"
                )

        now = utc_now_iso()
        count_row = conn.execute("SELECT COUNT(*) AS cnt FROM cameras").fetchone()
        existing_cam = count_row["cnt"] if isinstance(count_row, dict) else count_row[0]
        if existing_cam == 0:
            conn.execute(
                """
                INSERT INTO cameras (
                    camera_id, name, ip_address, homepage_url, stream_url,
                    status, is_configured, last_seen, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'OFFLINE', 1, NULL, ?, ?)
                """,
                (
                    Config.DEFAULT_CAMERA_ID,
                    Config.DEFAULT_CAMERA_NAME,
                    Config.DEFAULT_CAMERA_IP,
                    Config.DEFAULT_HOMEPAGE_URL,
                    Config.DEFAULT_STREAM_URL,
                    now,
                    now,
                ),
            )

        default_settings = {
            "refresh_interval": str(Config.DEFAULT_REFRESH_INTERVAL),
            "detection_threshold": f"{Config.DEFAULT_DETECTION_THRESHOLD:.2f}",
            "monitoring_enabled": "true",
            "restricted_area_alerts": "false",
            "alert_notifications": "true",
        }
        for key, value in default_settings.items():
            conn.execute(
                """
                INSERT OR IGNORE INTO settings (key, value, updated_at)
                VALUES (?, ?, ?)
                """,
                (key, value, now),
            )

        conn.commit()
    finally:
        conn.close()
