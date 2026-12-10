"""Google Gemini (Generative Language API v1beta) streaming via ``streamGenerateContent?alt=sse``."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any
from urllib.parse import quote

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

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
_BLOCKED = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY"}


class GeminiModel(BaseChatModel):
    """Concatenates ``candidates[0].content.parts[].text`` until a ``finishReason`` arrives."""

    provider = "gemini"

    def __init__(self, *, model: str, api_key: str, http: HttpFactory, base_url: str = GEMINI_BASE_URL) -> None:
        self.model = model.removeprefix("models/")
        self._api_key = api_key
        self._http = http
        self.base_url = base_url.rstrip("/")

    def body(self, system: str, turns: Sequence[ChatTurn]) -> dict[str, Any]:
        contents = [{"role": "model" if t.role == "assistant" else "user", "parts": [{"text": t.content}]}
                    for t in merge_turns(turns)]
        return {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents}

    async def stream(self, system: str, turns: Sequence[ChatTurn]) -> AsyncIterator[str]:
        url = f"{self.base_url}/models/{quote(self.model, safe='')}:streamGenerateContent"
        finished = False
        try:
            async with self._http.async_client(STREAM_TIMEOUT) as client, client.stream(
                "POST", url, params={"alt": "sse"}, json=self.body(system, turns),
                headers={"x-goog-api-key": self._api_key},
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    raise provider_http_error("Google Gemini", response)
                async for event in aiter_sse(response.aiter_lines()):
                    if not event.data:
                        continue
                    payload = json.loads(event.data)
                    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
                        raise LLMError("provider_error", f"Google Gemini error: {payload['error'].get('message')}")
                    block = (payload.get("promptFeedback") or {}).get("blockReason")
                    if block:
                        raise LLMError("llm_error", f"Google Gemini blocked the request ({block}).")
                    for candidate in payload.get("candidates") or []:
                        for part in (candidate.get("content") or {}).get("parts") or []:
                            if part.get("text") and not part.get("thought"):
                                yield part["text"]
                        reason = candidate.get("finishReason")
                        if reason in _BLOCKED:
                            raise LLMError("llm_error", f"Google Gemini stopped the answer ({reason}).")
                        if reason:
                            finished = True
        except httpx.HTTPError as exc:
            raise network_error("Google Gemini", exc) from exc
        if not finished:
            raise LLMError("llm_error", "The response stream ended before it completed.")

    async def list_models(self) -> list[dict[str, str]]:
        models: list[dict[str, str]] = []
        page_token: str | None = None
        try:
            async with self._http.async_client(30.0) as client:
                for _ in range(10):
                    params: dict[str, Any] = {"pageSize": 1000}
                    if page_token:
                        params["pageToken"] = page_token
                    response = await client.get(f"{self.base_url}/models", params=params,
                                                headers={"x-goog-api-key": self._api_key})
                    if response.status_code >= 400:
                        raise provider_http_error("Google Gemini", response)
                    payload = response.json()
                    for m in payload.get("models", []):
                        if "generateContent" in (m.get("supportedGenerationMethods") or []):
                            mid = str(m.get("name", "")).removeprefix("models/")
                            models.append({"id": mid, "name": m.get("displayName") or mid})
                    page_token = payload.get("nextPageToken")
                    if not page_token:
                        break
        except httpx.HTTPError as exc:
            raise network_error("Google Gemini", exc) from exc
        return models
