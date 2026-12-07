"""Application configuration for the AI Smart Surveillance Dashboard."""

import os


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

    # Management API key (must be set in Render Environment Variables; never exposed to browser)
    SURVEILLANCE_ADMIN_KEY = os.environ.get("SURVEILLANCE_ADMIN_KEY", "").strip()

    # Cloud YOLOv8n ONNX model path
    YOLO_ONNX_MODEL_PATH = os.environ.get(
        "YOLO_ONNX_MODEL_PATH",
        os.path.join(BASE_DIR, "models", "yolov8n.onnx"),
    )

    # Request size limit (3 MB max request body)
    MAX_CONTENT_LENGTH = 3 * 1024 * 1024

    HOST = os.environ.get("FLASK_HOST", "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
    PORT = int(os.environ.get("PORT", os.environ.get("FLASK_PORT", "5000")))
    DEBUG = os.environ.get("FLASK_DEBUG", "false").lower() == "true"

    DEFAULT_CAMERA_ID = "ESP32-CAM-01"
    DEFAULT_CAMERA_NAME = "ESP32-CAM Primary"
    DEFAULT_CAMERA_IP = "10.100.150.230"
    DEFAULT_HOMEPAGE_URL = "http://10.100.150.230/"
    DEFAULT_STREAM_URL = "http://10.100.150.230:81/stream"
    DEFAULT_REFRESH_INTERVAL = 5
    DEFAULT_DETECTION_THRESHOLD = 0.50
    CAMERA_PROBE_TIMEOUT = 3.0
