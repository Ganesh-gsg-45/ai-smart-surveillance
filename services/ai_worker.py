"""Lightweight OpenCV Motion & Object Detection worker for ESP32-CAM."""

import threading
import time
from typing import Any, Generator

import cv2
import numpy as np
import requests

from config import Config
from services.alert_service import create_alert
from services.camera_service import get_camera, get_settings
from services.detection_service import record_detection


class AIStreamWorker:
    """Reads ESP32-CAM MJPEG stream, runs lightweight OpenCV motion/object detection, and serves annotated frames."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._model_name = "OpenCV MOG2 Motion Detector"
        self._model_loaded = False
        self._model_error = ""
        self._bg_subtractor: Any = None

        self._stream_connected = False
        self._stream_error = ""
        self._latest_raw_jpeg: bytes | None = None
        self._latest_annotated_jpeg: bytes | None = None
        self._last_boxes: list[dict[str, Any]] = []
        self._last_inference_at = 0.0
        self._last_db_log: dict[tuple[str, str], float] = {}
        self._last_alert_log: dict[str, float] = {}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="AIStreamWorker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            if self._model_error:
                label = "AI Model Error"
            elif self._model_loaded and self._stream_connected:
                label = "AI Detection Active"
            elif self._model_loaded:
                label = "AI Model Ready (Waiting for Stream)"
            else:
                label = "Initializing OpenCV Detector..."

            return {
                "configured": True,
                "model_loaded": self._model_loaded,
                "model_name": self._model_name,
                "model_error": self._model_error,
                "stream_connected": self._stream_connected,
                "stream_error": self._stream_error,
                "status_label": label,
                "active_detections": list(self._last_boxes),
                "message": (
                    self._model_error
                    or f"Running lightweight {self._model_name} on ESP32-CAM stream."
                ),
            }

    def get_latest_jpeg(self) -> bytes | None:
        with self._lock:
            return self._latest_annotated_jpeg or self._latest_raw_jpeg

    def _load_model(self) -> None:
        if self._model_loaded or self._model_error:
            return
        try:
            self._bg_subtractor = cv2.createBackgroundSubtractorMOG2(
                history=120, varThreshold=36, detectShadows=False
            )
            with self._lock:
                self._model_loaded = True
                self._model_error = ""
        except Exception as exc:
            with self._lock:
                self._model_error = f"Failed to initialize OpenCV detector: {exc}"

    def _annotate_and_detect(self, jpeg_bytes: bytes, camera_id: str) -> bytes:
        arr = np.frombuffer(jpeg_bytes, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return jpeg_bytes

        now = time.time()
        settings = get_settings()
        try:
            threshold = float(settings.get("detection_threshold", Config.DEFAULT_DETECTION_THRESHOLD))
        except (TypeError, ValueError):
            threshold = Config.DEFAULT_DETECTION_THRESHOLD
        restricted_enabled = settings.get("restricted_area_alerts", "false") == "true"

        boxes_out: list[dict[str, Any]] = []
        if self._model_loaded and (now - self._last_inference_at >= 0.4):
            self._last_inference_at = now
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            gray_blur = cv2.GaussianBlur(gray, (5, 5), 0)
            frame_area = float(frame.shape[0] * frame.shape[1]) or 1.0

            fg_mask = self._bg_subtractor.apply(gray_blur)
            _, fg_thresh = cv2.threshold(fg_mask, 200, 255, cv2.THRESH_BINARY)
            fg_clean = cv2.dilate(fg_thresh, None, iterations=2)
            contours, _ = cv2.findContours(
                fg_clean, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )

            for cnt in contours:
                area = cv2.contourArea(cnt)
                if area < 1600:
                    continue
                x, y, w, h = cv2.boundingRect(cnt)
                conf = min(0.95, 0.58 + (area / frame_area) * 2.5)
                if conf < threshold:
                    continue

                cls_name = "person_motion" if (h > w * 1.35 and area >= 3500) else "motion_object"
                boxes_out.append(
                    {
                        "object_class": cls_name,
                        "confidence": round(conf, 3),
                        "bbox": [int(x), int(y), int(x + w), int(y + h)],
                    }
                )

            # Persist detections to SQLite with a 5-second per-class cooldown
            for item in boxes_out:
                cls_name = item["object_class"]
                conf = item["confidence"]
                log_key = (camera_id, cls_name)
                if now - self._last_db_log.get(log_key, 0.0) >= 5.0:
                    self._last_db_log[log_key] = now
                    record_detection(
                        {
                            "camera_id": camera_id,
                            "object_class": cls_name,
                            "confidence": round(conf, 4),
                            "status": "DETECTED",
                            "bbox": item["bbox"],
                        }
                    )

                if restricted_enabled and cls_name in {"person_motion", "motion_object"}:
                    if now - self._last_alert_log.get(camera_id, 0.0) >= 15.0:
                        self._last_alert_log[camera_id] = now
                        create_alert(
                            {
                                "camera_id": camera_id,
                                "alert_type": "MOTION_ALERT",
                                "severity": "HIGH",
                                "message": f"Detected {cls_name} ({conf * 100:.1f}% confidence) while restricted-area alerts are enabled.",
                            }
                        )

            with self._lock:
                self._last_boxes = boxes_out
        else:
            with self._lock:
                boxes_out = list(self._last_boxes)

        for item in boxes_out:
            x1, y1, x2, y2 = item["bbox"]
            color = (16, 185, 129) if item["object_class"] == "person_motion" else (59, 130, 246)
            label = f"{item['object_class']} {item['confidence'] * 100:.0f}%"
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(
                frame,
                label,
                (x1, max(18, y1 - 6)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                color,
                2,
                cv2.LINE_AA,
            )

        ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        return encoded.tobytes() if ok else jpeg_bytes

    def _run_loop(self) -> None:
        self._load_model()

        while not self._stop_event.is_set():
            cam = get_camera(Config.DEFAULT_CAMERA_ID)
            stream_url = (cam or {}).get("stream_url", "").strip()
            camera_id = (cam or {}).get("camera_id", Config.DEFAULT_CAMERA_ID)

            if not stream_url or not stream_url.startswith(("http://", "https://")):
                with self._lock:
                    self._stream_connected = False
                    self._stream_error = "No HTTP stream URL configured."
                time.sleep(2.0)
                continue

            try:
                with requests.get(stream_url, stream=True, timeout=5.0) as resp:
                    if resp.status_code >= 400:
                        with self._lock:
                            self._stream_connected = False
                            self._stream_error = f"HTTP {resp.status_code}"
                        time.sleep(2.0)
                        continue

                    with self._lock:
                        self._stream_connected = True
                        self._stream_error = ""

                    buf = bytearray()
                    for chunk in resp.iter_content(chunk_size=4096):
                        if self._stop_event.is_set():
                            break
                        if not chunk:
                            continue
                        buf.extend(chunk)

                        start = buf.find(b"\xff\xd8")
                        end = buf.find(b"\xff\xd9", start + 2) if start != -1 else -1
                        if start != -1 and end != -1:
                            jpeg = bytes(buf[start : end + 2])
                            del buf[: end + 2]

                            annotated = self._annotate_and_detect(jpeg, camera_id)
                            with self._lock:
                                self._latest_raw_jpeg = jpeg
                                self._latest_annotated_jpeg = annotated
            except requests.RequestException as exc:
                with self._lock:
                    self._stream_connected = False
                    self._stream_error = str(exc)
                time.sleep(2.0)


_worker = AIStreamWorker()


def start_ai_worker() -> None:
    """Start the singleton AI stream worker."""
    _worker.start()


def get_ai_worker_status() -> dict[str, Any]:
    """Return current AI worker and model status."""
    return _worker.get_status()


def generate_mjpeg_frames() -> Generator[bytes, None, None]:
    """Yield multipart MJPEG frames for Flask Response, exiting if stream is offline."""
    start_ai_worker()
    idle_since = time.time()
    while True:
        frame = _worker.get_latest_jpeg()
        if frame:
            idle_since = time.time()
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
            )
            time.sleep(0.06)
        else:
            if time.time() - idle_since > 4.0:
                break
            time.sleep(0.2)
