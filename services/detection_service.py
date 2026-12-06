"""AI detection event storage and analytics service."""

import json
from typing import Any

from database.database import get_db_connection, utc_now_iso


def list_detections(
    camera_id: str | None = None,
    object_class: str | None = None,
    limit: int = 100,
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    """Return detection records from SQLite ordered newest first."""
    query = "SELECT * FROM detections WHERE 1=1"
    params: list[Any] = []

    if camera_id:
        query += " AND camera_id = ?"
        params.append(camera_id.strip())
    if object_class:
        query += " AND LOWER(object_class) = LOWER(?)"
        params.append(object_class.strip())

    query += " ORDER BY detected_at DESC, id DESC LIMIT ?"
    params.append(max(1, min(limit, 500)))

    conn = get_db_connection(db_path)
    try:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def record_detection(
    data: dict[str, Any],
    db_path: str | None = None,
) -> tuple[bool, str, dict[str, Any] | None]:
    """Validate and persist a real AI detection event."""
    camera_id = str(data.get("camera_id", "")).strip()
    object_class = str(data.get("object_class", "")).strip()
    status = str(data.get("status", "DETECTED")).strip() or "DETECTED"
    evidence_image = str(data.get("evidence_image", "")).strip()
    detected_at = str(data.get("detected_at", "")).strip() or utc_now_iso()

    if not camera_id:
        return False, "camera_id is required.", None
    if not object_class:
        return False, "object_class is required.", None

    confidence_raw = data.get("confidence")
    confidence: float | None = None
    if confidence_raw is not None and confidence_raw != "":
        try:
            confidence = float(confidence_raw)
        except (TypeError, ValueError):
            return False, "confidence must be numeric.", None
        if not (0.0 <= confidence <= 1.0):
            return False, "confidence must be between 0.0 and 1.0.", None

    bbox = data.get("bbox")
    bbox_json = json.dumps(bbox) if bbox is not None else ""

    conn = get_db_connection(db_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO detections (
                camera_id, object_class, confidence, status, bbox_json, evidence_image, detected_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (camera_id, object_class, confidence, status, bbox_json, evidence_image, detected_at),
        )
        new_id = cursor.lastrowid

        conf_label = f" ({confidence * 100:.1f}%)" if confidence is not None else ""
        conn.execute(
            """
            INSERT INTO event_history (
                camera_id, event_category, object_detected, details, evidence_image, created_at
            ) VALUES (?, 'DETECTION', ?, ?, ?, ?)
            """,
            (
                camera_id,
                object_class,
                f"Detected {object_class}{conf_label} [{status}]",
                evidence_image,
                detected_at,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM detections WHERE id = ?", (new_id,)).fetchone()
        return True, "Detection recorded.", dict(row) if row else None
    finally:
        conn.close()


def get_detection_analytics(db_path: str | None = None) -> dict[str, Any]:
    """Compute detection statistics strictly from stored SQLite records."""
    conn = get_db_connection(db_path)
    try:
        total = conn.execute("SELECT COUNT(*) FROM detections").fetchone()[0]

        daily_rows = conn.execute(
            """
            SELECT SUBSTR(detected_at, 1, 10) AS day, COUNT(*) AS count
            FROM detections
            GROUP BY day
            ORDER BY day ASC
            LIMIT 30
            """
        ).fetchall()

        class_rows = conn.execute(
            """
            SELECT object_class, COUNT(*) AS count
            FROM detections
            GROUP BY object_class
            ORDER BY count DESC
            LIMIT 12
            """
        ).fetchall()

        camera_rows = conn.execute(
            """
            SELECT camera_id, COUNT(*) AS count
            FROM detections
            GROUP BY camera_id
            ORDER BY count DESC
            """
        ).fetchall()

        return {
            "total_detections": total,
            "daily_detections": [dict(r) for r in daily_rows],
            "object_distribution": [dict(r) for r in class_rows],
            "camera_activity": [dict(r) for r in camera_rows],
        }
    finally:
        conn.close()


def get_ai_model_status() -> dict[str, Any]:
    """Report live AI inference worker and YOLOv8n model status."""
    from services.ai_worker import get_ai_worker_status

    return get_ai_worker_status()


def process_stream_frame(frame_bytes: bytes, camera_id: str) -> dict[str, Any]:
    """Hook for processing ESP32-CAM stream frames when an AI model is configured.

    Returns an unconfigured status without generating fake detections or alerts.
    """
    _ = (frame_bytes, camera_id)
    return {
        "configured": False,
        "status_label": "AI Detection Not Configured",
        "detections": [],
    }
