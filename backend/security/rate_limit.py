"""Minimal bounded in-memory sliding-window rate limiter for sensitive endpoints."""

from __future__ import annotations

import threading
import time
from collections import deque


class SlidingWindowRateLimiter:
    """Thread-safe per-key sliding-window rate limiter (zero external dependencies)."""

    def __init__(self, max_requests: int, window_seconds: float, max_keys: int = 10_000) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def allow(self, key: str, *, now: float | None = None) -> tuple[bool, int]:
        """Return `(allowed, retry_after_seconds)` for the given client/action key."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            if key not in self._buckets and len(self._buckets) >= self.max_keys:
                self._prune_expired(cutoff)
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (ts - bucket[0])) + 1)
                return False, retry_after
            bucket.append(ts)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    def _prune_expired(self, cutoff: float) -> None:
        expired = [k for k, dq in self._buckets.items() if not dq or dq[-1] <= cutoff]
        for k in expired:
            del self._buckets[k]
        # If still full under flood, evict oldest inserted keys to cap RAM
        while len(self._buckets) >= self.max_keys:
            oldest_key = next(iter(self._buckets))
            del self._buckets[oldest_key]
