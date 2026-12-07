"""Camera configuration and status REST API routes."""

from flask import Blueprint, Response, jsonify, request

from config import Config
from services.ai_worker import generate_mjpeg_frames
from services.auth_service import roles_required
from services.camera_service import (
    get_camera_summary,
    list_cameras,
    probe_camera_status,
    test_camera_connection,
    update_camera_config,
)

camera_bp = Blueprint("camera", __name__)


@camera_bp.route("/api/cameras", methods=["GET"])
@roles_required("ADMIN", "VIEWER")
def api_list_cameras():
    return jsonify(
        {
            "cameras": list_cameras(),
            "summary": get_camera_summary(),
        }
    )


@camera_bp.route("/api/cameras/<camera_id>/status", methods=["GET"])
@roles_required("ADMIN", "VIEWER")
def api_camera_status(camera_id: str):
    probe = request.args.get("probe", "0") == "1"
    camera = probe_camera_status(camera_id, probe_network=probe)
    if not camera:
        return jsonify({"error": "Camera not found."}), 404
    return jsonify({"camera": camera})


@camera_bp.route("/api/cameras/config", methods=["POST"])
@roles_required("ADMIN")
def api_camera_config():
    payload = request.get_json(silent=True) or {}
    camera_id = payload.get("camera_id", Config.DEFAULT_CAMERA_ID)
    name = payload.get("name", "")
    ip_address = payload.get("ip_address", "")
    homepage_url = payload.get("homepage_url", "")
    stream_url = payload.get("stream_url", "")

    ok, message, camera = update_camera_config(
        camera_id=camera_id,
        name=name,
        ip_address=ip_address,
        homepage_url=homepage_url,
        stream_url=stream_url,
    )
    status_code = 200 if ok else 400
    return (
        jsonify(
            {
                "success": ok,
                "message": message,
                "camera": camera,
            }
        ),
        status_code,
    )


@camera_bp.route("/api/cameras/test", methods=["POST"])
@roles_required("ADMIN")
def api_camera_test():
    payload = request.get_json(silent=True) or {}
    camera_id = payload.get("camera_id", Config.DEFAULT_CAMERA_ID)
    homepage_url = payload.get("homepage_url")
    stream_url = payload.get("stream_url")

    result = test_camera_connection(
        camera_id=camera_id,
        homepage_url=homepage_url,
        stream_url=stream_url,
    )
    return jsonify(result), 200


@camera_bp.route("/api/cameras/<camera_id>/stream", methods=["GET"])
@roles_required("ADMIN", "VIEWER")
def api_camera_stream(camera_id: str):
    """Serve AI-annotated MJPEG stream proxied from the configured ESP32-CAM."""
    _ = camera_id
    return Response(
        generate_mjpeg_frames(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )
