"""Procurement: suppliers, catalogue, quotations and their comparison, requisitions, purchase orders, deliveries.

A purchase order moves draft -> pending_approval -> approved -> issued -> partially_received -> received (or
rejected / cancelled). Only the approval service moves it to ``approved``; database triggers refuse that state
without an approved request, and refuse ``issued`` from anything but ``approved``. Issuing records the issue
internally and reports honestly whether any connector confirmed a transmission.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..errors import Conflict, Invalid, NotFound
from ..permissions import Principal
from ..util import MONTHS, add_months, fmt_eur, month_start, new_id, parse_date, pct_change, r2
from .base import Service, like
from .finance import outcome, waiting_text

PO_STATUSES = ("draft", "pending_approval", "approved", "issued", "partially_received", "received", "rejected",
               "cancelled")
PO_OPEN = ("pending_approval", "approved", "issued", "partially_received")
SPEND_STATUSES = ("approved", "issued", "partially_received", "received")
REQUISITION_STATUSES = ("draft", "pending_approval", "approved", "rejected", "converted", "cancelled")
CRITERIA = [
    # key, label, direction (which way is better), default weight, format
    ("price", "Price", "lower", 35, "currency"),
    ("delivery_days", "Delivery time", "lower", 20, "days"),
    ("quality_rating", "Quality rating", "higher", 20, "rating"),
    ("payment_terms_days", "Payment terms", "higher", 10, "days"),
    ("reliability", "Supplier reliability", "higher", 15, "percent"),
]
DEFAULT_WEIGHTS = {key: weight for key, _, _, weight, _ in CRITERIA}
ISSUE_NOTE = ("Recorded as issued in EnterpriseOS. No connector has confirmed a transmission to the supplier; "
              "send the order to the supplier yourself.")


def score_quotations(quotes: list[dict[str, Any]], weights: dict[str, float] | None = None) -> dict[str, Any]:
    """Weighted comparison of quotations on price, delivery time, quality, payment terms and reliability.

    Each criterion is scaled 0-100 across the compared quotations (best = 100, worst = 0); the total is the
    weighted average. Returns the comparison block data including the recommendation and its reasons.
    """
    used = {key: float((weights or {}).get(key, DEFAULT_WEIGHTS[key])) for key in DEFAULT_WEIGHTS}
    if any(w < 0 for w in used.values()) or sum(used.values()) <= 0:
        raise Invalid("Weights must not be negative and must not all be zero.")
    total_weight = sum(used.values())
    items = []
    for q in quotes:
        items.append({"id": q["id"], "number": q["number"], "name": q["supplier"], "supplier_id": q["supplier_id"],
                      "title": q["title"], "valid_until": q["valid_until"],
                      "values": {"price": q["compare_price"], "delivery_days": q["delivery_days"],
                                 "quality_rating": q["quality_rating"],
                                 "payment_terms_days": q["payment_terms_days"], "reliability": q["reliability"]},
                      "scores": {}, "total_score": 0.0})
    for key, _, direction, _, _ in CRITERIA:
        values = [item["values"][key] for item in items]
        low, high = min(values), max(values)
        for item in items:
            if high == low:
                score = 100.0
            elif direction == "lower":
                score = (high - item["values"][key]) / (high - low) * 100
            else:
                score = (item["values"][key] - low) / (high - low) * 100
            item["scores"][key] = round(score, 1)
    for item in items:
        item["total_score"] = round(sum(item["scores"][k] * used[k] for k in used) / total_weight, 1)
    ranked = sorted(items, key=lambda x: (-x["total_score"], x["values"]["price"]))
    for rank, item in enumerate(ranked, start=1):
        item["rank"] = rank
        item["recommended"] = rank == 1
    best = ranked[0]
    labels = {key: label for key, label, _, _, _ in CRITERIA}
    reasons = [f"Highest weighted score: {best['total_score']} out of 100."]
    strong = [labels[k].lower() for k in used if best["scores"][k] == 100.0 and len(items) > 1
              and any(i["scores"][k] < 100 for i in items)]
    if strong:
        reasons.append(f"Best on {', '.join(strong)}.")
    cheapest = min(items, key=lambda x: x["values"]["price"])
    if cheapest is not best:
        gap = r2(best["values"]["price"] - cheapest["values"]["price"])
        reasons.append(f"{cheapest['name']} is cheaper by {fmt_eur(gap)} per unit of comparison but scores lower "
                       "overall on the other criteria.")
    return {"criteria": [{"key": key, "label": label, "direction": direction, "weight": used[key], "format": fmt}
                         for key, label, direction, _, fmt in CRITERIA],
            "items": ranked, "weights": used,
            "recommendation": {"quotation_id": best["id"], "number": best["number"], "name": best["name"],
                               "supplier_id": best["supplier_id"], "total_score": best["total_score"],
                               "reasons": reasons}}


class ProcurementService(Service):
    module = "procurement"

    def __init__(self, core: Any) -> None:
        super().__init__(core)
        core.approvals.register("purchase_order", self._po_decided)
        core.approvals.register("purchase_requisition", self._requisition_decided)

    # ------------------------------------------------------------------ who may do what
    @staticmethod
    def is_buyer(p: Principal) -> bool:
        """May prepare purchase orders: the procurement manager, or members of the Procurement department."""
        return p.can("procurement.manage") or (p.can("procurement.po.prepare") and p.in_department("Procurement"))

    def reads_all(self, p: Principal) -> bool:
        return p.can("procurement.read") or self.is_buyer(p) or p.can_any("automation.procurement",
                                                                         "automation.finance")

    def _require_read(self, p: Principal, action: str, what: str) -> None:
        if not self.reads_all(p):
            raise self.deny(p, "procurement.read", f"You are not allowed to see {what}.", action=action)

    def _require_buyer(self, p: Principal, action: str) -> None:
        if not self.is_buyer(p):
            raise self.deny(p, "procurement.po.prepare",
                            "Only the Procurement department can prepare purchase orders. You can raise a purchase "
                            "requisition instead.", action=action)

    # ------------------------------------------------------------------ suppliers and catalogue
    def catalog(self, p: Principal) -> list[dict[str, Any]]:
        self.require(p, "procurement.requisition", "procurement.read", action="procurement.catalog.read",
                     what="see the catalogue")
        return self.db.all("SELECT id, sku, name, category, unit, typical_price FROM catalog_items "
                           "WHERE company_id = ? ORDER BY name", (p.company_id,))

    def find_items(self, company_id: str, text: str) -> list[dict[str, Any]]:
        """Catalogue items whose name or keywords match a word in ``text`` (directory-level lookup)."""
        words = {w.strip(".,").lower() for w in text.split()}
        found = []
        for item in self.db.all("SELECT * FROM catalog_items WHERE company_id = ?", (company_id,)):
            keys = set(item["keywords"].lower().split()) | set(item["name"].lower().split())
            if words & keys:
                found.append(item)
        return found

    def _performance(self, company_id: str, supplier_ids: list[str] | None = None) -> dict[str, dict[str, Any]]:
        today = self.today().isoformat()
        where = "company_id = ?" + (f" AND supplier_id IN ({', '.join('?' for _ in supplier_ids)})"
                                    if supplier_ids else "")
        rows = self.db.all(
            "SELECT supplier_id, COUNT(*) AS deliveries, SUM(actual_date IS NOT NULL) AS delivered, "
            "SUM(actual_date IS NOT NULL AND actual_date <= expected_date) AS on_time, "
            "SUM(actual_date IS NOT NULL AND actual_date > expected_date) AS late, "
            "SUM(actual_date IS NULL AND expected_date < ?) AS overdue, "
            "SUM(quality_ok = 0) AS quality_issues, "
            "AVG(CASE WHEN actual_date > expected_date THEN julianday(actual_date) - julianday(expected_date) END) "
            f"AS avg_days_late FROM deliveries WHERE {where} GROUP BY supplier_id",
            [today, company_id, *(supplier_ids or [])])
        out = {}
        for row in rows:
            judged = row["delivered"] + row["overdue"]
            out[row["supplier_id"]] = {
                "deliveries": row["deliveries"], "delivered": row["delivered"], "on_time": row["on_time"],
                "late": row["late"], "overdue": row["overdue"], "quality_issues": row["quality_issues"] or 0,
                "on_time_rate": round(row["on_time"] / judged * 100, 1) if judged else None,
                "avg_days_late": round(row["avg_days_late"], 1) if row["avg_days_late"] else 0.0}
        return out

    def _supplier(self, row: dict[str, Any], performance: dict[str, dict[str, Any]]) -> dict[str, Any]:
        row["preferred"] = bool(row["preferred"])
        row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        row["performance"] = performance.get(row["id"], {
            "deliveries": 0, "delivered": 0, "on_time": 0, "late": 0, "overdue": 0, "quality_issues": 0,
            "on_time_rate": None, "avg_days_late": 0.0})
        if row.get("contract_end_date"):
            row["contract_days_left"] = (date.fromisoformat(row["contract_end_date"]) - self.today()).days
        else:
            row["contract_days_left"] = None
        return row

    def list_suppliers(self, p: Principal, *, q: str | None = None, category: str | None = None,
                       preferred: bool | None = None, sort: str | None = None, order: str | None = None,
                       page: int = 1, page_size: int = 50) -> dict[str, Any]:
        self._require_read(p, "procurement.suppliers.read", "suppliers")
        where = ["s.company_id = ?"]
        params: list[Any] = [p.company_id]
        if category:
            where.append("s.category = ?")
            params.append(category)
        if preferred is not None:
            where.append("s.preferred = ?")
            params.append(1 if preferred else 0)
        if q:
            where.append("(s.name LIKE ? ESCAPE '\\' OR s.supplies LIKE ? ESCAPE '\\' OR s.city LIKE ? ESCAPE '\\')")
            params.extend([like(q)] * 3)
        result = self.page("SELECT s.*", "FROM suppliers s WHERE " + " AND ".join(where), params, sort=sort,
                           order=order, page=page, page_size=page_size, default_sort="name", default_order="asc",
                           sortable={"name": "s.name", "category": "s.category", "quality": "s.quality_rating",
                                     "reliability": "s.reliability", "country": "s.country"})
        performance = self._performance(p.company_id)
        result["items"] = [self._supplier(r, performance) for r in result["items"]]
        return result

    def get_supplier(self, p: Principal, supplier_id: str) -> dict[str, Any]:
        """Supplier profile with delivery performance, open orders and (where permitted) invoice exposure."""
        self._require_read(p, "procurement.suppliers.read", "suppliers")
        row = self.db.one("SELECT * FROM suppliers WHERE company_id = ? AND (id = ? OR lower(name) = lower(?))",
                          (p.company_id, supplier_id, supplier_id))
        if row is None:
            raise NotFound("Supplier")
        supplier = self._supplier(row, self._performance(p.company_id, [row["id"]]))
        supplier["open_orders"] = self.db.all(
            "SELECT id, number, title, status, order_date, expected_date, net FROM purchase_orders "
            "WHERE company_id = ? AND supplier_id = ? AND status IN ('pending_approval', 'approved', 'issued', "
            "'partially_received') ORDER BY order_date DESC", (p.company_id, row["id"]))
        supplier["recent_deliveries"] = self.list_deliveries(p, supplier_id=row["id"], page_size=10)["items"]
        supplier["spend_12_months"] = r2(self.db.scalar(
            "SELECT COALESCE(SUM(net), 0) FROM purchase_orders WHERE company_id = ? AND supplier_id = ? "
            f"AND status IN ({', '.join(repr(s) for s in SPEND_STATUSES)}) AND order_date >= ?",
            (p.company_id, row["id"], (self.today() - timedelta(days=364)).isoformat()), 0))
        supplier["invoices"] = self.invoice_exposure(p, row["id"])
        return supplier

    def invoice_exposure(self, p: Principal, supplier_id: str) -> dict[str, Any] | None:
        """Open supplier invoices as far as ``p`` may see them; ``None`` when finance data is not permitted."""
        if p.can("finance.read"):
            scope, visible = "1 = 1", "all supplier invoices"
        elif p.can("finance.ap_po.read"):
            scope, visible = "po_id IS NOT NULL", "invoices linked to purchase orders only"
        else:
            return None
        today = self.today().isoformat()
        row = self.db.one(
            "SELECT COUNT(*) AS open_count, COALESCE(SUM(total - paid_amount), 0) AS outstanding, "
            "COALESCE(SUM(CASE WHEN due_date < ? THEN total - paid_amount ELSE 0 END), 0) AS overdue, "
            "COALESCE(SUM(due_date < ?), 0) AS overdue_count FROM invoices WHERE company_id = ? AND type = 'AP' "
            f"AND supplier_id = ? AND status IN ('sent', 'partially_paid') AND {scope}",
            (today, today, p.company_id, supplier_id)) or {}
        return {"open_count": row.get("open_count", 0), "outstanding": r2(row.get("outstanding")),
                "overdue": r2(row.get("overdue")), "overdue_count": row.get("overdue_count", 0), "visible": visible}

    def supplier_performance(self, p: Principal) -> dict[str, Any]:
        """Every supplier with deliveries, ranked from the weakest on-time rate."""
        result = self.list_suppliers(p, page_size=500)
        rated = [s for s in result["items"] if s["performance"]["deliveries"]]
        rated.sort(key=lambda s: (s["performance"]["on_time_rate"] if s["performance"]["on_time_rate"] is not None
                                  else 101, -s["performance"]["overdue"]))
        return {"items": rated, "suppliers_without_deliveries": len(result["items"]) - len(rated)}

    def create_supplier(self, p: Principal, data: dict[str, Any], *, source: str | None = None) -> dict[str, Any]:
        self.require(p, "procurement.manage", action="procurement.supplier.create", what="add suppliers")
        name = str(data.get("name") or "").strip()
        if len(name) < 2:
            raise Invalid("A supplier name is required.")
        if self.db.scalar("SELECT 1 FROM suppliers WHERE company_id = ? AND lower(name) = lower(?)",
                          (p.company_id, name)):
            raise Conflict(f"A supplier called '{name}' already exists.")
        terms = int(data.get("payment_terms_days") or 30)
        sid = new_id("sup")
        with self.db.transaction():
            self.db.insert("suppliers", {
                "id": sid, "company_id": p.company_id, "name": name, "country": data.get("country"),
                "city": data.get("city"), "category": data.get("category") or "other",
                "supplies": data.get("supplies"), "quality_rating": float(data.get("quality_rating") or 4.0),
                "reliability": float(data.get("reliability") or 90.0), "payment_terms": f"Net {terms}",
                "payment_terms_days": terms, "lead_time_days": data.get("lead_time_days"),
                "contact_name": data.get("contact_name"), "contact_email": data.get("contact_email"),
                "notes": data.get("notes"), "source": self.source_of(p, source), "created_at": self.now()})
            self.audit(p, "procurement.supplier.create", record_type="supplier", record_id=sid, record_label=name)
        return self.get_supplier(p, sid)

    # ------------------------------------------------------------------ quotations
    def _quotes(self, company_id: str, where: str, params: list[Any]) -> list[dict[str, Any]]:
        today = self.today().isoformat()
        rows = self.db.all(
            "SELECT q.*, s.name AS supplier, s.quality_rating, s.reliability, s.preferred FROM quotations q "
            f"JOIN suppliers s ON s.id = q.supplier_id WHERE q.company_id = ? AND {where} "
            "ORDER BY q.date DESC, q.number DESC", [company_id, *params])
        if not rows:
            return rows
        marks = ", ".join("?" for _ in rows)
        lines = self.db.all(
            f"SELECT l.*, i.name AS item FROM quotation_lines l LEFT JOIN catalog_items i ON i.id = l.item_id "
            f"WHERE l.quotation_id IN ({marks}) ORDER BY l.rowid", [r["id"] for r in rows])
        by_quote: dict[str, list[dict[str, Any]]] = {}
        for line in lines:
            by_quote.setdefault(line["quotation_id"], []).append(line)
        for row in rows:
            row["lines"] = by_quote.get(row["id"], [])
            row["valid"] = row["valid_until"] >= today and row["status"] in ("received", "accepted")
            row["preferred"] = bool(row["preferred"])
            row["simulated"] = str(row.get("source") or "").startswith("simulated:")
            single = row["lines"][0] if len(row["lines"]) == 1 else None
            row["item_id"] = single["item_id"] if single else None
            row["unit_price"] = single["unit_price"] if single else None
            row["quantity"] = single["quantity"] if single else None
            row["compare_price"] = single["unit_price"] if single else row["total"]
        return rows

    def list_quotations(self, p: Principal, *, supplier_id: str | None = None, status: str | None = None,
                        item_id: str | None = None, valid_only: bool = False, q: str | None = None,
                        limit: int = 200) -> list[dict[str, Any]]:
        self._require_read(p, "procurement.quotations.read", "quotations")
        where = ["1 = 1"]
        params: list[Any] = []
        for clause, value in (("q.supplier_id = ?", supplier_id), ("q.status = ?", status)):
            if value:
                where.append(clause)
                params.append(value)
        if item_id:
            where.append("EXISTS (SELECT 1 FROM quotation_lines l WHERE l.quotation_id = q.id AND l.item_id = ?)")
            params.append(item_id)
        if q:
            where.append("(q.title LIKE ? ESCAPE '\\' OR q.number LIKE ? ESCAPE '\\' OR s.name LIKE ? ESCAPE '\\')")
            params.extend([like(q)] * 3)
        rows = self._quotes(p.company_id, " AND ".join(where), params)
        if valid_only:
            rows = [r for r in rows if r["valid"]]
        return rows[:max(1, min(limit, 500))]

    def get_quotation(self, p: Principal, quotation_id: str) -> dict[str, Any]:
        self._require_read(p, "procurement.quotations.read", "quotations")
        rows = self._quotes(p.company_id, "(q.id = ? OR q.number = ?)", [quotation_id, quotation_id])
        if not rows:
            raise NotFound("Quotation")
        return rows[0]

    def compare_quotations(self, p: Principal, *, quotation_ids: list[str] | None = None,
                           item_id: str | None = None, latest: int = 3,
                           weights: dict[str, float] | None = None) -> dict[str, Any]:
        """Compare quotations on price, delivery time, quality rating, payment terms and reliability.

        Without explicit ids: the ``latest`` most recent quotations for ``item_id``, or, when no item is named,
        for the item of the most recent quotation (so like is compared with like).
        """
        self._require_read(p, "procurement.quotations.read", "quotations")
        if quotation_ids:
            marks = ", ".join("?" for _ in quotation_ids)
            quotes = self._quotes(p.company_id, f"(q.id IN ({marks}) OR q.number IN ({marks}))",
                                  [*quotation_ids, *quotation_ids])
        else:
            pool = self._quotes(p.company_id, "q.status IN ('received', 'accepted')", [])
            if item_id is None and pool:
                item_id = pool[0]["item_id"]
            if item_id:
                pool = [q for q in pool if any(line["item_id"] == item_id for line in q["lines"])]
            quotes = pool[:max(2, min(int(latest or 3), 8))]
        if len(quotes) < 2:
            raise Conflict("At least two quotations are needed for a comparison.")
        items = {q["item_id"] for q in quotes}
        comparable = len(items) == 1 and None not in items
        result = score_quotations(quotes, weights)
        item = self.db.one("SELECT id, name FROM catalog_items WHERE id = ?", (next(iter(items)),)) \
            if comparable else None
        result.update({
            "title": f"Supplier comparison: {item['name']}" if item else "Supplier comparison",
            "item": item, "price_basis": "unit price" if comparable else "quotation total",
            "quotations": [{k: q[k] for k in ("id", "number", "supplier_id", "supplier", "title", "date",
                                              "valid_until", "valid", "delivery_days", "payment_terms",
                                              "payment_terms_days", "warranty_months", "total", "unit_price",
                                              "quantity", "status")} for q in quotes],
            "note": None if comparable else "These quotations are for different items or quantities; price compares "
                                            "the quotation totals."})
        return result

    def best_quotation(self, p: Principal, item_id: str) -> dict[str, Any] | None:
        """The recommended valid quotation for a catalogue item (the same scoring as the comparison)."""
        valid = [q for q in self._quotes(p.company_id, "q.status IN ('received', 'accepted')", [])
                 if q["valid"] and q["item_id"] == item_id]
        if not valid:
            return None
        if len(valid) == 1:
            return {**valid[0], "comparison": None}
        comparison = score_quotations(valid)
        best = next(q for q in valid if q["id"] == comparison["recommendation"]["quotation_id"])
        return {**best, "comparison": comparison}

    # ------------------------------------------------------------------ requisitions
    def _requisition_scope(self, p: Principal) -> tuple[str, list[Any]]:
        if self.reads_all(p):
            return "1 = 1", []
        clauses, params = ["r.requester_id = ?"], [p.employee_id or ""]
        if p.can("procurement.dept.read") and p.department_id:
            clauses.append("r.department_id = ?")
            params.append(p.department_id)
        return "(" + " OR ".join(clauses) + ")", params

    def _priced_lines(self, company_id: str, lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Validate order lines; a catalogue item fills in description and typical price."""
        if not lines:
            raise Invalid("Add at least one line.")
        clean = []
        for line in lines:
            quantity = float(line.get("quantity") or 0)
            if quantity <= 0:
                raise Invalid("Each line needs a quantity greater than zero.")
            item = None
            if line.get("item_id"):
                item = self.db.one("SELECT * FROM catalog_items WHERE id = ? AND company_id = ?",
                                   (line["item_id"], company_id))
                if item is None:
                    raise Invalid(f"Unknown catalogue item '{line['item_id']}'.")
            price = line.get("unit_price")
            if price in (None, ""):
                if item is None:
                    raise Invalid("A line without a catalogue item needs a unit price.")
                price = item["typical_price"]
            price = float(price)
            if price < 0:
                raise Invalid("Unit prices cannot be negative.")
            description = str(line.get("description") or (item["name"] if item else "")).strip()
            if not description:
                raise Invalid("Each line needs a description or a catalogue item.")
            clean.append({"item_id": item["id"] if item else None, "description": description[:200],
                          "quantity": quantity, "unit_price": r2(price), "amount": r2(quantity * price)})
        return clean

    def list_requisitions(self, p: Principal, *, status: str | None = None, department_id: str | None = None,
                          mine: bool = False, q: str | None = None, sort: str | None = None,
                          order: str | None = None, page: int = 1, page_size: int = 50) -> dict[str, Any]:
        self.require(p, "procurement.requisition", "procurement.read", action="procurement.requisitions.read",
                     what="see purchase requisitions")
        scope, params = self._requisition_scope(p)
        where = [f"r.company_id = ? AND {scope}"]
        params = [p.company_id, *params]
        if status:
            if status not in REQUISITION_STATUSES:
                raise Invalid(f"status must be one of: {', '.join(REQUISITION_STATUSES)}.")
            where.append("r.status = ?")
            params.append(status)
        if department_id:
            where.append("r.department_id = ?")
            params.append(department_id)
        if mine:
            where.append("r.requester_id = ?")
            params.append(p.employee_id or "")
        if q:
            where.append("(r.title LIKE ? ESCAPE '\\' OR r.number LIKE ? ESCAPE '\\' OR e.name LIKE ? ESCAPE '\\')")
            params.extend([like(q)] * 3)
        result = self.page(
            "SELECT r.*, e.name AS requester, d.name AS department",
            "FROM purchase_requisitions r JOIN employees e ON e.id = r.requester_id LEFT JOIN departments d "
            "ON d.id = r.department_id WHERE " + " AND ".join(where), params, sort=sort, order=order, page=page,
            page_size=page_size, default_sort="created_at",
            sortable={"created_at": "r.created_at", "total": "r.total", "status": "r.status", "number": "r.number",
                      "requester": "e.name", "department": "d.name"})
        for row in result["items"]:
            row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        return result

    def get_requisition(self, p: Principal, requisition_id: str) -> dict[str, Any]:
        scope, params = self._requisition_scope(p)
        row = self.db.one(
            "SELECT r.*, e.name AS requester, d.name AS department FROM purchase_requisitions r JOIN employees e "
            "ON e.id = r.requester_id LEFT JOIN departments d ON d.id = r.department_id "
            f"WHERE (r.id = ? OR r.number = ?) AND r.company_id = ? AND {scope}",
            [requisition_id, requisition_id.upper(), p.company_id, *params])
        if row is None:
            if self.db.scalar("SELECT 1 FROM purchase_requisitions WHERE (id = ? OR number = ?) AND company_id = ?",
                              (requisition_id, requisition_id.upper(), p.company_id)):
                raise self.deny(p, "procurement.read", "You are not allowed to see this requisition.",
                                action="procurement.requisitions.read", record_type="purchase_requisition",
                                record_id=requisition_id)
            raise NotFound("Purchase requisition")
        row["lines"] = self.db.all(
            "SELECT l.id, l.item_id, i.sku, l.description, l.quantity, l.unit_price, l.amount "
            "FROM requisition_lines l LEFT JOIN catalog_items i ON i.id = l.item_id WHERE l.requisition_id = ? "
            "ORDER BY l.rowid", (row["id"],))
        row["approval"] = self.core.approvals.for_subject(p.company_id, "purchase_requisition", row["id"])
        row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        return row

    def create_requisition(self, p: Principal, data: dict[str, Any], *, source: str | None = None) -> dict[str, Any]:
        """Create a draft requisition for oneself (low risk: nothing is ordered or committed)."""
        self.require(p, "procurement.requisition", action="procurement.requisition.create",
                     what="raise purchase requisitions")
        if not p.employee_id:
            raise Conflict("Only a person with an employee record can raise a requisition.")
        lines = self._priced_lines(p.company_id, list(data.get("lines") or []))
        total = r2(sum(line["amount"] for line in lines))
        title = str(data.get("title") or "").strip() or ", ".join(
            f"{line['description']} x {line['quantity']:g}" for line in lines)[:160]
        needed = parse_date(data.get("needed_by"))
        rid = new_id("req")
        now = self.now()
        with self.db.transaction():
            number = self.next_number(p.company_id, "PR")
            self.db.insert("purchase_requisitions", {
                "id": rid, "company_id": p.company_id, "number": number, "requester_id": p.employee_id,
                "department_id": p.department_id, "title": title,
                "justification": (data.get("justification") or None),
                "needed_by": needed.isoformat() if needed else None, "status": "draft", "total": total,
                "source": self.source_of(p, source), "created_at": now, "updated_at": now})
            self.db.insert_many("requisition_lines", [{"id": new_id("rql"), "company_id": p.company_id,
                                                       "requisition_id": rid, **line} for line in lines])
            self.audit(p, "procurement.requisition.create", record_type="purchase_requisition", record_id=rid,
                       record_label=f"{number} {title}", detail=f"Draft, {fmt_eur(total)}")
        return self.get_requisition(p, rid)

    def submit_requisition(self, p: Principal, requisition_id: str) -> dict[str, Any]:
        """Submit an own draft requisition; the approval policy decides whether it needs a manager."""
        with self.db.transaction():
            req = self.get_requisition(p, requisition_id)
            if req["requester_id"] != p.employee_id:
                raise self.deny(p, "procurement.requisition", "Only the requester can submit a requisition.",
                                action="procurement.requisition.submit", record_type="purchase_requisition",
                                record_id=req["id"])
            if req["status"] != "draft":
                raise Conflict(f"{req['number']} is already {req['status'].replace('_', ' ')}.")
            now = self.now()
            self.db.update("purchase_requisitions", req["id"], {"status": "pending_approval", "submitted_at": now,
                                                                "updated_at": now})
            request = self.core.approvals.submit(
                p, request_type="purchase_requisition", subject_type="purchase_requisition", subject_id=req["id"],
                title=f"{req['number']} {req['title']}", amount=req["total"], department_id=req["department_id"])
            self.db.update("purchase_requisitions", req["id"], {"approval_request_id": request["id"]})
            self.emit(p, "requisition.submitted", {"requisition_id": req["id"], "number": req["number"],
                                                   "total": req["total"], "status": request["status"]})
        fresh = self.get_requisition(p, req["id"])
        if request["status"] == "approved":
            return outcome("auto_approved", f"{req['number']} ({fmt_eur(req['total'])}) was approved automatically "
                                            f"under the rule: {request['policy_rule']}. Procurement can now order "
                                            "it.", "purchase_requisition", fresh, request)
        return outcome("submitted_for_approval",
                       f"{req['number']} ({fmt_eur(req['total'])}) was submitted for approval: "
                       f"{waiting_text(request)}.", "purchase_requisition", fresh, request)

    def _requisition_decided(self, request: dict[str, Any], result: str, p: Principal) -> None:
        status = {"approved": "approved", "rejected": "rejected"}.get(result, "draft")
        self.db.update("purchase_requisitions", request["subject_id"], {"status": status, "updated_at": self.now()})

    def cancel_requisition(self, p: Principal, requisition_id: str) -> dict[str, Any]:
        with self.db.transaction():
            req = self.get_requisition(p, requisition_id)
            if req["requester_id"] != p.employee_id and not p.can("procurement.manage"):
                raise self.deny(p, "procurement.manage", "Only the requester can cancel a requisition.",
                                action="procurement.requisition.cancel", record_type="purchase_requisition",
                                record_id=req["id"])
            if req["status"] not in ("draft", "approved"):
                raise Conflict(f"{req['number']} is {req['status'].replace('_', ' ')}; withdraw the approval request "
                               "or leave it as it is.")
            self.db.update("purchase_requisitions", req["id"], {"status": "cancelled", "updated_at": self.now()})
            self.audit(p, "procurement.requisition.cancel", record_type="purchase_requisition", record_id=req["id"],
                       record_label=f"{req['number']} {req['title']}")
        return self.get_requisition(p, req["id"])

    # ------------------------------------------------------------------ purchase orders
    def _po_scope(self, p: Principal, action: str = "procurement.orders.read") -> tuple[str, list[Any]]:
        if self.reads_all(p):
            return "1 = 1", []
        if p.can("procurement.dept.read") and p.department_id:
            return "o.department_id = ?", [p.department_id]
        raise self.deny(p, "procurement.read", "You are not allowed to see purchase orders.", action=action)

    def list_purchase_orders(self, p: Principal, *, status: str | None = None, supplier_id: str | None = None,
                             department_id: str | None = None, period: str | None = None, q: str | None = None,
                             sort: str | None = None, order: str | None = None, page: int = 1,
                             page_size: int = 50) -> dict[str, Any]:
        """Purchase orders. ``status`` accepts one status, or ``pending`` = every order not yet completed
        (awaiting approval, approved, issued, partially received)."""
        scope, params = self._po_scope(p)
        where = [f"o.company_id = ? AND {scope}"]
        params = [p.company_id, *params]
        if status == "pending":
            where.append(f"o.status IN ({', '.join(repr(s) for s in PO_OPEN)})")
        elif status:
            if status not in PO_STATUSES:
                raise Invalid(f"status must be 'pending' or one of: {', '.join(PO_STATUSES)}.")
            where.append("o.status = ?")
            params.append(status)
        for clause, value in (("o.supplier_id = ?", supplier_id), ("o.department_id = ?", department_id)):
            if value:
                where.append(clause)
                params.append(value)
        if period:
            window = self.period(period)
            where.append("o.order_date BETWEEN ? AND ?")
            params.extend([window.start.isoformat(), window.end.isoformat()])
        if q:
            where.append("(o.number LIKE ? ESCAPE '\\' OR o.title LIKE ? ESCAPE '\\' OR s.name LIKE ? ESCAPE '\\')")
            params.extend([like(q)] * 3)
        sql_from = ("FROM purchase_orders o JOIN suppliers s ON s.id = o.supplier_id LEFT JOIN departments d "
                    "ON d.id = o.department_id LEFT JOIN employees e ON e.id = o.created_by WHERE "
                    + " AND ".join(where))
        result = self.page(
            "SELECT o.*, s.name AS supplier, d.name AS department, e.name AS created_by_name", sql_from, params,
            sort=sort, order=order, page=page, page_size=page_size, default_sort="order_date",
            sortable={"order_date": "o.order_date", "number": "o.number", "supplier": "s.name", "net": "o.net",
                      "total": "o.total", "status": "o.status", "expected_date": "o.expected_date",
                      "department": "d.name"})
        for row in result["items"]:
            row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        sums = self.db.one(f"SELECT COALESCE(SUM(o.net), 0) AS net, COALESCE(SUM(o.total), 0) AS total {sql_from}",
                           params) or {}
        result["totals"] = {"net": r2(sums.get("net")), "total": r2(sums.get("total"))}
        by_status = self.db.all(f"SELECT o.status, COUNT(*) AS count, COALESCE(SUM(o.net), 0) AS net {sql_from} "
                                "GROUP BY o.status", params)
        result["by_status"] = [{"status": r["status"], "count": r["count"], "net": r2(r["net"])} for r in by_status]
        return result

    def _po_row(self, company_id: str, po_id: str) -> dict[str, Any]:
        row = self.db.one(
            "SELECT o.*, s.name AS supplier, d.name AS department, e.name AS created_by_name FROM purchase_orders o "
            "JOIN suppliers s ON s.id = o.supplier_id LEFT JOIN departments d ON d.id = o.department_id "
            "LEFT JOIN employees e ON e.id = o.created_by WHERE (o.id = ? OR o.number = ?) AND o.company_id = ?",
            (po_id, po_id.upper(), company_id))
        if row is None:
            raise NotFound("Purchase order")
        row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        return row

    def get_purchase_order(self, p: Principal, po_id: str) -> dict[str, Any]:
        scope, params = self._po_scope(p)
        po = self._po_row(p.company_id, po_id)
        if not self.db.scalar(f"SELECT 1 FROM purchase_orders o WHERE o.id = ? AND {scope}", [po["id"], *params]):
            raise self.deny(p, "procurement.read", "You are not allowed to see this purchase order.",
                            action="procurement.orders.read", record_type="purchase_order", record_id=po["id"])
        po["lines"] = self.db.all(
            "SELECT l.id, l.item_id, i.sku, l.description, l.quantity, l.unit_price, l.amount, l.received_quantity "
            "FROM po_lines l LEFT JOIN catalog_items i ON i.id = l.item_id WHERE l.po_id = ? ORDER BY l.rowid",
            (po["id"],))
        po["deliveries"] = [self._delivery(d) for d in self.db.all(
            "SELECT v.*, s.name AS supplier, o.number AS po_number FROM deliveries v JOIN suppliers s "
            "ON s.id = v.supplier_id LEFT JOIN purchase_orders o ON o.id = v.po_id WHERE v.po_id = ? "
            "ORDER BY v.expected_date", (po["id"],))]
        po["approval"] = self.core.approvals.for_subject(p.company_id, "purchase_order", po["id"])
        po["transmission_note"] = None
        if po["status"] in ("issued", "partially_received", "received") and not po["simulated"]:
            po["transmission_note"] = (f"Transmitted through {po['transmitted_via']} (confirmed by the connector)."
                                       if po["transmitted_via"] else ISSUE_NOTE)
        return po

    def create_purchase_order(self, p: Principal, data: dict[str, Any], *, source: str | None = None) -> dict[str, Any]:
        """Create a draft purchase order. It commits nothing until it is submitted and approved."""
        self._require_buyer(p, "procurement.po.create")
        supplier = self.db.one("SELECT * FROM suppliers WHERE id = ? AND company_id = ?",
                               (data.get("supplier_id") or "", p.company_id))
        if supplier is None:
            raise Invalid("Unknown supplier.")
        lines = self._priced_lines(p.company_id, list(data.get("lines") or []))
        net = r2(sum(line["amount"] for line in lines))
        department_id = data.get("department_id") or p.department_id
        if department_id and not self.department_name(department_id):
            raise Invalid("Unknown department.")
        for key, table in (("quotation_id", "quotations"), ("requisition_id", "purchase_requisitions")):
            if data.get(key) and not self.db.scalar(f"SELECT 1 FROM {table} WHERE id = ? AND company_id = ?",
                                                    (data[key], p.company_id)):
                raise Invalid(f"Unknown {key.replace('_id', '')}.")
        today = self.today()
        expected = parse_date(data.get("expected_date")) or today + timedelta(
            days=int(data.get("delivery_days") or supplier["lead_time_days"] or 10))
        rate = self.db.scalar("SELECT vat_rate FROM companies WHERE id = ?", (p.company_id,), 22.0)
        title = str(data.get("title") or "").strip() or ", ".join(
            f"{line['description']} x {line['quantity']:g}" for line in lines)[:160]
        category = data.get("category") or self._category_of(p.company_id, lines) or supplier["category"]
        pid = new_id("po")
        now = self.now()
        with self.db.transaction():
            number = self.next_number(p.company_id, "PO")
            self.db.insert("purchase_orders", {
                "id": pid, "company_id": p.company_id, "number": number, "supplier_id": supplier["id"],
                "requisition_id": data.get("requisition_id"), "quotation_id": data.get("quotation_id"),
                "department_id": department_id, "title": title, "category": category,
                "order_date": today.isoformat(), "expected_date": expected.isoformat(), "status": "draft",
                "net": net, "vat": r2(net * rate / 100), "total": r2(net * (1 + rate / 100)),
                "payment_terms": data.get("payment_terms") or supplier["payment_terms"],
                "created_by": p.employee_id, "notes": data.get("notes"), "source": self.source_of(p, source),
                "created_at": now, "updated_at": now})
            self.db.insert_many("po_lines", [{"id": new_id("pol"), "company_id": p.company_id, "po_id": pid,
                                              "received_quantity": 0.0, **line} for line in lines])
            self.audit(p, "procurement.po.create", record_type="purchase_order", record_id=pid,
                       record_label=f"{number} {title}", detail=f"Draft for {supplier['name']}, net {fmt_eur(net)}")
        return self.get_purchase_order(p, pid)

    def _category_of(self, company_id: str, lines: list[dict[str, Any]]) -> str | None:
        for line in lines:
            if line.get("item_id"):
                return self.db.scalar("SELECT category FROM catalog_items WHERE id = ? AND company_id = ?",
                                      (line["item_id"], company_id))
        return None

    def update_purchase_order(self, p: Principal, po_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Edit a draft purchase order. The status is never editable: it changes only through the workflow."""
        self._require_buyer(p, "procurement.po.update")
        with self.db.transaction():
            po = self._po_row(p.company_id, po_id)
            if po["status"] != "draft":
                raise Conflict(f"{po['number']} is {po['status'].replace('_', ' ')}; only drafts can be edited.")
            updates: dict[str, Any] = {}
            for key in ("title", "notes", "payment_terms"):
                if changes.get(key) is not None:
                    updates[key] = changes[key]
            if changes.get("expected_date") is not None:
                parsed = parse_date(changes["expected_date"])
                if parsed is None:
                    raise Invalid("expected_date is not a valid date.")
                updates["expected_date"] = parsed.isoformat()
            if changes.get("lines"):
                lines = self._priced_lines(p.company_id, list(changes["lines"]))
                net = r2(sum(line["amount"] for line in lines))
                rate = self.db.scalar("SELECT vat_rate FROM companies WHERE id = ?", (p.company_id,), 22.0)
                self.db.execute("DELETE FROM po_lines WHERE po_id = ?", (po["id"],))
                self.db.insert_many("po_lines", [{"id": new_id("pol"), "company_id": p.company_id, "po_id": po["id"],
                                                  "received_quantity": 0.0, **line} for line in lines])
                updates.update({"net": net, "vat": r2(net * rate / 100), "total": r2(net * (1 + rate / 100))})
            updates["updated_at"] = self.now()
            self.db.update("purchase_orders", po["id"], updates)
            self.audit(p, "procurement.po.update", record_type="purchase_order", record_id=po["id"],
                       record_label=f"{po['number']} {po['title']}",
                       detail=f"Changed: {', '.join(sorted(k for k in updates if k != 'updated_at'))}")
        return self.get_purchase_order(p, po["id"])

    def submit_purchase_order(self, p: Principal, po_id: str) -> dict[str, Any]:
        """Submit a draft for approval. Every purchase order needs approval before it can be issued."""
        self._require_buyer(p, "procurement.po.submit")
        with self.db.transaction():
            po = self._po_row(p.company_id, po_id)
            if po["status"] != "draft":
                raise Conflict(f"{po['number']} is already {po['status'].replace('_', ' ')}.")
            if po["net"] <= 0:
                raise Conflict("A purchase order without value cannot be submitted.")
            self.db.update("purchase_orders", po["id"], {"status": "pending_approval", "updated_at": self.now()})
            request = self.core.approvals.submit(
                p, request_type="purchase_order", subject_type="purchase_order", subject_id=po["id"],
                title=f"{po['number']} {po['title']}", amount=po["net"], department_id=po["department_id"],
                requester_id=p.employee_id or po["created_by"])
            self.db.update("purchase_orders", po["id"], {"approval_request_id": request["id"]})
            self.emit(p, "purchase_order.submitted", {"purchase_order_id": po["id"], "number": po["number"],
                                                      "net": po["net"], "supplier": po["supplier"]})
        fresh = self.get_purchase_order(p, po["id"])
        if request["status"] == "approved":
            return outcome("auto_approved", f"{po['number']} was approved automatically under the rule: "
                                            f"{request['policy_rule']}. It has not been issued to the supplier.",
                           "purchase_order", fresh, request)
        return outcome("submitted_for_approval",
                       f"{po['number']} for {po['supplier']} (net {fmt_eur(po['net'])}) is awaiting approval: "
                       f"{waiting_text(request)}. It has not been issued to the supplier.", "purchase_order", fresh,
                       request)

    def _po_decided(self, request: dict[str, Any], result: str, p: Principal) -> None:
        status = {"approved": "approved", "rejected": "rejected"}.get(result, "draft")
        self.db.update("purchase_orders", request["subject_id"], {"status": status, "updated_at": self.now()})
        if result == "approved":
            po = self._po_row(request["company_id"], request["subject_id"])
            self.emit(p, "purchase_order.approved", {"purchase_order_id": po["id"], "number": po["number"],
                                                     "net": po["net"], "supplier": po["supplier"]})

    def issue_purchase_order(self, p: Principal, po_id: str) -> dict[str, Any]:
        """Issue an approved purchase order. This records the issue; it does not claim a transmission."""
        self.require(p, "procurement.manage", action="procurement.po.issue", what="issue purchase orders")
        with self.db.transaction():
            po = self._po_row(p.company_id, po_id)
            label = f"{po['number']} {po['title']}"
            if po["status"] != "approved" or not self.core.approvals.is_approved(p.company_id, "purchase_order",
                                                                                 po["id"]):
                state, record_id = po["status"], po["id"]
                self.db.after_rollback(lambda: self.audit(
                    p, "procurement.po.issue", record_type="purchase_order", record_id=record_id,
                    record_label=label, result="failed", approval_status=state,
                    detail="Refused: the purchase order is not approved."))
                raise Conflict(f"{po['number']} is {po['status'].replace('_', ' ')}. Only a purchase order with a "
                               "fully approved approval request can be issued.")
            now = self.now()
            self.db.update("purchase_orders", po["id"], {"status": "issued", "issued_at": now, "updated_at": now})
            if not self.db.scalar("SELECT 1 FROM deliveries WHERE po_id = ?", (po["id"],)):
                self.db.insert("deliveries", {
                    "id": new_id("dlv"), "company_id": p.company_id, "number": self.next_number(p.company_id, "DEL"),
                    "po_id": po["id"], "supplier_id": po["supplier_id"], "description": po["title"],
                    "expected_date": po["expected_date"] or (self.today() + timedelta(days=10)).isoformat(),
                    "status": "scheduled", "source": self.source_of(p), "created_at": now})
            self.audit(p, "procurement.po.issue", record_type="purchase_order", record_id=po["id"],
                       record_label=label, approval_status="approved", detail=ISSUE_NOTE)
            self.emit(p, "purchase_order.issued", {"purchase_order_id": po["id"], "number": po["number"],
                                                   "supplier": po["supplier"], "net": po["net"],
                                                   "expected_date": po["expected_date"]})
        fresh = self.get_purchase_order(p, po["id"])
        return outcome("executed", f"{po['number']} is recorded as issued. {ISSUE_NOTE}", "purchase_order", fresh,
                       fresh["approval"])

    def mark_transmitted(self, company_id: str, po_id: str, connector: str) -> None:
        """Called by the webhook service only after the target confirmed the ``purchase_order.issued`` event."""
        self.db.execute("UPDATE purchase_orders SET transmitted_via = ? WHERE id = ? AND company_id = ? "
                        "AND status IN ('issued', 'partially_received', 'received')", (connector, po_id, company_id))

    def cancel_purchase_order(self, p: Principal, po_id: str) -> dict[str, Any]:
        self._require_buyer(p, "procurement.po.cancel")
        with self.db.transaction():
            po = self._po_row(p.company_id, po_id)
            if po["status"] not in ("draft", "approved"):
                raise Conflict(f"{po['number']} is {po['status'].replace('_', ' ')}; it cannot be cancelled here. "
                               "A pending order is withdrawn through its approval request.")
            self.db.update("purchase_orders", po["id"], {"status": "cancelled", "updated_at": self.now()})
            self.audit(p, "procurement.po.cancel", record_type="purchase_order", record_id=po["id"],
                       record_label=f"{po['number']} {po['title']}")
        return self.get_purchase_order(p, po["id"])

    def order_from_quotation(self, p: Principal, quotation_id: str, *, quantity: float | None = None,
                             department_id: str | None = None, submit: bool = False) -> dict[str, Any]:
        """Draft (and optionally submit) a purchase order from a quotation's lines and terms."""
        self._require_buyer(p, "procurement.po.create")
        quote = self.get_quotation(p, quotation_id)
        if not quote["valid"]:
            raise Conflict(f"{quote['number']} is no longer valid (valid until {quote['valid_until']}).")
        lines = [{"item_id": line["item_id"], "description": line["description"],
                  "quantity": quantity if quantity and len(quote["lines"]) == 1 else line["quantity"],
                  "unit_price": line["unit_price"]} for line in quote["lines"]]
        with self.db.transaction():
            po = self.create_purchase_order(p, {
                "supplier_id": quote["supplier_id"], "lines": lines, "quotation_id": quote["id"],
                "department_id": department_id, "delivery_days": quote["delivery_days"],
                "payment_terms": quote["payment_terms"]})
            if submit:
                return self.submit_purchase_order(p, po["id"])
        return outcome("drafted", f"{po['number']} was drafted from {quote['number']}. It commits nothing until it "
                                  "is submitted and approved.", "purchase_order", po)

    def order_from_requisition(self, p: Principal, requisition_id: str, supplier_id: str,
                               quotation_id: str | None = None) -> dict[str, Any]:
        """Turn an approved requisition into a draft purchase order."""
        self._require_buyer(p, "procurement.po.create")
        with self.db.transaction():
            req = self.get_requisition(p, requisition_id)
            if req["status"] != "approved":
                raise Conflict(f"{req['number']} is {req['status'].replace('_', ' ')}; only an approved requisition "
                               "can be ordered.")
            prices: dict[str, float] = {}
            if quotation_id:
                for line in self.get_quotation(p, quotation_id)["lines"]:
                    if line["item_id"]:
                        prices[line["item_id"]] = line["unit_price"]
            lines = [{"item_id": line["item_id"], "description": line["description"], "quantity": line["quantity"],
                      "unit_price": prices.get(line["item_id"] or "", line["unit_price"])} for line in req["lines"]]
            po = self.create_purchase_order(p, {
                "supplier_id": supplier_id, "lines": lines, "requisition_id": req["id"],
                "quotation_id": quotation_id, "department_id": req["department_id"], "title": req["title"]})
            self.db.update("purchase_requisitions", req["id"], {"status": "converted", "po_id": po["id"],
                                                                "updated_at": self.now()})
        return outcome("drafted", f"{po['number']} was drafted from {req['number']}. Submit it for approval to "
                                  "continue.", "purchase_order", po)

    # ------------------------------------------------------------------ deliveries
    def _delivery(self, row: dict[str, Any]) -> dict[str, Any]:
        today = self.today()
        expected = date.fromisoformat(row["expected_date"])
        if row["actual_date"]:
            late = (date.fromisoformat(row["actual_date"]) - expected).days
            row["state"] = "delivered_late" if late > 0 else "delivered"
            row["days_late"] = max(late, 0)
        else:
            late = (today - expected).days
            row["state"] = "overdue" if late > 0 else row["status"]
            row["days_late"] = max(late, 0)
        row["quality_ok"] = None if row["quality_ok"] is None else bool(row["quality_ok"])
        row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        return row

    def list_deliveries(self, p: Principal, *, state: str | None = None, supplier_id: str | None = None,
                        po_id: str | None = None, period: str | None = None, sort: str | None = None,
                        order: str | None = None, page: int = 1, page_size: int = 50) -> dict[str, Any]:
        """Deliveries with a computed state: scheduled, in_transit, overdue, delivered or delivered_late."""
        self._require_read(p, "procurement.deliveries.read", "deliveries")
        today = self.today().isoformat()
        where = ["v.company_id = ?"]
        params: list[Any] = [p.company_id]
        if state == "overdue":
            where.append("v.actual_date IS NULL AND v.expected_date < ?")
            params.append(today)
        elif state == "delivered_late":
            where.append("v.actual_date > v.expected_date")
        elif state == "delivered":
            where.append("v.actual_date IS NOT NULL AND v.actual_date <= v.expected_date")
        elif state == "open":
            where.append("v.actual_date IS NULL")
        elif state:
            raise Invalid("state must be 'overdue', 'delivered', 'delivered_late' or 'open'.")
        for clause, value in (("v.supplier_id = ?", supplier_id), ("v.po_id = ?", po_id)):
            if value:
                where.append(clause)
                params.append(value)
        if period:
            window = self.period(period)
            where.append("v.expected_date BETWEEN ? AND ?")
            params.extend([window.start.isoformat(), window.end.isoformat()])
        result = self.page(
            "SELECT v.*, s.name AS supplier, o.number AS po_number",
            "FROM deliveries v JOIN suppliers s ON s.id = v.supplier_id LEFT JOIN purchase_orders o "
            "ON o.id = v.po_id WHERE " + " AND ".join(where), params, sort=sort, order=order, page=page,
            page_size=page_size, default_sort="expected_date",
            sortable={"expected_date": "v.expected_date", "supplier": "s.name", "actual_date": "v.actual_date",
                      "number": "v.number"})
        result["items"] = [self._delivery(r) for r in result["items"]]
        return result

    def receive_delivery(self, p: Principal, delivery_id: str, *, actual_date: str | None = None,
                         quality_ok: bool = True, note: str | None = None) -> dict[str, Any]:
        """Record that a delivery arrived; the purchase order becomes partially received or received."""
        self.require(p, "procurement.manage", action="procurement.delivery.receive", what="record deliveries")
        with self.db.transaction():
            row = self.db.one("SELECT * FROM deliveries WHERE (id = ? OR number = ?) AND company_id = ?",
                              (delivery_id, delivery_id.upper(), p.company_id))
            if row is None:
                raise NotFound("Delivery")
            if row["actual_date"]:
                raise Conflict(f"{row['number']} was already received on {row['actual_date']}.")
            arrived = parse_date(actual_date) or self.today()
            if arrived > self.today():
                raise Invalid("The delivery date cannot be in the future.")
            self.db.update("deliveries", row["id"], {"actual_date": arrived.isoformat(), "status": "delivered",
                                                     "quality_ok": 1 if quality_ok else 0,
                                                     "note": note or row["note"]})
            if row["po_id"]:
                po = self._po_row(p.company_id, row["po_id"])
                if po["status"] in ("issued", "partially_received"):
                    left = int(self.db.scalar("SELECT COUNT(*) FROM deliveries WHERE po_id = ? "
                                              "AND actual_date IS NULL", (po["id"],), 0))
                    status = "partially_received" if left else "received"
                    self.db.update("purchase_orders", po["id"], {"status": status, "updated_at": self.now()})
                    if not left:
                        self.db.execute("UPDATE po_lines SET received_quantity = quantity WHERE po_id = ?",
                                        (po["id"],))
            self.audit(p, "procurement.delivery.receive", record_type="delivery", record_id=row["id"],
                       record_label=f"{row['number']} {row['description'] or ''}".strip(),
                       detail=f"Received {arrived.isoformat()}, quality {'ok' if quality_ok else 'not ok'}.")
        fresh = self.db.one(
            "SELECT v.*, s.name AS supplier, o.number AS po_number FROM deliveries v JOIN suppliers s "
            "ON s.id = v.supplier_id LEFT JOIN purchase_orders o ON o.id = v.po_id WHERE v.id = ?", (row["id"],))
        return self._delivery(fresh or {})

    # ------------------------------------------------------------------ spend
    def spend_between(self, company_id: str, start: date, end: date) -> float:
        """Committed procurement spend: net value of approved, issued and received purchase orders by order date."""
        return r2(self.db.scalar(
            "SELECT COALESCE(SUM(net), 0) FROM purchase_orders WHERE company_id = ? AND order_date BETWEEN ? AND ? "
            f"AND status IN ({', '.join(repr(s) for s in SPEND_STATUSES)})",
            (company_id, start.isoformat(), end.isoformat()), 0))

    def spend_analysis(self, p: Principal, period: str | None = None) -> dict[str, Any]:
        self._require_read(p, "procurement.spend.read", "procurement spend")
        window = self.period(period)
        statuses = ", ".join(repr(s) for s in SPEND_STATUSES)
        args = (p.company_id, window.start.isoformat(), window.end.isoformat())
        base = (f"FROM purchase_orders o WHERE o.company_id = ? AND o.order_date BETWEEN ? AND ? "
                f"AND o.status IN ({statuses})")
        current = self.spend_between(p.company_id, window.start, window.end)
        previous = self.spend_between(p.company_id, window.prev_start, window.prev_end)
        by_category = self.db.all(f"SELECT COALESCE(o.category, 'other') AS category, COUNT(*) AS orders, "
                                  f"ROUND(SUM(o.net), 2) AS spend {base} GROUP BY 1 ORDER BY spend DESC", args)
        by_supplier = self.db.all(
            "SELECT o.supplier_id, s.name AS supplier, COUNT(*) AS orders, ROUND(SUM(o.net), 2) AS spend "
            f"FROM purchase_orders o JOIN suppliers s ON s.id = o.supplier_id WHERE o.company_id = ? "
            f"AND o.order_date BETWEEN ? AND ? AND o.status IN ({statuses}) GROUP BY o.supplier_id, s.name "
            "ORDER BY spend DESC LIMIT 10", args)
        by_department = self.db.all(
            "SELECT d.name AS department, COUNT(*) AS orders, ROUND(SUM(o.net), 2) AS spend FROM purchase_orders o "
            "LEFT JOIN departments d ON d.id = o.department_id WHERE o.company_id = ? AND o.order_date BETWEEN ? "
            f"AND ? AND o.status IN ({statuses}) GROUP BY d.name ORDER BY spend DESC", args)
        today = self.today()
        first = add_months(month_start(today), -11)
        found = {r["month"]: r["spend"] for r in self.db.all(
            "SELECT substr(order_date, 1, 7) AS month, ROUND(SUM(net), 2) AS spend FROM purchase_orders "
            f"WHERE company_id = ? AND order_date >= ? AND order_date <= ? AND status IN ({statuses}) GROUP BY 1",
            (p.company_id, first.isoformat(), today.isoformat()))}
        monthly = []
        for i in range(12):
            start = add_months(first, i)
            key = start.strftime("%Y-%m")
            monthly.append({"month": key, "label": f"{MONTHS[start.month - 1][:3]} {start.year}",
                            "spend": r2(found.get(key, 0.0))})
        return {"period": window.as_dict(), "spend": current, "previous_spend": previous,
                "change_pct": pct_change(current, previous),
                "orders": int(self.db.scalar(f"SELECT COUNT(*) {base}", args, 0)), "by_category": by_category,
                "by_supplier": by_supplier, "by_department": by_department, "monthly": monthly,
                "note": "Committed spend: net value of approved, issued and received purchase orders by order date."}

    def overview(self, p: Principal) -> dict[str, Any]:
        """Counts for the procurement landing page."""
        self._require_read(p, "procurement.overview.read", "procurement")
        today = self.today().isoformat()
        statuses = {r["status"]: r for r in self.db.all(
            "SELECT status, COUNT(*) AS count, ROUND(SUM(net), 2) AS net FROM purchase_orders WHERE company_id = ? "
            "GROUP BY status", (p.company_id,))}
        requisitions = {r["status"]: r["count"] for r in self.db.all(
            "SELECT status, COUNT(*) AS count FROM purchase_requisitions WHERE company_id = ? GROUP BY status",
            (p.company_id,))}
        spend = self.spend_analysis(p, "this_quarter")
        expiring = self.db.all(
            "SELECT id, name, contract_end_date FROM suppliers WHERE company_id = ? AND contract_end_date IS NOT NULL "
            "AND contract_end_date BETWEEN ? AND ? ORDER BY contract_end_date",
            (p.company_id, today, (self.today() + timedelta(days=60)).isoformat()))
        for row in expiring:
            row["days_left"] = (date.fromisoformat(row["contract_end_date"]) - self.today()).days
        return {"purchase_orders": [{"status": s, "count": statuses.get(s, {}).get("count", 0),
                                     "net": r2(statuses.get(s, {}).get("net"))} for s in PO_STATUSES],
                "open_purchase_orders": sum(statuses.get(s, {}).get("count", 0) for s in PO_OPEN),
                "requisitions": [{"status": s, "count": requisitions.get(s, 0)} for s in REQUISITION_STATUSES],
                "overdue_deliveries": int(self.db.scalar(
                    "SELECT COUNT(*) FROM deliveries WHERE company_id = ? AND actual_date IS NULL "
                    "AND expected_date < ?", (p.company_id, today), 0)),
                "suppliers": int(self.db.scalar("SELECT COUNT(*) FROM suppliers WHERE company_id = ?",
                                                (p.company_id,), 0)),
                "spend": {k: spend[k] for k in ("period", "spend", "previous_spend", "change_pct")},
                "contracts_expiring": expiring}
