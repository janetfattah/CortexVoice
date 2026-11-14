"""Chronométrage haute précision (perf_counter_ns) de chaque brique d'un tour vocal."""
from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class TurnMetrics:
    turn_id: str
    vad_endpoint_ms: float = 0.0
    stt_ms: float = 0.0
    rag_ms: float = 0.0
    llm_ttft_ms: float = 0.0
    tts_first_chunk_ms: float = 0.0
    ttfa_ms: float = 0.0
    cache_hit: bool = False
    tokens_in: int = 0
    tokens_out: int = 0
    estimated_cost_usd: float = 0.0

    def to_event(self) -> dict:
        return {
            "type": "metrics.turn",
            "turn_id": self.turn_id,
            "vad_endpoint_ms": round(self.vad_endpoint_ms, 2),
            "stt_ms": round(self.stt_ms, 2),
            "rag_ms": round(self.rag_ms, 2),
            "llm_ttft_ms": round(self.llm_ttft_ms, 2),
            "tts_first_chunk_ms": round(self.tts_first_chunk_ms, 2),
            "ttfa_ms": round(self.ttfa_ms, 2),
            "cache_hit": self.cache_hit,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "estimated_cost_usd": round(self.estimated_cost_usd, 6),
        }


class LatencyTracker:
    """Mesure les deltas en millisecondes entre STT, RAG, LLM TTFT et 1er octet PCM TTS."""

    def __init__(self, turn_id: str, vad_endpoint_ms: float = 450.0, profile: str = "local") -> None:
        self.turn_id = turn_id
        self.profile = profile
        self._t_start = time.perf_counter_ns()
        self._t_stt_done: int | None = None
        self._t_llm_start: int | None = None
        self._t_first_token: int | None = None
        self._t_tts_start: int | None = None
        self._t_first_audio: int | None = None
        self.metrics = TurnMetrics(turn_id=turn_id, vad_endpoint_ms=vad_endpoint_ms)

    def mark_stt_done(self, stt_ms: float | None = None) -> None:
        self._t_stt_done = time.perf_counter_ns()
        self.metrics.stt_ms = (
            stt_ms if stt_ms is not None else (self._t_stt_done - self._t_start) / 1_000_000.0
        )

    def mark_rag_done(self, rag_ms: float, cache_hit: bool = False) -> None:
        self.metrics.rag_ms = rag_ms
        self.metrics.cache_hit = cache_hit
        self._t_llm_start = time.perf_counter_ns()

    def mark_first_token(self) -> None:
        if self._t_first_token is None:
            self._t_first_token = time.perf_counter_ns()
            ref = self._t_llm_start or self._t_stt_done or self._t_start
            self.metrics.llm_ttft_ms = (self._t_first_token - ref) / 1_000_000.0

    def mark_tts_start(self) -> None:
        if self._t_tts_start is None:
            self._t_tts_start = time.perf_counter_ns()

    def mark_first_audio_chunk(self) -> None:
        if self._t_first_audio is None:
            self._t_first_audio = time.perf_counter_ns()
            ref_tts = self._t_tts_start or self._t_first_token or self._t_start
            self.metrics.tts_first_chunk_ms = (self._t_first_audio - ref_tts) / 1_000_000.0
            self.metrics.ttfa_ms = (self._t_first_audio - self._t_start) / 1_000_000.0

    def finalize_cost(self, tokens_in: int, tokens_out: int) -> TurnMetrics:
        self.metrics.tokens_in = tokens_in
        self.metrics.tokens_out = tokens_out
        if self.metrics.cache_hit:
            self.metrics.estimated_cost_usd = 0.0
        elif self.profile == "azure":
            # Estimation Azure OpenAI GPT-4o + Speech (~$2.5/1M in, $10/1M out + TTS)
            self.metrics.estimated_cost_usd = (tokens_in * 0.0000025) + (tokens_out * 0.00001) + 0.0002
        else:
            # Estimation Groq / local quasi-nulle
            self.metrics.estimated_cost_usd = (tokens_in * 0.00000059) + (tokens_out * 0.00000079)
        if self.metrics.ttfa_ms <= 0.0:
            self.metrics.ttfa_ms = (time.perf_counter_ns() - self._t_start) / 1_000_000.0
        return self.metrics
