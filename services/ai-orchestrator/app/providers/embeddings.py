"""Providers d'embeddings multilingues (LOCAL SentenceTransformers / fallback hashé + AZURE OpenAI)."""
from __future__ import annotations

import asyncio
import hashlib
import math
import re
from typing import Any

import httpx

from app.config import Settings
from app.providers.base import BaseEmbeddingProvider

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


def _deterministic_multilingual_embed(text: str, dim: int = 384) -> list[float]:
    """
    Embedding dense L2-normalisé multilingue (mots + n-grammes de caractères) ultra-rapide (<1 ms).
    Permet des tests RAG, cache sémantique et fonctionnement offline sans GPU ni téléchargement lourd.
    """
    vec = [0.0] * dim
    norm_text = text.lower().strip()
    tokens = _TOKEN_RE.findall(norm_text)
    features: list[tuple[str, float]] = []
    for tok in tokens:
        features.append((f"w:{tok}", 2.0))
        padded = f"<{tok}>"
        for i in range(max(0, len(padded) - 2)):
            features.append((f"c:{padded[i:i+3]}", 0.6))
    for i in range(len(tokens) - 1):
        features.append((f"b:{tokens[i]}_{tokens[i+1]}", 1.5))

    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class LocalEmbeddingProvider(BaseEmbeddingProvider):
    name = "local-multilingual-embedding"

    def __init__(self, settings: Settings, use_sentence_transformer: bool = False) -> None:
        self.dim = settings.embedding_dim
        self._model_name = settings.embedding_model_name
        self._model: Any = None
        if use_sentence_transformer:
            try:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(self._model_name)
            except Exception:
                self._model = None

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self._model is not None:
            def _encode() -> list[list[float]]:
                arr = self._model.encode(texts, normalize_embeddings=True)
                return [row.tolist() for row in arr]

            return await asyncio.to_thread(_encode)
        return [_deterministic_multilingual_embed(t, self.dim) for t in texts]


class AzureOpenAIEmbeddingProvider(BaseEmbeddingProvider):
    name = "azure-openai-embedding"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.dim = settings.embedding_dim

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if not self.settings.azure_openai_endpoint or not self.settings.azure_openai_api_key:
            return [_deterministic_multilingual_embed(t, self.dim) for t in texts]

        url = (
            f"{self.settings.azure_openai_endpoint.rstrip('/')}/openai/deployments/"
            f"text-embedding-3-small/embeddings?api-version={self.settings.azure_openai_api_version}"
        )
        headers = {"api-key": self.settings.azure_openai_api_key}
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=headers, json={"input": texts, "dimensions": self.dim})
            resp.raise_for_status()
            data = resp.json()["data"]
            return [item["embedding"] for item in sorted(data, key=lambda x: x["index"])]
