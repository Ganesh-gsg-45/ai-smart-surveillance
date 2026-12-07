"""Authenticated HTTPS client for uploading frames, detections, and heartbeats to Render."""

from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class CloudClient:
    """Handles authenticated HTTPS communication with the Flask cloud backend."""

    def __init__(self, cloud_url: str, gateway_token: str, timeout: float = 8.0) -> None:
        self.cloud_url = cloud_url.rstrip("/")
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update({"Authorization": f"Bearer {gateway_token}"})

        retries = Retry(
            total=3,
            backoff_factor=0.5,
            status_forcelist=[500, 502, 503, 504],
            allowed_methods=["POST", "GET"],
        )
        adapter = HTTPAdapter(max_retries=retries)
        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)

    def send_heartbeat(
        self,
        camera_id: str,
        camera_connected: bool,
        ai_status: str,
        ai_model: str,
    ) -> tuple[bool, str]:
        try:
            resp = self._session.post(
                f"{self.cloud_url}/api/gateway/heartbeat",
                json={
                    "camera_id": camera_id,
                    "camera_connected": camera_connected,
                    "ai_status": ai_status,
                    "ai_model": ai_model,
                },
                timeout=self.timeout,
            )
            if resp.status_code == 200:
                return True, "OK"
            return False, f"HTTP {resp.status_code}"
        except requests.RequestException as exc:
            return False, str(exc)

    def upload_frame(
        self,
        camera_id: str,
        jpeg_bytes: bytes,
        ai_status: str,
        ai_model: str,
    ) -> tuple[bool, str]:
        try:
            resp = self._session.post(
                f"{self.cloud_url}/api/gateway/frame",
                files={"frame": ("frame.jpg", jpeg_bytes, "image/jpeg")},
                data={
                    "camera_id": camera_id,
                    "ai_status": ai_status,
                    "ai_model": ai_model,
                },
                timeout=self.timeout,
            )
            if resp.status_code == 200:
                return True, "OK"
            return False, f"HTTP {resp.status_code}"
        except requests.RequestException as exc:
            return False, str(exc)

    def upload_events(
        self,
        camera_id: str,
        detections: list[dict[str, Any]],
        alerts: list[dict[str, Any]],
    ) -> tuple[bool, str]:
        if not detections and not alerts:
            return True, "Nothing to upload"
        try:
            resp = self._session.post(
                f"{self.cloud_url}/api/gateway/events",
                json={
                    "camera_id": camera_id,
                    "detections": detections,
                    "alerts": alerts,
                },
                timeout=self.timeout,
            )
            if resp.status_code in (200, 201):
                return True, "OK"
            return False, f"HTTP {resp.status_code}"
        except requests.RequestException as exc:
            return False, str(exc)
