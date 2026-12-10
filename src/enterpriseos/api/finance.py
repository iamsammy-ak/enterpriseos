"""Finance routes: thin wrappers; every rule and permission check lives in ``FinanceService``."""

from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import Response

from ..core import Core
from ..errors import Invalid
from ..permissions import Principal
from ..services import reports
from ..services.export import to_xlsx
from . import schemas as s
from .deps import CoreDep, UserDep, export_list, perm

router = APIRouter(prefix="/api/finance", tags=["Finance"])

INVOICE_COLUMNS = [("number", "Number"), ("type", "Type"), ("counterparty", "Counterparty"),
                   ("issue_date", "Issue date"), ("due_date", "Due date"), ("net", "Net"), ("vat", "VAT"),
                   ("total", "Total"), ("paid_amount", "Paid"), ("balance", "Balance"), ("status", "Status"),
                   ("days_overdue", "Days overdue"), ("department", "Department"), ("category", "Category"),
                   ("po_number", "Purchase order"), ("source", "Source")]
EXPENSE_COLUMNS = [("number", "Number"), ("date", "Date"), ("employee", "Employee"), ("department", "Department"),
                   ("category", "Category"), ("description", "Description"), ("amount", "Amount"),
                   ("status", "Status"), ("source", "Source")]
BUDGET_COLUMNS = [("department", "Department"), ("category_label", "Category"), ("fiscal_year", "Year"),
                  ("quarter", "Quarter"), ("budget", "Budget"), ("actual", "Actual"), ("variance", "Variance"),
                  ("used_pct", "Used %")]
LEDGER_COLUMNS = [("date", "Date"), ("journal_id", "Journal"), ("account_code", "Account"),
                  ("account_name", "Account name"), ("debit", "Debit"), ("credit", "Credit"), ("memo", "Memo"),
                  ("source_type", "Source"), ("department", "Department")]
PERIOD = Query(None, description="this_month, last_month, this_quarter, last_quarter, ytd, last_12_months, "
                                 "YYYY-MM, YYYY-Qn or YYYY-MM-DD..YYYY-MM-DD")
FORMAT = Query("csv", description="csv or xlsx")


def _invoice_filters(type: str | None, status: str | None, customer_id: str | None, supplier_id: str | None,
                     department_id: str | None, period: str | None, date_from: str | None, date_to: str | None,
                     due_from: str | None, due_to: str | None, q: str | None, source: str | None,
                     po_linked: bool | None) -> dict:
    return {"type": type, "status": status, "customer_id": customer_id, "supplier_id": supplier_id,
            "department_id": department_id, "period": period, "date_from": date_from, "date_to": date_to,
            "due_from": due_from, "due_to": due_to, "q": q, "source": source, "po_linked": po_linked}


@router.get("/overview", response_model=s.FinanceOverview, openapi_extra=perm("finance.read"),
            summary="Income, expenses, cash movements, open balances and the 12-month series")
def overview(period: str | None = PERIOD, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.overview(p, period)


@router.get("/invoices", response_model=s.Page[s.Invoice],
            openapi_extra=perm("finance.read", "finance.ap_po.read (AP invoices linked to purchase orders only)"),
            summary="Invoices with filters, sorting and pagination")
def list_invoices(type: str | None = Query(None, description="AR or AP"),
                  status: str | None = Query(None, description="draft, sent, partially_paid, paid, overdue, void "
                                                               "or outstanding (= unpaid)"),
                  customer_id: str | None = None, supplier_id: str | None = None, department_id: str | None = None,
                  period: str | None = PERIOD, date_from: str | None = None, date_to: str | None = None,
                  due_from: str | None = None, due_to: str | None = None, q: str | None = None,
                  source: str | None = None, po_linked: bool | None = None,
                  sort: str | None = Query(None, description="issue_date, due_date, number, counterparty, total, "
                                                             "net, status, balance, type"),
                  order: str | None = None, page: int = 1, page_size: int = 50, c: Core = CoreDep,
                  p: Principal = UserDep) -> dict:
    filters = _invoice_filters(type, status, customer_id, supplier_id, department_id, period, date_from, date_to,
                               due_from, due_to, q, source, po_linked)
    return c.finance.list_invoices(p, **filters, sort=sort, order=order, page=page, page_size=page_size)


@router.get("/invoices/export", openapi_extra=perm("finance.read", "finance.ap_po.read"),
            summary="Export invoices (same filters) as CSV or XLSX", response_class=Response)
def export_invoices(format: str = FORMAT, type: str | None = None, status: str | None = None,
                    customer_id: str | None = None, supplier_id: str | None = None,
                    department_id: str | None = None, period: str | None = None, date_from: str | None = None,
                    date_to: str | None = None, due_from: str | None = None, due_to: str | None = None,
                    q: str | None = None, source: str | None = None, po_linked: bool | None = None,
                    c: Core = CoreDep, p: Principal = UserDep) -> Response:
    filters = _invoice_filters(type, status, customer_id, supplier_id, department_id, period, date_from, date_to,
                               due_from, due_to, q, source, po_linked)
    return export_list(c, p, "finance", lambda **kw: c.finance.list_invoices(p, **kw), INVOICE_COLUMNS, "invoices",
                       format, **filters)


@router.post("/invoices", response_model=s.Invoice, openapi_extra=perm("finance.manage"),
             summary="Create an invoice (draft or sent)")
def create_invoice(body: s.InvoiceIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.create_invoice(p, body.model_dump())


@router.get("/invoices/{invoice_id}", response_model=s.Invoice,
            openapi_extra=perm("finance.read", "finance.ap_po.read"),
            summary="One invoice with lines, payments and pending payment requests")
def get_invoice(invoice_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.get_invoice(p, invoice_id)


@router.patch("/invoices/{invoice_id}", response_model=s.Invoice, openapi_extra=perm("finance.manage"),
              summary="Edit a draft invoice")
def update_invoice(invoice_id: str, body: s.InvoicePatch, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.update_invoice(p, invoice_id, body.model_dump(exclude_unset=True))


@router.post("/invoices/{invoice_id}/send", response_model=s.Invoice, openapi_extra=perm("finance.manage"),
             summary="Post a draft invoice (AR: sent, AP: recorded); it enters the ledger")
def send_invoice(invoice_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.send_invoice(p, invoice_id)


@router.post("/invoices/{invoice_id}/void", response_model=s.Invoice, openapi_extra=perm("finance.manage"),
             summary="Void an invoice that has no payments")
def void_invoice(invoice_id: str, body: s.VoidIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.void_invoice(p, invoice_id, body.reason)


@router.post("/invoices/{invoice_id}/payments", response_model=s.ActionOutcome,
             openapi_extra=perm("finance.manage", note="A supplier payment becomes an approval request; it is "
                                                       "recorded only when approved by someone else."),
             summary="Record a payment (internal record only: no bank transfer is executed)")
def record_payment(invoice_id: str, body: s.PaymentIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.record_payment(p, invoice_id, amount=body.amount, when=body.date, method=body.method,
                                    reference=body.reference)


@router.get("/ageing", response_model=s.Ageing, openapi_extra=perm("finance.read", "finance.ap_po.read"),
            summary="Open balances by age bucket and counterparty")
def ageing(type: str = Query("AR", description="AR or AP"), c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.ageing(p, type)


# ---------------------------------------------------------------------------------------------- expenses
def _expense_filters(status: str | None, category: str | None, department_id: str | None,
                     employee_id: str | None, mine: bool, period: str | None, date_from: str | None,
                     date_to: str | None, q: str | None) -> dict:
    return {"status": status, "category": category, "department_id": department_id, "employee_id": employee_id,
            "mine": mine, "period": period, "date_from": date_from, "date_to": date_to, "q": q}


@router.get("/expenses", response_model=s.Page[s.Expense],
            openapi_extra=perm("expenses.submit (own)", "finance.dept.read (own department)", "finance.read (all)"),
            summary="Expenses the caller may see")
def list_expenses(status: str | None = None, category: str | None = None, department_id: str | None = None,
                  employee_id: str | None = None, mine: bool = False, period: str | None = PERIOD,
                  date_from: str | None = None, date_to: str | None = None, q: str | None = None,
                  sort: str | None = Query(None, description="date, amount, status, category, employee, number, "
                                                             "department"),
                  order: str | None = None, page: int = 1, page_size: int = 50, c: Core = CoreDep,
                  p: Principal = UserDep) -> dict:
    filters = _expense_filters(status, category, department_id, employee_id, mine, period, date_from, date_to, q)
    return c.finance.list_expenses(p, **filters, sort=sort, order=order, page=page, page_size=page_size)


@router.get("/expenses/export", openapi_extra=perm("expenses.submit", "finance.dept.read", "finance.read"),
            summary="Export expenses (same filters and scope) as CSV or XLSX", response_class=Response)
def export_expenses(format: str = FORMAT, status: str | None = None, category: str | None = None,
                    department_id: str | None = None, employee_id: str | None = None, mine: bool = False,
                    period: str | None = None, date_from: str | None = None, date_to: str | None = None,
                    q: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> Response:
    filters = _expense_filters(status, category, department_id, employee_id, mine, period, date_from, date_to, q)
    return export_list(c, p, "finance", lambda **kw: c.finance.list_expenses(p, **kw), EXPENSE_COLUMNS, "expenses",
                       format, **filters)


@router.post("/expenses", response_model=s.ActionOutcome,
             openapi_extra=perm("expenses.submit", note="Approved automatically up to the policy limit, otherwise "
                                                        "submitted to the approval chain."),
             summary="Record an expense and submit it")
def create_expense(body: s.ExpenseIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.create_expense(p, body.model_dump())


@router.get("/expenses/{expense_id}", response_model=s.Expense,
            openapi_extra=perm("expenses.submit (own)", "finance.dept.read", "finance.read"),
            summary="One expense with its approval request")
def get_expense(expense_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.get_expense(p, expense_id)


@router.post("/expenses/{expense_id}/reimburse", response_model=s.Expense, openapi_extra=perm("finance.manage"),
             summary="Mark an approved expense as reimbursed (internal record only)")
def reimburse(expense_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.reimburse_expense(p, expense_id)


# ---------------------------------------------------------------------------------------------- budgets
@router.get("/budgets", response_model=s.BudgetList,
            openapi_extra=perm("finance.read", "finance.dept.read (own department)"),
            summary="Budget lines with actual spend")
def list_budgets(fiscal_year: int | None = None, quarter: int | None = None, department_id: str | None = None,
                 category: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.list_budgets(p, fiscal_year=fiscal_year, quarter=quarter, department_id=department_id,
                                  category=category)


@router.get("/budgets/export", openapi_extra=perm("finance.read", "finance.dept.read"),
            summary="Export budget lines as CSV or XLSX", response_class=Response)
def export_budgets(format: str = FORMAT, fiscal_year: int | None = None, quarter: int | None = None,
                   department_id: str | None = None, category: str | None = None, c: Core = CoreDep,
                   p: Principal = UserDep) -> Response:
    def fetch(page: int = 1, page_size: int = 500, **filters: object) -> dict:
        items = c.finance.list_budgets(p, **filters)["items"]  # type: ignore[arg-type]
        return {"items": items if page == 1 else [], "total": len(items)}

    return export_list(c, p, "finance", fetch, BUDGET_COLUMNS, "budgets", format, fiscal_year=fiscal_year,
                       quarter=quarter, department_id=department_id, category=category)


@router.post("/budgets", response_model=s.ActionOutcome,
             openapi_extra=perm("finance.manage", note="High risk: applied only after the approval chain approves."),
             summary="Create or change a budget line (goes to approval)")
def set_budget(body: s.BudgetIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.set_budget(p, body.model_dump())


@router.get("/budget-vs-actual", response_model=s.BudgetVsActual,
            openapi_extra=perm("finance.read", "finance.dept.read (own department)"),
            summary="Budget against actual spend for one quarter, by department and line")
def budget_vs_actual(fiscal_year: int | None = None, quarter: int | None = None, department_id: str | None = None,
                     c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.budget_vs_actual(p, fiscal_year=fiscal_year, quarter=quarter, department_id=department_id)


# ---------------------------------------------------------------------------------------------- ledger, reports
@router.get("/ledger", response_model=s.Page[s.LedgerEntry], openapi_extra=perm("finance.read"),
            summary="General ledger entries (double entry)")
def ledger(account: str | None = None, period: str | None = PERIOD, date_from: str | None = None,
           date_to: str | None = None, source_type: str | None = None, q: str | None = None,
           sort: str | None = Query(None, description="date, account, debit, credit"), order: str | None = None,
           page: int = 1, page_size: int = 100, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.ledger_entries(p, account=account, period=period, date_from=date_from, date_to=date_to,
                                    source_type=source_type, q=q, sort=sort, order=order, page=page,
                                    page_size=page_size)


@router.get("/ledger/export", openapi_extra=perm("finance.read"), summary="Export ledger entries as CSV or XLSX",
            response_class=Response)
def export_ledger(format: str = FORMAT, account: str | None = None, period: str | None = None,
                  date_from: str | None = None, date_to: str | None = None, source_type: str | None = None,
                  q: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> Response:
    return export_list(c, p, "finance", lambda **kw: c.finance.ledger_entries(p, **kw), LEDGER_COLUMNS, "ledger",
                       format, account=account, period=period, date_from=date_from, date_to=date_to,
                       source_type=source_type, q=q)


@router.get("/ledger/accounts", response_model=s.TrialBalance, openapi_extra=perm("finance.read"),
            summary="General ledger overview: movement and balance per account")
def trial_balance(period: str | None = PERIOD, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.trial_balance(p, period)


@router.get("/department-spending", response_model=s.DepartmentSpending,
            openapi_extra=perm("finance.read", "finance.dept.read (own department)"),
            summary="Operating spend per department and category")
def department_spending(period: str | None = PERIOD, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.finance.department_spending(p, period)


@router.get("/reports/financial", response_model=s.FinancialReport, openapi_extra=perm("finance.read"),
            summary="Management report: P&L, variance, budget vs actual, ageing. `format=md|xlsx` downloads it.")
def financial_report(period: str | None = PERIOD, format: str = Query("json", description="json, md or xlsx"),
                     c: Core = CoreDep, p: Principal = UserDep):  # type: ignore[no-untyped-def]
    report = c.finance.financial_report(p, period)
    if format == "json":
        return report
    sections = reports.financial_sections(report)
    name = f"financial-report-{report['period']['start']}-to-{report['period']['end']}"
    if format == "md":
        text = reports.to_markdown(report["title"], sections, "Computed from live records. " + report["payment_note"])
        return Response(text, media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.md"'})
    if format == "xlsx":
        return Response(to_xlsx(reports.to_sheets(sections)),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})
    raise Invalid("format must be 'json', 'md' or 'xlsx'.")
