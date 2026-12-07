"""A small thread-safe TTL + LRU cache."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import TypeVar

V = TypeVar("V")


class TTLCache[V]:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._items: OrderedDict[str, tuple[V, float]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> V | None:
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                return None
            value, expires_at = entry
            if self._clock() > expires_at:
                del self._items[key]
                return None
            self._items.move_to_end(key)
            return value

    def put(self, key: str, value: V, ttl_seconds: int, max_size: int) -> None:
        with self._lock:
            self._items[key] = (value, self._clock() + ttl_seconds)
            self._items.move_to_end(key)
            while len(self._items) > max_size:
                self._items.popitem(last=False)

    def invalidate(self, key: str) -> None:
        with self._lock:
            self._items.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def __len__(self) -> int:
        return len(self._items)
