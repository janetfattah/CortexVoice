"""Moteur de recherche Hybride (Dense Cosinus + BM25 Lexical fusionnés par RRF k=60) + adaptateur Azure AI Search."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

import httpx
from rank_bm25 import BM25Okapi
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import DocumentChunk
from app.providers.base import BaseEmbeddingProvider

_WORD_RE = re.compile(r"\w+", re.UNICODE)


@dataclass
class RetrievedChunk:
    chunk_id: str
    document_id: str
    title: str
    content: str
    language: str
    dense_score: float
    bm25_score: float
    rrf_score: float
    rerank_score: float = 0.0


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def _tokenize(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


class HybridRetriever:
    """
    Combine recherche vectorielle (pgvector/cosinus) et BM25 lexical via Reciprocal Rank Fusion (k=60).
    Applique un filtrage RBAC strict sur `access_level` et bascule sur Azure AI Search en mode AZURE.
    """

    def __init__(self, embedder: BaseEmbeddingProvider, rrf_k: int = 60) -> None:
        self.embedder = embedder
        self.rrf_k = rrf_k

    async def _search_azure_ai_search(
        self,
        query: str,
        query_vec: list[float],
        top_k: int,
        access_level: str,
    ) -> list[RetrievedChunk]:
        settings = get_settings()
        url = (
            f"{settings.azure_search_endpoint.rstrip('/')}/indexes/"
            f"{settings.azure_search_index_name}/docs/search?api-version=2024-07-01"
        )
        headers = {
            "api-key": settings.azure_search_api_key,
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "search": query,
            "top": top_k,
            "filter": f"access_level eq '{access_level}'" if access_level == "public" else None,
            "vectorQueries": [
                {
                    "kind": "vector",
                    "vector": query_vec,
                    "fields": "embedding",
                    "k": top_k,
                }
            ],
        }
        if payload["filter"] is None:
            del payload["filter"]

        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            items = resp.json().get("value", [])

        results: list[RetrievedChunk] = []
        for idx, item in enumerate(items):
            score = float(item.get("@search.rerankerScore") or item.get("@search.score") or 0.0)
            results.append(
                RetrievedChunk(
                    chunk_id=str(item.get("id", idx)),
                    document_id=str(item.get("document_id", "")),
                    title=str(item.get("title", "Azure Knowledge Base")),
                    content=str(item.get("content", "")),
                    language=str(item.get("language", "fr")),
                    dense_score=score,
                    bm25_score=score,
                    rrf_score=score,
                    rerank_score=score,
                )
            )
        return results

    async def search(
        self,
        session: AsyncSession,
        query: str,
        language: str | None = None,
        tenant_id: str = "default",
        access_level: str = "public",
        top_k: int = 10,
        mode: str = "hybrid",  # "hybrid" | "dense" | "bm25" (utile pour l'étude ablative)
    ) -> list[RetrievedChunk]:
        settings = get_settings()
        query_vec = await self.embedder.embed_query(query)

        if (
            settings.provider_profile == "azure"
            and settings.azure_search_endpoint
            and settings.azure_search_api_key
        ):
            return await self._search_azure_ai_search(query, query_vec, top_k, access_level)

        stmt = select(DocumentChunk).where(DocumentChunk.tenant_id == tenant_id)
        if access_level == "public":
            stmt = stmt.where(DocumentChunk.access_level == "public")
        if language:
            # Filtre prioritaire sur la langue si des chunks existent dans cette langue
            lang_rows = (await session.execute(stmt.where(DocumentChunk.language == language))).scalars().all()
            rows = lang_rows if lang_rows else (await session.execute(stmt)).scalars().all()
        else:
            rows = (await session.execute(stmt)).scalars().all()

        if not rows:
            return []

        # 1. Scores Denses (Cosinus)
        dense_scores = {
            row.id: _cosine_similarity(query_vec, row.embedding or [])
            for row in rows
        }
        dense_ranked = sorted(rows, key=lambda r: dense_scores[r.id], reverse=True)
        dense_rank_map = {r.id: rank + 1 for rank, r in enumerate(dense_ranked)}

        # 2. Scores Lexicaux (BM25)
        corpus_tokens = [_tokenize(r.content) for r in rows]
        bm25 = BM25Okapi(corpus_tokens)
        q_tokens = _tokenize(query)
        raw_bm25 = bm25.get_scores(q_tokens) if q_tokens else [0.0] * len(rows)
        bm25_scores = {row.id: float(score) for row, score in zip(rows, raw_bm25)}
        bm25_ranked = sorted(rows, key=lambda r: bm25_scores[r.id], reverse=True)
        bm25_rank_map = {r.id: rank + 1 for rank, r in enumerate(bm25_ranked)}

        # 3. Fusion RRF (k=60) ou mode ablatif
        combined: list[RetrievedChunk] = []
        for row in rows:
            d_score = dense_scores[row.id]
            b_score = bm25_scores[row.id]
            if mode == "dense":
                final_score = d_score
            elif mode == "bm25":
                final_score = b_score
            else:
                final_score = (1.0 / (self.rrf_k + dense_rank_map[row.id])) + (
                    1.0 / (self.rrf_k + bm25_rank_map[row.id])
                )

            meta = row.metadata_json or {}
            combined.append(
                RetrievedChunk(
                    chunk_id=row.id,
                    document_id=row.document_id,
                    title=str(meta.get("title", "Document")),
                    content=row.content,
                    language=row.language,
                    dense_score=round(d_score, 4),
                    bm25_score=round(b_score, 4),
                    rrf_score=round(final_score, 6),
                )
            )

        combined.sort(key=lambda c: c.rrf_score, reverse=True)
        return combined[:top_k]
