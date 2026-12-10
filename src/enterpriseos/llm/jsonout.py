"""Structured output: pull a JSON value out of model text and validate it, with one repair round-trip.

Models wrap JSON in prose or code fences, or truncate it. :func:`extract_json` finds the first balanced object or
array (string-aware, so braces inside strings don't confuse it). :func:`complete_json` validates the result with a
Pydantic model; on failure it shows the model its own output and the validation error once and asks for corrected
JSON only. A second failure raises ``llm_error``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from .base import ChatModel, ChatTurn, LLMError

T = TypeVar("T", bound=BaseModel)

_FENCE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)


def _balanced(text: str, start: int) -> str | None:
    opening = text[start]
    closing = "}" if opening == "{" else "]"
    depth = 0
    in_string = False
    escaped = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0:
                return text[start : i + 1] if ch == closing else None
    return None


def extract_json(text: str) -> Any:
    """The first JSON object or array in ``text`` (inside a code fence if there is one)."""
    candidates = [m.group(1) for m in _FENCE.finditer(text)] + [text]
    for candidate in candidates:
        candidate = candidate.strip()
        try:
            return json.loads(candidate)
        except ValueError:
            pass
        for match in re.finditer(r"[{\[]", candidate):
            block = _balanced(candidate, match.start())
            if block is None:
                continue
            try:
                return json.loads(block)
            except ValueError:
                continue
    raise ValueError("no JSON value found in the model output")


def _short_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        parts = []
        for err in exc.errors()[:6]:
            loc = ".".join(str(x) for x in err.get("loc", ()))
            parts.append(f"{loc or 'root'}: {err.get('msg')}")
        return "; ".join(parts)
    return str(exc)[:300]


async def complete_json(model: ChatModel, system: str, turns: Sequence[ChatTurn], schema: type[T]) -> T:
    """Ask ``model`` for JSON matching ``schema``; one repair round on invalid output."""
    raw = await model.complete(system, turns)
    try:
        return schema.model_validate(extract_json(raw))
    except (ValueError, ValidationError) as exc:
        problem = _short_error(exc)
    repair = [*turns, ChatTurn("assistant", raw[:12000]),
              ChatTurn("user", f"Your reply was not valid JSON for the required format ({problem}). Reply again with "
                               "only the corrected JSON value: no prose, no code fences.")]
    raw = await model.complete(system, repair)
    try:
        return schema.model_validate(extract_json(raw))
    except (ValueError, ValidationError) as exc:
        raise LLMError("llm_error", f"The model did not return valid structured output ({_short_error(exc)}).") from exc
