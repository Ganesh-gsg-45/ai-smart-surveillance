"""SQLite database initialization and connection helpers."""

import os
import sqlite3
from datetime import datetime, timezone

from werkzeug.security import generate_password_hash

from config import Config


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_db_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with Row factory and foreign keys enabled."""
    target_path = db_path or Config.DATABASE_PATH
    conn = sqlite3.connect(target_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str | None = None) -> None:
    """Create database tables and seed initial unconfigured defaults if empty."""
    target_path = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_path), exist_ok=True)

    conn = get_db_connection(target_path)
    try:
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

            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'VIEWER',
                is_active INTEGER NOT NULL DEFAULT 1,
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

        # Safe migration for existing databases missing homepage_url
        cam_cols = {
            row["name"]
            for row in cursor.execute("PRAGMA table_info(cameras)").fetchall()
        }
        if "homepage_url" not in cam_cols:
            cursor.execute(
                "ALTER TABLE cameras ADD COLUMN homepage_url TEXT NOT NULL DEFAULT ''"
            )

        now = utc_now_iso()

        # Seed ESP32-CAM-01 with configured hardware defaults if no cameras exist.
        existing_cam = cursor.execute("SELECT COUNT(*) FROM cameras").fetchone()[0]
        if existing_cam == 0:
            cursor.execute(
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
        else:
            # If the default placeholder is still unconfigured/empty, populate it.
            placeholder = cursor.execute(
                """
                SELECT id FROM cameras
                WHERE camera_id = ? AND status = 'NOT_CONFIGURED'
                  AND ip_address = '' AND stream_url = ''
                """,
                (Config.DEFAULT_CAMERA_ID,),
            ).fetchone()
            if placeholder:
                cursor.execute(
                    """
                    UPDATE cameras
                    SET ip_address = ?, homepage_url = ?, stream_url = ?,
                        status = 'OFFLINE', is_configured = 1, updated_at = ?
                    WHERE camera_id = ?
                    """,
                    (
                        Config.DEFAULT_CAMERA_IP,
                        Config.DEFAULT_HOMEPAGE_URL,
                        Config.DEFAULT_STREAM_URL,
                        now,
                        Config.DEFAULT_CAMERA_ID,
                    ),
                )

        # Seed default dashboard settings only if missing.
        default_settings = {
            "refresh_interval": str(Config.DEFAULT_REFRESH_INTERVAL),
            "detection_threshold": f"{Config.DEFAULT_DETECTION_THRESHOLD:.2f}",
            "monitoring_enabled": "true",
            "restricted_area_alerts": "false",
            "alert_notifications": "true",
        }
        for key, value in default_settings.items():
            cursor.execute(
                """
                INSERT OR IGNORE INTO settings (key, value, updated_at)
                VALUES (?, ?, ?)
                """,
                (key, value, now),
            )

        # Seed default admin user only if users table is empty
        existing_users = cursor.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if existing_users == 0:
            cursor.execute(
                """
                INSERT INTO users (username, password_hash, role, is_active, created_at)
                VALUES (?, ?, 'ADMIN', 1, ?)
                """,
                (
                    Config.ADMIN_USERNAME,
                    generate_password_hash(Config.ADMIN_PASSWORD),
                    now,
                ),
            )

        conn.commit()
    finally:
        conn.close()
