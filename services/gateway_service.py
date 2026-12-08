"""Remote PC Gateway registration, token authentication, and bounded frame relay."""

import hashlib
import secrets
import threading
import time
from typing import Any

from config import Config
from database.database import get_db_connection, utc_now_iso

MAX_CACHED_CAMERAS = 10
MAX_FRAME_BYTES = 2 * 1024 * 1024  # 2 MB limit per JPEG frame
FRAME_STALE_SECONDS = 15.0
HEARTBEAT_STALE_SECONDS = 25.0

_frame_lock = threading.Lock()
_frame_cache: dict[str, dict[str, Any]] = {}


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def is_valid_jpeg(data: bytes) -> bool:
    """Validate JPEG SOI/EOI markers, size bounds, and decoded image dimensions."""
    if not data or len(data) > MAX_FRAME_BYTES:
        return False
    if not (data.startswith(b"\xff\xd8") and data.rstrip(b"\x00").endswith(b"\xff\xd9")):
        return False
    try:
        import cv2
        import numpy as np

        arr = np.frombuffer(data, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            return False
        height, width = img.shape[:2]
        return 16 <= width <= 4096 and 16 <= height <= 4096
    except Exception:
        return False


def register_gateway(
    name: str,
    camera_id: str = Config.DEFAULT_CAMERA_ID,
    db_path: str | None = None,
) -> tuple[bool, str, dict[str, Any] | None]:
    """Create a paired gateway record and return a one-time revocable token."""
    clean_name = (name or "Remote PC Gateway").strip()[:80]
    clean_cam = (camera_id or Config.DEFAULT_CAMERA_ID).strip()[:64]
    if not clean_name:
        return False, "Gateway name is required.", None

    device_id = f"GW-{secrets.token_hex(4).upper()}"
    plaintext_token = secrets.token_urlsafe(32)
    token_hash = _hash_token(plaintext_token)
    now = utc_now_iso()

    conn = get_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO gateways (
                device_id, camera_id, name, token_hash, status,
                ai_status, ai_model, last_heartbeat, last_frame_at,
                revoked, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'OFFLINE', 'AI Detection Not Configured', '', NULL, NULL, 0, ?, ?)
            """,
            (device_id, clean_cam, clean_name, token_hash, now, now),
        )
        conn.execute(
            """
            INSERT INTO event_history (
                camera_id, event_category, object_detected, details, evidence_image, created_at
            ) VALUES (?, 'SYSTEM', '', ?, '', ?)
            """,
            (clean_cam, f"Paired new gateway device {device_id} ({clean_name}).", now),
        )
        conn.commit()
    finally:
        conn.close()

    return (
        True,
        "Gateway paired. Copy the token now; it will not be shown again.",
        {
            "device_id": device_id,
            "camera_id": clean_cam,
            "name": clean_name,
            "token": plaintext_token,
        },
    )


def revoke_gateway(device_id: str, db_path: str | None = None) -> tuple[bool, str]:
    """Revoke a gateway's token so it can no longer upload."""
    now = utc_now_iso()
    conn = get_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT device_id FROM gateways WHERE device_id = ?", (device_id,)
        ).fetchone()
        if not row:
            return False, "Gateway device not found."
        conn.execute(
            "UPDATE gateways SET revoked = 1, status = 'OFFLINE', updated_at = ? WHERE device_id = ?",
            (now, device_id),
        )
        conn.commit()
        return True, f"Gateway {device_id} revoked."
    finally:
        conn.close()


def verify_gateway_token(token: str, db_path: str | None = None) -> dict[str, Any] | None:
    """Authenticate a Bearer token against non-revoked gateway records."""
    if not token:
        return None
    token_hash = _hash_token(token.strip())
    conn = get_db_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT id, device_id, camera_id, name, status, ai_status, ai_model,
                   last_heartbeat, last_frame_at, revoked
            FROM gateways
            WHERE token_hash = ? AND revoked = 0
            """,
            (token_hash,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_gateways(db_path: str | None = None) -> list[dict[str, Any]]:
    """List paired gateways without exposing token hashes."""
    conn = get_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, device_id, camera_id, name, status, ai_status, ai_model,
                   last_heartbeat, last_frame_at, revoked, created_at, updated_at
            FROM gateways
            ORDER BY id DESC
            """
        ).fetchall()
        items = [dict(r) for r in rows]
    finally:
        conn.close()

    with _frame_lock:
        for item in items:
            cached = _frame_cache.get(item["camera_id"])
            if cached and (time.monotonic() - cached["monotonic_at"] <= HEARTBEAT_STALE_SECONDS):
                if item["revoked"] == 0:
                    item["status"] = "ONLINE"
            elif item["status"] == "ONLINE" and item["last_heartbeat"]:
                # Check if frame/heartbeat is stale via cache or keep DB status if no cache
                pass
    return items


def record_gateway_heartbeat(
    device_id: str,
    camera_id: str,
    camera_connected: bool,
    ai_status: str = "AI Detection Not Configured",
    ai_model: str = "",
    db_path: str | None = None,
) -> dict[str, Any] | None:
    """Update gateway heartbeat, AI readiness, and linked camera status."""
    now = utc_now_iso()
    cam_status = "ONLINE" if camera_connected else "OFFLINE"

    conn = get_db_connection(db_path)
    try:
        conn.execute(
            """
            UPDATE gateways
            SET status = 'ONLINE', ai_status = ?, ai_model = ?,
                last_heartbeat = ?, updated_at = ?
            WHERE device_id = ?
            """,
            (ai_status[:120], ai_model[:80], now, now, device_id),
        )
        conn.execute(
            """
            UPDATE cameras
            SET status = ?, is_configured = 1,
                last_seen = CASE WHEN ? = 1 THEN ? ELSE last_seen END,
                updated_at = ?
            WHERE camera_id = ?
            """,
            (cam_status, 1 if camera_connected else 0, now, now, camera_id),
        )
        conn.commit()
        row = conn.execute(
            """
            SELECT id, device_id, camera_id, name, status, ai_status, ai_model,
                   last_heartbeat, last_frame_at, revoked
            FROM gateways WHERE device_id = ?
            """,
            (device_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def store_gateway_frame(
    camera_id: str,
    device_id: str,
    jpeg_bytes: bytes,
    ai_status: str = "",
    ai_model: str = "",
    db_path: str | None = None,
) -> tuple[bool, str]:
    """Validate, run cloud YOLOv8n ONNX inference, and cache the annotated JPEG frame."""
    if not is_valid_jpeg(jpeg_bytes):
        return False, "Invalid JPEG frame or exceeds 2MB size limit."

    from services.detection_service import process_uploaded_frame

    try:
        annotated_bytes, _dets, cloud_ai = process_uploaded_frame(
            jpeg_bytes, camera_id, db_path=db_path
        )
        effective_ai_status = cloud_ai.get("status_label") or "AI Detection Not Configured"
        effective_ai_model = cloud_ai.get("model_name") or ""
    except Exception:
        annotated_bytes = jpeg_bytes
        effective_ai_status = "AI Model Error"
        effective_ai_model = ""

    now_iso = utc_now_iso()
    now_mono = time.monotonic()

    with _frame_lock:
        if camera_id not in _frame_cache and len(_frame_cache) >= MAX_CACHED_CAMERAS:
            oldest_key = min(_frame_cache, key=lambda k: _frame_cache[k]["monotonic_at"])
            del _frame_cache[oldest_key]

        _frame_cache[camera_id] = {
            "frame_bytes": annotated_bytes,
            "received_at": now_iso,
            "monotonic_at": now_mono,
            "device_id": device_id,
            "ai_status": effective_ai_status,
            "ai_model": effective_ai_model,
        }

    conn = get_db_connection(db_path)
    try:
        conn.execute(
            """
            UPDATE gateways
            SET status = 'ONLINE', last_frame_at = ?, last_heartbeat = ?,
                ai_status = COALESCE(NULLIF(?, ''), ai_status),
                ai_model = COALESCE(NULLIF(?, ''), ai_model),
                updated_at = ?
            WHERE device_id = ?
            """,
            (now_iso, now_iso, effective_ai_status[:120], effective_ai_model[:80], now_iso, device_id),
        )
        conn.execute(
            """
            UPDATE cameras
            SET status = 'ONLINE', is_configured = 1, last_seen = ?, updated_at = ?
            WHERE camera_id = ?
            """,
            (now_iso, now_iso, camera_id),
        )
        conn.commit()
    finally:
        conn.close()

    return True, "Frame cached."


def get_latest_gateway_frame(camera_id: str) -> tuple[bytes | None, dict[str, Any]]:
    """Return latest cached JPEG frame if fresh; otherwise indicate offline."""
    with _frame_lock:
        entry = _frame_cache.get(camera_id)
        if not entry:
            return None, {"available": False, "reason": "No frame received yet."}

        age = time.monotonic() - entry["monotonic_at"]
        if age > FRAME_STALE_SECONDS:
            return None, {
                "available": False,
                "reason": "Gateway stream timed out (offline).",
                "last_frame_at": entry["received_at"],
            }

        return entry["frame_bytes"], {
            "available": True,
            "received_at": entry["received_at"],
            "device_id": entry["device_id"],
            "age_seconds": round(age, 2),
        }


def get_gateway_summary(camera_id: str = Config.DEFAULT_CAMERA_ID, db_path: str | None = None) -> dict[str, Any]:
    """Summarize gateway connection and frame relay status for dashboard APIs."""
    gateways = list_gateways(db_path)
    active = [g for g in gateways if g["revoked"] == 0]
    primary = active[0] if active else None

    with _frame_lock:
        cached = _frame_cache.get(camera_id)
        frame_fresh = bool(cached and (time.monotonic() - cached["monotonic_at"] <= FRAME_STALE_SECONDS))
        last_frame_at = cached["received_at"] if cached else (primary["last_frame_at"] if primary else None)

    gw_status = "ONLINE" if (primary and (frame_fresh or primary["status"] == "ONLINE")) else "OFFLINE"
    return {
        "paired_count": len(active),
        "gateway_status": gw_status if primary else "NOT_PAIRED",
        "primary_gateway": primary,
        "frame_available": frame_fresh,
        "last_frame_at": last_frame_at,
    }
