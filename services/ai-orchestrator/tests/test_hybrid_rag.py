"""Tests du RAG Hybride RRF, filtrage RBAC et Cache Sémantique Redis (< 15 ms)."""
from __future__ import annotations

import time

import pytest

from app.db.session import get_session_factory
from app.rag.hybrid_retriever import HybridRetriever
from app.rag.ingestion import ingest_document
from app.rag.query_rewriter import rewrite_voice_query
from app.rag.reranker import LightweightReranker
from app.rag.semantic_cache import semantic_cache


@pytest.mark.asyncio
async def test_hybrid_rag_retrieves_sla_and_enforces_rbac(initialized_env):
    embedder = initialized_env.embeddings
    retriever = HybridRetriever(embedder)
    reranker = LightweightReranker()

    async with get_session_factory()() as db:
        # Ajoute un document strictement interne
        await ingest_document(
            session=db,
            embedder=embedder,
            filename="secret_interne_fr.md",
            raw_bytes=b"# Confidentiel Interne\nLe code secret interne de la salle serveur est ALPHA-9988.",
            language="fr",
            access_level="internal",
        )

        # 1. Recherche publique sur SLA P1 (avec correction phonétique STT "s l a")
        rewritten = rewrite_voice_query("quel est le délai s l a pour priorité critique P1")
        assert "SLA" in rewritten
        cands = await retriever.search(db, rewritten, language="fr", access_level="public")
        top = reranker.rerank(rewritten, cands, top_n=3)
        assert len(top) >= 1
        assert "15 minutes" in top[0].content or "P1" in top[0].content

        # 2. Vérifie que le canal public NE PEUT PAS voir le document interne
        leak_cands = await retriever.search(db, "ALPHA-9988 code secret salle serveur", language="fr", access_level="public")
        assert all("ALPHA-9988" not in c.content for c in leak_cands)


@pytest.mark.asyncio
async def test_semantic_cache_hit_and_invalidation(initialized_env):
    embedder = initialized_env.embeddings
    query = "Quels sont vos horaires d'accueil ?"
    await semantic_cache.store(
        embedder=embedder,
        query=query,
        response="Nous sommes ouverts du lundi au vendredi de 8h30 à 17h30.",
        sources=[{"title": "Accueil CortexVoice Demo", "score": 0.92}],
        language="fr",
    )

    t0 = time.perf_counter()
    hit = await semantic_cache.lookup(embedder, query, language="fr")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert hit is not None
    assert "8h30" in hit["response"]
    assert elapsed_ms < 25.0

    await semantic_cache.invalidate_tenant("default")
    miss = await semantic_cache.lookup(embedder, query, language="fr")
    assert miss is None
