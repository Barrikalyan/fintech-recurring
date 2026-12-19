from collections import defaultdict, deque
from collections.abc import Callable
from threading import Lock
import time

from fastapi import Request, status

from app.core.exceptions import AppException


class InMemoryRateLimiter:
    """Simple per-process sliding-window rate limiter keyed by (bucket, client IP).

    Note: State is stored in process memory and is therefore per-worker/per-process only.
    For multi-worker production deployments, replace with a shared Redis-backed limiter.
    """

    def __init__(self) -> None:
        self._events: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, bucket: str, client_key: str, max_requests: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (bucket, client_key)

        with self._lock:
            q = self._events[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= max_requests:
                raise AppException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please try again later.",
                    code="RATE_LIMIT_EXCEEDED",
                )
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


rate_limiter = InMemoryRateLimiter()


def get_client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()[:45]
    if request.client and request.client.host:
        return request.client.host[:45]
    return "unknown"


def rate_limit(bucket: str, max_requests: int, window_seconds: int) -> Callable[[Request], None]:
    """FastAPI dependency enforcing an in-memory per-process rate limit."""

    def _dependency(request: Request) -> None:
        ip = get_client_ip(request)
        rate_limiter.check(bucket, ip, max_requests=max_requests, window_seconds=window_seconds)

    return _dependency
