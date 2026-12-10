"""Anthropic Messages API streaming (``POST /v1/messages`` with ``stream: true``)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from .base import (
    STREAM_TIMEOUT,
    BaseChatModel,
    ChatTurn,
    HttpFactory,
    LLMError,
    merge_turns,
    network_error,
    provider_http_error,
)
from .sse import aiter_sse

ANTHROPIC_BASE_URL = "https://api.anthropic.com/v1"
ANTHROPIC_VERSION = "2023-06-01"
MAX_TOKENS = 4096


class AnthropicModel(BaseChatModel):
    """Reads ``content_block_delta`` text deltas until ``message_stop``."""

    provider = "anthropic"

    def __init__(self, *, model: str, api_key: str, http: HttpFactory, base_url: str = ANTHROPIC_BASE_URL) -> None:
        self.model = model
        self._api_key = api_key
        self._http = http
        self.base_url = base_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        return {"x-api-key": self._api_key, "anthropic-version": ANTHROPIC_VERSION, "accept": "text/event-stream"}

    def body(self, system: str, turns: Sequence[ChatTurn]) -> dict[str, Any]:
        messages = [{"role": t.role, "content": t.content} for t in merge_turns(turns)]
        return {"model": self.model, "max_tokens": MAX_TOKENS, "system": system, "messages": messages, "stream": True}

    async def stream(self, system: str, turns: Sequence[ChatTurn]) -> AsyncIterator[str]:
        stopped = False
        try:
            async with self._http.async_client(STREAM_TIMEOUT) as client, client.stream(
                "POST", f"{self.base_url}/messages", json=self.body(system, turns), headers=self._headers()
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    raise provider_http_error("Anthropic", response)
                async for event in aiter_sse(response.aiter_lines()):
                    if not event.data:
                        continue
                    payload = json.loads(event.data)
                    kind = payload.get("type") or event.event
                    if kind == "content_block_delta":
                        delta = payload.get("delta") or {}
                        if delta.get("type") == "text_delta" and delta.get("text"):
                            yield delta["text"]
                    elif kind == "message_stop":
                        stopped = True
                    elif kind == "error":
                        err = payload.get("error") or {}
                        raise LLMError("provider_error",
                                       f"Anthropic error: {err.get('message', 'unknown')} [{err.get('type', 'error')}]")
        except httpx.HTTPError as exc:
            raise network_error("Anthropic", exc) from exc
        if not stopped:
            raise LLMError("llm_error", "The response stream ended before it completed.")

    async def list_models(self) -> list[dict[str, str]]:
        try:
            async with self._http.async_client(30.0) as client:
                response = await client.get(f"{self.base_url}/models", params={"limit": 1000},
                                            headers=self._headers())
        except httpx.HTTPError as exc:
            raise network_error("Anthropic", exc) from exc
        if response.status_code >= 400:
            raise provider_http_error("Anthropic", response)
        return [{"id": m["id"], "name": m.get("display_name") or m["id"]}
                for m in response.json().get("data", []) if m.get("id")]
