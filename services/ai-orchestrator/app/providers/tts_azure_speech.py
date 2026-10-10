"""Provider TTS AZURE : Azure AI Speech Neural Streaming (PCM 16 kHz) avec générateur SSML."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from xml.sax.saxutils import escape

from app.config import Settings
from app.providers.base import BaseTTSProvider

_LOCALE_BY_LANG = {
    "fr": "fr-FR",
    "en": "en-US",
    "ar": "ar-SA",
}


def build_ssml(text: str, language: str, voice_name: str, rate: str = "+4%") -> str:
    """Construit un document SSML propre pour contrôler débit et prosodie sur Azure Neural TTS."""
    locale = _LOCALE_BY_LANG.get(language.lower(), "fr-FR")
    safe_text = escape(text)
    return (
        f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="{locale}">'
        f'<voice name="{voice_name}">'
        f'<prosody rate="{rate}">{safe_text}</prosody>'
        f"</voice></speak>"
    )


class AzureSpeechTTSProvider(BaseTTSProvider):
    name = "azure-ai-speech-tts"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def synthesize_stream(
        self,
        text: str,
        language: str = "fr",
        voice_id: str | None = None,
    ) -> AsyncIterator[bytes]:
        if not text.strip():
            return
        if not self.settings.azure_speech_key or not self.settings.azure_speech_region:
            raise RuntimeError(
                "AZURE_SPEECH_KEY et AZURE_SPEECH_REGION sont requis avec PROVIDER_PROFILE=azure."
            )

        voice = voice_id or self.settings.voice_for_language(language)
        ssml = build_ssml(text=text, language=language, voice_name=voice)

        def _synth_sync() -> bytes:
            import azure.cognitiveservices.speech as speechsdk

            speech_config = speechsdk.SpeechConfig(
                subscription=self.settings.azure_speech_key,
                region=self.settings.azure_speech_region,
            )
            speech_config.set_speech_synthesis_output_format(
                speechsdk.SpeechSynthesisOutputFormat.Raw16Khz16BitMonoPcm
            )
            synthesizer = speechsdk.SpeechSynthesizer(speech_config=speech_config, audio_config=None)
            result = synthesizer.speak_ssml_async(ssml).get()
            if result.reason == speechsdk.ResultReason.SynthesizingAudioCompleted:
                return bytes(result.audio_data)
            return b""

        pcm_bytes = await asyncio.to_thread(_synth_sync)
        chunk_size = 4096
        for i in range(0, len(pcm_bytes), chunk_size):
            yield pcm_bytes[i : i + chunk_size]
