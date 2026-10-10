"""Provider LLM AZURE : Azure OpenAI Service Streaming (GPT-4o) + config Realtime API."""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.config import Settings
from app.providers.base import BaseLLMProvider, LLMStreamEvent


class AzureOpenAILLMProvider(BaseLLMProvider):
    name = "azure-openai-gpt4o"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def realtime_ws_url(self) -> str:
        """Construit l'URL WebSocket pour le mode optionnel Azure OpenAI Realtime API."""
        base = self.settings.azure_openai_endpoint.rstrip("/").replace("https://", "wss://")
        return (
            f"{base}/openai/realtime"
            f"?api-version=2024-10-01-preview"
            f"&deployment={self.settings.azure_openai_realtime_deployment}"
        )

    async def stream_chat(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 300,
    ) -> AsyncIterator[LLMStreamEvent]:
        if not self.settings.azure_openai_endpoint or not self.settings.azure_openai_api_key:
            raise RuntimeError(
                "AZURE_OPENAI_ENDPOINT et AZURE_OPENAI_API_KEY sont requis avec PROVIDER_PROFILE=azure."
            )

        url = (
            f"{self.settings.azure_openai_endpoint.rstrip('/')}/openai/deployments/"
            f"{self.settings.azure_openai_deployment_gpt4o}/chat/completions"
            f"?api-version={self.settings.azure_openai_api_version}"
        )
        headers = {
            "api-key": self.settings.azure_openai_api_key,
            "Content-Type": "application/json",
        }
        payload = {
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
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {}).get("content")
                    if delta:
                        tokens_out += 1
                        yield LLMStreamEvent(kind="text_delta", text=delta)
        yield LLMStreamEvent(
            kind="done",
            tokens_in=sum(len(str(m.get("content", ""))) // 4 for m in messages),
            tokens_out=tokens_out,
        )
