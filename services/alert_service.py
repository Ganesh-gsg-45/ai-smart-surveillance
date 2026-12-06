"""Security alert and event history service."""

from typing import Any

from database.database import get_db_connection, utc_now_iso

VALID_SEVERITIES = {"CRITICAL", "HIGH", "MEDIUM", "LOW"}


def list_alerts(
    severity: str | None = None,
    acknowledged: str | None = None,
    limit: int = 100,
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    """Return security alerts ordered newest first."""
    query = "SELECT * FROM alerts WHERE 1=1"
    params: list[Any] = []

    if severity and severity.upper() in VALID_SEVERITIES:
        query += " AND UPPER(severity) = ?"
        params.append(severity.upper())

    if acknowledged in {"0", "1", "true", "false"}:
        ack_val = 1 if acknowledged in {"1", "true"} else 0
        query += " AND acknowledged = ?"
        params.append(ack_val)

    query += " ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(max(1, min(limit, 500)))

    conn = get_db_connection(db_path)
    try:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def create_alert(
    data: dict[str, Any],
    db_path: str | None = None,
) -> tuple[bool, str, dict[str, Any] | None]:
    """Validate and store a security alert and log it to event_history."""
    camera_id = str(data.get("camera_id", "")).strip()
    alert_type = str(data.get("alert_type", "")).strip()
    severity = str(data.get("severity", "MEDIUM")).strip().upper()
    message = str(data.get("message", "")).strip()
    created_at = str(data.get("created_at", "")).strip() or utc_now_iso()

    if not camera_id:
        return False, "camera_id is required.", None
    if not alert_type:
        return False, "alert_type is required.", None
    if severity not in VALID_SEVERITIES:
        return False, "severity must be CRITICAL, HIGH, MEDIUM, or LOW.", None

    conn = get_db_connection(db_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO alerts (
                camera_id, alert_type, severity, message, acknowledged, acknowledged_at, created_at
            ) VALUES (?, ?, ?, ?, 0, NULL, ?)
            """,
            (camera_id, alert_type, severity, message, created_at),
        )
        new_id = cursor.lastrowid

        conn.execute(
            """
            INSERT INTO event_history (
                camera_id, event_category, object_detected, details, evidence_image, created_at
            ) VALUES (?, 'ALERT', ?, ?, '', ?)
            """,
            (
                camera_id,
                alert_type,
                f"[{severity}] {message or alert_type}",
                created_at,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM alerts WHERE id = ?", (new_id,)).fetchone()
        return True, "Security alert created.", dict(row) if row else None
    finally:
        conn.close()


def acknowledge_alert(
    alert_id: int,
    db_path: str | None = None,
) -> tuple[bool, str, dict[str, Any] | None]:
    """Mark a security alert as acknowledged."""
    now = utc_now_iso()
    conn = get_db_connection(db_path)
    try:
        existing = conn.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()
        if not existing:
            return False, "Alert not found.", None

        conn.execute(
            """
            UPDATE alerts
            SET acknowledged = 1, acknowledged_at = ?
            WHERE id = ?
            """,
            (now, alert_id),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()
        return True, "Alert acknowledged.", dict(row) if row else None
    finally:
        conn.close()


def get_alert_analytics(db_path: str | None = None) -> dict[str, Any]:
    """Compute alert counts and daily trends strictly from stored records."""
    conn = get_db_connection(db_path)
    try:
        total = conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
        unack = conn.execute(
            "SELECT COUNT(*) FROM alerts WHERE acknowledged = 0"
        ).fetchone()[0]
        critical = conn.execute(
            "SELECT COUNT(*) FROM alerts WHERE severity = 'CRITICAL' AND acknowledged = 0"
        ).fetchone()[0]

        trend_rows = conn.execute(
            """
            SELECT SUBSTR(created_at, 1, 10) AS day, COUNT(*) AS count
            FROM alerts
            GROUP BY day
            ORDER BY day ASC
            LIMIT 30
            """
        ).fetchall()

        return {
            "total_alerts": total,
            "unacknowledged_alerts": unack,
            "critical_alerts": critical,
            "alert_trends": [dict(r) for r in trend_rows],
        }
    finally:
        conn.close()


def list_event_history(
    category: str | None = None,
    camera_id: str | None = None,
    search: str | None = None,
    limit: int = 200,
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    """Query event_history with optional category, camera, and text filters."""
    query = "SELECT * FROM event_history WHERE 1=1"
    params: list[Any] = []

    if category and category.upper() != "ALL":
        query += " AND UPPER(event_category) = ?"
        params.append(category.upper())

    if camera_id:
        query += " AND camera_id = ?"
        params.append(camera_id.strip())

    if search:
        term = f"%{search.strip()}%"
        query += " AND (object_detected LIKE ? OR details LIKE ? OR camera_id LIKE ?)"
        params.extend([term, term, term])

    query += " ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(max(1, min(limit, 500)))

    conn = get_db_connection(db_path)
    try:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
