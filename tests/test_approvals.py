"""Approvals cannot be bypassed: state machines, amount bands, self-approval, wrong roles, database guards."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from enterpriseos.core import Core

from .conftest import TODAY, error_code

Login = Callable[[str], TestClient]


def draft_po(client: TestClient, quantity: float = 10, price: float = 1180.0, supplier: str = "sup_vertex",
             department: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"supplier_id": supplier,
                            "lines": [{"item_id": "itm_laptop", "quantity": quantity, "unit_price": price}]}
    if department:
        body["department_id"] = department
    response = client.post("/api/procurement/purchase-orders", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def submit_po(client: TestClient, po_id: str) -> dict[str, Any]:
    response = client.post(f"/api/procurement/purchase-orders/{po_id}/submit")
    assert response.status_code == 200, response.text
    return response.json()


def decide(client: TestClient, request_id: str, decision: str = "approve", comment: str | None = None) -> Any:
    return client.post(f"/api/approvals/{request_id}/decide", json={"decision": decision, "comment": comment})


# ------------------------------------------------------------------ purchase orders
def test_purchase_order_flow_through_approval(login: Login, core: Core) -> None:
    buyer, manager = login("buyer"), login("procurement")
    po = draft_po(buyer)
    assert po["status"] == "draft" and po["net"] == 11800 and po["approval"] is None
    # A draft cannot be issued, and its status cannot be set through the API.
    assert manager.post(f"/api/procurement/purchase-orders/{po['id']}/issue").status_code == 409
    assert buyer.patch(f"/api/procurement/purchase-orders/{po['id']}", json={"status": "approved"}).status_code == 422
    result = submit_po(buyer, po["id"])
    assert result["outcome"] == "submitted_for_approval"
    assert "has not been issued to the supplier" in result["message"]
    approval = result["approval"]
    assert approval["status"] == "pending" and approval["amount"] == 11800
    assert [s["approver_role"] for s in approval["steps"]] == ["procurement_manager"]
    assert approval["waiting_for"] == ["Luca Ferraro"]
    assert "up to EUR 25,000" in approval["policy_rule"]
    assert result["record"]["status"] == "pending_approval"
    # Still not issuable while pending; editing is closed.
    assert manager.post(f"/api/procurement/purchase-orders/{po['id']}/issue").status_code == 409
    assert buyer.patch(f"/api/procurement/purchase-orders/{po['id']}", json={"title": "x"}).status_code == 409
    # The Procurement Manager approves in the Approval Center.
    queue = manager.get("/api/approvals?scope=to_decide").json()
    assert approval["id"] in {r["id"] for r in queue["items"]}
    decided = decide(manager, approval["id"])
    assert decided.status_code == 200 and decided.json()["status"] == "approved"
    fresh = manager.get(f"/api/procurement/purchase-orders/{po['id']}").json()
    assert fresh["status"] == "approved" and fresh["issued_at"] is None
    issued = manager.post(f"/api/procurement/purchase-orders/{po['id']}/issue").json()
    assert issued["record"]["status"] == "issued"
    assert "No connector has confirmed a transmission" in issued["message"]
    assert issued["record"]["transmitted_via"] is None
    assert len(issued["record"]["deliveries"]) == 1
    # The whole history is in the audit log, including the two refused attempts to issue.
    history = [(r["action"], r["result"]) for r in core.db.all(
        "SELECT action, result FROM audit_log WHERE record_id = ? ORDER BY seq", (po["id"],))]
    assert history == [("procurement.po.create", "success"), ("procurement.po.issue", "failed"),
                       ("approvals.submit", "pending_approval"), ("procurement.po.issue", "failed"),
                       ("approvals.approve", "success"), ("procurement.po.issue", "success")]


def test_the_requester_cannot_approve_their_own_purchase_order(login: Login) -> None:
    manager, executive = login("procurement"), login("executive")
    po = draft_po(manager)
    approval = submit_po(manager, po["id"])["approval"]
    # The only Procurement Manager is the requester, so the step is escalated to the Executive.
    step = approval["steps"][0]
    assert step["approver_role"] == "executive" and step["escalated_from"] == "procurement_manager"
    assert approval["waiting_for"] == ["Elena Marchetti"] and approval["can_decide"] is False
    refused = decide(manager, approval["id"])
    assert refused.status_code == 403 and "your own request" in refused.json()["error"]["message"]
    assert manager.get(f"/api/procurement/purchase-orders/{po['id']}").json()["status"] == "pending_approval"
    assert decide(executive, approval["id"]).json()["status"] == "approved"
    assert manager.get(f"/api/procurement/purchase-orders/{po['id']}").json()["status"] == "approved"


@pytest.mark.parametrize(("who", "allowed"), [("finance", False), ("employee", False), ("admin", False),
                                             ("hr", False), ("executive", False), ("buyer", False),
                                             ("procurement", True)])
def test_only_the_role_named_by_the_policy_can_decide(who: str, allowed: bool, login: Login, core: Core) -> None:
    po = draft_po(login("buyer"))
    approval = submit_po(login("buyer"), po["id"])["approval"]
    response = decide(login(who), approval["id"])
    assert response.status_code == (200 if allowed else 403)
    status = core.db.scalar("SELECT status FROM purchase_orders WHERE id = ?", (po["id"],))
    assert status == ("approved" if allowed else "pending_approval")
    if not allowed:
        assert error_code(response) == "permission_denied"
        denied = core.db.one("SELECT * FROM audit_log WHERE result = 'denied' ORDER BY seq DESC LIMIT 1")
        assert denied["action"] == "approvals.decide"


@pytest.mark.parametrize(("quantity", "chain"), [
    (10, ["procurement_manager"]),                                       # EUR 11,800
    (21, ["procurement_manager"]),                                       # EUR 24,780
    (22, ["procurement_manager", "finance_manager"]),                    # EUR 25,960
    (84, ["procurement_manager", "finance_manager"]),                    # EUR 99,120
    (90, ["procurement_manager", "finance_manager", "executive"]),       # EUR 106,200
])
def test_amount_bands_pick_the_chain(quantity: int, chain: list[str], login: Login) -> None:
    po = draft_po(login("buyer"), quantity=quantity)
    approval = submit_po(login("buyer"), po["id"])["approval"]
    assert [s["approver_role"] for s in approval["steps"]] == chain
    assert [s["status"] for s in approval["steps"]] == ["pending"] + ["waiting"] * (len(chain) - 1)


def test_multi_step_chain_needs_every_step_in_order(login: Login, core: Core) -> None:
    buyer = login("buyer")
    po = draft_po(buyer, quantity=90)
    approval = submit_po(buyer, po["id"])["approval"]
    rid = approval["id"]
    # Later approvers cannot jump the queue.
    assert decide(login("executive"), rid).status_code == 403
    assert decide(login("finance"), rid).status_code == 403
    after_first = decide(login("procurement"), rid).json()
    assert after_first["status"] == "pending" and after_first["current_step"] == 2
    assert core.db.scalar("SELECT status FROM purchase_orders WHERE id = ?", (po["id"],)) == "pending_approval"
    # The first approver cannot approve the next step as well.
    assert decide(login("procurement"), rid).status_code == 403
    after_second = decide(login("finance"), rid).json()
    assert after_second["status"] == "pending" and after_second["waiting_for"] == ["Elena Marchetti"]
    assert core.db.scalar("SELECT status FROM purchase_orders WHERE id = ?", (po["id"],)) == "pending_approval"
    done = decide(login("executive"), rid).json()
    assert done["status"] == "approved" and [s["status"] for s in done["steps"]] == ["approved"] * 3
    assert core.db.scalar("SELECT status FROM purchase_orders WHERE id = ?", (po["id"],)) == "approved"
    assert decide(login("executive"), rid).status_code == 409


def test_rejection_needs_a_comment_and_ends_the_request(login: Login, core: Core) -> None:
    buyer = login("buyer")
    po = draft_po(buyer, quantity=30)
    rid = submit_po(buyer, po["id"])["approval"]["id"]
    assert decide(login("procurement"), rid, "reject").status_code == 422
    assert decide(login("procurement"), rid, "maybe").status_code == 422
    rejected = decide(login("procurement"), rid, "reject", "Use the framework contract instead.").json()
    assert rejected["status"] == "rejected"
    assert [s["status"] for s in rejected["steps"]] == ["rejected", "skipped"]
    assert rejected["steps"][0]["comment"] == "Use the framework contract instead."
    assert core.db.scalar("SELECT status FROM purchase_orders WHERE id = ?", (po["id"],)) == "rejected"
    assert login("procurement").post(f"/api/procurement/purchase-orders/{po['id']}/issue").status_code == 409
    note = core.db.one("SELECT * FROM notifications WHERE user_id = 'usr_stefan_novak' ORDER BY rowid DESC LIMIT 1")
    assert "rejected" in note["title"]


def test_only_the_requester_can_withdraw(login: Login, core: Core) -> None:
    buyer = login("buyer")
    po = draft_po(buyer)
    rid = submit_po(buyer, po["id"])["approval"]["id"]
    assert login("procurement").post(f"/api/approvals/{rid}/withdraw").status_code == 403
    withdrawn = buyer.post(f"/api/approvals/{rid}/withdraw").json()
    assert withdrawn["status"] == "withdrawn"
    assert core.db.scalar("SELECT status FROM purchase_orders WHERE id = ?", (po["id"],)) == "draft"
    assert decide(login("procurement"), rid).status_code == 409
    # It can be edited and submitted again; that creates a new request.
    again = submit_po(buyer, po["id"])["approval"]
    assert again["id"] != rid and again["status"] == "pending"


def test_non_buyers_cannot_prepare_purchase_orders(login: Login) -> None:
    body = {"supplier_id": "sup_vertex", "lines": [{"item_id": "itm_laptop", "quantity": 1}]}
    for who in ("employee", "engineering_manager", "finance", "executive", "admin"):
        response = login(who).post("/api/procurement/purchase-orders", json=body)
        assert response.status_code == 403, who
    assert "raise a purchase requisition instead" in login("employee").post(
        "/api/procurement/purchase-orders", json=body).json()["error"]["message"]


# ------------------------------------------------------------------ the database refuses what the services refuse
def test_database_triggers_guard_the_approved_state(login: Login, core: Core) -> None:
    po = draft_po(login("buyer"))
    with core.db.connect() as conn:
        for sql in ("UPDATE purchase_orders SET status = 'approved' WHERE id = ?",
                    "UPDATE purchase_orders SET status = 'issued' WHERE id = ?"):
            with pytest.raises(sqlite3.IntegrityError, match="approval required"):
                conn.execute(sql, (po["id"],))
        with pytest.raises(sqlite3.IntegrityError, match="initial state"):
            conn.execute(
                "INSERT INTO purchase_orders (id, company_id, number, supplier_id, title, order_date, status, "
                "source, created_at, updated_at) VALUES ('po_forged', 'novatech', 'PO-X', 'sup_vertex', 'Forged', "
                "?, 'approved', 'manual', 'now', 'now')", (TODAY.isoformat(),))
        # A request that claims to be approved while a step is not approved does not count either.
        rid = submit_po(login("buyer"), po["id"])["approval"]["id"]
        conn.execute("UPDATE approval_requests SET status = 'approved' WHERE id = ?", (rid,))
        with pytest.raises(sqlite3.IntegrityError, match="approval required"):
            conn.execute("UPDATE purchase_orders SET status = 'approved' WHERE id = ?", (po["id"],))
        for table, column in (("expenses", "approved"), ("leave_requests", "approved"),
                              ("purchase_requisitions", "approved")):
            target = conn.execute(f"SELECT id FROM {table} WHERE status IN ('submitted', 'pending', "
                                  "'pending_approval') LIMIT 1").fetchone()[0]
            with pytest.raises(sqlite3.IntegrityError, match="approval required"):
                conn.execute(f"UPDATE {table} SET status = ? WHERE id = ?", (column, target))
    assert core.db.scalar("SELECT COUNT(*) FROM purchase_orders WHERE id = 'po_forged'") == 0


# ------------------------------------------------------------------ expenses, requisitions, leave
def test_expense_policy_bands(login: Login, core: Core) -> None:
    employee = login("employee")
    small = employee.post("/api/finance/expenses", json={"amount": 120, "category": "meals",
                                                         "description": "Client lunch"}).json()
    assert small["outcome"] == "auto_approved" and small["record"]["status"] == "approved"
    assert small["approval"]["auto_approved"] is True and small["approval"]["steps"] == []
    assert core.db.scalar("SELECT COUNT(*) FROM ledger_entries WHERE source_type = 'expense' AND source_id = ?",
                          (small["record"]["id"],)) == 2
    medium = employee.post("/api/finance/expenses", json={"amount": 500.01, "category": "travel",
                                                          "description": "Workshop travel"}).json()
    assert medium["outcome"] == "submitted_for_approval" and medium["record"]["status"] == "submitted"
    assert [s["approver_role"] for s in medium["approval"]["steps"]] == ["department_manager"]
    assert medium["approval"]["waiting_for"] == ["Alessandro Russo"]
    assert core.db.scalar("SELECT COUNT(*) FROM ledger_entries WHERE source_id = ?", (medium["record"]["id"],)) == 0
    large = employee.post("/api/finance/expenses", json={"amount": 5200, "category": "training",
                                                         "description": "Conference"}).json()
    assert [s["approver_role"] for s in large["approval"]["steps"]] == ["department_manager", "finance_manager"]
    # The Sales manager is not Tom's manager; Tom cannot approve himself.
    rid = medium["approval"]["id"]
    assert decide(login("sales_manager"), rid).status_code == 403
    assert decide(employee, rid).status_code == 403
    assert decide(login("engineering_manager"), rid).json()["status"] == "approved"
    expense = employee.get(f"/api/finance/expenses/{medium['record']['id']}").json()
    assert expense["status"] == "approved"
    assert core.db.scalar("SELECT COUNT(*) FROM ledger_entries WHERE source_id = ?", (medium["record"]["id"],)) == 2
    # Only finance reimburses, and only approved expenses.
    assert employee.post(f"/api/finance/expenses/{expense['id']}/reimburse").status_code == 403
    assert login("finance").post(f"/api/finance/expenses/{large['record']['id']}/reimburse").status_code == 409
    assert login("finance").post(f"/api/finance/expenses/{expense['id']}/reimburse").json()["status"] == "reimbursed"


def test_a_managers_own_expense_is_escalated(login: Login) -> None:
    manager = login("engineering_manager")
    result = manager.post("/api/finance/expenses", json={"amount": 900, "category": "travel",
                                                         "description": "Supplier visit"}).json()
    step = result["approval"]["steps"][0]
    assert step["approver_role"] == "executive" and step["escalated_from"] == "department_manager"
    assert decide(manager, result["approval"]["id"]).status_code == 403


def test_requisition_policy_and_escalation(login: Login, core: Core) -> None:
    employee = login("employee")
    small = employee.post("/api/procurement/requisitions",
                          json={"lines": [{"item_id": "itm_headset", "quantity": 2}]}).json()
    assert small["status"] == "draft" and small["total"] == 178
    result = employee.post(f"/api/procurement/requisitions/{small['id']}/submit").json()
    assert result["outcome"] == "auto_approved" and result["record"]["status"] == "approved"
    big = employee.post("/api/procurement/requisitions",
                        json={"lines": [{"item_id": "itm_monitor", "quantity": 20}]}).json()
    assert big["total"] == 4580
    # Somebody else cannot submit it.
    assert login("buyer").post(f"/api/procurement/requisitions/{big['id']}/submit").status_code == 403
    result = employee.post(f"/api/procurement/requisitions/{big['id']}/submit").json()
    assert result["outcome"] == "submitted_for_approval"
    assert result["approval"]["waiting_for"] == ["Alessandro Russo"]
    assert employee.post(f"/api/procurement/requisitions/{big['id']}/submit").status_code == 409
    # Operations has no manager among the users: the seeded request is escalated to the Executive.
    escalated = core.db.one(
        "SELECT a.id FROM approval_requests a JOIN approval_steps s ON s.request_id = a.id WHERE a.status = "
        "'pending' AND a.request_type = 'purchase_requisition' AND s.escalated_from = 'department_manager'")
    assert escalated is not None
    seen = login("executive").get(f"/api/approvals/{escalated['id']}").json()
    assert seen["can_decide"] is True and seen["waiting_for"] == ["Elena Marchetti"]
    # Procurement turns an approved requisition into a draft purchase order (which needs its own approval).
    assert decide(login("engineering_manager"), result["approval"]["id"]).json()["status"] == "approved"
    order = login("buyer").post(f"/api/procurement/requisitions/{big['id']}/order",
                                json={"supplier_id": "sup_vertex"}).json()
    assert order["outcome"] == "drafted" and order["record"]["status"] == "draft"
    assert employee.get(f"/api/procurement/requisitions/{big['id']}").json()["status"] == "converted"


def test_leave_request_goes_to_the_department_manager(login: Login, core: Core) -> None:
    employee = login("employee")
    body = {"start_date": "2027-02-01", "end_date": "2027-02-05", "leave_type": "annual", "reason": "Ski week"}
    result = employee.post("/api/hr/leave", json=body).json()
    assert result["outcome"] == "submitted_for_approval" and result["record"]["days"] == 5
    assert result["approval"]["waiting_for"] == ["Alessandro Russo"]
    assert employee.post("/api/hr/leave", json=body).status_code == 409  # overlap
    assert employee.post("/api/hr/leave", json={"start_date": "2027-03-01", "end_date": "2027-04-30"}
                         ).status_code == 409  # more than the balance
    assert employee.post("/api/hr/leave", json={"start_date": "2027-02-06", "end_date": "2027-02-07"}
                         ).status_code == 422  # a weekend
    assert login("buyer").post("/api/hr/leave", json={**body, "employee_id": "emp_tom_becker"}).status_code == 403
    rid = result["approval"]["id"]
    assert decide(login("hr"), rid).status_code == 403
    assert decide(login("engineering_manager"), rid).json()["status"] == "approved"
    assert core.db.scalar("SELECT status FROM leave_requests WHERE id = ?", (result["record"]["id"],)) == "approved"
    balance = employee.get("/api/hr/leave/balance").json()
    assert balance["entitled"] == 26


# ------------------------------------------------------------------ changes that are applied only when approved
def test_budget_change_applies_only_after_approval(login: Login, core: Core) -> None:
    finance, executive = login("finance"), login("executive")
    before = core.db.one("SELECT * FROM budgets WHERE department_id = 'dep_sales' AND category = 'marketing' "
                         "AND fiscal_year = ? AND quarter = 4", (TODAY.year,))
    body = {"department_id": "dep_sales", "category": "marketing", "fiscal_year": TODAY.year, "quarter": 4,
            "amount": before["amount"] + 10000}
    assert login("sales_manager").post("/api/finance/budgets", json=body).status_code == 403
    result = finance.post("/api/finance/budgets", json=body).json()
    assert result["outcome"] == "submitted_for_approval"
    assert [s["approver_role"] for s in result["approval"]["steps"]] == ["executive"]
    assert core.db.scalar("SELECT amount FROM budgets WHERE id = ?", (before["id"],)) == before["amount"]
    assert decide(finance, result["approval"]["id"]).status_code == 403
    assert decide(executive, result["approval"]["id"]).json()["status"] == "approved"
    assert core.db.scalar("SELECT amount FROM budgets WHERE id = ?", (before["id"],)) == before["amount"] + 10000
    assert finance.post("/api/finance/budgets", json=body).status_code == 409  # already that amount


def test_supplier_payment_needs_approval_but_a_receipt_does_not(login: Login, core: Core) -> None:
    finance, executive = login("finance"), login("executive")
    bill = core.db.one("SELECT * FROM invoices WHERE type = 'AP' AND status = 'sent' AND total < 60000 LIMIT 1")
    result = finance.post(f"/api/finance/invoices/{bill['id']}/payments", json={}).json()
    assert result["outcome"] == "submitted_for_approval" and result["record"] is None
    assert "Nothing has been recorded yet" in result["message"] and "no bank transfer" in result["message"]
    assert core.db.scalar("SELECT COUNT(*) FROM payments WHERE invoice_id = ?", (bill["id"],)) == 0
    assert core.db.scalar("SELECT status FROM invoices WHERE id = ?", (bill["id"],)) == "sent"
    # A second request for the same balance is refused while the first is pending.
    assert finance.post(f"/api/finance/invoices/{bill['id']}/payments", json={}).status_code == 409
    rid = result["approval"]["id"]
    assert decide(finance, rid).status_code == 403
    assert decide(executive, rid).json()["status"] == "approved"
    paid = finance.get(f"/api/finance/invoices/{bill['id']}").json()
    assert paid["status"] == "paid" and paid["balance"] == 0
    assert paid["payments"][0]["approval_request_id"] == rid and paid["payments"][0]["direction"] == "out"
    # Money received on a receivable is recorded at once.
    receivable = core.db.one("SELECT * FROM invoices WHERE type = 'AR' AND status = 'sent' LIMIT 1")
    receipt = finance.post(f"/api/finance/invoices/{receivable['id']}/payments", json={"amount": 100}).json()
    assert receipt["outcome"] == "executed" and receipt["record"]["direction"] == "in"
    assert finance.get(f"/api/finance/invoices/{receivable['id']}").json()["base_status"] == "partially_paid"
    assert finance.post(f"/api/finance/invoices/{receivable['id']}/payments",
                        json={"amount": receivable["total"]}).status_code == 409  # more than the balance
    assert abs(core.db.scalar("SELECT SUM(debit) - SUM(credit) FROM ledger_entries")) < 0.01


def test_salary_and_employee_changes_wait_for_approval(login: Login, core: Core) -> None:
    hr = login("hr")
    assert login("finance").post("/api/hr/employees/emp_tom_becker/salary-change",
                                 json={"new_salary": 99000}).status_code == 403
    result = hr.post("/api/hr/employees/emp_tom_becker/salary-change", json={"new_salary": 60000}).json()
    assert [s["approver_role"] for s in result["approval"]["steps"]] == ["finance_manager", "executive"]
    assert core.db.scalar("SELECT salary FROM employees WHERE id = 'emp_tom_becker'") == 56000
    assert decide(login("finance"), result["approval"]["id"]).json()["status"] == "pending"
    assert core.db.scalar("SELECT salary FROM employees WHERE id = 'emp_tom_becker'") == 56000
    assert decide(login("executive"), result["approval"]["id"]).json()["status"] == "approved"
    assert core.db.scalar("SELECT salary FROM employees WHERE id = 'emp_tom_becker'") == 60000
    # A record change proposed by the only HR manager is escalated; rejecting leaves the record alone.
    change = hr.post("/api/hr/employees/emp_tom_becker/change", json={"title": "Senior Software Engineer"}).json()
    assert change["approval"]["steps"][0]["escalated_from"] == "hr_manager"
    decide(login("executive"), change["approval"]["id"], "reject", "Not this cycle.")
    assert core.db.scalar("SELECT title FROM employees WHERE id = 'emp_tom_becker'") == "Software Engineer"


def test_policy_changes_are_themselves_approved(login: Login, core: Core) -> None:
    admin, executive, buyer = login("admin"), login("executive"), login("buyer")
    policies = admin.get("/api/approvals/policies").json()
    small = next(p for p in policies if p["request_type"] == "purchase_order" and p["min_amount"] == 0)
    assert login("finance").post(f"/api/approvals/policies/{small['id']}/propose-change",
                                 json={"approver_roles": []}).status_code == 403
    assert admin.post(f"/api/approvals/policies/{small['id']}/propose-change",
                      json={"approver_roles": ["administrator"]}).status_code == 422
    proposed = admin.post(f"/api/approvals/policies/{small['id']}/propose-change",
                          json={"approver_roles": ["procurement_manager", "finance_manager"]}).json()
    assert proposed["outcome"] == "submitted_for_approval"
    rid = proposed["approval"]["id"]
    # Until the Executive approves, the old rule decides new requests; the administrator cannot approve it.
    assert decide(admin, rid).status_code == 403
    old = submit_po(buyer, draft_po(buyer)["id"])["approval"]
    assert [s["approver_role"] for s in old["steps"]] == ["procurement_manager"]
    assert decide(executive, rid).json()["status"] == "approved"
    new = submit_po(buyer, draft_po(buyer)["id"])["approval"]
    assert [s["approver_role"] for s in new["steps"]] == ["procurement_manager", "finance_manager"]
    entry = core.db.one("SELECT * FROM audit_log WHERE action = 'approvals.policy.changed'")
    assert entry is not None and "Finance Manager" in entry["detail"]


# ------------------------------------------------------------------ queues and visibility
def test_seeded_queues_and_visibility(ro_login: Login, ro_core: Core) -> None:
    procurement = ro_login("procurement").get("/api/approvals?scope=to_decide&page_size=100").json()["items"]
    orders = [r for r in procurement if r["request_type"] == "purchase_order"]
    assert len(orders) == 4 and all(r["can_decide"] for r in orders)
    finance = ro_login("finance").get("/api/approvals?scope=to_decide&page_size=100").json()["items"]
    helvetia = next(r for r in finance if "12,000" in r["title"])
    assert helvetia["current_step"] == 2 and helvetia["steps"][0]["decided_by_name"] == "Luca Ferraro"
    # An employee sees only own requests; the administrator sees all but can decide none.
    mine = ro_login("employee").get("/api/approvals?page_size=100").json()["items"]
    assert mine and {r["requester_id"] for r in mine} == {"emp_tom_becker"}
    foreign = next(r["id"] for r in procurement if r["requester_id"] != "emp_tom_becker")
    assert ro_login("employee").get(f"/api/approvals/{foreign}").status_code == 403
    everything = ro_login("admin").get("/api/approvals?page_size=200").json()
    assert everything["total"] == ro_core.db.scalar("SELECT COUNT(*) FROM approval_requests")
    assert not any(r["can_decide"] for r in everything["items"])
    counts = ro_login("executive").get("/api/approvals/counts").json()
    assert counts["pending"] == ro_core.db.scalar("SELECT COUNT(*) FROM approval_requests WHERE status = 'pending'")
    assert counts["to_decide"] >= 2
    # A department manager sees the own department's queue only.
    sales = ro_login("sales_manager").get("/api/approvals?scope=to_decide&page_size=100").json()["items"]
    assert sales and {r["department"] for r in sales} == {"Sales"}
    csv = ro_login("employee").get("/api/approvals/export").text
    assert csv.count("\n") == len(mine) + 1
