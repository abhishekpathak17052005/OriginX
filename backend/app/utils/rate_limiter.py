from collections import deque
from dataclasses import dataclass
from math import ceil
from threading import Lock
import time


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    retry_after_seconds: int


class InMemoryRateLimiter:
    """Bounded per-process sliding-window limiter; idle keys expire."""
    def __init__(self, max_buckets: int = 4096) -> None:
        if max_buckets < 1:
            raise ValueError("max_buckets must be positive")
        self._buckets: dict[str, deque[float]] = {}
        self._expiry: dict[str, float] = {}
        self._max_buckets = max_buckets
        self._next_cleanup = 0.0
        self._lock = Lock()

    def check(self, key: str, limit: int, window_seconds: int) -> RateLimitDecision:
        now = time.monotonic()
        window = max(1, window_seconds)
        cutoff = now - window
        with self._lock:
            # Also prune at capacity, so an idle client cannot permanently occupy a slot.
            if now >= self._next_cleanup or (key not in self._buckets and len(self._buckets) >= self._max_buckets):
                for expired in [k for k, expiry in self._expiry.items() if expiry <= now]:
                    self._buckets.pop(expired, None)
                    self._expiry.pop(expired, None)
                self._next_cleanup = now + 30
            if key not in self._buckets and len(self._buckets) >= self._max_buckets:
                # Do not evict active buckets, which would let clients reset limits.
                earliest = min(self._expiry.values())
                return RateLimitDecision(False, max(1, ceil(earliest - now)))
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max(1, limit):
                return RateLimitDecision(False, max(1, ceil(bucket[0] + window - now)))
            bucket.append(now)
            self._expiry[key] = now + window
            return RateLimitDecision(True, 0)


def client_identifier(remote_host: str | None, x_forwarded_for: str | None = None) -> str:
    # ASGI's peer address is authoritative. A correctly configured trusted ASGI
    # proxy layer can rewrite it; arbitrary request headers cannot.
    return remote_host or "unknown"


rate_limiter = InMemoryRateLimiter()
