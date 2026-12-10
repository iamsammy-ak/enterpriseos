"""Finance tools."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ...errors import Invalid
from ...services import reports
from ...services.finance import PAYMENT_NOTE
from ...services.ledger import EXPENSE_CATEGORIES, category_label
from ..entities import quarter_from_period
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
    report,
    table,
)
from .common import approval_preview, eur, link, plural, who_decides, whole_period_end
from .registry import tool

FIN = ("finance.read",)
INVOICE_COLUMNS = [col("number", "Number"), col("type", "Type"), col("counterparty", "Counterparty"),
                   col("due_date", "Due", "date"), col("total", "Total", "currency"),
                   col("balance", "Open balance", "currency"), col("status", "Status", "status"),
                   col("days_overdue", "Days overdue", "days")]


# ---------------------------------------------------------------------------------------------- invoices
class ListInvoices(BaseModel):
    type: str | None = Field(None, description="AR = receivable (customers), AP = payable (suppliers)")
    status: str | None = Field(None, description="outstanding (unpaid), overdue, paid, draft, sent or void")
    period: str | None = Field(None, description="Period key, e.g. this_month, last_quarter, 2026-10")
    customer_id: str | None = None
    supplier_id: str | None = None


def _verify_invoices(ctx: ToolContext, args: ListInvoices, result: ToolResult) -> list[dict[str, Any]]:
    """Recount with an independent query (same filters, written separately from the service)."""
    where, params = ["company_id = ?"], [ctx.p.company_id]
    if not ctx.p.can("finance.read"):
        where.append("type = 'AP' AND po_id IS NOT NULL")
    if args.type:
        where.append("type = ?")
        params.append(args.type.upper())
    today = ctx.today.isoformat()
    if args.status == "outstanding":
        where.append("status IN ('sent', 'partially_paid')")
    elif args.status == "overdue":
        where.append("status IN ('sent', 'partially_paid') AND due_date < ?")
        params.append(today)
    elif args.status in ("sent", "partially_paid"):
        where.append("status = ? AND due_date >= ?")
        params += [args.status, today]
    elif args.status:
        where.append("status = ?")
        params.append(args.status)
    if args.period:
        column = "due_date" if args.status in ("outstanding", "overdue") else "issue_date"
        where.append(f"{column} BETWEEN ? AND ?")
        params += [result.data["window_start"], result.data["window_end"]]
    for column, value in (("customer_id", args.customer_id), ("supplier_id", args.supplier_id)):
        if value:
            where.append(f"{column} = ?")
            params.append(value)
    row = ctx.core.db.one(f"SELECT COUNT(*) AS n, COALESCE(SUM(total), 0) AS total FROM invoices WHERE "
                          f"{' AND '.join(where)}", params) or {}
    return [{"check": "invoice count recomputed", "expected": result.data["count"], "actual": row.get("n"),
             "ok": row.get("n") == result.data["count"]},
            {"check": "invoice total recomputed", "expected": result.data["total"],
             "actual": round(row.get("total", 0), 2), "ok": abs(row.get("total", 0) - result.data["total"]) < 0.01}]


@tool("finance.list_invoices", title="List invoices", args=ListInvoices, permissions=("finance.read",
                                                                                     "finance.ap_po.read"),
      description="Invoices filtered by type, status, period and counterparty. For unpaid invoices the period is "
                  "the month or quarter they fall due in.",
      plan=("Identify the finance module.", "Filter invoices by status, type and period.",
            "Total the open balances.", "Verify the count and total with a second query."),
      link="/finance/invoices", verify=_verify_invoices,
      examples=("Show me the outstanding invoices for this month.", "Which supplier invoices are overdue?",
                "List unpaid invoices from Alpine Retail Group"))
def list_invoices(ctx: ToolContext, args: ListInvoices) -> ToolResult:
    finance = ctx.core.finance
    open_status = args.status in ("outstanding", "overdue")
    filters: dict[str, Any] = {"type": args.type, "status": args.status, "customer_id": args.customer_id,
                               "supplier_id": args.supplier_id}
    label = ""
    window_start = window_end = None
    if args.period:
        window = finance.period(args.period)
        # "Outstanding invoices for this month" means due anywhere in the month, not only until today.
        end = whole_period_end(window) if open_status else window.end
        window_start, window_end = window.start.isoformat(), end.isoformat()
        key = "due" if open_status else "date"
        filters[f"{key}_from"], filters[f"{key}_to"] = window_start, window_end
        label = f" {'due' if open_status else 'issued'} in {window.label}"
    result = finance.list_invoices(ctx.p, **filters, sort="due_date", order="asc", page_size=500)
    rows = result["items"]
    receivable = [r for r in rows if r["type"] == "AR"]
    payable = [r for r in rows if r["type"] == "AP"]
    what = {"outstanding": "outstanding ", "overdue": "overdue ", None: ""}.get(args.status, f"{args.status} ")
    kind = {"AR": "customer ", "AP": "supplier "}.get((args.type or "").upper(), "")
    items = [kpi("Invoices", result["total"]), kpi("Total", result["totals"]["total"], "currency")]
    if open_status:
        items.append(kpi("Open balance", result["totals"]["balance"], "currency"))
    if not args.type:
        items += [kpi("Receivable (customers)", len(receivable), detail=eur(sum(r["balance"] if open_status
                                                                                else r["total"] for r in receivable))),
                  kpi("Payable (suppliers)", len(payable), detail=eur(sum(r["balance"] if open_status
                                                                          else r["total"] for r in payable)))]
    summary = f"{plural(result['total'], f'{what}{kind}invoice')}{label}"
    if result["total"]:
        amount = result["totals"]["balance"] if open_status else result["totals"]["total"]
        summary += f", {eur(amount)} {'open' if open_status else 'in total'}"
        if not args.type and receivable and payable:
            summary += f" ({len(receivable)} receivable, {len(payable)} payable)"
    summary += "."
    blocks = [kpis(items)]
    earlier = 0
    if args.status == "outstanding" and args.period and not (args.customer_id or args.supplier_id):
        before = finance.list_invoices(ctx.p, type=args.type, status="overdue", due_to=filters["due_from"],
                                       page_size=1)
        earlier = before["total"]
        if earlier:
            items.append(kpi("Overdue from earlier periods", earlier, tone="warning",
                             detail=eur(before["totals"]["balance"])))
            summary += f" Another {plural(earlier, 'invoice')} due before that period are overdue."
    blocks.append(table(f"Invoices{label}", INVOICE_COLUMNS, rows, total_rows=result["total"],
                        totals={"total": result["totals"]["total"], "balance": result["totals"]["balance"]},
                        link=link("/finance/invoices", type=args.type, status=args.status,
                                  due_from=filters.get("due_from"), due_to=filters.get("due_to"),
                                  date_from=filters.get("date_from"), date_to=filters.get("date_to"),
                                  customer_id=args.customer_id, supplier_id=args.supplier_id)))
    return ToolResult(summary, blocks, data={"count": result["total"], "total": result["totals"]["total"],
                                             "balance": result["totals"]["balance"],
                                             "window_start": window_start, "window_end": window_end,
                                             "earlier_overdue": earlier},
                      accessed={"invoices": result["total"]})


class Ageing(BaseModel):
    type: str = Field("AR", description="AR (receivables) or AP (payables)")


@tool("finance.ageing", title="Receivables or payables ageing", args=Ageing,
      permissions=("finance.read", "finance.ap_po.read"),
      description="Open balances by age bucket (not due, 1-30, 31-60, 61-90, over 90 days) and by counterparty.",
      plan=("Read the open invoices.", "Group balances by days overdue.", "List the largest overdue balances."),
      link="/finance/receivables", examples=("Show the receivables ageing", "Who owes us money and for how long?",
                                             "Payables ageing report"))
def ageing(ctx: ToolContext, args: Ageing) -> ToolResult:
    data = ctx.core.finance.ageing(ctx.p, args.type)
    name = "Receivables" if data["type"] == "AR" else "Payables"
    parties = [p for p in data["by_counterparty"] if p["overdue"] > 0][:10]
    blocks = [
        kpis([kpi("Outstanding", data["total_outstanding"], "currency"),
              kpi("Overdue", data["total_overdue"], "currency", tone="warning" if data["total_overdue"] else None),
              kpi("Open invoices", data["invoice_count"]), kpi("Overdue invoices", data["overdue_count"])]),
        chart(f"{name} by age", "bar", "label", [{"key": "amount", "label": "Open balance", "format": "currency"}],
              data["buckets"]),
        table("Largest overdue balances", [col("counterparty", "Counterparty"), col("invoices", "Invoices", "number"),
                                           col("outstanding", "Outstanding", "currency"),
                                           col("overdue", "Overdue", "currency"),
                                           col("overdue_60_plus", "Over 60 days", "currency"),
                                           col("oldest_days_overdue", "Oldest", "days")], parties,
              link=link("/finance/receivables" if data["type"] == "AR" else "/finance/payables", status="overdue"))]
    summary = (f"{name}: {eur(data['total_outstanding'])} outstanding across {plural(data['invoice_count'], 'invoice')}"
               f", of which {eur(data['total_overdue'])} is overdue ({plural(data['overdue_count'], 'invoice')}).")
    if parties:
        top = parties[0]
        summary += f" The largest overdue balance is {top['counterparty']} with {eur(top['overdue'])}."
    return ToolResult(summary, blocks, data={"outstanding": data["total_outstanding"],
                                             "overdue": data["total_overdue"]},
                      accessed={"invoices": data["invoice_count"]})


# ---------------------------------------------------------------------------------------------- budget, P&L
class BudgetVsActual(BaseModel):
    period: str | None = Field(None, description="A quarter: this_quarter (default), last_quarter or YYYY-Qn")
    department_id: str | None = None


def _verify_budget(ctx: ToolContext, args: BudgetVsActual, result: ToolResult) -> list[dict[str, Any]]:
    year, quarter = result.data["year"], result.data["quarter"]
    where, params = "company_id = ? AND fiscal_year = ? AND quarter = ?", [ctx.p.company_id, year, quarter]
    scope = result.data["departments"]
    marks = ", ".join("?" for _ in scope)
    total = ctx.core.db.scalar(f"SELECT COALESCE(SUM(amount), 0) FROM budgets WHERE {where} AND department_id IN "
                               f"({marks})", [*params, *scope], 0) if scope else 0
    return [{"check": "budget total recomputed", "expected": result.data["budget"], "actual": round(total, 2),
             "ok": abs(total - result.data["budget"]) < 0.01}]


@tool("finance.budget_vs_actual", title="Budget against actual", args=BudgetVsActual,
      permissions=("finance.read", "finance.dept.read"),
      description="Compares actual spend (posted supplier invoices plus approved expenses) with the quarterly budget "
                  "per department and budget line.",
      plan=("Identify the finance module.", "Read the budget lines of the quarter.",
            "Sum posted supplier invoices and approved expenses.", "Compute the variance per department.",
            "Verify the budget total with a second query."),
      link="/finance/budgets", verify=_verify_budget,
      examples=("Compare actual expenditure with our quarterly budget.", "Are we over budget this quarter?",
                "Budget vs actual for Engineering last quarter"))
def budget_vs_actual(ctx: ToolContext, args: BudgetVsActual) -> ToolResult:
    year, quarter = quarter_from_period(args.period, ctx.today) or (ctx.today.year, (ctx.today.month - 1) // 3 + 1)
    data = ctx.core.finance.budget_vs_actual(ctx.p, fiscal_year=year, quarter=quarter,
                                             department_id=args.department_id)
    totals = data["totals"]
    over = [line for line in data["lines"] if line["over_budget"]]
    over.sort(key=lambda x: -(x["actual"] - x["budget"]))
    blocks = [
        kpis([kpi("Budget", totals["budget"], "currency"), kpi("Actual", totals["actual"], "currency"),
              kpi("Used", totals["used_pct"], "percent"), kpi("Quarter elapsed", data["elapsed_pct"], "percent"),
              kpi("Lines over budget", len(over), tone="warning" if over else None)], title=data["label"]),
        chart(f"Budget against actual by department, {data['label']}", "bar", "department",
              [{"key": "budget", "label": "Budget", "format": "currency"},
               {"key": "actual", "label": "Actual", "format": "currency"}], data["departments"]),
        table("By department", [col("department", "Department"), col("budget", "Budget", "currency"),
                                col("actual", "Actual", "currency"), col("variance", "Variance", "currency"),
                                col("used_pct", "Used", "percent")], data["departments"],
              totals={"budget": totals["budget"], "actual": totals["actual"], "variance": totals["variance"]},
              link=link("/finance/budgets", fiscal_year=year, quarter=quarter), note=data["note"])]
    summary = (f"{data['label']}: actual spend is {eur(totals['actual'])} against a budget of "
               f"{eur(totals['budget'])}")
    if totals["used_pct"] is not None:
        summary += f" ({totals['used_pct']:g}% used with {data['elapsed_pct']:g}% of the quarter elapsed)"
    summary += "."
    if over:
        blocks.append(table("Lines over budget", [col("department", "Department"), col("category_label", "Category"),
                                                  col("budget", "Budget", "currency"),
                                                  col("actual", "Actual", "currency"),
                                                  col("variance", "Over by", "currency"),
                                                  col("used_pct", "Used", "percent")], over))
        worst = over[0]
        summary += (f" {plural(len(over), 'budget line')} {'is' if len(over) == 1 else 'are'} over budget; the "
                    f"largest overrun is {worst['department']} {worst['category_label'].lower()} at "
                    f"{eur(worst['actual'])} against {eur(worst['budget'])}.")
    return ToolResult(summary, blocks, data={"year": year, "quarter": quarter, "budget": totals["budget"],
                                             "actual": totals["actual"],
                                             "departments": [d["department_id"] for d in data["departments"]]},
                      accessed={"budget_lines": len(data["lines"])})


class Period(BaseModel):
    period: str | None = Field(None, description="this_month, last_month, this_quarter (default), last_quarter, "
                                                 "ytd, last_12_months, YYYY-MM or YYYY-Qn")


@tool("finance.overview", title="Revenue, expenses and profit", args=Period, permissions=FIN,
      description="Revenue, expenses, net profit and margin for a period from the ledger, with the previous period.",
      plan=("Read the ledger for the period.", "Sum revenue and expense accounts.",
            "Compare with the previous period."), link="/finance",
      examples=("What was our revenue last month?", "How profitable were we this quarter?",
                "Show income and expenses year to date"))
def overview(ctx: ToolContext, args: Period) -> ToolResult:
    data = ctx.core.finance.overview(ctx.p, args.period)
    period = data["period"]
    previous = data["previous"]

    def delta(key: str) -> str | None:
        before = previous[key]
        return f"{(data[key] - before) / abs(before) * 100:+.1f}% vs {period['previous_label']}" if before else None

    blocks = [
        kpis([kpi("Revenue", data["revenue"], "currency", detail=delta("revenue")),
              kpi("Expenses", data["expenses"], "currency", detail=delta("expenses")),
              kpi("Net profit", data["net_profit"], "currency", detail=delta("net_profit")),
              kpi("Net margin", data["margin_pct"], "percent")], title=period["label"]),
        chart("Revenue and expenses, last 12 months", "bar", "label",
              [{"key": "revenue", "label": "Revenue", "format": "currency"},
               {"key": "expenses", "label": "Expenses", "format": "currency"}], data["monthly"]),
        table("Expenses by account", [col("code", "Account"), col("name", "Name"), col("amount", "Amount", "currency")],
              data["expenses_by_account"], link="/finance/ledger")]
    summary = (f"{period['label']}: revenue {eur(data['revenue'])}, expenses {eur(data['expenses'])}, net profit "
               f"{eur(data['net_profit'])}")
    if data["margin_pct"] is not None:
        summary += f" (margin {data['margin_pct']:g}%)"
    return ToolResult(summary + ".", blocks, data={"revenue": data["revenue"], "expenses": data["expenses"]},
                      accessed={"ledger_accounts": len(data["expenses_by_account"]) + len(data["revenue_by_account"])})


@tool("finance.financial_report", title="Financial report for management", args=Period, permissions=FIN,
      risk="low",
      description="Management report computed from live records: profit and loss with variance, budget against "
                  "actual, receivables and payables ageing. Downloadable as Markdown and Excel.",
      plan=("Identify the finance module.", "Compute profit and loss and the change on the previous period.",
            "Compare actual spend with the budget.", "Age receivables and payables.",
            "Assemble the report and record that it was generated."),
      link="/finance/reports", examples=("Prepare a financial report for management.",
                                         "Generate the monthly financial report", "I need a P&L summary for Q3"))
def financial_report(ctx: ToolContext, args: Period) -> ToolResult:
    data = ctx.core.finance.financial_report(ctx.p, args.period)
    sections = reports.financial_sections(data)
    period = data["period"]
    query = link("/api/finance/reports/financial", period=period["key"])
    downloads = [{"format": "md", "label": "Markdown", "url": f"{query}&format=md"},
                 {"format": "xlsx", "label": "Excel", "url": f"{query}&format=xlsx"}]
    markdown = reports.to_markdown(data["title"], sections, "Computed from live records. " + data["payment_note"])
    summary_rows = {row["metric"]: row for row in data["summary"]}
    blocks = [kpis([kpi(name, summary_rows[name]["current"], "currency",
                        detail=f"{summary_rows[name]['change_pct']:+g}% vs {period['previous_label']}"
                        if summary_rows[name]["change_pct"] is not None else None)
                    for name in ("Revenue", "Expenses", "Net profit")], title=period["label"]),
              report(data["title"], sections, markdown, downloads)]
    summary = (f"The financial report for {period['label']} is ready: revenue "
               f"{eur(summary_rows['Revenue']['current'])}, expenses {eur(summary_rows['Expenses']['current'])}, net "
               f"profit {eur(summary_rows['Net profit']['current'])}. It also covers budget against actual and the "
               "ageing of receivables and payables, and can be downloaded as Markdown or Excel.")
    return ToolResult(summary, blocks, data={"revenue": summary_rows["Revenue"]["current"]},
                      accessed={"ledger_accounts": len(data["accounts"]),
                                "budget_lines": len(data["budget"]["departments"])})


@tool("finance.department_spending", title="Spending by department", args=Period,
      permissions=("finance.read", "finance.dept.read"),
      description="Operating spend per department and category for a period, with the previous period.",
      plan=("Sum posted supplier invoices and approved expenses per department.",
            "Compare with the previous period."), link="/finance",
      examples=("Show spending by department this quarter", "Which department spent the most last month?",
                "Department-wise expenditure"))
def department_spending(ctx: ToolContext, args: Period) -> ToolResult:
    data = ctx.core.finance.department_spending(ctx.p, args.period)
    rows = sorted(data["departments"], key=lambda d: -d["spend"])
    columns = [col("department", "Department"), col("spend", "Spend", "currency"),
               col("previous_spend", "Previous period", "currency"), col("change_pct", "Change", "percent")]
    if data["payroll_included"]:
        columns.append(col("payroll", "Payroll (simulated records)", "currency"))
    blocks = [kpis([kpi("Total spend", data["total_spend"], "currency"), kpi("Departments", len(rows))],
                   title=data["period"]["label"]),
              chart("Spend by department", "bar", "department",
                    [{"key": "spend", "label": "Spend", "format": "currency"}], rows),
              table("Spend by department", columns, rows, totals={"spend": data["total_spend"]},
                    link="/finance", note=data["note"])]
    summary = f"{data['period']['label']}: operating spend is {eur(data['total_spend'])}"
    if rows and rows[0]["spend"]:
        summary += f"; the highest is {rows[0]['department']} with {eur(rows[0]['spend'])}"
    return ToolResult(summary + ".", blocks, accessed={"departments": len(rows)})


@tool("finance.trial_balance", title="General ledger overview", args=Period, permissions=FIN,
      description="Movement and balance per ledger account for a period.",
      plan=("Read the ledger.", "Total debits and credits per account."), link="/finance/ledger",
      examples=("Show the general ledger overview", "Trial balance for last month", "Chart of accounts balances"))
def trial_balance(ctx: ToolContext, args: Period) -> ToolResult:
    data = ctx.core.finance.trial_balance(ctx.p, args.period)
    blocks = [kpis([kpi("Debits", data["totals"]["debit"], "currency"),
                    kpi("Credits", data["totals"]["credit"], "currency")], title=data["period"]["label"]),
              table("Accounts", [col("code", "Account"), col("name", "Name"), col("type", "Type"),
                                 col("debit", "Debit", "currency"), col("credit", "Credit", "currency"),
                                 col("balance", "Balance to date", "currency")], data["accounts"],
                    link="/finance/ledger")]
    balanced = abs(data["totals"]["debit"] - data["totals"]["credit"]) < 0.01
    return ToolResult(f"{data['period']['label']}: debits {eur(data['totals']['debit'])} and credits "
                      f"{eur(data['totals']['credit'])} across {plural(len(data['accounts']), 'account')}; the ledger "
                      f"{'balances' if balanced else 'does not balance'}.", blocks,
                      accessed={"ledger_accounts": len(data["accounts"])})


# ---------------------------------------------------------------------------------------------- expenses
class ListExpenses(BaseModel):
    status: str | None = Field(None, description="submitted, approved, rejected or reimbursed")
    period: str | None = None
    mine: bool = Field(False, description="Only the caller's own expenses")
    department_id: str | None = None
    category: str | None = None


@tool("finance.list_expenses", title="List expenses", args=ListExpenses,
      permissions=("expenses.submit", "finance.dept.read", "finance.read"),
      description="Expenses the caller may see (own, own department, or all for finance).",
      plan=("Read the expenses within your scope.", "Total the amounts."), link="/finance/expenses",
      examples=("Show my expenses", "List expenses waiting for approval", "Travel expenses this quarter"))
def list_expenses(ctx: ToolContext, args: ListExpenses) -> ToolResult:
    result = ctx.core.finance.list_expenses(ctx.p, status=args.status, period=args.period, mine=args.mine,
                                            department_id=args.department_id, category=args.category, page_size=500)
    blocks = [kpis([kpi("Expenses", result["total"]), kpi("Amount", result["totals"]["amount"], "currency")]),
              table("Expenses", [col("number", "Number"), col("date", "Date", "date"), col("employee", "Employee"),
                                 col("category", "Category"), col("description", "Description"),
                                 col("amount", "Amount", "currency"), col("status", "Status", "status")],
                    result["items"], total_rows=result["total"], totals={"amount": result["totals"]["amount"]},
                    link=link("/finance/expenses", status=args.status, mine=args.mine, category=args.category))]
    scope = "of your own " if args.mine else ""
    return ToolResult(f"{plural(result['total'], 'expense')} {scope}found, {eur(result['totals']['amount'])} in "
                      "total.", blocks, data={"count": result["total"]}, accessed={"expenses": result["total"]})


class RecordExpense(BaseModel):
    amount: float = Field(description="Amount in EUR")
    description: str = Field(description="What the expense was for")
    category: str = Field("other", description=f"One of: {', '.join(EXPENSE_CATEGORIES)}")
    date: str | None = Field(None, description="Date of the expense (default today)")


def _preview_expense(ctx: ToolContext, args: RecordExpense) -> Preview:
    approval = approval_preview(ctx, "expense", args.amount, ctx.p.department_id)
    return Preview(
        title="Record an expense", summary=f"Record {eur(args.amount)} ({category_label(args.category).lower()}) "
                                           "and submit it.",
        fields=[fld("Amount", args.amount, "currency"), fld("Category", category_label(args.category)),
                fld("Description", args.description), fld("Date", args.date or ctx.today.isoformat(), "date"),
                fld("Employee", ctx.p.name)],
        args=args.model_dump(), approval=approval)


@tool("finance.record_expense", title="Record an expense", args=RecordExpense, risk="medium",
      permissions=("expenses.submit",),
      description="Records an own expense and submits it. Up to the policy limit it is approved automatically; "
                  "above it the approval chain decides.",
      plan=("Identify the finance module.", "Check the expense policy for the amount.",
            "Show the expense for confirmation.", "Record and submit it.", "Re-read the record to verify."),
      link="/finance/expenses", preview=_preview_expense,
      examples=("Record an expense of EUR 84 for a client lunch", "Log a EUR 640 train ticket to Munich",
                "Submit my hotel receipt, 210 euros"))
def record_expense(ctx: ToolContext, args: RecordExpense) -> ToolResult:
    result = ctx.core.finance.create_expense(ctx.p, args.model_dump())
    expense, approval = result["record"], result["approval"]
    blocks = [record(f"Expense {expense['number']}", "expense", expense["id"],
                     [fld("Amount", expense["amount"], "currency"),
                      fld("Category", category_label(expense["category"])),
                      fld("Description", expense["description"]), fld("Date", expense["date"], "date")],
                     number=expense["number"], status=expense["status"],
                     link=link("/finance/expenses", q=expense["number"])), approval_block(approval)]
    return ToolResult(result["message"], blocks, status=result["outcome"],
                      records=[{"type": "expense", "id": expense["id"], "label": expense["number"],
                                "expect": {"amount": args.amount, "status": expense["status"],
                                           "employee_id": ctx.p.employee_id}}],
                      approval=approval, accessed={"expenses": 1})


# ---------------------------------------------------------------------------------------------- invoices: writing
class CreateInvoice(BaseModel):
    type: str = Field(description="AR (to a customer) or AP (from a supplier)")
    counterparty: str = Field(description="Customer or supplier name")
    amount: float = Field(description="Net amount in EUR")
    description: str = "Invoice amount"
    number: str | None = Field(None, description="Supplier's invoice number (AP)")
    issue_date: str | None = None
    due_date: str | None = None
    category: str | None = None
    document_id: str | None = None


def _preview_invoice(ctx: ToolContext, args: CreateInvoice) -> Preview:
    rate = ctx.core.db.scalar("SELECT vat_rate FROM companies WHERE id = ?", (ctx.p.company_id,), 22.0)
    vat = round(args.amount * rate / 100, 2)
    kind = "customer invoice (receivable)" if args.type.upper() == "AR" else "supplier invoice (payable)"
    return Preview(
        title=f"Create a {kind}", summary=f"Create a draft {kind} for {args.counterparty}: {eur(args.amount)} net.",
        fields=[fld("Type", args.type.upper()), fld("Counterparty", args.counterparty),
                fld("Net", args.amount, "currency"), fld(f"VAT {rate:g}%", vat, "currency"),
                fld("Total", round(args.amount + vat, 2), "currency"), fld("Description", args.description),
                fld("Number", args.number or "assigned on creation"),
                fld("Issue date", args.issue_date or ctx.today.isoformat(), "date"), fld("Saved as", "draft")],
        args=args.model_dump(),
        warnings=["The invoice is saved as a draft; it enters the ledger only when it is posted."])


@tool("finance.create_invoice", title="Create an invoice", args=CreateInvoice, risk="medium",
      permissions=("finance.manage",),
      description="Creates a draft customer (AR) or supplier (AP) invoice.",
      plan=("Identify the finance module.", "Resolve the customer or supplier.", "Compute VAT and the total.",
            "Show the invoice for confirmation.", "Create the draft and re-read it."),
      link="/finance/invoices", preview=_preview_invoice,
      examples=("Create an invoice for Solara Hotels for EUR 12,000", "Add a supplier invoice from Orbis Packaging, "
                                                                      "EUR 3,400",))
def create_invoice(ctx: ToolContext, args: CreateInvoice) -> ToolResult:
    invoice = ctx.core.finance.create_invoice(ctx.p, {
        "type": args.type, "counterparty": args.counterparty, "net": args.amount, "description": args.description,
        "number": args.number, "issue_date": args.issue_date, "due_date": args.due_date,
        "category": args.category, "document_id": args.document_id, "status": "draft"})
    blocks = [record(f"Invoice {invoice['number']}", "invoice", invoice["id"],
                     [fld("Counterparty", invoice["counterparty"]), fld("Net", invoice["net"], "currency"),
                      fld("VAT", invoice["vat"], "currency"), fld("Total", invoice["total"], "currency"),
                      fld("Due", invoice["due_date"], "date")], number=invoice["number"], status=invoice["status"],
                     link=f"/finance/invoices/{invoice['id']}")]
    return ToolResult(f"Draft invoice {invoice['number']} for {invoice['counterparty']} was created: "
                      f"{eur(invoice['total'])} including VAT. It is a draft and has not been posted to the ledger.",
                      blocks, status="drafted",
                      records=[{"type": "invoice", "id": invoice["id"], "label": invoice["number"],
                                "expect": {"net": args.amount, "status": "draft", "type": args.type.upper()}}],
                      accessed={"invoices": 1})


class InvoiceAction(BaseModel):
    number: str = Field(description="Invoice number, e.g. INV-2026-0142")
    action: str = Field(description="send (post a draft) or void")


def _preview_invoice_action(ctx: ToolContext, args: InvoiceAction) -> Preview:
    invoice = ctx.core.finance.get_invoice(ctx.p, args.number)
    verb = "Post" if args.action == "send" else "Void"
    return Preview(title=f"{verb} invoice {invoice['number']}",
                   summary=f"{verb} {invoice['number']} ({invoice['counterparty']}, {eur(invoice['total'])}).",
                   fields=[fld("Invoice", invoice["number"]), fld("Counterparty", invoice["counterparty"]),
                           fld("Total", invoice["total"], "currency"), fld("Current status", invoice["status"]),
                           fld("New status", "sent" if args.action == "send" else "void")],
                   args={"number": invoice["number"], "action": args.action})


@tool("finance.update_invoice_status", title="Post or void an invoice", args=InvoiceAction, risk="medium",
      permissions=("finance.manage",), description="Posts a draft invoice to the ledger, or voids an unpaid invoice.",
      plan=("Find the invoice.", "Check that its status allows the change.", "Show the change for confirmation.",
            "Apply it and re-read the invoice."), link="/finance/invoices", preview=_preview_invoice_action,
      examples=("Send invoice INV-2026-0150", "Void invoice INV-2026-0003"))
def update_invoice_status(ctx: ToolContext, args: InvoiceAction) -> ToolResult:
    if args.action == "send":
        invoice = ctx.core.finance.send_invoice(ctx.p, args.number)
        text = f"{invoice['number']} was posted to the ledger and is now {invoice['status']}."
    elif args.action == "void":
        invoice = ctx.core.finance.void_invoice(ctx.p, args.number, "Voided through the agent.")
        text = f"{invoice['number']} was voided."
    else:
        raise Invalid("action must be 'send' or 'void'.")
    return ToolResult(text, [record(f"Invoice {invoice['number']}", "invoice", invoice["id"],
                                    [fld("Counterparty", invoice["counterparty"]),
                                     fld("Total", invoice["total"], "currency")], number=invoice["number"],
                                    status=invoice["status"], link=f"/finance/invoices/{invoice['id']}")],
                      records=[{"type": "invoice", "id": invoice["id"], "label": invoice["number"],
                                "expect": {"status": invoice["base_status"]}}], accessed={"invoices": 1})


class RecordPayment(BaseModel):
    number: str = Field(description="Invoice number")
    amount: float | None = Field(None, description="Defaults to the open balance")


def _preview_payment(ctx: ToolContext, args: RecordPayment) -> Preview:
    invoice = ctx.core.finance.get_invoice(ctx.p, args.number)
    amount = args.amount if args.amount is not None else invoice["balance"]
    outgoing = invoice["type"] == "AP"
    approval = approval_preview(ctx, "payment", amount, invoice["department_id"]) if outgoing else None
    return Preview(
        title=f"Record a payment {'to' if outgoing else 'from'} {invoice['counterparty']}",
        summary=f"Record {eur(amount)} {'paid for' if outgoing else 'received on'} {invoice['number']}.",
        fields=[fld("Invoice", invoice["number"]), fld("Counterparty", invoice["counterparty"]),
                fld("Open balance", invoice["balance"], "currency"), fld("Payment", amount, "currency"),
                fld("Direction", "outgoing (supplier payment)" if outgoing else "incoming (customer receipt)")],
        args={"number": invoice["number"], "amount": amount}, approval=approval, warnings=[PAYMENT_NOTE])


@tool("finance.record_payment", title="Record a payment", args=RecordPayment, risk="high",
      permissions=("finance.manage",),
      description="Records a payment against an invoice (internal record only: no bank transfer). A supplier "
                  "payment goes to the approval chain first.",
      plan=("Find the invoice and its open balance.", "Check the payment approval policy.",
            "Show the payment for confirmation.", "Record it, or submit it for approval if it is a supplier payment.",
            "Re-read the invoice to verify."), link="/finance/invoices", preview=_preview_payment,
      examples=("Record a payment for INV-2026-0142", "Mark BILL-2026-0007 as paid", "Pay invoice MER-51234"))
def record_payment(ctx: ToolContext, args: RecordPayment) -> ToolResult:
    result = ctx.core.finance.record_payment(ctx.p, args.number, amount=args.amount)
    invoice = ctx.core.finance.get_invoice(ctx.p, args.number)
    blocks: list[dict[str, Any]] = [record(
        f"Invoice {invoice['number']}", "invoice", invoice["id"],
        [fld("Counterparty", invoice["counterparty"]), fld("Total", invoice["total"], "currency"),
         fld("Paid", invoice["paid_amount"], "currency"), fld("Open balance", invoice["balance"], "currency")],
        number=invoice["number"], status=invoice["status"], link=f"/finance/invoices/{invoice['id']}")]
    if result["approval"]:
        blocks.append(approval_block(result["approval"]))
    expect = {"status": invoice["base_status"]} if result["outcome"] != "submitted_for_approval" else \
        {"paid_amount": invoice["paid_amount"]}
    return ToolResult(result["message"], blocks, status=result["outcome"], approval=result["approval"],
                      records=[{"type": "invoice", "id": invoice["id"], "label": invoice["number"],
                                "expect": expect}], accessed={"invoices": 1})


class SetBudget(BaseModel):
    department_id: str = Field(description="Department id")
    category: str = Field(description=f"One of: {', '.join(EXPENSE_CATEGORIES)}")
    amount: float = Field(description="New budget in EUR")
    period: str | None = Field(None, description="A quarter: this_quarter (default), YYYY-Qn")


def _preview_budget(ctx: ToolContext, args: SetBudget) -> Preview:
    year, quarter = quarter_from_period(args.period, ctx.today) or (ctx.today.year, (ctx.today.month - 1) // 3 + 1)
    department = ctx.core.finance.department_name(args.department_id) or args.department_id
    current = ctx.core.db.scalar(
        "SELECT amount FROM budgets WHERE company_id = ? AND department_id = ? AND category = ? AND fiscal_year = ? "
        "AND quarter = ?", (ctx.p.company_id, args.department_id, args.category, year, quarter))
    return Preview(
        title="Change a budget",
        summary=f"Set the {department} {category_label(args.category).lower()} budget for Q{quarter} {year} to "
                f"{eur(args.amount)}.",
        fields=[fld("Department", department), fld("Category", category_label(args.category)),
                fld("Quarter", f"Q{quarter} {year}"),
                fld("Current budget", current if current is not None else "none", "currency" if current else "text"),
                fld("New budget", args.amount, "currency")],
        args={**args.model_dump(), "period": f"{year}-Q{quarter}"},
        approval=approval_preview(ctx, "budget", args.amount, args.department_id))


@tool("finance.set_budget", title="Create or change a budget", args=SetBudget, risk="high",
      permissions=("finance.manage",),
      description="Proposes a budget line for a department, category and quarter. High risk: it is applied only "
                  "after the approval chain approves it.",
      plan=("Identify the finance module.", "Read the current budget line.", "Check the budget approval policy.",
            "Show the change for confirmation.", "Submit it for approval.", "Record the operation."),
      link="/finance/budgets", preview=_preview_budget,
      examples=("Increase the Sales marketing budget to EUR 40,000 this quarter",
                "Set the HR training budget for Q1 2027 to 12,000 euros"))
def set_budget(ctx: ToolContext, args: SetBudget) -> ToolResult:
    year, quarter = quarter_from_period(args.period, ctx.today) or (ctx.today.year, (ctx.today.month - 1) // 3 + 1)
    result = ctx.core.finance.set_budget(ctx.p, {"department_id": args.department_id, "category": args.category,
                                                 "amount": args.amount, "fiscal_year": year, "quarter": quarter})
    blocks = [approval_block(result["approval"])] if result["approval"] else []
    blocks.insert(0, notice(result["message"], "info" if result["outcome"] == "submitted_for_approval"
                            else "success"))
    return ToolResult(result["message"], blocks, status=result["outcome"], approval=result["approval"],
                      data={"decides": who_decides(result["approval"])}, accessed={"budget_lines": 1})
