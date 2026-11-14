"""Endpoint WebSocket temps réel (/ws/voice) gérant frames PCM binaires et contrôle JSON."""
from __future__ import annotations

import json
import time

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.pipeline.session_manager import VoiceSessionManager

router = APIRouter(tags=["voice-ws"])


@router.websocket("/ws/voice")
async def voice_websocket_endpoint(
    websocket: WebSocket,
    language: str = Query(default="fr"),
    channel: str = Query(default="web"),
) -> None:
    await websocket.accept()

    async def send_json(payload: dict) -> None:
        await websocket.send_json(payload)

    async def send_bytes(data: bytes) -> None:
        await websocket.send_bytes(data)

    manager = VoiceSessionManager(
        send_json=send_json,
        send_bytes=send_bytes,
        channel=channel,
        language=language,
    )
    await manager.start()

    try:
        while True:
            packet = await websocket.receive()
            if packet.get("type") == "websocket.disconnect":
                break

            if packet.get("bytes") is not None:
                await manager.handle_audio_chunk(packet["bytes"])
            elif packet.get("text") is not None:
                try:
                    msg = json.loads(packet["text"])
                except json.JSONDecodeError:
                    await send_json({"type": "error", "code": "INVALID_JSON", "message": "Malformed JSON frame"})
                    continue

                msg_type = msg.get("type")
                if msg_type == "ping":
                    await send_json({"type": "pong", "ts": msg.get("ts", int(time.time() * 1000))})
                elif msg_type == "session.config":
                    manager.update_config(msg)
                elif msg_type == "text.input":
                    await manager.handle_text_input(str(msg.get("text", "")))
                elif msg_type == "audio.commit":
                    await manager.commit_pending_audio()
                elif msg_type == "control.interrupt":
                    await manager.interrupt(reason="client_interrupt", emit_clear=True)
                else:
                    await send_json(
                        {"type": "error", "code": "UNKNOWN_EVENT", "message": f"Unsupported event type: {msg_type}"}
                    )
    except WebSocketDisconnect:
        pass
    finally:
        await manager.close()
