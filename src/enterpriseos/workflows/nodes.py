"""Node executors: every workflow action is a call into the service layer as the run's principal.

Because the actions call the same services as the UI and the agent, a workflow is bound by the same permissions
and approval rules; an ``approval`` node can only *request* or *wait for* an approval, never grant one.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

from ..errors import DomainError
from ..permissions import Principal
from ..services import reports
from ..util import fmt_eur

if TYPE_CHECKING:
    from ..core import Core

GOODS = ("hardware", "components", "office", "logistics")


class WorkflowError(DomainError):
    """A step could not be completed; the run fails with this message."""

    code = "workflow_step_failed"


@dataclass
class StepContext:
    core: Core
    p: Principal
    subject_type: str | None
    subject_id: str | None
    context: dict[str, Any]
    config: dict[str, Any] = field(default_factory=dict)

    def need(self, kind: str) -> str:
        if self.subject_type != kind or not self.subject_id:
            raise WorkflowError(f"This step needs a {kind.replace('_', ' ')} to work on; the run has "
                                f"{'none' if not self.subject_type else 'a ' + self.subject_type.replace('_', ' ')}.")
        return self.subject_id


Executor = Callable[[StepContext], dict[str, Any]]
# key -> (label, description, node type, subject it needs, executor)
ACTIONS: dict[str, tuple[str, str, str, str | None, Executor]] = {}


def action(key: str, label: str, description: str, *, kind: str = "action",
           subject: str | None = None) -> Callable[[Executor], Executor]:
    def wrap(fn: Executor) -> Executor:
        ACTIONS[key] = (label, description, kind, subject, fn)
        return fn

    return wrap


# ---------------------------------------------------------------------------------------------- invoices
@action("invoice.extract", "Extract information", "Read supplier, number, dates and amounts of the invoice.",
        subject="invoice")
def invoice_extract(ctx: StepContext) -> dict[str, Any]:
    invoice = ctx.core.finance.get_invoice(ctx.p, ctx.need("invoice"))
    return {"invoice_number": invoice["number"], "supplier": invoice["counterparty"], "net": invoice["net"],
            "vat": invoice["vat"], "total": invoice["total"], "amount": invoice["total"],
            "issue_date": invoice["issue_date"], "due_date": invoice["due_date"], "status": invoice["status"],
            "summary": f"{invoice['number']} from {invoice['counterparty']}: {fmt_eur(invoice['total'])}."}


@action("invoice.validate", "Validate invoice", "Check supplier, number, arithmetic, dates and duplicates.",
        subject="invoice")
def invoice_validate(ctx: StepContext) -> dict[str, Any]:
    invoice = ctx.core.finance.get_invoice(ctx.p, ctx.need("invoice"))
    problems = []
    if invoice["type"] != "AP":
        problems.append("it is not a supplier invoice")
    if not invoice["supplier_id"]:
        problems.append(f"the supplier '{invoice['counterparty']}' is not in the supplier directory")
    if abs(invoice["net"] + invoice["vat"] - invoice["total"]) > 0.02:
        problems.append("net plus VAT does not equal the total")
    if invoice["due_date"] < invoice["issue_date"]:
        problems.append("the due date is before the invoice date")
    duplicate = ctx.core.db.scalar(
        "SELECT COUNT(*) FROM invoices WHERE company_id = ? AND type = 'AP' AND number = ? AND id <> ? "
        "AND COALESCE(supplier_id, counterparty) = ? AND status <> 'void'",
        (ctx.p.company_id, invoice["number"], invoice["id"], invoice["supplier_id"] or invoice["counterparty"]), 0)
    if duplicate:
        problems.append("another invoice with this number exists for the supplier")
    if problems:
        raise WorkflowError(f"Validation failed for {invoice['number']}: " + "; ".join(problems) + ".")
    return {"valid": True, "summary": f"{invoice['number']} passed validation."}


@action("invoice.match_po", "Match purchase order", "Three-way match: invoice against purchase order and "
                                                   "delivery.", subject="invoice")
def invoice_match(ctx: StepContext) -> dict[str, Any]:
    core, db = ctx.core, ctx.core.db
    invoice = core.finance.get_invoice(ctx.p, ctx.need("invoice"))
    order = None
    if invoice["po_id"]:
        order = db.one("SELECT * FROM purchase_orders WHERE id = ?", (invoice["po_id"],))
    if order is None and invoice["supplier_id"]:
        candidates = db.all(
            "SELECT * FROM purchase_orders WHERE company_id = ? AND supplier_id = ? AND status IN ('issued', "
            "'partially_received', 'received') ORDER BY order_date DESC", (ctx.p.company_id, invoice["supplier_id"]))
        for candidate in candidates:
            share = invoice["net"] / candidate["net"] if candidate["net"] else 0
            billed = float(db.scalar("SELECT COALESCE(SUM(net), 0) FROM invoices WHERE po_id = ? AND status <> "
                                     "'void'", (candidate["id"],), 0))
            fits = billed + invoice["net"] <= candidate["net"] * 1.02
            if fits and (abs(share - 1) <= 0.02 or abs(share - 0.5) <= 0.02):
                order = candidate
                break
    if order is None:
        raise WorkflowError(f"No matching purchase order for invoice {invoice['number']} from "
                            f"{invoice['counterparty']}.")
    if order["status"] not in ("issued", "partially_received", "received"):
        raise WorkflowError(f"{order['number']} is {order['status'].replace('_', ' ')}; an invoice can only be "
                            "matched to an issued purchase order.")
    if invoice["net"] > order["net"] * 1.02:
        raise WorkflowError(f"Invoice {invoice['number']} ({fmt_eur(invoice['net'])}) exceeds {order['number']} "
                            f"({fmt_eur(order['net'])}) by more than the 2% tolerance.")
    billed = float(db.scalar("SELECT COALESCE(SUM(net), 0) FROM invoices WHERE po_id = ? AND id <> ? AND status <> "
                             "'void'", (order["id"], invoice["id"]), 0))
    if billed + invoice["net"] > order["net"] * 1.02:
        raise WorkflowError(f"{order['number']} ({fmt_eur(order['net'])}) already has invoices for "
                            f"{fmt_eur(billed)}; {invoice['number']} would bill more than was ordered.")
    received = int(db.scalar("SELECT COUNT(*) FROM deliveries WHERE po_id = ? AND actual_date IS NOT NULL",
                             (order["id"],), 0))
    if (order["category"] or "") in GOODS and not received:
        raise WorkflowError(f"Goods for {order['number']} have not been received yet; the invoice cannot be "
                            "matched.")
    if not invoice["po_id"]:
        core.finance.link_purchase_order(ctx.p, invoice["id"], order["id"])
    return {"po_number": order["number"], "po_net": order["net"], "deliveries_received": received,
            "summary": f"Matched to {order['number']} ({fmt_eur(order['net'])}); "
                       f"{received} delivery record(s) received."}


@action("approval.invoice_posting", "Request approval", "Ask Finance to approve posting the invoice; the run "
                                                        "waits for the decision.", kind="approval",
        subject="invoice")
def approval_invoice(ctx: StepContext) -> dict[str, Any]:
    request = ctx.core.finance.request_posting(ctx.p, ctx.need("invoice"))
    return {"approval_request_id": request["id"], "approval_number": request["number"],
            "approval_status": request["status"]}


@action("finance.post_invoice", "Update finance records", "Post the approved invoice to the ledger.",
        subject="invoice")
def post_invoice(ctx: StepContext) -> dict[str, Any]:
    finance = ctx.core.finance
    invoice = finance.get_invoice(ctx.p, ctx.need("invoice"))
    if invoice["base_status"] == "draft":
        if not ctx.core.approvals.is_approved(ctx.p.company_id, "invoice", invoice["id"]):
            raise WorkflowError(f"{invoice['number']} has no approved posting request; it stays a draft.")
        invoice = finance.send_invoice(ctx.p, invoice["id"])
    entries = int(ctx.core.db.scalar("SELECT COUNT(*) FROM ledger_entries WHERE source_type = 'invoice' "
                                     "AND source_id = ?", (invoice["id"],), 0))
    if not entries:
        raise WorkflowError(f"{invoice['number']} has no ledger entries after posting.")
    return {"status": invoice["base_status"], "ledger_entries": entries,
            "summary": f"{invoice['number']} is posted: {entries} ledger entries."}


# ---------------------------------------------------------------------------------------------- HR
@action("hr.create_onboarding_tasks", "Create onboarding tasks", "Create the standard onboarding checklist.",
        subject="employee")
def onboarding_tasks(ctx: StepContext) -> dict[str, Any]:
    result = ctx.core.hr.create_onboarding_tasks(ctx.p, ctx.need("employee"), source="workflow")
    return {"tasks_created": result["created"], "employee": result["employee"], "summary": result["message"]}


@action("hr.notify_manager", "Notify the manager", "Tell the new joiner's manager (or HR if the manager has no "
                                                   "account).", subject="employee")
def notify_manager(ctx: StepContext) -> dict[str, Any]:
    db = ctx.core.db
    person = db.one("SELECT e.name, e.hire_date, e.manager_id, m.name AS manager FROM employees e LEFT JOIN "
                    "employees m ON m.id = e.manager_id WHERE e.id = ? AND e.company_id = ?",
                    (ctx.need("employee"), ctx.p.company_id))
    if person is None:
        raise WorkflowError("The employee no longer exists.")
    user = db.scalar("SELECT user_id FROM memberships WHERE company_id = ? AND employee_id = ?",
                     (ctx.p.company_id, person["manager_id"] or ""))
    title = f"{person['name']} joins on {person['hire_date']}"
    body = "The onboarding checklist has been created."
    if user:
        ctx.core.notifications.push(ctx.p.company_id, user, kind="workflow", title=title, body=body,
                                    link="/hr/onboarding", source="workflow")
        return {"notified": person["manager"], "summary": f"Notified {person['manager']}."}
    ctx.core.notifications.push_role(ctx.p.company_id, "hr_manager", kind="workflow", title=title, body=body,
                                     link="/hr/onboarding", source="workflow")
    return {"notified": "HR Manager", "summary": "The manager has no account; notified the HR Manager instead."}


@action("leave.check", "Check balance and team coverage", "Check the leave balance and who else is away.",
        subject="leave_request")
def leave_check(ctx: StepContext) -> dict[str, Any]:
    core = ctx.core
    leave = core.hr.get_leave(ctx.p, ctx.need("leave_request"))
    balance = core.hr._balance(ctx.p.company_id, leave["employee_id"], int(leave["start_date"][:4]))
    overlapping = int(core.db.scalar(
        "SELECT COUNT(DISTINCT l.employee_id) FROM leave_requests l JOIN employees e ON e.id = l.employee_id "
        "WHERE l.company_id = ? AND e.department_id = ? AND l.status = 'approved' AND l.employee_id <> ? "
        "AND l.start_date <= ? AND l.end_date >= ?",
        (ctx.p.company_id, leave["department_id"], leave["employee_id"], leave["end_date"], leave["start_date"]),
        0))
    if leave["leave_type"] == "annual" and balance["remaining"] < 0:
        raise WorkflowError(f"{leave['employee']} does not have enough annual leave for {leave['number']}.")
    return {"remaining_days": balance["remaining"], "colleagues_away": overlapping, "days": leave["days"],
            "summary": f"{leave['employee']}: {balance['remaining']:g} days remain; {overlapping} colleague(s) in "
                       "the department are away in that period."}


# ---------------------------------------------------------------------------------------------- procurement
@action("procurement.check_budget", "Check department budget", "Compare the requisition with what is left of the "
                                                               "department's budget this quarter.",
        subject="purchase_requisition")
def check_budget(ctx: StepContext) -> dict[str, Any]:
    core = ctx.core
    req = core.procurement.get_requisition(ctx.p, ctx.need("purchase_requisition"))
    today = core.clock.today()
    quarter = (today.month - 1) // 3 + 1
    row = core.db.one("SELECT COALESCE(SUM(amount), 0) AS budget FROM budgets WHERE company_id = ? "
                      "AND department_id = ? AND fiscal_year = ? AND quarter = ?",
                      (ctx.p.company_id, req["department_id"], today.year, quarter)) or {"budget": 0}
    start = date(today.year, 3 * (quarter - 1) + 1, 1)
    spent = sum(v for (dept, _), v in core.finance.actuals(ctx.p.company_id, start, today).items()
                if dept == req["department_id"])
    remaining = round(row["budget"] - spent, 2)
    within = req["total"] <= remaining
    return {"amount": req["total"], "budget_remaining": remaining, "within_budget": within,
            "summary": f"{req['number']} ({fmt_eur(req['total'])}) is {'within' if within else 'above'} the "
                       f"department's remaining quarterly budget of {fmt_eur(remaining)}."}


@action("procurement.evaluate_supplier", "Evaluate supplier", "Score a supplier from deliveries and quality "
                                                              "data.", subject="supplier")
def evaluate_supplier(ctx: StepContext) -> dict[str, Any]:
    supplier = ctx.core.procurement.get_supplier(ctx.p, ctx.need("supplier"))
    perf = supplier["performance"]
    if not perf["deliveries"]:
        return {"score": round(supplier["reliability"]), "deliveries": 0, "supplier": supplier["name"],
                "summary": f"{supplier['name']} has no deliveries on record; the recorded reliability of "
                           f"{supplier['reliability']:g} is used as the score."}
    on_time = perf["on_time_rate"] or 0.0
    quality = max(0.0, 100.0 - (supplier["defect_rate"] or 0.0) * 10 - perf["quality_issues"] * 5)
    score = round(on_time * 0.6 + quality * 0.25 + supplier["quality_rating"] * 20 * 0.15)
    return {"score": score, "on_time_rate": on_time, "deliveries": perf["deliveries"], "overdue": perf["overdue"],
            "late": perf["late"], "supplier": supplier["name"],
            "summary": f"{supplier['name']} scores {score} out of 100: {on_time:g}% of {perf['deliveries']} "
                       f"deliveries on time, {perf['overdue']} overdue now, {perf['late']} delivered late."}


# ---------------------------------------------------------------------------------------------- expenses
@action("expense.check_policy", "Check expense policy", "Check the expense against the expense policy.",
        subject="expense")
def expense_policy(ctx: StepContext) -> dict[str, Any]:
    expense = ctx.core.finance.get_expense(ctx.p, ctx.need("expense"))
    findings = []
    age = (ctx.core.clock.today() - date.fromisoformat(expense["date"])).days
    if age > 30:
        findings.append(f"submitted {age} days after the expense date (the policy says within 30 days)")
    if expense["category"] == "meals" and expense["amount"] > 150:
        findings.append("a meal above EUR 150 needs the names of the guests")
    return {"amount": expense["amount"], "policy_ok": not findings, "findings": findings,
            "summary": f"{expense['number']} ({fmt_eur(expense['amount'])}): "
                       + ("no policy findings." if not findings else "; ".join(findings) + ".")}


# ---------------------------------------------------------------------------------------------- approvals
@action("approval.subject", "Approval per policy", "Wait for the approval request of the record; the workflow "
                                                   "cannot decide it.", kind="approval")
def approval_subject(ctx: StepContext) -> dict[str, Any]:
    if not ctx.subject_type or not ctx.subject_id:
        raise WorkflowError("This step needs a record with an approval request.")
    request = ctx.core.approvals.for_subject(ctx.p.company_id, ctx.subject_type, ctx.subject_id)
    if request is None:
        return {"approval_request_id": None, "approval_status": "not_required"}
    return {"approval_request_id": request["id"], "approval_number": request["number"],
            "approval_status": request["status"]}


# ---------------------------------------------------------------------------------------------- reports, messages
@action("finance.generate_report", "Generate financial report", "Compute the financial report and store it in "
                                                                "Documents.")
def generate_report(ctx: StepContext) -> dict[str, Any]:
    core = ctx.core
    report = core.finance.financial_report(ctx.p, ctx.config.get("period") or "last_month")
    markdown = reports.to_markdown(report["title"], reports.financial_sections(report),
                                   "Computed from live records by a workflow.")
    finance_dept = core.db.scalar("SELECT id FROM departments WHERE company_id = ? AND name = 'Finance'",
                                  (ctx.p.company_id,))
    name = f"financial-report-{report['period']['start']}.md"
    document = core.documents.upload(ctx.p, name, markdown.encode("utf-8"), title=report["title"],
                                     doc_type="report", department_id=finance_dept, classification="confidential",
                                     source="workflow")
    return {"document_id": document["id"], "report_title": report["title"],
            "summary": f"{report['title']} stored in Documents."}


def _recipients(ctx: StepContext) -> str:
    return str(ctx.config.get("role") or "administrator")


@action("notify.role", "Notify a role", "Send a notification to everyone with a role.")
def notify_role(ctx: StepContext) -> dict[str, Any]:
    role = _recipients(ctx)
    detail = str(ctx.context.get("summary") or "")
    ctx.core.notifications.push_role(ctx.p.company_id, role, kind="workflow",
                                     title=str(ctx.config.get("title") or "Workflow notification"), body=detail,
                                     link=str(ctx.config.get("link") or "/workflows"), source="workflow")
    count = int(ctx.core.db.scalar("SELECT COUNT(*) FROM memberships WHERE company_id = ? AND role = ?",
                                   (ctx.p.company_id, role), 0))
    return {"notified_role": role, "recipients": count,
            "summary": f"Notified {count} user(s) with the role {role.replace('_', ' ')}."}


@action("notify.requester", "Notify the requester", "Tell the person who made the request how it ended.")
def notify_requester(ctx: StepContext) -> dict[str, Any]:
    core = ctx.core
    request = core.approvals.for_subject(ctx.p.company_id, ctx.subject_type or "", ctx.subject_id or "")
    if request is None:
        return {"notified": None, "summary": "There is no request to report on."}
    user = core.db.scalar("SELECT user_id FROM memberships WHERE company_id = ? AND employee_id = ?",
                          (ctx.p.company_id, request["requester_id"]))
    if not user:
        return {"notified": None, "summary": f"{request['requester_name']} has no account; no notification sent."}
    core.notifications.push(ctx.p.company_id, user, kind="workflow",
                            title=f"{request['number']} is {request['status']}", body=request["title"],
                            link=f"/approvals?request={request['id']}", source="workflow")
    return {"notified": request["requester_name"], "summary": f"Notified {request['requester_name']}."}


@action("webhook.send", "Send event to connected systems", "Publish a workflow.message event to verified "
                                                           "outbound webhooks, n8n and Zapier.")
def webhook_send(ctx: StepContext) -> dict[str, Any]:
    core = ctx.core
    targets = int(core.db.scalar("SELECT COUNT(*) FROM webhook_subscriptions WHERE company_id = ? AND direction = "
                                 "'outbound' AND active = 1 AND verified_at IS NOT NULL", (ctx.p.company_id,), 0))
    payload = {k: v for k, v in ctx.context.items() if isinstance(v, (str, int, float, bool)) or v is None}
    core.events.emit("workflow.message", ctx.p.company_id, payload, ctx.p)
    if not targets:
        return {"targets": 0, "summary": "No verified outbound connection exists, so nothing was sent."}
    return {"targets": targets, "summary": f"Event queued for {targets} verified outbound connection(s); see the "
                                           "delivery log for the result."}


def evaluate(config: dict[str, Any], context: dict[str, Any]) -> bool:
    """A condition node: compare a value of the run context with a constant."""
    value = context.get(str(config.get("field") or ""))
    target = config.get("value")
    op = str(config.get("op") or "==")
    if value is None:
        return False
    try:
        if op in ("<", "<=", ">", ">="):
            a, b = float(value), float(target)  # type: ignore[arg-type]
            return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
        if op == "!=":
            return str(value) != str(target)
        return str(value) == str(target) if not isinstance(value, bool) else value == bool(target)
    except (TypeError, ValueError):
        return False


