"""Lightweight YOLOv8n ONNX object detection engine using ONNX Runtime and OpenCV."""

import os
import threading
import time
from typing import Any

import cv2
import numpy as np

from config import Config

COCO_CLASSES = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier",
    "toothbrush",
)


class YoloOnnxDetector:
    """Thread-safe YOLOv8n ONNX inference wrapper."""

    def __init__(self, model_path: str | None = None, input_size: int = 640) -> None:
        self.model_path = (model_path or Config.YOLO_ONNX_MODEL_PATH).strip()
        self.input_size = input_size
        self._lock = threading.Lock()
        self._session: Any = None
        self._input_name: str = ""
        self._loaded = False
        self._error = ""
        self._last_inference_ms: float = 0.0

    def ensure_loaded(self) -> bool:
        """Lazily load the ONNX Runtime session if the model file exists."""
        with self._lock:
            if self._loaded:
                return True
            if not self.model_path or not os.path.isfile(self.model_path):
                self._error = f"Model file not found at {self.model_path}"
                return False
            try:
                import onnxruntime as ort

                opts = ort.SessionOptions()
                opts.intra_op_num_threads = 2
                opts.inter_op_num_threads = 1
                self._session = ort.InferenceSession(
                    self.model_path,
                    sess_options=opts,
                    providers=["CPUExecutionProvider"],
                )
                self._input_name = self._session.get_inputs()[0].name
                self._loaded = True
                self._error = ""
                return True
            except Exception as exc:
                self._error = str(exc)
                self._loaded = False
                return False

    def get_status(self) -> dict[str, Any]:
        loaded = self.ensure_loaded()
        return {
            "configured": loaded,
            "model_loaded": loaded,
            "model_name": os.path.basename(self.model_path) if loaded else None,
            "status_label": (
                f"YOLOv8n ONNX Active ({os.path.basename(self.model_path)})"
                if loaded
                else "AI Detection Not Configured"
            ),
            "last_inference_ms": round(self._last_inference_ms, 2),
            "message": (
                f"Running cloud YOLOv8n ONNX inference ({os.path.basename(self.model_path)})."
                if loaded
                else (self._error or "YOLOv8n ONNX model file is not configured.")
            ),
        }

    def _preprocess(self, image_bgr: np.ndarray) -> tuple[np.ndarray, float, int, int]:
        """Letterbox resize to input_size x input_size, BGR->RGB, NCHW float32 [0,1]."""
        h, w = image_bgr.shape[:2]
        scale = min(self.input_size / w, self.input_size / h)
        nw, nh = int(round(w * scale)), int(round(h * scale))

        resized = cv2.resize(image_bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
        canvas = np.full((self.input_size, self.input_size, 3), 114, dtype=np.uint8)
        pad_x = (self.input_size - nw) // 2
        pad_y = (self.input_size - nh) // 2
        canvas[pad_y : pad_y + nh, pad_x : pad_x + nw] = resized

        rgb = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)
        blob = rgb.astype(np.float32) / 255.0
        blob = np.transpose(blob, (2, 0, 1))[np.newaxis, ...]
        return np.ascontiguousarray(blob), scale, pad_x, pad_y

    def detect(
        self,
        image_bgr: np.ndarray,
        conf_threshold: float = 0.50,
        iou_threshold: float = 0.45,
    ) -> tuple[np.ndarray, list[dict[str, Any]]]:
        """Run YOLOv8n ONNX preprocessing, inference, decoding, NMS, and annotation."""
        if not self.ensure_loaded():
            return image_bgr, []

        orig_h, orig_w = image_bgr.shape[:2]
        blob, scale, pad_x, pad_y = self._preprocess(image_bgr)

        t0 = time.perf_counter()
        with self._lock:
            outputs = self._session.run(None, {self._input_name: blob})
        self._last_inference_ms = (time.perf_counter() - t0) * 1000.0

        # YOLOv8 output shape: (1, 4 + num_classes, num_anchors) -> transpose to (8400, 84)
        preds = outputs[0]
        if preds.ndim == 3:
            preds = preds[0]
        if preds.shape[0] < preds.shape[1]:
            preds = preds.T

        boxes_xywh = preds[:, :4]
        class_scores = preds[:, 4:]

        class_ids = np.argmax(class_scores, axis=1)
        confidences = class_scores[np.arange(class_scores.shape[0]), class_ids]

        mask = confidences >= conf_threshold
        boxes_xywh = boxes_xywh[mask]
        confidences = confidences[mask]
        class_ids = class_ids[mask]

        if len(boxes_xywh) == 0:
            return image_bgr.copy(), []

        # Convert center-x, center-y, w, h -> top-left x, y, w, h in original image coords
        cx = (boxes_xywh[:, 0] - pad_x) / scale
        cy = (boxes_xywh[:, 1] - pad_y) / scale
        bw = boxes_xywh[:, 2] / scale
        bh = boxes_xywh[:, 3] / scale

        x1 = np.clip(cx - bw / 2.0, 0, orig_w - 1)
        y1 = np.clip(cy - bh / 2.0, 0, orig_h - 1)
        w_box = np.clip(bw, 1, orig_w)
        h_box = np.clip(bh, 1, orig_h)

        nms_boxes = np.column_stack([x1, y1, w_box, h_box]).tolist()
        nms_scores = confidences.astype(float).tolist()

        indices = cv2.dnn.NMSBoxes(nms_boxes, nms_scores, conf_threshold, iou_threshold)
        annotated = image_bgr.copy()
        detections: list[dict[str, Any]] = []

        if len(indices) > 0:
            flat_idx = indices.flatten() if hasattr(indices, "flatten") else [int(i) for i in indices]
            for idx in flat_idx:
                bx, by, bw_i, bh_i = [int(round(v)) for v in nms_boxes[idx]]
                x2 = min(orig_w - 1, bx + bw_i)
                y2 = min(orig_h - 1, by + bh_i)
                cls_id = int(class_ids[idx])
                cls_name = (
                    COCO_CLASSES[cls_id]
                    if 0 <= cls_id < len(COCO_CLASSES)
                    else f"class_{cls_id}"
                )
                conf = round(float(nms_scores[idx]), 4)

                detections.append(
                    {
                        "object_class": cls_name,
                        "confidence": conf,
                        "bbox": [bx, by, x2, y2],
                    }
                )

                color = (16, 185, 129) if cls_name == "person" else (59, 130, 246)
                label = f"{cls_name} {conf * 100:.0f}%"
                cv2.rectangle(annotated, (bx, by), (x2, y2), color, 2)
                cv2.putText(
                    annotated,
                    label,
                    (bx, max(18, by - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    color,
                    2,
                    cv2.LINE_AA,
                )

        return annotated, detections


_default_detector = YoloOnnxDetector()


def get_cloud_detector() -> YoloOnnxDetector:
    """Return the singleton cloud YOLOv8n ONNX detector."""
    return _default_detector
