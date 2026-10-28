"""Reranker léger Top-10 → Top-3 à très faible latence (<5 ms) avec seuil de confiance RAG."""
from __future__ import annotations

import re

from app.rag.hybrid_retriever import RetrievedChunk

_WORD_RE = re.compile(r"\w+", re.UNICODE)
_STOPWORDS = {
    "le", "la", "les", "de", "du", "des", "un", "une", "et", "ou", "est", "sont",
    "pour", "dans", "sur", "avec", "vos", "votre", "quel", "quels", "quelle", "comment",
    "the", "is", "are", "for", "and", "your", "what", "how", "can", "to", "of", "in",
    "في", "من", "على", "ما", "هي", "هل", "عن", "إلى",
}


def _content_terms(text: str) -> set[str]:
    return {t for t in _WORD_RE.findall(text.lower()) if len(t) >= 2 and t not in _STOPWORDS}


class LightweightReranker:
    """
    Reclasse les candidats hybrides en combinant recouvrement exact des termes clés
    (crucial pour les codes SLA, P1, adresses et RDV) et score dense/RRF, en < 3 ms CPU.
    """

    def rerank(
        self,
        query: str,
        candidates: list[RetrievedChunk],
        top_n: int = 3,
        min_confidence: float = 0.15,
    ) -> list[RetrievedChunk]:
        if not candidates:
            return []

        q_terms = _content_terms(query)

        scored: list[RetrievedChunk] = []
        for cand in candidates:
            doc_terms = _content_terms(cand.content + " " + cand.title)
            overlap = (len(q_terms & doc_terms) / len(q_terms)) if q_terms else 0.0
            # Saturation BM25 absolue (évite qu'un mauvais match isolé soit gonflé à 1.0)
            norm_bm25 = (cand.bm25_score / (cand.bm25_score + 2.5)) if cand.bm25_score > 0 else 0.0
            norm_dense = max(0.0, cand.dense_score)

            score = 0.45 * overlap + 0.35 * norm_dense + 0.20 * norm_bm25
            cand.rerank_score = round(score, 4)
            if cand.rerank_score >= min_confidence and (overlap > 0.0 or norm_dense >= 0.28):
                scored.append(cand)

        scored.sort(key=lambda c: (c.rerank_score, c.rrf_score), reverse=True)
        return scored[:top_n]
