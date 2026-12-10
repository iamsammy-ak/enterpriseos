"""Planning helpers: argument validation, clarifying questions, slot filling and the risk-tier decision.

Stage 4 (action planning) turns the chosen tools into ordered, human-readable steps shown before anything runs.
Stage 5 (tool selection) validates the arguments; a missing required argument becomes a clarifying question with
selectable options instead of a guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from ..services.ledger import EXPENSE_CATEGORIES, category_label
from .entities import Entities
from .intents import _category, _invoice_ref
from .schemas import Tool, ToolContext, question

PROMPTS = {
    "item_id": "Which item do you need?",
    "quantity": "How many do you need?",
    "amount": "What is the amount in EUR?",
    "description": "What is it for? A short description is enough.",
    "start_date": "Which dates? For example: 3 March to 7 March.",
    "number": "Which record? Give me its number.",
    "reference": "Which request? Give me its number (for example APR-2026-0012 or PO-2026-0071).",
    "decision": "Approve or reject?",
    "employee_id": "Which employee? Type the name.",
    "supplier_id": "Which supplier?",
    "customer_id": "Which customer?",
    "department_id": "Which department?",
    "category": "Which category?",
    "type": "Is this a customer invoice (receivable) or a supplier invoice (payable)?",
    "counterparty": "Who is the customer or supplier?",
    "title": "What should the task be called?",
    "workflow": "Which workflow?",
    "question": "What would you like to know?",
    "q": "What should I search for?",
    "batch_id": "Attach the CSV or Excel file you want to import.",
    "document_id": "Attach the document you want me to read.",
    "action": "Should I post (send) or void the invoice?",
}
SPECIFIC_PROMPTS = {
    ("procurement.submit_requisition", "number"): "Which requisition should I submit? Give me its number.",
    ("procurement.issue_purchase_order", "number"): "Which purchase order should I issue? Give me its number.",
    ("finance.record_payment", "number"): "Which invoice is the payment for? Give me its number.",
    ("finance.update_invoice_status", "number"): "Which invoice? Give me its number.",
    ("procurement.create_purchase_order", "item_id"): "What should the purchase order be for? Name the item and "
                                                      "quantity, or a quotation or requisition number.",
}


@dataclass
class Step:
    """One tool the agent intends to call."""

    tool: Tool
    args: dict[str, Any]
    text: str
    confidence: float = 1.0
    entities: Entities | None = None
    validated: Any = None
    missing: list[str] = field(default_factory=list)
    problem: str | None = None


def validate(step: Step) -> None:
    """Validate ``step.args`` against the tool's model; record missing fields or the validation problem."""
    try:
        step.validated = step.tool.args_model(**{k: v for k, v in step.args.items() if v is not None})
        step.missing, step.problem = [], None
    except ValidationError as exc:
        missing = [str(err["loc"][0]) for err in exc.errors() if err["type"] == "missing" and err.get("loc")]
        step.missing = missing
        if not missing:
            first = exc.errors()[0]
            name = ".".join(str(x) for x in first.get("loc", ()))
            step.problem = f"The value for {name} is not valid: {first.get('msg')}."
    if step.tool.name == "procurement.create_purchase_order" and step.validated is not None:
        args = step.validated
        if not (args.item_id or args.quotation_id or args.requisition_id):
            step.missing = ["item_id"]
        elif args.item_id and not args.quantity and not args.quotation_id:
            step.missing = ["quantity"]


def options_for(ctx: ToolContext, tool: Tool, name: str) -> list[dict[str, Any]]:
    """Selectable answers for a clarifying question, limited to what the caller may see."""
    db, company = ctx.core.db, ctx.p.company_id
    if name == "item_id":
        return [{"label": r["name"], "value": r["id"], "description": f"EUR {r['typical_price']:,.2f} per {r['unit']}"}
                for r in db.all("SELECT id, name, typical_price, unit FROM catalog_items WHERE company_id = ? "
                                "ORDER BY name", (company,))]
    if name == "department_id":
        return [{"label": r["name"], "value": r["id"]} for r in db.all(
            "SELECT id, name FROM departments WHERE company_id = ? ORDER BY name", (company,))]
    if name == "supplier_id" and ctx.core.procurement.reads_all(ctx.p):
        return [{"label": r["name"], "value": r["id"]} for r in db.all(
            "SELECT id, name FROM suppliers WHERE company_id = ? ORDER BY preferred DESC, name LIMIT 12",
            (company,))]
    if name == "category":
        return [{"label": category_label(c), "value": c} for c in EXPENSE_CATEGORIES]
    if name == "decision":
        return [{"label": "Approve", "value": "approve"}, {"label": "Reject", "value": "reject"}]
    if name == "type":
        return [{"label": "Customer invoice (receivable)", "value": "AR"},
                {"label": "Supplier invoice (payable)", "value": "AP"}]
    if name == "action":
        return [{"label": "Post (send)", "value": "send"}, {"label": "Void", "value": "void"}]
    if name == "reference" and tool.name == "approvals.decide":
        queue = ctx.core.approvals.list(ctx.p, scope="to_decide", page_size=8)["items"]
        return [{"label": f"{r['number']} {r['title']}", "value": r["number"]} for r in queue]
    if name == "number" and tool.name == "procurement.submit_requisition":
        drafts = ctx.core.procurement.list_requisitions(ctx.p, status="draft", mine=True, page_size=8)["items"]
        return [{"label": f"{r['number']} {r['title']}", "value": r["number"]} for r in drafts]
    if name == "workflow":
        return [{"label": w["name"], "value": w["id"]} for w in ctx.core.workflows.list(ctx.p)]
    return []


def ask(ctx: ToolContext, step: Step) -> dict[str, Any]:
    """The clarifying question for the first missing argument of ``step``."""
    name = step.missing[0]
    info = step.tool.args_model.model_fields.get(name)
    prompt = SPECIFIC_PROMPTS.get((step.tool.name, name)) or PROMPTS.get(name) or (
        f"I need one more detail: {info.description or name.replace('_', ' ')}." if info else f"Please give {name}.")
    options = options_for(ctx, step.tool, name)
    return question(prompt, name, options, free_text=name not in ("decision", "type", "action"))


def fill(step: Step, name: str, text: str, e: Entities, options: list[dict[str, Any]],
         value: Any = None) -> dict[str, Any]:
    """Arguments that the user's answer ``text`` (or an explicit ``value``) supplies for the question on ``name``."""
    if value is not None:
        return {name: value}
    answer = text.strip().strip(".")
    low = answer.lower()
    for option in options:
        if low in (str(option["value"]).lower(), str(option["label"]).lower()):
            return {name: option["value"]}
    for option in options:
        if len(low) >= 3 and (low in str(option["label"]).lower() or str(option["label"]).lower() in low):
            return {name: option["value"]}
    updates: dict[str, Any] = {}
    if e.item_quantities:
        item, quantity = e.item_quantities[0]
        if name == "item_id" or "item_id" in step.tool.args_model.model_fields and not step.args.get("item_id"):
            updates["item_id"] = item["id"]
        if quantity and "quantity" in step.tool.args_model.model_fields and not step.args.get("quantity"):
            updates["quantity"] = quantity
    if name in ("quantity", "amount", "new_salary") and name not in updates:
        number = (e.amounts or e.numbers or [None])[0]
        if number is not None:
            updates[name] = number
    elif name == "start_date" and e.dates:
        updates["start_date"] = e.dates[0].isoformat()
        if len(e.dates) > 1 and e.dates[1] >= e.dates[0]:
            updates["end_date"] = e.dates[1].isoformat()
    elif name in ("date", "due_date") and e.dates:
        updates[name] = e.dates[0].isoformat()
    elif name in ("number", "reference"):
        reference = e.record() or _invoice_ref(e) or (answer.upper() if re.fullmatch(r"[A-Za-z0-9-]{4,20}", answer)
                                                      else None)
        if reference:
            updates[name] = reference
    elif name == "quotation_id" and e.record("quotation"):
        updates[name] = e.record("quotation")
    elif name in ("employee_id", "supplier_id", "customer_id", "department_id", "project_id"):
        kind = {"employee_id": "employees", "supplier_id": "suppliers", "customer_id": "customers",
                "department_id": "departments", "project_id": "projects"}[name]
        first = e.first(kind)
        if first:
            updates[name] = first["id"]
    elif name == "counterparty":
        first = e.first("suppliers") or e.first("customers")
        updates[name] = first["name"] if first else answer
    elif name == "category":
        category = _category(e.norm)
        if category != "other" or low == "other":
            updates[name] = category
    elif name == "decision":
        if re.search(r"\b(approve|yes|ok|accept)\b", low):
            updates[name] = "approve"
        elif re.search(r"\b(reject|no|decline|deny)\b", low):
            updates[name] = "reject"
    elif name == "type":
        if re.search(r"\b(ar|customer|receivable)\b", low):
            updates[name] = "AR"
        elif re.search(r"\b(ap|supplier|payable|vendor)\b", low):
            updates[name] = "AP"
    elif name == "action":
        if re.search(r"\b(send|post)\b", low):
            updates[name] = "send"
        elif "void" in low:
            updates[name] = "void"
    elif name in ("description", "title", "question", "q", "comment", "justification", "workflow") and answer:
        updates[name] = answer[:300]
    return updates


def mode_for(risk: str, autonomy: dict[str, Any]) -> str:
    """``run`` or ``preview`` for a risk tier under the company's autonomy settings."""
    if risk == "read":
        return "run"
    if risk == "low":
        return "run" if autonomy.get("low", "auto") == "auto" else "preview"
    if risk == "medium":
        return "run" if autonomy.get("medium", "confirm") == "auto" else "preview"
    return "preview"  # high: always a confirmation, and the approval chain inside the services


def plan_steps(steps: list[Step], autonomy: dict[str, Any]) -> list[dict[str, Any]]:
    """The ordered, human-readable action plan shown before execution."""
    out: list[dict[str, Any]] = []
    for step in steps:
        lines = list(step.tool.plan) or [f"Use the tool \"{step.tool.title}\"."]
        if mode_for(step.tool.risk, autonomy) == "preview" and not any("confirmation" in line.lower()
                                                                      for line in lines):
            lines.insert(max(0, len(lines) - 1), "Show you exactly what would be written and wait for your "
                                                 "confirmation.")
        for line in lines:
            out.append({"n": len(out) + 1, "text": line, "tool": step.tool.name})
    return out
