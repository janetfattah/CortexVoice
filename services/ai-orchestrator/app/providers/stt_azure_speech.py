"""Provider STT AZURE : Azure AI Speech SDK (Streaming / PushAudioInputStream)."""
from __future__ import annotations

import asyncio
import time

from app.config import Settings
from app.providers.base import BaseSTTProvider, TranscriptResult

_LANG_TO_LOCALE = {
    "fr": "fr-FR",
    "en": "en-US",
    "ar": "ar-SA",
}


class AzureSpeechSTTProvider(BaseSTTProvider):
    name = "azure-ai-speech-stt"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def transcribe_utterance(
        self,
        pcm16k_bytes: bytes,
        language: str | None = None,
    ) -> TranscriptResult:
        t0 = time.perf_counter()
        lang = (language or self.settings.default_language).lower()
        locale = _LANG_TO_LOCALE.get(lang, "fr-FR")

        if not self.settings.azure_speech_key or not self.settings.azure_speech_region:
            raise RuntimeError(
                "AZURE_SPEECH_KEY et AZURE_SPEECH_REGION sont requis avec PROVIDER_PROFILE=azure."
            )

        def _recognize_sync() -> str:
            import azure.cognitiveservices.speech as speechsdk

            speech_config = speechsdk.SpeechConfig(
                subscription=self.settings.azure_speech_key,
                region=self.settings.azure_speech_region,
            )
            speech_config.speech_recognition_language = locale

            stream_format = speechsdk.audio.AudioStreamFormat(
                samples_per_second=self.settings.audio_sample_rate,
                bits_per_sample=16,
                channels=1,
            )
            push_stream = speechsdk.audio.PushAudioInputStream(stream_format=stream_format)
            push_stream.write(pcm16k_bytes)
            push_stream.close()

            audio_config = speechsdk.audio.AudioConfig(stream=push_stream)
            recognizer = speechsdk.SpeechRecognizer(
                speech_config=speech_config,
                audio_config=audio_config,
            )
            result = recognizer.recognize_once_async().get()
            if result.reason == speechsdk.ResultReason.RecognizedSpeech:
                return result.text.strip()
            return ""

        text = await asyncio.to_thread(_recognize_sync)
        return TranscriptResult(
            text=text,
            language=lang,
            confidence=0.97 if text else 0.0,
            duration_ms=(time.perf_counter() - t0) * 1000.0,
            provider=self.name,
        )
