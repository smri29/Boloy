"""Service-to-service authentication helpers."""

import hashlib
import hmac
from collections import defaultdict
from threading import Lock
from time import monotonic

from fastapi import Header, HTTPException, status

from .config import Settings


def build_internal_auth(settings: Settings):
    def require_internal_access(x_boloy_token: str | None = Header(default=None)) -> None:
        if not settings.internal_token:
            if settings.is_production:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Boloy internal authentication is not configured",
                )
            return
        if not x_boloy_token or not hmac.compare_digest(
            hashlib.sha256(x_boloy_token.encode()).digest(),
            hashlib.sha256(settings.internal_token.encode()).digest(),
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Boloy service token",
            )

    return require_internal_access


class InMemoryRateLimiter:
    """Single-instance limiter; use a shared Redis limiter at the gateway scale."""

    def __init__(self):
        self._windows: dict[str, tuple[float, int]] = defaultdict(lambda: (0.0, 0))
        self._lock = Lock()

    def check(self, key: str, limit: int) -> tuple[bool, int, int]:
        now = monotonic()
        with self._lock:
            started, count = self._windows[key]
            if now - started >= 60:
                started, count = now, 0
            count += 1
            self._windows[key] = (started, count)
            remaining = max(0, limit - count)
            reset = max(1, int(60 - (now - started)))
            return count <= limit, remaining, reset
