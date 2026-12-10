"""Session, companies, reference data, dashboard, search, notifications and cross-department analytics."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, Response

from .. import __version__
from ..core import Core
from ..permissions import ROLES, Principal
from ..services import ledger
from ..services.admin import RISK_TIERS
from ..services.approvals import REQUEST_TYPES
from ..services.documents import CLASSIFICATIONS, DOC_TYPES
from ..services.finance import EXPENSE_STATUSES, INVOICE_STATUSES
from ..services.hr import CANDIDATE_STAGES, LEAVE_TYPES
from ..services.platform import SESSION_COOKIE
from ..services.procurement import PO_STATUSES, REQUISITION_STATUSES
from ..services.projects import TASK_STATUSES
from ..services.sales import STAGES
from ..util import PERIOD_KEYS, resolve_period
from . import schemas as s
from .deps import PUBLIC, SIGNED_IN, CoreDep, UserDep, perm

router = APIRouter(prefix="/api")


def _set_cookie(response: Response, value: str, hours: int) -> None:
    response.set_cookie(SESSION_COOKIE, value, max_age=hours * 3600, httponly=True, samesite="lax", path="/")


# ---------------------------------------------------------------------------------------------- session
@router.get("/health", response_model=s.Health, tags=["Session"], openapi_extra=PUBLIC,
            summary="Liveness, version and which engine answers the agent")
def health(c: Core = CoreDep) -> dict:
    status = c.models.status()
    return {"status": "ok", "version": __version__, "engine": status["engine"], "engine_label": status["label"]}


@router.get("/auth/users", response_model=list[s.DemoUser], tags=["Session"], openapi_extra=PUBLIC,
            summary="Demo users that can sign in (no passwords: demo sign-in)")
def demo_users(c: Core = CoreDep) -> list[dict]:
    return c.auth.demo_users()


@router.post("/auth/login", response_model=s.SessionInfo, tags=["Session"], openapi_extra=PUBLIC,
             summary="Sign in as a demo user; sets the signed HttpOnly session cookie")
def login(body: s.LoginIn, response: Response, c: Core = CoreDep) -> dict:
    cookie, p = c.auth.login(body.user_id)
    _set_cookie(response, cookie, c.settings.session_hours)
    return c.auth.me(p)


@router.post("/auth/logout", response_model=s.Ok, tags=["Session"], openapi_extra=PUBLIC, summary="Sign out")
def logout(request: Request, response: Response, c: Core = CoreDep) -> dict:
    c.auth.logout(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/auth/me", response_model=s.SessionInfo, tags=["Session"], openapi_extra=SIGNED_IN,
            summary="The signed-in user, active company and permission keys")
def me(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.auth.me(p)


@router.post("/auth/switch-company", response_model=s.SessionInfo, tags=["Session"], openapi_extra=SIGNED_IN,
             summary="Make another company the session's active company (must be a member)")
def switch_company(body: s.SwitchCompanyIn, request: Request, c: Core = CoreDep) -> dict:
    return c.auth.me(c.auth.switch_company(request.cookies.get(SESSION_COOKIE), body.company_id))


@router.get("/companies", response_model=list[s.CompanyBrief], tags=["Session"], openapi_extra=SIGNED_IN,
            summary="Companies the user belongs to")
def companies(c: Core = CoreDep, p: Principal = UserDep) -> list[dict]:
    return c.companies.for_user(p.user_id)


@router.post("/companies", response_model=s.Company, tags=["Session"], openapi_extra=SIGNED_IN,
             summary="Create an empty company; the caller becomes its Administrator")
def create_company(body: s.CompanyIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    company = c.companies.create(p, body.name)
    return {**company, "departments": []}


@router.get("/company", response_model=s.Company, tags=["Session"], openapi_extra=SIGNED_IN,
            summary="Profile of the active company with its departments")
def company(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.companies.get(p)


@router.patch("/company", response_model=s.Company, tags=["Session"], openapi_extra=perm("admin.manage"),
              summary="Update the company profile")
def update_company(body: s.CompanyPatch, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.companies.update(p, body.model_dump(exclude_unset=True))


@router.get("/meta", response_model=s.Meta, tags=["Session"], openapi_extra=SIGNED_IN,
            summary="Enumerations and reference lists for filters and forms")
def meta(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    today = c.clock.today()
    return {
        "departments": c.db.all("SELECT id, name, code FROM departments WHERE company_id = ? ORDER BY name",
                                (p.company_id,)),
        "periods": [{"key": key, "label": resolve_period(key, today).label} for key in PERIOD_KEYS],
        "invoice_statuses": list(INVOICE_STATUSES), "expense_statuses": list(EXPENSE_STATUSES),
        "expense_categories": ledger.EXPENSE_CATEGORIES, "revenue_categories": ledger.REVENUE_CATEGORIES,
        "leave_types": list(LEAVE_TYPES), "po_statuses": list(PO_STATUSES),
        "requisition_statuses": list(REQUISITION_STATUSES), "task_statuses": list(TASK_STATUSES),
        "deal_stages": list(STAGES), "candidate_stages": list(CANDIDATE_STAGES), "document_types": list(DOC_TYPES),
        "classifications": list(CLASSIFICATIONS), "approval_types": REQUEST_TYPES,
        "roles": [{"key": key, "name": name, "description": text} for key, name, text in ROLES],
        "risk_tiers": list(RISK_TIERS)}


# ---------------------------------------------------------------------------------------------- dashboard
@router.get("/dashboard", response_model=s.Dashboard, tags=["Dashboard"],
            openapi_extra=perm(note="Each widget carries its own `allowed`; nothing is refused as a whole."),
            summary="Executive dashboard: KPIs, charts, alerts, activity and insights")
def dashboard(period: str | None = Query(None, description="this_month, last_month, this_quarter (default), "
                                                           "last_quarter, ytd, last_12_months"),
              c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.dashboard.get(p, period)


@router.get("/dashboard/insights", response_model=list[s.Insight], tags=["Dashboard"], openapi_extra=SIGNED_IN,
            summary="Rule-computed insights the caller may see, each with its numbers and a drill-down link")
def insights(period: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> list[dict]:
    return c.dashboard.insights(p, period)


@router.get("/attention", response_model=s.Attention, tags=["Dashboard"], openapi_extra=SIGNED_IN,
            summary="What needs the caller's attention (approvals, own tasks, role-specific queues)")
def attention(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.analytics.attention(p)


@router.get("/search", response_model=s.SearchResults, tags=["Dashboard"],
            openapi_extra=perm(note="Results are limited to record types and scopes the caller may read."),
            summary="Global search across records (command palette)")
def search(q: str = Query("", description="At least two characters"), limit: int = 6, c: Core = CoreDep,
           p: Principal = UserDep) -> dict:
    return c.search.search(p, q, limit)


@router.get("/notifications", response_model=s.NotificationList, tags=["Dashboard"], openapi_extra=SIGNED_IN,
            summary="The caller's notifications")
def notifications(unread_only: bool = False, limit: int = 50, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.notifications.list(p, unread_only=unread_only, limit=limit)


@router.post("/notifications/read-all", response_model=s.NotificationList, tags=["Dashboard"],
             openapi_extra=SIGNED_IN, summary="Mark all own notifications as read")
def read_all(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.notifications.mark_read(p)


@router.post("/notifications/{notification_id}/read", response_model=s.NotificationList, tags=["Dashboard"],
             openapi_extra=SIGNED_IN, summary="Mark one own notification as read")
def read_one(notification_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.notifications.mark_read(p, notification_id)


# ---------------------------------------------------------------------------------------------- analytics
@router.get("/analytics/recruitment-vs-budget", tags=["Analytics"],
            openapi_extra=perm("finance.read", "finance.dept.read (HR department)"),
            summary="Recruitment spend against the quarterly budget and its effect on HR and company budgets")
def recruitment_vs_budget(fiscal_year: int | None = None, quarter: int | None = None, c: Core = CoreDep,
                          p: Principal = UserDep) -> dict:
    return c.analytics.recruitment_vs_budget(p, fiscal_year=fiscal_year, quarter=quarter)


@router.get("/analytics/headcount-vs-revenue", tags=["Analytics"], openapi_extra=perm("finance.read"),
            summary="Quarterly headcount growth against revenue growth")
def headcount_vs_revenue(quarters: int = 5, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.analytics.headcount_vs_revenue(p, quarters)


@router.get("/analytics/supplier-risk", tags=["Analytics"],
            openapi_extra=perm("procurement.read", note="plus finance.read or finance.ap_po.read for invoices"),
            summary="Suppliers with overdue deliveries and outstanding invoices")
def supplier_risk(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.analytics.supplier_risk(p)


@router.get("/analytics/department-scorecards", tags=["Analytics"], openapi_extra=perm("operations.read"),
            summary="One row per department across HR, finance, projects and approvals")
def department_scorecards(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.analytics.department_scorecards(p)
