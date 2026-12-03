"""Sliding-window in-memory rate limiter middleware for API protection."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request, status
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.core.config import get_settings
from app.core.errors import error_response


class RateLimiter:
    """Thread-safe sliding-window per-client request rate limiter."""

    def __init__(self, limit_per_minute: int = 300) -> None:
        self.limit_per_minute = limit_per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        """Return (allowed, remaining) for the current 60-second window."""
        if self.limit_per_minute <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - 60.0
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.limit_per_minute:
                return False, 0
            q.append(now)
            return True, self.limit_per_minute - len(q)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """FastAPI middleware enforcing per-IP sliding-window rate limits."""

    def __init__(self, app, limiter: RateLimiter | None = None) -> None:
        super().__init__(app)
        self.limiter = limiter

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Skip rate limit for health check and static UI view
        if request.url.path in {"/health", "/", "/ui", "/favicon.ico"}:
            return await call_next(request)

        limiter = self.limiter or RateLimiter(get_settings().rate_limit_per_minute)
        client_ip = request.client.host if request.client else "local"
        allowed, remaining = limiter.allow(client_ip)
        if not allowed:
            return error_response(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                code="RATE_LIMIT_EXCEEDED",
                message="Too many requests; please retry shortly.",
                details={"limit_per_minute": limiter.limit_per_minute},
            )
        response = await call_next(request)
        if limiter.limit_per_minute > 0:
            response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
