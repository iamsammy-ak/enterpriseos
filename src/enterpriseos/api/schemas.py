"""Pydantic models of the API (the source of ``/openapi.json`` and of ``docs/API.md``).

Response models allow extra keys: services may add informative fields without breaking clients, while the fields
declared here are the stable contract. Money is EUR as decimal numbers, dates are ``YYYY-MM-DD``, timestamps are
ISO-8601 UTC.
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class Model(BaseModel):
    model_config = ConfigDict(extra="allow")


class Page(Model, Generic[T]):
    """A page of a server-side filtered and sorted list."""

    items: list[T]
    total: int
    page: int = 1
    page_size: int = 50
    totals: dict[str, float] | None = None


class PeriodInfo(Model):
    key: str
    label: str
    start: str
    end: str
    previous_start: str
    previous_end: str
    previous_label: str
    to_date: bool = False


class ErrorInfo(Model):
    code: str
    message: str


class ErrorBody(Model):
    error: ErrorInfo


class Ok(Model):
    ok: bool = True


# ---------------------------------------------------------------------------------------------- identity
class DemoUser(Model):
    id: str
    name: str
    email: str
    title: str | None = None
    role: str
    role_name: str
    department: str | None = None
    company_id: str
    company: str


class LoginIn(BaseModel):
    user_id: str


class CompanyBrief(Model):
    id: str
    name: str
    is_demo: bool = False
    role: str | None = None
    role_name: str | None = None


class UserInfo(Model):
    id: str
    name: str
    email: str
    title: str | None = None
    role: str
    role_name: str
    employee_id: str | None = None
    department_id: str | None = None
    department: str | None = None


class SessionInfo(Model):
    """Who is signed in, the active company and the permission keys the UI may use to shape itself."""

    user: UserInfo
    company: CompanyBrief
    companies: list[CompanyBrief]
    permissions: list[str]
    today: str
    reference_date: str


class CompanyIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class SwitchCompanyIn(BaseModel):
    company_id: str


class DepartmentInfo(Model):
    id: str
    name: str
    code: str | None = None
    head_employee_id: str | None = None
    head: str | None = None
    headcount: int = 0


class Company(Model):
    id: str
    name: str
    legal_name: str | None = None
    industry: str | None = None
    country: str | None = None
    city: str | None = None
    currency: str = "EUR"
    vat_rate: float = 22.0
    description: str | None = None
    is_demo: bool = False
    departments: list[DepartmentInfo] = []


class CompanyPatch(BaseModel):
    name: str | None = None
    legal_name: str | None = None
    industry: str | None = None
    country: str | None = None
    city: str | None = None
    description: str | None = None


class Health(Model):
    status: str
    version: str
    engine: str
    engine_label: str


class Notification(Model):
    id: str
    kind: str
    title: str
    body: str | None = None
    link: str | None = None
    severity: str = "info"
    read_at: str | None = None
    created_at: str


class NotificationList(Model):
    items: list[Notification]
    unread: int


# ---------------------------------------------------------------------------------------------- approvals
class ApprovalStep(Model):
    id: str
    position: int
    approver_role: str
    role_name: str
    status: str = Field(description="waiting | pending | approved | rejected | skipped")
    escalated_from: str | None = Field(None, description="Policy role this step was escalated from, if any.")
    approvers: list[str] = Field([], description="Names of the people who can decide this step.")
    decided_by: str | None = None
    decided_by_name: str | None = None
    decided_at: str | None = None
    comment: str | None = None


class Approval(Model):
    id: str
    number: str
    request_type: str
    type_label: str
    subject_type: str
    subject_id: str | None = None
    title: str
    requester_id: str
    requester_name: str
    department_id: str | None = None
    department: str | None = None
    amount: float | None = None
    status: str = Field(description="pending | approved | rejected | withdrawn")
    policy_rule: str | None = None
    auto_approved: bool = False
    payload: dict[str, Any] | None = None
    channel: str = "ui"
    submitted_at: str
    decided_at: str | None = None
    steps: list[ApprovalStep] = []
    current_step: int | None = None
    waiting_for: list[str] = []
    waiting_for_role: str | None = None
    can_decide: bool = False
    can_withdraw: bool = False


class ApprovalCounts(Model):
    pending: int = 0
    approved: int = 0
    rejected: int = 0
    withdrawn: int = 0
    to_decide: int = 0
    mine_pending: int = 0


class DecisionIn(BaseModel):
    decision: str = Field(description="approve | reject")
    comment: str | None = Field(None, max_length=1000)


class Policy(Model):
    id: str
    request_type: str
    type_label: str
    name: str
    min_amount: float = 0
    max_amount: float | None = None
    approver_roles: list[str] = []
    approver_role_names: list[str] = []
    active: bool = True
    rule: str


class PolicyChangeIn(BaseModel):
    name: str | None = None
    min_amount: float | None = None
    max_amount: float | None = None
    approver_roles: list[str] | None = None
    active: bool | None = None


class ActionOutcome(Model):
    """Result of a write that may need approval.

    ``outcome``: ``executed`` (done and recorded) · ``auto_approved`` (policy approved it automatically) ·
    ``submitted_for_approval`` (nothing has changed yet; ``approval`` says who decides) · ``drafted``.
    """

    outcome: str
    message: str
    record_type: str
    record: dict[str, Any] | None = None
    approval: Approval | None = None


class PolicyChangeOutcome(Model):
    outcome: str
    message: str
    approval: Approval
    policy: Policy


# ---------------------------------------------------------------------------------------------- finance
class InvoiceLine(Model):
    id: str | None = None
    description: str
    quantity: float = 1
    unit_price: float
    amount: float | None = None


class Payment(Model):
    id: str
    date: str
    amount: float
    direction: str
    method: str | None = None
    reference: str | None = None
    approval_request_id: str | None = None


class Invoice(Model):
    id: str
    type: str = Field(description="AR (receivable) or AP (payable)")
    number: str
    counterparty: str
    customer_id: str | None = None
    supplier_id: str | None = None
    issue_date: str
    due_date: str
    net: float
    vat: float
    total: float
    paid_amount: float = 0
    balance: float = 0
    status: str = Field(description="draft | sent | partially_paid | paid | overdue | void (overdue is computed)")
    base_status: str | None = None
    days_overdue: int = 0
    po_id: str | None = None
    po_number: str | None = None
    department_id: str | None = None
    department: str | None = None
    category: str | None = None
    description: str | None = None
    payment_terms: str | None = None
    source: str = "manual"
    simulated: bool = False
    lines: list[InvoiceLine] | None = None
    payments: list[Payment] | None = None
    pending_payment_requests: list[dict[str, Any]] | None = None
    payment_note: str | None = None


class InvoiceLineIn(BaseModel):
    description: str = "Item"
    quantity: float = 1
    unit_price: float


class InvoiceIn(BaseModel):
    type: str = Field(description="AR or AP")
    counterparty: str | None = Field(None, description="Customer (AR) or supplier (AP) name.")
    customer_id: str | None = None
    supplier_id: str | None = None
    number: str | None = Field(None, description="Supplier's invoice number for AP; generated for AR.")
    issue_date: str | None = None
    due_date: str | None = None
    payment_terms_days: int | None = None
    lines: list[InvoiceLineIn] = []
    net: float | None = Field(None, description="Used when no lines are given.")
    vat_rate: float | None = None
    category: str | None = None
    department_id: str | None = None
    po_id: str | None = None
    description: str | None = None
    status: str = Field("draft", description="draft or sent")


class InvoicePatch(BaseModel):
    description: str | None = None
    category: str | None = None
    department_id: str | None = None
    number: str | None = None
    issue_date: str | None = None
    due_date: str | None = None
    lines: list[InvoiceLineIn] | None = None


class VoidIn(BaseModel):
    reason: str | None = None


class PaymentIn(BaseModel):
    amount: float | None = Field(None, description="Defaults to the open balance.")
    date: str | None = None
    method: str = "bank_transfer"
    reference: str | None = None


class Expense(Model):
    id: str
    number: str
    employee_id: str
    employee: str | None = None
    department_id: str | None = None
    department: str | None = None
    category: str
    description: str
    merchant: str | None = None
    date: str
    amount: float
    status: str = Field(description="draft | submitted | approved | rejected | reimbursed")
    approval_request_id: str | None = None
    source: str = "manual"
    simulated: bool = False
    approval: Approval | None = None


class ExpenseIn(BaseModel):
    amount: float
    category: str = "other"
    description: str
    merchant: str | None = None
    date: str | None = None
    employee_id: str | None = Field(None, description="Finance only: record on behalf of another employee.")
    project_id: str | None = None


class BudgetLine(Model):
    id: str | None = None
    budget_id: str | None = None
    department_id: str
    department: str | None = None
    category: str
    category_label: str | None = None
    fiscal_year: int | None = None
    quarter: int | None = None
    budget: float
    actual: float = 0
    variance: float = 0
    used_pct: float | None = None
    over_budget: bool = False


class BudgetList(Model):
    fiscal_year: int
    items: list[BudgetLine]
    categories: list[str]


class BudgetIn(BaseModel):
    department_id: str
    category: str
    fiscal_year: int | None = None
    quarter: int | None = None
    amount: float
    notes: str | None = None


class BudgetDepartment(Model):
    department_id: str
    department: str
    budget: float
    actual: float
    variance: float
    used_pct: float | None = None
    over_budget: bool = False


class BudgetVsActual(Model):
    fiscal_year: int
    quarter: int
    label: str
    start: str
    end: str
    actual_through: str
    to_date: bool
    elapsed_pct: float
    departments: list[BudgetDepartment]
    lines: list[BudgetLine]
    totals: dict[str, Any]
    note: str


class AgeingBucket(Model):
    key: str
    label: str
    count: int
    amount: float


class Ageing(Model):
    type: str
    as_of: str
    buckets: list[AgeingBucket]
    by_counterparty: list[dict[str, Any]]
    total_outstanding: float
    total_overdue: float
    overdue_count: int
    invoice_count: int


class MonthPoint(Model):
    month: str
    label: str
    revenue: float
    expenses: float
    net_profit: float
    partial: bool = False


class FinanceOverview(Model):
    period: PeriodInfo
    revenue: float
    expenses: float
    net_profit: float
    margin_pct: float | None = None
    previous: dict[str, float]
    cash_received: float
    cash_paid: float
    receivables_outstanding: float
    receivables_overdue: float
    payables_outstanding: float
    payables_overdue: float
    monthly: list[MonthPoint]
    expenses_by_account: list[dict[str, Any]]
    revenue_by_account: list[dict[str, Any]]
    payment_note: str


class LedgerEntry(Model):
    id: int
    journal_id: str
    date: str
    account_code: str
    account_name: str | None = None
    account_type: str | None = None
    debit: float
    credit: float
    memo: str | None = None
    source_type: str
    source_id: str | None = None
    department: str | None = None


class TrialBalance(Model):
    period: PeriodInfo
    accounts: list[dict[str, Any]]
    totals: dict[str, float]


class DepartmentSpending(Model):
    period: PeriodInfo
    departments: list[dict[str, Any]]
    total_spend: float
    payroll_included: bool
    note: str


class FinancialReport(Model):
    title: str
    period: PeriodInfo
    generated_at: str
    summary: list[dict[str, Any]]
    margin_pct: float | None = None
    accounts: list[dict[str, Any]]
    budget: dict[str, Any]
    receivables: Ageing
    payables: Ageing
    payment_note: str


# ---------------------------------------------------------------------------------------------- HR
class Employee(Model):
    """Directory record: never contains salary or personal data."""

    id: str
    number: str | None = None
    name: str
    first_name: str | None = None
    last_name: str | None = None
    email: str
    title: str
    department_id: str | None = None
    department: str | None = None
    manager_id: str | None = None
    manager: str | None = None
    location: str | None = None
    employment_type: str | None = None
    status: str = "active"
    hire_date: str | None = None
    simulated: bool = False


class EmployeeProfile(Employee):
    """A profile filtered for the caller: ``restricted`` lists the field groups that were withheld
    (``salary``, ``personal``, ``hr_record``)."""

    termination_date: str | None = None
    direct_reports: list[dict[str, Any]] = []
    salary: float | None = None
    personal: dict[str, Any] | None = None
    leave_balance: dict[str, Any] | None = None
    upcoming_leave: list[dict[str, Any]] | None = None
    restricted: list[str] = []


class EmployeeIn(BaseModel):
    name: str
    email: str
    title: str = "Employee"
    department_id: str
    manager_id: str | None = None
    location: str | None = None
    employment_type: str = "full_time"
    hire_date: str | None = None
    salary: float = 0


class SalaryChangeIn(BaseModel):
    new_salary: float
    reason: str | None = None


class EmployeeChangeIn(BaseModel):
    title: str | None = None
    department_id: str | None = None
    manager_id: str | None = None
    location: str | None = None
    employment_type: str | None = None


class Organisation(Model):
    departments: list[dict[str, Any]]
    tree: list[dict[str, Any]]
    headcount: int


class Headcount(Model):
    total: int
    by_department: list[dict[str, Any]]
    by_location: list[dict[str, Any]]
    quarters: list[dict[str, Any]]


class Joiners(Model):
    period: PeriodInfo
    count: int
    previous_count: int
    items: list[Employee]
    by_department: list[dict[str, Any]]


class LeaveRequest(Model):
    id: str
    number: str
    employee_id: str
    employee: str | None = None
    employee_title: str | None = None
    department_id: str | None = None
    department: str | None = None
    leave_type: str
    start_date: str
    end_date: str
    days: float
    reason: str | None = None
    status: str = Field(description="pending | approved | rejected | cancelled")
    approval_request_id: str | None = None
    source: str = "manual"
    simulated: bool = False
    approval: Approval | None = None


class LeavePage(Page[LeaveRequest]):
    scope: str | None = Field(None, description="Whose records the caller could see.")


class OnLeave(Model):
    date: str
    count: int
    items: list[LeaveRequest]
    scope: str


class LeaveIn(BaseModel):
    start_date: str
    end_date: str | None = None
    leave_type: str = "annual"
    reason: str | None = None
    employee_id: str | None = Field(None, description="HR only: enter leave for another employee.")


class LeaveBalance(Model):
    employee_id: str
    employee: str
    year: int
    entitled: float
    carried_over: float
    used: float
    pending: float
    remaining: float


class AttendanceRow(Model):
    id: int
    employee_id: str
    employee: str | None = None
    department: str | None = None
    date: str
    status: str
    check_in: str | None = None
    check_out: str | None = None
    hours: float = 0


class AttendancePage(Page[AttendanceRow]):
    scope: str | None = None


class AttendanceReport(Model):
    period: PeriodInfo
    scope: str
    employees: list[dict[str, Any]]
    departments: list[dict[str, Any]]
    totals: dict[str, Any]


class Opening(Model):
    id: str
    number: str | None = None
    title: str
    department_id: str | None = None
    department: str | None = None
    location: str | None = None
    status: str
    openings: int = 1
    hiring_manager: str | None = None
    opened_date: str
    target_date: str | None = None
    candidates: dict[str, int] = {}
    candidate_count: int = 0
    days_open: int = 0


class Candidate(Model):
    id: str
    opening_id: str
    opening: str | None = None
    name: str
    email: str | None = None
    stage: str
    channel: str | None = None
    agency: str | None = None
    applied_date: str
    rating: int | None = None
    simulated: bool = False


class Pipeline(Model):
    openings: list[Opening]
    open_positions: int
    stages: list[dict[str, Any]]
    candidates: int


class StageIn(BaseModel):
    stage: str


class PayrollRun(Model):
    """Simulated administrative record: nothing is paid."""

    id: str
    period: str
    pay_date: str
    status: str
    employee_count: int
    gross_total: float
    employer_cost_total: float
    net_total: float
    simulated: bool = True
    by_department: list[dict[str, Any]] | None = None
    payslips: list[dict[str, Any]] | None = Field(None, description="Only for callers with payroll.manage.")
    note: str | None = None


class PayrollRuns(Model):
    items: list[PayrollRun]
    note: str


class PayrollSummary(Model):
    period: PeriodInfo
    runs: int
    gross_total: float
    employer_cost_total: float
    net_total: float
    monthly: list[dict[str, Any]]
    by_department: list[dict[str, Any]]
    simulated: bool = True
    note: str


class Payslips(Model):
    items: list[dict[str, Any]]
    note: str


class PayrollRunIn(BaseModel):
    period: str | None = Field(None, description="YYYY-MM; defaults to the current month.")


class Onboarding(Model):
    items: list[dict[str, Any]]
    scope: str


class OnboardingCreated(Model):
    created: int
    employee_id: str
    employee: str
    message: str


class DoneIn(BaseModel):
    done: bool = True


# ---------------------------------------------------------------------------------------------- procurement
class CatalogItem(Model):
    id: str
    sku: str
    name: str
    category: str
    unit: str
    typical_price: float


class Supplier(Model):
    id: str
    name: str
    country: str | None = None
    city: str | None = None
    category: str | None = None
    supplies: str | None = None
    quality_rating: float
    reliability: float
    payment_terms: str
    payment_terms_days: int
    lead_time_days: int | None = None
    defect_rate: float | None = None
    preferred: bool = False
    contract_end_date: str | None = None
    contract_days_left: int | None = None
    notes: str | None = None
    source: str = "manual"
    simulated: bool = False
    performance: dict[str, Any] = {}
    open_orders: list[dict[str, Any]] | None = None
    recent_deliveries: list[dict[str, Any]] | None = None
    spend_12_months: float | None = None
    invoices: dict[str, Any] | None = Field(None, description="Open invoice exposure; null without finance access.")


class SupplierIn(BaseModel):
    name: str
    country: str | None = None
    city: str | None = None
    category: str | None = None
    supplies: str | None = None
    quality_rating: float | None = None
    reliability: float | None = None
    payment_terms_days: int | None = None
    lead_time_days: int | None = None
    contact_name: str | None = None
    contact_email: str | None = None
    notes: str | None = None


class SupplierPerformance(Model):
    items: list[Supplier]
    suppliers_without_deliveries: int


class Quotation(Model):
    id: str
    number: str
    supplier_id: str
    supplier: str
    title: str
    date: str
    valid_until: str
    valid: bool
    delivery_days: int
    payment_terms: str
    payment_terms_days: int
    warranty_months: int | None = None
    status: str
    total: float
    unit_price: float | None = None
    quantity: float | None = None
    item_id: str | None = None
    quality_rating: float | None = None
    reliability: float | None = None
    lines: list[dict[str, Any]] = []
    simulated: bool = False


class CompareIn(BaseModel):
    quotation_ids: list[str] | None = None
    item_id: str | None = None
    latest: int = 3
    weights: dict[str, float] | None = Field(None, description="price, delivery_days, quality_rating, "
                                                               "payment_terms_days, reliability")


class Comparison(Model):
    """Weighted supplier comparison. Scores are 0-100 per criterion; ``recommendation.reasons`` explains."""

    title: str
    criteria: list[dict[str, Any]]
    items: list[dict[str, Any]]
    weights: dict[str, float]
    recommendation: dict[str, Any]
    quotations: list[dict[str, Any]]
    price_basis: str
    note: str | None = None


class OrderLineIn(BaseModel):
    item_id: str | None = None
    description: str | None = None
    quantity: float
    unit_price: float | None = Field(None, description="Defaults to the catalogue price for catalogue items.")


class RequisitionIn(BaseModel):
    title: str | None = None
    lines: list[OrderLineIn]
    justification: str | None = None
    needed_by: str | None = None


class Requisition(Model):
    id: str
    number: str
    requester_id: str
    requester: str | None = None
    department_id: str | None = None
    department: str | None = None
    title: str
    justification: str | None = None
    needed_by: str | None = None
    status: str = Field(description="draft | pending_approval | approved | rejected | converted | cancelled")
    total: float
    approval_request_id: str | None = None
    po_id: str | None = None
    source: str = "manual"
    simulated: bool = False
    created_at: str
    lines: list[dict[str, Any]] | None = None
    approval: Approval | None = None


class OrderRequisitionIn(BaseModel):
    supplier_id: str
    quotation_id: str | None = None


class PurchaseOrderIn(BaseModel):
    supplier_id: str
    lines: list[OrderLineIn]
    title: str | None = None
    department_id: str | None = None
    expected_date: str | None = None
    quotation_id: str | None = None
    requisition_id: str | None = None
    category: str | None = None
    notes: str | None = None


class PurchaseOrderPatch(BaseModel):
    """Editable fields of a draft. There is deliberately no ``status`` field."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    notes: str | None = None
    payment_terms: str | None = None
    expected_date: str | None = None
    lines: list[OrderLineIn] | None = None


class FromQuotationIn(BaseModel):
    quotation_id: str
    quantity: float | None = None
    department_id: str | None = None
    submit: bool = False


class PurchaseOrder(Model):
    id: str
    number: str
    supplier_id: str
    supplier: str | None = None
    department_id: str | None = None
    department: str | None = None
    title: str
    category: str | None = None
    order_date: str
    expected_date: str | None = None
    status: str = Field(description="draft | pending_approval | approved | issued | partially_received | "
                                    "received | rejected | cancelled")
    net: float
    vat: float
    total: float
    payment_terms: str | None = None
    approval_request_id: str | None = None
    created_by: str | None = None
    created_by_name: str | None = None
    issued_at: str | None = None
    transmitted_via: str | None = Field(None, description="Connector that confirmed transmission; null = none.")
    transmission_note: str | None = None
    source: str = "manual"
    simulated: bool = False
    lines: list[dict[str, Any]] | None = None
    deliveries: list[dict[str, Any]] | None = None
    approval: Approval | None = None


class PurchaseOrderPage(Page[PurchaseOrder]):
    by_status: list[dict[str, Any]] = []


class Delivery(Model):
    id: str
    number: str
    po_id: str | None = None
    po_number: str | None = None
    supplier_id: str
    supplier: str | None = None
    description: str | None = None
    expected_date: str
    actual_date: str | None = None
    status: str
    state: str = Field(description="scheduled | in_transit | overdue | delivered | delivered_late (computed)")
    days_late: int = 0
    quality_ok: bool | None = None
    note: str | None = None
    simulated: bool = False


class ReceiveIn(BaseModel):
    actual_date: str | None = None
    quality_ok: bool = True
    note: str | None = None


class SpendAnalysis(Model):
    period: PeriodInfo
    spend: float
    previous_spend: float
    change_pct: float | None = None
    orders: int
    by_category: list[dict[str, Any]]
    by_supplier: list[dict[str, Any]]
    by_department: list[dict[str, Any]]
    monthly: list[dict[str, Any]]
    note: str


class ProcurementOverview(Model):
    purchase_orders: list[dict[str, Any]]
    open_purchase_orders: int
    requisitions: list[dict[str, Any]]
    overdue_deliveries: int
    suppliers: int
    spend: dict[str, Any]
    contracts_expiring: list[dict[str, Any]]


# ---------------------------------------------------------------------------------------------- projects
class Project(Model):
    id: str
    code: str
    name: str
    department_id: str | None = None
    department: str | None = None
    lead_id: str | None = None
    lead: str | None = None
    sponsor: str | None = None
    status: str
    health: str = Field(description="on_track | at_risk | delayed | completed | planned | on_hold | cancelled")
    start_date: str
    end_date: str
    forecast_end_date: str | None = None
    progress_pct: int = 0
    days_late: int = 0
    stale: bool = False
    days_since_update: int | None = None
    tasks_total: int = 0
    tasks_done: int = 0
    tasks_open: int = 0
    tasks_overdue: int = 0
    tasks_blocked: int = 0
    budget: float | None = Field(None, description="Null without projects.read_all.")
    actual_cost: float | None = None
    budget_used_pct: float | None = None
    over_budget: bool | None = None
    financials_visible: bool = False
    description: str | None = None
    last_update_at: str | None = None
    last_update_note: str | None = None
    simulated: bool = False
    milestones: list[dict[str, Any]] | None = None
    tasks: list[dict[str, Any]] | None = None
    tasks_scope: str | None = None
    allocations: list[dict[str, Any]] | None = None
    can_manage: bool | None = None


class ProjectList(Model):
    items: list[Project]
    total: int
    by_health: dict[str, int]
    active: int


class ProjectPatch(BaseModel):
    status: str | None = None
    forecast_end_date: str | None = None
    actual_cost: float | None = None
    note: str | None = None


class Task(Model):
    id: str
    number: str
    title: str
    description: str | None = None
    project_id: str | None = None
    project: str | None = None
    project_code: str | None = None
    assignee_id: str | None = None
    assignee: str | None = None
    status: str = Field(description="todo | in_progress | blocked | done")
    priority: str = "medium"
    due_date: str | None = None
    estimate_hours: float = 8
    blocked_by: str | None = None
    blocked_by_number: str | None = None
    blocked_reason: str | None = None
    overdue: bool = False
    days_overdue: int = 0
    simulated: bool = False


class TaskIn(BaseModel):
    title: str
    project_id: str | None = None
    assignee_id: str | None = None
    due_date: str | None = None
    priority: str = "medium"
    description: str | None = None
    estimate_hours: float | None = None


class TaskPatch(BaseModel):
    status: str | None = None
    blocked_reason: str | None = None
    title: str | None = None
    description: str | None = None
    priority: str | None = None
    assignee_id: str | None = None
    due_date: str | None = None
    estimate_hours: float | None = None


class Allocations(Model):
    items: list[dict[str, Any]]
    people: list[dict[str, Any]]
    over_allocated: int


class Kpis(Model):
    as_of: str
    window_days: int
    on_time_delivery_rate: float | None = None
    overdue_tasks: int
    approval_cycle_days: float | None = None
    projects_active: int
    projects_delayed: int


class DepartmentPerformance(Model):
    as_of: str
    departments: list[dict[str, Any]]
    note: str


class Bottlenecks(Model):
    as_of: str
    findings: list[dict[str, Any]]
    by_severity: dict[str, int]


class DelayedProjects(Model):
    delayed: list[Project]
    stale: list[Project]
    active: int


class WeeklyReport(Model):
    title: str
    start: str
    end: str
    generated_at: str
    tasks: dict[str, Any]
    deliveries: dict[str, Any]
    approvals: dict[str, Any]
    projects: dict[str, Any]
    bottlenecks: list[dict[str, Any]]


# ---------------------------------------------------------------------------------------------- sales
class Customer(Model):
    id: str
    name: str
    country: str | None = None
    city: str | None = None
    industry: str | None = None
    segment: str | None = None
    account_manager: str | None = None
    status: str = "active"
    revenue_total: float = 0
    open_deals: int = 0
    open_invoices: int = 0
    outstanding: float = 0
    overdue: float = 0
    oldest_days_overdue: int = 0
    source: str = "manual"
    simulated: bool = False
    deals: list[dict[str, Any]] | None = None
    revenue_12_months: float | None = None
    open_invoice_list: list[dict[str, Any]] | None = None


class CustomerIn(BaseModel):
    name: str
    country: str | None = None
    city: str | None = None
    industry: str | None = None
    segment: str | None = None
    account_manager_id: str | None = None
    payment_terms_days: int | None = None
    notes: str | None = None


class Deal(Model):
    id: str
    customer_id: str
    customer: str | None = None
    title: str
    stage: str = Field(description="lead | qualified | proposal | negotiation | won | lost")
    value: float
    probability: float
    weighted_value: float = 0
    owner_id: str | None = None
    owner: str | None = None
    expected_close: str | None = None
    created_date: str | None = None
    closed_date: str | None = None
    notes: str | None = None
    simulated: bool = False


class DealIn(BaseModel):
    customer_id: str
    title: str
    value: float
    stage: str = "lead"
    expected_close: str | None = None
    owner_id: str | None = None
    notes: str | None = None


class SalesPipeline(Model):
    stages: list[dict[str, Any]]
    open_deals: int
    open_value: float
    weighted_value: float
    won_12_months: int
    won_value_12_months: float
    win_rate_pct: float | None = None
    can_manage: bool


class Forecast(Model):
    months: list[dict[str, Any]]
    weighted_total: float
    note: str


# ---------------------------------------------------------------------------------------------- documents
class Document(Model):
    id: str
    title: str
    filename: str
    ext: str
    size: int
    doc_type: str
    department_id: str | None = None
    department: str | None = None
    classification: str = Field(description="public | internal | confidential | restricted")
    owner_id: str | None = None
    owner: str | None = None
    linked_type: str | None = None
    linked_id: str | None = None
    source: str = "manual"
    simulated: bool = False
    readable: bool = Field(True, description="False when only metadata is visible to the caller.")
    extracted: dict[str, Any] | None = Field(None, description="Rule-extracted invoice fields, if any.")
    text: str | None = None
    snippet: str | None = None
    created_at: str


class DocumentPatch(BaseModel):
    title: str | None = None
    doc_type: str | None = None
    classification: str | None = None
    department_id: str | None = None
    linked_type: str | None = None
    linked_id: str | None = None


class Deleted(Model):
    deleted: bool
    id: str


# ---------------------------------------------------------------------------------------------- audit and admin
class AuditEntry(Model):
    id: int
    seq: int
    timestamp: str
    user_id: str | None = None
    user_name: str | None = None
    role: str | None = None
    channel: str = Field(description="ui | agent | workflow | integration | system")
    module: str
    action: str
    request_text: str | None = Field(None, description="What the user asked the agent, verbatim.")
    plan: list[str] | None = Field(None, description="The agent's action plan.")
    tool: str | None = None
    record_type: str | None = None
    record_id: str | None = None
    record_label: str | None = None
    data_accessed: Any | None = None
    result: str = Field(description="success | denied | failed | pending_approval | simulated")
    approval_status: str | None = None
    detail: str | None = None
    hash: str


class AuditFilters(Model):
    users: list[dict[str, Any]]
    modules: list[str]
    results: list[str]
    channels: list[str]


class AuditVerify(Model):
    ok: bool
    entries_checked: int
    last_hash: str | None = None
    problem: dict[str, Any] | None = None


class AdminUser(Model):
    id: str
    name: str
    email: str
    title: str | None = None
    role: str
    role_name: str
    employee_id: str | None = None
    department: str | None = None


class RoleIn(BaseModel):
    role: str


class PermissionMatrix(Model):
    permissions: list[dict[str, Any]]
    roles: list[dict[str, Any]]
    constraints: dict[str, Any]


class RolePermissionsIn(BaseModel):
    permissions: list[str]


class Autonomy(Model):
    tiers: list[dict[str, Any]]
    confirmation_minutes: int
    can_edit: bool


class AutonomyIn(BaseModel):
    low: str | None = Field(None, description="auto | confirm")
    medium: str | None = Field(None, description="confirm | auto")
    high: str | None = Field(None, description="Not configurable; any value other than the default is refused.")
    confirmation_minutes: int | None = None


class ModelStatus(Model):
    """Never contains a key: only ``configured`` and a masked tail per provider."""

    engine: str = Field(description="deterministic | model")
    configured: bool
    active: dict[str, str] | None = None
    label: str
    providers: list[dict[str, Any]]
    note: str


class ModelIn(BaseModel):
    provider: str
    model: str | None = None
    api_key: str | None = None
    base_url: str | None = None


class ModelTestIn(BaseModel):
    provider: str
    model: str


class ModelTest(Model):
    ok: bool
    message: str
    latency_ms: int


class SystemInfo(Model):
    version: str
    schema_version: int
    data_folder: str
    today: str
    reference_date: str
    records: dict[str, int]
    engine: str


class ResetResult(Model):
    reset: bool
    reference_date: str
    message: str


# ---------------------------------------------------------------------------------------------- dashboard, search
class Widget(Model):
    allowed: bool
    data: Any | None = None
    reason: str | None = None


class DashboardKpi(Model):
    key: str
    label: str
    allowed: bool
    format: str
    value: float | int | None = None
    previous: float | int | None = None
    change_pct: float | None = None
    detail: str | None = None
    link: str | None = None


class Dashboard(Model):
    """Every widget carries ``allowed``; restricted widgets have ``data: null`` and a ``reason``."""

    period: PeriodInfo
    as_of: str
    label: str
    personal_view: bool
    kpis: list[DashboardKpi]
    revenue_vs_expenses: Widget
    department_performance: Widget
    procurement_spending: Widget
    workforce_distribution: Widget
    outstanding_invoices: Widget
    alerts: Widget
    recent_activity: Widget
    insights: Widget
    my_work: Widget


class Insight(Model):
    key: str
    text: str
    link: str
    tone: str
    numbers: dict[str, Any]
    source: str


class SearchResults(Model):
    query: str
    groups: list[dict[str, Any]]
    total: int


class Attention(Model):
    as_of: str
    items: list[dict[str, Any]]
    total: int


class Meta(Model):
    """Enumerations and reference lists the UI needs for filters and forms."""

    departments: list[dict[str, Any]]
    periods: list[dict[str, str]]
    invoice_statuses: list[str]
    expense_statuses: list[str]
    expense_categories: list[str]
    revenue_categories: list[str]
    leave_types: list[str]
    po_statuses: list[str]
    requisition_statuses: list[str]
    task_statuses: list[str]
    deal_stages: list[str]
    candidate_stages: list[str]
    document_types: list[str]
    classifications: list[str]
    approval_types: dict[str, str]
    roles: list[dict[str, str]]
    risk_tiers: list[str]
