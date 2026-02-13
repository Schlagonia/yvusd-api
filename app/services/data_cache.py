from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable, Optional


class DataCache:
    def __init__(self, ttl_seconds: int) -> None:
        self._ttl = ttl_seconds
        self._lock = asyncio.Lock()
        self._last_fetch: float = 0.0
        self._value: Optional[Any] = None

    async def get_or_refresh(self, loader: Callable[[], Awaitable[Any]]) -> Any:
        now = time.time()
        if self._value is not None and (now - self._last_fetch) < self._ttl:
            return self._value

        async with self._lock:
            now = time.time()
            if self._value is not None and (now - self._last_fetch) < self._ttl:
                return self._value
            self._value = await loader()
            self._last_fetch = time.time()
            return self._value
