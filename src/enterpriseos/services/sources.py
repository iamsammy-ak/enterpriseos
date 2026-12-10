"""Records carry a ``source`` tag (``import:<batch>``, ``simulated:<connector>``...). This module removes
everything with a given tag in one go: the undo of an import and "disconnect and remove simulated records"."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..store.db import Database

# table -> child tables as (child table, foreign key column)
TAGGED: list[tuple[str, list[tuple[str, str]]]] = [
    ("payments", []),
    ("invoices", [("invoice_lines", "invoice_id"), ("payments", "invoice_id")]),
    ("expenses", []),
    ("budgets", []),
    ("deliveries", []),
    ("purchase_orders", [("po_lines", "po_id"), ("deliveries", "po_id")]),
    ("purchase_requisitions", [("requisition_lines", "requisition_id")]),
    ("quotations", [("quotation_lines", "quotation_id")]),
    ("deals", []),
    ("customers", []),
    ("suppliers", []),
    ("leave_requests", []),
    ("candidates", []),
    ("job_openings", []),
    ("onboarding_tasks", []),
    ("tasks", []),
    ("projects", [("milestones", "project_id"), ("allocations", "project_id")]),
    ("documents", []),
    ("employees", [("leave_balances", "employee_id")]),
    ("notifications", []),
    ("workflow_runs", [("workflow_run_steps", "run_id")]),
    ("ledger_entries", []),
]
LABELS = {"invoices": "invoices", "expenses": "expenses", "budgets": "budget lines", "customers": "customers",
          "suppliers": "suppliers", "purchase_orders": "purchase orders", "employees": "employees",
          "deals": "deals", "leave_requests": "leave requests", "documents": "documents", "tasks": "tasks",
          "candidates": "candidates", "quotations": "quotations", "deliveries": "deliveries"}


def counts(db: Database, company_id: str, tag: str) -> dict[str, int]:
    """How many records of each kind carry ``tag`` (ledger entries and notifications are not listed)."""
    out: dict[str, int] = {}
    for table, _ in TAGGED:
        if table in ("ledger_entries", "notifications", "payments", "workflow_runs"):
            continue
        n = int(db.scalar(f"SELECT COUNT(*) FROM {table} WHERE company_id = ? AND source = ?", (company_id, tag), 0))
        if n:
            out[table] = n
    return out


def dependents(db: Database, company_id: str, tag: str) -> list[str]:
    """Reasons why records with ``tag`` cannot be removed: other records, created since, rely on them."""
    args = (company_id, tag, tag)
    checks = [
        ("payments were recorded on {n} of the invoices",
         "SELECT COUNT(DISTINCT p.invoice_id) FROM payments p JOIN invoices i ON i.id = p.invoice_id "
         "WHERE i.company_id = ? AND i.source = ? AND p.source <> ?"),
        ("{n} invoices or purchase orders refer to the suppliers",
         "SELECT (SELECT COUNT(*) FROM invoices i JOIN suppliers s ON s.id = i.supplier_id WHERE s.company_id = ?1 "
         "AND s.source = ?2 AND i.source <> ?3) + (SELECT COUNT(*) FROM purchase_orders o JOIN suppliers s "
         "ON s.id = o.supplier_id WHERE s.company_id = ?1 AND s.source = ?2 AND o.source <> ?3)"),
        ("{n} invoices or deals refer to the customers",
         "SELECT (SELECT COUNT(*) FROM invoices i JOIN customers c ON c.id = i.customer_id WHERE c.company_id = ?1 "
         "AND c.source = ?2 AND i.source <> ?3) + (SELECT COUNT(*) FROM deals d JOIN customers c "
         "ON c.id = d.customer_id WHERE c.company_id = ?1 AND c.source = ?2 AND d.source <> ?3)"),
        ("{n} expenses, leave requests or tasks belong to the employees",
         "SELECT (SELECT COUNT(*) FROM expenses x JOIN employees e ON e.id = x.employee_id WHERE e.company_id = ?1 "
         "AND e.source = ?2 AND x.source <> ?3) + (SELECT COUNT(*) FROM leave_requests l JOIN employees e "
         "ON e.id = l.employee_id WHERE e.company_id = ?1 AND e.source = ?2 AND l.source <> ?3) + "
         "(SELECT COUNT(*) FROM tasks t JOIN employees e ON e.id = t.assignee_id WHERE e.company_id = ?1 "
         "AND e.source = ?2 AND t.source <> ?3)"),
        ("{n} of the purchase orders have left the draft state",
         "SELECT COUNT(*) FROM purchase_orders WHERE company_id = ?1 AND source = ?2 AND ?3 LIKE 'import:%' "
         "AND status NOT IN ('draft', 'cancelled')"),
        ("{n} approval requests for these records were already decided by someone",
         "SELECT COUNT(*) FROM approval_requests a WHERE a.company_id = ?1 AND a.source = ?2 AND ?3 LIKE 'import:%' "
         "AND a.auto_approved = 0 AND a.status IN ('approved', 'rejected')"),
    ]
    reasons = []
    for text, sql in checks:  # ?1 = company, ?2 = tag, ?3 = tag again (SQLite numbered parameters)
        n = int(db.scalar(sql, args, 0))
        if n:
            reasons.append(text.format(n=n))
    return reasons


def remove(db: Database, company_id: str, tag: str, files_dir: Path | None = None) -> dict[str, int]:
    """Delete every record tagged ``tag`` with its child rows, approval requests and ledger postings."""
    removed: dict[str, int] = {}
    with db.transaction():
        requests = [r["id"] for r in db.all("SELECT id FROM approval_requests WHERE company_id = ? AND source = ?",
                                            (company_id, tag))]
        for request_id in requests:
            db.execute("DELETE FROM approval_steps WHERE request_id = ?", (request_id,))
        db.execute("DELETE FROM approval_requests WHERE company_id = ? AND source = ?", (company_id, tag))
        documents: list[dict[str, Any]] = db.all("SELECT id, ext FROM documents WHERE company_id = ? AND source = ?",
                                                 (company_id, tag))
        for table, children in TAGGED:
            ids = [r["id"] for r in db.all(f"SELECT id FROM {table} WHERE company_id = ? AND source = ?",
                                           (company_id, tag))] if children else []
            for child, column in children:
                for record_id in ids:
                    db.execute(f"DELETE FROM {child} WHERE {column} = ?", (record_id,))
            count = db.execute(f"DELETE FROM {table} WHERE company_id = ? AND source = ?", (company_id, tag))
            if count and table not in ("ledger_entries", "notifications"):
                removed[table] = removed.get(table, 0) + count
    if files_dir is not None:
        for document in documents:
            (files_dir / f"{document['id']}{document['ext']}").unlink(missing_ok=True)
    return removed
