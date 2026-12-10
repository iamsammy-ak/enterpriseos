"""Sales and CRM: customers with their receivables, the deal pipeline and a simple weighted forecast."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..errors import Conflict, Invalid, NotFound
from ..permissions import Principal
from ..util import MONTHS, add_months, month_start, new_id, parse_date, r2
from .base import Service, like

STAGES = ("lead", "qualified", "proposal", "negotiation", "won", "lost")
OPEN_STAGES = ("lead", "qualified", "proposal", "negotiation")
STAGE_PROBABILITY = {"lead": 10.0, "qualified": 25.0, "proposal": 50.0, "negotiation": 75.0, "won": 100.0,
                     "lost": 0.0}


class SalesService(Service):
    module = "sales"

    def can_manage(self, p: Principal) -> bool:
        """Department-scoped: ``sales.manage`` is effective only for members of the Sales department."""
        return p.can("sales.manage") and p.in_department("Sales")

    def can_read(self, p: Principal) -> bool:
        return p.can("sales.read") or self.can_manage(p)

    def _require_read(self, p: Principal, action: str) -> None:
        if not self.can_read(p):
            raise self.deny(p, "sales.read", "You are not allowed to see customers and deals.", action=action)

    def _require_manage(self, p: Principal, action: str) -> None:
        if not self.can_manage(p):
            raise self.deny(p, "sales.manage", "Only the Sales department's manager can change customers and deals.",
                            action=action)

    # ------------------------------------------------------------------ customers
    def _receivables(self, company_id: str) -> dict[str, dict[str, Any]]:
        today = self.today().isoformat()
        rows = self.db.all(
            "SELECT customer_id, COUNT(*) AS open_invoices, COALESCE(SUM(total - paid_amount), 0) AS outstanding, "
            "COALESCE(SUM(CASE WHEN due_date < ? THEN total - paid_amount ELSE 0 END), 0) AS overdue, "
            "MIN(CASE WHEN due_date < ? THEN due_date END) AS oldest_due FROM invoices WHERE company_id = ? "
            "AND type = 'AR' AND status IN ('sent', 'partially_paid') GROUP BY customer_id",
            (today, today, company_id))
        return {r["customer_id"]: r for r in rows}

    def _customer(self, row: dict[str, Any], receivables: dict[str, dict[str, Any]]) -> dict[str, Any]:
        info = receivables.get(row["id"], {})
        row["open_invoices"] = info.get("open_invoices", 0)
        row["outstanding"] = r2(info.get("outstanding"))
        row["overdue"] = r2(info.get("overdue"))
        oldest = info.get("oldest_due")
        row["oldest_days_overdue"] = (self.today() - date.fromisoformat(oldest)).days if oldest else 0
        row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        return row

    def list_customers(self, p: Principal, *, q: str | None = None, sort: str | None = None,
                       order: str | None = None, page: int = 1, page_size: int = 50) -> dict[str, Any]:
        self._require_read(p, "sales.customers.read")
        where = ["c.company_id = ?"]
        params: list[Any] = [p.company_id]
        if q:
            where.append("(c.name LIKE ? ESCAPE '\\' OR c.city LIKE ? ESCAPE '\\' OR c.industry LIKE ? ESCAPE '\\')")
            params.extend([like(q)] * 3)
        result = self.page(
            "SELECT c.*, m.name AS account_manager, "
            "(SELECT COALESCE(SUM(i.net), 0) FROM invoices i WHERE i.customer_id = c.id AND i.type = 'AR' "
            "AND i.status NOT IN ('draft', 'void')) AS revenue_total, "
            "(SELECT COUNT(*) FROM deals x WHERE x.customer_id = c.id AND x.stage NOT IN ('won', 'lost')) "
            "AS open_deals",
            "FROM customers c LEFT JOIN employees m ON m.id = c.account_manager_id WHERE " + " AND ".join(where),
            params, sort=sort, order=order, page=page, page_size=page_size, default_sort="name",
            default_order="asc", sortable={"name": "c.name", "country": "c.country", "revenue": "revenue_total",
                                           "industry": "c.industry"})
        receivables = self._receivables(p.company_id)
        result["items"] = [self._customer(r, receivables) for r in result["items"]]
        return result

    def get_customer(self, p: Principal, customer_id: str) -> dict[str, Any]:
        self._require_read(p, "sales.customers.read")
        row = self.db.one(
            "SELECT c.*, m.name AS account_manager, "
            "(SELECT COALESCE(SUM(i.net), 0) FROM invoices i WHERE i.customer_id = c.id AND i.type = 'AR' "
            "AND i.status NOT IN ('draft', 'void')) AS revenue_total, "
            "(SELECT COUNT(*) FROM deals x WHERE x.customer_id = c.id AND x.stage NOT IN ('won', 'lost')) "
            "AS open_deals FROM customers c LEFT JOIN employees m ON m.id = c.account_manager_id "
            "WHERE c.company_id = ? AND (c.id = ? OR lower(c.name) = lower(?))",
            (p.company_id, customer_id, customer_id))
        if row is None:
            raise NotFound("Customer")
        customer = self._customer(row, self._receivables(p.company_id))
        customer["deals"] = self.list_deals(p, customer_id=row["id"], page_size=200)["items"]
        year_ago = (self.today() - timedelta(days=365)).isoformat()
        customer["revenue_12_months"] = r2(self.db.scalar(
            "SELECT COALESCE(SUM(net), 0) FROM invoices WHERE customer_id = ? AND type = 'AR' "
            "AND status NOT IN ('draft', 'void') AND issue_date >= ?", (row["id"], year_ago), 0))
        customer["open_invoice_list"] = self.db.all(
            "SELECT id, number, issue_date, due_date, total, paid_amount, status FROM invoices WHERE customer_id = ? "
            "AND type = 'AR' AND status IN ('sent', 'partially_paid') ORDER BY due_date", (row["id"],))
        return customer

    def create_customer(self, p: Principal, data: dict[str, Any], *, source: str | None = None) -> dict[str, Any]:
        if not p.can_any("imports.finance", "automation.intake"):
            self._require_manage(p, "sales.customer.create")
        name = str(data.get("name") or "").strip()
        if len(name) < 2:
            raise Invalid("A customer name is required.")
        if self.db.scalar("SELECT 1 FROM customers WHERE company_id = ? AND lower(name) = lower(?)",
                          (p.company_id, name)):
            raise Conflict(f"A customer called '{name}' already exists.")
        cid = new_id("cus")
        with self.db.transaction():
            self.db.insert("customers", {
                "id": cid, "company_id": p.company_id, "name": name, "country": data.get("country"),
                "city": data.get("city"), "industry": data.get("industry"),
                "segment": data.get("segment") or "Mid-market", "account_manager_id": data.get("account_manager_id"),
                "status": data.get("status") or "active",
                "payment_terms_days": int(data.get("payment_terms_days") or 30), "notes": data.get("notes"),
                "source": self.source_of(p, source), "created_at": self.now()})
            self.audit(p, "sales.customer.create", record_type="customer", record_id=cid, record_label=name)
        row = self.db.one("SELECT c.*, NULL AS account_manager, 0 AS revenue_total, 0 AS open_deals FROM customers c "
                          "WHERE c.id = ?", (cid,))
        return self._customer(row or {}, {})

    # ------------------------------------------------------------------ deals
    def list_deals(self, p: Principal, *, stage: str | None = None, customer_id: str | None = None,
                   owner_id: str | None = None, open_only: bool = False, q: str | None = None,
                   sort: str | None = None, order: str | None = None, page: int = 1,
                   page_size: int = 100) -> dict[str, Any]:
        self._require_read(p, "sales.deals.read")
        where = ["x.company_id = ?"]
        params: list[Any] = [p.company_id]
        if stage:
            if stage not in STAGES:
                raise Invalid(f"stage must be one of: {', '.join(STAGES)}.")
            where.append("x.stage = ?")
            params.append(stage)
        if open_only:
            where.append("x.stage NOT IN ('won', 'lost')")
        for clause, value in (("x.customer_id = ?", customer_id), ("x.owner_id = ?", owner_id)):
            if value:
                where.append(clause)
                params.append(value)
        if q:
            where.append("(x.title LIKE ? ESCAPE '\\' OR c.name LIKE ? ESCAPE '\\')")
            params.extend([like(q)] * 2)
        result = self.page(
            "SELECT x.*, c.name AS customer, o.name AS owner",
            "FROM deals x JOIN customers c ON c.id = x.customer_id LEFT JOIN employees o ON o.id = x.owner_id WHERE "
            + " AND ".join(where), params, sort=sort, order=order, page=page, page_size=page_size,
            default_sort="expected_close", default_order="asc",
            sortable={"expected_close": "x.expected_close", "value": "x.value", "stage": "x.stage",
                      "customer": "c.name", "updated_at": "x.updated_at"})
        for row in result["items"]:
            row["weighted_value"] = r2(row["value"] * row["probability"] / 100)
            row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        return result

    def pipeline(self, p: Principal) -> dict[str, Any]:
        """Deals by stage with totals, win rate over the last 12 months and the open weighted value."""
        self._require_read(p, "sales.pipeline.read")
        rows = self.db.all("SELECT stage, COUNT(*) AS count, COALESCE(SUM(value), 0) AS value, "
                           "COALESCE(SUM(value * probability / 100), 0) AS weighted FROM deals WHERE company_id = ? "
                           "GROUP BY stage", (p.company_id,))
        found = {r["stage"]: r for r in rows}
        stages = [{"stage": s, "count": found.get(s, {}).get("count", 0), "value": r2(found.get(s, {}).get("value")),
                   "weighted_value": r2(found.get(s, {}).get("weighted")), "probability": STAGE_PROBABILITY[s]}
                  for s in STAGES]
        since = (self.today() - timedelta(days=365)).isoformat()
        closed = self.db.one("SELECT COALESCE(SUM(stage = 'won'), 0) AS won, COUNT(*) AS n, "
                             "COALESCE(SUM(CASE WHEN stage = 'won' THEN value ELSE 0 END), 0) AS won_value "
                             "FROM deals WHERE company_id = ? AND stage IN ('won', 'lost') AND closed_date >= ?",
                             (p.company_id, since)) or {}
        open_stages = [s for s in stages if s["stage"] in OPEN_STAGES]
        return {"stages": stages, "open_deals": sum(s["count"] for s in open_stages),
                "open_value": r2(sum(s["value"] for s in open_stages)),
                "weighted_value": r2(sum(s["weighted_value"] for s in open_stages)),
                "won_12_months": closed.get("won", 0), "won_value_12_months": r2(closed.get("won_value")),
                "win_rate_pct": round(closed["won"] / closed["n"] * 100, 1) if closed.get("n") else None,
                "can_manage": self.can_manage(p)}

    def forecast(self, p: Principal, months: int = 6) -> dict[str, Any]:
        """Open deals by expected close month: total and probability-weighted value."""
        self._require_read(p, "sales.forecast.read")
        today = self.today()
        first = month_start(today)
        rows = self.db.all(
            "SELECT substr(expected_close, 1, 7) AS month, COUNT(*) AS deals, COALESCE(SUM(value), 0) AS value, "
            "COALESCE(SUM(value * probability / 100), 0) AS weighted FROM deals WHERE company_id = ? "
            "AND stage NOT IN ('won', 'lost') AND expected_close >= ? GROUP BY 1", (p.company_id, first.isoformat()))
        found = {r["month"]: r for r in rows}
        series = []
        for i in range(max(1, min(months, 12))):
            start = add_months(first, i)
            key = start.strftime("%Y-%m")
            row = found.get(key, {})
            series.append({"month": key, "label": f"{MONTHS[start.month - 1][:3]} {start.year}",
                           "deals": row.get("deals", 0), "value": r2(row.get("value")),
                           "weighted_value": r2(row.get("weighted"))})
        return {"months": series, "weighted_total": r2(sum(m["weighted_value"] for m in series)),
                "note": "Weighted value = deal value x stage probability. A planning aid, not a commitment."}

    def _deal(self, p: Principal, deal_id: str) -> dict[str, Any]:
        row = self.db.one(
            "SELECT x.*, c.name AS customer, o.name AS owner FROM deals x JOIN customers c ON c.id = x.customer_id "
            "LEFT JOIN employees o ON o.id = x.owner_id WHERE x.id = ? AND x.company_id = ?",
            (deal_id, p.company_id))
        if row is None:
            raise NotFound("Deal")
        row["weighted_value"] = r2(row["value"] * row["probability"] / 100)
        row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        return row

    def create_deal(self, p: Principal, data: dict[str, Any], *, source: str | None = None) -> dict[str, Any]:
        self._require_manage(p, "sales.deal.create")
        if not self.db.scalar("SELECT 1 FROM customers WHERE id = ? AND company_id = ?",
                              (data.get("customer_id") or "", p.company_id)):
            raise Invalid("Unknown customer.")
        title = str(data.get("title") or "").strip()
        if len(title) < 3:
            raise Invalid("Give the deal a title.")
        value = r2(data.get("value"))
        if value <= 0:
            raise Invalid("The deal value must be greater than zero.")
        stage = str(data.get("stage") or "lead")
        if stage not in OPEN_STAGES:
            raise Invalid(f"A new deal starts in one of: {', '.join(OPEN_STAGES)}.")
        close = parse_date(data.get("expected_close")) or add_months(self.today(), 2)
        did = new_id("deal")
        with self.db.transaction():
            self.db.insert("deals", {
                "id": did, "company_id": p.company_id, "customer_id": data["customer_id"], "title": title[:200],
                "stage": stage, "value": value, "probability": STAGE_PROBABILITY[stage],
                "owner_id": data.get("owner_id") or p.employee_id, "expected_close": close.isoformat(),
                "created_date": self.today().isoformat(), "notes": data.get("notes"),
                "source": self.source_of(p, source), "updated_at": self.now()})
            self.audit(p, "sales.deal.create", record_type="deal", record_id=did, record_label=title[:80])
        return self._deal(p, did)

    def move_deal(self, p: Principal, deal_id: str, stage: str) -> dict[str, Any]:
        """Move a deal to another stage; the probability follows the stage."""
        self._require_manage(p, "sales.deal.move")
        if stage not in STAGES:
            raise Invalid(f"stage must be one of: {', '.join(STAGES)}.")
        with self.db.transaction():
            deal = self._deal(p, deal_id)
            if deal["stage"] == stage:
                raise Conflict(f"The deal is already in stage '{stage}'.")
            closed = stage in ("won", "lost")
            self.db.update("deals", deal["id"], {
                "stage": stage, "probability": STAGE_PROBABILITY[stage],
                "closed_date": self.today().isoformat() if closed else None, "updated_at": self.now()})
            self.audit(p, "sales.deal.move", record_type="deal", record_id=deal["id"],
                       record_label=deal["title"][:80], detail=f"{deal['stage']} -> {stage}")
        return self._deal(p, deal["id"])
