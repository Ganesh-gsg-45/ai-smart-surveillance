"""Authentication, role-based access control, CSRF protection, and rate limiting."""

import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from functools import wraps
from typing import Any, Callable

from flask import jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database.database import get_db_connection, utc_now_iso

VALID_ROLES = {"ADMIN", "VIEWER"}

_rate_lock = threading.Lock()
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


def reset_rate_limits() -> None:
    """Clear rate-limit buckets (used by automated tests)."""
    with _rate_lock:
        _rate_buckets.clear()


def check_rate_limit(key: str, max_requests: int, window_seconds: int) -> bool:
    """Return True if request is within limit, False if rate-limited."""
    now = time.monotonic()
    with _rate_lock:
        bucket = _rate_buckets[key]
        while bucket and (now - bucket[0]) > window_seconds:
            bucket.popleft()
        if len(bucket) >= max_requests:
            return False
        bucket.append(now)
        return True


def rate_limit_exceeded_response() -> tuple[Any, int]:
    return jsonify({"error": "Too many requests. Please slow down and try again."}), 429


def get_csrf_token() -> str:
    """Return the per-session CSRF token, creating one if absent."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def validate_csrf_token() -> bool:
    """Validate CSRF token from X-CSRFToken header or form field."""
    expected = session.get("csrf_token", "")
    provided = (
        request.headers.get("X-CSRFToken")
        or request.form.get("csrf_token")
        or ""
    )
    if not expected or not provided:
        return False
    return hmac.compare_digest(str(expected), str(provided))


def authenticate_user(
    username: str, password: str, db_path: str | None = None
) -> dict[str, Any] | None:
    """Verify username and password against stored PBKDF2/scrypt hash."""
    clean_user = (username or "").strip()
    if not clean_user or not password:
        return None

    conn = get_db_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT id, username, password_hash, role, is_active
            FROM users
            WHERE username = ? AND is_active = 1
            """,
            (clean_user,),
        ).fetchone()
        if not row:
            return None
        if not check_password_hash(row["password_hash"], password):
            return None
        return {
            "id": row["id"],
            "username": row["username"],
            "role": row["role"],
        }
    finally:
        conn.close()


def create_user(
    username: str, password: str, role: str = "VIEWER", db_path: str | None = None
) -> tuple[bool, str]:
    """Create a user with a hashed password and validated role."""
    clean_user = (username or "").strip()
    clean_role = (role or "VIEWER").strip().upper()
    if not clean_user or len(password or "") < 6:
        return False, "Username and password (min 6 chars) are required."
    if clean_role not in VALID_ROLES:
        return False, "Role must be ADMIN or VIEWER."

    now = utc_now_iso()
    conn = get_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO users (username, password_hash, role, is_active, created_at)
            VALUES (?, ?, ?, 1, ?)
            """,
            (clean_user, generate_password_hash(password), clean_role, now),
        )
        conn.commit()
        return True, "User created."
    except Exception:
        return False, "Username already exists."
    finally:
        conn.close()


def _is_api_request() -> bool:
    return request.path.startswith("/api/")


def login_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Require an authenticated user session."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not session.get("user_id"):
            if _is_api_request():
                return jsonify({"error": "Authentication required."}), 401
            return redirect(url_for("auth.login", next=request.path))
        return fn(*args, **kwargs)

    return wrapper


def roles_required(*allowed_roles: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Require an authenticated user whose role is in allowed_roles."""
    allowed = {r.upper() for r in allowed_roles}

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if not session.get("user_id"):
                if _is_api_request():
                    return jsonify({"error": "Authentication required."}), 401
                return redirect(url_for("auth.login", next=request.path))

            role = str(session.get("role", "")).upper()
            if role not in allowed:
                if _is_api_request():
                    return jsonify({"error": "Administrator privileges required."}), 403
                return (
                    jsonify({"error": "Access denied for your role."}),
                    403,
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator
