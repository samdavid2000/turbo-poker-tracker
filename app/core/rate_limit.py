from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from threading import Lock
from time import monotonic

from fastapi import Request


@dataclass(slots=True, frozen=True)
class RateLimitResult:
    allowed: bool
    retry_after_seconds: int = 0


class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(
        self,
        *,
        bucket: str,
        identifier: str,
        max_attempts: int,
        window_seconds: int,
    ) -> RateLimitResult:
        now = monotonic()
        cache_key = (bucket, identifier)

        with self._lock:
            attempts = self._buckets[cache_key]
            while attempts and now - attempts[0] >= window_seconds:
                attempts.popleft()

            if len(attempts) >= max_attempts:
                retry_after = max(1, int(window_seconds - (now - attempts[0])))
                return RateLimitResult(
                    allowed=False,
                    retry_after_seconds=retry_after,
                )

            attempts.append(now)
            return RateLimitResult(allowed=True)


def client_identifier_from_request(request: Request) -> str:
    if cloudflare_ip := request.headers.get("CF-Connecting-IP"):
        return cloudflare_ip.strip()
    if forwarded_for := request.headers.get("X-Forwarded-For"):
        return forwarded_for.split(",", maxsplit=1)[0].strip()
    if request.client is not None and request.client.host:
        return request.client.host
    return "unknown"


auth_rate_limiter = InMemoryRateLimiter()
