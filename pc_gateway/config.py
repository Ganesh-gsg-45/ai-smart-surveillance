"""Configuration loader for the Local PC Surveillance Gateway.

Does not hardcode private camera IPs or secret tokens.
"""

import json
import os
from dataclasses import dataclass


BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DEFAULT_CONFIG_FILE = os.path.join(BASE_DIR, "gateway_config.json")


@dataclass
class GatewayConfig:
    camera_id: str = "ESP32-CAM-01"
    camera_ip: str = ""
    stream_url: str = ""
    cloud_url: str = "https://ai-smart-surveillance.onrender.com"
    gateway_token: str = ""
    model_type: str = "none"  # "yolo", "opencv_mog2", or "none"
    model_path: str = ""      # Local path to .pt file when model_type == "yolo"
    confidence_threshold: float = 0.60
    frame_upload_interval: float = 1.0
    heartbeat_interval: float = 5.0
    detection_cooldown: float = 5.0
    restricted_area_alerts: bool = False
    jpeg_quality: int = 78
    allow_insecure_http: bool = False
    event_queue_file: str = os.path.join(BASE_DIR, "event_queue.json")
    max_event_queue_size: int = 100


def load_config(config_path: str = DEFAULT_CONFIG_FILE) -> GatewayConfig:
    """Load gateway configuration from JSON file and environment overrides."""
    file_data: dict = {}
    if os.path.exists(config_path):
        with open(config_path, "r", encoding="utf-8") as fh:
            file_data = json.load(fh)

    camera_ip = os.environ.get("CAMERA_IP", file_data.get("camera_ip", "")).strip()
    stream_url = os.environ.get("STREAM_URL", file_data.get("stream_url", "")).strip()
    if not stream_url and camera_ip:
        stream_url = f"http://{camera_ip}:81/stream"

    return GatewayConfig(
        camera_id=os.environ.get("CAMERA_ID", file_data.get("camera_id", "ESP32-CAM-01")).strip(),
        camera_ip=camera_ip,
        stream_url=stream_url,
        cloud_url=os.environ.get(
            "CLOUD_URL",
            file_data.get("cloud_url", "https://ai-smart-surveillance.onrender.com"),
        ).strip().rstrip("/"),
        gateway_token=os.environ.get("GATEWAY_TOKEN", file_data.get("gateway_token", "")).strip(),
        model_type=os.environ.get("MODEL_TYPE", file_data.get("model_type", "none")).strip().lower(),
        model_path=os.environ.get("MODEL_PATH", file_data.get("model_path", "")).strip(),
        confidence_threshold=float(
            os.environ.get("CONFIDENCE_THRESHOLD", file_data.get("confidence_threshold", 0.60))
        ),
        frame_upload_interval=float(
            os.environ.get("FRAME_UPLOAD_INTERVAL", file_data.get("frame_upload_interval", 1.0))
        ),
        heartbeat_interval=float(
            os.environ.get("HEARTBEAT_INTERVAL", file_data.get("heartbeat_interval", 5.0))
        ),
        detection_cooldown=float(
            os.environ.get("DETECTION_COOLDOWN", file_data.get("detection_cooldown", 5.0))
        ),
        restricted_area_alerts=str(
            os.environ.get("RESTRICTED_AREA_ALERTS", file_data.get("restricted_area_alerts", False))
        ).lower()
        in {"true", "1", "yes"},
        jpeg_quality=int(os.environ.get("JPEG_QUALITY", file_data.get("jpeg_quality", 78))),
        allow_insecure_http=str(
            os.environ.get("ALLOW_INSECURE_HTTP", file_data.get("allow_insecure_http", False))
        ).lower()
        in {"true", "1", "yes"},
        event_queue_file=os.environ.get(
            "EVENT_QUEUE_FILE",
            file_data.get("event_queue_file", os.path.join(BASE_DIR, "event_queue.json")),
        ).strip(),
        max_event_queue_size=int(
            os.environ.get("MAX_EVENT_QUEUE_SIZE", file_data.get("max_event_queue_size", 100))
        ),
    )
