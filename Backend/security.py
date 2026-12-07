"""In-process sliding-window rate limiter (single-instance deployments)."""

from __future__ import annotations

import threading
import time
from collections import deque


class SlidingWindowRateLimiter:
    """Thread-safe limiter. Use a shared store such as Redis when running several instances."""

    _SWEEP_EVERY = 1000

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._events: dict[str, deque[float]] = {}
        self._windows: dict[str, int] = {}
        self._lock = threading.Lock()
        self._calls = 0

    def check(self, key: str, limit: int, window_seconds: int) -> int:
        """Returns 0 when the request is allowed, otherwise the Retry-After seconds."""
        now = self.clock()
        with self._lock:
            self._calls += 1
            if self._calls % self._SWEEP_EVERY == 0:
                self._sweep(now)
            events = self._events.setdefault(key, deque())
            self._windows[key] = window_seconds
            cutoff = now - window_seconds
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                return max(1, int(window_seconds - (now - events[0]) + 0.999))
            events.append(now)
            return 0

    def _sweep(self, now: float) -> None:
        """Drops keys whose window has fully elapsed so memory stays bounded."""
        for key in [k for k, e in self._events.items() if not e or e[-1] <= now - self._windows[k]]:
            del self._events[key]
            del self._windows[key]
