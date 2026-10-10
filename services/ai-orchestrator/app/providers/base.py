"""Interfaces abstraites (ABC) pour tous les providers IA (STT, LLM, TTS, Embeddings)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TranscriptResult:
    text: str
    language: str
    confidence: float = 0.95
    duration_ms: float = 0.0
    provider: str = "unknown"


@dataclass
class LLMStreamEvent:
    kind: str  # "text_delta" | "tool_call" | "done"
    text: str = ""
    tool_name: str = ""
    tool_args: dict[str, Any] = field(default_factory=dict)
    tokens_in: int = 0
    tokens_out: int = 0


class BaseSTTProvider(ABC):
    name: str = "base-stt"

    @abstractmethod
    async def transcribe_utterance(
        self,
        pcm16k_bytes: bytes,
        language: str | None = None,
    ) -> TranscriptResult:
        """Transcrit un segment PCM 16-bit 16 kHz mono en texte."""


class BaseLLMProvider(ABC):
    name: str = "base-llm"

    @abstractmethod
    async def stream_chat(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 300,
    ) -> AsyncIterator[LLMStreamEvent]:
        """Streame des deltas de texte pour une conversation."""
        yield LLMStreamEvent(kind="done")  # pragma: no cover

    async def complete_text(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 300,
    ) -> str:
        chunks: list[str] = []
        async for ev in self.stream_chat(messages, temperature=temperature, max_tokens=max_tokens):
            if ev.kind == "text_delta":
                chunks.append(ev.text)
        return "".join(chunks).strip()


class BaseTTSProvider(ABC):
    name: str = "base-tts"

    @abstractmethod
    async def synthesize_stream(
        self,
        text: str,
        language: str = "fr",
        voice_id: str | None = None,
    ) -> AsyncIterator[bytes]:
        """Streame des chunks audio PCM 16-bit 16 kHz mono."""
        yield b""  # pragma: no cover


class BaseEmbeddingProvider(ABC):
    name: str = "base-embedding"
    dim: int = 384

    @abstractmethod
    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Retourne les vecteurs normalisés L2 pour chaque texte."""

    async def embed_query(self, text: str) -> list[float]:
        vecs = await self.embed_texts([text])
        return vecs[0]
