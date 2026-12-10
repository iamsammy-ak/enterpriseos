"""The optional model path: a connected language model plans and phrases; it never executes and never sees more
than the signed-in user may see.

* **Planning.** The model receives the request, the page context, the names the deterministic extractor recognised
  and the catalogue of tools *the user is permitted to use*. It must answer with a JSON plan, which is validated
  against the tool registry and each tool's argument model (one repair round). Tools then run deterministically
  through the service layer exactly as on the deterministic path, with the same confirmations and approvals.
* **Phrasing.** The model writes the reply from the tool results. A checker rejects any reply containing a number
  or record id that is not in those results; the deterministic narration is used instead.
* **Failure.** Any model error falls back to the deterministic engine, and the reply says so.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from ..llm.base import ChatModel, ChatTurn, LLMError
from ..llm.jsonout import complete_json
from ..llm.registry import run_async
from ..permissions import Principal
from .entities import Entities, Lexicon
from .narrate import unsupported
from .schemas import Tool, ToolContext

MAX_RESULT_CHARS = 9000


class PlanStep(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)


class ModelPlan(BaseModel):
    """What the model must return."""

    steps: list[PlanStep] = Field(default_factory=list, max_length=3)
    question: str | None = Field(None, description="A clarifying question when a required detail is missing")
    cannot: str | None = Field(None, description="Set when no permitted tool fits the request")


def _catalogue(tools: list[Tool]) -> str:
    lines = []
    for tool in tools:
        fields = []
        for name, info in tool.args_model.model_fields.items():
            kind = str(info.annotation).replace("typing.", "").replace("<class '", "").replace("'>", "")
            fields.append(f"{name}{'' if info.is_required() else '?'}: {kind}"
                          + (f" ({info.description})" if info.description else ""))
        lines.append(f"- {tool.name} [{tool.risk}]: {tool.description} Arguments: {'; '.join(fields) or 'none'}")
    return "\n".join(lines)


def system_prompt(p: Principal, tools: list[Tool], today: str) -> str:
    return (
        "You plan requests for EnterpriseOS, an ERP. You do not answer from your own knowledge and you do not "
        "execute anything: you choose tools, and the system runs them with the user's permissions.\n"
        f"Today is {today}. The user is {p.name} ({p.role.replace('_', ' ')}"
        f"{', ' + p.department if p.department else ''}).\n"
        "Reply with one JSON object and nothing else: "
        '{"steps": [{"tool": "<tool name>", "args": {...}}], "question": null, "cannot": null}.\n'
        "Rules: use only the tools listed below; use at most three steps; use ids exactly as given under "
        "'Recognised records'; never invent ids, numbers or amounts; if a required argument is missing set "
        "\"question\" and leave steps empty; if no tool fits set \"cannot\" to a short reason.\n"
        "Period keys: this_month, last_month, this_quarter, last_quarter, ytd, last_12_months, YYYY-MM, YYYY-Qn.\n"
        f"Tools this user is permitted to use:\n{_catalogue(tools)}")


def _context(text: str, entities: Entities, page: dict[str, Any]) -> str:
    known = []
    for label, values in (("department", entities.departments), ("employee", entities.employees),
                          ("supplier", entities.suppliers), ("customer", entities.customers),
                          ("project", entities.projects)):
        known += [f"{label} {v['name']} = {v['id']}" for v in values]
    known += [f"catalogue item {item['name']} = {item['id']}" + (f" (quantity {q:g})" if q else "")
              for item, q in entities.item_quantities]
    known += [f"{kind} number {number}" for kind, number in entities.records]
    known += [f"attached file: {a.get('kind')} {a.get('batch_id') or a.get('document_id')}"
              for a in entities.attachments]
    lines = [f"Request: {text}"]
    if page.get("module"):
        lines.append(f"The user is on the {page['module']} page"
                     + (f", looking at {page.get('record_type')} {page.get('record_id')}" if page.get("record_id")
                        else "") + ".")
    lines.append("Recognised records: " + ("; ".join(known) if known else "none"))
    return "\n".join(lines)


def plan(model: ChatModel, ctx: ToolContext, tools: list[Tool], entities: Entities) -> ModelPlan:
    """Ask the model for a plan and validate it against the permitted tools. Raises ``LLMError`` on failure."""
    by_name = {t.name: t for t in tools}
    system = system_prompt(ctx.p, tools, ctx.today.isoformat())
    turns = [ChatTurn("user", _context(ctx.text, entities, ctx.page))]
    result = run_async(complete_json(model, system, turns, ModelPlan))
    problem = _problem(result, by_name)
    if problem:
        turns += [ChatTurn("assistant", result.model_dump_json()),
                  ChatTurn("user", f"That plan cannot be used: {problem} Reply again with only the corrected JSON.")]
        result = run_async(complete_json(model, system, turns, ModelPlan))
        problem = _problem(result, by_name)
        if problem:
            raise LLMError("llm_error", f"The model's plan was not usable: {problem}")
    return result


def _problem(result: ModelPlan, by_name: dict[str, Tool]) -> str | None:
    for step in result.steps:
        tool = by_name.get(step.tool)
        if tool is None:
            return f"'{step.tool}' is not a tool this user is permitted to use."
        try:
            tool.args_model(**step.args)
        except ValidationError as exc:
            errors = exc.errors()
            if all(err["type"] == "missing" for err in errors):
                continue  # the orchestrator turns missing arguments into a clarifying question
            first = next(err for err in errors if err["type"] != "missing")
            return f"argument {'.'.join(str(x) for x in first.get('loc', ()))} of {step.tool}: {first.get('msg')}"
    return None


def resolve_names(lexicon: Lexicon, args: dict[str, Any]) -> dict[str, Any]:
    """Replace record names the model used where an id is expected (directory-level lookup only)."""
    tables = {"department_id": lexicon.departments, "supplier_id": lexicon.suppliers,
              "customer_id": lexicon.customers, "employee_id": lexicon.employees, "project_id": lexicon.projects,
              "item_id": lexicon.items}
    out = dict(args)
    for name, rows in tables.items():
        value = out.get(name)
        if isinstance(value, str) and value and not any(row["id"] == value for row in rows):
            match = next((row for row in rows if row["name"].lower() == value.lower()), None) or \
                next((row for row in rows if value.lower() in row["name"].lower()), None)
            if match:
                out[name] = match["id"]
    return out


def write_reply(model: ChatModel, request: str, blocks: list[dict[str, Any]], fallback: str) -> tuple[str, str]:
    """A model-written reply if it passes the checker, else ``fallback``. Returns ``(text, note)``."""
    facts = json.dumps(blocks, default=str)[:MAX_RESULT_CHARS]
    system = ("You phrase the result of an ERP operation for the user in two to four plain sentences. Use only "
              "facts, numbers and record numbers that appear in the RESULTS; never add or compute new figures; say "
              "plainly if something is awaiting confirmation or approval, was denied, or is simulated. No Markdown "
              "tables.")
    turns = [ChatTurn("user", f"REQUEST: {request}\n\nRESULTS (JSON):\n{facts}\n\nA correct summary for "
                              f"reference: {fallback}")]
    try:
        text = run_async(model.complete(system, turns)).strip()
    except LLMError as exc:
        return fallback, f"The model could not phrase the reply ({exc.message}); the deterministic text is shown."
    bad = unsupported(text, blocks, request + " " + fallback)
    if bad or not text:
        return fallback, ("The model's wording contained figures that are not in the results; the deterministic "
                          "text is shown instead.")
    return text, ""
