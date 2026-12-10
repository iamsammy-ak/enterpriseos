"""Seed integrity and reconciliation: the dashboard equals the records, and the brief's statements are true."""

from __future__ import annotations

import hashlib
from datetime import date, timedelta
from pathlib import Path

import pytest

from enterpriseos.config import Settings
from enterpriseos.core import Core
from enterpriseos.seed import canon
from enterpriseos.util import quarter_of, quarter_start, shift_quarter

from .conftest import TODAY, USERS

CID = "novatech"
Q_START = quarter_start(TODAY.year, quarter_of(TODAY))


def test_company_and_headcount_match_the_canon(ro_core: Core) -> None:
    db = ro_core.db
    assert db.scalar("SELECT name FROM companies WHERE id = ?", (CID,)) == "NovaTech Solutions"
    assert db.scalar("SELECT COUNT(*) FROM employees WHERE company_id = ? AND status = 'active'", (CID,)) == 120
    for key, name, _, count in canon.DEPARTMENTS:
        assert db.scalar("SELECT COUNT(*) FROM employees WHERE department_id = ? AND status = 'active'",
                         (f"dep_{key}",)) == count, name
    assert db.scalar("SELECT COUNT(*) FROM employees WHERE status = 'terminated'") >= 3


def test_named_people_and_demo_users(ro_core: Core) -> None:
    db = ro_core.db
    for name, title, *_ in canon.PEOPLE:
        row = db.one("SELECT title, email FROM employees WHERE name = ?", (name,))
        assert row is not None and row["title"] == title
        assert row["email"].endswith("@novatech.example") and row["email"].isascii()
    assert db.scalar("SELECT email FROM employees WHERE name = 'Amélie Laurent'") == \
        "amelie.laurent@novatech.example"
    users = {u["id"]: u for u in ro_core.auth.demo_users()}
    assert set(users) == set(USERS.values())
    assert users["usr_marco_bellini"]["role"] == "administrator"
    assert users["usr_tom_becker"]["role"] == "employee"
    assert users["usr_javier_morales"]["department"] == "Sales"


def test_volumes_are_in_the_specified_range(core: Core) -> None:
    db = core.db

    def count(sql: str) -> int:
        return int(db.scalar(sql))

    assert 190 <= count("SELECT COUNT(*) FROM invoices WHERE type = 'AR'") <= 240
    assert 160 <= count("SELECT COUNT(*) FROM invoices WHERE type = 'AP'") <= 215
    assert 420 <= count("SELECT COUNT(*) FROM expenses") <= 470
    assert count("SELECT COUNT(*) FROM suppliers") == 18
    assert 35 <= count("SELECT COUNT(*) FROM quotations") <= 45
    assert 40 <= count("SELECT COUNT(*) FROM purchase_requisitions") <= 50
    assert 62 <= count("SELECT COUNT(*) FROM purchase_orders") <= 78
    assert count("SELECT COUNT(*) FROM customers") == 14
    assert 48 <= count("SELECT COUNT(*) FROM deals") <= 60
    assert count("SELECT COUNT(*) FROM projects") == 14
    assert 140 <= count("SELECT COUNT(*) FROM tasks") <= 175
    assert count("SELECT COUNT(*) FROM job_openings") == 6
    assert 35 <= count("SELECT COUNT(*) FROM candidates") <= 45
    assert count("SELECT COUNT(*) FROM payroll_runs") == 12
    assert 22 <= count("SELECT COUNT(*) FROM documents") <= 28
    assert 220 <= count("SELECT COUNT(*) FROM audit_log") <= 320
    assert count("SELECT COUNT(DISTINCT status) FROM purchase_orders") == 8
    assert count("SELECT COUNT(*) FROM workflows") == 7
    assert count("SELECT COUNT(*) FROM workflow_runs WHERE status = 'failed'") >= 2


def test_the_ledger_balances_and_matches_the_source_records(ro_core: Core) -> None:
    db = ro_core.db
    assert abs(db.scalar("SELECT SUM(debit) - SUM(credit) FROM ledger_entries")) < 0.01
    unbalanced = db.all("SELECT journal_id FROM ledger_entries GROUP BY journal_id "
                        "HAVING ABS(SUM(debit) - SUM(credit)) > 0.01")
    assert unbalanced == []
    start, end = Q_START.isoformat(), TODAY.isoformat()
    pnl = ro_core.finance.pnl(CID, Q_START, TODAY)
    revenue = db.scalar("SELECT SUM(net) FROM invoices WHERE type = 'AR' AND status NOT IN ('draft', 'void') "
                        "AND issue_date BETWEEN ? AND ?", (start, end))
    bills = db.scalar("SELECT SUM(net) FROM invoices WHERE type = 'AP' AND status NOT IN ('draft', 'void') "
                      "AND issue_date BETWEEN ? AND ?", (start, end))
    expenses = db.scalar("SELECT SUM(amount) FROM expenses WHERE status IN ('approved', 'reimbursed') "
                         "AND date BETWEEN ? AND ?", (start, end))
    payroll = db.scalar("SELECT COALESCE(SUM(employer_cost_total), 0) FROM payroll_runs WHERE pay_date BETWEEN ? "
                        "AND ?", (start, end))
    assert pnl["revenue"] == pytest.approx(revenue, abs=0.05)
    assert pnl["expenses"] == pytest.approx(bills + expenses + payroll, abs=0.5)
    assert pnl["net_profit"] == pytest.approx(pnl["revenue"] - pnl["expenses"], abs=0.02)


def test_dashboard_kpis_equal_sums_over_the_records(ro_core: Core) -> None:
    db = ro_core.db
    executive = ro_core.auth.principal(USERS["executive"], CID)
    board = ro_core.dashboard.get(executive, "this_quarter")
    kpis = {k["key"]: k for k in board["kpis"]}
    assert all(k["allowed"] for k in kpis.values())
    pnl = ro_core.finance.pnl(CID, Q_START, TODAY)
    assert kpis["total_revenue"]["value"] == pytest.approx(pnl["revenue"])
    assert kpis["total_expenses"]["value"] == pytest.approx(pnl["expenses"])
    assert kpis["net_profit"]["value"] == pytest.approx(pnl["net_profit"])
    assert kpis["active_employees"]["value"] == 120
    assert kpis["pending_purchase_orders"]["value"] == db.scalar(
        "SELECT COUNT(*) FROM purchase_orders WHERE status IN ('pending_approval', 'approved', 'issued', "
        "'partially_received')")
    assert kpis["outstanding_invoices"]["value"] == pytest.approx(db.scalar(
        "SELECT SUM(total - paid_amount) FROM invoices WHERE type = 'AR' AND status IN ('sent', 'partially_paid')"),
        abs=0.05)
    assert kpis["active_projects"]["value"] == db.scalar("SELECT COUNT(*) FROM projects WHERE status = 'in_progress'")
    assert kpis["pending_approvals"]["value"] == db.scalar(
        "SELECT COUNT(*) FROM approval_requests WHERE status = 'pending'")
    series = board["revenue_vs_expenses"]["data"]
    assert len(series) == 12 and series[-1]["partial"]
    month = series[-2]["month"]
    assert series[-2]["revenue"] == pytest.approx(db.scalar(
        "SELECT SUM(net) FROM invoices WHERE type = 'AR' AND status NOT IN ('draft', 'void') "
        "AND substr(issue_date, 1, 7) = ?", (month,)), abs=0.05)
    workforce = board["workforce_distribution"]["data"]
    assert sum(d["headcount"] for d in workforce["by_department"]) == 120


def test_the_briefs_example_insights_are_literally_true(ro_core: Core) -> None:
    db = ro_core.db
    today = TODAY.isoformat()
    # "Procurement expenditure increased by 12%."
    spend = ro_core.procurement.spend_between
    year, quarter = shift_quarter(TODAY.year, quarter_of(TODAY), -1)
    previous_start = quarter_start(year, quarter)
    now = spend(CID, Q_START, TODAY)
    before = spend(CID, previous_start, previous_start + (TODAY - Q_START))
    assert before > 0 and (now / before - 1) * 100 == pytest.approx(12.0, abs=0.2)
    # "Three purchase requests require approval."
    assert db.scalar("SELECT COUNT(*) FROM purchase_requisitions WHERE status = 'pending_approval'") == 3
    # "Finance has five overdue invoices."
    assert db.scalar("SELECT COUNT(*) FROM invoices WHERE type = 'AP' AND status IN ('sent', 'partially_paid') "
                     "AND due_date < ?", (today,)) == 5
    # "The HR department has eight pending leave requests."
    assert db.scalar("SELECT COUNT(*) FROM leave_requests WHERE status = 'pending'") == 8
    executive = ro_core.auth.principal(USERS["executive"], CID)
    texts = " ".join(i["text"] for i in ro_core.dashboard.insights(executive))
    assert "Procurement expenditure increased by 12%" in texts
    assert "3 purchase requests require approval" in texts
    assert "Finance has 5 overdue supplier invoices" in texts
    assert "The HR department has 8 pending leave requests" in texts


def test_canon_situations(ro_core: Core) -> None:
    db = ro_core.db
    today = TODAY.isoformat()
    sixty = (TODAY - timedelta(days=60)).isoformat()
    # Alpine Retail Group: EUR 184,000 more than 60 days overdue, about 18% of revenue.
    assert db.scalar("SELECT SUM(total - paid_amount) FROM invoices WHERE customer_id = 'cus_alpine' AND status IN "
                     "('sent', 'partially_paid') AND due_date < ?", (sixty,)) == pytest.approx(184000.0)
    window = (TODAY - timedelta(days=364)).isoformat()
    alpine = db.scalar("SELECT SUM(net) FROM invoices WHERE customer_id = 'cus_alpine' AND issue_date >= ?", (window,))
    total = db.scalar("SELECT SUM(net) FROM invoices WHERE type = 'AR' AND issue_date >= ?", (window,))
    assert 0.15 <= alpine / total <= 0.22
    # Net margin over the last 12 months is about 8%; revenue run-rate about EUR 21M.
    pnl = ro_core.finance.pnl(CID, TODAY - timedelta(days=364), TODAY)
    assert 19_000_000 <= pnl["revenue"] <= 23_500_000
    assert pnl["net_profit"] / pnl["revenue"] == pytest.approx(0.08, abs=0.005)
    # Recruitment spend about 12% over the quarterly budget because of Castellan agency fees.
    finance = ro_core.auth.principal(USERS["finance"], CID)
    recruitment = ro_core.analytics.recruitment_vs_budget(finance)
    assert recruitment["over_pct"] == pytest.approx(12.0, abs=0.2)
    assert recruitment["by_source"][0]["source"].startswith("Castellan Talent Partners")
    # Meridian Logistics: late deliveries, unpaid invoices, agreement ending in about 40 days.
    assert db.scalar("SELECT COUNT(*) FROM deliveries WHERE supplier_id = 'sup_meridian' AND actual_date IS NULL "
                     "AND expected_date < ?", (today,)) >= 4
    assert db.scalar("SELECT COUNT(*) FROM invoices WHERE supplier_id = 'sup_meridian' AND status = 'sent' "
                     "AND due_date < ?", (today,)) == 3
    end = date.fromisoformat(db.scalar("SELECT contract_end_date FROM suppliers WHERE id = 'sup_meridian'"))
    assert (end - TODAY).days == 40
    # Helvetia: Net 45 (the signed agreement); Baltic was rejected for quality.
    assert db.scalar("SELECT payment_terms FROM suppliers WHERE id = 'sup_helvetia'") == "Net 45"
    assert db.scalar("SELECT defect_rate FROM suppliers WHERE id = 'sup_baltic'") == pytest.approx(3.1)
    # Projects.
    projects = {p["name"]: p for p in ro_core.projects.list_projects(finance)["items"]}
    assert projects["Alpine Retail Rollout"]["health"] == "delayed"
    assert 14 <= projects["Alpine Retail Rollout"]["days_late"] <= 28
    assert projects["Warehouse Automation Pilot"]["stale"]
    assert projects["SAP Procurement Implementation"]["status"] == "completed"
    assert projects["Data Platform v2"]["over_budget"]
    assert projects["Cloud Migration"]["budget"] == pytest.approx(480000)
    assert projects["Project Alpha"]["health"] == "on_track"
    # People on leave today and joiners this quarter.
    assert db.scalar("SELECT COUNT(DISTINCT employee_id) FROM leave_requests WHERE status = 'approved' "
                     "AND start_date <= ? AND end_date >= ?", (today, today)) >= 5
    assert db.scalar("SELECT COUNT(*) FROM employees WHERE hire_date >= ?", (Q_START.isoformat(),)) >= 3


def test_three_recent_monitor_and_laptop_quotations(ro_core: Core) -> None:
    db = ro_core.db
    latest = db.all("SELECT q.supplier_id, l.item_id FROM quotations q JOIN quotation_lines l ON l.quotation_id = q.id "
                    "ORDER BY q.date DESC LIMIT 3")
    assert {r["supplier_id"] for r in latest} == {"sup_vertex", "sup_lumen", "sup_aurum"}
    assert {r["item_id"] for r in latest} == {"itm_monitor"}
    laptops = db.all("SELECT q.supplier_id FROM quotations q JOIN quotation_lines l ON l.quotation_id = q.id "
                     "WHERE l.item_id = 'itm_laptop' AND q.valid_until >= ? AND q.status = 'received'",
                     (TODAY.isoformat(),))
    assert len(laptops) == 3 and "sup_vertex" in {r["supplier_id"] for r in laptops}


def test_seeded_states_respect_the_approval_rules(ro_core: Core) -> None:
    db = ro_core.db
    # Every purchase order that is approved or waiting has its approval request in the matching state.
    for row in db.all("SELECT id, status FROM purchase_orders WHERE status IN ('approved', 'pending_approval')"):
        request = ro_core.approvals.for_subject(CID, "purchase_order", row["id"])
        assert request is not None
        assert request["status"] == ("approved" if row["status"] == "approved" else "pending")
    for table, subject in (("purchase_requisitions", "purchase_requisition"), ("leave_requests", "leave_request")):
        pending = "pending_approval" if table == "purchase_requisitions" else "pending"
        for row in db.all(f"SELECT id FROM {table} WHERE status = ?", (pending,)):
            request = ro_core.approvals.for_subject(CID, subject, row["id"])
            assert request is not None and request["status"] == "pending"
            assert request["waiting_for"], "a pending request must have somebody who can decide it"
    for row in db.all("SELECT id FROM expenses WHERE status = 'submitted'"):
        assert ro_core.approvals.for_subject(CID, "expense", row["id"])["status"] == "pending"
    statuses = {r["status"] for r in db.all("SELECT DISTINCT status FROM approval_requests")}
    assert {"pending", "approved", "rejected"} <= statuses
    # Nobody is the approver of their own request.
    for request in db.all("SELECT a.requester_id, m.employee_id FROM approval_requests a JOIN approval_steps s "
                          "ON s.request_id = a.id JOIN memberships m ON m.user_id = s.decided_by "
                          "WHERE s.decided_by IS NOT NULL"):
        assert request["requester_id"] != request["employee_id"]


def test_document_files_exist_and_agree_with_the_canon(ro_core: Core) -> None:
    rows = ro_core.db.all("SELECT id, ext, title, text FROM documents")
    for row in rows:
        path = ro_core.settings.files_dir / f"{row['id']}{row['ext']}"
        assert path.is_file() and path.read_text(encoding="utf-8") == row["text"]
    texts = {row["title"]: row["text"] for row in rows}
    assert "Net 45" in texts["Master Supply Agreement: Helvetia Components AG"]
    assert "three days per week" in texts["Remote Working Policy v2"]
    assert "EUR 184,000" in texts["Monthly finance review: minutes"]


def test_the_seeded_audit_chain_verifies(ro_core: Core) -> None:
    admin = ro_core.auth.principal(USERS["admin"], CID)
    result = ro_core.audit.verify(admin)
    assert result["ok"] and result["entries_checked"] >= 220


def _fingerprint(core: Core) -> str:
    digest = hashlib.sha256()
    for table, order in (("employees", "id"), ("invoices", "id"), ("purchase_orders", "id"), ("expenses", "id"),
                         ("approval_requests", "id"), ("tasks", "id"), ("ledger_entries", "id")):
        for row in core.db.all(f"SELECT * FROM {table} ORDER BY {order}"):
            digest.update(repr(sorted(row.items())).encode())
    return digest.hexdigest()


def test_seeding_is_deterministic(ro_core: Core, tmp_path: Path) -> None:
    other = Core(Settings(home=tmp_path / "again", today=TODAY))
    try:
        assert _fingerprint(other) == _fingerprint(ro_core)
    finally:
        other.close()


@pytest.mark.parametrize("day", [date(2026, 1, 1), date(2026, 3, 31), date(2026, 7, 4), date(2028, 2, 29)])
def test_the_seed_holds_for_other_reference_dates(day: date, tmp_path: Path) -> None:
    core = Core(Settings(home=tmp_path / "home", today=day))
    try:
        db = core.db
        today = day.isoformat()
        assert core.reference_date() == day
        assert db.scalar("SELECT COUNT(*) FROM employees WHERE status = 'active'") == 120
        assert abs(db.scalar("SELECT SUM(debit) - SUM(credit) FROM ledger_entries")) < 0.01
        assert db.scalar("SELECT COUNT(*) FROM invoices WHERE type = 'AP' AND status IN ('sent', 'partially_paid') "
                         "AND due_date < ?", (today,)) == 5
        assert db.scalar("SELECT COUNT(*) FROM leave_requests WHERE status = 'pending'") == 8
        assert db.scalar("SELECT COUNT(*) FROM purchase_requisitions WHERE status = 'pending_approval'") == 3
        assert db.scalar("SELECT MAX(issue_date) FROM invoices") <= today
        assert db.scalar("SELECT MAX(date) FROM ledger_entries") <= today
        start = quarter_start(day.year, quarter_of(day))
        year, quarter = shift_quarter(day.year, quarter_of(day), -1)
        previous = quarter_start(year, quarter)
        now = core.procurement.spend_between(CID, start, day)
        before = core.procurement.spend_between(CID, previous, previous + (day - start))
        assert (now / before - 1) * 100 == pytest.approx(12.0, abs=0.3)
        finance = core.auth.principal(USERS["finance"], CID)
        assert core.analytics.recruitment_vs_budget(finance)["over_pct"] == pytest.approx(12.0, abs=0.3)
        assert core.dashboard.get(finance)["kpis"][0]["value"] > 0
    finally:
        core.close()
