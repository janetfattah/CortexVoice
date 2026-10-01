"""Client Redis asynchrone avec fallback mémoire TTL/PubSub pour tests isolés."""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from app.config import get_settings

try:
    import redis.asyncio as aioredis
except ImportError:  # pragma: no cover
    aioredis = None


class InMemoryRedisFallback:
    """Émulateur léger compatible Redis (TTL + PubSub) quand REDIS_URL=memory://."""

    def __init__(self) -> None:
        self._store: dict[str, tuple[str, float | None]] = {}
        self._subscribers: dict[str, list[asyncio.Queue[str]]] = {}

    def _evict_if_expired(self, key: str) -> None:
        item = self._store.get(key)
        if item and item[1] is not None and time.monotonic() > item[1]:
            self._store.pop(key, None)

    async def ping(self) -> bool:
        return True

    async def get(self, key: str) -> str | None:
        self._evict_if_expired(key)
        item = self._store.get(key)
        return item[0] if item else None

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        expires_at = time.monotonic() + ex if ex else None
        self._store[key] = (value, expires_at)
        return True

    async def delete(self, *keys: str) -> int:
        removed = 0
        for key in keys:
            if key in self._store:
                del self._store[key]
                removed += 1
        return removed

    async def keys(self, pattern: str = "*") -> list[str]:
        now = time.monotonic()
        prefix = pattern.rstrip("*")
        result: list[str] = []
        for k, (_, exp) in list(self._store.items()):
            if exp is not None and now > exp:
                del self._store[k]
                continue
            if pattern == "*" or k.startswith(prefix):
                result.append(k)
        return result

    async def publish(self, channel: str, message: str) -> int:
        queues = self._subscribers.get(channel, [])
        for q in queues:
            await q.put(message)
        return len(queues)

    def subscribe_queue(self, channel: str) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue()
        self._subscribers.setdefault(channel, []).append(q)
        return q

    async def aclose(self) -> None:
        self._store.clear()
        self._subscribers.clear()


class RedisManager:
    def __init__(self) -> None:
        self._client: Any = None
        self._is_memory: bool = True

    async def connect(self, redis_url: str | None = None) -> None:
        url = redis_url or get_settings().redis_url
        if url.startswith("memory://") or aioredis is None:
            self._client = InMemoryRedisFallback()
            self._is_memory = True
            return
        try:
            client = aioredis.from_url(url, decode_responses=True, socket_connect_timeout=2.0)
            await client.ping()
            self._client = client
            self._is_memory = False
        except Exception:
            # Fallback gracieux en dev local si le conteneur Redis n'est pas lancé
            self._client = InMemoryRedisFallback()
            self._is_memory = True

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = InMemoryRedisFallback()
            self._is_memory = True
        return self._client

    @property
    def mode(self) -> str:
        return "memory" if self._is_memory else "redis"

    async def health(self) -> bool:
        try:
            return bool(await self.client.ping())
        except Exception:
            return False

    async def publish_telemetry(self, event: dict[str, Any]) -> None:
        await self.client.publish("cortexvoice:telemetry", json.dumps(event, default=str))

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


redis_manager = RedisManager()
