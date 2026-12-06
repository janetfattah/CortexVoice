"""Tests unitaires Silero/Fallback VAD, Pre-Roll et annulation Barge-in < 100 ms."""
from __future__ import annotations

import asyncio

import pytest

from app.audio.pcm_utils import FRAME_BYTES_32MS, generate_silence_pcm, generate_tone_pcm
from app.audio.vad import VoiceActivityTracker
from app.pipeline.session_manager import VoiceSessionManager


def test_vad_detects_speech_then_silence_utterance():
    vad = VoiceActivityTracker(
        vad_threshold=0.45,
        silence_duration_ms=160,
        frame_duration_ms=32,
    )
    speech = generate_tone_pcm(duration_ms=320, freq_hz=300.0, amplitude=0.35)
    silence = generate_silence_pcm(duration_ms=256)

    ended = False
    completed = b""
    for offset in range(0, len(speech), FRAME_BYTES_32MS):
        frame = speech[offset : offset + FRAME_BYTES_32MS]
        if len(frame) == FRAME_BYTES_32MS:
            dec = vad.process_frame(frame, assistant_speaking=False)
            assert dec.is_speech is True

    for offset in range(0, len(silence), FRAME_BYTES_32MS):
        frame = silence[offset : offset + FRAME_BYTES_32MS]
        if len(frame) == FRAME_BYTES_32MS:
            dec = vad.process_frame(frame, assistant_speaking=False)
            if dec.utterance_ended:
                ended = True
                completed = dec.completed_audio or b""
                break

    assert ended is True
    assert len(completed) >= len(speech)


def test_vad_triggers_barge_in_after_250ms():
    vad = VoiceActivityTracker(
        barge_in_threshold=0.55,
        barge_in_min_speech_ms=256,
        frame_duration_ms=32,
    )
    speech = generate_tone_pcm(duration_ms=320, freq_hz=320.0, amplitude=0.4)
    triggered = False
    for offset in range(0, len(speech), FRAME_BYTES_32MS):
        frame = speech[offset : offset + FRAME_BYTES_32MS]
        if len(frame) == FRAME_BYTES_32MS:
            dec = vad.process_frame(frame, assistant_speaking=True)
            if dec.barge_in_triggered:
                triggered = True
                break
    assert triggered is True
    # Vérifie que le pre-roll a été préservé pour ne pas couper la 1re syllabe
    pending = vad.flush_pending()
    assert pending is not None and len(pending) >= 8 * FRAME_BYTES_32MS


@pytest.mark.asyncio
async def test_session_manager_barge_in_cancels_under_100ms(initialized_env):
    json_events: list[dict] = []
    audio_chunks: list[bytes] = []

    async def send_json(payload: dict) -> None:
        json_events.append(payload)

    async def send_bytes(data: bytes) -> None:
        audio_chunks.append(data)

    manager = VoiceSessionManager(
        send_json=send_json,
        send_bytes=send_bytes,
        channel="web",
        language="fr",
        providers=initialized_env,
    )
    await manager.start()

    # Simule une tâche TTS/LLM longue en cours d'exécution
    async def slow_speaking():
        manager.state = "ASSISTANT_SPEAKING"
        manager._current_user_text = "Quels sont vos services ?"
        manager._spoken_segments.append("CortexVoice Demo propose des services de conseil.")
        await asyncio.sleep(5.0)

    manager._active_turn_id = "t_01"
    manager.turn_counter = 1
    manager._active_turn_task = asyncio.create_task(slow_speaking())
    await asyncio.sleep(0.02)

    cancel_ms = await manager.interrupt(reason="barge_in", emit_clear=True)
    assert cancel_ms < 100.0
    assert any(ev.get("type") == "control.clear_audio" and ev.get("reason") == "barge_in" for ev in json_events)
    assert "(interrompu)" in manager.history[-1]["content"]
    await manager.close()
