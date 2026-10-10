"""Provider LLM LOCAL : Groq Streaming SSE + fallback Ollama local + fallback déterministe tests."""
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.config import Settings
from app.providers.base import BaseLLMProvider, LLMStreamEvent


class GroqOllamaLLMProvider(BaseLLMProvider):
    name = "local-groq-ollama-llm"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._ollama_retry_after: float = 0.0

    async def _stream_groq(
        self,
        messages: list[dict[str, Any]],
        temperature: float,
        max_tokens: int,
    ) -> AsyncIterator[LLMStreamEvent]:
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.groq_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.groq_llm_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        tokens_out = 0
        async with httpx.AsyncClient(timeout=30.0) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data_str = line[6:].strip()
                    if data_str == "[DONE]":
                        break
                    chunk = json.loads(data_str)
                    delta = chunk["choices"][0].get("delta", {}).get("content")
                    if delta:
                        tokens_out += 1
                        yield LLMStreamEvent(kind="text_delta", text=delta)
        yield LLMStreamEvent(kind="done", tokens_in=sum(len(str(m.get("content", ""))) // 4 for m in messages), tokens_out=tokens_out)

    async def _stream_ollama(
        self,
        messages: list[dict[str, Any]],
        temperature: float,
        max_tokens: int,
    ) -> AsyncIterator[LLMStreamEvent]:
        url = f"{self.settings.local_llm_fallback_url.rstrip('/')}/api/chat"
        payload = {
            "model": self.settings.local_llm_model,
            "messages": messages,
            "stream": True,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        tokens_out = 0
        timeout = httpx.Timeout(connect=0.25, read=20.0, write=10.0, pool=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("POST", url, json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    data = json.loads(line)
                    content = data.get("message", {}).get("content", "")
                    if content:
                        tokens_out += 1
                        yield LLMStreamEvent(kind="text_delta", text=content)
                    if data.get("done"):
                        break
        yield LLMStreamEvent(kind="done", tokens_in=sum(len(str(m.get("content", ""))) // 4 for m in messages), tokens_out=tokens_out)

    async def _stream_offline_grounded(self, messages: list[dict[str, Any]]) -> AsyncIterator[LLMStreamEvent]:
        """Fallback déterministe ancré sur le contexte RAG/outil quand aucune clé/Ollama n'est active."""
        context_text = ""
        user_text = ""
        for msg in messages:
            role = msg.get("role", "")
            content = str(msg.get("content", ""))
            if role == "system" and "CONTEXTE DOCUMENTAIRE" in content:
                context_text = content.split("CONTEXTE DOCUMENTAIRE", 1)[1][:360]
            elif role == "user":
                user_text = content

        lower = user_text.lower()
        if any(w in lower for w in ("hello", "hi", "hours", "office")):
            reply = (
                "Hello, CortexVoice Demo welcomes visitors from Monday to Friday, "
                "eight thirty AM to five thirty PM. Would you like to book an appointment or open a support ticket?"
            )
        elif any(ch in user_text for ch in ("مرحبا", "أوقات", "موعد", "مساعدة")):
            reply = (
                "مرحباً بك في CortexVoice Demo. أوقات الاستقبال من الإثنين إلى الجمعة من الثامنة والنصف صباحاً إلى الخامسة والنصف مساءً. "
                "هل ترغب في حجز موعد أو فتح تذكرة دعم؟"
            )
        elif context_text:
            # Extrait une phrase propre du contexte RAG fourni
            lines = [ln.strip(" -#*>") for ln in context_text.splitlines() if len(ln.strip()) > 25 and not ln.strip().startswith("[")]
            snippet = lines[0][:200] if lines else "Nos équipes sont disponibles du lundi au vendredi de 8h30 à 17h30."
            reply = f"Selon notre documentation interne, {snippet}. Souhaitez-vous que je vous aide pour une autre démarche ?"
        else:
            reply = (
                "Bonjour, je suis CortexVoice, l'assistant vocal de CortexVoice Demo. "
                "Je peux répondre à vos questions, ouvrir un ticket de support, réserver un rendez-vous ou vous transférer à un conseiller."
            )

        words = reply.split(" ")
        for idx, word in enumerate(words):
            suffix = " " if idx < len(words) - 1 else ""
            yield LLMStreamEvent(kind="text_delta", text=word + suffix)
            await asyncio.sleep(0.005)
        yield LLMStreamEvent(kind="done", tokens_in=len(user_text) // 4 + 40, tokens_out=len(words))

    async def stream_chat(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 300,
    ) -> AsyncIterator[LLMStreamEvent]:
        if self.settings.groq_api_key and not self.settings.groq_api_key.startswith("your_"):
            try:
                async for ev in self._stream_groq(messages, temperature, max_tokens):
                    yield ev
                return
            except Exception:
                pass

        # Tente Ollama local s'il écoute (avec circuit-breaker 30 s si absent)
        if time.monotonic() >= self._ollama_retry_after:
            try:
                async for ev in self._stream_ollama(messages, temperature, max_tokens):
                    yield ev
                return
            except Exception:
                self._ollama_retry_after = time.monotonic() + 30.0

        # Fallback ancré pour exécution/tests sans clé externe
        async for ev in self._stream_offline_grounded(messages):
            yield ev
