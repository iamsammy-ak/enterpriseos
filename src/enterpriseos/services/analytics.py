"""Cross-department analytics: questions whose answer needs more than one module.

Each function joins records from several modules and requires every permission the underlying data needs; a
caller who may see only part of the data gets the part they may see, with a note saying what was left out.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..permissions import Principal
from ..util import pct_change, quarter_end, quarter_of, quarter_start, r2, shift_quarter
from .base import Service


class AnalyticsService(Service):
    module = "analytics"

    # ------------------------------------------------------------------ recruitment spend against the budget
    def recruitment_vs_budget(self, p: Principal, *, fiscal_year: int | None = None,
                              quarter: int | None = None) -> dict[str, Any]:
        """Recruitment spend (agency invoices and expenses) against the quarterly budget, and its effect on the
        HR and company budgets. Finance sees everything; the HR manager sees the HR budget lines."""
        hr_dept = self.db.one("SELECT id, name FROM departments WHERE company_id = ? AND lower(name) IN "
                              "('hr', 'human resources')", (p.company_id,))
        hr_manager = p.can("finance.dept.read") and hr_dept and p.department_id == hr_dept["id"]
        if not (p.can("finance.read") or hr_manager):
            raise self.deny(p, "finance.read", "Recruitment spend against budget needs access to finance records "
                                               "or to the HR budget.", action="analytics.recruitment_vs_budget")
        today = self.today()
        year = int(fiscal_year or today.year)
        q = int(quarter or quarter_of(today))
        start, end = quarter_start(year, q), min(quarter_end(year, q), today)
        args = (p.company_id, start.isoformat(), end.isoformat())
        invoices = self.db.all(
            "SELECT i.id, i.number, i.counterparty, i.issue_date, i.net, i.status, i.due_date FROM invoices i "
            "WHERE i.company_id = ? AND i.type = 'AP' AND i.category = 'recruitment' AND i.status NOT IN "
            "('draft', 'void') AND i.issue_date BETWEEN ? AND ? ORDER BY i.issue_date", args)
        expenses = self.db.all(
            "SELECT x.id, x.number, x.description, x.date, x.amount, e.name AS employee FROM expenses x "
            "JOIN employees e ON e.id = x.employee_id WHERE x.company_id = ? AND x.category = 'recruitment' "
            "AND x.status IN ('approved', 'reimbursed') AND x.date BETWEEN ? AND ? ORDER BY x.date", args)
        budget = r2(self.db.scalar(
            "SELECT COALESCE(SUM(amount), 0) FROM budgets WHERE company_id = ? AND category = 'recruitment' "
            "AND fiscal_year = ? AND quarter = ?", (p.company_id, year, q), 0))
        agency = r2(sum(i["net"] for i in invoices))
        other = r2(sum(x["amount"] for x in expenses))
        actual = r2(agency + other)
        by_source: dict[str, float] = {}
        for invoice in invoices:
            by_source[invoice["counterparty"]] = r2(by_source.get(invoice["counterparty"], 0.0) + invoice["net"])
        if other:
            by_source["Employee expenses (job boards, candidate travel)"] = other
        hires = int(self.db.scalar("SELECT COUNT(*) FROM employees WHERE company_id = ? AND hire_date BETWEEN ? "
                                   "AND ?", args, 0))
        openings = int(self.db.scalar("SELECT COALESCE(SUM(openings), 0) FROM job_openings WHERE company_id = ? "
                                      "AND status = 'open'", (p.company_id,), 0))
        overview = self.core.finance.budget_vs_actual(p, fiscal_year=year, quarter=q)
        hr_row = next((d for d in overview["departments"] if hr_dept and d["department_id"] == hr_dept["id"]), None)
        previous_year, previous_q = shift_quarter(year, q, -1)
        ps, pe = quarter_start(previous_year, previous_q), quarter_end(previous_year, previous_q)
        previous = r2(self.db.scalar(
            "SELECT COALESCE((SELECT SUM(net) FROM invoices WHERE company_id = ? AND type = 'AP' AND category = "
            "'recruitment' AND status NOT IN ('draft', 'void') AND issue_date BETWEEN ? AND ?), 0) + "
            "COALESCE((SELECT SUM(amount) FROM expenses WHERE company_id = ? AND category = 'recruitment' "
            "AND status IN ('approved', 'reimbursed') AND date BETWEEN ? AND ?), 0)",
            (p.company_id, ps.isoformat(), pe.isoformat(), p.company_id, ps.isoformat(), pe.isoformat()), 0))
        return {
            "label": f"Q{q} {year}", "fiscal_year": year, "quarter": q, "start": start.isoformat(),
            "through": end.isoformat(), "budget": budget, "actual": actual, "variance": r2(actual - budget),
            "over_pct": round((actual - budget) / budget * 100, 1) if budget else None,
            "over_budget": budget > 0 and actual > budget, "agency_fees": agency, "other_recruitment": other,
            "by_source": [{"source": k, "amount": v, "share_pct": round(v / actual * 100, 1) if actual else 0.0}
                          for k, v in sorted(by_source.items(), key=lambda kv: -kv[1])],
            "invoices": invoices, "expenses": expenses, "hires_in_quarter": hires, "open_positions": openings,
            "cost_per_hire": r2(actual / hires) if hires else None, "previous_quarter_actual": previous,
            "hr_department": hr_row,
            "company": overview["totals"] if p.can("finance.read") else None,
            "note": "Recruitment spend = posted agency invoices (net) plus approved recruitment expenses."}

    # ------------------------------------------------------------------ headcount growth against revenue growth
    def headcount_vs_revenue(self, p: Principal, quarters: int = 5) -> dict[str, Any]:
        """Quarterly headcount and revenue with their growth rates. Needs finance access for the revenue."""
        self.require(p, "finance.read", action="analytics.headcount_vs_revenue",
                     what="compare headcount with revenue (revenue is a finance record)")
        today = self.today()
        series = []
        for back in range(max(2, min(quarters, 6)), -1, -1):
            year, q = shift_quarter(today.year, quarter_of(today), -back)
            start, end = quarter_start(year, q), quarter_end(year, q)
            complete = end <= today
            through = end if complete else today
            revenue = self.core.finance.pnl(p.company_id, start, through)["revenue"]
            series.append({"label": f"Q{q} {year}", "year": year, "quarter": q, "complete": complete,
                           "through": through.isoformat(),
                           "headcount": self.core.hr.headcount_on(p.company_id, through), "revenue": revenue})
        for i, row in enumerate(series):
            before = series[i - 1] if i else None
            comparable = before is not None and row["complete"]
            row["headcount_growth_pct"] = pct_change(row["headcount"], before["headcount"]) if before else None
            row["revenue_growth_pct"] = pct_change(row["revenue"], before["revenue"]) if comparable else None
            row["revenue_per_employee"] = r2(row["revenue"] / row["headcount"]) if row["headcount"] else None
        complete = [r for r in series if r["complete"]]
        first, last = complete[0], complete[-1]
        return {"quarters": series, "from": first["label"], "to": last["label"],
                "headcount_growth_pct": pct_change(last["headcount"], first["headcount"]),
                "revenue_growth_pct": pct_change(last["revenue"], first["revenue"]),
                "headcount_from": first["headcount"], "headcount_to": last["headcount"],
                "revenue_from": first["revenue"], "revenue_to": last["revenue"],
                "note": "Growth is measured between complete quarters. The current quarter is shown to date and "
                        "is not used for revenue growth."}

    # ------------------------------------------------------------------ suppliers: late deliveries and open invoices
    def supplier_risk(self, p: Principal) -> dict[str, Any]:
        """Suppliers that have overdue deliveries and outstanding invoices at the same time."""
        if not self.core.procurement.reads_all(p):
            raise self.deny(p, "procurement.read", "This needs access to procurement records.",
                            action="analytics.supplier_risk")
        if p.can("finance.read"):
            scope, visibility = "1 = 1", "all supplier invoices"
        elif p.can("finance.ap_po.read"):
            scope, visibility = "i.po_id IS NOT NULL", "only invoices linked to purchase orders (your role)"
        else:
            raise self.deny(p, "finance.read", "This needs access to supplier invoices.",
                            action="analytics.supplier_risk")
        today = self.today()
        late = {r["supplier_id"]: r for r in self.db.all(
            "SELECT supplier_id, COUNT(*) AS overdue_deliveries, MIN(expected_date) AS oldest FROM deliveries "
            "WHERE company_id = ? AND actual_date IS NULL AND expected_date < ? GROUP BY supplier_id",
            (p.company_id, today.isoformat()))}
        open_invoices = {r["supplier_id"]: r for r in self.db.all(
            "SELECT i.supplier_id, COUNT(*) AS open_invoices, COALESCE(SUM(i.total - i.paid_amount), 0) "
            "AS outstanding, COALESCE(SUM(CASE WHEN i.due_date < ? THEN i.total - i.paid_amount ELSE 0 END), 0) "
            "AS overdue_amount, COALESCE(SUM(i.due_date < ?), 0) AS overdue_invoices FROM invoices i "
            f"WHERE i.company_id = ? AND i.type = 'AP' AND i.status IN ('sent', 'partially_paid') AND {scope} "
            "AND i.supplier_id IS NOT NULL GROUP BY i.supplier_id",
            (today.isoformat(), today.isoformat(), p.company_id))}
        suppliers = {r["id"]: r for r in self.db.all(
            "SELECT id, name, category, reliability, contract_end_date FROM suppliers WHERE company_id = ?",
            (p.company_id,))}
        rows = []
        for sid in sorted(set(late) & set(open_invoices)):
            supplier, deliveries, invoices = suppliers[sid], late[sid], open_invoices[sid]
            contract = supplier["contract_end_date"]
            rows.append({
                "supplier_id": sid, "supplier": supplier["name"], "category": supplier["category"],
                "overdue_deliveries": deliveries["overdue_deliveries"],
                "oldest_days_late": (today - date.fromisoformat(deliveries["oldest"])).days,
                "open_invoices": invoices["open_invoices"], "outstanding": r2(invoices["outstanding"]),
                "overdue_invoices": invoices["overdue_invoices"], "overdue_amount": r2(invoices["overdue_amount"]),
                "contract_end_date": contract,
                "contract_days_left": (date.fromisoformat(contract) - today).days if contract else None})
        rows.sort(key=lambda r: (-r["overdue_deliveries"], -r["outstanding"]))
        return {"as_of": today.isoformat(), "suppliers": rows,
                "only_overdue_deliveries": len(set(late) - set(open_invoices)),
                "only_outstanding_invoices": len(set(open_invoices) - set(late)),
                "invoice_visibility": visibility,
                "total_outstanding": r2(sum(r["outstanding"] for r in rows)),
                "total_overdue_deliveries": sum(r["overdue_deliveries"] for r in rows)}

    # ------------------------------------------------------------------ department scorecards
    def department_scorecards(self, p: Principal) -> dict[str, Any]:
        """One row per department across HR, finance, projects and approvals, as far as ``p`` may see each."""
        performance = self.core.projects.department_performance(p)
        today = self.today()
        absent: dict[str, int] = {}
        if p.can("hr.records.read"):
            for row in self.db.all(
                    "SELECT e.department_id, COUNT(DISTINCT l.employee_id) AS n FROM leave_requests l JOIN employees "
                    "e ON e.id = l.employee_id WHERE l.company_id = ? AND l.status = 'approved' "
                    "AND l.start_date <= ? AND l.end_date >= ? GROUP BY e.department_id",
                    (p.company_id, today.isoformat(), today.isoformat())):
                absent[row["department_id"]] = row["n"]
        joined = {r["department_id"]: r["n"] for r in self.db.all(
            "SELECT department_id, COUNT(*) AS n FROM employees WHERE company_id = ? AND hire_date >= ? "
            "GROUP BY department_id",
            (p.company_id, quarter_start(today.year, quarter_of(today)).isoformat()))}
        for dept in performance["departments"]:
            dept["on_leave_today"] = absent.get(dept["department_id"], 0) if p.can("hr.records.read") else None
            dept["joined_this_quarter"] = joined.get(dept["department_id"], 0)
        performance["restricted"] = [name for name, allowed in (
            ("budget", p.can_any("finance.read", "finance.dept.read")),
            ("leave", p.can("hr.records.read"))) if not allowed]
        return performance

    # ------------------------------------------------------------------ what needs my attention
    def attention(self, p: Principal) -> dict[str, Any]:
        """A personal to-do list computed from records the caller may see."""
        today = self.today()
        week = (today + timedelta(days=7)).isoformat()
        items: list[dict[str, Any]] = []

        def add(kind: str, count: int, title: str, link: str, severity: str = "info") -> None:
            if count:
                items.append({"kind": kind, "count": count, "title": title, "link": link, "severity": severity})

        counts = self.core.approvals.counts(p)
        add("approvals_to_decide", counts["to_decide"], f"{counts['to_decide']} requests are waiting for your "
                                                        "decision", "/approvals?scope=to_decide", "action")
        add("my_pending_requests", counts["mine_pending"], f"{counts['mine_pending']} of your requests are awaiting "
                                                           "approval", "/approvals?scope=mine")
        mine = p.employee_id or ""
        overdue = int(self.db.scalar("SELECT COUNT(*) FROM tasks WHERE company_id = ? AND assignee_id = ? "
                                     "AND status <> 'done' AND due_date < ?", (p.company_id, mine, today.isoformat()),
                                     0))
        soon = int(self.db.scalar("SELECT COUNT(*) FROM tasks WHERE company_id = ? AND assignee_id = ? "
                                  "AND status <> 'done' AND due_date BETWEEN ? AND ?",
                                  (p.company_id, mine, today.isoformat(), week), 0))
        add("my_overdue_tasks", overdue, f"{overdue} of your tasks are overdue", "/projects?mine=1&overdue=1",
            "warning")
        add("my_tasks_due", soon, f"{soon} of your tasks are due within seven days", "/projects?mine=1")
        if p.can("finance.read"):
            n = int(self.db.scalar("SELECT COUNT(*) FROM invoices WHERE company_id = ? AND type = 'AP' AND status IN "
                                   "('sent', 'partially_paid') AND due_date < ?", (p.company_id, today.isoformat()),
                                   0))
            add("overdue_payables", n, f"{n} supplier invoices are overdue", "/finance/payables?status=overdue",
                "warning")
            n = int(self.db.scalar("SELECT COUNT(*) FROM invoices WHERE company_id = ? AND type = 'AR' AND status IN "
                                   "('sent', 'partially_paid') AND due_date < ?", (p.company_id, today.isoformat()),
                                   0))
            add("overdue_receivables", n, f"{n} customer invoices are overdue", "/finance/receivables?status=overdue",
                "warning")
        if self.core.procurement.reads_all(p):
            n = int(self.db.scalar("SELECT COUNT(*) FROM deliveries WHERE company_id = ? AND actual_date IS NULL "
                                   "AND expected_date < ?", (p.company_id, today.isoformat()), 0))
            add("overdue_deliveries", n, f"{n} deliveries are overdue", "/procurement/deliveries?state=overdue",
                "warning")
        if p.can("hr.records.read"):
            n = int(self.db.scalar("SELECT COUNT(*) FROM leave_requests WHERE company_id = ? AND status = 'pending'",
                                   (p.company_id,), 0))
            add("pending_leave", n, f"{n} leave requests are pending", "/hr/leave?status=pending")
        if p.can("workflows.manage"):
            since = (today - timedelta(days=7)).isoformat()
            n = int(self.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE company_id = ? AND status = 'failed' "
                                   "AND started_at >= ?", (p.company_id, since), 0))
            add("failed_workflows", n, f"{n} workflow runs failed in the last seven days", "/workflows?status=failed",
                "warning")
        unread = int(self.db.scalar("SELECT COUNT(*) FROM notifications WHERE company_id = ? AND user_id = ? "
                                    "AND read_at IS NULL", (p.company_id, p.user_id), 0))
        add("unread_notifications", unread, f"{unread} unread notifications", "/notifications")
        rank = {"action": 0, "warning": 1, "info": 2}
        items.sort(key=lambda i: rank.get(i["severity"], 3))
        return {"as_of": today.isoformat(), "items": items, "total": sum(i["count"] for i in items)}
