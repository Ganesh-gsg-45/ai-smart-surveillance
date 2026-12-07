"""OpenCV ESP32-CAM MJPEG stream client with automatic reconnection."""

import time
from typing import Any

import cv2


class CameraClient:
    """Connects to a local ESP32-CAM MJPEG stream using OpenCV and handles reconnects."""

    def __init__(self, stream_url: str, reconnect_delay: float = 3.0) -> None:
        self.stream_url = stream_url
        self.reconnect_delay = reconnect_delay
        self._cap: cv2.VideoCapture | None = None
        self.connected = False
        self.last_error = ""

    def connect(self) -> bool:
        """Open the VideoCapture stream."""
        self.release()
        if not self.stream_url:
            self.last_error = "Stream URL is not configured."
            self.connected = False
            return False

        cap = cv2.VideoCapture(self.stream_url)
        if cap is not None and cap.isOpened():
            self._cap = cap
            self.connected = True
            self.last_error = ""
            return True

        if cap is not None:
            cap.release()
        self._cap = None
        self.connected = False
        self.last_error = f"Unable to open camera stream: {self.stream_url}"
        return False

    def read_frame(self) -> tuple[bool, Any]:
        """Read the next frame, reconnecting automatically if the stream drops."""
        if not self.connected or self._cap is None:
            if not self.connect():
                time.sleep(self.reconnect_delay)
                return False, None

        ok, frame = self._cap.read()
        if ok and frame is not None:
            return True, frame

        # Stream dropped — release and reconnect on next cycle
        self.connected = False
        self.last_error = "Camera stream disconnected."
        self.release()
        time.sleep(self.reconnect_delay)
        return False, None

    def release(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None
        self.connected = False
