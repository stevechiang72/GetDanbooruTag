"""A small in-memory cache shared by the Danbooru and AI wrappers."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any


class TtlCache:
    """A small thread-safe LRU map whose entries expire; routes run in a thread pool."""

    def __init__(self, ttl: float, max_entries: int = 2048, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl = ttl
        self._max_entries = max_entries
        self._clock = clock
        self._items: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: Hashable) -> tuple[bool, Any]:
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                return False, None
            if entry[0] <= self._clock():
                del self._items[key]
                return False, None
            self._items.move_to_end(key)
            return True, entry[1]

    def delete(self, key: Hashable) -> None:
        with self._lock:
            self._items.pop(key, None)

    def set(self, key: Hashable, value: Any, ttl: float | None = None) -> None:
        with self._lock:
            self._items[key] = (self._clock() + (self._ttl if ttl is None else ttl), value)
            self._items.move_to_end(key)
            while len(self._items) > self._max_entries:
                self._items.popitem(last=False)
