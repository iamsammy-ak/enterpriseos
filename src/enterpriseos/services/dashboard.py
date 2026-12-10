"""Executive dashboard: every widget computed from live records and returned with ``allowed: true|false``.

The UI shows a compact "Restricted for your role" tile for widgets the caller may not see, so an Employee gets a
personal workspace (own requests, tasks, leave, headcount, active projects) from the same endpoint.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..permissions import Principal
from ..util import fmt_eur, pct_change, quarter_of, r2
from .base import Service

RESTRICTED = "Restricted for your role"


def widget(allowed: bool, data: Any = None) -> dict[str, Any]:
    return {"allowed": allowed, "data": data if allowed else None, "reason": None if allowed else RESTRICTED}


class DashboardService(Service):
    module = "dashboard"

    def get(self, p: Principal, period: str | None = None) -> dict[str, Any]:
        window = self.period(period)
        finance = p.can("finance.read")
        company = p.can("dashboard.company") or finance
        procurement = self.core.procurement.reads_all(p)
        today = self.today()
        kpis = self._kpis(p, window, finance, procurement)
        return {
            "period": window.as_dict(), "as_of": today.isoformat(),
            "label": "Computed from live records", "personal_view": not company,
            "kpis": kpis,
            "revenue_vs_expenses": widget(finance, self.core.finance.monthly_series(p.company_id, 12)
                                          if finance else None),
            "department_performance": widget(p.can("operations.read"),
                                             self.core.projects.department_performance(p)["departments"]
                                             if p.can("operations.read") else None),
            "procurement_spending": widget(procurement, self._procurement(p, period) if procurement else None),
            "workforce_distribution": widget(p.can("directory.read"), self._workforce(p)),
            "outstanding_invoices": widget(finance, self._outstanding(p) if finance else None),
            "alerts": widget(True, self._alerts(p, finance, procurement)),
            "recent_activity": widget(True, self._activity(p)),
            "insights": widget(True, self.insights(p, period)),
            "my_work": widget(True, self._my_work(p)),
        }

    # ------------------------------------------------------------------ KPIs
    def _kpis(self, p: Principal, window: Any, finance: bool, procurement: bool) -> list[dict[str, Any]]:
        company_id = p.company_id
        out: list[dict[str, Any]] = []

        def add(key: str, label: str, allowed: bool, value: Any = None, fmt: str = "number", *,
                previous: Any = None, detail: str | None = None, link: str | None = None) -> None:
            item = {"key": key, "label": label, "allowed": allowed, "format": fmt, "value": value if allowed else None,
                    "previous": previous if allowed else None,
                    "change_pct": pct_change(value, previous) if allowed and previous is not None
                    and isinstance(value, (int, float)) else None,
                    "detail": detail if allowed else RESTRICTED, "link": link if allowed else None}
            out.append(item)

        if finance:
            now = self.core.finance.pnl(company_id, window.start, window.end)
            before = self.core.finance.pnl(company_id, window.prev_start, window.prev_end)
            compare = f"vs {window.prev_label}"
            add("total_revenue", "Total Revenue", True, now["revenue"], "currency", previous=before["revenue"],
                detail=compare, link="/finance")
            add("total_expenses", "Total Expenses", True, now["expenses"], "currency", previous=before["expenses"],
                detail=compare, link="/finance")
            add("net_profit", "Net Profit", True, now["net_profit"], "currency", previous=before["net_profit"],
                detail=f"Margin {now['margin_pct']}%" if now["margin_pct"] is not None else compare, link="/finance")
        else:
            for key, label in (("total_revenue", "Total Revenue"), ("total_expenses", "Total Expenses"),
                               ("net_profit", "Net Profit")):
                add(key, label, False, fmt="currency")
        headcount = self.core.hr.headcount_on(company_id, self.today())
        joined = int(self.db.scalar("SELECT COUNT(*) FROM employees WHERE company_id = ? AND hire_date BETWEEN ? "
                                    "AND ?", (company_id, window.start.isoformat(), window.end.isoformat()), 0))
        add("active_employees", "Active Employees", p.can("directory.read"), headcount,
            detail=f"{joined} joined in {window.label}", link="/hr")
        if procurement:
            rows = {r["status"]: r["n"] for r in self.db.all(
                "SELECT status, COUNT(*) AS n FROM purchase_orders WHERE company_id = ? AND status IN "
                "('pending_approval', 'approved', 'issued', 'partially_received') GROUP BY status", (company_id,))}
            add("pending_purchase_orders", "Pending Purchase Orders", True, sum(rows.values()),
                detail=f"{rows.get('pending_approval', 0)} awaiting approval, "
                       f"{rows.get('approved', 0)} approved, "
                       f"{rows.get('issued', 0) + rows.get('partially_received', 0)} awaiting delivery",
                link="/procurement/purchase-orders?status=pending")
        else:
            add("pending_purchase_orders", "Pending Purchase Orders", False)
        if finance:
            ar = self.core.finance.ageing(p, "AR")
            add("outstanding_invoices", "Outstanding Invoices", True, ar["total_outstanding"], "currency",
                detail=f"{ar['invoice_count']} receivables open, {ar['overdue_count']} overdue",
                link="/finance/receivables")
        else:
            add("outstanding_invoices", "Outstanding Invoices", False, fmt="currency")
        active = int(self.db.scalar("SELECT COUNT(*) FROM projects WHERE company_id = ? AND status = 'in_progress'",
                                    (company_id,), 0))
        add("active_projects", "Active Projects", p.can("projects.read"), active, link="/projects")
        counts = self.core.approvals.counts(p)
        if p.can("approvals.read_all"):
            add("pending_approvals", "Pending Approvals", True, counts["pending"],
                detail=f"{counts['to_decide']} waiting for you" if p.can("approvals.decide") else "Company-wide",
                link="/approvals?status=pending")
        elif p.can("approvals.decide"):
            add("pending_approvals", "Pending Approvals", True, counts["to_decide"], detail="Waiting for your decision",
                link="/approvals?scope=to_decide")
        else:
            add("pending_approvals", "Pending Approvals", True, counts["mine_pending"], detail="Your own requests",
                link="/approvals?scope=mine")
        return out

    # ------------------------------------------------------------------ widgets
    def _procurement(self, p: Principal, period: str | None) -> dict[str, Any]:
        spend = self.core.procurement.spend_analysis(p, period)
        return {k: spend[k] for k in ("spend", "previous_spend", "change_pct", "orders", "by_category",
                                      "by_supplier", "monthly", "note")}

    def _workforce(self, p: Principal) -> dict[str, Any]:
        data = self.core.hr.headcount(p)
        return {"total": data["total"], "by_department": data["by_department"], "by_location": data["by_location"]}

    def _outstanding(self, p: Principal) -> dict[str, Any]:
        ar, ap = self.core.finance.ageing(p, "AR"), self.core.finance.ageing(p, "AP")
        return {"receivables": {"buckets": ar["buckets"], "total_outstanding": ar["total_outstanding"],
                                "total_overdue": ar["total_overdue"], "overdue_count": ar["overdue_count"],
                                "top": ar["by_counterparty"][:5]},
                "payables": {"buckets": ap["buckets"], "total_outstanding": ap["total_outstanding"],
                             "total_overdue": ap["total_overdue"], "overdue_count": ap["overdue_count"],
                             "top": ap["by_counterparty"][:5]}}

    def _alerts(self, p: Principal, finance: bool, procurement: bool) -> list[dict[str, Any]]:
        """Operational alerts: only those backed by records the caller may see."""
        today = self.today()
        company_id = p.company_id
        alerts: list[dict[str, Any]] = []

        def add(severity: str, title: str, detail: str, link: str) -> None:
            alerts.append({"severity": severity, "title": title, "detail": detail, "link": link})

        if procurement:
            for row in self.db.all(
                    "SELECT s.id, s.name, COUNT(*) AS n, MIN(v.expected_date) AS oldest FROM deliveries v "
                    "JOIN suppliers s ON s.id = v.supplier_id WHERE v.company_id = ? AND v.actual_date IS NULL "
                    "AND v.expected_date < ? GROUP BY s.id, s.name ORDER BY n DESC", (company_id, today.isoformat())):
                days = (today - date.fromisoformat(row["oldest"])).days
                add("high" if row["n"] >= 3 else "medium", f"{row['n']} overdue deliveries from {row['name']}",
                    f"The oldest is {days} days late.",
                    f"/procurement/deliveries?state=overdue&supplier_id={row['id']}")
            for row in self.db.all(
                    "SELECT id, name, contract_end_date FROM suppliers WHERE company_id = ? AND contract_end_date "
                    "BETWEEN ? AND ?", (company_id, today.isoformat(), (today + timedelta(days=60)).isoformat())):
                left = (date.fromisoformat(row["contract_end_date"]) - today).days
                add("medium", f"The agreement with {row['name']} ends in {left} days",
                    f"Contract end date {row['contract_end_date']}.", f"/procurement/suppliers/{row['id']}")
        if finance:
            ap = self.core.finance.ageing(p, "AP")
            if ap["overdue_count"]:
                add("high", f"{ap['overdue_count']} supplier invoices are overdue",
                    f"{fmt_eur(ap['total_overdue'])} past due.", "/finance/payables?status=overdue")
            ar = self.core.finance.ageing(p, "AR")
            worst = next((c for c in ar["by_counterparty"] if c["overdue_60_plus"] > 0), None)
            if worst:
                add("high", f"{worst['counterparty']} owes {fmt_eur(worst['overdue_60_plus'])} more than 60 days "
                            "overdue", f"Oldest invoice {worst['oldest_days_overdue']} days past due.",
                    "/finance/receivables?status=overdue")
        if p.can("projects.read"):
            for item in self.core.projects.list_projects(p)["items"]:
                if item["health"] == "delayed":
                    add("medium", f"{item['name']} is delayed by {item['days_late']} days",
                        item["last_update_note"] or f"Lead: {item['lead']}.", f"/projects/{item['id']}")
                elif item["stale"]:
                    add("low", f"{item['name']} has had no update for {item['days_since_update']} days",
                        f"Lead: {item['lead']}.", f"/projects/{item['id']}")
        if p.can("workflows.view"):
            since = (today - timedelta(days=7)).isoformat()
            failed = int(self.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE company_id = ? "
                                        "AND status = 'failed' AND started_at >= ?", (company_id, since), 0))
            if failed:
                add("medium", f"{failed} workflow runs failed in the last seven days",
                    "Open the run history to see the failing step.", "/workflows?status=failed")
        rank = {"high": 0, "medium": 1, "low": 2}
        alerts.sort(key=lambda a: rank[a["severity"]])
        return alerts

    def _activity(self, p: Principal) -> list[dict[str, Any]]:
        try:
            rows = self.core.audit.recent(p, 12)
        except Exception:
            return []
        return [{"timestamp": r["timestamp"], "user": r["user_name"], "action": r["action"], "module": r["module"],
                 "record_type": r["record_type"], "record_label": r["record_label"], "result": r["result"],
                 "channel": r["channel"], "detail": r["detail"]} for r in rows]

    def _my_work(self, p: Principal) -> dict[str, Any]:
        today = self.today()
        mine = p.employee_id or ""
        tasks = self.db.all(
            "SELECT t.id, t.number, t.title, t.status, t.due_date, pr.name AS project FROM tasks t LEFT JOIN projects "
            "pr ON pr.id = t.project_id WHERE t.company_id = ? AND t.assignee_id = ? AND t.status <> 'done' "
            "ORDER BY t.due_date LIMIT 8", (p.company_id, mine))
        for task in tasks:
            task["overdue"] = bool(task["due_date"]) and task["due_date"] < today.isoformat()
        requests = self.db.all(
            "SELECT id, number, title, status, amount, submitted_at FROM approval_requests WHERE company_id = ? "
            "AND requester_id = ? ORDER BY submitted_at DESC LIMIT 6", (p.company_id, mine))
        leave = self.db.all(
            "SELECT id, number, leave_type, start_date, end_date, days, status FROM leave_requests "
            "WHERE company_id = ? AND employee_id = ? AND end_date >= ? AND status IN ('pending', 'approved') "
            "ORDER BY start_date LIMIT 4", (p.company_id, mine, today.isoformat()))
        balance = self.core.hr._balance(p.company_id, mine) if mine else None
        expenses = self.db.all(
            "SELECT id, number, description, amount, status, date FROM expenses WHERE company_id = ? "
            "AND employee_id = ? ORDER BY date DESC LIMIT 5", (p.company_id, mine))
        return {"tasks": tasks, "requests": requests, "leave": leave, "leave_balance": balance, "expenses": expenses,
                "attention": self.core.analytics.attention(p)["items"]}

    # ------------------------------------------------------------------ insights
    def insights(self, p: Principal, period: str | None = None) -> list[dict[str, Any]]:
        """Rule-computed statements, each with the numbers it rests on and a drill-down link."""
        window = self.period(period)
        today = self.today()
        company_id = p.company_id
        finance = p.can("finance.read")
        procurement = self.core.procurement.reads_all(p)
        out: list[dict[str, Any]] = []

        def add(key: str, text: str, link: str, tone: str, **numbers: Any) -> None:
            out.append({"key": key, "text": text, "link": link, "tone": tone, "numbers": numbers,
                        "source": "Computed from live records"})

        if procurement:
            now = self.core.procurement.spend_between(company_id, window.start, window.end)
            before = self.core.procurement.spend_between(company_id, window.prev_start, window.prev_end)
            change = pct_change(now, before)
            if change is not None and abs(change) >= 1:
                add("procurement_spend", f"Procurement expenditure {'increased' if change > 0 else 'decreased'} by "
                                         f"{abs(change):g}% versus {window.prev_label} ({fmt_eur(now)} against "
                                         f"{fmt_eur(before)}).", "/procurement?view=spend",
                    "warning" if change > 10 else "info", current=now, previous=before, change_pct=change)
        if procurement or p.can("approvals.read_all"):
            row = self.db.one("SELECT COUNT(*) AS n, COALESCE(SUM(total), 0) AS total FROM purchase_requisitions "
                              "WHERE company_id = ? AND status = 'pending_approval'", (company_id,)) or {}
            if row.get("n"):
                add("requisitions_pending", f"{row['n']} purchase requests require approval "
                                            f"({fmt_eur(row['total'])} in total).",
                    "/approvals?type=purchase_requisition&status=pending", "action", count=row["n"],
                    total=r2(row["total"]))
        if finance:
            ap = self.core.finance.ageing(p, "AP")
            if ap["overdue_count"]:
                add("overdue_payables", f"Finance has {ap['overdue_count']} overdue supplier invoices "
                                        f"({fmt_eur(ap['total_overdue'])}).", "/finance/payables?status=overdue",
                    "warning", count=ap["overdue_count"], amount=ap["total_overdue"])
        if p.can("hr.records.read"):
            n = int(self.db.scalar("SELECT COUNT(*) FROM leave_requests WHERE company_id = ? AND status = 'pending'",
                                   (company_id,), 0))
            if n:
                add("pending_leave", f"The HR department has {n} pending leave requests.",
                    "/hr/leave?status=pending", "action", count=n)
        hr_dept = self.db.scalar("SELECT id FROM departments WHERE company_id = ? AND lower(name) IN ('hr', "
                                 "'human resources')", (company_id,))
        if finance or (p.can("finance.dept.read") and hr_dept and p.department_id == hr_dept):
            rec = self.core.analytics.recruitment_vs_budget(p, fiscal_year=today.year, quarter=quarter_of(today))
            if rec["over_budget"]:
                top = rec["by_source"][0]["source"] if rec["by_source"] else "agency fees"
                add("recruitment_over_budget", f"Recruitment spend is {rec['over_pct']:g}% over the {rec['label']} "
                                               f"budget ({fmt_eur(rec['actual'])} against {fmt_eur(rec['budget'])}); "
                                               f"the largest part is {top}.", "/finance/budgets", "warning",
                    actual=rec["actual"], budget=rec["budget"], over_pct=rec["over_pct"])
        if finance:
            ar = self.core.finance.ageing(p, "AR")
            worst = next((c for c in ar["by_counterparty"] if c["overdue_60_plus"] > 0), None)
            if worst:
                add("receivable_concentration", f"{worst['counterparty']} owes {fmt_eur(worst['overdue_60_plus'])} "
                                                "that is more than 60 days overdue.",
                    "/finance/receivables?status=overdue", "warning", amount=worst["overdue_60_plus"])
            now = self.core.finance.pnl(company_id, window.start, window.end)["revenue"]
            before = self.core.finance.pnl(company_id, window.prev_start, window.prev_end)["revenue"]
            change = pct_change(now, before)
            if change is not None:
                add("revenue_change", f"Revenue is {'up' if change >= 0 else 'down'} {abs(change):g}% versus "
                                      f"{window.prev_label} ({fmt_eur(now)} against {fmt_eur(before)}).", "/finance",
                    "info", current=now, previous=before, change_pct=change)
        if procurement and p.can_any("finance.read", "finance.ap_po.read"):
            risk = self.core.analytics.supplier_risk(p)
            if risk["suppliers"]:
                first = risk["suppliers"][0]
                tail = (f"; its agreement ends in {first['contract_days_left']} days"
                        if first["contract_days_left"] is not None else "")
                add("supplier_risk", f"{first['supplier']} has {first['overdue_deliveries']} overdue deliveries and "
                                     f"{fmt_eur(first['outstanding'])} of unpaid invoices{tail}.",
                    f"/procurement/suppliers/{first['supplier_id']}", "warning",
                    overdue_deliveries=first["overdue_deliveries"], outstanding=first["outstanding"])
        if p.can("projects.read"):
            delayed = [i for i in self.core.projects.list_projects(p)["items"] if i["health"] == "delayed"]
            if delayed:
                names = ", ".join(i["name"] for i in delayed[:3])
                add("delayed_projects", f"{len(delayed)} projects are delayed: {names}.", "/projects?health=delayed",
                    "warning", count=len(delayed))
        return out
