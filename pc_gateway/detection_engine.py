"""Local AI object detection engine for the PC Gateway.

Supports:
- YOLO (.pt local file via ultralytics, never silently downloading large models)
- OpenCV MOG2 lightweight motion/object detector
- Safe unconfigured fallback ('AI Detection Not Configured') without fake detections
"""

import os
from datetime import datetime, timezone
from typing import Any

import cv2


class DetectionEngine:
    """Runs configurable local inference and draws bounding boxes on frames."""

    def __init__(
        self,
        model_type: str = "none",
        model_path: str = "",
        confidence_threshold: float = 0.60,
    ) -> None:
        self.model_type = (model_type or "none").strip().lower()
        self.model_path = (model_path or "").strip()
        self.confidence_threshold = confidence_threshold

        self.configured = False
        self.status_label = "AI Detection Not Configured"
        self.model_name = ""
        self.error_message = ""

        self._yolo_model: Any = None
        self._bg_subtractor: Any = None

        self._initialize()

    def _initialize(self) -> None:
        if self.model_type == "yolo":
            if not self.model_path or not os.path.isfile(self.model_path):
                self.configured = False
                self.status_label = "AI Detection Not Configured"
                self.error_message = (
                    f"YOLO model file not found at '{self.model_path}'. "
                    "Skipping silent download."
                )
                return
            try:
                from ultralytics import YOLO

                self._yolo_model = YOLO(self.model_path)
                self.configured = True
                self.model_name = os.path.basename(self.model_path)
                self.status_label = f"YOLO Active ({self.model_name})"
            except ImportError:
                self.configured = False
                self.status_label = "AI Detection Not Configured"
                self.error_message = "ultralytics package is not installed."
            except Exception as exc:
                self.configured = False
                self.status_label = "AI Detection Not Configured"
                self.error_message = f"Failed to load YOLO model: {exc}"

        elif self.model_type == "opencv_mog2":
            try:
                self._bg_subtractor = cv2.createBackgroundSubtractorMOG2(
                    history=120, varThreshold=36, detectShadows=False
                )
                self.configured = True
                self.model_name = "OpenCV MOG2"
                self.status_label = "AI Detection Active (OpenCV MOG2)"
            except Exception as exc:
                self.configured = False
                self.status_label = "AI Detection Not Configured"
                self.error_message = f"OpenCV MOG2 init failed: {exc}"

        else:
            self.configured = False
            self.status_label = "AI Detection Not Configured"
            self.error_message = "No AI model configured."

    def process_frame(self, frame: Any) -> tuple[Any, list[dict[str, Any]]]:
        """Run inference if configured, annotate frame, and return detections."""
        if not self.configured or frame is None:
            return frame, []

        annotated = frame.copy()
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        detections: list[dict[str, Any]] = []

        if self.model_type == "yolo" and self._yolo_model is not None:
            results = self._yolo_model.predict(
                annotated, conf=self.confidence_threshold, verbose=False
            )
            if results:
                res = results[0]
                names = res.names or {}
                for box in res.boxes:
                    conf = float(box.conf[0])
                    cls_idx = int(box.cls[0])
                    cls_name = str(names.get(cls_idx, f"class_{cls_idx}"))
                    x1, y1, x2, y2 = [int(v) for v in box.xyxy[0].tolist()]
                    detections.append(
                        {
                            "object_class": cls_name,
                            "confidence": round(conf, 4),
                            "bbox": [x1, y1, x2, y2],
                            "detected_at": now_iso,
                            "status": "DETECTED",
                        }
                    )

        elif self.model_type == "opencv_mog2" and self._bg_subtractor is not None:
            gray = cv2.cvtColor(annotated, cv2.COLOR_BGR2GRAY)
            gray_blur = cv2.GaussianBlur(gray, (5, 5), 0)
            frame_area = float(annotated.shape[0] * annotated.shape[1]) or 1.0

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
                if conf < self.confidence_threshold:
                    continue
                cls_name = "person_motion" if (h > w * 1.35 and area >= 3500) else "motion_object"
                detections.append(
                    {
                        "object_class": cls_name,
                        "confidence": round(conf, 4),
                        "bbox": [int(x), int(y), int(x + w), int(y + h)],
                        "detected_at": now_iso,
                        "status": "DETECTED",
                    }
                )

        # Draw bounding boxes and confidence labels
        for det in detections:
            x1, y1, x2, y2 = det["bbox"]
            label = f"{det['object_class']} {det['confidence'] * 100:.0f}%"
            color = (16, 185, 129) if "person" in det["object_class"] else (59, 130, 246)
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
            cv2.putText(
                annotated,
                label,
                (x1, max(18, y1 - 6)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                color,
                2,
                cv2.LINE_AA,
            )

        return annotated, detections
