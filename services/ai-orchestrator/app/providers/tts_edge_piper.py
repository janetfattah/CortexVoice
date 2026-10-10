"""Provider TTS LOCAL : Edge-TTS Neural Streaming (FR/EN/AR) décodé en PCM 16 kHz + fallback PCM."""
from __future__ import annotations

import asyncio
import shutil
from collections.abc import AsyncIterator

from app.audio.pcm_utils import generate_tone_pcm
from app.config import Settings
from app.providers.base import BaseTTSProvider


class EdgePiperTTSProvider(BaseTTSProvider):
    name = "local-edge-tts"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._ffmpeg_path = shutil.which("ffmpeg")

    async def _edge_tts_mp3_to_pcm_stream(self, text: str, voice: str) -> AsyncIterator[bytes]:
        import edge_tts

        communicate = edge_tts.Communicate(text=text, voice=voice)
        mp3_chunks: list[bytes] = []
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                mp3_chunks.append(chunk["data"])
        mp3_bytes = b"".join(mp3_chunks)
        if not mp3_bytes or not self._ffmpeg_path:
            return

        proc = await asyncio.create_subprocess_exec(
            self._ffmpeg_path,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            "pipe:0",
            "-f",
            "s16le",
            "-acodec",
            "pcm_s16le",
            "-ac",
            "1",
            "-ar",
            str(self.settings.audio_sample_rate),
            "pipe:1",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        pcm_bytes, _ = await proc.communicate(input=mp3_bytes)
        chunk_size = 4096
        for i in range(0, len(pcm_bytes), chunk_size):
            yield pcm_bytes[i : i + chunk_size]

    async def synthesize_stream(
        self,
        text: str,
        language: str = "fr",
        voice_id: str | None = None,
    ) -> AsyncIterator[bytes]:
        if not text.strip():
            return
        voice = voice_id or self.settings.voice_for_language(language)

        if self._ffmpeg_path:
            try:
                yielded = False
                async for pcm_chunk in self._edge_tts_mp3_to_pcm_stream(text, voice):
                    yielded = True
                    yield pcm_chunk
                if yielded:
                    return
            except Exception:
                pass

        # Fallback PCM déterministe (tests hors-ligne / environnement sans ffmpeg ou sans réseau)
        duration_ms = max(120, min(1200, len(text) * 18))
        pcm = generate_tone_pcm(duration_ms=duration_ms, freq_hz=260.0, amplitude=0.12)
        chunk_size = 2048
        for i in range(0, len(pcm), chunk_size):
            yield pcm[i : i + chunk_size]
            await asyncio.sleep(0.002)
