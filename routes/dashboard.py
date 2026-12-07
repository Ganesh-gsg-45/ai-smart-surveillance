"""Dashboard page routes and overview/analytics/settings APIs."""

from flask import Blueprint, jsonify, render_template, request

from services.alert_service import get_alert_analytics, list_event_history
from services.auth_service import require_admin_key
from services.camera_service import (
    get_camera_summary,
    get_settings,
    list_cameras,
    update_settings,
)
from services.detection_service import get_ai_model_status, get_detection_analytics, list_detections
from services.gateway_service import get_gateway_summary

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
def overview():
    return render_template("dashboard.html", active_page="overview")


@dashboard_bp.route("/live")
def live_monitoring():
    return render_template("live_monitoring.html", active_page="live")


@dashboard_bp.route("/detections")
def detections_page():
    return render_template("detections.html", active_page="detections")


@dashboard_bp.route("/alerts")
def alerts_page():
    return render_template("alerts.html", active_page="alerts")


@dashboard_bp.route("/history")
def history_page():
    return render_template("history.html", active_page="history")


@dashboard_bp.route("/analytics")
def analytics_page():
    return render_template("analytics.html", active_page="analytics")


@dashboard_bp.route("/settings")
def settings_page():
    return render_template("settings.html", active_page="settings")


@dashboard_bp.route("/api/overview", methods=["GET"])
def api_overview():
    camera_summary = get_camera_summary()
    detection_stats = get_detection_analytics()
    alert_stats = get_alert_analytics()
    recent_activity = list_event_history(limit=10)
    recent_detections = list_detections(limit=5)
    settings = get_settings()
    gateway_summary = get_gateway_summary()

    # Report PC-gateway AI status (do not invoke cloud YOLO ONNX)
    ai_status = {
        "configured": False,
        "model_loaded": False,
        "model_name": None,
        "stream_connected": False,
        "status_label": "AI Detection Not Configured",
        "message": "Waiting for paired PC gateway to report AI status.",
    }
    pg = gateway_summary.get("primary_gateway")
    if pg:
        gw_ai = pg.get("ai_status") or "AI Detection Not Configured"
        ai_status = {
            "configured": gw_ai != "AI Detection Not Configured",
            "model_loaded": gw_ai not in {"AI Detection Not Configured", "AI Model Error", ""},
            "model_name": pg.get("ai_model") or None,
            "stream_connected": gateway_summary["frame_available"],
            "status_label": gw_ai,
            "message": f"Reported by gateway {pg['device_id']} ({pg['status']}).",
        }

    return jsonify(
        {
            "cameras": camera_summary,
            "gateway": gateway_summary,
            "detections": {
                "total": detection_stats["total_detections"],
                "daily": detection_stats["daily_detections"],
                "recent": recent_detections,
            },
            "alerts": {
                "total": alert_stats["total_alerts"],
                "unacknowledged": alert_stats["unacknowledged_alerts"],
                "critical": alert_stats["critical_alerts"],
            },
            "recent_activity": recent_activity,
            "settings": settings,
            "ai_status": ai_status,
        }
    )


@dashboard_bp.route("/api/analytics", methods=["GET"])
def api_analytics():
    detection_stats = get_detection_analytics()
    alert_stats = get_alert_analytics()
    return jsonify(
        {
            "daily_detections": detection_stats["daily_detections"],
            "object_distribution": detection_stats["object_distribution"],
            "alert_trends": alert_stats["alert_trends"],
            "camera_activity": detection_stats["camera_activity"],
        }
    )


@dashboard_bp.route("/api/settings", methods=["GET"])
def api_get_settings():
    summary = get_camera_summary()
    hw_connected = summary.get("primary_status") == "ONLINE"
    return jsonify(
        {
            "settings": get_settings(),
            "cameras": list_cameras(),
            "hardware_connected": hw_connected,
        }
    )


@dashboard_bp.route("/api/settings", methods=["POST"])
@require_admin_key
def api_update_settings():
    summary = get_camera_summary()
    hw_connected = summary.get("primary_status") == "ONLINE"
    payload = request.get_json(silent=True) or {}
    ok, message, settings = update_settings(payload)
    status_code = 200 if ok else 400
    return (
        jsonify(
            {
                "success": ok,
                "message": message,
                "settings": settings,
                "hardware_connected": hw_connected,
            }
        ),
        status_code,
    )
