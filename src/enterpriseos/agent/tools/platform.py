"""Cross-department analytics, approvals, integrations, workflows, documents, knowledge and help tools."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ...errors import Conflict, Invalid, NotFound
from ..schemas import (
    Preview,
    ToolContext,
    ToolResult,
    approval_block,
    chart,
    col,
    fld,
    kpi,
    kpis,
    notice,
    record,
    table,
)
from .common import eur, link, plural, who_decides
from .registry import NoArgs, all_tools, permitted, tool


# ---------------------------------------------------------------------------------------------- cross-department
class QuarterArgs(BaseModel):
    period: str | None = Field(None, description="A quarter: this_quarter (default), last_quarter or YYYY-Qn")


def _verify_recruitment(ctx: ToolContext, args: QuarterArgs, result: ToolResult) -> list[dict[str, Any]]:
    start, end = result.data["start"], result.data["through"]
    company = ctx.p.company_id
    invoices = ctx.core.db.scalar(
        "SELECT COALESCE(SUM(net), 0) FROM invoices WHERE company_id = ? AND type = 'AP' AND category = "
        "'recruitment' AND status NOT IN ('draft', 'void') AND issue_date BETWEEN ? AND ?", (company, start, end), 0)
    expenses = ctx.core.db.scalar(
        "SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE company_id = ? AND category = 'recruitment' "
        "AND status IN ('approved', 'reimbursed') AND date BETWEEN ? AND ?", (company, start, end), 0)
    actual = round(invoices + expenses, 2)
    return [{"check": "recruitment spend recomputed", "expected": result.data["actual"], "actual": actual,
             "ok": abs(actual - result.data["actual"]) < 0.01}]


@tool("cross.recruitment_vs_budget", title="Recruitment spend against the budget", args=QuarterArgs,
      permissions=("finance.read", "finance.dept.read"),
      allowed_if=lambda core, p: p.can("finance.read") or (p.can("finance.dept.read") and p.in_department("HR")),
      description="Joins recruitment (agency invoices, recruitment expenses, hires, open positions) with the "
                  "quarterly budget: how far recruitment spend is over or under, what drives it, and its effect on "
                  "the HR and company budgets.",
      plan=("Identify the HR and finance modules.", "Sum recruitment agency invoices and recruitment expenses.",
            "Read the recruitment budget of the quarter.", "Compute the overrun and what drives it.",
            "Show the effect on the HR and company budgets.", "Verify the spend with a second query."),
      link="/finance/budgets", verify=_verify_recruitment,
      examples=("Show me how recruitment expenditure has affected our quarterly budget.",
                "Is hiring over budget?", "What do agency fees do to the HR budget?"))
def recruitment_vs_budget(ctx: ToolContext, args: QuarterArgs) -> ToolResult:
    from ..entities import quarter_from_period

    year, quarter = quarter_from_period(args.period, ctx.today) or (None, None)
    data = ctx.core.analytics.recruitment_vs_budget(ctx.p, fiscal_year=year, quarter=quarter)
    items = [kpi("Recruitment budget", data["budget"], "currency"),
             kpi("Recruitment spend", data["actual"], "currency", tone="warning" if data["over_budget"] else None),
             kpi("Variance", data["variance"], "currency"), kpi("Over budget", data["over_pct"], "percent"),
             kpi("Hires in the quarter", data["hires_in_quarter"]), kpi("Open positions", data["open_positions"])]
    blocks = [kpis(items, title=data["label"]),
              table("What drives the spend", [col("source", "Source"), col("amount", "Amount", "currency"),
                                              col("share_pct", "Share", "percent")], data["by_source"],
                    totals={"amount": data["actual"]}, note=data["note"]),
              table("Recruitment invoices", [col("number", "Invoice"), col("counterparty", "Supplier"),
                                             col("issue_date", "Issued", "date"), col("net", "Net", "currency"),
                                             col("status", "Status", "status")], data["invoices"],
                    link=link("/finance/invoices", type="AP", q="recruitment"))]
    if data["budget"]:
        direction = "over" if data["variance"] > 0 else "under"
        summary = (f"Recruitment spend in {data['label']} is {eur(data['actual'])} against a budget of "
                   f"{eur(data['budget'])}: {eur(abs(data['variance']))} ({abs(data['over_pct']):g}%) {direction} "
                   "budget.")
    else:
        summary = f"Recruitment spend in {data['label']} is {eur(data['actual'])}; there is no recruitment budget."
    if data["by_source"]:
        top = data["by_source"][0]
        summary += f" The largest part is {top['source']} with {eur(top['amount'])} ({top['share_pct']:g}%)."
    effects = []
    if data["hr_department"]:
        hr = data["hr_department"]
        effects.append({"scope": "HR department", "budget": hr["budget"], "actual": hr["actual"],
                        "used_pct": hr["used_pct"]})
        summary += (f" The HR department has used {hr['used_pct']:g}% of its quarterly budget "
                    f"({eur(hr['actual'])} of {eur(hr['budget'])}).")
    if data["company"]:
        company = data["company"]
        effects.append({"scope": "Company", "budget": company["budget"], "actual": company["actual"],
                        "used_pct": company["used_pct"]})
        share = round(data["variance"] / company["budget"] * 100, 2) if company["budget"] else 0
        if data["variance"] > 0:
            effects.append({"scope": "Recruitment overrun as a share of the company budget", "budget": None,
                            "actual": data["variance"], "used_pct": share})
            summary += f" The overrun equals {share:g}% of the company's quarterly budget."
    if effects:
        blocks.insert(1, table("Effect on the quarterly budget", [col("scope", "Scope"),
                                                                  col("budget", "Budget", "currency"),
                                                                  col("actual", "Actual", "currency"),
                                                                  col("used_pct", "Used", "percent")], effects))
    if data["cost_per_hire"]:
        items.append(kpi("Spend per hire", data["cost_per_hire"], "currency"))
    return ToolResult(summary, blocks, data={"actual": data["actual"], "start": data["start"],
                                             "through": data["through"]},
                      accessed={"invoices": len(data["invoices"]), "expenses": len(data["expenses"]),
                                "budget_lines": 1})


def _verify_headcount_revenue(ctx: ToolContext, args: NoArgs, result: ToolResult) -> list[dict[str, Any]]:
    last = result.data["last"]
    revenue = ctx.core.db.scalar(
        "SELECT COALESCE(SUM(net), 0) FROM invoices WHERE company_id = ? AND type = 'AR' AND status NOT IN "
        "('draft', 'void') AND issue_date BETWEEN ? AND ?", (ctx.p.company_id, last["start"], last["through"]), 0)
    return [{"check": f"revenue of {last['label']} recomputed from invoices", "expected": last["revenue"],
             "actual": round(revenue, 2), "ok": abs(revenue - last["revenue"]) < 0.05}]


@tool("cross.headcount_vs_revenue", title="Headcount growth against revenue growth", args=NoArgs,
      permissions=("finance.read",),
      description="Joins HR and finance: headcount and revenue per quarter with their growth rates and revenue per "
                  "employee.",
      plan=("Identify the HR and finance modules.", "Count employees at the end of each quarter.",
            "Sum revenue per quarter from the ledger.", "Compute both growth rates.",
            "Verify the latest quarter's revenue against the invoices."),
      link="/hr", verify=_verify_headcount_revenue,
      examples=("Compare employee headcount growth with revenue growth.", "Is revenue growing faster than the team?",
                "Revenue per employee by quarter"))
def headcount_vs_revenue(ctx: ToolContext, args: NoArgs) -> ToolResult:
    from ...util import quarter_start

    data = ctx.core.analytics.headcount_vs_revenue(ctx.p)
    rows = data["quarters"]
    blocks = [kpis([kpi("Headcount growth", data["headcount_growth_pct"], "percent",
                        detail=f"{data['headcount_from']} to {data['headcount_to']}"),
                    kpi("Revenue growth", data["revenue_growth_pct"], "percent",
                        detail=f"{eur(data['revenue_from'])} to {eur(data['revenue_to'])}")],
                   title=f"{data['from']} to {data['to']}"),
              chart("Headcount and revenue by quarter", "line", "label",
                    [{"key": "headcount", "label": "Headcount", "format": "number"},
                     {"key": "revenue", "label": "Revenue", "format": "currency"}], rows),
              table("By quarter", [col("label", "Quarter"), col("headcount", "Headcount", "number"),
                                   col("headcount_growth_pct", "Headcount growth", "percent"),
                                   col("revenue", "Revenue", "currency"),
                                   col("revenue_growth_pct", "Revenue growth", "percent"),
                                   col("revenue_per_employee", "Revenue per employee", "currency")], rows,
                    note=data["note"])]
    head, revenue = data["headcount_growth_pct"], data["revenue_growth_pct"]
    summary = (f"From {data['from']} to {data['to']} headcount grew {head:g}% ({data['headcount_from']} to "
               f"{data['headcount_to']}) while quarterly revenue grew {revenue:g}% ({eur(data['revenue_from'])} to "
               f"{eur(data['revenue_to'])}).")
    if head is not None and revenue is not None:
        summary += (" Revenue grew faster than the team." if revenue > head
                    else " The team grew faster than revenue.")
    last = next(r for r in reversed(rows) if r["complete"])
    start = quarter_start(last["year"], last["quarter"]).isoformat()
    return ToolResult(summary, blocks, data={"last": {**last, "start": start}},
                      accessed={"employees": data["headcount_to"], "quarters": len(rows)})


def _verify_supplier_risk(ctx: ToolContext, args: NoArgs, result: ToolResult) -> list[dict[str, Any]]:
    today = ctx.today.isoformat()
    scope = "" if ctx.p.can("finance.read") else " AND i.po_id IS NOT NULL"
    count = ctx.core.db.scalar(
        "SELECT COUNT(*) FROM suppliers s WHERE s.company_id = ? AND EXISTS (SELECT 1 FROM deliveries v WHERE "
        "v.supplier_id = s.id AND v.actual_date IS NULL AND v.expected_date < ?) AND EXISTS (SELECT 1 FROM invoices "
        f"i WHERE i.supplier_id = s.id AND i.type = 'AP' AND i.status IN ('sent', 'partially_paid'){scope})",
        (ctx.p.company_id, today), 0)
    return [{"check": "suppliers recounted", "expected": result.data["count"], "actual": count,
             "ok": count == result.data["count"]}]


@tool("cross.supplier_risk", title="Suppliers with overdue deliveries and outstanding invoices", args=NoArgs,
      permissions=("procurement.read",),
      allowed_if=lambda core, p: core.procurement.reads_all(p) and p.can_any("finance.read", "finance.ap_po.read"),
      description="Joins procurement and finance: suppliers that have deliveries overdue and invoices unpaid at "
                  "the same time, with contract end dates.",
      plan=("Identify the procurement and finance modules.", "Find suppliers with deliveries past their date.",
            "Find suppliers with unpaid invoices you may see.", "Intersect the two lists.",
            "Verify the count with a second query."),
      link="/procurement/suppliers", verify=_verify_supplier_risk,
      examples=("Identify suppliers with overdue deliveries and outstanding invoices.",
                "Which vendors are late and still owed money?", "Supplier risk overview"))
def supplier_risk(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.analytics.supplier_risk(ctx.p)
    rows = data["suppliers"]
    blocks = [kpis([kpi("Suppliers with both", len(rows), tone="warning" if rows else None),
                    kpi("Overdue deliveries", data["total_overdue_deliveries"]),
                    kpi("Unpaid invoices", data["total_outstanding"], "currency"),
                    kpi("Only overdue deliveries", data["only_overdue_deliveries"]),
                    kpi("Only unpaid invoices", data["only_outstanding_invoices"])]),
              table("Suppliers with overdue deliveries and outstanding invoices", [
                  col("supplier", "Supplier"), col("overdue_deliveries", "Overdue deliveries", "number"),
                  col("oldest_days_late", "Oldest delay", "days"), col("open_invoices", "Unpaid invoices", "number"),
                  col("outstanding", "Outstanding", "currency"), col("overdue_amount", "Of which overdue", "currency"),
                  col("contract_end_date", "Contract ends", "date"),
                  col("contract_days_left", "Days to contract end", "days")], rows, link="/procurement/suppliers",
                  note=f"Invoice data: {data['invoice_visibility']}.")]
    if not rows:
        return ToolResult("No supplier has both overdue deliveries and outstanding invoices "
                          f"(invoice data: {data['invoice_visibility']}).", blocks, data={"count": 0},
                          accessed={"suppliers": 0})
    parts = []
    for row in rows:
        text = (f"{row['supplier']} ({plural(row['overdue_deliveries'], 'overdue delivery', 'overdue deliveries')}, "
                f"oldest {row['oldest_days_late']} days late; {eur(row['outstanding'])} unpaid")
        if row["contract_days_left"] is not None:
            text += f"; contract ends in {row['contract_days_left']} days"
        parts.append(text + ")")
    summary = (f"{plural(len(rows), 'supplier has', 'suppliers have')} both overdue deliveries and outstanding "
               f"invoices: {'; '.join(parts)}.")
    if not ctx.p.can("finance.read"):
        summary += f" Invoice data is limited to {data['invoice_visibility']}."
    return ToolResult(summary, blocks, data={"count": len(rows)},
                      accessed={"suppliers": len(rows), "deliveries": data["total_overdue_deliveries"]})


@tool("cross.department_scorecards", title="Department scorecards", args=NoArgs, permissions=("operations.read",),
      description="One row per department across HR, finance, projects and approvals, as far as the caller may "
                  "see each part.",
      plan=("Count headcount, joiners and people on leave per department.", "Read project and task figures.",
            "Add budget use where you may see it."), link="/operations",
      examples=("How are the departments performing?", "Department scorecards", "Compare department performance"))
def department_scorecards(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.analytics.department_scorecards(ctx.p)
    rows = data["departments"]
    columns = [col("department", "Department"), col("headcount", "Headcount", "number"),
               col("joined_this_quarter", "Joined this quarter", "number"),
               col("active_projects", "Active projects", "number"), col("delayed_projects", "Delayed", "number"),
               col("overdue_tasks", "Overdue tasks", "number"), col("task_on_time_rate", "Tasks on time", "percent"),
               col("pending_approvals", "Pending approvals", "number")]
    if "budget" not in data["restricted"]:
        columns.append(col("budget_used_pct", "Budget used", "percent"))
    if "leave" not in data["restricted"]:
        columns.append(col("on_leave_today", "On leave today", "number"))
    blocks: list[dict[str, Any]] = [table("Department scorecards", columns, rows, link="/operations",
                                          note=data["note"])]
    if data["restricted"]:
        blocks.append(notice("Not shown for your role: " + ", ".join(data["restricted"]) + ".", "denied"))
    worst = max(rows, key=lambda r: r["overdue_tasks"])
    return ToolResult(f"Scorecards for {plural(len(rows), 'department')}. Most overdue tasks: {worst['department']} "
                      f"with {worst['overdue_tasks']}.", blocks, accessed={"departments": len(rows)})


# ---------------------------------------------------------------------------------------------- approvals
APPROVAL_COLUMNS = [col("number", "Request"), col("type_label", "Type"), col("title", "Title"),
                    col("requester_name", "Requested by"), col("amount", "Amount", "currency"),
                    col("status", "Status", "status"), col("waiting_for_role", "Waiting for")]


@tool("approvals.my_queue", title="Requests waiting for my decision", args=NoArgs,
      permissions=("approvals.decide",),
      description="Approval requests whose current step the caller may decide.",
      plan=("Read pending requests where the policy names your role for the current step.",),
      link="/approvals", examples=("What do I need to approve?", "Show my approvals", "Anything waiting for my "
                                                                                      "sign-off?"))
def my_queue(ctx: ToolContext, args: NoArgs) -> ToolResult:
    result = ctx.core.approvals.list(ctx.p, scope="to_decide", page_size=200)
    total = round(sum(r["amount"] or 0 for r in result["items"]), 2)
    blocks = [kpis([kpi("Waiting for you", result["total"]), kpi("Value", total, "currency")]),
              table("Waiting for your decision", APPROVAL_COLUMNS, result["items"], total_rows=result["total"],
                    link="/approvals?scope=to_decide")]
    return ToolResult(f"{plural(result['total'], 'request is', 'requests are')} waiting for your decision, "
                      f"{eur(total)} in total.", blocks, data={"count": result["total"]},
                      accessed={"approval_requests": result["total"]})


class RequestRef(BaseModel):
    reference: str | None = Field(None, description="Approval number (APR-...) or the number of the record "
                                                    "(PO-, PR-, EXP-, LV-); omit for all own requests")


@tool("approvals.request_status", title="Status of a request", args=RequestRef,
      permissions=("approvals.request",),
      description="Where an approval request stands: its step chain, who decided and who it waits for. Without a "
                  "reference: the caller's own requests.",
      plan=("Find the request.", "Read its approval chain."), link="/approvals",
      examples=("What is the status of PR-2026-0044?", "Where is my leave request?", "Has PO-2026-0071 been "
                                                                                     "approved?"))
def request_status(ctx: ToolContext, args: RequestRef) -> ToolResult:
    approvals = ctx.core.approvals
    if not args.reference:
        result = approvals.list(ctx.p, scope="mine", page_size=200)
        pending = sum(1 for r in result["items"] if r["status"] == "pending")
        blocks = [kpis([kpi("My requests", result["total"]), kpi("Pending", pending)]),
                  table("My requests", APPROVAL_COLUMNS, result["items"], total_rows=result["total"],
                        link="/approvals?scope=mine")]
        return ToolResult(f"You have {plural(result['total'], 'request')}, {pending} pending.", blocks,
                          data={"count": result["total"]}, accessed={"approval_requests": result["total"]})
    request_id = approvals.resolve_reference(ctx.p.company_id, args.reference)
    if request_id is None:
        raise NotFound(f"An approval request for {args.reference}")
    request = approvals.get(ctx.p, request_id)
    blocks = [approval_block(request)]
    if request["status"] == "pending":
        summary = (f"{request['number']} ({request['title']}) is pending: waiting for {who_decides(request)}, step "
                   f"{request['current_step']} of {len(request['steps'])}.")
    elif request["auto_approved"]:
        summary = f"{request['number']} ({request['title']}) was approved automatically by the policy."
    else:
        last = next((s for s in reversed(request["steps"]) if s.get("decided_by_name")), None)
        summary = f"{request['number']} ({request['title']}) is {request['status']}"
        summary += f"; decided by {last['decided_by_name']}." if last else "."
    return ToolResult(summary, blocks, approval=request, accessed={"approval_requests": 1})


class Decide(BaseModel):
    reference: str = Field(description="Approval number (APR-...) or the number of the record to decide")
    decision: str = Field(description="approve or reject")
    comment: str | None = Field(None, description="Required when rejecting")


def _decidable(ctx: ToolContext, args: Decide) -> dict[str, Any]:
    approvals = ctx.core.approvals
    if args.decision not in ("approve", "reject"):
        raise Invalid("decision must be 'approve' or 'reject'.")
    request_id = approvals.resolve_reference(ctx.p.company_id, args.reference)
    if request_id is None:
        raise NotFound(f"An approval request for {args.reference}")
    request = approvals.get(ctx.p, request_id)
    if request["status"] != "pending":
        raise Conflict(f"{request['number']} is already {request['status']}.")
    if not request["can_decide"]:
        reason = ("You cannot decide your own request." if request["requester_id"] == ctx.p.employee_id else
                  f"{request['number']} is waiting for {who_decides(request)}; your role cannot decide this step.")
        raise approvals.deny(ctx.p, "approvals.decide", reason, action="approvals.decide",
                             record_type=request["subject_type"], record_id=request["subject_id"])
    return request


def _preview_decide(ctx: ToolContext, args: Decide) -> Preview:
    request = _decidable(ctx, args)
    step = next(s for s in request["steps"] if s["status"] == "pending")
    verb = "Approve" if args.decision == "approve" else "Reject"
    return Preview(
        title=f"{verb} {request['number']}",
        summary=f"{verb} step {step['position']} of {request['number']} ({request['title']}) as {ctx.p.name}.",
        fields=[fld("Request", request["number"]), fld("Title", request["title"]),
                fld("Requested by", request["requester_name"]), fld("Amount", request["amount"], "currency"),
                fld("Policy rule", request["policy_rule"]),
                fld("Your step", f"{step['position']} of {len(request['steps'])} ({step['role_name']})"),
                fld("Decision", args.decision), fld("Comment", args.comment or "")],
        args={"reference": request["number"], "decision": args.decision, "comment": args.comment},
        warnings=["You decide as yourself. The agent cannot approve on anyone's behalf."])


@tool("approvals.decide", title="Approve or reject a request", args=Decide, risk="high",
      permissions=("approvals.decide",),
      description="Decides the current step of an approval request as the caller. Only possible when the policy "
                  "names the caller's role for that step, never for the caller's own request, and always after an "
                  "explicit confirmation.",
      plan=("Find the request.", "Check that the current step is yours to decide.",
            "Show the decision for confirmation.", "Record your decision.", "Re-read the request to verify."),
      link="/approvals", preview=_preview_decide,
      examples=("Approve PO-2026-0071", "Reject APR-2026-0044 because the quote has expired",
                "Approve the leave request LV-2026-0143"))
def decide(ctx: ToolContext, args: Decide) -> ToolResult:
    request = _decidable(ctx, args)
    done = ctx.core.approvals.decide(ctx.p, request["id"], args.decision, args.comment)
    if done["status"] == "pending":
        summary = (f"Your approval of {done['number']} is recorded. It now waits for {who_decides(done)} (step "
                   f"{done['current_step']} of {len(done['steps'])}).")
    else:
        summary = f"{done['number']} ({done['title']}) is now {done['status']}; your decision is recorded."
    return ToolResult(summary, [approval_block(done)], approval=done,
                      records=[{"type": "approval_request", "id": done["id"], "label": done["number"],
                                "expect": {"status": done["status"]}}], accessed={"approval_requests": 1})


# ---------------------------------------------------------------------------------------------- integrations
@tool("integrations.status", title="Integration status", args=NoArgs, permissions=("integrations.view",),
      description="Which integrations are connected (a real check succeeded), simulated (demo fixture data) or "
                  "not connected, with the last synchronisation.",
      plan=("Read the state of every connector.", "Separate connected from simulated."), link="/integrations",
      examples=("Which integrations are connected?", "Is Salesforce connected?", "Integration status"))
def integrations_status(ctx: ToolContext, args: NoArgs) -> ToolResult:
    cards = ctx.core.integrations.list(ctx.p)
    counts: dict[str, int] = {}
    for card in cards:
        counts[card["status"]] = counts.get(card["status"], 0) + 1
    connected = [c["name"] for c in cards if c["status"] == "connected"]
    simulated = [c["name"] for c in cards if c["status"] == "simulated"]
    blocks = [kpis([kpi("Connected", counts.get("connected", 0)),
                    kpi("Simulated", counts.get("simulated", 0), tone="simulated"),
                    kpi("Needs configuration", counts.get("needs_configuration", 0)),
                    kpi("Not connected", counts.get("not_connected", 0)), kpi("Error", counts.get("error", 0))]),
              table("Integrations", [col("name", "Integration"), col("category", "Category"),
                                     col("status", "Status", "status"), col("last_sync_at", "Last sync", "date"),
                                     col("working_mode", "What works today")], cards, link="/integrations")]
    summary = f"{plural(len(cards), 'integration')}: {counts.get('connected', 0)} connected"
    summary += f" ({', '.join(connected)})" if connected else ""
    summary += f", {counts.get('simulated', 0)} simulated"
    summary += f" ({', '.join(simulated)})" if simulated else ""
    summary += (f", {counts.get('not_connected', 0) + counts.get('needs_configuration', 0)} not connected. File "
                "import works without a connection. Simulated integrations load demo fixture data only.")
    return ToolResult(summary, blocks, accessed={"integrations": len(cards)})


class ImportFile(BaseModel):
    batch_id: str = Field(description="Staged upload to import")
    record_type: str | None = Field(None, description="invoices, expenses, employees, suppliers, customers, "
                                                      "purchase_orders or budgets")
    mapping: dict[str, str] | None = Field(None, description="Target field -> source column")


def _preview_import(ctx: ToolContext, args: ImportFile) -> Preview:
    check = ctx.core.imports.preview(ctx.p, args.batch_id, record_type=args.record_type, mapping=args.mapping)
    mapping_rows = [{"field": f["label"], "column": check["mapping"].get(f["key"]) or "(not mapped)",
                     "required": "yes" if f["required"] else "no"} for f in check["fields"]]
    warnings = []
    if check["error_rows"]:
        first = check["errors"][0]
        warnings.append(f"{plural(check['error_rows'], 'row')} cannot be imported; first problem: row "
                        f"{first['row']}: {first['message']}")
    if check["duplicate_rows"]:
        warnings.append(f"{plural(check['duplicate_rows'], 'row')} already exist and will be skipped.")
    return Preview(
        title=f"Import {check['filename']}",
        summary=f"Import {plural(check['valid_rows'], 'row')} from {check['filename']} as "
                f"{check['record_type'].replace('_', ' ')}.",
        fields=[fld("File", check["filename"]), fld("Record type", check["record_type"].replace("_", " ")),
                fld("Rows in file", check["total_rows"], "number"), fld("Will be imported", check["valid_rows"],
                                                                        "number"),
                fld("Already present (skipped)", check["duplicate_rows"], "number"),
                fld("Rows with errors", check["error_rows"], "number")],
        args={"batch_id": args.batch_id, "record_type": check["record_type"], "mapping": check["mapping"]},
        lines=table("Column mapping", [col("field", "Field"), col("column", "Column in the file"),
                                       col("required", "Required")], mapping_rows),
        warnings=warnings + ["The import can be undone as a whole from Integrations > Import history."])


@tool("integrations.import_file", title="Import an attached file", args=ImportFile, risk="medium",
      permissions=("imports.finance", "imports.hr", "imports.procurement"),
      description="Imports an uploaded CSV or Excel file: detects the record type from the headers, proposes a "
                  "column mapping, validates every row, and imports on confirmation. Undoable as a batch.",
      plan=("Read the headers of the attached file.", "Detect the record type and map the columns.",
            "Validate every row.", "Show the mapping and validation result for confirmation.",
            "Import the valid rows in one transaction.", "Record the import batch so it can be undone."),
      link="/integrations", preview=_preview_import,
      examples=("Import the attached file", "Load this spreadsheet of supplier invoices",
                "Import these expenses from the CSV"))
def import_file(ctx: ToolContext, args: ImportFile) -> ToolResult:
    result = ctx.core.imports.commit(ctx.p, args.batch_id, record_type=args.record_type, mapping=args.mapping)
    batch = result["batch"]
    blocks = [kpis([kpi("Imported", batch["created_count"]), kpi("Skipped (already present)",
                                                                 batch["skipped_count"]),
                    kpi("Rows with errors", batch["error_count"],
                        tone="warning" if batch["error_count"] else None)]),
              notice(f"Import batch {batch['id']} can be undone from Integrations > Import history.", "info")]
    if batch["errors"]:
        blocks.append(table("Rows that were not imported", [col("row", "Row", "number"), col("field", "Field"),
                                                            col("message", "Problem")], batch["errors"]))
    kind = batch["record_type"].replace("_", " ")
    return ToolResult(f"Imported {plural(batch['created_count'], 'record')} as {kind} from {batch['filename']}; "
                      f"{batch['skipped_count']} skipped as already present and {batch['error_count']} rows had "
                      "errors. The batch can be undone.", blocks, data={"batch_id": batch["id"]},
                      records=[{"type": "import_batch", "id": batch["id"], "label": batch["filename"],
                                "expect": {"status": "imported", "created_count": batch["created_count"]}}],
                      accessed={kind.replace(" ", "_"): batch["created_count"]})


# ---------------------------------------------------------------------------------------------- documents
class DocumentRef(BaseModel):
    document_id: str = Field(description="Uploaded document to read the invoice from")


def _invoice_fields(ctx: ToolContext, document_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    document = ctx.core.documents.get(ctx.p, document_id)
    fields = document.get("extracted") or {}
    if not fields:
        raise Conflict(f"\"{document['title']}\" does not look like an invoice: no invoice fields were found. It "
                       "is stored in Documents.")
    return document, fields


def _preview_document_invoice(ctx: ToolContext, args: DocumentRef) -> Preview:
    document, fields = _invoice_fields(ctx, args.document_id)
    missing = [m for m in fields.get("missing", []) if m in ("supplier", "total")]
    if missing:
        raise Conflict(f"I could not read the {' and '.join(missing)} from \"{document['title']}\". Enter the "
                       "invoice by hand in Finance; the document is stored in Documents.")
    net = fields.get("net") or round(fields["total"] / 1.22, 2)
    warnings = ["These values were extracted by rules from the document text. Check them before confirming."]
    if fields.get("missing"):
        warnings.append("Not found in the document: " + ", ".join(fields["missing"]) + ".")
    return Preview(
        title="Create a supplier invoice from the document",
        summary=f"Create a draft supplier invoice from \"{document['title']}\".",
        fields=[fld("Supplier", fields["supplier"]), fld("Invoice number", fields.get("number") or "not found"),
                fld("Invoice date", fields.get("issue_date") or "not found"),
                fld("Due date", fields.get("due_date") or "not found"), fld("Net", net, "currency"),
                fld("VAT", fields.get("vat"), "currency"), fld("Total", fields["total"], "currency"),
                fld("Saved as", "draft")],
        args={"document_id": document["id"]}, warnings=warnings)


@tool("documents.process_invoice", title="Create an invoice from a document", args=DocumentRef, risk="medium",
      permissions=("finance.manage",),
      description="Reads supplier, number, dates and totals from an invoice-like document with rules, shows them "
                  "for review and creates a draft supplier invoice on confirmation.",
      plan=("Store the document in Documents.", "Extract supplier, number, dates and totals with rules.",
            "Show the extracted values for review.", "Create the draft supplier invoice.",
            "Link the document to the invoice."), link="/documents", preview=_preview_document_invoice,
      examples=("Process the attached invoice", "Create the supplier invoice from this document",
                "Book this bill"))
def process_invoice(ctx: ToolContext, args: DocumentRef) -> ToolResult:
    document, fields = _invoice_fields(ctx, args.document_id)
    net = fields.get("net") or round(fields["total"] / 1.22, 2)
    invoice = ctx.core.finance.create_invoice(ctx.p, {
        "type": "AP", "counterparty": fields["supplier"], "net": net, "vat": fields.get("vat"),
        "number": fields.get("number"), "issue_date": fields.get("issue_date"), "due_date": fields.get("due_date"),
        "description": fields.get("description") or f"From document {document['title']}",
        "document_id": document["id"], "status": "draft"})
    ctx.core.documents.update(ctx.p, document["id"], {"linked_type": "invoice", "linked_id": invoice["id"]})
    blocks = [record(f"Invoice {invoice['number']}", "invoice", invoice["id"],
                     [fld("Supplier", invoice["counterparty"]), fld("Net", invoice["net"], "currency"),
                      fld("VAT", invoice["vat"], "currency"), fld("Total", invoice["total"], "currency"),
                      fld("Due", invoice["due_date"], "date"), fld("Source document", document["title"])],
                     number=invoice["number"], status=invoice["status"], link=f"/finance/invoices/{invoice['id']}")]
    return ToolResult(f"Draft supplier invoice {invoice['number']} from {invoice['counterparty']} was created from "
                      f"\"{document['title']}\": {eur(invoice['total'])} including VAT. It is a draft and has not "
                      "been posted to the ledger.", blocks, status="drafted",
                      records=[{"type": "invoice", "id": invoice["id"], "label": invoice["number"],
                                "expect": {"status": "draft", "type": "AP", "document_id": document["id"]}}],
                      accessed={"documents": 1, "invoices": 1})


class DocumentSearch(BaseModel):
    q: str = Field(description="Words to look for in titles and text")


@tool("documents.search", title="Search documents", args=DocumentSearch, permissions=("documents.read",),
      description="Documents the caller may read whose title or text contains the words.",
      plan=("Search titles and readable text.", "Leave out documents your classification level does not allow."),
      link="/documents", examples=("Find the Helvetia supply agreement", "Search documents for remote working",
                                   "Find the travel policy document"))
def search_documents(ctx: ToolContext, args: DocumentSearch) -> ToolResult:
    result = ctx.core.documents.list(ctx.p, q=args.q, page_size=20)
    rows = [d for d in result["items"] if d["readable"]]
    blocks = [table(f"Documents matching \"{args.q}\"", [col("title", "Document"), col("doc_type", "Type"),
                                                          col("department", "Department"),
                                                          col("classification", "Classification", "status"),
                                                          col("snippet", "Match")], rows,
                    link=link("/documents", q=args.q))]
    return ToolResult(f"{plural(len(rows), 'document')} you may read match \"{args.q}\".", blocks,
                      data={"count": len(rows)}, accessed={"documents": len(rows)})


# ---------------------------------------------------------------------------------------------- workflows
@tool("workflows.status", title="Workflows and recent runs", args=NoArgs, permissions=("workflows.view",),
      description="The workflows, whether they are active, and their recent runs including failures.",
      plan=("Read the workflows.", "Read the latest runs and their errors."), link="/workflows",
      examples=("Show the workflows", "Did any workflow fail?", "Workflow run history"))
def workflows_status(ctx: ToolContext, args: NoArgs) -> ToolResult:
    flows = ctx.core.workflows.list(ctx.p)
    runs = ctx.core.workflows.list_runs(ctx.p, page_size=15)["items"]
    failed = [r for r in runs if r["status"] == "failed"]
    blocks = [kpis([kpi("Workflows", len(flows)), kpi("Active", sum(1 for f in flows if f["active"])),
                    kpi("Failed among recent runs", len(failed), tone="warning" if failed else None)]),
              table("Workflows", [col("name", "Workflow"), col("trigger_label", "Starts on"),
                                  col("active", "Active"), col("last_status", "Last run", "status")], flows,
                    link="/workflows"),
              table("Recent runs", [col("workflow_name", "Workflow"), col("subject_label", "Record"),
                                    col("status", "Status", "status"), col("started_at", "Started", "date"),
                                    col("error", "Error")], runs, link="/workflows?view=runs")]
    summary = f"{plural(len(flows), 'workflow')}, {sum(1 for f in flows if f['active'])} active."
    if failed:
        summary += (f" Among the {len(runs)} most recent runs, {len(failed)} failed; the latest error: "
                    f"{failed[0]['error']}")
    return ToolResult(summary, blocks, accessed={"workflows": len(flows), "workflow_runs": len(runs)})


class RunWorkflow(BaseModel):
    workflow: str = Field(description="Workflow id or name")
    record: str | None = Field(None, description="Record number to run it on (e.g. an invoice or supplier)")


def _preview_workflow(ctx: ToolContext, args: RunWorkflow) -> Preview:
    flow = ctx.core.workflows.find(ctx.p, args.workflow)
    steps = [{"step": n["label"], "kind": n["type"]} for n in flow["graph"]["nodes"]]
    return Preview(title=f"Run workflow: {flow['name']}",
                   summary=f"Run \"{flow['name']}\"" + (f" on {args.record}" if args.record else "") + " as you.",
                   fields=[fld("Workflow", flow["name"]), fld("Record", args.record or "none"),
                           fld("Runs as", ctx.p.name)],
                   args={"workflow": flow["id"], "record": args.record},
                   lines=table("Steps", [col("step", "Step"), col("kind", "Kind")], steps),
                   warnings=["Workflow steps call the same services with your permissions; an approval step pauses "
                             "the run until the request is decided."])


@tool("workflows.run", title="Run a workflow", args=RunWorkflow, risk="medium",
      permissions=("workflows.manage", "workflows.run.finance", "workflows.run.hr", "workflows.run.procurement"),
      description="Runs a workflow now, optionally on a record, as the caller. Steps call the same services, so "
                  "permissions and approvals apply.",
      plan=("Find the workflow.", "Check that you may run workflows of its category.",
            "Show its steps for confirmation.", "Run it step by step.", "Report each step and any failure."),
      link="/workflows", preview=_preview_workflow,
      examples=("Run the supplier evaluation workflow for Meridian Logistics", "Start the monthly financial "
                                                                               "reporting workflow",
                "Run invoice processing on BILL-2026-0003"))
def run_workflow(ctx: ToolContext, args: RunWorkflow) -> ToolResult:
    run = ctx.core.workflows.run_by_reference(ctx.p, args.workflow, args.record)
    steps = [{"position": s["position"], "label": s["label"], "status": s["status"], "error": s["error"]}
             for s in run["steps"]]
    tone = {"completed": "success", "failed": "error", "waiting_approval": "info", "rejected": "warning"}
    blocks = [notice(run["summary"], tone.get(run["status"], "info"), f"Workflow run: {run['status']}",
                     link=f"/workflows?run={run['id']}"),
              table("Steps", [col("position", "Step", "number"), col("label", "Action"),
                              col("status", "Result", "status"), col("error", "Error")], steps)]
    status = "executed" if run["status"] == "completed" else "info"
    return ToolResult(run["summary"], blocks, status=status, data={"run_id": run["id"], "run_status": run["status"]},
                      records=[{"type": "workflow_run", "id": run["id"], "label": run["workflow_name"],
                                "expect": {"status": run["status"]}}], accessed={"workflow_runs": 1})


# ---------------------------------------------------------------------------------------------- knowledge and help
class Ask(BaseModel):
    question: str = Field(description="The question for the company knowledge layer")


@tool("knowledge.ask", title="Ask the knowledge layer (CompanyBrain)", args=Ask, permissions=("knowledge.ask",),
      description="Asks the connected knowledge layer (CompanyBrain) a question about policies, decisions and "
                  "documents on behalf of the caller, and shows its answer with citations. Says so plainly when "
                  "CompanyBrain is not connected.",
      plan=("Check whether the knowledge layer is connected.", "Ask it on your behalf.",
            "Show its answer with the sources it cites."), link="/integrations",
      examples=("What is our remote working policy?", "Why did we choose Helvetia over Baltic?",
                "Who decided the cloud migration approach?"))
def knowledge_ask(ctx: ToolContext, args: Ask) -> ToolResult:
    answer = ctx.core.integrations.knowledge_ask(ctx.p, args.question)
    if not answer["connected"]:
        text = ("The knowledge layer (CompanyBrain) is not connected, so I cannot answer questions about policies, "
                "decisions or documents from it. I answer from EnterpriseOS records only. An administrator can "
                "connect CompanyBrain under Integrations.")
        return ToolResult(text, [notice(text, "warning", "Knowledge layer not connected",
                                        link="/integrations?connector=companybrain")],
                          status="not_connected", suggestions=["Search documents for " + args.question[:60]])
    citations = [{"n": i + 1, "title": c.get("title") or c.get("source") or "Source", "detail": c.get("snippet")
                  or c.get("location") or "", "url": c.get("url")} for i, c in enumerate(answer["citations"])]
    blocks = [{"type": "notice", "tone": "info", "title": "Answer from CompanyBrain", "text": answer["answer"],
               "link": None}]
    if citations:
        blocks.append(table("Sources cited by CompanyBrain", [col("n", "#", "number"), col("title", "Source"),
                                                              col("detail", "Passage")], citations))
    return ToolResult(f"CompanyBrain answered: {answer['answer']}", blocks, data={"source": "companybrain"},
                      accessed={"knowledge_answers": 1, "citations": len(citations)})


@tool("platform.attention", title="What needs my attention", args=NoArgs, permissions=("agent.use",),
      description="A personal list computed from records: approvals to decide, own pending requests, own overdue "
                  "tasks, and role-specific queues.",
      plan=("Count requests waiting for your decision.", "Count your own open requests and tasks.",
            "Add the queues of your role."), link="/",
      examples=("What needs my attention?", "What should I look at today?", "Anything urgent?"))
def attention(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.analytics.attention(ctx.p)
    blocks = [table("Needs your attention", [col("title", "Item"), col("count", "Count", "number"),
                                             col("severity", "Priority", "status")], data["items"])]
    if not data["items"]:
        return ToolResult("Nothing needs your attention right now.", blocks, accessed={"items": 0})
    return ToolResult("Here is what needs your attention: " + "; ".join(i["title"] for i in data["items"][:6]) + ".",
                      blocks, accessed={"items": len(data["items"])})


@tool("platform.capabilities", title="What the agent can do", args=NoArgs, permissions=("agent.use",),
      description="Lists the capabilities available to the caller's role, with example requests.",
      plan=("List the tools your role may use.",), link="/agent",
      examples=("What can you do?", "Help", "How can you help me?"))
def capabilities(ctx: ToolContext, args: NoArgs) -> ToolResult:
    mine = permitted(ctx.core, ctx.p)
    rows = [{"module": t.module, "capability": t.title, "risk": t.risk, "example": t.examples[0] if t.examples
             else ""} for t in mine]
    modules = sorted({t.module for t in mine})
    blocks = [kpis([kpi("Capabilities for your role", len(mine)), kpi("Of all capabilities", len(all_tools()))]),
              table("What I can do for you", [col("module", "Area"), col("capability", "Capability"),
                                              col("risk", "Risk tier", "status"), col("example", "Try asking")],
                    rows, total_rows=len(rows)),
              notice("I act with your permissions and the same approval rules as you. Reads run at once; drafts and "
                     "self-service I do and report; anything that creates an obligation I show you first; purchase "
                     "orders, payments, budgets and salary changes also go through the approval chain.", "info")]
    return ToolResult(f"I can use {len(mine)} of {len(all_tools())} capabilities for your role, across "
                      f"{', '.join(modules)}. I act with your permissions and never bypass approvals.", blocks,
                      suggestions=[t.examples[0] for t in mine[:5] if t.examples])
