"""One Server-Sent Events parser for every provider.

Follows the WHATWG event-stream rules that matter here: lines starting with ``:`` are comments, ``field: value``
lines set ``event`` / append to ``data`` (one optional space after the colon is stripped), a blank line dispatches
the event, and multi-line ``data`` is joined with newlines. A final event without a trailing blank line is still
dispatched.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterable, Iterator
from dataclasses import dataclass


@dataclass(frozen=True)
class SSEEvent:
    event: str | None
    data: str


class _Accumulator:
    def __init__(self) -> None:
        self.event: str | None = None
        self.data: list[str] = []

    def feed(self, line: str) -> SSEEvent | None:
        line = line.rstrip("\r\n")
        if line == "":
            if not self.data and self.event is None:
                return None
            out = SSEEvent(self.event, "\n".join(self.data))
            self.event, self.data = None, []
            return out
        if line.startswith(":"):
            return None
        field, sep, value = line.partition(":")
        if not sep:
            value = ""
        elif value.startswith(" "):
            value = value[1:]
        if field == "event":
            self.event = value
        elif field == "data":
            self.data.append(value)
        return None

    def flush(self) -> SSEEvent | None:
        if self.data:
            return SSEEvent(self.event, "\n".join(self.data))
        return None


async def aiter_sse(lines: AsyncIterator[str]) -> AsyncIterator[SSEEvent]:
    """Parse an async iterator of lines (``httpx.Response.aiter_lines()``) into events."""
    acc = _Accumulator()
    async for line in lines:
        event = acc.feed(line)
        if event is not None:
            yield event
    tail = acc.flush()
    if tail is not None:
        yield tail


def iter_sse(lines: Iterable[str]) -> Iterator[SSEEvent]:
    """Synchronous variant (used to read our own chat stream in tests and the CLI)."""
    acc = _Accumulator()
    for line in lines:
        event = acc.feed(line)
        if event is not None:
            yield event
    tail = acc.flush()
    if tail is not None:
        yield tail


def parse_sse_text(text: str) -> list[SSEEvent]:
    return list(iter_sse(text.split("\n")))


def format_sse(event: str, data: str) -> str:
    """Serialise one event (``data`` must not contain raw newlines; JSON-encode it first)."""
    return f"event: {event}\ndata: {data}\n\n"
