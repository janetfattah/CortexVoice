"""Détecteur d'activité vocale (Silero VAD ONNX + fallback énergie/ZCR) & contrôleur Barge-in."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from app.audio.pcm_utils import (
    FRAME_BYTES_32MS,
    FRAME_SAMPLES_32MS,
    SAMPLE_RATE,
    compute_rms,
    compute_zcr,
)

try:
    import onnxruntime as ort
except ImportError:  # pragma: no cover
    ort = None


@dataclass
class VADDecision:
    speech_prob: float
    is_speech: bool
    utterance_ended: bool = False
    barge_in_triggered: bool = False
    completed_audio: bytes | None = None


class SileroVADEngine:
    """Exécute Silero VAD ONNX s'il est présent sur disque, sinon fallback léger calibré."""

    def __init__(self, model_path: str | None = None) -> None:
        self._session: Any = None
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._sr = np.array(SAMPLE_RATE, dtype=np.int64)
        if ort is not None and model_path and Path(model_path).exists():
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1
            self._session = ort.InferenceSession(
                model_path, sess_options=opts, providers=["CPUExecutionProvider"]
            )

    def reset_states(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)

    def predict_frame_prob(self, pcm_frame: bytes) -> float:
        if len(pcm_frame) < 2:
            return 0.0
        if self._session is not None and len(pcm_frame) == FRAME_BYTES_32MS:
            audio = (
                np.frombuffer(pcm_frame, dtype="<i2").astype(np.float32) / 32768.0
            ).reshape(1, FRAME_SAMPLES_32MS)
            ort_inputs = {
                "input": audio,
                "state": self._state,
                "sr": self._sr,
            }
            out, self._state = self._session.run(None, ort_inputs)
            return float(out[0][0])

        # Fallback acoustique déterministe (énergie RMS + bande ZCR typique de la parole)
        rms = compute_rms(pcm_frame)
        zcr = compute_zcr(pcm_frame)
        if rms < 0.012:
            return min(0.15, rms * 10.0)
        # La voix humaine (voyelles/consonnes) a généralement un ZCR dans [0.01, 0.35]
        zcr_factor = 1.0 if 0.005 <= zcr <= 0.40 else 0.45
        prob = min(0.99, (rms / 0.08) * zcr_factor)
        return round(float(prob), 4)


class VoiceActivityTracker:
    """
    Machine à états VAD par session :
    - Pre-roll ring buffer (8 trames = 256 ms) pour ne jamais couper la 1re syllabe
    - Détection de fin de tour après `silence_duration_ms` (450 ms par défaut)
    - Détection de Barge-in si voix >= `barge_in_threshold` sur `barge_in_min_speech_ms` (250 ms)
    """

    def __init__(
        self,
        vad_threshold: float = 0.5,
        barge_in_threshold: float = 0.6,
        silence_duration_ms: int = 450,
        barge_in_min_speech_ms: int = 250,
        frame_duration_ms: int = 32,
        model_path: str | None = None,
    ) -> None:
        self.engine = SileroVADEngine(model_path=model_path)
        self.vad_threshold = vad_threshold
        self.barge_in_threshold = barge_in_threshold
        self.silence_frames_required = max(1, round(silence_duration_ms / frame_duration_ms))
        self.barge_in_frames_required = max(1, round(barge_in_min_speech_ms / frame_duration_ms))

        self._pre_roll: deque[bytes] = deque(maxlen=max(8, self.barge_in_frames_required))
        self._utterance_buffer = bytearray()
        self._in_speech = False
        self._silence_frames = 0
        self._barge_in_consecutive_frames = 0

    def reset(self) -> None:
        self.engine.reset_states()
        self._pre_roll.clear()
        self._utterance_buffer.clear()
        self._in_speech = False
        self._silence_frames = 0
        self._barge_in_consecutive_frames = 0

    def process_frame(self, pcm_frame: bytes, assistant_speaking: bool = False) -> VADDecision:
        prob = self.engine.predict_frame_prob(pcm_frame)

        # ── Mode Barge-in pendant que l'assistant parle ──
        if assistant_speaking:
            self._pre_roll.append(pcm_frame)
            if prob >= self.barge_in_threshold:
                self._barge_in_consecutive_frames += 1
                if self._barge_in_consecutive_frames >= self.barge_in_frames_required:
                    # Déclenchement barge-in + conservation du pre-roll en tête du nouveau tour !
                    self._utterance_buffer.clear()
                    for buffered in self._pre_roll:
                        self._utterance_buffer.extend(buffered)
                    self._in_speech = True
                    self._silence_frames = 0
                    self._barge_in_consecutive_frames = 0
                    return VADDecision(
                        speech_prob=prob,
                        is_speech=True,
                        barge_in_triggered=True,
                    )
            else:
                self._barge_in_consecutive_frames = 0
            return VADDecision(speech_prob=prob, is_speech=prob >= self.barge_in_threshold)

        # ── Mode Écoute normale ──
        self._barge_in_consecutive_frames = 0
        is_speech = prob >= self.vad_threshold

        if is_speech:
            if not self._in_speech:
                self._in_speech = True
                self._utterance_buffer.clear()
                for buffered in self._pre_roll:
                    self._utterance_buffer.extend(buffered)
            self._utterance_buffer.extend(pcm_frame)
            self._silence_frames = 0
            return VADDecision(speech_prob=prob, is_speech=True)

        # Trame silencieuse
        if self._in_speech:
            self._utterance_buffer.extend(pcm_frame)
            self._silence_frames += 1
            if self._silence_frames >= self.silence_frames_required:
                completed = bytes(self._utterance_buffer)
                self._utterance_buffer.clear()
                self._in_speech = False
                self._silence_frames = 0
                return VADDecision(
                    speech_prob=prob,
                    is_speech=False,
                    utterance_ended=True,
                    completed_audio=completed,
                )
        else:
            self._pre_roll.append(pcm_frame)

        return VADDecision(speech_prob=prob, is_speech=False)

    def flush_pending(self) -> bytes | None:
        """Force la fin d'un tour en cours (ex: bouton commit manuel ou fin de fichier)."""
        if len(self._utterance_buffer) == 0:
            return None
        completed = bytes(self._utterance_buffer)
        self._utterance_buffer.clear()
        self._in_speech = False
        self._silence_frames = 0
        return completed
