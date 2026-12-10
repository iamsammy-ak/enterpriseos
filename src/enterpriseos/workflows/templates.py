"""The seven workflow templates from the product brief, as node graphs.

A graph is ``{"nodes": [...], "edges": [...]}``. Node types: ``trigger`` (exactly one), ``action``, ``condition``,
``approval`` and ``end``. An edge leaving a condition carries ``"condition": "true" | "false"``.
"""

from __future__ import annotations

from typing import Any

EVENT_LABELS = {
    "invoice.created": "A supplier invoice is received", "employee.hired": "An employee is hired",
    "requisition.submitted": "A requisition is submitted", "expense.submitted": "An expense is submitted",
    "leave.requested": "Leave is requested", None: "Run manually",
}
# event -> (subject type, key in the event payload)
EVENT_SUBJECTS = {
    "invoice.created": ("invoice", "invoice_id"), "employee.hired": ("employee", "employee_id"),
    "requisition.submitted": ("purchase_requisition", "requisition_id"),
    "expense.submitted": ("expense", "expense_id"), "leave.requested": ("leave_request", "leave_request_id"),
}


def _graph(subject: str | None, event: str | None, steps: list[dict[str, Any]],
           branches: list[tuple[str, str, str]] | None = None) -> dict[str, Any]:
    """A left-to-right chain: trigger -> steps -> end, plus optional (source, target, condition) branch edges."""
    nodes: list[dict[str, Any]] = [{"id": "trigger", "type": "trigger", "label": EVENT_LABELS[event],
                                    "event": event, "subject": subject, "position": {"x": 40, "y": 120}}]
    for index, step in enumerate(steps, start=1):
        y = step.pop("y", 120)
        nodes.append({"config": {}, **step, "position": {"x": 40 + index * 230, "y": y}})
    nodes.append({"id": "end", "type": "end", "label": "Done",
                  "position": {"x": 40 + (len(steps) + 1) * 230, "y": 120}})
    skip = {source for source, _, _ in (branches or [])}
    edges = []
    for a, b in zip(nodes, nodes[1:], strict=False):
        if a["id"] in skip:
            continue
        edges.append({"id": f"{a['id']}-{b['id']}", "source": a["id"], "target": b["id"]})
    for source, target, condition in branches or []:
        edges.append({"id": f"{source}-{target}-{condition}", "source": source, "target": target,
                      "condition": condition})
    return {"nodes": nodes, "edges": edges}


TEMPLATES: list[dict[str, Any]] = [
    {"key": "invoice_processing", "name": "Invoice processing", "category": "finance",
     "trigger_event": "invoice.created", "active": True,
     "description": "Invoice received, extract information, validate invoice, match purchase order, request "
                    "approval, update finance records.",
     "graph": _graph("invoice", "invoice.created", [
         {"id": "extract", "type": "action", "label": "Extract information", "action": "invoice.extract"},
         {"id": "validate", "type": "action", "label": "Validate invoice", "action": "invoice.validate"},
         {"id": "match", "type": "action", "label": "Match purchase order", "action": "invoice.match_po"},
         {"id": "approve", "type": "approval", "label": "Request approval", "action": "approval.invoice_posting"},
         {"id": "post", "type": "action", "label": "Update finance records", "action": "finance.post_invoice"},
         {"id": "notify", "type": "action", "label": "Notify Finance", "action": "notify.role",
          "config": {"role": "finance_manager", "title": "Supplier invoice posted by workflow"}}])},
    {"key": "employee_onboarding", "name": "Employee onboarding", "category": "hr",
     "trigger_event": "employee.hired", "active": True,
     "description": "When an employee is hired: create the onboarding checklist, tell the manager, ask IT to "
                    "prepare equipment and accounts.",
     "graph": _graph("employee", "employee.hired", [
         {"id": "tasks", "type": "action", "label": "Create onboarding tasks", "action": "hr.create_onboarding_tasks"},
         {"id": "manager", "type": "action", "label": "Notify the manager", "action": "hr.notify_manager"},
         {"id": "it", "type": "action", "label": "Ask IT for equipment and accounts", "action": "notify.role",
          "config": {"role": "administrator", "title": "Prepare laptop and accounts for a new joiner"}}])},
    {"key": "purchase_approval", "name": "Purchase approval", "category": "procurement",
     "trigger_event": "requisition.submitted", "active": True,
     "description": "When a requisition is submitted: check the department budget, wait for the approval the "
                    "policy requires, tell the requester.",
     "graph": _graph("purchase_requisition", "requisition.submitted", [
         {"id": "budget", "type": "action", "label": "Check department budget", "action": "procurement.check_budget"},
         {"id": "approve", "type": "approval", "label": "Approval per policy", "action": "approval.subject"},
         {"id": "notify", "type": "action", "label": "Notify the requester", "action": "notify.requester"}])},
    {"key": "expense_approval", "name": "Expense approval", "category": "finance",
     "trigger_event": "expense.submitted", "active": True,
     "description": "When an expense is submitted: check it against the expense policy, wait for approval, tell "
                    "the employee.",
     "graph": _graph("expense", "expense.submitted", [
         {"id": "policy", "type": "action", "label": "Check expense policy", "action": "expense.check_policy"},
         {"id": "approve", "type": "approval", "label": "Approval per policy", "action": "approval.subject"},
         {"id": "notify", "type": "action", "label": "Notify the employee", "action": "notify.requester"}])},
    {"key": "monthly_financial_reporting", "name": "Monthly financial reporting", "category": "finance",
     "trigger_event": None, "active": True,
     "description": "Generate last month's financial report, store it in Documents, tell the executives and send "
                    "an event to connected systems.",
     "graph": _graph(None, None, [
         {"id": "report", "type": "action", "label": "Generate financial report", "action": "finance.generate_report",
          "config": {"period": "last_month"}},
         {"id": "notify", "type": "action", "label": "Notify executives", "action": "notify.role",
          "config": {"role": "executive", "title": "The monthly financial report is ready"}},
         {"id": "webhook", "type": "action", "label": "Send event to connected systems", "action": "webhook.send"}])},
    {"key": "supplier_evaluation", "name": "Supplier evaluation", "category": "procurement",
     "trigger_event": None, "active": True,
     "description": "Evaluate a supplier from delivery and quality data; if the score is below 70, ask "
                    "Procurement to review the supplier.",
     "graph": _graph("supplier", None, [
         {"id": "evaluate", "type": "action", "label": "Evaluate deliveries and quality",
          "action": "procurement.evaluate_supplier"},
         {"id": "check", "type": "condition", "label": "Score below 70?",
          "config": {"field": "score", "op": "<", "value": 70}},
         {"id": "review", "type": "action", "label": "Ask Procurement to review", "action": "notify.role", "y": 240,
          "config": {"role": "procurement_manager", "title": "Supplier review needed"}}],
         branches=[("check", "review", "true"), ("check", "end", "false")])},
    {"key": "leave_management", "name": "Employee leave management", "category": "hr",
     "trigger_event": "leave.requested", "active": True,
     "description": "When leave is requested: check the balance and team coverage, wait for the manager's "
                    "approval, tell the employee.",
     "graph": _graph("leave_request", "leave.requested", [
         {"id": "check", "type": "action", "label": "Check balance and team coverage", "action": "leave.check"},
         {"id": "approve", "type": "approval", "label": "Manager approval", "action": "approval.subject"},
         {"id": "notify", "type": "action", "label": "Notify the employee", "action": "notify.requester"}])},
]
BY_KEY = {template["key"]: template for template in TEMPLATES}
