"""Process-local sliding windows for write endpoints, keyed by caller and operation."""

import math
import re
from collections import deque
from datetime import datetime
from threading import Lock

from app.core.config import Settings

_windows: dict[tuple[str, str], deque[float]] = {}
_lock = Lock()
_next_cleanup = 0.0


def reset_rate_limits() -> None:
    global _next_cleanup
    with _lock:
        _windows.clear()
        _next_cleanup = 0.0


def retry_after(path: str, ip: str, now: datetime, settings: Settings) -> int:
    path = path.rstrip("/")
    policies = {
        "/api/auth/register": (
            "register",
            settings.register_rate_limit_max_attempts,
            settings.register_rate_limit_window_seconds,
        ),
        "/api/workshop-applications": (
            "application",
            settings.application_rate_limit_max_attempts,
            settings.application_rate_limit_window_seconds,
        ),
        "/api/workshop-applications/media": (
            "application_media",
            settings.application_rate_limit_max_attempts,
            settings.application_rate_limit_window_seconds,
        ),
        "/api/media/upload": (
            "upload",
            settings.upload_rate_limit_max_attempts,
            settings.upload_rate_limit_window_seconds,
        ),
        "/api/rfqs": (
            "rfq",
            settings.rfq_rate_limit_max_attempts,
            settings.rfq_rate_limit_window_seconds,
        ),
        "/api/auth/change-password": (
            "password",
            settings.password_rate_limit_max_attempts,
            settings.password_rate_limit_window_seconds,
        ),
        "/api/workshop-applications/resubmit-lookup": (
            "lookup",
            settings.password_rate_limit_max_attempts,
            settings.password_rate_limit_window_seconds,
        ),
    }
    policy: tuple[str, int, int] | None
    if re.fullmatch(r"/api/workshops/[^/]+/bookings", path):
        policy = (
            "booking",
            settings.booking_rate_limit_max_attempts,
            settings.booking_rate_limit_window_seconds,
        )
    else:
        policy = policies.get("/api/auth/register" if path == "/dang-ky" else path)
        if policy is None:
            return 0
    scope, limit, seconds = policy
    return _check_window((scope, ip), now.timestamp(), limit, seconds)


def _check_window(key: tuple[str, str], now: float, limit: int, seconds: int) -> int:
    global _next_cleanup
    with _lock:
        if now >= _next_cleanup:
            for expired in [k for k, v in _windows.items() if v[-1] <= now]:
                del _windows[expired]
            _next_cleanup = now + 60
        expirations = _windows.setdefault(key, deque())
        while expirations and expirations[0] <= now:
            expirations.popleft()
        if len(expirations) >= limit:
            return max(1, math.ceil(expirations[0] - now))
        expirations.append(now + seconds)
        return 0
