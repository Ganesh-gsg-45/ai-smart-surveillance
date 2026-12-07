"""Management API key verification and rate limiting (no user accounts or login)."""

import hmac
import threading
import time
from collections import defaultdict, deque
from functools import wraps
from typing import Any, Callable

from flask import current_app, jsonify, request

from config import Config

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


def require_admin_key(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Protect management endpoints with SURVEILLANCE_ADMIN_KEY using constant-time comparison."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        expected = (
            current_app.config.get("SURVEILLANCE_ADMIN_KEY")
            or Config.SURVEILLANCE_ADMIN_KEY
            or ""
        ).strip()
        if not expected:
            return (
                jsonify(
                    {
                        "error": "Management API key is not configured on the server (SURVEILLANCE_ADMIN_KEY)."
                    }
                ),
                503,
            )

        provided = (request.headers.get("X-Admin-Key") or "").strip()
        if not provided:
            return jsonify({"error": "Missing X-Admin-Key header."}), 401

        if not hmac.compare_digest(expected, provided):
            return jsonify({"error": "Invalid X-Admin-Key."}), 403

        return fn(*args, **kwargs)

    return wrapper
