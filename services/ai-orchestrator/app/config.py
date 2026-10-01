"""Configuration centralisée via Pydantic Settings (profils LOCAL et AZURE)."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Profil global
    provider_profile: Literal["local", "azure"] = Field(default="local", alias="PROVIDER_PROFILE")
    default_language: Literal["fr", "en", "ar"] = Field(default="fr", alias="DEFAULT_LANGUAGE")
    supported_languages: str = Field(default="fr,en,ar", alias="SUPPORTED_LANGUAGES")
    app_env: str = Field(default="development", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # Base de données & Cache
    database_url: str = Field(
        default="sqlite+aiosqlite:///./cortexvoice_local.db",
        alias="DATABASE_URL",
    )
    redis_url: str = Field(default="memory://", alias="REDIS_URL")
    seed_kb_dir: str = Field(default="../../data/seed_kb", alias="SEED_KB_DIR")

    # Audio, VAD & Barge-in
    audio_sample_rate: int = Field(default=16000, alias="AUDIO_SAMPLE_RATE")
    vad_threshold: float = Field(default=0.5, alias="VAD_THRESHOLD")
    vad_barge_in_threshold: float = Field(default=0.6, alias="VAD_BARGE_IN_THRESHOLD")
    vad_silence_duration_ms: int = Field(default=450, alias="VAD_SILENCE_DURATION_MS")
    barge_in_enabled: bool = Field(default=True, alias="BARGE_IN_ENABLED")
    barge_in_min_speech_ms: int = Field(default=250, alias="BARGE_IN_MIN_SPEECH_MS")
    filler_delay_ms: int = Field(default=650, alias="FILLER_DELAY_MS")

    # RAG & Cache sémantique
    embedding_dim: int = Field(default=384, alias="EMBEDDING_DIM")
    embedding_model_name: str = Field(
        default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        alias="EMBEDDING_MODEL_NAME",
    )
    semantic_cache_threshold: float = Field(default=0.94, alias="SEMANTIC_CACHE_THRESHOLD")
    semantic_cache_ttl_seconds: int = Field(default=3600, alias="SEMANTIC_CACHE_TTL_SECONDS")
    min_rag_confidence: float = Field(default=0.24, alias="MIN_RAG_CONFIDENCE")

    # Providers LOCAL / Zero-Cost
    groq_api_key: str = Field(default="", alias="GROQ_API_KEY")
    groq_llm_model: str = Field(default="llama-3.3-70b-versatile", alias="GROQ_LLM_MODEL")
    groq_whisper_model: str = Field(default="whisper-large-v3-turbo", alias="GROQ_WHISPER_MODEL")
    local_stt_engine: str = Field(default="faster-whisper", alias="LOCAL_STT_ENGINE")
    local_llm_fallback_url: str = Field(default="http://localhost:11434", alias="LOCAL_LLM_FALLBACK_URL")
    local_llm_model: str = Field(default="qwen2.5:7b", alias="LOCAL_LLM_MODEL")
    whisper_model_size: str = Field(default="base", alias="WHISPER_MODEL_SIZE")
    edge_tts_voice_fr: str = Field(default="fr-FR-VivienneMultilingualNeural", alias="EDGE_TTS_VOICE_FR")
    edge_tts_voice_en: str = Field(default="en-US-AvaMultilingualNeural", alias="EDGE_TTS_VOICE_EN")
    edge_tts_voice_ar: str = Field(default="ar-SA-ZariyahNeural", alias="EDGE_TTS_VOICE_AR")

    # Providers AZURE (Production)
    azure_speech_key: str = Field(default="", alias="AZURE_SPEECH_KEY")
    azure_speech_region: str = Field(default="francecentral", alias="AZURE_SPEECH_REGION")
    azure_openai_endpoint: str = Field(default="", alias="AZURE_OPENAI_ENDPOINT")
    azure_openai_api_key: str = Field(default="", alias="AZURE_OPENAI_API_KEY")
    azure_openai_api_version: str = Field(default="2024-10-21", alias="AZURE_OPENAI_API_VERSION")
    azure_openai_deployment_gpt4o: str = Field(default="gpt-4o", alias="AZURE_OPENAI_DEPLOYMENT_GPT4O")
    azure_openai_realtime_deployment: str = Field(
        default="gpt-4o-realtime-preview",
        alias="AZURE_OPENAI_REALTIME_DEPLOYMENT",
    )
    azure_search_endpoint: str = Field(default="", alias="AZURE_SEARCH_ENDPOINT")
    azure_search_api_key: str = Field(default="", alias="AZURE_SEARCH_API_KEY")
    azure_search_index_name: str = Field(default="cortexvoice-kb", alias="AZURE_SEARCH_INDEX_NAME")

    def voice_for_language(self, language: str) -> str:
        mapping = {
            "fr": self.edge_tts_voice_fr,
            "en": self.edge_tts_voice_en,
            "ar": self.edge_tts_voice_ar,
        }
        return mapping.get(language.lower(), self.edge_tts_voice_fr)

    @property
    def supported_languages_list(self) -> list[str]:
        return [lang.strip().lower() for lang in self.supported_languages.split(",") if lang.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
