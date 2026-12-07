"""Authenticated Remote PC Gateway routes and JPEG frame relay endpoints."""

from functools import wraps
from typing import Any, Callable

from flask import Blueprint, Response, g, jsonify, request

from config import Config
from services.alert_service import create_alert
from services.auth_service import (
    check_rate_limit,
    rate_limit_exceeded_response,
    require_admin_key,
)
from services.detection_service import record_detection
from services.gateway_service import (
    get_gateway_summary,
    get_latest_gateway_frame,
    list_gateways,
    record_gateway_heartbeat,
    register_gateway,
    revoke_gateway,
    store_gateway_frame,
    verify_gateway_token,
)

gateway_bp = Blueprint("gateway", __name__)


def require_gateway_auth(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Authenticate gateway uploads using a revocable Bearer device token."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "Missing or invalid Authorization header."}), 401
        token = auth_header[7:].strip()
        gateway = verify_gateway_token(token)
        if not gateway:
            return jsonify({"error": "Invalid or revoked gateway token."}), 401
        g.gateway = gateway
        return fn(*args, **kwargs)

    return wrapper


# ------------------------------------------------------------------
# Dashboard Device Pairing & Management
# ------------------------------------------------------------------
@gateway_bp.route("/api/gateways", methods=["GET"])
@require_admin_key
def api_list_gateways():
    return jsonify(
        {
            "gateways": list_gateways(),
            "summary": get_gateway_summary(),
        }
    )


@gateway_bp.route("/api/gateways/register", methods=["POST"])
@require_admin_key
def api_register_gateway():
    client_ip = request.remote_addr or "unknown"
    if not check_rate_limit(f"pair:{client_ip}", max_requests=10, window_seconds=60):
        return rate_limit_exceeded_response()

    payload = request.get_json(silent=True) or {}
    name = payload.get("name", "ESP32-CAM Direct")
    camera_id = payload.get("camera_id", Config.DEFAULT_CAMERA_ID)
    ok, message, data = register_gateway(name=name, camera_id=camera_id)
    status_code = 201 if ok else 400
    return jsonify({"success": ok, "message": message, "gateway": data}), status_code


@gateway_bp.route("/api/gateways/<device_id>/revoke", methods=["POST"])
@require_admin_key
def api_revoke_gateway(device_id: str):
    ok, message = revoke_gateway(device_id)
    return jsonify({"success": ok, "message": message}), (200 if ok else 404)


# ------------------------------------------------------------------
# Authenticated Gateway Upload Endpoints
# ------------------------------------------------------------------
@gateway_bp.route("/api/gateway/heartbeat", methods=["POST"])
@require_gateway_auth
def api_gateway_heartbeat():
    payload = request.get_json(silent=True) or {}
    gw = g.gateway
    camera_id = str(payload.get("camera_id") or gw["camera_id"]).strip()
    camera_connected = bool(payload.get("camera_connected", False))
    ai_status = str(payload.get("ai_status", "AI Detection Not Configured"))
    ai_model = str(payload.get("ai_model", ""))

    updated = record_gateway_heartbeat(
        device_id=gw["device_id"],
        camera_id=camera_id,
        camera_connected=camera_connected,
        ai_status=ai_status,
        ai_model=ai_model,
    )
    return jsonify({"success": True, "gateway": updated}), 200


@gateway_bp.route("/api/esp32/frame", methods=["POST"])
@gateway_bp.route("/api/gateway/frame", methods=["POST"])
@require_gateway_auth
def api_gateway_frame():
    gw = g.gateway
    if not check_rate_limit(f"frame:{gw['device_id']}", max_requests=180, window_seconds=60):
        return rate_limit_exceeded_response()

    camera_id = gw["camera_id"]
    ai_status = ""
    ai_model = ""
    jpeg_bytes = b""

    if request.files and "frame" in request.files:
        file_obj = request.files["frame"]
        jpeg_bytes = file_obj.read()
        camera_id = str(request.form.get("camera_id") or camera_id).strip()
        ai_status = str(request.form.get("ai_status", ""))
        ai_model = str(request.form.get("ai_model", ""))
    elif request.content_type and "image/jpeg" in request.content_type:
        jpeg_bytes = request.get_data()
        camera_id = str(request.headers.get("X-Camera-Id") or camera_id).strip()
        ai_status = str(request.headers.get("X-AI-Status", ""))
        ai_model = str(request.headers.get("X-AI-Model", ""))
    else:
        return jsonify({"error": "Expected multipart 'frame' or image/jpeg body."}), 400

    ok, msg = store_gateway_frame(
        camera_id=camera_id,
        device_id=gw["device_id"],
        jpeg_bytes=jpeg_bytes,
        ai_status=ai_status,
        ai_model=ai_model,
    )
    return jsonify({"success": ok, "message": msg}), (200 if ok else 400)


@gateway_bp.route("/api/gateway/events", methods=["POST"])
@require_gateway_auth
def api_gateway_events():
    payload = request.get_json(silent=True) or {}
    gw = g.gateway
    camera_id = str(payload.get("camera_id") or gw["camera_id"]).strip()

    detections_in = payload.get("detections") or []
    alerts_in = payload.get("alerts") or []

    saved_detections = 0
    saved_alerts = 0

    for det in detections_in:
        if not isinstance(det, dict):
            continue
        det_payload = {**det, "camera_id": det.get("camera_id") or camera_id}
        ok, _, _ = record_detection(det_payload)
        if ok:
            saved_detections += 1

    for alr in alerts_in:
        if not isinstance(alr, dict):
            continue
        alr_payload = {**alr, "camera_id": alr.get("camera_id") or camera_id}
        ok, _, _ = create_alert(alr_payload)
        if ok:
            saved_alerts += 1

    return (
        jsonify(
            {
                "success": True,
                "saved_detections": saved_detections,
                "saved_alerts": saved_alerts,
            }
        ),
        201,
    )


# ------------------------------------------------------------------
# Dashboard Remote Frame Relay Retrieval
# ------------------------------------------------------------------
@gateway_bp.route("/api/cameras/<camera_id>/latest.jpg", methods=["GET"])
def api_camera_latest_frame(camera_id: str):
    """Serve latest JPEG frame uploaded by the remote PC gateway."""
    frame_bytes, meta = get_latest_gateway_frame(camera_id)
    if not frame_bytes:
        return jsonify(meta), 404

    resp = Response(frame_bytes, mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["X-Frame-Received-At"] = str(meta.get("received_at", ""))
    return resp
