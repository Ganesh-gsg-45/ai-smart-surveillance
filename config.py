"""Application configuration for the AI Smart Surveillance Dashboard."""

import os
from datetime import timedelta


class Config:
    """Base configuration loaded by the Flask application."""

    BASE_DIR = os.path.abspath(os.path.dirname(__file__))
    INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
    DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
    DATABASE_PATH = os.environ.get(
        "SURVEILLANCE_DB_PATH",
        os.path.join(INSTANCE_DIR, "surveillance.db"),
    )

    SECRET_KEY = os.environ.get(
        "SURVEILLANCE_SECRET_KEY",
        "dev-surveillance-dashboard-key-change-in-production",
    )

    # Request size & session cookie security
    MAX_CONTENT_LENGTH = 3 * 1024 * 1024  # 3 MB max request body
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = (
        os.environ.get(
            "SESSION_COOKIE_SECURE",
            "true" if os.environ.get("PORT") else "false",
        ).lower()
        == "true"
    )

    # Initial admin credentials (override via environment variables in production)
    ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

    HOST = os.environ.get("FLASK_HOST", "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
    PORT = int(os.environ.get("PORT", os.environ.get("FLASK_PORT", "5000")))
    DEBUG = os.environ.get("FLASK_DEBUG", "false").lower() == "true"

    DEFAULT_CAMERA_ID = "ESP32-CAM-01"
    DEFAULT_CAMERA_NAME = "ESP32-CAM Primary"
    DEFAULT_CAMERA_IP = "10.100.150.230"
    DEFAULT_HOMEPAGE_URL = "http://10.100.150.230/"
    DEFAULT_STREAM_URL = "http://10.100.150.230:81/stream"
    DEFAULT_REFRESH_INTERVAL = 5
    DEFAULT_DETECTION_THRESHOLD = 0.60
    CAMERA_PROBE_TIMEOUT = 3.0
