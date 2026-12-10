"""Permission catalogue, default role matrix and the ``Principal`` every service call receives.

Permissions are data: the matrix lives in ``role_permissions`` and can be edited in Administration. What a
permission *means* (own records, own department, everything) is decided in the service layer, which is the only
code that touches the database, so the web UI, the agent, workflows, imports and webhooks are all bound by the same
rules. Three permissions are department-scoped by design and say so in their description.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

ROLES: list[tuple[str, str, str]] = [
    ("administrator", "Administrator", "Manages the platform: users, roles, policies, integrations and workflows. "
                                       "Deliberately cannot read salaries or finance records or decide approvals."),
    ("executive", "Executive", "Reads across the company and decides approvals above the manager thresholds."),
    ("finance_manager", "Finance Manager", "Manages invoices, expenses, budgets, the ledger and financial reports."),
    ("hr_manager", "HR Manager", "Manages employee records, leave, recruitment, onboarding and the payroll module."),
    ("procurement_manager", "Procurement Manager", "Manages suppliers, quotations, requisitions and purchase orders."),
    ("department_manager", "Department Manager", "Manages their own department: team, budget, projects, approvals."),
    ("employee", "Employee", "Self-service: own profile, leave, expenses, requisitions and assigned work."),
]
#: Roles that exist only for automation; they can never be assigned to a person or sign in.
SYSTEM_ROLES: list[tuple[str, str, str]] = [
    ("integration", "Integration (system)", "Restricted identity used by inbound webhooks and connector syncs."),
    ("workflow", "Workflow (system)", "Restricted identity used by event-triggered workflow runs."),
]
ROLE_NAMES = {key: name for key, name, _ in ROLES + SYSTEM_ROLES}
APPROVER_ROLES = ("department_manager", "finance_manager", "hr_manager", "procurement_manager", "executive")

# (key, group, description)
PERMISSIONS: list[tuple[str, str, str]] = [
    ("directory.read", "HR", "See the employee directory: name, title, department, email, manager."),
    ("hr.self", "HR", "See own HR record, leave, attendance and payslips; request own leave."),
    ("hr.team.read", "HR", "See leave and attendance of the own department (no salary, no personal data)."),
    ("hr.records.read", "HR", "See HR records of every employee: leave, attendance, recruitment, onboarding."),
    ("hr.salary.read", "HR", "See salaries."),
    ("hr.personal.read", "HR", "See personal data: birth date, address, national id, emergency contact."),
    ("hr.manage", "HR", "Change employee records, manage leave, recruitment and onboarding."),
    ("payroll.read", "HR", "See payroll runs and totals by department (simulated administrative records)."),
    ("payroll.manage", "HR", "Prepare payroll runs and see individual payslips (simulated; nothing is paid)."),
    ("expenses.submit", "Finance", "Record and see own expenses."),
    ("finance.dept.read", "Finance", "See the budget, expenses and spending of the own department."),
    ("finance.ap_po.read", "Finance", "See supplier invoices that are linked to purchase orders."),
    ("finance.read", "Finance", "See all invoices, payments, expenses, budgets, the ledger and reports."),
    ("finance.manage", "Finance", "Create and change invoices, record payments, manage expenses and budgets."),
    ("procurement.requisition", "Procurement", "Raise purchase requisitions and see own requisitions."),
    ("procurement.dept.read", "Procurement", "See requisitions and purchase orders of the own department."),
    ("procurement.read", "Procurement", "See suppliers, quotations, requisitions, purchase orders and deliveries."),
    ("procurement.po.prepare", "Procurement", "Prepare purchase orders and submit them for approval. "
                                              "Department-scoped: effective only for members of Procurement."),
    ("procurement.manage", "Procurement", "Manage suppliers, quotations, purchase orders and deliveries."),
    ("projects.read", "Projects", "See the company project list and assigned tasks."),
    ("projects.read_all", "Projects", "See every project in detail: budget, cost, tasks, allocation."),
    ("projects.manage_dept", "Projects", "Manage projects and tasks. Department-scoped: own department only."),
    ("operations.read", "Operations", "See operational KPIs, department performance and bottlenecks."),
    ("sales.read", "Sales", "See customers, deals and the forecast."),
    ("sales.manage", "Sales", "Manage customers and deals. Department-scoped: effective only for members of Sales."),
    ("documents.read", "Documents", "See documents allowed by classification and department; upload documents."),
    ("documents.manage", "Documents", "Reclassify, relink and delete documents of any department."),
    ("approvals.request", "Approvals", "See and withdraw own approval requests."),
    ("approvals.decide", "Approvals", "Decide requests where the approval policy names the caller's role."),
    ("approvals.read_all", "Approvals", "See every approval request and the approval policies."),
    ("approvals.policies.manage", "Approvals", "Propose changes to approval policies (applied after approval)."),
    ("integrations.view", "Integrations", "See integration status and sync history."),
    ("integrations.manage", "Integrations", "Connect, configure, simulate and disconnect integrations; webhooks."),
    ("imports.finance", "Integrations", "Import invoices, expenses, budgets and customers from files."),
    ("imports.hr", "Integrations", "Import employees from files."),
    ("imports.procurement", "Integrations", "Import suppliers and purchase orders from files."),
    ("workflows.view", "Workflows", "See workflows and their run history."),
    ("workflows.run.finance", "Workflows", "Run finance workflows."),
    ("workflows.run.hr", "Workflows", "Run HR workflows."),
    ("workflows.run.procurement", "Workflows", "Run procurement workflows."),
    ("workflows.manage", "Workflows", "Create, edit, activate and run any workflow."),
    ("audit.read_own", "Audit", "See own audit entries."),
    ("audit.read_dept", "Audit", "See audit entries of the own department."),
    ("audit.read_finance", "Audit", "See audit entries of finance operations."),
    ("audit.read_hr", "Audit", "See audit entries of HR operations."),
    ("audit.read_procurement", "Audit", "See audit entries of procurement operations."),
    ("audit.read_all", "Audit", "See every audit entry."),
    ("audit.verify", "Audit", "Verify the audit hash chain."),
    ("dashboard.company", "Dashboard", "See company-level figures on the executive dashboard."),
    ("knowledge.ask", "Knowledge", "Ask the connected knowledge layer (CompanyBrain) as oneself."),
    ("agent.use", "Agent", "Use the universal agent (it acts with the caller's own permissions)."),
    ("admin.manage", "Administration", "Users, roles, permission matrix, agent autonomy, model, company, reset."),
    ("automation.intake", "Automation", "Create draft records from inbound webhooks (system roles only)."),
    ("automation.finance", "Automation", "Validate, match and post supplier invoices in workflows (system roles "
                                         "only)."),
    ("automation.hr", "Automation", "Create onboarding tasks and check leave in workflows (system roles only)."),
    ("automation.procurement", "Automation", "Evaluate suppliers and check budgets in workflows (system roles only)."),
]
PERMISSION_KEYS = [key for key, _, _ in PERMISSIONS]

_EVERYONE = ["directory.read", "hr.self", "expenses.submit", "procurement.requisition", "projects.read",
             "documents.read", "approvals.request", "integrations.view", "workflows.view", "audit.read_own",
             "knowledge.ask", "agent.use", "procurement.po.prepare"]

DEFAULT_MATRIX: dict[str, list[str]] = {
    "employee": _EVERYONE,
    "department_manager": _EVERYONE + [
        "hr.team.read", "finance.dept.read", "procurement.dept.read", "projects.read_all", "projects.manage_dept",
        "operations.read", "sales.manage", "approvals.decide", "audit.read_dept"],
    "finance_manager": _EVERYONE + [
        "hr.team.read", "payroll.read", "finance.dept.read", "finance.read", "finance.manage", "procurement.read",
        "projects.read_all", "operations.read", "sales.read", "approvals.decide", "imports.finance",
        "workflows.run.finance", "audit.read_finance", "audit.read_dept", "dashboard.company"],
    "hr_manager": _EVERYONE + [
        "hr.team.read", "hr.records.read", "hr.salary.read", "hr.personal.read", "hr.manage", "payroll.read",
        "payroll.manage", "finance.dept.read", "procurement.dept.read", "projects.read_all", "operations.read",
        "approvals.decide", "imports.hr", "workflows.run.hr", "audit.read_hr", "audit.read_dept"],
    "procurement_manager": _EVERYONE + [
        "hr.team.read", "finance.dept.read", "finance.ap_po.read", "procurement.dept.read", "procurement.read",
        "procurement.manage", "projects.read_all", "operations.read", "approvals.decide", "imports.procurement",
        "workflows.run.procurement", "audit.read_procurement", "audit.read_dept"],
    "executive": _EVERYONE + [
        "hr.team.read", "hr.records.read", "hr.salary.read", "payroll.read", "finance.dept.read", "finance.read",
        "procurement.dept.read", "procurement.read", "projects.read_all", "operations.read", "sales.read",
        "approvals.decide", "approvals.read_all", "audit.read_all", "dashboard.company"],
    "administrator": [
        "directory.read", "hr.self", "expenses.submit", "procurement.requisition", "procurement.read",
        "projects.read", "projects.read_all", "operations.read", "documents.read", "documents.manage",
        "approvals.request", "approvals.read_all", "approvals.policies.manage", "integrations.view",
        "integrations.manage", "workflows.view",
        "workflows.manage", "audit.read_own", "audit.read_all", "audit.verify", "knowledge.ask", "agent.use",
        "admin.manage"],
    # Automation identities: no reading of sensitive data, no approvals.
    "integration": ["directory.read", "integrations.view", "workflows.view", "automation.intake"],
    "workflow": ["directory.read", "workflows.view", "automation.finance", "automation.hr", "automation.procurement"],
}

#: Segregation of duties: permissions the administrator role can never be granted.
ADMIN_FORBIDDEN = frozenset({
    "approvals.decide", "hr.salary.read", "hr.personal.read", "payroll.read", "payroll.manage", "finance.read",
    "finance.manage", "hr.manage"})
#: Permissions the administrator role must always keep, so it cannot lock itself out.
ADMIN_REQUIRED = frozenset({"admin.manage", "audit.read_all"})


@dataclass(frozen=True)
class Principal:
    """Who is acting. Built from the session (or by the automation layers); never from client-supplied claims."""

    user_id: str
    name: str
    email: str
    role: str
    company_id: str
    employee_id: str | None = None
    department_id: str | None = None
    department: str | None = None
    permissions: frozenset[str] = field(default_factory=frozenset)
    #: Where the call comes from: ``ui``, ``agent``, ``workflow``, ``integration`` or ``system``.
    channel: str = "ui"

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    def can_any(self, *permissions: str) -> bool:
        return any(p in self.permissions for p in permissions)

    def via(self, channel: str) -> Principal:
        """The same person acting through another channel (the agent, a workflow)."""
        return self if channel == self.channel else replace(self, channel=channel)

    @property
    def is_automation(self) -> bool:
        return self.role in ("integration", "workflow")

    def in_department(self, name: str) -> bool:
        return (self.department or "").lower() == name.lower()
