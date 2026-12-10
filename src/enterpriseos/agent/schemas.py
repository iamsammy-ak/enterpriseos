"""Types shared by the agent: tools, tool results and the structured result blocks the UI renders.

Result blocks (``type``):

``table`` typed columns, rows, optional totals, a link to the module page with the same filters ·
``kpis`` labelled figures · ``chart`` series for a chart · ``comparison`` items x criteria with a scored
recommendation · ``record`` one record's fields · ``report`` sections with Markdown and download links ·
``notice`` a short message with a tone · ``action_preview`` exact values of a write awaiting confirmation ·
``approval_status`` an approval request and its step chain · ``question`` a clarifying question with options.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from ..permissions import Principal

if TYPE_CHECKING:
    from ..core import Core

RISKS = ("read", "low", "medium", "high")
RUN_STATUSES = ("completed", "needs_input", "awaiting_confirmation", "awaiting_approval", "denied", "failed",
                "cancelled")
STAGES = [
    ("intent", "Intent recognition"), ("context", "Context retrieval"), ("permission", "Permission validation"),
    ("plan", "Action planning"), ("tools", "Tool selection"), ("execution", "Execution"),
    ("verification", "Result verification"), ("audit", "Audit logging"), ("response", "Natural-language response"),
]
MAX_ROWS = 50


@dataclass
class ToolContext:
    """What a tool gets: the service container and the signed-in user acting through the agent channel."""

    core: Core
    p: Principal
    today: date
    text: str = ""
    page: dict[str, Any] = field(default_factory=dict)
    attachments: list[dict[str, Any]] = field(default_factory=list)
    run_id: str = ""


@dataclass
class ToolResult:
    """What a tool returns. ``status`` says what really happened; ``summary`` contains only computed figures."""

    summary: str
    blocks: list[dict[str, Any]] = field(default_factory=list)
    #: executed | drafted | submitted_for_approval | auto_approved | simulated | not_connected | info
    status: str = "executed"
    data: dict[str, Any] = field(default_factory=dict)
    accessed: dict[str, int] = field(default_factory=dict)
    records: list[dict[str, Any]] = field(default_factory=list)
    approval: dict[str, Any] | None = None
    suggestions: list[str] = field(default_factory=list)
    checks: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Preview:
    """An action preview: the exact values that will be written if the user confirms."""

    title: str
    summary: str
    fields: list[dict[str, Any]]
    args: dict[str, Any]
    lines: dict[str, Any] | None = None
    approval: dict[str, Any] | None = None
    warnings: list[str] = field(default_factory=list)


Check = Callable[["Core", Principal], bool]
Executor = Callable[[ToolContext, Any], ToolResult]
Previewer = Callable[[ToolContext, Any], Preview]
Verifier = Callable[[ToolContext, Any, ToolResult], list[dict[str, Any]]]


@dataclass
class Tool:
    name: str
    module: str
    title: str
    description: str
    args_model: type[BaseModel]
    risk: str
    run: Executor
    #: Any one of these permissions lets the user call the tool (scopes are enforced again in the services).
    permissions: tuple[str, ...] = ()
    #: For department-scoped permissions the registry asks the owning service instead.
    allowed_if: Check | None = None
    plan: tuple[str, ...] = ()
    link: str = "/"
    examples: tuple[str, ...] = ()
    preview: Previewer | None = None
    verify: Verifier | None = None

    def permitted(self, core: Core, p: Principal) -> bool:
        if self.allowed_if is not None:
            return self.allowed_if(core, p)
        return not self.permissions or any(p.can(permission) for permission in self.permissions)

    def missing(self) -> str:
        return " or ".join(self.permissions) if self.permissions else self.name

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "module": self.module, "title": self.title, "description": self.description,
                "risk": self.risk, "permission": self.missing(), "link": self.link, "examples": list(self.examples),
                "arguments": _fields(self.args_model)}


def _fields(model: type[BaseModel]) -> list[dict[str, Any]]:
    out = []
    for name, info in model.model_fields.items():
        annotation = str(info.annotation).replace("typing.", "").replace("<class '", "").replace("'>", "")
        out.append({"name": name, "type": annotation, "required": info.is_required(),
                    "description": info.description or ""})
    return out


# ---------------------------------------------------------------------------------------------- block builders
def col(key: str, label: str, kind: str = "text") -> dict[str, str]:
    """A table column. ``kind``: text, number, currency, percent, date, status, days."""
    return {"key": key, "label": label, "type": kind}


def table(title: str, columns: list[dict[str, str]], rows: list[dict[str, Any]], *,
          totals: dict[str, Any] | None = None, link: str | None = None, total_rows: int | None = None,
          note: str | None = None) -> dict[str, Any]:
    keys = [c["key"] for c in columns]
    shown = [{k: row.get(k) for k in keys} for row in rows[:MAX_ROWS]]
    count = total_rows if total_rows is not None else len(rows)
    return {"type": "table", "title": title, "columns": columns, "rows": shown, "row_count": len(shown),
            "total_rows": count, "truncated": count > len(shown), "totals": totals, "link": link, "note": note}


def kpis(items: list[dict[str, Any]], title: str | None = None) -> dict[str, Any]:
    return {"type": "kpis", "title": title, "items": items}


def kpi(label: str, value: Any, fmt: str = "number", *, detail: str | None = None, tone: str | None = None) -> dict:
    """One figure. ``fmt``: number, currency, percent, text, days."""
    return {"label": label, "value": value, "format": fmt, "detail": detail, "tone": tone}


def chart(title: str, kind: str, x_key: str, series: list[dict[str, str]], data: list[dict[str, Any]]) -> dict:
    """``kind``: bar, line, area or stacked_bar; ``series`` items are ``{key, label, format}``."""
    return {"type": "chart", "title": title, "kind": kind, "x_key": x_key, "series": series, "data": data}


def notice(text: str, tone: str = "info", title: str | None = None, link: str | None = None) -> dict[str, Any]:
    """``tone``: info, success, warning, error, simulated, denied."""
    return {"type": "notice", "tone": tone, "title": title, "text": text, "link": link}


def record(title: str, record_type: str, record_id: str, fields: list[dict[str, Any]], *, number: str | None = None,
           status: str | None = None, link: str | None = None, simulated: bool = False) -> dict[str, Any]:
    return {"type": "record", "title": title, "record_type": record_type, "id": record_id, "number": number,
            "status": status, "fields": fields, "link": link, "simulated": simulated}


def fld(label: str, value: Any, fmt: str = "text") -> dict[str, Any]:
    return {"label": label, "value": value, "format": fmt}


def approval_block(request: dict[str, Any]) -> dict[str, Any]:
    return {"type": "approval_status", "request_id": request["id"], "number": request["number"],
            "status": request["status"], "title": request["title"], "amount": request.get("amount"),
            "policy_rule": request.get("policy_rule"), "auto_approved": request.get("auto_approved", False),
            "waiting_for": request.get("waiting_for", []), "waiting_for_role": request.get("waiting_for_role"),
            "steps": [{"position": s["position"], "role": s["role_name"], "approvers": s.get("approvers", []),
                       "status": s["status"], "escalated_from": s.get("escalated_from"),
                       "decided_by": s.get("decided_by_name"), "decided_at": s.get("decided_at"),
                       "comment": s.get("comment")} for s in request.get("steps", [])],
            "link": f"/approvals?request={request['id']}"}


def question(prompt: str, name: str, options: list[dict[str, Any]] | None = None, *, free_text: bool = True) -> dict:
    """A clarifying question. ``options`` are ``{label, value, description?}``; the answer fills ``name``."""
    return {"type": "question", "prompt": prompt, "field": name, "options": options or [], "free_text": free_text}


def report(title: str, sections: list[dict[str, Any]], markdown: str, downloads: list[dict[str, str]]) -> dict:
    return {"type": "report", "title": title, "markdown": markdown, "downloads": downloads,
            "sections": [{"heading": s["heading"], "text": s["text"],
                          "table": table(s["heading"], [col(k, h, _kind(k)) for k, h in s["columns"]], s["rows"])
                          if s["rows"] else None} for s in sections]}


def _kind(key: str) -> str:
    if key in ("current", "previous", "budget", "actual", "variance", "amount", "outstanding", "overdue"):
        return "currency"
    if key in ("change_pct", "used_pct"):
        return "percent"
    if key in ("count", "invoices", "value", "days_late", "oldest_days_overdue"):
        return "number"
    return "text"
