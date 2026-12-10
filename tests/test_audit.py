"""Audit log: every write and every denial is recorded, the log is append-only and the hash chain shows tampering."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from enterpriseos.core import Core

from .conftest import USERS, error_code

Login = Callable[[str], TestClient]

LINE = [{"description": "Cable set", "quantity": 2, "unit_price": 40}]
#: Mutating routes that are not business writes: sign-in housekeeping, personal read markers, a read that uses POST,
#: a connection test, and the demo reset (which replaces the whole log). Integration, import, webhook, workflow and
#: agent writes are asserted in their own test files.
EXEMPT = {
    ("post", "/api/auth/logout"), ("post", "/api/notifications/read-all"),
    ("post", "/api/notifications/{notification_id}/read"), ("post", "/api/procurement/quotations/compare"),
    ("post", "/api/settings/model/test"), ("post", "/api/admin/reset-demo"),
}
ELSEWHERE = ("/api/integrations", "/api/imports", "/api/webhooks", "/api/workflows", "/api/agent")


def one(core: Core, sql: str, *params: Any) -> str:
    value = core.db.scalar(sql, params)
    assert value is not None, sql
    return value


def writes(core: Core, login: Login) -> list[tuple[str, str, str, str, Any]]:
    """(user, method, route template, concrete path, JSON body) for every business write the API offers."""
    finance, buyer, tom = login("finance"), login("buyer"), login("employee")
    draft = finance.post("/api/finance/invoices", json={"type": "AR", "counterparty": "Solara Hotels", "net": 500,
                                                        "description": "Workshop"}).json()["id"]
    posted = finance.post("/api/finance/invoices", json={"type": "AR", "counterparty": "Solara Hotels", "net": 90,
                                                         "status": "sent"}).json()["id"]
    order = buyer.post("/api/procurement/purchase-orders", json={"supplier_id": "sup_vertex", "lines": LINE}
                       ).json()["id"]
    waiting = buyer.post("/api/procurement/purchase-orders", json={"supplier_id": "sup_vertex", "lines": LINE}
                         ).json()["id"]
    to_submit = tom.post("/api/procurement/requisitions", json={"lines": LINE, "title": "Cables"}).json()["id"]
    to_cancel = tom.post("/api/procurement/requisitions", json={"lines": LINE, "title": "Spare"}).json()["id"]
    task = tom.post("/api/tasks", json={"title": "Label the rack"}).json()["id"]
    document = tom.post("/api/documents", files={"file": ("note.txt", b"Meeting notes", "text/plain")}).json()["id"]
    leave = tom.post("/api/hr/leave", json={"leave_type": "annual", "start_date": "2026-12-28",
                                            "end_date": "2026-12-28"}).json()["approval"]["id"]
    db = core.db
    ids = {
        "receivable": one(core, "SELECT id FROM invoices WHERE type = 'AR' AND status = 'sent' AND source = 'seed'"),
        "expense": one(core, "SELECT id FROM expenses WHERE status = 'approved'"),
        "candidate": one(core, "SELECT id FROM candidates WHERE stage = 'screening'"),
        "onboarding_task": one(core, "SELECT id FROM onboarding_tasks WHERE status = 'pending'"),
        "no_checklist": one(core, "SELECT id FROM employees e WHERE status = 'active' AND NOT EXISTS (SELECT 1 FROM "
                                  "onboarding_tasks t WHERE t.employee_id = e.id)"),
        "approved_req": one(core, "SELECT id FROM purchase_requisitions WHERE status = 'approved'"),
        "approved_po": one(core, "SELECT id FROM purchase_orders WHERE status = 'approved'"),
        "draft_po": one(core, "SELECT id FROM purchase_orders WHERE status = 'draft' AND source = 'seed'"),
        "quotation": one(core, "SELECT id FROM quotations WHERE status = 'received'"),
        "delivery": one(core, "SELECT d.id FROM deliveries d JOIN purchase_orders o ON o.id = d.po_id WHERE "
                              "d.actual_date IS NULL AND o.status = 'issued'"),
        "project": one(core, "SELECT id FROM projects WHERE department_id = 'dep_engineering'"),
        "deal": one(core, "SELECT id FROM deals WHERE stage = 'proposal'"),
        "po_request": buyer.post(f"/api/procurement/purchase-orders/{waiting}/submit").json()["approval"]["id"],
    }
    assert db.scalar("SELECT COUNT(*) FROM purchase_orders WHERE id = ?", (order,)) == 1
    rows: list[tuple[str, str, str, Any]] = [
        ("employee", "post", "/api/auth/login", {"user_id": USERS["employee"]}),
        ("employee", "post", "/api/companies", {"name": "Becker Consulting"}),
        ("admin", "patch", "/api/company", {"description": "Smart building systems."}),
        ("finance", "post", "/api/finance/invoices", {"type": "AP", "counterparty": "Nordlicht Cloud GmbH",
                                                      "net": 120, "status": "sent", "category": "cloud"}),
        ("finance", "patch", f"/api/finance/invoices/{draft}", {"description": "Workshop day"}),
        ("finance", "post", f"/api/finance/invoices/{draft}/send", None),
        ("finance", "post", f"/api/finance/invoices/{posted}/void", {"reason": "Entered twice"}),
        ("finance", "post", f"/api/finance/invoices/{ids['receivable']}/payments", {"amount": 50}),
        ("employee", "post", "/api/finance/expenses", {"amount": 30, "category": "travel", "description": "Bus"}),
        ("finance", "post", f"/api/finance/expenses/{ids['expense']}/reimburse", None),
        ("finance", "post", "/api/finance/budgets", {"department_id": "dep_sales", "category": "marketing",
                                                     "amount": 91000}),
        ("hr", "post", "/api/hr/employees", {"name": "Ilse Brandt", "email": "ilse.brandt@novatech.example",
                                             "department_id": "dep_sales", "salary": 48000}),
        ("hr", "post", "/api/hr/employees/emp_tom_becker/salary-change", {"new_salary": 51000, "reason": "Review"}),
        ("hr", "post", "/api/hr/employees/emp_tom_becker/change", {"title": "Senior Engineer"}),
        ("employee", "post", "/api/hr/leave", {"leave_type": "annual", "start_date": "2026-12-29",
                                               "end_date": "2026-12-29"}),
        ("hr", "post", f"/api/hr/recruitment/candidates/{ids['candidate']}/move", {"stage": "interview"}),
        ("hr", "post", "/api/hr/payroll/runs", {"period": "2026-11"}),
        ("hr", "post", f"/api/hr/onboarding/tasks/{ids['onboarding_task']}/complete", {"done": True}),
        ("hr", "post", f"/api/hr/onboarding/{ids['no_checklist']}", None),
        ("procurement", "post", "/api/procurement/suppliers", {"name": "Quartz Tooling S.r.l.", "country": "Italy"}),
        ("employee", "post", "/api/procurement/requisitions", {"lines": LINE}),
        ("employee", "post", f"/api/procurement/requisitions/{to_submit}/submit", None),
        ("employee", "post", f"/api/procurement/requisitions/{to_cancel}/cancel", None),
        ("buyer", "post", f"/api/procurement/requisitions/{ids['approved_req']}/order", {"supplier_id": "sup_vertex"}),
        ("buyer", "post", "/api/procurement/purchase-orders", {"supplier_id": "sup_vertex", "lines": LINE}),
        ("buyer", "post", "/api/procurement/purchase-orders/from-quotation", {"quotation_id": ids["quotation"]}),
        ("buyer", "patch", f"/api/procurement/purchase-orders/{order}", {"title": "Cable sets"}),
        ("buyer", "post", f"/api/procurement/purchase-orders/{order}/submit", None),
        ("procurement", "post", f"/api/procurement/purchase-orders/{ids['approved_po']}/issue", None),
        ("procurement", "post", f"/api/procurement/purchase-orders/{ids['draft_po']}/cancel", None),
        ("procurement", "post", f"/api/procurement/deliveries/{ids['delivery']}/receive", {}),
        ("engineering_manager", "patch", f"/api/projects/{ids['project']}", {"note": "Scope confirmed."}),
        ("employee", "post", "/api/tasks", {"title": "Order patch cables"}),
        ("employee", "patch", f"/api/tasks/{task}", {"status": "in_progress"}),
        ("sales_manager", "post", "/api/sales/customers", {"name": "Tyrol Lodges", "country": "Austria"}),
        ("sales_manager", "post", "/api/sales/deals", {"customer_id": "cus_alpine", "title": "Extension",
                                                       "value": 40000}),
        ("sales_manager", "post", f"/api/sales/deals/{ids['deal']}/move", {"stage": "negotiation"}),
        ("employee", "post", "/api/documents", None),
        ("admin", "patch", f"/api/documents/{document}", {"title": "Site meeting notes"}),
        ("admin", "delete", f"/api/documents/{document}", None),
        ("admin", "post", "/api/approvals/policies/pol_03/propose-change", {"max_amount": 30000}),
        ("procurement", "post", f"/api/approvals/{ids['po_request']}/decide", {"decision": "approve"}),
        ("employee", "post", f"/api/approvals/{leave}/withdraw", None),
        ("admin", "patch", f"/api/admin/users/{USERS['buyer']}", {"role": "department_manager"}),
        ("admin", "put", "/api/admin/roles/employee/permissions", None),
        ("admin", "put", "/api/admin/autonomy", {"low": "confirm"}),
        ("admin", "put", "/api/settings/model", {"provider": "ollama", "base_url": "http://127.0.0.1:11434"}),
        ("admin", "delete", "/api/settings/model", None),
        ("employee", "post", "/api/auth/switch-company", {"company_id": "novatech"}),
    ]
    templates = {
        draft: "{invoice_id}", posted: "{invoice_id}", ids["receivable"]: "{invoice_id}",
        ids["expense"]: "{expense_id}", "emp_tom_becker": "{employee_id}", ids["candidate"]: "{candidate_id}",
        ids["onboarding_task"]: "{task_id}", ids["no_checklist"]: "{employee_id}", to_submit: "{requisition_id}",
        to_cancel: "{requisition_id}", ids["approved_req"]: "{requisition_id}", order: "{po_id}",
        ids["approved_po"]: "{po_id}", ids["draft_po"]: "{po_id}", ids["delivery"]: "{delivery_id}",
        ids["project"]: "{project_id}", task: "{task_id}", ids["deal"]: "{deal_id}", document: "{document_id}",
        "pol_03": "{policy_id}", ids["po_request"]: "{request_id}", leave: "{request_id}",
        USERS["buyer"]: "{user_id}", "/roles/employee/": "/roles/{role}/",
    }
    out = []
    for user, method, path, body in rows:
        template = path
        for concrete, name in templates.items():
            template = template.replace(concrete, name)
        out.append((user, method, template, path, body))
    return out


def test_every_business_write_is_logged_and_attributed(app: FastAPI, login: Login, core: Core) -> None:
    table = writes(core, login)
    covered = {(method, template) for _, method, template, _, _ in table}
    offered = {(method, path) for path, operations in app.openapi()["paths"].items() for method in operations
               if method != "get" and not path.startswith(ELSEWHERE)}
    assert offered - covered - EXEMPT == set(), "a write route is missing from this test"
    assert covered - offered == set(), "this test names a route that does not exist"
    problems = []
    administrator = core.auth.principal(USERS["admin"], "novatech")
    permissions = core.admin.permission_matrix(administrator)
    employee_permissions = sorted(next(r for r in permissions["roles"] if r["key"] == "employee")["permissions"])
    for user, method, _, path, body in table:
        client = login(user)
        before = core.db.scalar("SELECT COALESCE(MAX(seq), 0) FROM audit_log WHERE company_id = 'novatech'")
        if path == "/api/documents" and method == "post":
            response = client.post(path, files={"file": ("plan.txt", b"Rollout plan", "text/plain")})
        elif path.endswith("/roles/employee/permissions"):
            response = client.put(path, json={"permissions": employee_permissions})
        else:
            response = client.request(method.upper(), path, json=body)
        if response.status_code != 200:
            problems.append((method, path, response.status_code, response.text[:160]))
            continue
        fresh = core.db.all("SELECT user_id, result, action FROM audit_log WHERE seq > ? AND company_id IN "
                            "('novatech', '') ORDER BY seq", (before,))
        mine = [row for row in fresh if row["user_id"] == USERS[user]]
        if not mine and path != "/api/companies":
            problems.append((method, path, "no audit entry for the caller", [r["action"] for r in fresh]))
    assert problems == [], " | ".join(str(problem) for problem in problems)
    assert core.audit.verify(administrator)["ok"] is True


DENIALS = [
    ("employee", "get", "/api/hr/payroll/runs", None, "payroll.read"),
    ("employee", "get", "/api/finance/invoices", None, "finance.read"),
    ("employee", "post", "/api/hr/employees/emp_tom_becker/salary-change", {"new_salary": 99000}, "hr.manage"),
    ("employee", "post", "/api/finance/invoices", {"type": "AR", "counterparty": "X", "net": 1}, "finance.manage"),
    ("employee", "get", "/api/audit/verify", None, "audit.verify"),
    ("admin", "get", "/api/finance/overview", None, "finance.read"),
    ("admin", "get", "/api/hr/payroll/runs", None, "payroll.read"),
    ("sales_manager", "get", "/api/hr/payroll/runs", None, "payroll.read"),
    ("finance", "put", "/api/admin/autonomy", {"low": "auto"}, "admin.manage"),
    ("hr", "post", "/api/procurement/suppliers", {"name": "Nope"}, "procurement.manage"),
    ("executive", "post", "/api/hr/payroll/runs", {"period": "2026-11"}, "payroll.manage"),
]


@pytest.mark.parametrize(("user", "method", "path", "body", "permission"), DENIALS,
                         ids=[f"{d[0]}:{d[1]}:{d[2]}" for d in DENIALS])
def test_every_denial_is_logged(user: str, method: str, path: str, body: Any, permission: str | None, login: Login,
                                core: Core) -> None:
    before = core.db.scalar("SELECT COUNT(*) FROM audit_log WHERE result = 'denied'")
    response = login(user).request(method.upper(), path, json=body)
    assert response.status_code == 403 and error_code(response) == "permission_denied", response.text
    rows = core.db.all("SELECT * FROM audit_log WHERE result = 'denied' ORDER BY seq DESC LIMIT ?",
                       (core.db.scalar("SELECT COUNT(*) FROM audit_log WHERE result = 'denied'") - before,))
    assert len(rows) == 1, "exactly one denial entry per refused request"
    entry = rows[0]
    assert entry["user_id"] == USERS[user] and entry["channel"] == "ui" and entry["module"]
    if permission:
        assert f"missing permission: {permission}" in entry["detail"]
        assert response.json()["error"]["details"]["permission"] == permission


def test_the_log_is_append_only(core: Core) -> None:
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        core.db.execute("UPDATE audit_log SET detail = 'changed' WHERE seq = 5")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        core.db.execute("DELETE FROM audit_log WHERE seq = 5")
    assert core.audit.verify(core.auth.principal(USERS["admin"], "novatech"))["ok"] is True


def test_chain_verification_detects_tampering(login: Login, core: Core) -> None:
    admin = login("admin")
    intact = admin.get("/api/audit/verify").json()
    assert intact["ok"] is True and intact["entries_checked"] > 200 and intact["problem"] is None
    # Someone with direct access to the database file removes the guards and rewrites one entry.
    with core.db.connect() as raw:
        for name in [r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = "
                                               "'audit_log'")]:
            raw.execute(f'DROP TRIGGER "{name}"')
        raw.execute("UPDATE audit_log SET detail = 'Nothing to see here' WHERE company_id = 'novatech' AND seq = 40")
    changed = admin.get("/api/audit/verify").json()
    assert changed["ok"] is False and changed["problem"]["seq"] == 40
    assert "hash mismatch" in changed["problem"]["reason"]
    with core.db.connect() as raw:
        raw.execute("DELETE FROM audit_log WHERE company_id = 'novatech' AND seq = 12")
    removed = admin.get("/api/audit/verify").json()
    assert removed["ok"] is False and removed["problem"] == {"seq": 13, "reason": "sequence gap: expected 12"}
    assert login("employee").get("/api/audit/verify").status_code == 403


def test_audit_reading_is_scoped_by_role(ro_login: Login) -> None:
    everything = ro_login("admin").get("/api/audit", params={"page_size": 500}).json()
    own = ro_login("employee").get("/api/audit", params={"page_size": 500}).json()
    assert everything["total"] > 200 and len({e["user_id"] for e in everything["items"]}) > 5
    assert own["items"] and {e["user_id"] for e in own["items"]} == {USERS["employee"]}
    finance = ro_login("finance").get("/api/audit", params={"page_size": 500}).json()
    assert finance["total"] < everything["total"]
    assert not any(e["module"] in ("hr", "payroll", "admin") and e["user_id"] != USERS["finance"]
                   and e["department_id"] != "dep_finance" and e["record_type"] not in ("invoice", "expense", "budget",
                                                                                     "payment")
                   for e in finance["items"])
    filtered = ro_login("admin").get("/api/audit", params={"result": "denied"}).json()
    assert filtered["total"] >= 6 and all(e["result"] == "denied" for e in filtered["items"])
    agent = ro_login("admin").get("/api/audit", params={"channel": "agent"}).json()["items"]
    assert agent and all(e["channel"] == "agent" for e in agent)
    assert any(e["request_text"] and e["plan"] and e["tool"] for e in agent)
