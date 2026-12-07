"""Detection, security alert, and event history REST API routes."""

from flask import Blueprint, jsonify, request

from services.alert_service import (
    acknowledge_alert,
    create_alert,
    list_alerts,
    list_event_history,
)
from services.auth_service import roles_required
from services.detection_service import (
    get_ai_model_status,
    list_detections,
    record_detection,
)
from services.gateway_service import get_gateway_summary

events_bp = Blueprint("events", __name__)


@events_bp.route("/api/detections", methods=["GET", "POST"])
@roles_required("ADMIN", "VIEWER")
def api_detections():
    if request.method == "GET":
        camera_id = request.args.get("camera_id")
        object_class = request.args.get("object_class")
        limit = request.args.get("limit", default=100, type=int)
        items = list_detections(
            camera_id=camera_id,
            object_class=object_class,
            limit=limit,
        )
        ai_status = get_ai_model_status()
        gw_summary = get_gateway_summary()
        pg = gw_summary.get("primary_gateway")
        if pg:
            gw_ai = pg.get("ai_status") or "AI Detection Not Configured"
            ai_status = {
                "configured": gw_ai != "AI Detection Not Configured",
                "model_loaded": gw_ai not in {"AI Detection Not Configured", "AI Model Error", ""},
                "model_name": pg.get("ai_model") or None,
                "stream_connected": gw_summary["frame_available"],
                "status_label": gw_ai,
                "message": f"Reported by gateway {pg['device_id']} ({pg['status']}).",
            }
        return jsonify(
            {
                "detections": items,
                "count": len(items),
                "ai_status": ai_status,
            }
        )

    from flask import session
    if str(session.get("role", "")).upper() != "ADMIN":
        return jsonify({"error": "Administrator privileges required."}), 403

    payload = request.get_json(silent=True) or {}
    ok, message, item = record_detection(payload)
    status_code = 201 if ok else 400
    return jsonify({"success": ok, "message": message, "detection": item}), status_code


@events_bp.route("/api/alerts", methods=["GET", "POST"])
@roles_required("ADMIN", "VIEWER")
def api_alerts():
    if request.method == "GET":
        severity = request.args.get("severity")
        acknowledged = request.args.get("acknowledged")
        limit = request.args.get("limit", default=100, type=int)
        items = list_alerts(
            severity=severity,
            acknowledged=acknowledged,
            limit=limit,
        )
        return jsonify({"alerts": items, "count": len(items)})

    from flask import session
    if str(session.get("role", "")).upper() != "ADMIN":
        return jsonify({"error": "Administrator privileges required."}), 403

    payload = request.get_json(silent=True) or {}
    ok, message, item = create_alert(payload)
    status_code = 201 if ok else 400
    return jsonify({"success": ok, "message": message, "alert": item}), status_code


@events_bp.route("/api/alerts/<int:alert_id>/acknowledge", methods=["POST"])
@roles_required("ADMIN")
def api_acknowledge_alert(alert_id: int):
    ok, message, item = acknowledge_alert(alert_id)
    status_code = 200 if ok else 404
    return jsonify({"success": ok, "message": message, "alert": item}), status_code


@events_bp.route("/api/history", methods=["GET"])
@roles_required("ADMIN", "VIEWER")
def api_history():
    category = request.args.get("category")
    camera_id = request.args.get("camera_id")
    search = request.args.get("search")
    limit = request.args.get("limit", default=200, type=int)
    items = list_event_history(
        category=category,
        camera_id=camera_id,
        search=search,
        limit=limit,
    )
    return jsonify({"history": items, "count": len(items)})
