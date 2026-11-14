"""Routes REST de gestion de la base de connaissances RAG (/api/v1/kb/*)."""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document
from app.db.session import get_db_session
from app.providers.factory import get_providers
from app.rag.hybrid_retriever import HybridRetriever
from app.rag.ingestion import ingest_document, seed_knowledge_base_if_empty
from app.rag.query_rewriter import rewrite_voice_query
from app.rag.reranker import LightweightReranker
from app.rag.semantic_cache import semantic_cache

router = APIRouter(prefix="/api/v1/kb", tags=["knowledge-base"])


class KBQueryRequest(BaseModel):
    query: str
    language: str | None = None
    access_level: str = "public"
    mode: str = "hybrid"
    top_n: int = 3


@router.get("/documents")
async def list_documents(session: AsyncSession = Depends(get_db_session)) -> list[dict]:
    rows = (await session.execute(select(Document).order_by(Document.created_at.desc()))).scalars().all()
    return [
        {
            "id": d.id,
            "title": d.title,
            "filename": d.filename,
            "language": d.language,
            "category": d.category,
            "access_level": d.access_level,
            "chunk_count": d.chunk_count,
            "created_at": d.created_at.isoformat(),
        }
        for d in rows
    ]


@router.post("/documents")
async def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    language: str | None = Form(default=None),
    category: str = Form(default="general"),
    access_level: str = Form(default="public"),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Fichier vide.")
    providers = get_providers()
    try:
        doc = await ingest_document(
            session=session,
            embedder=providers.embeddings,
            filename=file.filename or "document.txt",
            raw_bytes=raw,
            title=title,
            language=language,
            category=category,
            access_level=access_level,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "id": doc.id,
        "title": doc.title,
        "filename": doc.filename,
        "language": doc.language,
        "chunk_count": doc.chunk_count,
    }


@router.delete("/documents/{doc_id}")
async def delete_document(doc_id: str, session: AsyncSession = Depends(get_db_session)) -> dict:
    doc = await session.get(Document, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document introuvable.")
    await session.delete(doc)
    await session.commit()
    await semantic_cache.invalidate_tenant(doc.tenant_id)
    return {"deleted": doc_id}


@router.post("/seed")
async def trigger_seed(session: AsyncSession = Depends(get_db_session)) -> dict:
    providers = get_providers()
    count = await seed_knowledge_base_if_empty(session, providers.embeddings)
    return {"seeded_documents": count}


@router.post("/query-test")
async def query_test(req: KBQueryRequest, session: AsyncSession = Depends(get_db_session)) -> dict:
    t0 = time.perf_counter()
    providers = get_providers()
    rewritten = rewrite_voice_query(req.query)
    retriever = HybridRetriever(providers.embeddings)
    candidates = await retriever.search(
        session=session,
        query=rewritten,
        language=req.language,
        access_level=req.access_level,
        top_k=10,
        mode=req.mode,
    )
    reranker = LightweightReranker()
    top = reranker.rerank(rewritten, candidates, top_n=req.top_n, min_confidence=0.05)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "original_query": req.query,
        "rewritten_query": rewritten,
        "mode": req.mode,
        "elapsed_ms": elapsed_ms,
        "results": [
            {
                "chunk_id": c.chunk_id,
                "title": c.title,
                "language": c.language,
                "dense_score": c.dense_score,
                "bm25_score": c.bm25_score,
                "rrf_score": c.rrf_score,
                "rerank_score": c.rerank_score,
                "content": c.content,
            }
            for c in top
        ],
    }
