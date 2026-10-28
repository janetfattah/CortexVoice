"""Ingestion documentaire multi-format (MD, TXT, PDF, DOCX) et chunking sémantique adapté à la voix."""
from __future__ import annotations

import asyncio
import io
import re
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Document, DocumentChunk
from app.providers.base import BaseEmbeddingProvider
from app.rag.semantic_cache import semantic_cache


def extract_text_from_bytes(filename: str, content: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext in {".md", ".txt", ".markdown"}:
        return content.decode("utf-8", errors="replace")
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        return "\n\n".join((page.extract_text() or "") for page in reader.pages)
    if ext == ".docx":
        import docx

        doc = docx.Document(io.BytesIO(content))
        return "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())
    raise ValueError(f"Format de document non supporté : {ext}")


def semantic_chunk_text(
    text: str,
    target_words: int = 160,
    overlap_words: int = 30,
) -> list[str]:
    """
    Découpe un texte en chunks courts (~250-350 tokens) respectant les paragraphes/titres
    pour maximiser la précision et la concision des réponses vocales.
    """
    normalized = re.sub(r"\r\n?", "\n", text).strip()
    if not normalized:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", normalized) if p.strip()]
    chunks: list[str] = []
    current_words: list[str] = []
    current_heading = ""

    for para in paragraphs:
        if para.startswith("#"):
            if current_words:
                chunks.append(" ".join(current_words))
                current_words = current_words[-overlap_words:] if overlap_words > 0 else []
            current_heading = para.lstrip("# ").strip()
            current_words.extend(f"{current_heading} :".split())
            continue

        para_words = para.split()
        if len(current_words) + len(para_words) <= target_words:
            current_words.extend(para_words)
        else:
            if current_words:
                chunks.append(" ".join(current_words))
                overlap = current_words[-overlap_words:] if overlap_words > 0 else []
                prefix = f"{current_heading} : ".split() if current_heading else []
                current_words = prefix + overlap + para_words
            else:
                current_words = para_words

            while len(current_words) > target_words + overlap_words:
                chunks.append(" ".join(current_words[:target_words]))
                current_words = current_words[target_words - overlap_words :]

    if current_words:
        chunks.append(" ".join(current_words))

    return [c.strip() for c in chunks if len(c.strip()) >= 20]


def infer_language_from_filename(filename: str, fallback: str = "fr") -> str:
    lower = filename.lower()
    if "_en." in lower or "-en." in lower:
        return "en"
    if "_ar." in lower or "-ar." in lower:
        return "ar"
    if "_fr." in lower or "-fr." in lower:
        return "fr"
    return fallback


async def ingest_document(
    session: AsyncSession,
    embedder: BaseEmbeddingProvider,
    filename: str,
    raw_bytes: bytes,
    title: str | None = None,
    language: str | None = None,
    category: str = "general",
    access_level: str = "public",
    tenant_id: str = "default",
) -> Document:
    text = await asyncio.to_thread(extract_text_from_bytes, filename, raw_bytes)
    chunks = semantic_chunk_text(text)
    if not chunks:
        raise ValueError("Le document ne contient aucun texte exploitable.")

    lang = language or infer_language_from_filename(filename)
    doc_title = title or Path(filename).stem.replace("_", " ").strip()
    vectors = await embedder.embed_texts(chunks)

    doc = Document(
        tenant_id=tenant_id,
        title=doc_title,
        filename=filename,
        language=lang,
        category=category,
        access_level=access_level,
        chunk_count=len(chunks),
    )
    session.add(doc)
    await session.flush()

    for idx, (chunk_text, vec) in enumerate(zip(chunks, vectors)):
        session.add(
            DocumentChunk(
                document_id=doc.id,
                tenant_id=tenant_id,
                chunk_index=idx,
                content=chunk_text,
                language=lang,
                access_level=access_level,
                embedding=vec,
                metadata_json={"title": doc_title, "filename": filename, "category": category},
            )
        )

    await session.commit()
    await session.refresh(doc)
    await semantic_cache.invalidate_tenant(tenant_id)
    return doc


async def seed_knowledge_base_if_empty(
    session: AsyncSession,
    embedder: BaseEmbeddingProvider,
    seed_dir: str | None = None,
) -> int:
    """Indexe automatiquement data/seed_kb/ au démarrage si la base documentaire est vide."""
    existing_count = await session.scalar(select(func.count(Document.id)))
    if existing_count and existing_count > 0:
        return 0

    candidates = []
    if seed_dir:
        candidates.append(Path(seed_dir))
    settings_dir = Path(get_settings().seed_kb_dir)
    candidates.append(settings_dir)
    candidates.append(Path(__file__).resolve().parents[4] / "data" / "seed_kb")

    resolved_dir: Path | None = None
    for cand in candidates:
        if cand.exists() and cand.is_dir():
            resolved_dir = cand
            break

    if resolved_dir is None:
        return 0

    ingested = 0
    for file_path in sorted(resolved_dir.glob("*")):
        if file_path.suffix.lower() not in {".md", ".txt", ".pdf", ".docx"}:
            continue
        raw = file_path.read_bytes()
        await ingest_document(
            session=session,
            embedder=embedder,
            filename=file_path.name,
            raw_bytes=raw,
            category="cortexvoice_desk",
            access_level="public",
        )
        ingested += 1
    return ingested
