"""Gestionnaire de session vocale full-duplex avec VAD, Barge-in instantané et streaming TTS."""
from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from app.agent.graph import VoiceAgentOrchestrator
from app.agent.prompts import FILLER_PHRASES
from app.api.routes_health import BARGE_IN_TOTAL, VOICE_TTFA_MS, VOICE_TURNS_TOTAL
from app.audio.pcm_utils import FRAME_BYTES_32MS
from app.audio.sentence_chunker import SentenceChunker
from app.audio.vad import VoiceActivityTracker
from app.config import get_settings
from app.db.models import CallSession, CallTurn
from app.db.redis_client import redis_manager
from app.db.session import get_session_factory
from app.guardrails.pii_scrubber import scrub_pii
from app.pipeline.latency_tracker import LatencyTracker
from app.providers.factory import ProviderBundle, get_providers

SendJsonFn = Callable[[dict[str, Any]], Awaitable[None]]
SendBytesFn = Callable[[bytes], Awaitable[None]]


class VoiceSessionManager:
    """
    Gère le cycle de vie complet d'un appel temps réel :
    - Reçoit des trames binaires PCM 16 kHz en continu (même pendant la parole de l'assistant)
    - Déclenche la pipeline STT → Agent/RAG → SentenceChunker → TTS en tâche annulable
    - Déclenche le Barge-in (< 80 ms) en annulant la tâche et en purgeant le buffer audio client
    - Persiste les métriques et tours anonymisés (PII) en PostgreSQL + publie sur Redis
    """

    def __init__(
        self,
        send_json: SendJsonFn,
        send_bytes: SendBytesFn,
        channel: str = "web",
        language: str | None = None,
        providers: ProviderBundle | None = None,
    ) -> None:
        self.settings = get_settings()
        self.providers = providers or get_providers()
        self.orchestrator = VoiceAgentOrchestrator(self.providers)
        self.send_json = send_json
        self.send_bytes = send_bytes

        self.session_id = str(uuid.uuid4())
        self.channel = channel
        self.language = (language or self.settings.default_language).lower()
        self.voice_id: str | None = None
        self.barge_in_enabled = self.settings.barge_in_enabled
        self.access_level = "public" if channel in {"web", "twilio", "acs", "simulator"} else "internal"

        self.state = "IDLE"
        self.turn_counter = 0
        self.history: list[dict[str, str]] = []
        self._pcm_remainder = bytearray()
        self._vad = VoiceActivityTracker(
            vad_threshold=self.settings.vad_threshold,
            barge_in_threshold=self.settings.vad_barge_in_threshold,
            silence_duration_ms=self.settings.vad_silence_duration_ms,
            barge_in_min_speech_ms=self.settings.barge_in_min_speech_ms,
        )

        self._active_turn_task: asyncio.Task[None] | None = None
        self._active_turn_id: str | None = None
        self._spoken_segments: list[str] = []
        self._current_user_text: str = ""
        self._ttfa_samples: list[float] = []
        self._total_cost: float = 0.0

    async def start(self) -> None:
        async with get_session_factory()() as db:
            db.add(
                CallSession(
                    id=self.session_id,
                    channel=self.channel,
                    language=self.language,
                    status="active",
                )
            )
            await db.commit()

        await self.send_json(
            {
                "type": "session.ready",
                "session_id": self.session_id,
                "sample_rate": self.settings.audio_sample_rate,
                "provider_profile": self.providers.profile,
                "language": self.language,
            }
        )

    async def close(self) -> None:
        await self.interrupt(reason="session_closed", emit_clear=False)
        avg_ttfa = (sum(self._ttfa_samples) / len(self._ttfa_samples)) if self._ttfa_samples else None
        async with get_session_factory()() as db:
            call = await db.get(CallSession, self.session_id)
            if call is not None:
                if call.status == "active":
                    call.status = "completed"
                call.avg_ttfa_ms = round(avg_ttfa, 2) if avg_ttfa is not None else None
                call.total_cost_usd = round(self._total_cost, 6)
                call.ended_at = datetime.now(timezone.utc)
                await db.commit()

    def update_config(self, msg: dict[str, Any]) -> None:
        if msg.get("language") in {"fr", "en", "ar"}:
            self.language = msg["language"]
        if "voice_id" in msg:
            self.voice_id = msg["voice_id"]
        if isinstance(msg.get("barge_in"), bool):
            self.barge_in_enabled = msg["barge_in"]

    async def handle_audio_chunk(self, pcm_bytes: bytes) -> None:
        """Traite les trames binaires PCM 16 kHz entrantes par paquets de 32 ms (1024 octets)."""
        if not pcm_bytes:
            return
        self._pcm_remainder.extend(pcm_bytes)

        while len(self._pcm_remainder) >= FRAME_BYTES_32MS:
            frame = bytes(self._pcm_remainder[:FRAME_BYTES_32MS])
            del self._pcm_remainder[:FRAME_BYTES_32MS]

            assistant_speaking = self.state == "ASSISTANT_SPEAKING"
            decision = self._vad.process_frame(
                frame,
                assistant_speaking=assistant_speaking and self.barge_in_enabled,
            )

            await self.send_json(
                {
                    "type": "vad.state",
                    "speaking": decision.is_speech,
                    "prob": decision.speech_prob,
                }
            )

            if decision.barge_in_triggered:
                await self.interrupt(reason="barge_in", emit_clear=True)
                self.state = "USER_SPEAKING"
                continue

            if decision.is_speech and self.state == "IDLE":
                self.state = "USER_SPEAKING"

            if decision.utterance_ended and decision.completed_audio:
                self._launch_turn(audio_bytes=decision.completed_audio)

    async def commit_pending_audio(self) -> None:
        """Déclenche immédiatement la transcription de l'audio accumulé."""
        pending = self._vad.flush_pending()
        if pending:
            self._launch_turn(audio_bytes=pending)

    async def handle_text_input(self, text: str) -> None:
        """Permet d'injecter un tour texte direct (tests, débug ou chat hybride)."""
        cleaned = text.strip()
        if not cleaned:
            return
        if self._active_turn_task and not self._active_turn_task.done():
            await self.interrupt(reason="new_input", emit_clear=True)
        self._launch_turn(direct_text=cleaned)

    async def interrupt(self, reason: str = "barge_in", emit_clear: bool = True) -> float:
        """Annule immédiatement la génération LLM + TTS en cours et tronque l'historique."""
        t0 = time.perf_counter()
        turn_id = self._active_turn_id or "none"

        if self._active_turn_task and not self._active_turn_task.done():
            self._active_turn_task.cancel()
            try:
                await self._active_turn_task
            except asyncio.CancelledError:
                pass

            if reason == "barge_in":
                BARGE_IN_TOTAL.inc()

            # Conserve uniquement les phrases réellement entendues par l'appelant
            spoken = " ".join(self._spoken_segments).strip()
            if self._current_user_text:
                self.history.append({"role": "user", "content": self._current_user_text})
                self.history.append(
                    {
                        "role": "assistant",
                        "content": f"{spoken} (interrompu)" if spoken else "(interrompu)",
                    }
                )
                self.history = self.history[-12:]
                await self._persist_interrupted_turn(turn_id, self._current_user_text, spoken)

        self._active_turn_task = None
        self._spoken_segments = []
        self._current_user_text = ""
        self.state = "IDLE"

        if emit_clear:
            await self.send_json(
                {
                    "type": "control.clear_audio",
                    "turn_id": turn_id,
                    "reason": reason,
                }
            )
            await self.send_json({"type": "agent.state", "turn_id": turn_id, "stage": "interrupted"})

        return (time.perf_counter() - t0) * 1000.0

    def _launch_turn(
        self,
        audio_bytes: bytes | None = None,
        direct_text: str | None = None,
    ) -> None:
        self.turn_counter += 1
        turn_id = f"t_{self.turn_counter:02d}"
        self._active_turn_id = turn_id
        self._spoken_segments = []
        self.state = "PROCESSING"
        self._active_turn_task = asyncio.create_task(
            self._run_turn(turn_id=turn_id, audio_bytes=audio_bytes, direct_text=direct_text)
        )

    async def _run_turn(
        self,
        turn_id: str,
        audio_bytes: bytes | None = None,
        direct_text: str | None = None,
    ) -> None:
        tracker = LatencyTracker(
            turn_id=turn_id,
            vad_endpoint_ms=float(self.settings.vad_silence_duration_ms if audio_bytes else 0),
            profile=self.providers.profile,
        )
        tool_called: str | None = None
        full_text_parts: list[str] = []

        try:
            # 1. STT
            if direct_text is not None:
                user_text = direct_text
                tracker.mark_stt_done(0.0)
            else:
                await self.send_json({"type": "agent.state", "turn_id": turn_id, "stage": "transcribing"})
                assert audio_bytes is not None
                stt_res = await self.providers.stt.transcribe_utterance(audio_bytes, language=self.language)
                user_text = stt_res.text.strip()
                tracker.mark_stt_done(stt_res.duration_ms)
                if not user_text:
                    self.state = "IDLE"
                    return
                await self.send_json(
                    {
                        "type": "stt.final",
                        "turn_id": turn_id,
                        "text": user_text,
                        "language": stt_res.language,
                        "stt_ms": round(stt_res.duration_ms, 2),
                    }
                )

            self._current_user_text = user_text
            chunker = SentenceChunker(language=self.language)
            segment_idx = 0
            tokens_in, tokens_out = 0, 0
            cache_hit = False

            async def _speak_segment(seg_text: str) -> None:
                nonlocal segment_idx
                if not seg_text.strip():
                    return
                self.state = "ASSISTANT_SPEAKING"
                tracker.mark_tts_start()
                await self.send_json(
                    {
                        "type": "tts.start",
                        "turn_id": turn_id,
                        "segment_index": segment_idx,
                        "text": seg_text,
                    }
                )
                async for pcm_chunk in self.providers.tts.synthesize_stream(
                    seg_text, language=self.language, voice_id=self.voice_id
                ):
                    tracker.mark_first_audio_chunk()
                    await self.send_bytes(pcm_chunk)
                self._spoken_segments.append(seg_text)
                segment_idx += 1

            # 2. Agent LangGraph + RAG + Streaming TTS phrase par phrase
            async with get_session_factory()() as db:
                async for ev in self.orchestrator.stream_turn(
                    db=db,
                    user_text=user_text,
                    language=self.language,
                    history=self.history,
                    session_id=self.session_id,
                    access_level=self.access_level,
                ):
                    if ev.kind == "stage":
                        await self.send_json({"type": "agent.state", "turn_id": turn_id, "stage": ev.stage})
                    elif ev.kind == "rag_sources":
                        await self.send_json({"type": "agent.rag_sources", "turn_id": turn_id, "sources": ev.sources})
                    elif ev.kind == "tool_call":
                        tool_called = ev.tool_name
                        await self.send_json(
                            {
                                "type": "agent.tool_call",
                                "turn_id": turn_id,
                                "tool": ev.tool_name,
                                "args": ev.tool_args,
                                "result_preview": ev.tool_preview,
                            }
                        )
                    elif ev.kind == "text_delta":
                        tracker.mark_first_token()
                        full_text_parts.append(ev.text)
                        await self.send_json({"type": "agent.text_delta", "turn_id": turn_id, "delta": ev.text})
                        for ready_sentence in chunker.push(ev.text):
                            await _speak_segment(ready_sentence)
                    elif ev.kind == "done":
                        tracker.mark_rag_done(ev.rag_ms, cache_hit=ev.cache_hit)
                        cache_hit = ev.cache_hit
                        tokens_in = ev.tokens_in
                        tokens_out = ev.tokens_out

                for remaining_sentence in chunker.flush():
                    await _speak_segment(remaining_sentence)

            await self.send_json({"type": "tts.end", "turn_id": turn_id})
            await self.send_json({"type": "agent.state", "turn_id": turn_id, "stage": "idle"})

            final_text = " ".join(self._spoken_segments).strip() or "".join(full_text_parts).strip()
            self.history.append({"role": "user", "content": user_text})
            self.history.append({"role": "assistant", "content": final_text})
            self.history = self.history[-12:]

            metrics = tracker.finalize_cost(tokens_in=tokens_in, tokens_out=tokens_out)
            self._ttfa_samples.append(metrics.ttfa_ms)
            self._total_cost += metrics.estimated_cost_usd

            VOICE_TTFA_MS.observe(metrics.ttfa_ms)
            VOICE_TURNS_TOTAL.labels(
                language=self.language,
                cache_hit=str(cache_hit).lower(),
                interrupted="false",
            ).inc()

            metrics_event = metrics.to_event()
            await self.send_json(metrics_event)
            await redis_manager.publish_telemetry({"session_id": self.session_id, **metrics_event})

            # 3. Persistance anonymisée PII du tour
            async with get_session_factory()() as db:
                db.add(
                    CallTurn(
                        session_id=self.session_id,
                        turn_number=self.turn_counter,
                        user_transcript_scrubbed=scrub_pii(user_text),
                        assistant_response=scrub_pii(final_text),
                        was_interrupted=False,
                        cache_hit=cache_hit,
                        tool_called=tool_called,
                        stt_ms=metrics.stt_ms,
                        rag_ms=metrics.rag_ms,
                        llm_ttft_ms=metrics.llm_ttft_ms,
                        tts_first_chunk_ms=metrics.tts_first_chunk_ms,
                        ttfa_ms=metrics.ttfa_ms,
                        tokens_in=metrics.tokens_in,
                        tokens_out=metrics.tokens_out,
                        estimated_cost_usd=metrics.estimated_cost_usd,
                    )
                )
                await db.commit()

            self.state = "IDLE"
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.state = "IDLE"
            await self.send_json({"type": "error", "code": "PIPELINE_ERROR", "message": str(exc)})

    async def _persist_interrupted_turn(self, turn_id: str, user_text: str, spoken_text: str) -> None:
        VOICE_TURNS_TOTAL.labels(language=self.language, cache_hit="false", interrupted="true").inc()
        async with get_session_factory()() as db:
            db.add(
                CallTurn(
                    session_id=self.session_id,
                    turn_number=self.turn_counter,
                    user_transcript_scrubbed=scrub_pii(user_text),
                    assistant_response=f"{scrub_pii(spoken_text)} (interrompu)".strip(),
                    was_interrupted=True,
                )
            )
            await db.commit()

    def get_filler_phrase(self) -> str:
        return FILLER_PHRASES.get(self.language, FILLER_PHRASES["fr"])
