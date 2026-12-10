"""Global search for the command palette: permission-filtered matches across record types.

Every group is included only if the caller may read that record type, and each query carries the same scope the
module's own list uses (own records, own department, everything), so search can never show more than the pages do.
"""

from __future__ import annotations

from typing import Any

from ..permissions import Principal
from ..util import fmt_eur
from .base import Service, like


class SearchService(Service):
    module = "search"

    def search(self, p: Principal, q: str, limit: int = 6) -> dict[str, Any]:
        term = (q or "").strip()
        if len(term) < 2:
            return {"query": term, "groups": [], "total": 0}
        limit = max(1, min(limit, 20))
        pattern = like(term)
        company_id = p.company_id
        groups: list[dict[str, Any]] = []

        def group(kind: str, label: str, rows: list[dict[str, Any]]) -> None:
            if rows:
                groups.append({"type": kind, "label": label, "items": rows})

        if p.can("directory.read"):
            rows = self.db.all(
                "SELECT e.id, e.name, e.title, d.name AS department FROM employees e LEFT JOIN departments d "
                "ON d.id = e.department_id WHERE e.company_id = ? AND e.status = 'active' AND (e.name LIKE ? ESCAPE "
                "'\\' OR e.title LIKE ? ESCAPE '\\' OR e.email LIKE ? ESCAPE '\\') ORDER BY e.name LIMIT ?",
                (company_id, pattern, pattern, pattern, limit))
            group("employee", "People", [{"id": r["id"], "title": r["name"],
                                          "subtitle": f"{r['title']}, {r['department']}",
                                          "link": f"/hr/employees/{r['id']}"} for r in rows])
        if p.can("projects.read"):
            rows = self.db.all(
                "SELECT id, name, code, status FROM projects WHERE company_id = ? AND (name LIKE ? ESCAPE '\\' "
                "OR code LIKE ? ESCAPE '\\') ORDER BY name LIMIT ?", (company_id, pattern, pattern, limit))
            group("project", "Projects", [{"id": r["id"], "title": r["name"],
                                           "subtitle": f"{r['code']}, {r['status'].replace('_', ' ')}",
                                           "link": f"/projects/{r['id']}"} for r in rows])
            scope = "" if p.can("projects.read_all") else " AND t.assignee_id = ?"
            args: list[Any] = [company_id, pattern, pattern]
            if scope:
                args.append(p.employee_id or "")
            rows = self.db.all(
                "SELECT t.id, t.number, t.title, t.status, t.project_id FROM tasks t WHERE t.company_id = ? "
                f"AND (t.title LIKE ? ESCAPE '\\' OR t.number LIKE ? ESCAPE '\\'){scope} ORDER BY t.due_date DESC "
                "LIMIT ?", [*args, limit])
            group("task", "Tasks", [{"id": r["id"], "title": f"{r['number']} {r['title']}",
                                     "subtitle": r["status"].replace("_", " "),
                                     "link": f"/projects/{r['project_id']}" if r["project_id"] else "/projects"}
                                    for r in rows])
        if p.can_any("finance.read", "finance.ap_po.read"):
            scope = "" if p.can("finance.read") else " AND i.type = 'AP' AND i.po_id IS NOT NULL"
            rows = self.db.all(
                "SELECT i.id, i.number, i.type, i.counterparty, i.total, i.status FROM invoices i "
                f"WHERE i.company_id = ? AND (i.number LIKE ? ESCAPE '\\' OR i.counterparty LIKE ? ESCAPE '\\')"
                f"{scope} ORDER BY i.issue_date DESC LIMIT ?", (company_id, pattern, pattern, limit))
            group("invoice", "Invoices", [{"id": r["id"], "title": f"{r['number']} {r['counterparty']}",
                                           "subtitle": f"{r['type']}, {fmt_eur(r['total'])}, {r['status']}",
                                           "link": f"/finance/invoices/{r['id']}"} for r in rows])
        if p.can("expenses.submit") or p.can("finance.read"):
            clauses, args = [], []
            if not p.can("finance.read"):
                clauses.append("x.employee_id = ?")
                args.append(p.employee_id or "")
                if p.can("finance.dept.read") and p.department_id:
                    clauses.append("x.department_id = ?")
                    args.append(p.department_id)
            scope = f" AND ({' OR '.join(clauses)})" if clauses else ""
            rows = self.db.all(
                "SELECT x.id, x.number, x.description, x.amount, x.status FROM expenses x WHERE x.company_id = ? "
                f"AND (x.number LIKE ? ESCAPE '\\' OR x.description LIKE ? ESCAPE '\\'){scope} "
                "ORDER BY x.date DESC LIMIT ?", [company_id, pattern, pattern, *args, limit])
            group("expense", "Expenses", [{"id": r["id"], "title": f"{r['number']} {r['description']}",
                                           "subtitle": f"{fmt_eur(r['amount'])}, {r['status']}",
                                           "link": f"/finance/expenses?q={r['number']}"} for r in rows])
        procurement = self.core.procurement.reads_all(p)
        if procurement:
            rows = self.db.all(
                "SELECT id, name, category, country FROM suppliers WHERE company_id = ? AND (name LIKE ? ESCAPE "
                "'\\' OR supplies LIKE ? ESCAPE '\\') ORDER BY name LIMIT ?", (company_id, pattern, pattern, limit))
            group("supplier", "Suppliers", [{"id": r["id"], "title": r["name"],
                                             "subtitle": f"{(r['category'] or '').replace('_', ' ')}, {r['country']}",
                                             "link": f"/procurement/suppliers/{r['id']}"} for r in rows])
        if procurement or (p.can("procurement.dept.read") and p.department_id):
            scope = "" if procurement else " AND o.department_id = ?"
            args = [company_id, pattern, pattern, pattern] + ([] if procurement else [p.department_id])
            rows = self.db.all(
                "SELECT o.id, o.number, o.title, o.status, s.name AS supplier FROM purchase_orders o JOIN suppliers "
                "s ON s.id = o.supplier_id WHERE o.company_id = ? AND (o.number LIKE ? ESCAPE '\\' OR o.title "
                f"LIKE ? ESCAPE '\\' OR s.name LIKE ? ESCAPE '\\'){scope} ORDER BY o.order_date DESC LIMIT ?",
                [*args, limit])
            group("purchase_order", "Purchase orders", [
                {"id": r["id"], "title": f"{r['number']} {r['title']}",
                 "subtitle": f"{r['supplier']}, {r['status'].replace('_', ' ')}",
                 "link": f"/procurement/purchase-orders/{r['id']}"} for r in rows])
        if p.can("procurement.requisition"):
            clauses, args = [], []
            if not procurement:
                clauses.append("r.requester_id = ?")
                args.append(p.employee_id or "")
                if p.can("procurement.dept.read") and p.department_id:
                    clauses.append("r.department_id = ?")
                    args.append(p.department_id)
            scope = f" AND ({' OR '.join(clauses)})" if clauses else ""
            rows = self.db.all(
                "SELECT r.id, r.number, r.title, r.status FROM purchase_requisitions r WHERE r.company_id = ? "
                f"AND (r.number LIKE ? ESCAPE '\\' OR r.title LIKE ? ESCAPE '\\'){scope} ORDER BY r.created_at DESC "
                "LIMIT ?", [company_id, pattern, pattern, *args, limit])
            group("purchase_requisition", "Requisitions", [
                {"id": r["id"], "title": f"{r['number']} {r['title']}", "subtitle": r["status"].replace("_", " "),
                 "link": f"/procurement/requisitions/{r['id']}"} for r in rows])
        if self.core.sales.can_read(p):
            rows = self.db.all(
                "SELECT id, name, city, country FROM customers WHERE company_id = ? AND name LIKE ? ESCAPE '\\' "
                "ORDER BY name LIMIT ?", (company_id, pattern, limit))
            group("customer", "Customers", [{"id": r["id"], "title": r["name"],
                                             "subtitle": f"{r['city']}, {r['country']}",
                                             "link": f"/sales/customers/{r['id']}"} for r in rows])
            rows = self.db.all(
                "SELECT x.id, x.title, x.stage, x.value FROM deals x WHERE x.company_id = ? AND x.title LIKE ? "
                "ESCAPE '\\' ORDER BY x.updated_at DESC LIMIT ?", (company_id, pattern, limit))
            group("deal", "Deals", [{"id": r["id"], "title": r["title"],
                                     "subtitle": f"{r['stage']}, {fmt_eur(r['value'])}",
                                     "link": f"/sales/deals?q={r['id']}"} for r in rows])
        if p.can("documents.read"):
            docs = self.core.documents.search_ids(p, term, limit)
            group("document", "Documents", [{"id": d["id"], "title": d["title"],
                                             "subtitle": f"{d['doc_type']}, {d['classification']}",
                                             "link": f"/documents/{d['id']}"} for d in docs])
        if p.can_any("approvals.request", "approvals.read_all"):
            found = self.core.approvals.list(p, q=term, page_size=limit)["items"]
            group("approval", "Approvals", [{"id": r["id"], "title": f"{r['number']} {r['title']}",
                                             "subtitle": f"{r['type_label']}, {r['status']}",
                                             "link": f"/approvals?request={r['id']}"} for r in found])
        return {"query": term, "groups": groups, "total": sum(len(g["items"]) for g in groups)}


