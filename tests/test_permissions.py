"""Permissions are enforced in the service layer: the role matrix, field-level filtering, scoping and identity."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from enterpriseos.core import Core

from .conftest import BASE_URL, USERS, client_for, error_code

ALL = set(USERS)
MANAGERS = ALL - {"employee", "buyer", "admin"}
PROCUREMENT_READERS = {"procurement", "finance", "executive", "admin", "buyer"}
# GET route -> roles allowed (every other demo role must get 403 permission_denied)
MATRIX: dict[str, set[str]] = {
    "/api/finance/overview": {"finance", "executive"},
    "/api/finance/invoices": {"finance", "executive", "procurement"},
    "/api/finance/invoices/export": {"finance", "executive", "procurement"},
    "/api/finance/ageing": {"finance", "executive", "procurement"},
    "/api/finance/ledger": {"finance", "executive"},
    "/api/finance/ledger/accounts": {"finance", "executive"},
    "/api/finance/reports/financial": {"finance", "executive"},
    "/api/finance/expenses": ALL,
    "/api/finance/budgets": MANAGERS,
    "/api/finance/budget-vs-actual": MANAGERS,
    "/api/finance/department-spending": MANAGERS,
    "/api/hr/employees": ALL,
    "/api/hr/organisation": ALL,
    "/api/hr/headcount": ALL,
    "/api/hr/leave": ALL,
    "/api/hr/attendance": ALL,
    "/api/hr/onboarding": ALL,
    "/api/hr/payroll/my-payslips": ALL,
    "/api/hr/payroll/runs": {"hr", "finance", "executive"},
    "/api/hr/payroll/summary": {"hr", "finance", "executive"},
    "/api/hr/recruitment/candidates": {"hr", "executive"},
    "/api/hr/recruitment/openings": MANAGERS,
    "/api/procurement/catalog": ALL,
    "/api/procurement/requisitions": ALL,
    "/api/procurement/suppliers": PROCUREMENT_READERS,
    "/api/procurement/suppliers/performance": PROCUREMENT_READERS,
    "/api/procurement/quotations": PROCUREMENT_READERS,
    "/api/procurement/deliveries": PROCUREMENT_READERS,
    "/api/procurement/spend": PROCUREMENT_READERS,
    "/api/procurement/overview": PROCUREMENT_READERS,
    "/api/procurement/purchase-orders": ALL - {"employee"},
    "/api/projects": ALL,
    "/api/tasks": ALL,
    "/api/operations/kpis": ALL - {"employee", "buyer"},
    "/api/operations/bottlenecks": ALL - {"employee", "buyer"},
    "/api/operations/weekly-report": ALL - {"employee", "buyer"},
    "/api/sales/customers": {"finance", "executive", "sales_manager"},
    "/api/sales/deals": {"finance", "executive", "sales_manager"},
    "/api/sales/pipeline": {"finance", "executive", "sales_manager"},
    "/api/documents": ALL,
    "/api/approvals": ALL,
    "/api/approvals/policies": ALL,
    "/api/audit": ALL,
    "/api/audit/verify": {"admin"},
    "/api/admin/users": {"admin"},
    "/api/admin/permissions": {"admin"},
    "/api/admin/system": {"admin"},
    "/api/admin/autonomy": ALL,
    "/api/settings/model": ALL,
    "/api/dashboard": ALL,
    "/api/analytics/headcount-vs-revenue": {"finance", "executive"},
    "/api/analytics/supplier-risk": {"finance", "executive", "procurement"},
    "/api/analytics/recruitment-vs-budget": {"finance", "executive", "hr"},
    "/api/analytics/department-scorecards": ALL - {"employee", "buyer"},
    "/api/integrations": ALL,
    "/api/workflows": ALL,
    "/api/agent/tools": ALL,
}


@pytest.mark.parametrize("role", sorted(USERS))
def test_role_matrix(role: str, ro_login: Callable[[str], TestClient]) -> None:
    client = ro_login(role)
    wrong = []
    for path, allowed in MATRIX.items():
        response = client.get(path)
        expected = 200 if role in allowed else 403
        if response.status_code != expected:
            wrong.append((path, response.status_code, expected))
        elif expected == 403 and error_code(response) != "permission_denied":
            wrong.append((path, error_code(response), "permission_denied"))
    assert wrong == []


def test_requests_without_a_session_are_rejected(ro_app: FastAPI) -> None:
    client = TestClient(ro_app, base_url=BASE_URL)
    for path in ("/api/finance/invoices", "/api/auth/me", "/api/dashboard", "/api/hr/employees"):
        response = client.get(path)
        assert response.status_code == 401 and error_code(response) == "unauthenticated"
    assert client.get("/api/health").status_code == 200
    assert len(client.get("/api/auth/users").json()) == 9


def test_identity_comes_from_the_session_only(ro_app: FastAPI) -> None:
    client = client_for(ro_app, "employee")
    cookie = client.cookies.get("enterpriseos_session")
    assert cookie and "." in cookie
    # Claims in headers, query or body change nothing.
    response = client.get("/api/hr/payroll/runs?role=hr_manager&user_id=usr_hannah_vogel",
                          headers={"X-User-Id": "usr_hannah_vogel", "X-Role": "hr_manager"})
    assert response.status_code == 403
    assert client.get("/api/auth/me").json()["user"]["id"] == "usr_tom_becker"
    # A forged or tampered cookie is not a session.
    forged = TestClient(ro_app, base_url=BASE_URL)
    forged.cookies.set("enterpriseos_session", cookie[:-4] + "0000")
    assert forged.get("/api/auth/me").status_code == 401
    forged.cookies.set("enterpriseos_session", "usr_hannah_vogel.deadbeef")
    assert forged.get("/api/auth/me").status_code == 401


def test_cookie_is_http_only_and_logout_ends_the_session(app: FastAPI) -> None:
    client = TestClient(app, base_url=BASE_URL)
    response = client.post("/api/auth/login", json={"user_id": USERS["finance"]})
    header = response.headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=lax" in header
    assert client.get("/api/auth/me").status_code == 200
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/login", json={"user_id": "nobody"}).status_code == 404


def test_cross_origin_writes_and_foreign_hosts_are_refused(app: FastAPI) -> None:
    client = client_for(app, "employee")
    body = {"amount": 12, "category": "meals", "description": "Lunch"}
    refused = client.post("/api/finance/expenses", json=body, headers={"Origin": "https://evil.example"})
    assert refused.status_code == 403 and error_code(refused) == "bad_origin"
    assert client.post("/api/finance/expenses", json=body, headers={"Origin": BASE_URL}).status_code == 200
    assert client.post("/api/finance/expenses", json=body,
                       headers={"Origin": "http://localhost:5183"}).status_code == 200
    assert client.get("/api/health", headers={"Host": "evil.example"}).status_code == 400


# ------------------------------------------------------------------ an Employee and restricted data
def test_employee_profile_is_filtered_per_field(ro_login: Callable[[str], TestClient]) -> None:
    employee = ro_login("employee")
    other = employee.get("/api/hr/employees/emp_sofia_ricci").json()
    assert other["name"] == "Sofia Ricci" and other["title"] == "Chief Financial Officer"
    assert "salary" not in other or other["salary"] is None
    assert other.get("personal") is None and other.get("leave_balance") is None
    assert set(other["restricted"]) == {"salary", "personal", "hr_record"}
    own = employee.get("/api/hr/employees/emp_tom_becker").json()
    assert own["salary"] == 56000 and own["personal"]["national_id"] and own["restricted"] == []
    # HR sees everything; the executive sees salary but no personal data; the administrator sees neither.
    assert ro_login("hr").get("/api/hr/employees/emp_tom_becker").json()["restricted"] == []
    executive = ro_login("executive").get("/api/hr/employees/emp_tom_becker").json()
    assert executive["salary"] == 56000 and executive["restricted"] == ["personal"]
    admin = ro_login("admin").get("/api/hr/employees/emp_tom_becker").json()
    assert admin.get("salary") is None and set(admin["restricted"]) == {"salary", "personal", "hr_record"}
    # A department manager sees the team's leave data but no salary.
    manager = ro_login("engineering_manager").get("/api/hr/employees/emp_tom_becker").json()
    assert manager.get("salary") is None and manager["leave_balance"] is not None
    assert set(manager["restricted"]) == {"salary", "personal"}


def test_employee_sees_only_own_hr_records(ro_login: Callable[[str], TestClient], ro_core: Core) -> None:
    employee = ro_login("employee")
    leave = employee.get("/api/hr/leave?page_size=500").json()
    assert leave["total"] >= 1 and {row["employee_id"] for row in leave["items"]} == {"emp_tom_becker"}
    assert leave["scope"] == "your own records"
    attendance = employee.get("/api/hr/attendance?page_size=500").json()
    assert {row["employee_id"] for row in attendance["items"]} == {"emp_tom_becker"}
    report = employee.get("/api/hr/attendance/report").json()
    assert [row["employee_id"] for row in report["employees"]] == ["emp_tom_becker"]
    assert {row["employee_id"] for row in employee.get("/api/hr/leave/on-leave").json()["items"]} <= {"emp_tom_becker"}
    someone_else = ro_core.db.scalar("SELECT id FROM leave_requests WHERE employee_id <> 'emp_tom_becker' LIMIT 1")
    assert employee.get(f"/api/hr/leave/{someone_else}").status_code == 403
    assert employee.get("/api/hr/leave/balance?employee_id=emp_sofia_ricci").status_code == 403
    assert employee.get("/api/hr/leave/balance").json()["employee_id"] == "emp_tom_becker"
    # Exports carry the same scope.
    csv = employee.get("/api/hr/leave/export").text
    assert "Tom Becker" in csv and csv.count("\n") == leave["total"] + 1
    directory = employee.get("/api/hr/employees/export").text
    assert "salary" not in directory.lower() and "56000" not in directory


def test_employee_cannot_reach_finance_or_payroll_by_any_route(ro_login: Callable[[str], TestClient],
                                                               ro_core: Core) -> None:
    employee = ro_login("employee")
    invoice = ro_core.db.one("SELECT id, number FROM invoices WHERE type = 'AR' LIMIT 1")
    for path in ("/api/finance/invoices", f"/api/finance/invoices/{invoice['id']}", "/api/finance/invoices/export",
                 "/api/finance/ledger", "/api/finance/ledger/export", "/api/finance/overview",
                 "/api/finance/budgets", "/api/finance/budgets/export", "/api/finance/reports/financial?format=xlsx",
                 "/api/hr/payroll/runs", "/api/hr/payroll/summary", "/api/sales/customers",
                 "/api/procurement/suppliers", "/api/procurement/purchase-orders"):
        response = employee.get(path)
        assert response.status_code == 403, path
    run = ro_core.db.scalar("SELECT id FROM payroll_runs LIMIT 1")
    assert employee.get(f"/api/hr/payroll/runs/{run}").status_code == 403
    # Own payslips and own expenses are allowed, and only those.
    assert len(employee.get("/api/hr/payroll/my-payslips").json()["items"]) == 12
    expenses = employee.get("/api/finance/expenses?page_size=500").json()
    assert expenses["total"] >= 1 and {e["employee_id"] for e in expenses["items"]} == {"emp_tom_becker"}
    other = ro_core.db.scalar("SELECT id FROM expenses WHERE employee_id <> 'emp_tom_becker' LIMIT 1")
    assert employee.get(f"/api/finance/expenses/{other}").status_code == 403
    # Search shows no finance, supplier or customer records.
    for term in (invoice["number"], "Alpine", "Meridian", "Helvetia"):
        groups = {g["type"] for g in employee.get(f"/api/search?q={term}").json()["groups"]}
        assert not groups & {"invoice", "customer", "supplier", "purchase_order", "deal"}, term
    assert "employee" in {g["type"] for g in employee.get("/api/search?q=Sofia").json()["groups"]}
    # The finance manager does find them.
    groups = {g["type"] for g in ro_login("finance").get("/api/search?q=Alpine").json()["groups"]}
    assert {"invoice", "customer"} <= groups


def test_employee_dashboard_is_a_personal_workspace(ro_login: Callable[[str], TestClient]) -> None:
    board = ro_login("employee").get("/api/dashboard").json()
    assert board["personal_view"] is True
    kpis = {k["key"]: k for k in board["kpis"]}
    for key in ("total_revenue", "total_expenses", "net_profit", "outstanding_invoices", "pending_purchase_orders"):
        assert kpis[key]["allowed"] is False and kpis[key]["value"] is None
    assert kpis["active_employees"]["value"] == 120 and kpis["active_projects"]["allowed"] is True
    for name in ("revenue_vs_expenses", "outstanding_invoices", "procurement_spending", "department_performance"):
        assert board[name] == {"allowed": False, "data": None, "reason": "Restricted for your role"}
    assert board["my_work"]["allowed"] and board["my_work"]["data"]["tasks"]
    texts = " ".join(i["text"] for i in board["insights"]["data"])
    assert "overdue supplier invoices" not in texts and "EUR 184,000" not in texts
    assert all(a["link"].startswith("/projects") or a["link"].startswith("/workflows")
               for a in board["alerts"]["data"])


def test_department_scope_for_managers(ro_login: Callable[[str], TestClient], ro_core: Core) -> None:
    manager = ro_login("engineering_manager")
    leave = manager.get("/api/hr/leave?page_size=500").json()
    departments = {row["department"] for row in leave["items"]}
    assert departments == {"Engineering"} and leave["scope"] == "the Engineering department"
    budget = manager.get("/api/finance/budget-vs-actual").json()
    assert {d["department"] for d in budget["departments"]} == {"Engineering"}
    assert manager.get("/api/finance/budget-vs-actual?department_id=dep_sales").status_code == 403
    expenses = manager.get("/api/finance/expenses?page_size=500").json()
    assert {e["department"] for e in expenses["items"]} == {"Engineering"}
    orders = manager.get("/api/procurement/purchase-orders?page_size=500").json()
    assert {o["department"] for o in orders["items"]} == {"Engineering"}
    # The HR manager reads the HR budget lines (recruitment) but no invoices.
    hr = ro_login("hr")
    lines = hr.get("/api/finance/budget-vs-actual").json()["lines"]
    assert {line["department"] for line in lines} == {"HR"} and "recruitment" in {line["category"] for line in lines}
    assert hr.get("/api/finance/invoices").status_code == 403
    # The procurement manager sees only supplier invoices linked to purchase orders.
    invoices = ro_login("procurement").get("/api/finance/invoices?page_size=500").json()
    assert invoices["total"] > 0
    assert all(i["type"] == "AP" and i["po_id"] for i in invoices["items"])
    unlinked = ro_core.db.scalar("SELECT id FROM invoices WHERE type = 'AP' AND po_id IS NULL LIMIT 1")
    assert ro_login("procurement").get(f"/api/finance/invoices/{unlinked}").status_code == 403
    # Sales is department-scoped: the Engineering manager holds sales.manage but is not in Sales.
    assert manager.get("/api/sales/customers").status_code == 403
    assert ro_login("sales_manager").get("/api/sales/pipeline").json()["can_manage"] is True


def test_projects_show_money_only_to_managers(ro_login: Callable[[str], TestClient]) -> None:
    employee = ro_login("employee")
    projects = employee.get("/api/projects").json()
    assert projects["total"] == 14
    assert all(p["budget"] is None and p["financials_visible"] is False for p in projects["items"])
    detail = employee.get("/api/projects/prj_cloud").json()
    assert detail["tasks_scope"] == "your tasks only"
    assert detail["tasks"] and {t["assignee_id"] for t in detail["tasks"]} == {"emp_tom_becker"}
    assert ro_login("finance").get("/api/projects/prj_cloud").json()["budget"] == 480000


def test_denials_are_written_to_the_audit_log(login: Callable[[str], TestClient], core: Core) -> None:
    before = core.db.scalar("SELECT COUNT(*) FROM audit_log WHERE result = 'denied' AND user_id = 'usr_tom_becker'")
    assert login("employee").get("/api/hr/payroll/runs").status_code == 403
    assert login("employee").get("/api/finance/ledger").status_code == 403
    rows = core.db.all("SELECT * FROM audit_log WHERE result = 'denied' AND user_id = 'usr_tom_becker' "
                       "ORDER BY seq DESC LIMIT 2")
    assert core.db.scalar("SELECT COUNT(*) FROM audit_log WHERE result = 'denied' AND user_id = 'usr_tom_becker'") \
        == before + 2
    assert "payroll.read" in rows[1]["detail"] and "finance.read" in rows[0]["detail"]
    # The denial is visible to the auditor.
    seen = login("admin").get("/api/audit?result=denied&user_id=usr_tom_becker").json()
    assert seen["total"] >= 2


# ------------------------------------------------------------------ administrator and the data-driven matrix
def test_administrator_is_kept_out_of_protected_data(login: Callable[[str], TestClient], core: Core) -> None:
    admin = login("admin")
    matrix = admin.get("/api/admin/permissions").json()
    current = next(r for r in matrix["roles"] if r["key"] == "administrator")["permissions"]
    for forbidden in ("approvals.decide", "hr.salary.read", "payroll.read", "finance.read"):
        assert forbidden not in current
        response = admin.put("/api/admin/roles/administrator/permissions",
                             json={"permissions": [*current, forbidden]})
        assert response.status_code == 409 and "Segregation of duties" in response.json()["error"]["message"]
    # It cannot lock itself out, edit system roles, or hand out automation permissions.
    response = admin.put("/api/admin/roles/administrator/permissions",
                         json={"permissions": [x for x in current if x != "admin.manage"]})
    assert response.status_code == 409
    assert admin.put("/api/admin/roles/workflow/permissions", json={"permissions": []}).status_code == 409
    employee = next(r for r in matrix["roles"] if r["key"] == "employee")["permissions"]
    assert admin.put("/api/admin/roles/employee/permissions",
                     json={"permissions": [*employee, "automation.finance"]}).status_code == 409
    assert admin.put("/api/admin/roles/employee/permissions",
                     json={"permissions": [*employee, "made.up"]}).status_code == 422
    # Deciding approvals is refused whatever the request.
    pending = core.db.scalar("SELECT id FROM approval_requests WHERE status = 'pending' LIMIT 1")
    response = admin.post(f"/api/approvals/{pending}/decide", json={"decision": "approve"})
    assert response.status_code == 403
    assert core.db.scalar("SELECT status FROM approval_requests WHERE id = ?", (pending,)) == "pending"


def test_the_permission_matrix_is_data_driven_and_audited(login: Callable[[str], TestClient], core: Core) -> None:
    admin, employee = login("admin"), login("employee")
    assert employee.get("/api/procurement/catalog").status_code == 200
    matrix = admin.get("/api/admin/permissions").json()
    current = next(r for r in matrix["roles"] if r["key"] == "employee")["permissions"]
    changed = admin.put("/api/admin/roles/employee/permissions",
                        json={"permissions": [x for x in current if x != "procurement.requisition"]})
    assert changed.status_code == 200
    # The very next request of the employee is checked against the new matrix.
    assert employee.get("/api/procurement/catalog").status_code == 403
    assert employee.post("/api/procurement/requisitions",
                         json={"lines": [{"item_id": "itm_monitor", "quantity": 1}]}).status_code == 403
    entry = core.db.one("SELECT * FROM audit_log WHERE action = 'admin.roles.update' ORDER BY seq DESC LIMIT 1")
    assert "Removed: procurement.requisition" in entry["detail"] and entry["user_id"] == "usr_marco_bellini"
    # Only administrators may edit; role changes are audited; the last administrator cannot be demoted.
    assert employee.put("/api/admin/roles/employee/permissions", json={"permissions": current}).status_code == 403
    assert admin.patch("/api/admin/users/usr_marco_bellini", json={"role": "employee"}).status_code == 409
    promoted = admin.patch("/api/admin/users/usr_stefan_novak", json={"role": "department_manager"})
    assert promoted.status_code == 200 and promoted.json()["role"] == "department_manager"
    assert login("buyer").get("/api/operations/kpis").status_code == 200


# ------------------------------------------------------------------ company scoping
def test_companies_are_isolated(login: Callable[[str], TestClient], core: Core) -> None:
    finance = login("finance")
    created = finance.post("/api/companies", json={"name": "Orchard Labs"})
    assert created.status_code == 200
    company_id = created.json()["id"]
    assert finance.post("/api/companies", json={"name": "Orchard Labs"}).status_code == 409
    session = finance.post("/api/auth/switch-company", json={"company_id": company_id}).json()
    assert session["company"]["name"] == "Orchard Labs" and session["user"]["role"] == "administrator"
    assert len(session["companies"]) == 2
    # The new workspace is empty, and NovaTech's records are not reachable from it.
    assert finance.get("/api/hr/employees").json()["total"] == 1
    assert finance.get("/api/projects").json()["total"] == 0
    assert finance.get("/api/approvals").json()["total"] == 0
    assert finance.get("/api/documents").json()["total"] == 0
    assert finance.get("/api/hr/employees/emp_tom_becker").status_code == 404
    assert finance.get("/api/projects/prj_cloud").status_code == 404
    assert finance.get("/api/search?q=Alpine").json()["total"] == 0
    # In the new company the same person is an administrator, so finance records are off limits there.
    assert finance.get("/api/finance/invoices").status_code == 403
    assert len(finance.get("/api/approvals/policies").json()) >= 10
    assert finance.get("/api/audit").json()["total"] >= 1
    # Other users are not members.
    assert login("employee").post("/api/auth/switch-company", json={"company_id": company_id}).status_code == 404
    back = finance.post("/api/auth/switch-company", json={"company_id": "novatech"}).json()
    assert back["user"]["role"] == "finance_manager"
    assert finance.get("/api/finance/invoices").json()["total"] > 300
    assert core.db.scalar("SELECT COUNT(*) FROM employees WHERE company_id = ?", (company_id,)) == 1
