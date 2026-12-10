"""Module behaviour that the other test files do not reach: finance arithmetic, periods, procurement scoring,
documents, search, exports, the dashboard and administration."""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st
from openpyxl import load_workbook

from enterpriseos.core import Core
from enterpriseos.util import PERIOD_KEYS, resolve_period

from .conftest import USERS, error_code

Login = Callable[[str], TestClient]


# ---------------------------------------------------------------------------------------------- finance
def test_an_invoice_moves_through_its_lifecycle_and_the_ledger_follows(login: Login, core: Core) -> None:
    finance = login("finance")
    before = finance.get("/api/finance/overview", params={"period": "this_month"}).json()
    created = finance.post("/api/finance/invoices", json={
        "type": "AR", "counterparty": "Solara Hotels", "issue_date": "2026-11-18",
        "lines": [{"description": "Controllers", "quantity": 4, "unit_price": 250}]}).json()
    assert (created["net"], created["vat"], created["total"], created["status"]) == (1000.0, 220.0, 1220.0, "draft")
    assert core.db.scalar("SELECT COUNT(*) FROM ledger_entries WHERE source_id = ?", (created["id"],)) == 0
    sent = finance.post(f"/api/finance/invoices/{created['id']}/send").json()
    assert sent["status"] == "sent" and sent["balance"] == 1220.0
    entries = core.db.all("SELECT debit, credit FROM ledger_entries WHERE source_id = ?", (created["id"],))
    assert sum(e["debit"] for e in entries) == pytest.approx(sum(e["credit"] for e in entries)) == pytest.approx(1220)
    after = finance.get("/api/finance/overview", params={"period": "this_month"}).json()
    assert after["revenue"] - before["revenue"] == pytest.approx(1000.0)
    assert finance.patch(f"/api/finance/invoices/{created['id']}", json={"description": "x"}).status_code == 409
    part = finance.post(f"/api/finance/invoices/{created['id']}/payments", json={"amount": 220}).json()
    assert part["record"]["amount"] == 220.0 and "no bank transfer" in part["message"].lower()
    state = finance.get(f"/api/finance/invoices/{created['id']}").json()
    assert state["status"] == "partially_paid" and state["balance"] == 1000.0
    over = finance.post(f"/api/finance/invoices/{created['id']}/payments", json={"amount": 5000})
    assert over.status_code in (409, 422)
    finance.post(f"/api/finance/invoices/{created['id']}/payments", json={})
    state = finance.get(f"/api/finance/invoices/{created['id']}").json()
    assert state["status"] == "paid" and state["balance"] == 0
    assert finance.post(f"/api/finance/invoices/{created['id']}/void", json={}).status_code == 409
    trial = finance.get("/api/finance/ledger/accounts", params={"period": "last_12_months"}).json()
    assert trial["totals"]["debit"] == pytest.approx(trial["totals"]["credit"])


def test_overdue_is_computed_and_ageing_adds_up(ro_login: Login, ro_core: Core) -> None:
    finance = ro_login("finance")
    overdue = finance.get("/api/finance/invoices", params={"status": "overdue", "page_size": 500}).json()
    assert overdue["items"] and all(i["status"] == "overdue" and i["days_overdue"] > 0 for i in overdue["items"])
    assert all(i["base_status"] in ("sent", "partially_paid") for i in overdue["items"])
    for kind in ("AR", "AP"):
        ageing = finance.get("/api/finance/ageing", params={"type": kind}).json()
        open_balance = ro_core.db.scalar(
            "SELECT SUM(total - paid_amount) FROM invoices WHERE type = ? AND status IN ('sent', 'partially_paid')",
            (kind,))
        assert sum(b["amount"] for b in ageing["buckets"]) == pytest.approx(open_balance, abs=0.05)
        assert ageing["total_outstanding"] == pytest.approx(open_balance, abs=0.05)
    alpine = [i for i in overdue["items"] if i["counterparty"] == "Alpine Retail Group" and i["days_overdue"] > 60]
    assert sum(i["balance"] for i in alpine) == pytest.approx(184000.0)


def test_budget_versus_actual_matches_the_source_records(ro_login: Login, ro_core: Core) -> None:
    report = ro_login("finance").get("/api/finance/budget-vs-actual", params={"fiscal_year": 2026, "quarter": 4}).json()
    budget = ro_core.db.scalar("SELECT SUM(amount) FROM budgets WHERE fiscal_year = 2026 AND quarter = 4")
    assert report["totals"]["budget"] == pytest.approx(budget)
    invoices = ro_core.db.scalar("SELECT SUM(net) FROM invoices WHERE type = 'AP' AND status <> 'void' AND status "
                                 "<> 'draft' AND issue_date BETWEEN '2026-10-01' AND '2026-11-18'")
    expenses = ro_core.db.scalar("SELECT SUM(amount) FROM expenses WHERE status IN ('approved', 'reimbursed') "
                                 "AND date BETWEEN '2026-10-01' AND '2026-11-18'")
    assert report["totals"]["actual"] == pytest.approx(invoices + expenses, abs=0.05)
    recruitment = next(line for line in report["lines"] if line["category"] == "recruitment")
    assert recruitment["budget"] == 60000 and recruitment["used_pct"] == pytest.approx(112.0, abs=0.05)
    assert recruitment["over_budget"] is True and abs(recruitment["variance"]) == pytest.approx(7200.0, abs=0.5)


@settings(max_examples=60, deadline=None)
@given(today=st.dates(min_value=date(2024, 1, 1), max_value=date(2030, 12, 31)), key=st.sampled_from(PERIOD_KEYS))
def test_every_period_has_a_previous_window_of_the_same_length(today: date, key: str) -> None:
    period = resolve_period(key, today)
    assert period.start <= period.end <= max(today, period.end)
    assert period.prev_end < period.start or key == "ytd"
    if key not in ("this_month", "last_month", "ytd"):
        assert abs((period.prev_end - period.prev_start) - (period.end - period.start)) <= timedelta(days=3)
    assert period.label


def test_unknown_period_is_a_validation_error(ro_login: Login) -> None:
    response = ro_login("finance").get("/api/finance/overview", params={"period": "next_decade"})
    assert response.status_code == 422 and error_code(response) == "validation_error"


# ---------------------------------------------------------------------------------------------- procurement, HR
def test_quotation_scoring_is_explained_and_deterministic(ro_login: Login) -> None:
    buyer = ro_login("procurement")
    first = buyer.post("/api/procurement/quotations/compare", json={}).json()
    again = buyer.post("/api/procurement/quotations/compare", json={}).json()
    assert first["items"] == again["items"] and len(first["items"]) == 3
    assert [i["rank"] for i in first["items"]] == [1, 2, 3] and sum(1 for i in first["items"] if i["recommended"]) == 1
    for item in first["items"]:
        weighted = sum(item["scores"][key] * weight for key, weight in first["weights"].items())
        assert item["total_score"] == pytest.approx(weighted / sum(first["weights"].values()), abs=0.06)
        assert all(0 <= score <= 100 for score in item["scores"].values())
    assert first["recommendation"]
    # With price as the only criterion the cheapest quotation wins.
    by_price = buyer.post("/api/procurement/quotations/compare", json={"weights": {
        "price": 1, "delivery_days": 0, "quality_rating": 0, "payment_terms_days": 0, "reliability": 0}}).json()
    cheapest = min(by_price["items"], key=lambda i: i["values"]["price"])
    assert by_price["items"][0]["id"] == cheapest["id"] and by_price["items"][0]["total_score"] == 100.0
    assert buyer.post("/api/procurement/quotations/compare", json={"weights": {"price": -1}}).status_code == 422


def test_leave_request_checks_balance_and_overlap(login: Login) -> None:
    tom = login("employee")
    balance = tom.get("/api/hr/leave/balance").json()
    assert balance["remaining"] == pytest.approx(balance["entitled"] + balance["carried_over"] - balance["used"]
                                                 - balance["pending"])
    too_long = tom.post("/api/hr/leave", json={"leave_type": "annual", "start_date": "2027-02-01",
                                               "end_date": "2027-05-31"})
    assert too_long.status_code in (409, 422)
    ok = tom.post("/api/hr/leave", json={"leave_type": "annual", "start_date": "2026-12-14",
                                         "end_date": "2026-12-16"}).json()
    assert ok["outcome"] == "submitted_for_approval" and ok["record"]["days"] == 3
    overlap = tom.post("/api/hr/leave", json={"leave_type": "annual", "start_date": "2026-12-15",
                                              "end_date": "2026-12-15"})
    assert overlap.status_code == 409
    backwards = tom.post("/api/hr/leave", json={"leave_type": "annual", "start_date": "2026-12-20",
                                                "end_date": "2026-12-18"})
    assert backwards.status_code == 422


def test_requisition_to_order_keeps_the_trail(login: Login, core: Core) -> None:
    tom, manager, buyer = login("employee"), login("engineering_manager"), login("buyer")
    req = tom.post("/api/procurement/requisitions", json={
        "title": "Monitors", "lines": [{"item_id": "itm_monitor", "quantity": 20}]}).json()
    assert req["status"] == "draft" and req["total"] == 4580.0
    submitted = tom.post(f"/api/procurement/requisitions/{req['id']}/submit").json()
    assert submitted["outcome"] == "submitted_for_approval"
    early = buyer.post(f"/api/procurement/requisitions/{req['id']}/order", json={"supplier_id": "sup_vertex"})
    assert early.status_code == 409, "an unapproved requisition cannot become an order"
    assert manager.post(f"/api/approvals/{submitted['approval']['id']}/decide",
                        json={"decision": "approve"}).status_code == 200
    ordered = buyer.post(f"/api/procurement/requisitions/{req['id']}/order", json={"supplier_id": "sup_vertex"}).json()
    order = ordered["record"]
    assert order["requisition_id"] == req["id"] and order["status"] in ("draft", "pending_approval")
    assert core.db.scalar("SELECT status FROM purchase_requisitions WHERE id = ?", (req["id"],)) == "converted"


# ---------------------------------------------------------------------------------------------- documents, search
def test_document_upload_is_classified_and_access_follows_classification(login: Login) -> None:
    finance, tom, hr = login("finance"), login("employee"), login("hr")
    text = (b"INVOICE\nSupplier: Helvetia Components AG\nInvoice number: HC-2231\nInvoice date: 2026-11-03\n"
            b"Net amount: 1,200.00\nVAT: 264.00\nTotal: 1,464.00\n")
    uploaded = finance.post("/api/documents", files={"file": ("helvetia-invoice.txt", text, "text/plain")},
                            data={"classification": "confidential"}).json()
    assert uploaded["doc_type"] == "invoice" and uploaded["classification"] == "confidential"
    assert uploaded["extracted"]["number"] == "HC-2231" and uploaded["extracted"]["total"] == 1464.0
    assert tom.get(f"/api/documents/{uploaded['id']}").status_code == 403
    assert tom.get(f"/api/documents/{uploaded['id']}/download").status_code == 403
    assert uploaded["id"] not in [d["id"] for d in tom.get("/api/documents", params={"page_size": 500}).json()["items"]]
    assert finance.get(f"/api/documents/{uploaded['id']}/download").content == text
    refused = finance.post("/api/documents", files={"file": ("run.exe", b"MZ", "application/octet-stream")})
    assert refused.status_code == 422
    policy = hr.get("/api/documents", params={"q": "remote working"}).json()["items"]
    assert policy and policy[0]["snippet"]


def test_search_returns_only_what_the_caller_may_open(ro_login: Login) -> None:
    def kinds(user: str, q: str) -> set[str]:
        groups = ro_login(user).get("/api/search", params={"q": q}).json()["groups"]
        return {group["type"] for group in groups if group["items"]}

    assert "invoice" in kinds("finance", "Alpine")
    assert "invoice" not in kinds("employee", "Alpine")
    assert "employee" in kinds("employee", "Hannah")
    assert kinds("employee", "INV-2026") == set()
    assert "purchase_order" in kinds("procurement", "PO-2026")
    assert "purchase_order" not in kinds("employee", "PO-2026")
    assert ro_login("finance").get("/api/search", params={"q": "a"}).json()["groups"] == []


def test_exports_carry_the_same_rows_and_are_audited(login: Login, core: Core) -> None:
    finance = login("finance")
    listed = finance.get("/api/finance/invoices", params={"type": "AP", "status": "overdue", "page_size": 500}).json()
    exported = finance.get("/api/finance/invoices/export", params={"type": "AP", "status": "overdue",
                                                                   "format": "csv"})
    rows = list(csv.DictReader(io.StringIO(exported.text.lstrip("﻿"))))
    assert len(rows) == listed["total"] == 5
    sheet = finance.get("/api/finance/invoices/export", params={"type": "AP", "status": "overdue", "format": "xlsx"})
    book = load_workbook(io.BytesIO(sheet.content))
    assert book.active.max_row == listed["total"] + 1
    assert core.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action LIKE '%export%' AND user_id = ?",
                          (USERS["finance"],)) == 2
    assert login("employee").get("/api/finance/invoices/export").status_code == 403
    assert login("employee").get("/api/hr/employees/export").status_code in (200, 403)
    directory = login("employee").get("/api/hr/employees/export", params={"format": "csv"})
    if directory.status_code == 200:
        assert "salary" not in directory.text.splitlines()[0].lower()


# ---------------------------------------------------------------------------------------------- dashboard, admin
def test_dashboard_widgets_follow_permissions(ro_login: Login) -> None:
    executive = ro_login("executive").get("/api/dashboard").json()
    employee = ro_login("employee").get("/api/dashboard").json()
    assert all(k["allowed"] and k["value"] is not None for k in executive["kpis"]) and len(executive["kpis"]) == 8
    assert {k["key"] for k in employee["kpis"] if k["allowed"]} == {"active_employees", "active_projects",
                                                                   "pending_approvals"}
    assert all(k["value"] is None for k in employee["kpis"] if not k["allowed"])
    assert employee["personal_view"] is True and employee["revenue_vs_expenses"]["allowed"] is False
    assert employee["revenue_vs_expenses"]["data"] is None and employee["revenue_vs_expenses"]["reason"]
    insights = ro_login("executive").get("/api/dashboard/insights").json()
    text = " ".join(i["text"] for i in insights)
    assert "increased by 12%" in text and "3 purchase requests require approval" in text
    assert "5 overdue supplier invoices" in text
    assert all(i["numbers"] and i["link"] and i["source"] == "Computed from live records" for i in insights)


def test_administration_changes_roles_and_autonomy(login: Login, core: Core) -> None:
    admin = login("admin")
    users = admin.get("/api/admin/users").json()
    assert len(users) == 9 and {u["role"] for u in users} >= {"administrator", "executive", "employee"}
    assert admin.patch(f"/api/admin/users/{USERS['admin']}", json={"role": "employee"}).status_code == 409
    changed = admin.patch(f"/api/admin/users/{USERS['employee']}", json={"role": "department_manager"}).json()
    assert changed["role"] == "department_manager"
    assert login("employee").get("/api/auth/me").json()["user"]["role"] == "department_manager"
    assert admin.put("/api/admin/autonomy", json={"high": "auto"}).status_code == 409, "high risk always confirms"
    autonomy = admin.put("/api/admin/autonomy", json={"low": "confirm", "confirmation_minutes": 5}).json()
    modes = {tier["tier"]: tier["mode"] for tier in autonomy["tiers"]}
    assert modes == {"read": "auto", "low": "confirm", "medium": "confirm", "high": "confirm_and_approval"}
    run = login("hr").post("/api/agent/ask", params={"stream": "false"},
                           json={"text": "Request leave from 2026-12-21 to 2026-12-22"}).json()["run"]
    assert run["status"] == "awaiting_confirmation", "a low-risk write now asks first"
    info = admin.get("/api/admin/system").json()
    assert info["version"] and info["records"]["employees"] >= 120


def test_model_settings_never_return_the_key(login: Login, core: Core) -> None:
    admin = login("admin")
    status = admin.get("/api/settings/model").json()
    assert status["engine"] == "deterministic" and "no language model" in status["label"].lower()
    saved = admin.put("/api/settings/model", json={"provider": "openai", "api_key": "test-key",
                                                   "model": "gpt-test"}).json()
    assert "test-key" not in str(saved) and saved["engine"] == "model"
    assert "test-key" not in str([dict(r) for r in core.db.all("SELECT * FROM settings")])
    assert "test-key" in core.settings.credentials_path.read_text(encoding="utf-8")
    assert login("finance").get("/api/settings/model").status_code in (200, 403)
    assert admin.delete("/api/settings/model", params={"provider": "openai"}).status_code == 200
    assert "test-key" not in core.settings.credentials_path.read_text(encoding="utf-8")
    assert admin.get("/api/settings/model").json()["engine"] == "deterministic"


def test_reset_demo_restores_the_seed(login: Login, core: Core) -> None:
    admin = login("admin")
    login("finance").post("/api/finance/invoices", json={"type": "AR", "counterparty": "Solara Hotels", "net": 77})
    invoices = core.db.scalar("SELECT COUNT(*) FROM invoices")
    assert login("employee").post("/api/admin/reset-demo").status_code == 403
    assert admin.post("/api/admin/reset-demo").status_code == 200
    assert core.db.scalar("SELECT COUNT(*) FROM invoices") == invoices - 1
    assert core.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'admin.reset_demo'") == 1
    fresh = TestClient(admin.app, base_url="http://127.0.0.1:8800")
    assert fresh.post("/api/auth/login", json={"user_id": USERS["finance"]}).status_code == 200
