"""Main runner for the Local ESP32-CAM PC Gateway + AI Detection."""

import signal
import sys
import time
from typing import Any

import cv2

from camera_client import CameraClient
from cloud_client import CloudClient
from config import load_config
from detection_engine import DetectionEngine


_running = True


def _handle_signal(signum: int, frame: Any) -> None:
    global _running
    _ = (signum, frame)
    print("\n[GATEWAY] Stopping gracefully...")
    _running = False


def main() -> int:
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    cfg = load_config()
    if not cfg.stream_url:
        print("[ERROR] Camera stream URL is not set. Configure STREAM_URL or CAMERA_IP in gateway_config.json or env.")
        return 1
    if not cfg.gateway_token:
        print("[ERROR] GATEWAY_TOKEN is not set. Pair a gateway in System Settings on the dashboard first.")
        return 1

    print("============================================================")
    print("  AI Smart Surveillance - Local PC Gateway")
    print("============================================================")
    print(f"  Camera ID   : {cfg.camera_id}")
    print(f"  Stream URL  : {cfg.stream_url}")
    print(f"  Cloud URL   : {cfg.cloud_url}")
    print(f"  Model Type  : {cfg.model_type}")
    print("============================================================")

    detector = DetectionEngine(
        model_type=cfg.model_type,
        model_path=cfg.model_path,
        confidence_threshold=cfg.confidence_threshold,
    )
    print(f"[AI] {detector.status_label}")
    if detector.error_message:
        print(f"[AI] Note: {detector.error_message}")

    camera = CameraClient(cfg.stream_url)
    cloud = CloudClient(
        cfg.cloud_url,
        cfg.gateway_token,
        allow_insecure_http=cfg.allow_insecure_http,
        queue_file=cfg.event_queue_file,
        max_queue_size=cfg.max_event_queue_size,
    )

    last_heartbeat = 0.0
    last_frame_upload = 0.0
    last_det_log: dict[str, float] = {}
    last_alert_log = 0.0

    while _running:
        now = time.time()

        ok, frame = camera.read_frame()
        if not ok:
            print(f"[CAMERA] {camera.last_error} Retrying...")
            if now - last_heartbeat >= cfg.heartbeat_interval:
                last_heartbeat = now
                hb_ok, hb_msg = cloud.send_heartbeat(
                    cfg.camera_id, False, detector.status_label, detector.model_name
                )
                print(f"[CLOUD] Heartbeat (camera offline): {hb_msg if hb_ok else hb_msg}")
            continue

        annotated, detections = detector.process_frame(frame)

        # Upload detections with per-class cooldown
        events_to_send: list[dict[str, Any]] = []
        alerts_to_send: list[dict[str, Any]] = []
        for det in detections:
            cls_name = det["object_class"]
            if now - last_det_log.get(cls_name, 0.0) >= cfg.detection_cooldown:
                last_det_log[cls_name] = now
                events_to_send.append(det)
            if cfg.restricted_area_alerts and "person" in cls_name.lower():
                if now - last_alert_log >= 15.0:
                    last_alert_log = now
                    alerts_to_send.append(
                        {
                            "alert_type": "RESTRICTED_AREA_ENTRY",
                            "severity": "HIGH",
                            "message": f"Gateway detected {cls_name} ({det['confidence'] * 100:.1f}% confidence).",
                        }
                    )

        if events_to_send or alerts_to_send:
            ev_ok, ev_msg = cloud.upload_events(cfg.camera_id, events_to_send, alerts_to_send)
            print(f"[AI] Uploaded {len(events_to_send)} detections, {len(alerts_to_send)} alerts -> {ev_msg}")

        # Upload selected JPEG frames at configurable rate
        if now - last_frame_upload >= cfg.frame_upload_interval:
            last_frame_upload = now
            enc_ok, encoded = cv2.imencode(
                ".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), cfg.jpeg_quality]
            )
            if enc_ok:
                up_ok, up_msg = cloud.upload_frame(
                    cfg.camera_id, encoded.tobytes(), detector.status_label, detector.model_name
                )
                if not up_ok:
                    print(f"[CLOUD] Frame upload failed: {up_msg}")

        # Periodic heartbeat
        if now - last_heartbeat >= cfg.heartbeat_interval:
            last_heartbeat = now
            hb_ok, hb_msg = cloud.send_heartbeat(
                cfg.camera_id, True, detector.status_label, detector.model_name
            )
            print(f"[STATUS] Camera=ONLINE | AI={detector.status_label} | Cloud={hb_msg}")

    camera.release()
    print("[GATEWAY] Exited cleanly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
