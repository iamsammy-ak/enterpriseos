"""Identity, sessions, companies, notifications and the in-process event bus."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

from ..errors import Conflict, Invalid, NotFound, Unauthenticated
from ..permissions import DEFAULT_MATRIX, PERMISSION_KEYS, ROLE_NAMES, ROLES, SYSTEM_ROLES, Principal
from ..util import iso, new_id, slug
from .base import Service
from .ledger import CHART

log = logging.getLogger(__name__)

SESSION_COOKIE = "enterpriseos_session"
EventHandler = Callable[[str, str, dict[str, Any], Principal], None]


def write_private(path: Path, text: str) -> None:
    """Atomically write ``text`` with owner-only permissions where the platform supports them."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = os.open(tmp, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(text.encode("utf-8"))
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    if os.name == "posix":
        os.chmod(path, 0o600)


class EventBus:
    """Domain events (``invoice.created``, ``approval.decided``...) delivered to workflows and outbound webhooks.

    Services emit after their transaction commits; a failing subscriber is logged and never breaks the operation
    that raised the event.
    """

    def __init__(self) -> None:
        self._handlers: list[EventHandler] = []

    def subscribe(self, handler: EventHandler) -> None:
        self._handlers.append(handler)

    def emit(self, name: str, company_id: str, payload: dict[str, Any], principal: Principal) -> None:
        for handler in self._handlers:
            try:
                handler(name, company_id, payload, principal)
            except Exception:
                log.exception("event handler failed for %s", name)


class NotificationService(Service):
    module = "notifications"

    def push(self, company_id: str, user_id: str, *, kind: str, title: str, body: str = "", link: str | None = None,
             severity: str = "info", source: str = "manual") -> None:
        self.db.insert("notifications", {
            "id": new_id("ntf"), "company_id": company_id, "user_id": user_id, "kind": kind, "title": title[:200],
            "body": body[:500], "link": link, "severity": severity, "source": source, "created_at": self.now()})

    def push_role(self, company_id: str, role: str, **fields: Any) -> None:
        for row in self.db.all("SELECT user_id FROM memberships WHERE company_id = ? AND role = ?",
                               (company_id, role)):
            self.push(company_id, row["user_id"], **fields)

    def list(self, p: Principal, *, unread_only: bool = False, limit: int = 50) -> dict[str, Any]:
        where = "company_id = ? AND user_id = ?" + (" AND read_at IS NULL" if unread_only else "")
        rows = self.db.all(f"SELECT * FROM notifications WHERE {where} ORDER BY created_at DESC, rowid DESC LIMIT ?",
                           (p.company_id, p.user_id, max(1, min(limit, 200))))
        unread = int(self.db.scalar("SELECT COUNT(*) FROM notifications WHERE company_id = ? AND user_id = ? "
                                    "AND read_at IS NULL", (p.company_id, p.user_id), 0))
        return {"items": rows, "unread": unread}

    def mark_read(self, p: Principal, notification_id: str | None = None) -> dict[str, Any]:
        """Mark one notification (or all, when no id is given) as read. Only the owner's rows are touched."""
        if notification_id:
            changed = self.db.execute(
                "UPDATE notifications SET read_at = ? WHERE id = ? AND company_id = ? AND user_id = ? "
                "AND read_at IS NULL", (self.now(), notification_id, p.company_id, p.user_id))
            if not changed and not self.db.scalar(
                    "SELECT 1 FROM notifications WHERE id = ? AND company_id = ? AND user_id = ?",
                    (notification_id, p.company_id, p.user_id)):
                raise NotFound("Notification")
        else:
            self.db.execute("UPDATE notifications SET read_at = ? WHERE company_id = ? AND user_id = ? "
                            "AND read_at IS NULL", (self.now(), p.company_id, p.user_id))
        return self.list(p)


class AuthService(Service):
    """Demo sign-in: pick a user, get a signed HttpOnly session cookie. No passwords (see the README)."""

    module = "auth"

    def __init__(self, core: Any) -> None:
        super().__init__(core)
        self._secret = self._load_secret(core.settings.secret_path)

    @staticmethod
    def _load_secret(path: Path) -> bytes:
        if path.is_file():
            value = path.read_text(encoding="utf-8").strip()
            if len(value) >= 32:
                return value.encode("utf-8")
        value = secrets.token_hex(32)
        write_private(path, value)
        return value.encode("utf-8")

    def sign(self, value: str) -> str:
        return hmac.new(self._secret, value.encode("utf-8"), hashlib.sha256).hexdigest()

    # ------------------------------------------------------------------ users
    def demo_users(self) -> list[dict[str, Any]]:
        rows = self.db.all(
            "SELECT u.id, u.name, u.email, u.title, m.role, m.company_id, c.name AS company, d.name AS department "
            "FROM users u JOIN memberships m ON m.user_id = u.id JOIN companies c ON c.id = m.company_id "
            "LEFT JOIN employees e ON e.id = m.employee_id LEFT JOIN departments d ON d.id = e.department_id "
            "WHERE c.is_demo = 1 ORDER BY m.rowid")
        for row in rows:
            row["role_name"] = ROLE_NAMES.get(row["role"], row["role"])
        return rows

    def principal(self, user_id: str, company_id: str, channel: str = "ui") -> Principal:
        row = self.db.one(
            "SELECT u.id, u.name, u.email, m.role, m.employee_id, e.department_id, d.name AS department "
            "FROM users u JOIN memberships m ON m.user_id = u.id LEFT JOIN employees e ON e.id = m.employee_id "
            "LEFT JOIN departments d ON d.id = e.department_id WHERE u.id = ? AND m.company_id = ?",
            (user_id, company_id))
        if row is None:
            raise Unauthenticated("This user is not a member of the company.")
        permissions = frozenset(r["permission"] for r in self.db.all(
            "SELECT permission FROM role_permissions WHERE company_id = ? AND role = ?", (company_id, row["role"])))
        return Principal(user_id=row["id"], name=row["name"], email=row["email"], role=row["role"],
                         company_id=company_id, employee_id=row["employee_id"], department_id=row["department_id"],
                         department=row["department"], permissions=permissions, channel=channel)

    def automation(self, company_id: str, role: str) -> Principal:
        """The restricted identity used by inbound webhooks (``integration``) or event-triggered workflows."""
        if role not in ("integration", "workflow"):
            raise Invalid("Unknown automation role.")
        permissions = frozenset(r["permission"] for r in self.db.all(
            "SELECT permission FROM role_permissions WHERE company_id = ? AND role = ?", (company_id, role)))
        name = "Integration (system)" if role == "integration" else "Workflow engine (system)"
        return Principal(user_id=f"system:{role}", name=name, email="", role=role, company_id=company_id,
                         permissions=permissions, channel=role)

    # ------------------------------------------------------------------ sessions
    def login(self, user_id: str) -> tuple[str, Principal]:
        """Create a session for a demo user; returns the cookie value and the principal."""
        membership = self.db.one(
            "SELECT m.company_id FROM memberships m JOIN companies c ON c.id = m.company_id WHERE m.user_id = ? "
            "ORDER BY c.is_demo DESC, m.rowid LIMIT 1", (user_id,))
        if membership is None:
            raise NotFound("User")
        sid = secrets.token_urlsafe(24)
        now = self.core.clock.now()
        self.db.insert("sessions", {
            "id": sid, "user_id": user_id, "company_id": membership["company_id"], "created_at": iso(now),
            "expires_at": iso(now + timedelta(hours=self.core.settings.session_hours))})
        principal = self.principal(user_id, membership["company_id"])
        self.audit(principal, "auth.login", detail="Demo sign-in (no password).")
        return f"{sid}.{self.sign(sid)}", principal

    def _session(self, cookie: str | None) -> dict[str, Any]:
        if not cookie or "." not in cookie:
            raise Unauthenticated("Sign in to continue.")
        sid, _, signature = cookie.rpartition(".")
        if not hmac.compare_digest(signature, self.sign(sid)):
            raise Unauthenticated("The session is not valid. Sign in again.")
        row = self.db.one("SELECT * FROM sessions WHERE id = ?", (sid,))
        if row is None or row["expires_at"] < self.now():
            raise Unauthenticated("The session has expired. Sign in again.")
        return row

    def resolve(self, cookie: str | None) -> Principal:
        """The principal for a session cookie. Role and permissions come from the database on every request."""
        session = self._session(cookie)
        return self.principal(session["user_id"], session["company_id"])

    def logout(self, cookie: str | None) -> None:
        try:
            session = self._session(cookie)
        except Unauthenticated:
            return
        self.db.execute("DELETE FROM sessions WHERE id = ?", (session["id"],))

    def switch_company(self, cookie: str | None, company_id: str) -> Principal:
        session = self._session(cookie)
        if not self.db.scalar("SELECT 1 FROM memberships WHERE user_id = ? AND company_id = ?",
                              (session["user_id"], company_id)):
            raise NotFound("Company")
        self.db.update("sessions", session["id"], {"company_id": company_id})
        principal = self.principal(session["user_id"], company_id)
        self.audit(principal, "auth.switch_company", detail="Active company changed.")
        return principal

    def me(self, p: Principal) -> dict[str, Any]:
        company = self.db.one("SELECT id, name, legal_name, currency, is_demo FROM companies WHERE id = ?",
                              (p.company_id,)) or {}
        user = self.db.one("SELECT title FROM users WHERE id = ?", (p.user_id,)) or {}
        return {"user": {"id": p.user_id, "name": p.name, "email": p.email, "title": user.get("title"),
                         "role": p.role, "role_name": ROLE_NAMES.get(p.role, p.role), "employee_id": p.employee_id,
                         "department_id": p.department_id, "department": p.department},
                "company": {**company, "is_demo": bool(company.get("is_demo"))},
                "companies": self.core.companies.for_user(p.user_id),
                "permissions": sorted(p.permissions),
                "today": self.today().isoformat(),
                "reference_date": self.core.reference_date().isoformat()}


class CompanyService(Service):
    module = "admin"

    def for_user(self, user_id: str) -> list[dict[str, Any]]:
        rows = self.db.all(
            "SELECT c.id, c.name, c.is_demo, m.role FROM companies c JOIN memberships m ON m.company_id = c.id "
            "WHERE m.user_id = ? ORDER BY c.is_demo DESC, c.created_at", (user_id,))
        for row in rows:
            row["is_demo"] = bool(row["is_demo"])
            row["role_name"] = ROLE_NAMES.get(row["role"], row["role"])
        return rows

    def bootstrap(self, company_id: str) -> None:
        """Default roles, permission matrix, approval policies and chart of accounts for a new company."""
        self.db.insert_many("roles", [
            {"company_id": company_id, "key": key, "name": name, "description": text,
             "is_system": 1 if (key, name, text) in SYSTEM_ROLES else 0, "position": i}
            for i, (key, name, text) in enumerate(ROLES + SYSTEM_ROLES)])
        known = set(PERMISSION_KEYS)
        self.db.insert_many("role_permissions", [
            {"company_id": company_id, "role": role, "permission": permission}
            for role, permissions in DEFAULT_MATRIX.items() for permission in sorted(set(permissions) & known)])
        self.db.insert_many("accounts", [{"company_id": company_id, "code": code, "name": name, "type": kind}
                                         for code, name, kind in CHART])
        self.core.approvals.seed_policies(company_id)

    def create(self, p: Principal, name: str) -> dict[str, Any]:
        """Create an empty workspace; the caller becomes its Administrator."""
        name = (name or "").strip()
        if len(name) < 2:
            raise Invalid("Give the company a name of at least two characters.")
        if self.db.scalar("SELECT 1 FROM companies WHERE lower(name) = lower(?)", (name,)):
            raise Conflict(f"A company called '{name}' already exists.")
        now = self.now()
        company_id = f"{slug(name)[:24]}_{new_id('c')[2:8]}"
        first, _, last = p.name.partition(" ")
        with self.db.transaction():
            self.db.insert("companies", {"id": company_id, "name": name, "legal_name": name, "currency": "EUR",
                                         "vat_rate": 22.0, "is_demo": 0, "created_at": now})
            self.bootstrap(company_id)
            self.core.workflows.install_templates(company_id, p.name)
            department_id = new_id("dep")
            employee_id = new_id("emp")
            self.db.insert("departments", {"id": department_id, "company_id": company_id, "name": "General",
                                           "code": "GEN", "head_employee_id": employee_id, "created_at": now})
            self.db.insert("employees", {
                "id": employee_id, "company_id": company_id, "number": "E-0001", "first_name": first,
                "last_name": last or first, "name": p.name, "email": p.email, "title": "Administrator",
                "department_id": department_id, "hire_date": self.today().isoformat(), "created_at": now,
                "updated_at": now})
            self.db.insert("memberships", {"user_id": p.user_id, "company_id": company_id, "role": "administrator",
                                           "employee_id": employee_id, "created_at": now})
            self.core.audit.record(
                Principal(user_id=p.user_id, name=p.name, email=p.email, role="administrator", company_id=company_id,
                          employee_id=employee_id, department_id=department_id, channel=p.channel),
                "admin.company.create", module="admin", record_type="company", record_id=company_id,
                record_label=name, detail="Empty workspace created.")
        return self.get_by_id(company_id)

    def get_by_id(self, company_id: str) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM companies WHERE id = ?", (company_id,))
        if row is None:
            raise NotFound("Company")
        row["is_demo"] = bool(row["is_demo"])
        return row

    def get(self, p: Principal) -> dict[str, Any]:
        company = self.get_by_id(p.company_id)
        company["departments"] = self.db.all(
            "SELECT d.id, d.name, d.code, d.head_employee_id, e.name AS head, "
            "(SELECT COUNT(*) FROM employees x WHERE x.department_id = d.id AND x.status = 'active') AS headcount "
            "FROM departments d LEFT JOIN employees e ON e.id = d.head_employee_id WHERE d.company_id = ? "
            "ORDER BY d.name", (p.company_id,))
        return company

    def update(self, p: Principal, changes: dict[str, Any]) -> dict[str, Any]:
        self.require(p, "admin.manage", action="admin.company.update", what="change the company profile")
        allowed = {k: v for k, v in changes.items()
                   if k in ("name", "legal_name", "industry", "country", "city", "description") and v is not None}
        if "name" in allowed and len(str(allowed["name"]).strip()) < 2:
            raise Invalid("The company name must have at least two characters.")
        with self.db.transaction():
            self.db.update("companies", p.company_id, allowed)
            self.audit(p, "admin.company.update", record_type="company", record_id=p.company_id,
                       detail=f"Changed: {', '.join(sorted(allowed)) or 'nothing'}")
        return self.get(p)
