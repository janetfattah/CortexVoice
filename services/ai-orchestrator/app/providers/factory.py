"""Factory dynamique instanciant les providers IA selon PROVIDER_PROFILE (local | azure)."""
from __future__ import annotations

from dataclasses import dataclass

from app.config import Settings, get_settings
from app.providers.base import (
    BaseEmbeddingProvider,
    BaseLLMProvider,
    BaseSTTProvider,
    BaseTTSProvider,
)
from app.providers.embeddings import AzureOpenAIEmbeddingProvider, LocalEmbeddingProvider
from app.providers.llm_azure_openai import AzureOpenAILLMProvider
from app.providers.llm_groq_ollama import GroqOllamaLLMProvider
from app.providers.stt_azure_speech import AzureSpeechSTTProvider
from app.providers.stt_faster_whisper import FasterWhisperSTTProvider
from app.providers.tts_azure_speech import AzureSpeechTTSProvider
from app.providers.tts_edge_piper import EdgePiperTTSProvider


@dataclass
class ProviderBundle:
    profile: str
    stt: BaseSTTProvider
    llm: BaseLLMProvider
    tts: BaseTTSProvider
    embeddings: BaseEmbeddingProvider


_cached_bundle: ProviderBundle | None = None


def build_providers(settings: Settings | None = None) -> ProviderBundle:
    cfg = settings or get_settings()
    if cfg.provider_profile == "azure":
        return ProviderBundle(
            profile="azure",
            stt=AzureSpeechSTTProvider(cfg),
            llm=AzureOpenAILLMProvider(cfg),
            tts=AzureSpeechTTSProvider(cfg),
            embeddings=AzureOpenAIEmbeddingProvider(cfg),
        )
    return ProviderBundle(
        profile="local",
        stt=FasterWhisperSTTProvider(cfg),
        llm=GroqOllamaLLMProvider(cfg),
        tts=EdgePiperTTSProvider(cfg),
        embeddings=LocalEmbeddingProvider(cfg),
    )


def get_providers() -> ProviderBundle:
    global _cached_bundle
    if _cached_bundle is None:
        _cached_bundle = build_providers()
    return _cached_bundle


def reset_providers() -> None:
    global _cached_bundle
    _cached_bundle = None
