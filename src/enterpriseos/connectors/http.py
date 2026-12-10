"""Outbound HTTP for connectors: http/https only, a timeout, a response size cap, no redirects, every call logged."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from .. import USER_AGENT
from ..errors import Invalid, UpstreamError

log = logging.getLogger("enterpriseos.outbound")


@dataclass
class HttpResult:
    status: int
    body: bytes
    elapsed_ms: int
    content_type: str = ""

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def text(self) -> str:
        return self.body.decode("utf-8-sig", errors="replace")

    def json(self) -> Any:
        import json

        return json.loads(self.text())


def check_url(url: str) -> str:
    """Only absolute http(s) URLs with a host are accepted."""
    cleaned = (url or "").strip()
    parts = urlsplit(cleaned)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise Invalid("The URL must start with http:// or https:// and name a host.")
    return cleaned


class SafeHttp:
    """A small client used for every call a connector makes to another system."""

    def __init__(self, timeout: float, max_bytes: int, transport: httpx.BaseTransport | None = None) -> None:
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.transport = transport

    def request(self, method: str, url: str, *, headers: dict[str, str] | None = None, json: Any = None,
                content: bytes | None = None) -> HttpResult:
        """Perform one request. Network failures raise ``UpstreamError``; HTTP error statuses are returned."""
        target = check_url(url)
        host = urlsplit(target).netloc
        kwargs: dict[str, Any] = {"timeout": self.timeout, "follow_redirects": False,
                                  "headers": {"User-Agent": USER_AGENT}}
        if self.transport is not None:
            kwargs["transport"] = self.transport
        started = time.perf_counter()
        try:
            with httpx.Client(**kwargs) as client, client.stream(method, target, headers=headers, json=json,
                                                                 content=content) as response:
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > self.max_bytes:
                        raise UpstreamError(f"The response from {host} is larger than the "
                                            f"{self.max_bytes // 1024} KB limit.")
                    chunks.append(chunk)
                elapsed = int((time.perf_counter() - started) * 1000)
                log.info("outbound %s %s -> %s in %s ms", method, host, response.status_code, elapsed)
                return HttpResult(response.status_code, b"".join(chunks), elapsed,
                                  response.headers.get("content-type", ""))
        except httpx.TimeoutException as exc:
            log.info("outbound %s %s timed out", method, host)
            raise UpstreamError(f"{host} did not respond within {self.timeout:g} seconds.") from exc
        except httpx.HTTPError as exc:
            log.info("outbound %s %s failed: %s", method, host, type(exc).__name__)
            raise UpstreamError(f"Could not reach {host} ({type(exc).__name__}).") from exc
