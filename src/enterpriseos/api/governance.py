"""Approvals, audit log and administration routes."""

from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import Response

from ..core import Core
from ..permissions import Principal
from . import schemas as s
from .deps import SIGNED_IN, CoreDep, UserDep, export_list, perm

router = APIRouter(prefix="/api")

APPROVAL_COLUMNS = [("number", "Number"), ("type_label", "Type"), ("title", "Request"),
                    ("requester_name", "Requested by"), ("department", "Department"), ("amount", "Amount"),
                    ("status", "Status"), ("submitted_at", "Submitted"), ("decided_at", "Decided"),
                    ("policy_rule", "Policy rule"), ("waiting_for_role", "Waiting for")]
AUDIT_COLUMNS = [("seq", "Seq"), ("timestamp", "Timestamp"), ("user_name", "User"), ("role", "Role"),
                 ("channel", "Channel"), ("module", "Module"), ("action", "Operation"),
                 ("request_text", "Request"), ("tool", "Tool"), ("record_type", "Record type"),
                 ("record_label", "Record"), ("data_accessed", "Data accessed"), ("result", "Result"),
                 ("approval_status", "Approval status"), ("detail", "Detail"), ("hash", "Hash")]
AUDIT_READ = perm("audit.read_own", "audit.read_dept", "audit.read_finance / _hr / _procurement",
                  "audit.read_all", note="Rows are limited to what the caller's audit permissions cover.")
FORMAT = Query("csv", description="csv or xlsx")


# ---------------------------------------------------------------------------------------------- approvals
@router.get("/approvals", response_model=s.Page[s.Approval], tags=["Approvals"],
            openapi_extra=perm("approvals.request (own requests)", "approvals.decide (queues of own role)",
                               "approvals.read_all (everything)"),
            summary="Approval requests the caller may see")
def list_approvals(scope: str = Query("all", description="to_decide (my queue), mine (I requested) or all"),
                   status: str | None = Query(None, description="pending, approved, rejected or withdrawn"),
                   type: str | None = Query(None, description="purchase_order, purchase_requisition, expense, "
                                                              "leave, budget, salary_change, employee_change, "
                                                              "payment, invoice, policy_change"),
                   q: str | None = None,
                   sort: str | None = Query(None, description="submitted_at, amount, status, number, type, "
                                                              "requester, department"),
                   order: str | None = None, page: int = 1, page_size: int = 50, c: Core = CoreDep,
                   p: Principal = UserDep) -> dict:
    return c.approvals.list(p, scope=scope, status=status, request_type=type, q=q, sort=sort, order=order,
                            page=page, page_size=page_size)


@router.get("/approvals/export", tags=["Approvals"], openapi_extra=perm("approvals.request", "approvals.read_all"),
            response_class=Response, summary="Export approval requests (same visibility) as CSV or XLSX")
def export_approvals(format: str = FORMAT, scope: str = "all", status: str | None = None, type: str | None = None,
                     q: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> Response:
    return export_list(c, p, "approvals", lambda **kw: c.approvals.list(p, **kw), APPROVAL_COLUMNS, "approvals",
                       format, scope=scope, status=status, request_type=type, q=q)


@router.get("/approvals/counts", response_model=s.ApprovalCounts, tags=["Approvals"], openapi_extra=SIGNED_IN,
            summary="Queue sizes for badges: visible by status, my queue, my pending requests")
def approval_counts(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.approvals.counts(p)


@router.get("/approvals/policies", response_model=list[s.Policy], tags=["Approvals"], openapi_extra=SIGNED_IN,
            summary="Approval policy: rules by request type and amount band")
def list_policies(c: Core = CoreDep, p: Principal = UserDep) -> list[dict]:
    return c.approvals.list_policies(p)


@router.post("/approvals/policies/{policy_id}/propose-change", response_model=s.PolicyChangeOutcome,
             tags=["Approvals"],
             openapi_extra=perm("approvals.policies.manage", note="High risk: the change is itself an approval "
                                                                  "request and applies only once approved."),
             summary="Propose a change to an approval rule")
def propose_policy_change(policy_id: str, body: s.PolicyChangeIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.approvals.propose_policy_change(p, policy_id, body.model_dump(exclude_unset=True))


@router.get("/approvals/{request_id}", response_model=s.Approval, tags=["Approvals"],
            openapi_extra=perm("approvals.request", "approvals.decide", "approvals.read_all"),
            summary="One approval request with its step chain")
def get_approval(request_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.approvals.get(p, request_id)


@router.post("/approvals/{request_id}/decide", response_model=s.Approval, tags=["Approvals"],
             openapi_extra=perm("approvals.decide", note="Only a person whose role the policy names for the current "
                                                         "step, and never the requester. Rejecting needs a comment."),
             summary="Approve or reject the current step")
def decide(request_id: str, body: s.DecisionIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.approvals.decide(p, request_id, body.decision, body.comment)


@router.post("/approvals/{request_id}/withdraw", response_model=s.Approval, tags=["Approvals"],
             openapi_extra=perm("approvals.request", note="Requester only, while pending."),
             summary="Withdraw an own pending request")
def withdraw(request_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.approvals.withdraw(p, request_id)


# ---------------------------------------------------------------------------------------------- audit
def _audit_filters(user_id: str | None, module: str | None, result: str | None, channel: str | None,
                   date_from: str | None, date_to: str | None, q: str | None, record_type: str | None,
                   record_id: str | None) -> dict:
    return {"user_id": user_id, "module": module, "result": result, "channel": channel, "date_from": date_from,
            "date_to": date_to, "q": q, "record_type": record_type, "record_id": record_id}


@router.get("/audit", response_model=s.Page[s.AuditEntry], tags=["Audit"], openapi_extra=AUDIT_READ,
            summary="Audit log (append-only, hash-chained)")
def audit(user_id: str | None = None, module: str | None = None,
          result: str | None = Query(None, description="success, denied, failed, pending_approval, simulated"),
          channel: str | None = Query(None, description="ui, agent, workflow, integration, system"),
          date_from: str | None = None, date_to: str | None = None, q: str | None = None,
          record_type: str | None = None, record_id: str | None = None,
          sort: str | None = Query(None, description="timestamp, user, module, action, result"),
          order: str | None = None, page: int = 1, page_size: int = 50, c: Core = CoreDep,
          p: Principal = UserDep) -> dict:
    filters = _audit_filters(user_id, module, result, channel, date_from, date_to, q, record_type, record_id)
    return c.audit.list(p, **filters, sort=sort, order=order, page=page, page_size=page_size)


@router.get("/audit/export", tags=["Audit"], openapi_extra=AUDIT_READ, response_class=Response,
            summary="Export audit entries (same scope and filters) as CSV or XLSX")
def export_audit(format: str = FORMAT, user_id: str | None = None, module: str | None = None,
                 result: str | None = None, channel: str | None = None, date_from: str | None = None,
                 date_to: str | None = None, q: str | None = None, c: Core = CoreDep,
                 p: Principal = UserDep) -> Response:
    filters = _audit_filters(user_id, module, result, channel, date_from, date_to, q, None, None)
    return export_list(c, p, "audit", lambda **kw: c.audit.list(p, **kw), AUDIT_COLUMNS, "audit-log", format,
                       **filters)


@router.get("/audit/filters", response_model=s.AuditFilters, tags=["Audit"], openapi_extra=AUDIT_READ,
            summary="Distinct users and modules for the filter controls")
def audit_filters(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.audit.filters(p)


@router.get("/audit/verify", response_model=s.AuditVerify, tags=["Audit"], openapi_extra=perm("audit.verify"),
            summary="Recompute the hash chain and report the first entry that does not match")
def audit_verify(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.audit.verify(p)


# ---------------------------------------------------------------------------------------------- administration
@router.get("/admin/users", response_model=list[s.AdminUser], tags=["Administration"],
            openapi_extra=perm("admin.manage"), summary="Users of the company with their roles")
def admin_users(c: Core = CoreDep, p: Principal = UserDep) -> list[dict]:
    return c.admin.list_users(p)


@router.patch("/admin/users/{user_id}", response_model=s.AdminUser, tags=["Administration"],
              openapi_extra=perm("admin.manage"), summary="Change a user's role")
def set_user_role(user_id: str, body: s.RoleIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.admin.set_user_role(p, user_id, body.role)


@router.get("/admin/permissions", response_model=s.PermissionMatrix, tags=["Administration"],
            openapi_extra=perm("admin.manage"), summary="Permission catalogue and the role matrix")
def permission_matrix(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.admin.permission_matrix(p)


@router.put("/admin/roles/{role}/permissions", response_model=s.PermissionMatrix, tags=["Administration"],
            openapi_extra=perm("admin.manage", note="Segregation of duties: the administrator role cannot be granted "
                                                    "salary, payroll, finance or approval-decision permissions."),
            summary="Replace a role's permissions")
def set_role_permissions(role: str, body: s.RolePermissionsIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.admin.set_role_permissions(p, role, body.permissions)


@router.get("/admin/autonomy", response_model=s.Autonomy, tags=["Administration"], openapi_extra=SIGNED_IN,
            summary="Agent autonomy per risk tier")
def get_autonomy(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.admin.get_autonomy(p)


@router.put("/admin/autonomy", response_model=s.Autonomy, tags=["Administration"],
            openapi_extra=perm("admin.manage", note="The high tier is not configurable."),
            summary="Change agent autonomy (low and medium tiers, confirmation lifetime)")
def set_autonomy(body: s.AutonomyIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.admin.set_autonomy(p, body.model_dump(exclude_unset=True))


@router.get("/admin/system", response_model=s.SystemInfo, tags=["Administration"],
            openapi_extra=perm("admin.manage"), summary="Version, data folder, reference date, record counts")
def system_info(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.admin.system_info(p)


@router.post("/admin/reset-demo", response_model=s.ResetResult, tags=["Administration"],
             openapi_extra=perm("admin.manage", note="Demo company only."),
             summary="Rebuild the demo data around today's date")
def reset_demo(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.admin.reset_demo(p)


@router.get("/settings/model", response_model=s.ModelStatus, tags=["Administration"], openapi_extra=SIGNED_IN,
            summary="Which engine answers the agent; never returns a key")
def model_status(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.models.status(p)


@router.put("/settings/model", response_model=s.ModelStatus, tags=["Administration"],
            openapi_extra=perm("admin.manage", note="The key is stored in the data folder, never in the database."),
            summary="Save a provider key and/or select the active model")
def configure_model(body: s.ModelIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.models.configure(p, provider=body.provider, model=body.model, api_key=body.api_key,
                              base_url=body.base_url)


@router.delete("/settings/model", response_model=s.ModelStatus, tags=["Administration"],
               openapi_extra=perm("admin.manage"),
               summary="Remove a stored key (`provider`) or deselect the active model")
def disconnect_model(provider: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.models.disconnect(p, provider)


@router.post("/settings/model/test", response_model=s.ModelTest, tags=["Administration"],
             openapi_extra=perm("admin.manage", note="Makes one live call to the provider."),
             summary="Test a provider and model with one small prompt")
def test_model(body: s.ModelTestIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.models.test(p, body.provider, body.model)
