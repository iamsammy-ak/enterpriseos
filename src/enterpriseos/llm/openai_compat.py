"""OpenAI-compatible chat completions streaming: OpenRouter, Ollama and any custom endpoint."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from .base import STREAM_TIMEOUT, BaseChatModel, ChatTurn, HttpFactory, LLMError, network_error, provider_http_error
from .sse import aiter_sse

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OLLAMA_BASE_URL = "http://127.0.0.1:11434/v1"


class ChatCompletionsModel(BaseChatModel):
    """Streams ``POST {base}/chat/completions`` and reads ``choices[0].delta.content``."""

    def __init__(self, *, provider: str, label: str, model: str, base_url: str, http: HttpFactory,
                 api_key: str | None = None, extra_headers: dict[str, str] | None = None) -> None:
        self.provider = provider
        self.label = label
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._http = http
        self._api_key = api_key
        self._extra = extra_headers or {}

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "text/event-stream", **self._extra}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def body(self, system: str, turns: Sequence[ChatTurn]) -> dict[str, Any]:
        messages = [{"role": "system", "content": system}] + [{"role": t.role, "content": t.content} for t in turns]
        return {"model": self.model, "messages": messages, "stream": True}

    async def stream(self, system: str, turns: Sequence[ChatTurn]) -> AsyncIterator[str]:
        finished = False
        try:
            async with self._http.async_client(STREAM_TIMEOUT) as client, client.stream(
                "POST", f"{self.base_url}/chat/completions", json=self.body(system, turns), headers=self._headers()
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    raise provider_http_error(self.label, response)
                async for event in aiter_sse(response.aiter_lines()):
                    if not event.data:
                        continue
                    if event.data.strip() == "[DONE]":
                        finished = True
                        break
                    payload = json.loads(event.data)
                    if isinstance(payload.get("error"), dict):
                        err = payload["error"]
                        raise LLMError("provider_error", f"{self.label} error: {err.get('message', 'unknown error')}")
                    for choice in payload.get("choices") or []:
                        delta = (choice.get("delta") or {}).get("content")
                        if delta:
                            yield delta
                        reason = choice.get("finish_reason")
                        if reason == "error":
                            raise LLMError("provider_error", f"{self.label} stopped the stream with an error.")
                        if reason:
                            finished = True
        except httpx.HTTPError as exc:
            raise network_error(self.label, exc) from exc
        if not finished:
            raise LLMError("llm_error", "The response stream ended before it completed.")

    async def list_models(self) -> list[dict[str, str]]:
        try:
            async with self._http.async_client(30.0) as client:
                response = await client.get(f"{self.base_url}/models", headers=self._headers())
        except httpx.HTTPError as exc:
            raise network_error(self.label, exc) from exc
        if response.status_code >= 400:
            raise provider_http_error(self.label, response)
        data = response.json().get("data") or []
        models = [{"id": m["id"], "name": m.get("name") or m["id"]} for m in data if m.get("id")]
        return sorted(models, key=lambda m: m["id"])
