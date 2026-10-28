"""Cache sémantique Redis pour réponses FAQ vocales (< 15 ms, 0 coût LLM)."""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from app.config import get_settings
from app.db.redis_client import redis_manager
from app.providers.base import BaseEmbeddingProvider


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


class SemanticCache:
    """Stocke les paires (embedding, réponse orale validée, sources) dans Redis avec TTL."""

    def _prefix(self, tenant_id: str, language: str) -> str:
        return f"cv:semcache:{tenant_id}:{language}:"

    async def lookup(
        self,
        embedder: BaseEmbeddingProvider,
        query: str,
        language: str = "fr",
        tenant_id: str = "default",
    ) -> dict[str, Any] | None:
        settings = get_settings()
        query_vec = await embedder.embed_query(query)
        prefix = self._prefix(tenant_id, language)
        keys = await redis_manager.client.keys(f"{prefix}*")
        if not keys:
            return None

        best_entry: dict[str, Any] | None = None
        best_sim = -1.0
        for key in keys:
            raw = await redis_manager.client.get(key)
            if not raw:
                continue
            entry = json.loads(raw)
            sim = _cosine(query_vec, entry.get("embedding", []))
            if sim > best_sim:
                best_sim = sim
                best_entry = entry

        if best_entry is not None and best_sim >= settings.semantic_cache_threshold:
            return {
                "response": best_entry["response"],
                "sources": best_entry.get("sources", []),
                "similarity": round(best_sim, 4),
            }
        return None

    async def store(
        self,
        embedder: BaseEmbeddingProvider,
        query: str,
        response: str,
        sources: list[dict[str, Any]],
        language: str = "fr",
        tenant_id: str = "default",
    ) -> None:
        settings = get_settings()
        vec = await embedder.embed_query(query)
        digest = hashlib.sha256(f"{tenant_id}:{language}:{query.strip().lower()}".encode()).hexdigest()[:16]
        key = f"{self._prefix(tenant_id, language)}{digest}"
        payload = json.dumps(
            {
                "query": query,
                "embedding": vec,
                "response": response,
                "sources": sources,
            },
            ensure_ascii=False,
        )
        await redis_manager.client.set(key, payload, ex=settings.semantic_cache_ttl_seconds)

    async def invalidate_tenant(self, tenant_id: str = "default") -> int:
        keys = await redis_manager.client.keys(f"cv:semcache:{tenant_id}:*")
        if not keys:
            return 0
        return int(await redis_manager.client.delete(*keys))


semantic_cache = SemanticCache()
