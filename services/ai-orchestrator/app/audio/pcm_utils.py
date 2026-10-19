"""Utilitaires audio PCM 16-bit Little-Endian Mono 16 kHz."""
from __future__ import annotations

import io
import math
import struct
import wave

import numpy as np

SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH = 2  # 16-bit signed PCM
FRAME_SAMPLES_32MS = 512  # 32 ms @ 16 kHz
FRAME_BYTES_32MS = FRAME_SAMPLES_32MS * SAMPLE_WIDTH  # 1024 bytes


def pcm_duration_ms(pcm_bytes: bytes, sample_rate: int = SAMPLE_RATE) -> float:
    if not pcm_bytes:
        return 0.0
    num_samples = len(pcm_bytes) / SAMPLE_WIDTH
    return (num_samples / sample_rate) * 1000.0


def compute_rms(pcm_bytes: bytes) -> float:
    """Calcule la valeur RMS normalisée dans [0.0, 1.0]."""
    if len(pcm_bytes) < 2:
        return 0.0
    samples = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32) / 32768.0
    return float(np.sqrt(np.mean(samples * samples)))


def compute_zcr(pcm_bytes: bytes) -> float:
    """Calcule le taux de passage par zéro (Zero-Crossing Rate)."""
    if len(pcm_bytes) < 4:
        return 0.0
    samples = np.frombuffer(pcm_bytes, dtype="<i2")
    signs = np.signbit(samples)
    crossings = np.sum(signs[1:] != signs[:-1])
    return float(crossings / (len(samples) - 1))


def pcm_to_wav(pcm_bytes: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Encapsule du PCM s16le 16 kHz mono dans un conteneur WAV en mémoire."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def wav_to_pcm(wav_bytes: bytes) -> tuple[bytes, int]:
    """Extrait les octets PCM bruts et la fréquence d'échantillonnage d'un WAV."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        rate = wf.getframerate()
        pcm = wf.readframes(wf.getnframes())
    return pcm, rate


def generate_silence_pcm(duration_ms: int, sample_rate: int = SAMPLE_RATE) -> bytes:
    num_samples = int(sample_rate * (duration_ms / 1000.0))
    return bytes(num_samples * SAMPLE_WIDTH)


def generate_tone_pcm(
    duration_ms: int,
    freq_hz: float = 320.0,
    amplitude: float = 0.25,
    sample_rate: int = SAMPLE_RATE,
) -> bytes:
    """Génère un signal sinusoïdal vocal synthétique (utile pour tests & fallback TTS)."""
    num_samples = int(sample_rate * (duration_ms / 1000.0))
    out = bytearray()
    for i in range(num_samples):
        val = amplitude * math.sin(2.0 * math.pi * freq_hz * (i / sample_rate))
        sample = max(-32767, min(32767, int(val * 32767)))
        out.extend(struct.pack("<h", sample))
    return bytes(out)
