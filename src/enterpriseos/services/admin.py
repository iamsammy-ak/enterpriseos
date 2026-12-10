"""Administration: users and roles, the permission matrix, agent autonomy tiers, reset of the demo data.

The administrator manages the platform but is kept out of the data it protects: the matrix editor refuses to grant
the administrator role the permissions listed in ``ADMIN_FORBIDDEN`` (salaries, payroll, finance records, deciding
approvals) and refuses to remove the ones in ``ADMIN_REQUIRED`` (so the role cannot lock itself out).
"""

from __future__ import annotations

from typing import Any

from ..errors import Conflict, Invalid, NotFound
from ..permissions import ADMIN_FORBIDDEN, ADMIN_REQUIRED, PERMISSIONS, ROLE_NAMES, ROLES, Principal
from .base import Service

RISK_TIERS = ("read", "low", "medium", "high")
DEFAULT_AUTONOMY = {"low": "auto", "medium": "confirm", "confirmation_minutes": 15}
TIER_DESCRIPTIONS = {
    "read": "Reads run immediately when the user holds the permission.",
    "low": "Drafts and self-service (draft requisition, own leave request, task, report). 'auto': the agent "
           "executes and reports. 'confirm': it asks first.",
    "medium": "Creates an obligation or changes shared records (submit requisition, create invoice, record expense, "
              "import data, run workflow). 'confirm': the agent shows a preview and waits. 'auto': it executes.",
    "high": "Purchase orders, payments, budget, salary, employee-record and policy changes: always a confirmation "
            "and the approval chain from the policy. Not configurable.",
}


class AdminService(Service):
    module = "admin"

    # ------------------------------------------------------------------ users and roles
    def list_users(self, p: Principal) -> list[dict[str, Any]]:
        self.require(p, "admin.manage", action="admin.users.read", what="manage users")
        rows = self.db.all(
            "SELECT u.id, u.name, u.email, u.title, m.role, m.employee_id, d.name AS department FROM memberships m "
            "JOIN users u ON u.id = m.user_id LEFT JOIN employees e ON e.id = m.employee_id LEFT JOIN departments d "
            "ON d.id = e.department_id WHERE m.company_id = ? ORDER BY u.name", (p.company_id,))
        for row in rows:
            row["role_name"] = ROLE_NAMES.get(row["role"], row["role"])
        return rows

    def set_user_role(self, p: Principal, user_id: str, role: str) -> dict[str, Any]:
        """Change a user's role in this company. The last administrator cannot be demoted."""
        self.require(p, "admin.manage", action="admin.users.update", what="change user roles")
        if role not in {key for key, _, _ in ROLES}:
            raise Invalid(f"role must be one of: {', '.join(key for key, _, _ in ROLES)}.")
        with self.db.transaction():
            row = self.db.one("SELECT m.role, u.name FROM memberships m JOIN users u ON u.id = m.user_id "
                              "WHERE m.user_id = ? AND m.company_id = ?", (user_id, p.company_id))
            if row is None:
                raise NotFound("User")
            if row["role"] == "administrator" and role != "administrator":
                admins = int(self.db.scalar("SELECT COUNT(*) FROM memberships WHERE company_id = ? "
                                            "AND role = 'administrator'", (p.company_id,), 0))
                if admins <= 1:
                    raise Conflict("The company must keep at least one administrator.")
            self.db.execute("UPDATE memberships SET role = ? WHERE user_id = ? AND company_id = ?",
                            (role, user_id, p.company_id))
            self.audit(p, "admin.users.update", record_type="user", record_id=user_id, record_label=row["name"],
                       detail=f"Role changed: {row['role']} -> {role}")
        return next(u for u in self.list_users(p) if u["id"] == user_id)

    def permission_matrix(self, p: Principal) -> dict[str, Any]:
        self.require(p, "admin.manage", action="admin.roles.read", what="see the permission matrix")
        granted: dict[str, set[str]] = {}
        for row in self.db.all("SELECT role, permission FROM role_permissions WHERE company_id = ?",
                               (p.company_id,)):
            granted.setdefault(row["role"], set()).add(row["permission"])
        roles = self.db.all("SELECT key, name, description, is_system FROM roles WHERE company_id = ? "
                            "ORDER BY position", (p.company_id,))
        for role in roles:
            role["is_system"] = bool(role["is_system"])
            role["permissions"] = sorted(granted.get(role["key"], set()))
            role["users"] = int(self.db.scalar("SELECT COUNT(*) FROM memberships WHERE company_id = ? AND role = ?",
                                               (p.company_id, role["key"]), 0))
        return {"permissions": [{"key": key, "group": group, "description": text,
                                 "automation_only": key.startswith("automation.")}
                                for key, group, text in PERMISSIONS],
                "roles": roles,
                "constraints": {"administrator_forbidden": sorted(ADMIN_FORBIDDEN),
                                "administrator_required": sorted(ADMIN_REQUIRED),
                                "note": "Segregation of duties: the administrator role cannot hold these "
                                        "permissions, and system roles cannot be edited."}}

    def set_role_permissions(self, p: Principal, role: str, permissions: list[str]) -> dict[str, Any]:
        """Replace a role's permissions. Audited with the exact difference."""
        self.require(p, "admin.manage", action="admin.roles.update", what="change roles")
        known = {key for key, _, _ in PERMISSIONS}
        wanted = set(permissions)
        unknown = sorted(wanted - known)
        if unknown:
            raise Invalid(f"Unknown permissions: {', '.join(unknown)}.")
        with self.db.transaction():
            row = self.db.one("SELECT name, is_system FROM roles WHERE company_id = ? AND key = ?",
                              (p.company_id, role))
            if row is None:
                raise NotFound("Role")
            if row["is_system"]:
                raise Conflict("System roles (integration, workflow) cannot be edited.")
            automation = sorted(k for k in wanted if k.startswith("automation."))
            if automation:
                raise Conflict(f"Automation permissions are reserved for system roles: {', '.join(automation)}.")
            if role == "administrator":
                forbidden = sorted(wanted & ADMIN_FORBIDDEN)
                if forbidden:
                    raise Conflict("Segregation of duties: the administrator role cannot be granted "
                                   f"{', '.join(forbidden)}.")
                missing = sorted(ADMIN_REQUIRED - wanted)
                if missing:
                    raise Conflict(f"The administrator role must keep {', '.join(missing)} so it cannot lock itself "
                                   "out.")
            current = {r["permission"] for r in self.db.all(
                "SELECT permission FROM role_permissions WHERE company_id = ? AND role = ?", (p.company_id, role))}
            added, removed = sorted(wanted - current), sorted(current - wanted)
            self.db.execute("DELETE FROM role_permissions WHERE company_id = ? AND role = ?", (p.company_id, role))
            self.db.insert_many("role_permissions", [{"company_id": p.company_id, "role": role, "permission": k}
                                                     for k in sorted(wanted)])
            self.audit(p, "admin.roles.update", record_type="role", record_id=role, record_label=row["name"],
                       detail=f"Added: {', '.join(added) or 'none'}. Removed: {', '.join(removed) or 'none'}.")
        return self.permission_matrix(p)

    # ------------------------------------------------------------------ agent autonomy
    def autonomy(self, company_id: str) -> dict[str, Any]:
        stored = self.core.get_setting(company_id, "agent_autonomy", {}) or {}
        return {**DEFAULT_AUTONOMY, **{k: v for k, v in stored.items() if k in DEFAULT_AUTONOMY}}

    def get_autonomy(self, p: Principal) -> dict[str, Any]:
        """How much the agent may do on its own per risk tier (readable by everyone, changed by administrators)."""
        current = self.autonomy(p.company_id)
        return {"tiers": [
            {"tier": "read", "mode": "auto", "options": ["auto"], "description": TIER_DESCRIPTIONS["read"]},
            {"tier": "low", "mode": current["low"], "options": ["auto", "confirm"],
             "description": TIER_DESCRIPTIONS["low"]},
            {"tier": "medium", "mode": current["medium"], "options": ["confirm", "auto"],
             "description": TIER_DESCRIPTIONS["medium"]},
            {"tier": "high", "mode": "confirm_and_approval", "options": ["confirm_and_approval"],
             "description": TIER_DESCRIPTIONS["high"]}],
            "confirmation_minutes": current["confirmation_minutes"],
            "can_edit": p.can("admin.manage")}

    def set_autonomy(self, p: Principal, changes: dict[str, Any]) -> dict[str, Any]:
        self.require(p, "admin.manage", action="admin.autonomy.update", what="change agent autonomy")
        current = self.autonomy(p.company_id)
        if changes.get("low") is not None:
            if changes["low"] not in ("auto", "confirm"):
                raise Invalid("low must be 'auto' or 'confirm'.")
            current["low"] = changes["low"]
        if changes.get("medium") is not None:
            if changes["medium"] not in ("confirm", "auto"):
                raise Invalid("medium must be 'confirm' or 'auto'.")
            current["medium"] = changes["medium"]
        if changes.get("high") not in (None, "confirm_and_approval"):
            raise Conflict("High-risk actions always need a confirmation and the approval chain; this tier is not "
                           "configurable.")
        if changes.get("confirmation_minutes") is not None:
            minutes = int(changes["confirmation_minutes"])
            if not 1 <= minutes <= 240:
                raise Invalid("confirmation_minutes must be between 1 and 240.")
            current["confirmation_minutes"] = minutes
        with self.db.transaction():
            self.core.set_setting(p.company_id, "agent_autonomy", current)
            self.audit(p, "admin.autonomy.update", record_type="settings", record_label="Agent autonomy",
                       detail=f"low={current['low']}, medium={current['medium']}, "
                              f"confirmation_minutes={current['confirmation_minutes']}")
        return self.get_autonomy(p)

    # ------------------------------------------------------------------ system
    def system_info(self, p: Principal) -> dict[str, Any]:
        self.require(p, "admin.manage", action="admin.system.read", what="see system information")
        from .. import __version__

        tables = ("employees", "invoices", "expenses", "purchase_orders", "approval_requests", "documents",
                  "audit_log", "workflow_runs", "agent_runs")
        return {"version": __version__, "schema_version": self.db.schema_version,
                "data_folder": str(self.core.settings.home), "today": self.today().isoformat(),
                "reference_date": self.core.reference_date().isoformat(),
                "records": {t: int(self.db.scalar(f"SELECT COUNT(*) FROM {t} WHERE company_id = ?",
                                                  (p.company_id,), 0)) for t in tables},
                "engine": self.core.models.status()["engine"]}

    def reset_demo(self, p: Principal) -> dict[str, Any]:
        """Drop all data and rebuild the NovaTech demo company around today's date."""
        self.require(p, "admin.manage", action="admin.reset_demo", what="reset the demo data")
        company = self.core.companies.get_by_id(p.company_id)
        if not company["is_demo"]:
            raise Conflict("Reset is only available in the demo company.")
        self.core.reset_demo()
        fresh = self.core.auth.principal(p.user_id, "novatech")
        self.audit(fresh, "admin.reset_demo", record_type="company", record_id="novatech",
                   record_label="NovaTech Solutions", detail="Demo data rebuilt around today's date.")
        return {"reset": True, "reference_date": self.core.reference_date().isoformat(),
                "message": "The demo data was rebuilt. Other companies and all uploaded files were removed; saved "
                           "model keys were kept."}
