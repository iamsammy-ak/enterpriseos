"""Stage 9, the natural-language response, and the checker that keeps unsupported figures out of it.

The deterministic narration is assembled from the tools' own summaries, which are built only from computed values.
:func:`unsupported` is the checker used for model-written replies (and as a self-check for the deterministic
ones): every number and record id in a reply must appear in the result blocks or in the user's own request.
"""

from __future__ import annotations

import json
import re
from typing import Any

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_RECORD = re.compile(r"\b(?:INV|BILL|PO|PR|APR|EXP|LV|QUO|DEL)-\d{4}-\d{3,5}\b")


def _values(text: str) -> set[float]:
    out: set[float] = set()
    for token in _NUMBER.findall(text):
        cleaned = token.replace(",", "").rstrip(".")
        try:
            out.add(round(float(cleaned), 2))
        except ValueError:
            continue
    return out


def _walk(value: Any, numbers: set[float], strings: list[str]) -> None:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float)):
        numbers.add(round(abs(float(value)), 2))
    elif isinstance(value, str):
        strings.append(value)
        numbers.update(_values(value))
    elif isinstance(value, dict):
        for item in value.values():
            _walk(item, numbers, strings)
    elif isinstance(value, (list, tuple)):
        numbers.add(float(len(value)))
        for item in value:
            _walk(item, numbers, strings)


def unsupported(reply: str, blocks: list[dict[str, Any]], request_text: str = "") -> list[str]:
    """Numbers and record ids in ``reply`` that are found neither in the result blocks nor in the request."""
    numbers: set[float] = set()
    strings: list[str] = []
    _walk(blocks, numbers, strings)
    numbers.update(_values(request_text))
    known_text = " ".join(strings) + " " + request_text + " " + json.dumps(blocks, default=str)
    problems = [number for number in _RECORD.findall(reply) if number not in known_text]
    for token in _NUMBER.findall(_RECORD.sub(" ", reply)):
        cleaned = token.replace(",", "").rstrip(".")
        try:
            value = round(float(cleaned), 2)
        except ValueError:
            continue
        if not any(abs(value - known) < 0.011 for known in numbers):
            problems.append(token)
    return problems


def join_summaries(parts: list[str]) -> str:
    """One reply from the summaries of several tools (multi-part requests)."""
    parts = [p.strip() for p in parts if p and p.strip()]
    if len(parts) <= 1:
        return parts[0] if parts else ""
    return "\n\n".join(f"{i}. {text}" for i, text in enumerate(parts, start=1))


def not_understood(suggestions: list[str]) -> str:
    text = ("I could not map that request to a capability I have, so I have not done anything. I work from "
            "EnterpriseOS records with typed tools and do not guess.")
    if suggestions:
        text += " Closest things I can do: " + "; ".join(f"\"{s}\"" for s in suggestions) + "."
    return text


def denied(tool_title: str, permission: str, role: str, hint: str | None = None) -> str:
    text = (f"I cannot do that for you: \"{tool_title}\" needs the permission {permission}, which your role "
            f"({role.replace('_', ' ')}) does not have. I act with your permissions, so I have not read or changed "
            "anything. The refusal is recorded in the audit log.")
    return text + (f" {hint}" if hint else "")
