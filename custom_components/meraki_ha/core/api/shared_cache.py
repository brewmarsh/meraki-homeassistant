"""Shared lock-backed API cache with monotonic TTL eviction."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

_LOGGER = logging.getLogger(__name__)


class MerakiApiCache:
    """Lock-backed API cache preventing thundering herd and unbounded growth."""

    def __init__(self, ttl: int = 45, max_entries: int = 1024) -> None:
        """Initialize the cache."""
        self._cache: dict[str, tuple[float, float, Any]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._ttl = ttl
        self._max_entries = max_entries

    def _evict_expired(self, now: float) -> None:
        """Remove expired entries and idle locks to bound memory usage."""
        expired = [
            k for k, (expires_at, _, _) in self._cache.items() if now >= expires_at
        ]
        for key in expired:
            self._cache.pop(key, None)
            lock = self._locks.get(key)
            if lock is not None and not lock.locked():
                self._locks.pop(key, None)

        if len(self._cache) >= self._max_entries:
            oldest_keys = sorted(self._cache, key=lambda k: self._cache[k][1])[
                : max(1, len(self._cache) - self._max_entries + 1)
            ]
            for key in oldest_keys:
                self._cache.pop(key, None)
                lock = self._locks.get(key)
                if lock is not None and not lock.locked():
                    self._locks.pop(key, None)

    async def async_get_or_fetch(
        self, key: str, fetch_coro: Any, ttl: int | None = None
    ) -> Any:
        """Fetch data safely with double-checked locking and monotonic TTL."""
        target_ttl = ttl if ttl is not None else self._ttl
        now = time.monotonic()

        cached = self._cache.get(key)
        if cached is not None and now < cached[0]:
            return cached[2]

        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            now = time.monotonic()
            cached = self._cache.get(key)
            if cached is not None and now < cached[0]:
                _LOGGER.debug(
                    "Serving %s from shared cache (prevented thundering herd)", key
                )
                return cached[2]

            _LOGGER.debug("Fetching fresh data for %s", key)
            data = await (fetch_coro() if callable(fetch_coro) else fetch_coro)

            now = time.monotonic()
            self._evict_expired(now)
            self._cache[key] = (now + target_ttl, now, data)
            return data

    def clear(self) -> None:
        """Clear all cached entries and locks."""
        self._cache.clear()
        self._locks.clear()
