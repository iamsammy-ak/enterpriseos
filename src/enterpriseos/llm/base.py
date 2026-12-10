"""The provider-neutral chat model interface, its error type and the shared HTTP plumbing.

Every provider is spoken to with plain ``httpx`` (no vendor SDKs) and streamed through one SSE parser
(:mod:`enterpriseos.llm.sse`). Failures are raised as :class:`LLMError` carrying an error code; the agent catches
them and falls back to the deterministic engine, and the settings API reports them as a failed connection test.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

import httpx

from .. import USER_AGENT

#: HTTP status used when an :class:`LLMError` becomes a JSON error response.
ERROR_STATUS = {
    "llm_required": 400,
    "llm_error": 502,
    "provider_error": 502,
}


class LLMError(Exception):
    """A model call failed. ``code`` is one of the API error codes (see API.md)."""

    def __init__(self, code: str, message: str, *, status: int | None = None, request_id: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.request_id = request_id

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


@dataclass(frozen=True)
class ChatTurn:
    """One conversation turn sent to a model."""

    role: Literal["user", "assistant"]
    content: str


@runtime_checkable
class ChatModel(Protocol):
    """A streaming chat model."""

    provider: str
    model: str

    def stream(self, system: str, turns: Sequence[ChatTurn]) -> AsyncIterator[str]:
        """Yield answer text increments; raise :class:`LLMError` on failure."""
        ...

    async def complete(self, system: str, turns: Sequence[ChatTurn]) -> str:
        """The full answer text."""
        ...


class BaseChatModel:
    """Shared ``complete`` (concatenated stream) for concrete providers."""

    provider: str = ""
    model: str = ""

    def stream(self, system: str, turns: Sequence[ChatTurn]) -> AsyncIterator[str]:  # pragma: no cover - abstract
        raise NotImplementedError

    async def complete(self, system: str, turns: Sequence[ChatTurn]) -> str:
        parts = [piece async for piece in self.stream(system, turns)]
        text = "".join(parts).strip()
        if not text:
            raise LLMError("llm_error", "The model returned an empty answer.")
        return text


def merge_turns(turns: Sequence[ChatTurn]) -> list[ChatTurn]:
    """Merge consecutive same-role turns and make the conversation start with a user turn."""
    merged: list[ChatTurn] = []
    for turn in turns:
        if merged and merged[-1].role == turn.role:
            merged[-1] = ChatTurn(turn.role, merged[-1].content + "\n\n" + turn.content)
        else:
            merged.append(turn)
    if merged and merged[0].role != "user":
        merged.insert(0, ChatTurn("user", "(conversation continues)"))
    return merged


class HttpFactory:
    """Creates httpx clients; tests inject an ``httpx.MockTransport`` here so nothing touches the network."""

    def __init__(self, transport: httpx.BaseTransport | httpx.AsyncBaseTransport | None = None) -> None:
        self.transport = transport

    def async_client(self, timeout: float | httpx.Timeout = 60.0) -> httpx.AsyncClient:
        kwargs: dict[str, Any] = {"timeout": timeout, "headers": {"User-Agent": USER_AGENT}}
        if self.transport is not None:
            kwargs["transport"] = self.transport
        return httpx.AsyncClient(**kwargs)

    def client(self, timeout: float | httpx.Timeout = 30.0, *, follow_redirects: bool = False) -> httpx.Client:
        kwargs: dict[str, Any] = {"timeout": timeout, "headers": {"User-Agent": USER_AGENT},
                                  "follow_redirects": follow_redirects}
        if self.transport is not None:
            kwargs["transport"] = self.transport
        return httpx.Client(**kwargs)


STREAM_TIMEOUT = httpx.Timeout(180.0, connect=15.0)


def request_id(response: httpx.Response) -> str | None:
    for header in ("x-request-id", "openai-request-id", "request-id", "x-goog-request-id"):
        if response.headers.get(header):
            return response.headers[header]
    return None


def error_fields(payload: Any, fallback: str) -> tuple[str | None, str]:
    """``(code, message)`` from the error body shapes providers use.

    Handles ``{"error": {"code"|"type"|"status", "message"}}`` (OpenAI, Anthropic, Gemini, OpenRouter),
    ``{"error": "<code>", "error_description": ...}`` (OAuth), ``{"detail": "..."}`` (direct-route admission),
    and a JSON list wrapping one of those (Gemini streaming).
    """
    if isinstance(payload, list) and payload:
        payload = payload[0]
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            code = err.get("code") or err.get("type") or err.get("status")
            message = err.get("message") or fallback
            return (str(code) if code is not None else None), str(message)
        if isinstance(err, str):
            return err, str(payload.get("error_description") or payload.get("message") or err)
        if "detail" in payload:
            detail = payload["detail"]
            return None, detail if isinstance(detail, str) else json.dumps(detail)
        if payload.get("type") == "error" and isinstance(payload.get("message"), str):
            return payload.get("code"), payload["message"]
    return None, fallback


def response_error_fields(response: httpx.Response) -> tuple[str | None, str]:
    text = response.text
    try:
        payload = response.json()
    except ValueError:
        payload = None
    return error_fields(payload, text.strip()[:300] or f"HTTP {response.status_code}")


def provider_http_error(provider: str, response: httpx.Response) -> LLMError:
    """Map an HTTP error from an API-key provider to an :class:`LLMError` (``provider_error``)."""
    code, message = response_error_fields(response)
    status = response.status_code
    rid = request_id(response)
    if status in (401, 403):
        text = f"{provider} rejected the credentials (HTTP {status}): {message}"
    elif status == 429:
        text = f"{provider} rate limit or quota reached (HTTP 429): {message}"
    elif status == 404:
        text = f"{provider} could not find that model or endpoint (HTTP 404): {message}"
    else:
        text = f"{provider} returned HTTP {status}: {message}"
    if code:
        text += f" [{code}]"
    return LLMError("provider_error", text, status=status, request_id=rid)


def network_error(provider: str, exc: Exception) -> LLMError:
    if isinstance(exc, httpx.TimeoutException):
        return LLMError("provider_error", f"{provider} did not respond in time.")
    return LLMError("provider_error", f"Could not reach {provider} ({type(exc).__name__}).")
