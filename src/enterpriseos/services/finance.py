"""Finance: invoices, payments, expenses, budgets, the ledger and financial reporting.

Every figure is computed on read from the tables (the ledger for profit and loss; invoices and expenses for budget
versus actual), so a changed record changes every dashboard and report at once. Outgoing payments, budget changes
and expenses above the policy limit go through the approval service; nothing here can approve them.
Recording a payment is an internal record only: no bank transfer is executed.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..errors import Conflict, Invalid, NotFound
from ..permissions import Principal
from ..util import (
    MONTHS,
    add_months,
    fmt_eur,
    month_start,
    new_id,
    parse_date,
    quarter_end,
    quarter_of,
    quarter_start,
    r2,
)
from . import ledger
from .base import Service, like

OUTSTANDING = ("sent", "partially_paid")
INVOICE_STATUSES = ("draft", "sent", "partially_paid", "paid", "overdue", "void", "outstanding")
EXPENSE_STATUSES = ("draft", "submitted", "approved", "rejected", "reimbursed")
AGEING_BUCKETS = [("not_due", "Not yet due"), ("1_30", "1-30 days"), ("31_60", "31-60 days"),
                  ("61_90", "61-90 days"), ("over_90", "Over 90 days")]
PAYMENT_NOTE = "Internal record only: no bank transfer is executed."


def outcome(kind: str, message: str, record_type: str, record: dict[str, Any] | None,
            approval: dict[str, Any] | None = None) -> dict[str, Any]:
    """The common result of a write that may need approval (``executed``, ``auto_approved``,
    ``submitted_for_approval`` or ``drafted``)."""
    return {"outcome": kind, "message": message, "record_type": record_type, "record": record, "approval": approval}


def waiting_text(approval: dict[str, Any]) -> str:
    people = ", ".join(approval.get("waiting_for") or []) or "an approver"
    return f"{approval['number']} is waiting for {approval.get('waiting_for_role') or 'approval'} ({people})"


class FinanceService(Service):
    module = "finance"

    def __init__(self, core: Any) -> None:
        super().__init__(core)
        core.approvals.register("expense", self._expense_decided)
        core.approvals.register("budget", self._budget_decided)
        core.approvals.register("payment", self._payment_decided)
        core.approvals.register("invoice", self._posting_decided)

    # ------------------------------------------------------------------ ledger plumbing
    def post(self, company_id: str, when: str, lines: list[ledger.Line], memo: str, source_type: str,
             source_id: str, department_id: str | None, source: str = "manual") -> None:
        """Post one balanced journal entry."""
        if not ledger.balanced(lines):
            raise Invalid("The journal entry does not balance.")
        journal = new_id("jrn")
        now = self.now()
        self.db.insert_many("ledger_entries", [
            {"company_id": company_id, "journal_id": journal, "date": when, "account_code": account, "debit": debit,
             "credit": credit, "memo": memo, "source_type": source_type, "source_id": source_id,
             "department_id": department_id, "source": source, "created_at": now}
            for account, debit, credit in lines])

    def pnl(self, company_id: str, start: date, end: date) -> dict[str, Any]:
        """Profit and loss for a window, from the ledger. No permission check: callers decide who may see it."""
        rows = self.db.all(
            "SELECT l.account_code AS code, a.name, a.type, SUM(l.debit) AS debit, SUM(l.credit) AS credit "
            "FROM ledger_entries l JOIN accounts a ON a.company_id = l.company_id AND a.code = l.account_code "
            "WHERE l.company_id = ? AND l.date BETWEEN ? AND ? AND a.type IN ('revenue', 'expense') "
            "GROUP BY l.account_code, a.name, a.type ORDER BY l.account_code",
            (company_id, start.isoformat(), end.isoformat()))
        revenue = expenses = 0.0
        accounts = []
        for row in rows:
            amount = r2(row["credit"] - row["debit"]) if row["type"] == "revenue" else r2(row["debit"] - row["credit"])
            if row["type"] == "revenue":
                revenue += amount
            else:
                expenses += amount
            accounts.append({"code": row["code"], "name": row["name"], "type": row["type"], "amount": amount})
        revenue, expenses = r2(revenue), r2(expenses)
        net = r2(revenue - expenses)
        return {"revenue": revenue, "expenses": expenses, "net_profit": net,
                "margin_pct": round(net / revenue * 100, 1) if revenue else None, "accounts": accounts}

    def monthly_series(self, company_id: str, months: int = 12) -> list[dict[str, Any]]:
        """Revenue and expenses per calendar month, ending with the current (partial) month."""
        today = self.today()
        first = add_months(month_start(today), -(months - 1))
        rows = self.db.all(
            "SELECT substr(l.date, 1, 7) AS month, a.type, SUM(l.credit - l.debit) AS net FROM ledger_entries l "
            "JOIN accounts a ON a.company_id = l.company_id AND a.code = l.account_code "
            "WHERE l.company_id = ? AND l.date >= ? AND l.date <= ? AND a.type IN ('revenue', 'expense') "
            "GROUP BY month, a.type", (company_id, first.isoformat(), today.isoformat()))
        found: dict[str, dict[str, float]] = {}
        for row in rows:
            found.setdefault(row["month"], {})[row["type"]] = row["net"]
        series = []
        for i in range(months):
            start = add_months(first, i)
            key = start.strftime("%Y-%m")
            revenue = r2(found.get(key, {}).get("revenue", 0.0))
            expenses = r2(-found.get(key, {}).get("expense", 0.0))
            series.append({"month": key, "label": f"{MONTHS[start.month - 1][:3]} {start.year}", "revenue": revenue,
                           "expenses": expenses, "net_profit": r2(revenue - expenses),
                           "partial": key == today.strftime("%Y-%m")})
        return series

    # ------------------------------------------------------------------ invoices: reading
    def _invoice_scope(self, p: Principal, action: str = "finance.invoices.read") -> str:
        if p.can("finance.read") or p.can("automation.finance"):
            return "1 = 1"
        if p.can("finance.ap_po.read"):
            return "(i.type = 'AP' AND i.po_id IS NOT NULL)"
        raise self.deny(p, "finance.read", "You are not allowed to see invoices.", action=action)

    def _invoice(self, row: dict[str, Any]) -> dict[str, Any]:
        today = self.today()
        base = row["status"]
        overdue = base in OUTSTANDING and row["due_date"] < today.isoformat()
        row["base_status"] = base
        row["status"] = "overdue" if overdue else base
        row["balance"] = r2(row["total"] - row["paid_amount"]) if base in OUTSTANDING or base == "draft" else 0.0
        row["days_overdue"] = (today - date.fromisoformat(row["due_date"])).days if overdue else 0
        row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        return row

    def _status_clause(self, status: str) -> tuple[str, list[Any]]:
        today = self.today().isoformat()
        if status == "overdue":
            return "i.status IN ('sent', 'partially_paid') AND i.due_date < ?", [today]
        if status == "outstanding":
            return "i.status IN ('sent', 'partially_paid')", []
        if status in ("sent", "partially_paid"):
            return "i.status = ? AND i.due_date >= ?", [status, today]
        if status in ("draft", "paid", "void"):
            return "i.status = ?", [status]
        raise Invalid(f"status must be one of: {', '.join(INVOICE_STATUSES)}.")

    def list_invoices(self, p: Principal, *, type: str | None = None, status: str | None = None,
                      customer_id: str | None = None, supplier_id: str | None = None,
                      department_id: str | None = None, period: str | None = None, date_from: str | None = None,
                      date_to: str | None = None, due_from: str | None = None, due_to: str | None = None,
                      q: str | None = None, source: str | None = None, po_linked: bool | None = None,
                      sort: str | None = None, order: str | None = None, page: int = 1,
                      page_size: int = 50) -> dict[str, Any]:
        where = [f"i.company_id = ? AND {self._invoice_scope(p)}"]
        params: list[Any] = [p.company_id]
        if type:
            if type.upper() not in ("AR", "AP"):
                raise Invalid("type must be 'AR' (receivable) or 'AP' (payable).")
            where.append("i.type = ?")
            params.append(type.upper())
        if status:
            clause, extra = self._status_clause(status)
            where.append(clause)
            params.extend(extra)
        for column, value in (("customer_id", customer_id), ("supplier_id", supplier_id),
                              ("department_id", department_id)):
            if value:
                where.append(f"i.{column} = ?")
                params.append(value)
        if period:
            window = self.period(period)
            date_from, date_to = window.start.isoformat(), window.end.isoformat()
        for column, op, value in (("issue_date", ">=", date_from), ("issue_date", "<=", date_to),
                                  ("due_date", ">=", due_from), ("due_date", "<=", due_to)):
            if value:
                where.append(f"i.{column} {op} ?")
                params.append(value)
        if q:
            where.append("(i.number LIKE ? ESCAPE '\\' OR i.counterparty LIKE ? ESCAPE '\\' "
                         "OR i.description LIKE ? ESCAPE '\\')")
            params.extend([like(q)] * 3)
        if source:
            where.append("i.source LIKE ?")
            params.append(source + "%")
        if po_linked is not None:
            where.append("i.po_id IS NOT NULL" if po_linked else "i.po_id IS NULL")
        sql_from = ("FROM invoices i LEFT JOIN departments d ON d.id = i.department_id "
                    "LEFT JOIN purchase_orders po ON po.id = i.po_id WHERE " + " AND ".join(where))
        result = self.page(
            "SELECT i.*, d.name AS department, po.number AS po_number", sql_from, params, sort=sort, order=order,
            page=page, page_size=page_size, default_sort="issue_date",
            sortable={"issue_date": "i.issue_date", "due_date": "i.due_date", "number": "i.number",
                      "counterparty": "i.counterparty", "total": "i.total", "net": "i.net", "status": "i.status",
                      "balance": "(i.total - i.paid_amount)", "type": "i.type"})
        result["items"] = [self._invoice(r) for r in result["items"]]
        sums = self.db.one(
            "SELECT COALESCE(SUM(i.net), 0) AS net, COALESCE(SUM(i.total), 0) AS total, "
            "COALESCE(SUM(CASE WHEN i.status IN ('sent', 'partially_paid') THEN i.total - i.paid_amount ELSE 0 END), "
            f"0) AS balance {sql_from}", params) or {}
        result["totals"] = {k: r2(sums.get(k)) for k in ("net", "total", "balance")}
        return result

    def get_invoice(self, p: Principal, invoice_id: str) -> dict[str, Any]:
        scope = self._invoice_scope(p)
        row = self.db.one(
            "SELECT i.*, d.name AS department, po.number AS po_number FROM invoices i "
            "LEFT JOIN departments d ON d.id = i.department_id LEFT JOIN purchase_orders po ON po.id = i.po_id "
            f"WHERE (i.id = ? OR i.number = ?) AND i.company_id = ? AND {scope}",
            (invoice_id, invoice_id, p.company_id))
        if row is None:
            if self.db.scalar("SELECT 1 FROM invoices WHERE (id = ? OR number = ?) AND company_id = ?",
                              (invoice_id, invoice_id, p.company_id)):
                raise self.deny(p, "finance.read", "You are not allowed to see this invoice.",
                                action="finance.invoices.read", record_type="invoice", record_id=invoice_id)
            raise NotFound("Invoice")
        invoice = self._invoice(row)
        invoice["lines"] = self.db.all("SELECT id, description, quantity, unit_price, amount FROM invoice_lines "
                                       "WHERE invoice_id = ? ORDER BY rowid", (invoice["id"],))
        invoice["payments"] = self.db.all(
            "SELECT id, date, amount, direction, method, reference, approval_request_id, source, created_at "
            "FROM payments WHERE invoice_id = ? ORDER BY date, rowid", (invoice["id"],))
        pending = self.db.all(
            "SELECT id, number, amount, submitted_at FROM approval_requests WHERE company_id = ? "
            "AND request_type = 'payment' AND subject_id = ? AND status = 'pending'", (p.company_id, invoice["id"]))
        invoice["pending_payment_requests"] = pending
        invoice["payment_note"] = PAYMENT_NOTE
        return invoice

    # ------------------------------------------------------------------ invoices: writing
    def _counterparty(self, company_id: str, kind: str, data: dict[str, Any]) -> tuple[str | None, str | None, str]:
        """Resolve the customer (AR) or supplier (AP) from an id or a name; returns (customer, supplier, name)."""
        table, key = ("customers", "customer_id") if kind == "AR" else ("suppliers", "supplier_id")
        row = None
        if data.get(key):
            row = self.db.one(f"SELECT id, name FROM {table} WHERE id = ? AND company_id = ?",
                              (data[key], company_id))
            if row is None:
                raise Invalid(f"Unknown {key.replace('_id', '')} '{data[key]}'.")
        name = str(data.get("counterparty") or "").strip()
        if row is None and name:
            row = self.db.one(f"SELECT id, name FROM {table} WHERE company_id = ? AND lower(name) = lower(?)",
                              (company_id, name))
        if row is None and not name:
            raise Invalid("Name the customer (for a receivable) or the supplier (for a payable).")
        cid = row["id"] if row else None
        return (cid, None, row["name"] if row else name) if kind == "AR" else (None, cid, row["name"] if row else name)

    def create_invoice(self, p: Principal, data: dict[str, Any], *, source: str | None = None) -> dict[str, Any]:
        """Create an invoice. ``status`` is ``draft`` (default) or ``sent``; ``sent`` posts it to the ledger.

        The integration identity (inbound webhooks) may only create drafts.
        """
        intake = p.can("automation.intake") and not p.can("finance.manage")
        if not intake:
            self.require(p, "finance.manage", action="finance.invoice.create", what="create invoices")
        kind = str(data.get("type") or "").upper()
        if kind not in ("AR", "AP"):
            raise Invalid("type must be 'AR' (receivable) or 'AP' (payable).")
        status = "draft" if intake else str(data.get("status") or "draft")
        if status not in ("draft", "sent"):
            raise Invalid("A new invoice can be saved as 'draft' or 'sent'.")
        customer_id, supplier_id, name = self._counterparty(p.company_id, kind, data)
        issue = parse_date(data.get("issue_date")) or self.today()
        terms = data.get("payment_terms_days")
        due = parse_date(data.get("due_date"))
        if due is None:
            due = issue + timedelta(days=int(terms) if terms not in (None, "") else 30)
        if due < issue:
            raise Invalid("The due date cannot be before the issue date.")
        lines = [dict(line) for line in (data.get("lines") or [])]
        if not lines:
            net_value = data.get("net")
            if net_value in (None, ""):
                raise Invalid("Give the invoice at least one line or a net amount.")
            lines = [{"description": data.get("description") or "Invoice amount", "quantity": 1,
                      "unit_price": net_value}]
        clean = []
        for line in lines:
            quantity = float(line.get("quantity") or 1)
            price = float(line.get("unit_price") or 0)
            if quantity <= 0 or price < 0:
                raise Invalid("Invoice lines need a positive quantity and a price that is not negative.")
            clean.append({"description": str(line.get("description") or "Item")[:300], "quantity": quantity,
                          "unit_price": r2(price), "amount": r2(quantity * price)})
        net = r2(sum(line["amount"] for line in clean))
        if net <= 0:
            raise Invalid("The invoice amount must be greater than zero.")
        rate = data.get("vat_rate")
        if rate in (None, ""):
            rate = self.db.scalar("SELECT vat_rate FROM companies WHERE id = ?", (p.company_id,), 22.0)
        vat = r2(data["vat"]) if data.get("vat") not in (None, "") else r2(net * float(rate) / 100)
        category = data.get("category") or ("services" if kind == "AR" else "other")
        allowed = ledger.REVENUE_CATEGORIES if kind == "AR" else ledger.EXPENSE_CATEGORIES
        if category not in allowed:
            raise Invalid(f"category must be one of: {', '.join(allowed)}.")
        department_id = data.get("department_id")
        if department_id and not self.department_name(department_id):
            raise Invalid("Unknown department.")
        po_id = data.get("po_id")
        if po_id and not self.db.scalar("SELECT 1 FROM purchase_orders WHERE id = ? AND company_id = ?",
                                        (po_id, p.company_id)):
            raise Invalid("Unknown purchase order.")
        number = str(data.get("number") or "").strip()
        iid = new_id("inv")
        now = self.now()
        with self.db.transaction():
            if not number:
                number = self.next_number(p.company_id, "INV" if kind == "AR" else "BILL", year=issue.year)
            if self.db.scalar("SELECT 1 FROM invoices WHERE company_id = ? AND type = ? AND number = ? "
                              "AND COALESCE(supplier_id, customer_id, counterparty) = ?",
                              (p.company_id, kind, number, supplier_id or customer_id or name)):
                raise Conflict(f"An invoice {number} from {name} already exists.")
            row = {"id": iid, "company_id": p.company_id, "type": kind, "number": number, "customer_id": customer_id,
                   "supplier_id": supplier_id, "counterparty": name, "issue_date": issue.isoformat(),
                   "due_date": due.isoformat(), "net": net, "vat": vat, "total": r2(net + vat), "paid_amount": 0.0,
                   "status": status, "po_id": po_id, "department_id": department_id, "category": category,
                   "description": (data.get("description") or clean[0]["description"])[:300],
                   "payment_terms": f"Net {(due - issue).days}", "document_id": data.get("document_id"),
                   "created_by": p.user_id, "source": self.source_of(p, source), "created_at": now, "updated_at": now}
            self.db.insert("invoices", row)
            self.db.insert_many("invoice_lines", [{"id": new_id("inl"), "company_id": p.company_id, "invoice_id": iid,
                                                   **line} for line in clean])
            if status == "sent":
                self._post_invoice(row)
            self.audit(p, "finance.invoice.create", record_type="invoice", record_id=iid,
                       record_label=f"{number} {name}", detail=f"{kind} invoice {fmt_eur(row['total'])}, {status}")
            self.emit(p, "invoice.created", {"invoice_id": iid, "number": number, "type": kind, "status": status,
                                             "counterparty": name, "total": row["total"], "source": row["source"]})
        return self._lookup(p.company_id, iid)

    def _lookup(self, company_id: str, invoice_id: str) -> dict[str, Any]:
        row = self.db.one(
            "SELECT i.*, d.name AS department, po.number AS po_number FROM invoices i "
            "LEFT JOIN departments d ON d.id = i.department_id LEFT JOIN purchase_orders po ON po.id = i.po_id "
            "WHERE (i.id = ? OR i.number = ?) AND i.company_id = ?", (invoice_id, invoice_id, company_id))
        if row is None:
            raise NotFound("Invoice")
        invoice = self._invoice(row)
        invoice["lines"] = self.db.all("SELECT id, description, quantity, unit_price, amount FROM invoice_lines "
                                       "WHERE invoice_id = ? ORDER BY rowid", (invoice["id"],))
        return invoice

    def _post_invoice(self, row: dict[str, Any]) -> None:
        self.post(row["company_id"], row["issue_date"], ledger.invoice_lines(row),
                  f"{row['type']} invoice {row['number']} {row['counterparty']}", "invoice", row["id"],
                  row["department_id"], row["source"])

    def update_invoice(self, p: Principal, invoice_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Edit a draft invoice (posted invoices are immutable; void and re-issue instead)."""
        self.require(p, "finance.manage", action="finance.invoice.update", what="change invoices")
        with self.db.transaction():
            invoice = self._lookup(p.company_id, invoice_id)
            if invoice["base_status"] != "draft":
                raise Conflict(f"{invoice['number']} is {invoice['status']}; only drafts can be edited.")
            updates: dict[str, Any] = {}
            for key in ("description", "category", "department_id", "number"):
                if changes.get(key) is not None:
                    updates[key] = changes[key]
            for key in ("issue_date", "due_date"):
                if changes.get(key) is not None:
                    parsed = parse_date(changes[key])
                    if parsed is None:
                        raise Invalid(f"{key} is not a valid date.")
                    updates[key] = parsed.isoformat()
            if changes.get("lines"):
                clean = []
                for line in changes["lines"]:
                    quantity, price = float(line.get("quantity") or 1), float(line.get("unit_price") or 0)
                    if quantity <= 0 or price < 0:
                        raise Invalid("Invoice lines need a positive quantity and a price that is not negative.")
                    clean.append({"id": new_id("inl"), "company_id": p.company_id, "invoice_id": invoice["id"],
                                  "description": str(line.get("description") or "Item")[:300], "quantity": quantity,
                                  "unit_price": r2(price), "amount": r2(quantity * price)})
                net = r2(sum(line["amount"] for line in clean))
                rate = r2(invoice["vat"] / invoice["net"] * 100) if invoice["net"] else 22.0
                self.db.execute("DELETE FROM invoice_lines WHERE invoice_id = ?", (invoice["id"],))
                self.db.insert_many("invoice_lines", clean)
                updates.update({"net": net, "vat": r2(net * rate / 100), "total": r2(net * (1 + rate / 100))})
            category = updates.get("category")
            allowed = ledger.REVENUE_CATEGORIES if invoice["type"] == "AR" else ledger.EXPENSE_CATEGORIES
            if category and category not in allowed:
                raise Invalid(f"category must be one of: {', '.join(allowed)}.")
            issue = updates.get("issue_date", invoice["issue_date"])
            if updates.get("due_date", invoice["due_date"]) < issue:
                raise Invalid("The due date cannot be before the issue date.")
            updates["updated_at"] = self.now()
            self.db.update("invoices", invoice["id"], updates)
            self.audit(p, "finance.invoice.update", record_type="invoice", record_id=invoice["id"],
                       record_label=f"{invoice['number']} {invoice['counterparty']}",
                       detail=f"Changed: {', '.join(sorted(k for k in updates if k != 'updated_at'))}")
        return self.get_invoice(p, invoice["id"])

    def link_purchase_order(self, p: Principal, invoice_id: str, po_id: str) -> dict[str, Any]:
        """Attach a draft supplier invoice to the purchase order it was matched to."""
        if not p.can_any("finance.manage", "automation.finance"):
            self.require(p, "finance.manage", action="finance.invoice.match", what="match invoices")
        with self.db.transaction():
            invoice = self._lookup(p.company_id, invoice_id)
            order = self.db.one("SELECT id, number, department_id FROM purchase_orders WHERE id = ? "
                                "AND company_id = ?", (po_id, p.company_id))
            if order is None:
                raise NotFound("Purchase order")
            if invoice["type"] != "AP" or invoice["base_status"] != "draft":
                raise Conflict(f"{invoice['number']} is not a draft supplier invoice; it cannot be re-matched.")
            self.db.update("invoices", invoice["id"], {
                "po_id": order["id"], "department_id": invoice["department_id"] or order["department_id"],
                "updated_at": self.now()})
            self.audit(p, "finance.invoice.match", record_type="invoice", record_id=invoice["id"],
                       record_label=f"{invoice['number']} {invoice['counterparty']}",
                       detail=f"Matched to {order['number']}.")
        return self._lookup(p.company_id, invoice["id"])

    def send_invoice(self, p: Principal, invoice_id: str) -> dict[str, Any]:
        """Draft -> sent (AR) or posted (AP): the invoice enters the ledger and the ageing reports."""
        if not p.can("automation.finance"):
            self.require(p, "finance.manage", action="finance.invoice.send", what="post invoices")
        with self.db.transaction():
            invoice = self._lookup(p.company_id, invoice_id)
            if invoice["base_status"] != "draft":
                raise Conflict(f"{invoice['number']} is already {invoice['status']}.")
            self.db.update("invoices", invoice["id"], {"status": "sent", "updated_at": self.now()})
            self._post_invoice({**invoice, "status": "sent"})
            self.audit(p, "finance.invoice.send", record_type="invoice", record_id=invoice["id"],
                       record_label=f"{invoice['number']} {invoice['counterparty']}",
                       detail="Posted to the ledger.")
            self.emit(p, "invoice.posted", {"invoice_id": invoice["id"], "number": invoice["number"],
                                            "type": invoice["type"], "total": invoice["total"]})
        return self._lookup(p.company_id, invoice["id"])

    def void_invoice(self, p: Principal, invoice_id: str, reason: str | None = None) -> dict[str, Any]:
        self.require(p, "finance.manage", action="finance.invoice.void", what="void invoices")
        with self.db.transaction():
            invoice = self._lookup(p.company_id, invoice_id)
            if invoice["base_status"] in ("void", "paid", "partially_paid"):
                raise Conflict(f"{invoice['number']} is {invoice['status']}; an invoice with payments cannot be "
                               "voided.")
            if invoice["base_status"] == "sent":
                self.post(p.company_id, invoice["issue_date"], ledger.reverse(ledger.invoice_lines(invoice)),
                          f"Void {invoice['number']}", "invoice", invoice["id"], invoice["department_id"],
                          invoice["source"])
            self.db.update("invoices", invoice["id"], {"status": "void", "updated_at": self.now()})
            self.audit(p, "finance.invoice.void", record_type="invoice", record_id=invoice["id"],
                       record_label=f"{invoice['number']} {invoice['counterparty']}", detail=reason or "Voided.")
        return self.get_invoice(p, invoice["id"])

    def record_payment(self, p: Principal, invoice_id: str, *, amount: float | None = None,
                       when: str | None = None, method: str = "bank_transfer",
                       reference: str | None = None) -> dict[str, Any]:
        """Record a payment against an invoice (internal record only: no bank transfer is executed).

        Money received on a receivable is recorded at once. A supplier payment is high risk: it becomes an approval
        request and is recorded only when that request is approved by someone other than the requester.
        """
        self.require(p, "finance.manage", action="finance.payment.record", what="record payments")
        with self.db.transaction():
            invoice = self._lookup(p.company_id, invoice_id)
            label = f"{invoice['number']} {invoice['counterparty']}"
            if invoice["base_status"] not in OUTSTANDING:
                raise Conflict(f"{invoice['number']} is {invoice['status']}; payments can only be recorded on "
                               "posted, unpaid invoices.")
            value = r2(amount if amount is not None else invoice["balance"])
            if value <= 0:
                raise Invalid("The payment amount must be greater than zero.")
            pending = r2(self.db.scalar(
                "SELECT COALESCE(SUM(amount), 0) FROM approval_requests WHERE company_id = ? AND request_type = "
                "'payment' AND subject_id = ? AND status = 'pending'", (p.company_id, invoice["id"]), 0))
            if value > invoice["balance"] - pending + 0.005:
                raise Conflict(f"The payment ({fmt_eur(value)}) exceeds the open balance of {invoice['number']} "
                               f"({fmt_eur(invoice['balance'])}" + (f", of which {fmt_eur(pending)} is already "
                                                                    "awaiting approval" if pending else "") + ").")
            day = (parse_date(when) or self.today()).isoformat()
            details = {"invoice_id": invoice["id"], "amount": value, "date": day, "method": method,
                       "reference": reference}
            if invoice["type"] == "AR":
                payment = self._apply_payment(p, invoice, details, None)
                return outcome("executed", f"Recorded {fmt_eur(value)} received for {invoice['number']}. "
                                           f"{PAYMENT_NOTE}", "payment", payment)
            request = self.core.approvals.submit(
                p, request_type="payment", subject_type="invoice", subject_id=invoice["id"],
                title=f"Pay {invoice['number']} to {invoice['counterparty']}", amount=value,
                department_id=invoice["department_id"], payload=details)
            if request["status"] == "approved":
                payment = self.db.one("SELECT * FROM payments WHERE approval_request_id = ?", (request["id"],))
                return outcome("auto_approved", f"Recorded {fmt_eur(value)} paid for {invoice['number']}. "
                                                f"{PAYMENT_NOTE}", "payment", payment, request)
            self.audit(p, "finance.payment.request", record_type="invoice", record_id=invoice["id"],
                       record_label=label, result="pending_approval", approval_status="pending",
                       detail=f"Supplier payment of {fmt_eur(value)} submitted as {request['number']}.")
            return outcome("submitted_for_approval",
                           f"The payment of {fmt_eur(value)} for {invoice['number']} was submitted for approval: "
                           f"{waiting_text(request)}. Nothing has been recorded yet. {PAYMENT_NOTE}", "payment",
                           None, request)

    def _apply_payment(self, p: Principal, invoice: dict[str, Any], details: dict[str, Any],
                       approval_id: str | None) -> dict[str, Any]:
        value = r2(details["amount"])
        paid = r2(invoice["paid_amount"] + value)
        if paid > invoice["total"] + 0.005:
            raise Conflict(f"{invoice['number']} would be overpaid.")
        pid = new_id("pmt")
        direction = "in" if invoice["type"] == "AR" else "out"
        reference = details.get("reference") or self.next_number(p.company_id, "RCPT" if direction == "in" else "PAY")
        self.db.insert("payments", {
            "id": pid, "company_id": p.company_id, "invoice_id": invoice["id"], "date": details["date"],
            "amount": value, "direction": direction, "method": details.get("method") or "bank_transfer",
            "reference": reference, "approval_request_id": approval_id, "created_by": p.user_id,
            "source": self.source_of(p), "created_at": self.now()})
        status = "paid" if paid >= invoice["total"] - 0.005 else "partially_paid"
        self.db.update("invoices", invoice["id"], {"paid_amount": paid, "status": status, "updated_at": self.now()})
        self.post(p.company_id, details["date"], ledger.payment_lines(invoice["type"], value),
                  f"Payment {reference} for {invoice['number']}", "payment", pid, invoice["department_id"],
                  self.source_of(p))
        self.audit(p, "finance.payment.record", record_type="payment", record_id=pid,
                   record_label=f"{reference} for {invoice['number']}",
                   approval_status="approved" if approval_id else None,
                   detail=f"{fmt_eur(value)} {'received' if direction == 'in' else 'paid'}; invoice is now {status}. "
                          f"{PAYMENT_NOTE}")
        if status == "paid":
            self.emit(p, "invoice.paid", {"invoice_id": invoice["id"], "number": invoice["number"],
                                          "type": invoice["type"], "total": invoice["total"]})
        return self.db.one("SELECT * FROM payments WHERE id = ?", (pid,)) or {}

    def _payment_decided(self, request: dict[str, Any], result: str, p: Principal) -> None:
        if result != "approved":
            return
        details = request.get("payload") or {}
        invoice = self._lookup(request["company_id"], details["invoice_id"])
        if invoice["base_status"] not in OUTSTANDING:
            raise Conflict(f"{invoice['number']} is {invoice['status']}; the payment can no longer be recorded.")
        self._apply_payment(p, invoice, details, request["id"])

    def request_posting(self, p: Principal, invoice_id: str) -> dict[str, Any]:
        """Ask for approval to post a draft supplier invoice (used by the invoice-processing workflow)."""
        if not p.can_any("finance.manage", "automation.finance"):
            self.require(p, "finance.manage", action="finance.invoice.request_posting", what="post invoices")
        with self.db.transaction():
            invoice = self._lookup(p.company_id, invoice_id)
            if invoice["base_status"] != "draft":
                raise Conflict(f"{invoice['number']} is already {invoice['status']}.")
            existing = self.db.one("SELECT id FROM approval_requests WHERE company_id = ? AND request_type = "
                                   "'invoice' AND subject_id = ? AND status = 'pending'",
                                   (p.company_id, invoice["id"]))
            if existing:
                return self.core.approvals.for_subject(p.company_id, "invoice", invoice["id"]) or {}
            requester = p.employee_id or self.db.scalar(
                "SELECT employee_id FROM memberships WHERE company_id = ? AND role = 'administrator' LIMIT 1",
                (p.company_id,))
            return self.core.approvals.submit(
                p, request_type="invoice", subject_type="invoice", subject_id=invoice["id"],
                title=f"Post supplier invoice {invoice['number']} from {invoice['counterparty']}",
                amount=invoice["total"], department_id=invoice["department_id"], requester_id=requester)

    def _posting_decided(self, request: dict[str, Any], result: str, p: Principal) -> None:
        if result != "approved":
            return
        invoice = self._lookup(request["company_id"], request["subject_id"])
        if invoice["base_status"] == "draft":
            self.db.update("invoices", invoice["id"], {"status": "sent", "updated_at": self.now()})
            self._post_invoice({**invoice, "status": "sent"})
            self.audit(p, "finance.invoice.send", record_type="invoice", record_id=invoice["id"],
                       record_label=f"{invoice['number']} {invoice['counterparty']}", approval_status="approved",
                       detail="Posted to the ledger after approval.")

    # ------------------------------------------------------------------ ageing
    def ageing(self, p: Principal, type: str = "AR") -> dict[str, Any]:
        """Open balances by age bucket and by counterparty."""
        kind = type.upper()
        if kind not in ("AR", "AP"):
            raise Invalid("type must be 'AR' or 'AP'.")
        scope = self._invoice_scope(p, "finance.ageing.read")
        today = self.today()
        rows = self.db.all(
            "SELECT i.id, i.number, i.counterparty, i.customer_id, i.supplier_id, i.due_date, i.total, "
            f"i.paid_amount FROM invoices i WHERE i.company_id = ? AND i.type = ? AND {scope} "
            "AND i.status IN ('sent', 'partially_paid')", (p.company_id, kind))
        buckets = {key: {"key": key, "label": label, "count": 0, "amount": 0.0} for key, label in AGEING_BUCKETS}
        parties: dict[str, dict[str, Any]] = {}
        for row in rows:
            days = (today - date.fromisoformat(row["due_date"])).days
            key = "not_due" if days <= 0 else "1_30" if days <= 30 else "31_60" if days <= 60 else \
                "61_90" if days <= 90 else "over_90"
            balance = r2(row["total"] - row["paid_amount"])
            buckets[key]["count"] += 1
            buckets[key]["amount"] = r2(buckets[key]["amount"] + balance)
            party = parties.setdefault(row["counterparty"], {
                "counterparty": row["counterparty"], "customer_id": row["customer_id"],
                "supplier_id": row["supplier_id"], "invoices": 0, "outstanding": 0.0, "overdue": 0.0,
                "overdue_60_plus": 0.0, "oldest_days_overdue": 0})
            party["invoices"] += 1
            party["outstanding"] = r2(party["outstanding"] + balance)
            if days > 0:
                party["overdue"] = r2(party["overdue"] + balance)
                party["oldest_days_overdue"] = max(party["oldest_days_overdue"], days)
            if days > 60:
                party["overdue_60_plus"] = r2(party["overdue_60_plus"] + balance)
        ordered = sorted(parties.values(), key=lambda x: (-x["overdue"], -x["outstanding"]))
        overdue = [b for key, b in buckets.items() if key != "not_due"]
        return {"type": kind, "as_of": today.isoformat(), "buckets": list(buckets.values()),
                "by_counterparty": ordered,
                "total_outstanding": r2(sum(b["amount"] for b in buckets.values())),
                "total_overdue": r2(sum(b["amount"] for b in overdue)),
                "overdue_count": sum(b["count"] for b in overdue), "invoice_count": len(rows)}

    # ------------------------------------------------------------------ expenses
    def _expense_scope(self, p: Principal) -> tuple[str, list[Any]]:
        if p.can("finance.read") or p.can("automation.finance"):
            return "1 = 1", []
        clauses, params = [], []
        if p.can("finance.dept.read") and p.department_id:
            clauses.append("x.department_id = ?")
            params.append(p.department_id)
        if p.can("expenses.submit") and p.employee_id:
            clauses.append("x.employee_id = ?")
            params.append(p.employee_id)
        if not clauses:
            raise self.deny(p, "expenses.submit", "You are not allowed to see expenses.",
                            action="finance.expenses.read")
        return "(" + " OR ".join(clauses) + ")", params

    def _expense(self, row: dict[str, Any]) -> dict[str, Any]:
        row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        return row

    def list_expenses(self, p: Principal, *, status: str | None = None, category: str | None = None,
                      department_id: str | None = None, employee_id: str | None = None, mine: bool = False,
                      period: str | None = None, date_from: str | None = None, date_to: str | None = None,
                      q: str | None = None, sort: str | None = None, order: str | None = None, page: int = 1,
                      page_size: int = 50) -> dict[str, Any]:
        scope, params = self._expense_scope(p)
        where = [f"x.company_id = ? AND {scope}"]
        params = [p.company_id, *params]
        if status:
            if status not in EXPENSE_STATUSES:
                raise Invalid(f"status must be one of: {', '.join(EXPENSE_STATUSES)}.")
            where.append("x.status = ?")
            params.append(status)
        if mine:
            employee_id = p.employee_id or ""
        for column, value in (("category", category), ("department_id", department_id),
                              ("employee_id", employee_id)):
            if value is not None and value != "":
                where.append(f"x.{column} = ?")
                params.append(value)
        if period:
            window = self.period(period)
            date_from, date_to = window.start.isoformat(), window.end.isoformat()
        if date_from:
            where.append("x.date >= ?")
            params.append(date_from)
        if date_to:
            where.append("x.date <= ?")
            params.append(date_to)
        if q:
            where.append("(x.number LIKE ? ESCAPE '\\' OR x.description LIKE ? ESCAPE '\\' OR e.name LIKE ? "
                         "ESCAPE '\\')")
            params.extend([like(q)] * 3)
        sql_from = ("FROM expenses x JOIN employees e ON e.id = x.employee_id "
                    "LEFT JOIN departments d ON d.id = x.department_id WHERE " + " AND ".join(where))
        result = self.page(
            "SELECT x.*, e.name AS employee, d.name AS department", sql_from, params, sort=sort, order=order,
            page=page, page_size=page_size, default_sort="date",
            sortable={"date": "x.date", "amount": "x.amount", "status": "x.status", "category": "x.category",
                      "employee": "e.name", "number": "x.number", "department": "d.name"})
        result["items"] = [self._expense(r) for r in result["items"]]
        result["totals"] = {"amount": r2(self.db.scalar(f"SELECT COALESCE(SUM(x.amount), 0) {sql_from}", params, 0))}
        return result

    def get_expense(self, p: Principal, expense_id: str) -> dict[str, Any]:
        scope, params = self._expense_scope(p)
        row = self.db.one(
            "SELECT x.*, e.name AS employee, d.name AS department FROM expenses x JOIN employees e "
            "ON e.id = x.employee_id LEFT JOIN departments d ON d.id = x.department_id "
            f"WHERE (x.id = ? OR x.number = ?) AND x.company_id = ? AND {scope}",
            [expense_id, expense_id, p.company_id, *params])
        if row is None:
            if self.db.scalar("SELECT 1 FROM expenses WHERE (id = ? OR number = ?) AND company_id = ?",
                              (expense_id, expense_id, p.company_id)):
                raise self.deny(p, "finance.read", "You are not allowed to see this expense.",
                                action="finance.expenses.read", record_type="expense", record_id=expense_id)
            raise NotFound("Expense")
        expense = self._expense(row)
        expense["approval"] = self.core.approvals.for_subject(p.company_id, "expense", expense["id"])
        return expense

    def create_expense(self, p: Principal, data: dict[str, Any], *, source: str | None = None) -> dict[str, Any]:
        """Record an expense and submit it. Up to the policy limit it is approved automatically; above it the
        approval chain decides. Finance may record an expense on behalf of another employee."""
        self.require(p, "expenses.submit", "finance.manage", action="finance.expense.create",
                     what="record expenses")
        employee_id = data.get("employee_id") or p.employee_id
        if employee_id != p.employee_id and not p.can("finance.manage"):
            raise self.deny(p, "finance.manage", "You can only record your own expenses.",
                            action="finance.expense.create")
        person = self.db.one("SELECT id, name, department_id FROM employees WHERE id = ? AND company_id = ?",
                             (employee_id or "", p.company_id))
        if person is None:
            raise Invalid("Unknown employee.")
        amount = r2(data.get("amount"))
        if amount <= 0:
            raise Invalid("The expense amount must be greater than zero.")
        category = str(data.get("category") or "other")
        if category not in ledger.EXPENSE_CATEGORIES:
            raise Invalid(f"category must be one of: {', '.join(ledger.EXPENSE_CATEGORIES)}.")
        when = parse_date(data.get("date")) or self.today()
        if when > self.today():
            raise Invalid("The expense date cannot be in the future.")
        description = str(data.get("description") or "").strip()
        if not description:
            raise Invalid("Describe the expense.")
        xid = new_id("exp")
        now = self.now()
        with self.db.transaction():
            number = self.next_number(p.company_id, "EXP", year=when.year)
            self.db.insert("expenses", {
                "id": xid, "company_id": p.company_id, "number": number, "employee_id": person["id"],
                "department_id": person["department_id"], "category": category, "description": description[:300],
                "merchant": (data.get("merchant") or description)[:200], "date": when.isoformat(), "amount": amount,
                "status": "submitted", "project_id": data.get("project_id"), "document_id": data.get("document_id"),
                "source": self.source_of(p, source), "created_at": now, "updated_at": now})
            self.audit(p, "finance.expense.create", record_type="expense", record_id=xid,
                       record_label=f"{number} {description[:60]}", detail=f"{fmt_eur(amount)} {category}")
            request = self.core.approvals.submit(
                p, request_type="expense", subject_type="expense", subject_id=xid,
                title=f"{number} {description[:80]}", amount=amount, department_id=person["department_id"],
                requester_id=person["id"], source=source)
            self.db.update("expenses", xid, {"approval_request_id": request["id"]})
            self.emit(p, "expense.submitted", {"expense_id": xid, "number": number, "amount": amount,
                                               "employee_id": person["id"], "status": request["status"],
                                               "source": self.source_of(p, source)})
        expense = self.get_expense(p, xid)
        if request["status"] == "approved":
            return outcome("auto_approved", f"{number} ({fmt_eur(amount)}) was recorded and approved automatically "
                                            f"under the rule: {request['policy_rule']}.", "expense", expense, request)
        return outcome("submitted_for_approval",
                       f"{number} ({fmt_eur(amount)}) was recorded and submitted for approval: "
                       f"{waiting_text(request)}.", "expense", expense, request)

    def _expense_decided(self, request: dict[str, Any], result: str, p: Principal) -> None:
        expense = self.db.one("SELECT * FROM expenses WHERE id = ?", (request["subject_id"],))
        if expense is None:
            return
        now = self.now()
        if result == "approved":
            self.db.update("expenses", expense["id"], {"status": "approved", "updated_at": now})
            self.post(expense["company_id"], expense["date"],
                      ledger.expense_lines(expense["category"], expense["amount"]), f"Expense {expense['number']}",
                      "expense", expense["id"], expense["department_id"], expense["source"])
        elif result == "rejected":
            self.db.update("expenses", expense["id"], {"status": "rejected", "updated_at": now})
        else:
            self.db.update("expenses", expense["id"], {"status": "draft", "updated_at": now})

    def reimburse_expense(self, p: Principal, expense_id: str) -> dict[str, Any]:
        """Mark an approved expense as reimbursed (internal record only: no bank transfer is executed)."""
        self.require(p, "finance.manage", action="finance.expense.reimburse", what="reimburse expenses")
        with self.db.transaction():
            expense = self.get_expense(p, expense_id)
            if expense["status"] != "approved":
                raise Conflict(f"{expense['number']} is {expense['status']}; only approved expenses can be "
                               "reimbursed.")
            self.db.update("expenses", expense["id"], {"status": "reimbursed", "updated_at": self.now()})
            self.post(p.company_id, self.today().isoformat(), ledger.reimbursement_lines(expense["amount"]),
                      f"Reimbursement {expense['number']}", "reimbursement", expense["id"],
                      expense["department_id"], self.source_of(p))
            self.audit(p, "finance.expense.reimburse", record_type="expense", record_id=expense["id"],
                       record_label=f"{expense['number']} {expense['description'][:60]}",
                       detail=f"{fmt_eur(expense['amount'])}. {PAYMENT_NOTE}")
        return self.get_expense(p, expense["id"])

    # ------------------------------------------------------------------ budgets
    def _budget_departments(self, p: Principal, action: str = "finance.budgets.read") -> list[str] | None:
        """``None`` = every department; otherwise the departments ``p`` may see budgets and spending for."""
        if p.can("finance.read"):
            return None
        if p.can("finance.dept.read") and p.department_id:
            return [p.department_id]
        raise self.deny(p, "finance.dept.read", "You are not allowed to see budgets.", action=action)

    def actuals(self, company_id: str, start: date, end: date) -> dict[tuple[str, str], float]:
        """Operating spend by (department, category): posted supplier invoices plus approved expenses.

        Payroll is not part of department budgets and is reported separately.
        """
        out: dict[tuple[str, str], float] = {}
        rows = self.db.all(
            "SELECT department_id, category, SUM(net) AS amount FROM invoices WHERE company_id = ? AND type = 'AP' "
            "AND status NOT IN ('draft', 'void') AND issue_date BETWEEN ? AND ? GROUP BY department_id, category "
            "UNION ALL SELECT department_id, category, SUM(amount) FROM expenses WHERE company_id = ? "
            "AND status IN ('approved', 'reimbursed') AND date BETWEEN ? AND ? GROUP BY department_id, category",
            (company_id, start.isoformat(), end.isoformat(), company_id, start.isoformat(), end.isoformat()))
        for row in rows:
            key = (row["department_id"] or "", row["category"] or "other")
            out[key] = r2(out.get(key, 0.0) + (row["amount"] or 0.0))
        return out

    def budget_vs_actual(self, p: Principal, *, fiscal_year: int | None = None, quarter: int | None = None,
                         department_id: str | None = None) -> dict[str, Any]:
        """Budget against actual spend for one quarter, per department and per budget line."""
        allowed = self._budget_departments(p)
        today = self.today()
        year = int(fiscal_year or today.year)
        q = int(quarter or quarter_of(today))
        if q not in (1, 2, 3, 4):
            raise Invalid("quarter must be 1, 2, 3 or 4.")
        start, end = quarter_start(year, q), quarter_end(year, q)
        to_date = start <= today <= end
        actual_end = min(end, today)
        actuals = self.actuals(p.company_id, start, actual_end) if start <= today else {}
        budgets = self.db.all(
            "SELECT b.*, d.name AS department FROM budgets b JOIN departments d ON d.id = b.department_id "
            "WHERE b.company_id = ? AND b.fiscal_year = ? AND b.quarter = ?", (p.company_id, year, q))
        names = {r["id"]: r["name"] for r in self.db.all("SELECT id, name FROM departments WHERE company_id = ?",
                                                         (p.company_id,))}
        lines: dict[tuple[str, str], dict[str, Any]] = {}
        for b in budgets:
            lines[(b["department_id"], b["category"])] = {
                "budget_id": b["id"], "department_id": b["department_id"], "department": b["department"],
                "category": b["category"], "category_label": ledger.category_label(b["category"]),
                "budget": r2(b["amount"]), "actual": 0.0}
        for (dept, category), amount in actuals.items():
            line = lines.setdefault((dept, category), {
                "budget_id": None, "department_id": dept, "department": names.get(dept, "Unassigned"),
                "category": category, "category_label": ledger.category_label(category), "budget": 0.0,
                "actual": 0.0})
            line["actual"] = r2(amount)
        wanted = [line for line in lines.values()
                  if (allowed is None or line["department_id"] in allowed)
                  and (not department_id or line["department_id"] == department_id)]
        if department_id and allowed is not None and department_id not in allowed:
            raise self.deny(p, "finance.read", "You can only see the budget of your own department.",
                            action="finance.budgets.read")
        for line in wanted:
            self._variance(line)
        wanted.sort(key=lambda x: (x["department"], x["category"]))
        departments: dict[str, dict[str, Any]] = {}
        for line in wanted:
            dept = departments.setdefault(line["department_id"], {
                "department_id": line["department_id"], "department": line["department"], "budget": 0.0,
                "actual": 0.0})
            dept["budget"] = r2(dept["budget"] + line["budget"])
            dept["actual"] = r2(dept["actual"] + line["actual"])
        dept_rows = sorted((self._variance(d) for d in departments.values()), key=lambda x: x["department"])
        totals = self._variance({"budget": r2(sum(d["budget"] for d in dept_rows)),
                                 "actual": r2(sum(d["actual"] for d in dept_rows))})
        return {"fiscal_year": year, "quarter": q, "label": f"Q{q} {year}", "start": start.isoformat(),
                "end": end.isoformat(), "actual_through": actual_end.isoformat(), "to_date": to_date,
                "elapsed_pct": round(((actual_end - start).days + 1) / ((end - start).days + 1) * 100, 1)
                if start <= today else 0.0,
                "departments": dept_rows, "lines": wanted, "totals": totals,
                "note": "Actual = posted supplier invoices (net) plus approved expenses. Payroll is not part of "
                        "department budgets."}

    @staticmethod
    def _variance(row: dict[str, Any]) -> dict[str, Any]:
        row["variance"] = r2(row["actual"] - row["budget"])
        row["used_pct"] = round(row["actual"] / row["budget"] * 100, 1) if row["budget"] else None
        row["over_budget"] = row["budget"] > 0 and row["actual"] > row["budget"]
        return row

    def list_budgets(self, p: Principal, *, fiscal_year: int | None = None, quarter: int | None = None,
                     department_id: str | None = None, category: str | None = None) -> dict[str, Any]:
        """Budget lines (optionally for one quarter) with their actual spend."""
        allowed = self._budget_departments(p)
        today = self.today()
        year = int(fiscal_year or today.year)
        where = ["b.company_id = ?", "b.fiscal_year = ?"]
        params: list[Any] = [p.company_id, year]
        if quarter:
            where.append("b.quarter = ?")
            params.append(int(quarter))
        if allowed is not None:
            where.append(f"b.department_id IN ({', '.join('?' for _ in allowed)})")
            params.extend(allowed)
        if department_id:
            where.append("b.department_id = ?")
            params.append(department_id)
        if category:
            where.append("b.category = ?")
            params.append(category)
        rows = self.db.all(
            "SELECT b.*, d.name AS department FROM budgets b JOIN departments d ON d.id = b.department_id WHERE "
            + " AND ".join(where) + " ORDER BY d.name, b.category, b.quarter", params)
        cache: dict[int, dict[tuple[str, str], float]] = {}
        for row in rows:
            q = row["quarter"]
            if q not in cache:
                start = quarter_start(year, q)
                cache[q] = self.actuals(p.company_id, start, min(quarter_end(year, q), today)) \
                    if start <= today else {}
            row["budget"] = r2(row["amount"])
            row["actual"] = r2(cache[q].get((row["department_id"], row["category"]), 0.0))
            row["category_label"] = ledger.category_label(row["category"])
            self._variance(row)
        return {"fiscal_year": year, "items": rows, "categories": ledger.EXPENSE_CATEGORIES}

    def set_budget(self, p: Principal, data: dict[str, Any], *, source: str | None = None) -> dict[str, Any]:
        """Create or change a budget line. High risk: applied only after the approval chain approves it."""
        self.require(p, "finance.manage", action="finance.budget.set", what="change budgets")
        department_id = str(data.get("department_id") or "")
        department = self.department_name(department_id)
        if not department:
            raise Invalid("Unknown department.")
        category = str(data.get("category") or "")
        if category not in ledger.EXPENSE_CATEGORIES:
            raise Invalid(f"category must be one of: {', '.join(ledger.EXPENSE_CATEGORIES)}.")
        year = int(data.get("fiscal_year") or self.today().year)
        quarter = int(data.get("quarter") or quarter_of(self.today()))
        if quarter not in (1, 2, 3, 4):
            raise Invalid("quarter must be 1, 2, 3 or 4.")
        amount = r2(data.get("amount"))
        if amount <= 0:
            raise Invalid("The budget amount must be greater than zero.")
        existing = self.db.one(
            "SELECT * FROM budgets WHERE company_id = ? AND department_id = ? AND category = ? AND fiscal_year = ? "
            "AND quarter = ?", (p.company_id, department_id, category, year, quarter))
        label = f"{department} {ledger.category_label(category).lower()} budget Q{quarter} {year}"
        if existing and abs(existing["amount"] - amount) < 0.005:
            raise Conflict(f"The {label} is already {fmt_eur(amount)}.")
        title = (f"Change the {label} from {fmt_eur(existing['amount'])} to {fmt_eur(amount)}" if existing
                 else f"Create the {label}: {fmt_eur(amount)}")
        payload = {"action": "update" if existing else "create", "budget_id": existing["id"] if existing else None,
                   "department_id": department_id, "category": category, "fiscal_year": year, "quarter": quarter,
                   "amount": amount, "previous_amount": existing["amount"] if existing else None,
                   "notes": data.get("notes")}
        with self.db.transaction():
            request = self.core.approvals.submit(
                p, request_type="budget", subject_type="budget", subject_id=existing["id"] if existing else None,
                title=title, amount=amount, department_id=department_id, payload=payload, source=source)
        if request["status"] == "approved":
            return outcome("auto_approved", f"{title}: applied.", "budget", self._budget_row(p.company_id, payload),
                           request)
        return outcome("submitted_for_approval",
                       f"{title}: submitted for approval. {waiting_text(request)}. The budget is unchanged until "
                       "it is approved.", "budget", existing, request)

    def _budget_row(self, company_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        return self.db.one(
            "SELECT * FROM budgets WHERE company_id = ? AND department_id = ? AND category = ? AND fiscal_year = ? "
            "AND quarter = ?", (company_id, payload["department_id"], payload["category"], payload["fiscal_year"],
                                payload["quarter"]))

    def _budget_decided(self, request: dict[str, Any], result: str, p: Principal) -> None:
        if result != "approved":
            return
        payload = request.get("payload") or {}
        now = self.now()
        existing = self._budget_row(request["company_id"], payload)
        if existing:
            self.db.update("budgets", existing["id"], {"amount": r2(payload["amount"]), "updated_at": now,
                                                       "notes": payload.get("notes") or existing["notes"]})
            budget_id = existing["id"]
        else:
            budget_id = new_id("bud")
            self.db.insert("budgets", {
                "id": budget_id, "company_id": request["company_id"], "department_id": payload["department_id"],
                "category": payload["category"], "fiscal_year": payload["fiscal_year"],
                "quarter": payload["quarter"], "amount": r2(payload["amount"]), "notes": payload.get("notes"),
                "source": request.get("source") or "manual", "created_by": request["requester_id"],
                "created_at": now, "updated_at": now})
        self.audit(p, "finance.budget.apply", record_type="budget", record_id=budget_id,
                   record_label=request["title"], approval_status="approved",
                   detail=f"Budget set to {fmt_eur(payload['amount'])} after approval {request['number']}.")

    # ------------------------------------------------------------------ overview, ledger, department spending
    def overview(self, p: Principal, period: str | None = None) -> dict[str, Any]:
        self.require(p, "finance.read", action="finance.overview.read", what="see the finance overview")
        window = self.period(period)
        current = self.pnl(p.company_id, window.start, window.end)
        previous = self.pnl(p.company_id, window.prev_start, window.prev_end)
        cash = self.db.one(
            "SELECT COALESCE(SUM(CASE WHEN direction = 'in' THEN amount ELSE 0 END), 0) AS received, "
            "COALESCE(SUM(CASE WHEN direction = 'out' THEN amount ELSE 0 END), 0) AS paid FROM payments "
            "WHERE company_id = ? AND date BETWEEN ? AND ?",
            (p.company_id, window.start.isoformat(), window.end.isoformat())) or {}
        receivable = self.ageing(p, "AR")
        payable = self.ageing(p, "AP")
        categories = [a for a in current["accounts"] if a["type"] == "expense"]
        return {"period": window.as_dict(), "revenue": current["revenue"], "expenses": current["expenses"],
                "net_profit": current["net_profit"], "margin_pct": current["margin_pct"],
                "previous": {k: previous[k] for k in ("revenue", "expenses", "net_profit")},
                "cash_received": r2(cash.get("received")), "cash_paid": r2(cash.get("paid")),
                "receivables_outstanding": receivable["total_outstanding"],
                "receivables_overdue": receivable["total_overdue"],
                "payables_outstanding": payable["total_outstanding"], "payables_overdue": payable["total_overdue"],
                "monthly": self.monthly_series(p.company_id, 12),
                "expenses_by_account": sorted(categories, key=lambda a: -a["amount"]),
                "revenue_by_account": [a for a in current["accounts"] if a["type"] == "revenue"],
                "payment_note": PAYMENT_NOTE}

    def ledger_entries(self, p: Principal, *, account: str | None = None, period: str | None = None,
                       date_from: str | None = None, date_to: str | None = None, source_type: str | None = None,
                       q: str | None = None, sort: str | None = None, order: str | None = None, page: int = 1,
                       page_size: int = 100) -> dict[str, Any]:
        self.require(p, "finance.read", action="finance.ledger.read", what="see the general ledger")
        where = ["l.company_id = ?"]
        params: list[Any] = [p.company_id]
        if period:
            window = self.period(period)
            date_from, date_to = window.start.isoformat(), window.end.isoformat()
        for clause, value in (("l.account_code = ?", account), ("l.date >= ?", date_from),
                              ("l.date <= ?", date_to), ("l.source_type = ?", source_type)):
            if value:
                where.append(clause)
                params.append(value)
        if q:
            where.append("l.memo LIKE ? ESCAPE '\\'")
            params.append(like(q))
        sql_from = ("FROM ledger_entries l JOIN accounts a ON a.company_id = l.company_id AND a.code = l.account_code "
                    "LEFT JOIN departments d ON d.id = l.department_id WHERE " + " AND ".join(where))
        result = self.page("SELECT l.*, a.name AS account_name, a.type AS account_type, d.name AS department",
                           sql_from, params, sort=sort, order=order, page=page, page_size=page_size,
                           default_sort="date", sortable={"date": "l.date", "account": "l.account_code",
                                                          "debit": "l.debit", "credit": "l.credit"})
        sums = self.db.one(f"SELECT COALESCE(SUM(l.debit), 0) AS debit, COALESCE(SUM(l.credit), 0) AS credit "
                           f"{sql_from}", params) or {}
        result["totals"] = {"debit": r2(sums.get("debit")), "credit": r2(sums.get("credit"))}
        return result

    def trial_balance(self, p: Principal, period: str | None = None) -> dict[str, Any]:
        """General ledger overview: movement per account in the period, plus the closing balance to date."""
        self.require(p, "finance.read", action="finance.ledger.read", what="see the general ledger")
        window = self.period(period)
        rows = self.db.all(
            "SELECT a.code, a.name, a.type, "
            "COALESCE(SUM(CASE WHEN l.date BETWEEN ? AND ? THEN l.debit ELSE 0 END), 0) AS debit, "
            "COALESCE(SUM(CASE WHEN l.date BETWEEN ? AND ? THEN l.credit ELSE 0 END), 0) AS credit, "
            "COALESCE(SUM(CASE WHEN l.date <= ? THEN l.debit - l.credit ELSE 0 END), 0) AS balance "
            "FROM accounts a LEFT JOIN ledger_entries l ON l.company_id = a.company_id AND l.account_code = a.code "
            "WHERE a.company_id = ? GROUP BY a.code, a.name, a.type ORDER BY a.code",
            (window.start.isoformat(), window.end.isoformat(), window.start.isoformat(), window.end.isoformat(),
             window.end.isoformat(), p.company_id))
        for row in rows:
            row["debit"], row["credit"], row["balance"] = r2(row["debit"]), r2(row["credit"]), r2(row["balance"])
        return {"period": window.as_dict(), "accounts": rows,
                "totals": {"debit": r2(sum(r["debit"] for r in rows)), "credit": r2(sum(r["credit"] for r in rows))}}

    def department_spending(self, p: Principal, period: str | None = None) -> dict[str, Any]:
        """Operating spend per department and category for a period; payroll only for callers who may see it."""
        allowed = self._budget_departments(p, "finance.spending.read")
        window = self.period(period)
        current = self.actuals(p.company_id, window.start, window.end)
        previous = self.actuals(p.company_id, window.prev_start, window.prev_end)
        payroll: dict[str, float] = {}
        if p.can("payroll.read"):
            for row in self.db.all(
                    "SELECT s.department_id, SUM(s.employer_cost) AS cost FROM payslips s JOIN payroll_runs r "
                    "ON r.id = s.run_id WHERE s.company_id = ? AND r.pay_date BETWEEN ? AND ? "
                    "GROUP BY s.department_id", (p.company_id, window.start.isoformat(), window.end.isoformat())):
                payroll[row["department_id"]] = r2(row["cost"])
        rows = []
        for dept in self.db.all("SELECT id, name FROM departments WHERE company_id = ? ORDER BY name",
                                (p.company_id,)):
            if allowed is not None and dept["id"] not in allowed:
                continue
            categories = [{"category": c, "category_label": ledger.category_label(c), "amount": amount}
                          for (d, c), amount in sorted(current.items()) if d == dept["id"]]
            spend = r2(sum(c["amount"] for c in categories))
            before = r2(sum(amount for (d, _), amount in previous.items() if d == dept["id"]))
            rows.append({"department_id": dept["id"], "department": dept["name"], "spend": spend,
                         "previous_spend": before,
                         "change_pct": round((spend - before) / before * 100, 1) if before else None,
                         "payroll": payroll.get(dept["id"]) if p.can("payroll.read") else None,
                         "categories": sorted(categories, key=lambda c: -c["amount"])})
        return {"period": window.as_dict(), "departments": rows,
                "total_spend": r2(sum(r["spend"] for r in rows)),
                "payroll_included": p.can("payroll.read"),
                "note": "Spend = posted supplier invoices (net) plus approved expenses."}

    # ------------------------------------------------------------------ financial report
    def financial_report(self, p: Principal, period: str | None = None) -> dict[str, Any]:
        """Management report: profit and loss, variance, budget versus actual and ageing. All figures computed."""
        self.require(p, "finance.read", action="finance.report.read", what="see financial reports")
        window = self.period(period or "this_quarter")
        current = self.pnl(p.company_id, window.start, window.end)
        previous = self.pnl(p.company_id, window.prev_start, window.prev_end)
        quarter = quarter_of(window.end)
        budget = self.budget_vs_actual(p, fiscal_year=window.end.year, quarter=quarter)
        receivable, payable = self.ageing(p, "AR"), self.ageing(p, "AP")

        def change(now: float, before: float) -> float | None:
            return round((now - before) / abs(before) * 100, 1) if before else None

        summary = [
            {"metric": "Revenue", "current": current["revenue"], "previous": previous["revenue"],
             "change_pct": change(current["revenue"], previous["revenue"])},
            {"metric": "Expenses", "current": current["expenses"], "previous": previous["expenses"],
             "change_pct": change(current["expenses"], previous["expenses"])},
            {"metric": "Net profit", "current": current["net_profit"], "previous": previous["net_profit"],
             "change_pct": change(current["net_profit"], previous["net_profit"])}]
        self.audit(p, "finance.report.generate", record_type="report", record_label=f"Financial report "
                                                                                    f"{window.label}",
                   data_accessed={"ledger_accounts": len(current["accounts"]), "budget_lines": len(budget["lines"]),
                                  "open_invoices": receivable["invoice_count"] + payable["invoice_count"]})
        return {"title": f"Financial report: {window.label}", "period": window.as_dict(),
                "generated_at": self.now(), "summary": summary, "margin_pct": current["margin_pct"],
                "accounts": current["accounts"], "budget": {k: budget[k] for k in
                                                            ("label", "departments", "totals", "to_date",
                                                             "elapsed_pct", "actual_through", "note")},
                "receivables": receivable, "payables": payable, "payment_note": PAYMENT_NOTE}
