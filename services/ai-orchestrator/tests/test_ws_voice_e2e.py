"""Tests E2E FastAPI : /health, WebSocket /ws/voice binaire + texte, et /api/v1/admin/overview."""
from __future__ import annotations

import json
import os

from fastapi.testclient import TestClient

from app.audio.pcm_utils import generate_silence_pcm, generate_tone_pcm
from app.config import get_settings
from app.main import app
from app.providers.factory import reset_providers


def test_health_and_websocket_voice_e2e(tmp_path):
    db_file = tmp_path / "e2e_test.db"
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    os.environ["REDIS_URL"] = "memory://"
    os.environ["PROVIDER_PROFILE"] = "local"
    get_settings.cache_clear()
    reset_providers()

    try:
        with TestClient(app) as client:
            # 1. Health check
            health = client.get("/health")
            assert health.status_code == 200
            body = health.json()
            assert body["status"] == "ok"
            assert body["provider_profile"] == "local"

            # 2. WebSocket binaire PCM 16 kHz + texte + métriques TTFA
            with client.websocket_connect("/ws/voice?language=fr&channel=web") as ws:
                ready = ws.receive_json()
                assert ready["type"] == "session.ready"
                assert ready["sample_rate"] == 16000

                # Envoie un flux binaire PCM (parole synthétique + silence endpointing)
                speech_pcm = generate_tone_pcm(duration_ms=320, freq_hz=300.0, amplitude=0.35)
                silence_pcm = generate_silence_pcm(duration_ms=544)
                ws.send_bytes(speech_pcm + silence_pcm)

                received_types: set[str] = set()
                received_audio_bytes = 0
                metrics_payload = None

                for _ in range(150):
                    msg = ws.receive()
                    if msg.get("bytes"):
                        received_audio_bytes += len(msg["bytes"])
                    elif msg.get("text"):
                        ev = json.loads(msg["text"])
                        ev_type = ev.get("type")
                        received_types.add(ev_type)
                        if ev_type == "metrics.turn":
                            metrics_payload = ev
                            break

                assert "vad.state" in received_types
                assert "stt.final" in received_types
                assert "tts.start" in received_types
                assert "tts.end" in received_types
                assert received_audio_bytes > 0
                assert metrics_payload is not None
                assert metrics_payload["ttfa_ms"] > 0

            # 3. Vérifie que le Dashboard Admin remonte bien l'appel & les métriques
            overview = client.get("/api/v1/admin/overview")
            assert overview.status_code == 200
            stats = overview.json()
            assert stats["total_calls"] >= 1
            assert stats["total_turns"] >= 1
    finally:
        os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
        get_settings.cache_clear()
        reset_providers()
