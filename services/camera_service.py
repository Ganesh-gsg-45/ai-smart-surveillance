"""Camera integration and configuration service.

Keeps hardware communication separate from dashboard presentation logic.
"""

import ipaddress
import re
from typing import Any
from urllib.parse import urlparse

import requests

from config import Config
from database.database import get_db_connection, utc_now_iso

HOSTNAME_RE = re.compile(r"^[a-zA-Z0-9.-]{1,253}$")


def _row_to_dict(row: Any) -> dict[str, Any]:
    return dict(row) if row is not None else {}


def _is_valid_ip_or_host(value: str) -> bool:
    """Validate an IPv4/IPv6 address or local hostname."""
    if not value:
        return True
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return bool(HOSTNAME_RE.match(value))


def _is_valid_stream_url(value: str) -> bool:
    """Validate an HTTP, HTTPS, or RTSP stream URL."""
    if not value:
        return True
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https", "rtsp"} and bool(parsed.netloc)


def _is_valid_http_url(value: str) -> bool:
    """Validate an HTTP or HTTPS URL."""
    if not value:
        return True
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def list_cameras(db_path: str | None = None) -> list[dict[str, Any]]:
    """Return all registered cameras ordered by ID."""
    conn = get_db_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM cameras ORDER BY id ASC"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_camera(camera_id: str, db_path: str | None = None) -> dict[str, Any] | None:
    """Fetch a single camera by its camera_id."""
    conn = get_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM cameras WHERE camera_id = ?",
            (camera_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_camera_summary(db_path: str | None = None) -> dict[str, Any]:
    """Compute aggregate camera counts without inventing statuses."""
    cameras = list_cameras(db_path)
    total = len(cameras)
    online = sum(1 for c in cameras if c["status"] == "ONLINE")
    offline = sum(1 for c in cameras if c["status"] == "OFFLINE")
    not_configured = sum(1 for c in cameras if c["status"] == "NOT_CONFIGURED")

    primary = cameras[0] if cameras else None
    primary_status = primary["status"] if primary else "NOT_CONFIGURED"

    return {
        "total_cameras": total,
        "online_cameras": online,
        "offline_cameras": offline,
        "not_configured_cameras": not_configured,
        "primary_status": primary_status,
        "primary_camera": primary,
    }


def update_camera_config(
    camera_id: str,
    name: str,
    ip_address: str,
    stream_url: str,
    homepage_url: str = "",
    db_path: str | None = None,
) -> tuple[bool, str, dict[str, Any] | None]:
    """Validate and persist camera configuration in SQLite."""
    clean_id = (camera_id or Config.DEFAULT_CAMERA_ID).strip()
    clean_name = (name or "").strip()
    clean_ip = (ip_address or "").strip()
    clean_homepage = (homepage_url or "").strip()
    clean_url = (stream_url or "").strip()

    if not clean_name:
        return False, "Camera name is required.", None
    if len(clean_name) > 80:
        return False, "Camera name must be 80 characters or fewer.", None
    if not _is_valid_ip_or_host(clean_ip):
        return False, "Invalid camera IP address or hostname.", None
    if not _is_valid_http_url(clean_homepage):
        return False, "Homepage URL must start with http:// or https://.", None
    if not _is_valid_stream_url(clean_url):
        return False, "Stream URL must start with http://, https://, or rtsp://.", None

    is_configured = 1 if (clean_ip or clean_homepage or clean_url) else 0
    # Never claim ONLINE until an actual hardware probe succeeds.
    new_status = "OFFLINE" if is_configured else "NOT_CONFIGURED"
    now = utc_now_iso()

    conn = get_db_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT id FROM cameras WHERE camera_id = ?",
            (clean_id,),
        ).fetchone()

        if existing:
            conn.execute(
                """
                UPDATE cameras
                SET name = ?, ip_address = ?, homepage_url = ?, stream_url = ?,
                    status = ?, is_configured = ?, updated_at = ?
                WHERE camera_id = ?
                """,
                (clean_name, clean_ip, clean_homepage, clean_url, new_status, is_configured, now, clean_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO cameras (
                    camera_id, name, ip_address, homepage_url, stream_url,
                    status, is_configured, last_seen, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
                """,
                (clean_id, clean_name, clean_ip, clean_homepage, clean_url, new_status, is_configured, now, now),
            )

        conn.execute(
            """
            INSERT INTO event_history (
                camera_id, event_category, object_detected, details, evidence_image, created_at
            ) VALUES (?, 'CAMERA', '', ?, '', ?)
            """,
            (
                clean_id,
                f"Camera configuration updated (configured={bool(is_configured)}).",
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return True, "Camera configuration saved.", get_camera(clean_id, db_path)


def _probe_http_endpoint(url: str, stream: bool = False) -> dict[str, Any]:
    """Probe an HTTP/HTTPS endpoint and classify the outcome."""
    clean = (url or "").strip()
    if not clean:
        return {"status": "Not Configured", "connected": False, "http_code": None, "detail": "URL not set."}
    if not _is_valid_http_url(clean):
        return {"status": "Invalid URL", "connected": False, "http_code": None, "detail": "Invalid HTTP/HTTPS URL."}

    try:
        resp = requests.get(clean, timeout=Config.CAMERA_PROBE_TIMEOUT, stream=stream)
        code = resp.status_code
        resp.close()
        if code < 400:
            return {"status": "Connected", "connected": True, "http_code": code, "detail": f"HTTP {code} OK"}
        return {"status": "Connection Failed", "connected": False, "http_code": code, "detail": f"HTTP {code}"}
    except requests.Timeout:
        return {"status": "Timeout", "connected": False, "http_code": None, "detail": "Request timed out."}
    except requests.RequestException as exc:
        return {"status": "Connection Failed", "connected": False, "http_code": None, "detail": str(exc)}


def test_camera_connection(
    camera_id: str | None = None,
    homepage_url: str | None = None,
    stream_url: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Test reachability of camera homepage and stream endpoints."""
    target_id = (camera_id or Config.DEFAULT_CAMERA_ID).strip()
    camera = get_camera(target_id, db_path)

    hp_url = homepage_url if homepage_url is not None else (camera.get("homepage_url", "") if camera else "")
    st_url = stream_url if stream_url is not None else (camera.get("stream_url", "") if camera else "")

    hp_result = _probe_http_endpoint(hp_url, stream=False)
    st_result = _probe_http_endpoint(st_url, stream=True)

    # Overall classification
    if st_result["status"] == "Invalid URL" or hp_result["status"] == "Invalid URL":
        overall = "Invalid URL"
        connected = False
    elif st_result["connected"] or (not st_url.strip() and hp_result["connected"]):
        overall = "Connected"
        connected = True
    elif st_result["status"] == "Timeout" or hp_result["status"] == "Timeout":
        overall = "Timeout"
        connected = False
    else:
        overall = "Connection Failed"
        connected = False

    if camera and camera.get("is_configured"):
        now = utc_now_iso()
        new_status = "ONLINE" if connected else "OFFLINE"
        last_seen = now if connected else camera.get("last_seen")
        conn = get_db_connection(db_path)
        try:
            conn.execute(
                "UPDATE cameras SET status = ?, last_seen = ?, updated_at = ? WHERE camera_id = ?",
                (new_status, last_seen, now, target_id),
            )
            conn.commit()
        finally:
            conn.close()
        camera = get_camera(target_id, db_path)

    return {
        "overall_status": overall,
        "connected": connected,
        "homepage": hp_result,
        "stream": st_result,
        "camera": camera,
    }


def probe_camera_status(
    camera_id: str,
    probe_network: bool = False,
    db_path: str | None = None,
) -> dict[str, Any] | None:
    """Return camera status; optionally probe configured HTTP stream endpoint."""
    camera = get_camera(camera_id, db_path)
    if not camera:
        return None

    if not camera["is_configured"] or not probe_network:
        return camera

    # Prefer homepage_url (port 80) for status probing so we don't contend
    # with an active single-client MJPEG stream on port 81.
    target = camera.get("homepage_url") or camera["stream_url"] or (
        f"http://{camera['ip_address']}" if camera["ip_address"] else ""
    )
    if not target or not target.startswith(("http://", "https://")):
        return camera

    result = _probe_http_endpoint(target, stream=(target == camera["stream_url"]))
    now = utc_now_iso()
    new_status = "ONLINE" if result["connected"] else "OFFLINE"
    last_seen = now if result["connected"] else camera["last_seen"]

    conn = get_db_connection(db_path)
    try:
        conn.execute(
            """
            UPDATE cameras
            SET status = ?, last_seen = ?, updated_at = ?
            WHERE camera_id = ?
            """,
            (new_status, last_seen, now, camera_id),
        )
        conn.commit()
    finally:
        conn.close()

    return get_camera(camera_id, db_path)


def get_settings(db_path: str | None = None) -> dict[str, str]:
    """Return all persisted dashboard settings."""
    conn = get_db_connection(db_path)
    try:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}
    finally:
        conn.close()


def update_settings(
    payload: dict[str, Any],
    db_path: str | None = None,
) -> tuple[bool, str, dict[str, str]]:
    """Validate and update dashboard & monitoring settings in SQLite."""
    updates: dict[str, str] = {}

    if "refresh_interval" in payload:
        try:
            interval = int(payload["refresh_interval"])
        except (TypeError, ValueError):
            return False, "Refresh interval must be an integer.", get_settings(db_path)
        if not (1 <= interval <= 300):
            return False, "Refresh interval must be between 1 and 300 seconds.", get_settings(db_path)
        updates["refresh_interval"] = str(interval)

    if "detection_threshold" in payload:
        try:
            threshold = float(payload["detection_threshold"])
        except (TypeError, ValueError):
            return False, "Detection threshold must be a number.", get_settings(db_path)
        if not (0.05 <= threshold <= 1.0):
            return False, "Detection threshold must be between 0.05 and 1.00.", get_settings(db_path)
        updates["detection_threshold"] = f"{threshold:.2f}"

    for bool_key in ("monitoring_enabled", "restricted_area_alerts", "alert_notifications"):
        if bool_key in payload:
            val = payload[bool_key]
            if isinstance(val, bool):
                updates[bool_key] = "true" if val else "false"
            elif isinstance(val, str) and val.lower() in {"true", "false"}:
                updates[bool_key] = val.lower()
            else:
                return False, f"{bool_key} must be a boolean.", get_settings(db_path)

    if not updates:
        return False, "No valid settings provided.", get_settings(db_path)

    now = utc_now_iso()
    conn = get_db_connection(db_path)
    try:
        for key, value in updates.items():
            conn.execute(
                """
                INSERT INTO settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, value, now),
            )
        conn.commit()
    finally:
        conn.close()

    return True, "Settings updated successfully.", get_settings(db_path)
