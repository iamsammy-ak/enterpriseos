"""Stage 7, result verification.

* Reads: tool-specific verifiers recompute counts and totals with a separately written query, and every table is
  checked for internal consistency (row count, totals against the sum of its rows).
* Writes: every record the tool reports is read back from the database and compared field by field with what the
  tool says it wrote.
* Integrations: a tool may only report an external effect when the connector acknowledged it; that is enforced
  where the connector is called, and the result status (``simulated``, ``not_connected``) is carried into the reply.
"""

from __future__ import annotations

from typing import Any

from .schemas import Tool, ToolContext, ToolResult

RECORD_TABLES = {
    "purchase_order": "purchase_orders", "purchase_requisition": "purchase_requisitions", "expense": "expenses",
    "invoice": "invoices", "leave_request": "leave_requests", "task": "tasks",
    "approval_request": "approval_requests", "import_batch": "import_batches", "workflow_run": "workflow_runs",
}


def _same(expected: Any, actual: Any) -> bool:
    if isinstance(expected, (int, float)) and not isinstance(expected, bool) and isinstance(actual, (int, float)):
        return abs(float(expected) - float(actual)) < 0.01
    return expected == actual


def verify(ctx: ToolContext, tool: Tool, args: Any, result: ToolResult) -> list[dict[str, Any]]:
    """All checks for one tool result; each is ``{check, expected, actual, ok}``."""
    checks: list[dict[str, Any]] = []
    if tool.verify is not None:
        checks += tool.verify(ctx, args, result)
    for block in result.blocks:
        if block.get("type") != "table":
            continue
        rows = block["rows"]
        checks.append({"check": f"row count of \"{block['title']}\"", "expected": block["row_count"],
                       "actual": len(rows), "ok": block["row_count"] == len(rows)})
        if block.get("totals") and not block["truncated"]:
            for key, total in block["totals"].items():
                values = [row.get(key) for row in rows]
                if total is None or not values or any(not isinstance(v, (int, float)) for v in values):
                    continue
                summed = round(sum(values), 2)
                checks.append({"check": f"total of {key} in \"{block['title']}\"", "expected": total,
                               "actual": summed, "ok": abs(summed - total) < 0.05})
    for rec in result.records:
        table = RECORD_TABLES.get(rec["type"])
        if table is None:
            continue
        row = ctx.core.db.one(f"SELECT * FROM {table} WHERE id = ? AND company_id = ?",
                              (rec["id"], ctx.p.company_id))
        if row is None:
            checks.append({"check": f"{rec['label']} exists", "expected": "record", "actual": "not found",
                           "ok": False})
            continue
        for name, expected in (rec.get("expect") or {}).items():
            checks.append({"check": f"{rec['label']}: {name} re-read", "expected": expected,
                           "actual": row.get(name), "ok": _same(expected, row.get(name))})
    return checks


def summarise(checks: list[dict[str, Any]]) -> tuple[bool, str]:
    """(all passed, one-line description) for the stage timeline."""
    if not checks:
        return True, "Nothing to verify for this step."
    failed = [c for c in checks if not c["ok"]]
    if failed:
        first = failed[0]
        return False, (f"{len(failed)} of {len(checks)} checks failed: {first['check']} (expected "
                       f"{first['expected']}, found {first['actual']}).")
    kinds = []
    if any("recomputed" in c["check"] or "recounted" in c["check"] for c in checks):
        kinds.append("figures recomputed with a second query")
    if any("re-read" in c["check"] for c in checks):
        kinds.append("records read back and compared field by field")
    if any("row count" in c["check"] or "total of" in c["check"] for c in checks):
        kinds.append("tables checked against their rows")
    return True, f"{len(checks)} checks passed: {'; '.join(kinds)}."
