"""ESP32-CAM MJPEG stream client using HTTP streaming + OpenCV frame decoding."""

import time
from typing import Any, Iterator

import cv2
import numpy as np
import requests


class CameraClient:
    """Connects to a local ESP32-CAM MJPEG stream and handles automatic reconnects."""

    def __init__(self, stream_url: str, reconnect_delay: float = 2.0) -> None:
        self.stream_url = stream_url
        self.reconnect_delay = reconnect_delay
        self._resp: requests.Response | None = None
        self._chunks: Iterator[bytes] | None = None
        self._buf = bytearray()
        self.connected = False
        self.last_error = ""

    def connect(self) -> bool:
        """Open the HTTP MJPEG stream."""
        self.release()
        if not self.stream_url:
            self.last_error = "Stream URL is not configured."
            self.connected = False
            return False

        try:
            resp = requests.get(self.stream_url, stream=True, timeout=(5.0, 15.0))
            if resp.status_code >= 400:
                resp.close()
                self.connected = False
                self.last_error = f"Camera stream returned HTTP {resp.status_code}"
                return False

            self._resp = resp
            self._chunks = resp.iter_content(chunk_size=4096)
            self._buf.clear()
            self.connected = True
            self.last_error = ""
            return True
        except requests.RequestException as exc:
            self.connected = False
            self.last_error = f"Unable to open camera stream: {exc}"
            return False

    def read_frame(self) -> tuple[bool, Any]:
        """Read and decode the next JPEG frame, reconnecting automatically on drop."""
        if not self.connected or self._chunks is None:
            if not self.connect():
                time.sleep(self.reconnect_delay)
                return False, None

        try:
            for chunk in self._chunks:
                if not chunk:
                    continue
                self._buf.extend(chunk)
                start = self._buf.find(b"\xff\xd8")
                end = self._buf.find(b"\xff\xd9", start + 2) if start != -1 else -1
                if start != -1 and end != -1:
                    jpeg = bytes(self._buf[start : end + 2])
                    del self._buf[: end + 2]
                    arr = np.frombuffer(jpeg, dtype=np.uint8)
                    frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                    if frame is not None:
                        return True, frame

            # Stream ended unexpectedly
            self.last_error = "Camera stream ended."
        except requests.RequestException as exc:
            self.last_error = f"Camera stream disconnected: {exc}"

        self.release()
        time.sleep(self.reconnect_delay)
        return False, None

    def release(self) -> None:
        if self._resp is not None:
            try:
                self._resp.close()
            except Exception:
                pass
            self._resp = None
        self._chunks = None
        self._buf.clear()
        self.connected = False
