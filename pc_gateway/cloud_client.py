"""Authenticated HTTPS client with TLS verification and bounded persistent event queue."""

import json
import os
from collections import deque
from typing import Any
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class CloudClient:
    """Handles authenticated HTTPS communication with the Flask cloud backend."""

    def __init__(
        self,
        cloud_url: str,
        gateway_token: str,
        timeout: float = 8.0,
        allow_insecure_http: bool = False,
        queue_file: str | None = None,
        max_queue_size: int = 100,
    ) -> None:
        clean_url = (cloud_url or "").strip().rstrip("/")
        parsed = urlparse(clean_url)
        if parsed.scheme == "http" and not allow_insecure_http:
            raise ValueError(
                "Insecure HTTP cloud_url is rejected by default. "
                "Use https:// or set ALLOW_INSECURE_HTTP=true for local testing only."
            )
        if parsed.scheme not in {"https", "http"} or not parsed.netloc:
            raise ValueError(f"Invalid cloud_url: {cloud_url}")

        self.cloud_url = clean_url
        self.timeout = timeout
        self.queue_file = queue_file
        self.max_queue_size = max(1, max_queue_size)
        self._event_queue: deque[dict[str, Any]] = deque(maxlen=self.max_queue_size)
        self._load_queue()

        self._session = requests.Session()
        self._session.verify = True
        self._session.headers.update({"Authorization": f"Bearer {gateway_token}"})

        retries = Retry(
            total=3,
            backoff_factor=0.5,
            status_forcelist=[500, 502, 503, 504],
            allowed_methods=["POST", "GET"],
        )
        adapter = HTTPAdapter(max_retries=retries)
        self._session.mount("https://", adapter)
        if allow_insecure_http:
            self._session.mount("http://", adapter)

    def _load_queue(self) -> None:
        if not self.queue_file or not os.path.exists(self.queue_file):
            return
        try:
            with open(self.queue_file, "r", encoding="utf-8") as fh:
                items = json.load(fh)
            if isinstance(items, list):
                for item in items[-self.max_queue_size :]:
                    if isinstance(item, dict):
                        self._event_queue.append(item)
        except Exception:
            pass

    def _save_queue(self) -> None:
        if not self.queue_file:
            return
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.queue_file)), exist_ok=True)
            with open(self.queue_file, "w", encoding="utf-8") as fh:
                json.dump(list(self._event_queue), fh)
        except Exception:
            pass

    @property
    def queued_count(self) -> int:
        return len(self._event_queue)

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

    def _post_events_payload(self, payload: dict[str, Any]) -> tuple[bool, str]:
        try:
            resp = self._session.post(
                f"{self.cloud_url}/api/gateway/events",
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code in (200, 201):
                return True, "OK"
            return False, f"HTTP {resp.status_code}"
        except requests.RequestException as exc:
            return False, str(exc)

    def flush_queue(self) -> int:
        """Attempt to upload any previously queued event batches."""
        flushed = 0
        while self._event_queue:
            batch = self._event_queue[0]
            ok, _ = self._post_events_payload(batch)
            if not ok:
                break
            self._event_queue.popleft()
            flushed += 1
        if flushed:
            self._save_queue()
        return flushed

    def upload_events(
        self,
        camera_id: str,
        detections: list[dict[str, Any]],
        alerts: list[dict[str, Any]],
    ) -> tuple[bool, str]:
        self.flush_queue()
        if not detections and not alerts:
            return True, "Nothing to upload"

        payload = {
            "camera_id": camera_id,
            "detections": detections,
            "alerts": alerts,
        }
        ok, msg = self._post_events_payload(payload)
        if ok:
            return True, "OK"

        dropped = len(self._event_queue) >= self.max_queue_size
        self._event_queue.append(payload)
        self._save_queue()
        note = " (oldest batch dropped on queue overflow)" if dropped else ""
        return False, f"Queued locally ({len(self._event_queue)}/{self.max_queue_size}){note}: {msg}"
