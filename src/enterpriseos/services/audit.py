"""The audit log: append-only, hash-chained, permission-filtered on read.

Each row stores ``hash = sha256(prev_hash | canonical JSON of the row)`` where ``prev_hash`` is the hash of the
previous row of the same company. SQLite triggers reject UPDATE and DELETE; :meth:`AuditService.verify` recomputes
the chain so tampering that bypasses the triggers (editing the file directly) is still detected.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from ..errors import Invalid
from ..permissions import Principal
from ..store.db import dumps, loads
from .base import Service, like

GENESIS = "0" * 64
HASHED_FIELDS = ("company_id", "seq", "timestamp", "user_id", "user_name", "role", "department_id", "channel",
                 "module", "action", "request_text", "plan", "tool", "record_type", "record_id", "record_label",
                 "data_accessed", "result", "approval_status", "detail")
RESULTS = ("success", "denied", "failed", "pending_approval", "simulated")
CHANNELS = ("ui", "agent", "workflow", "integration", "system")
MODULE_RECORD_TYPES = {
    "finance": ("invoice", "expense", "budget", "payment"),
    "hr": ("employee", "leave_request", "payroll_run", "job_opening", "candidate", "onboarding_task"),
    "procurement": ("purchase_order", "purchase_requisition", "supplier", "quotation", "delivery"),
}
MODULE_NAMES = {"finance": ("finance",), "hr": ("hr", "payroll"), "procurement": ("procurement",)}


def entry_hash(prev_hash: str, row: dict[str, Any]) -> str:
    canonical = json.dumps({k: row.get(k) for k in HASHED_FIELDS}, sort_keys=True, ensure_ascii=False,
                           separators=(",", ":"))
    return hashlib.sha256(f"{prev_hash}|{canonical}".encode()).hexdigest()


class AuditService(Service):
    module = "audit"

    # ------------------------------------------------------------------ writing
    def append(self, row: dict[str, Any]) -> None:
        """Append one row, completing ``seq``, ``prev_hash`` and ``hash``. ``row`` holds the hashed fields."""
        with self.db.transaction():
            last = self.db.one("SELECT seq, hash FROM audit_log WHERE company_id = ? ORDER BY seq DESC LIMIT 1",
                               (row["company_id"],))
            full = {k: row.get(k) for k in HASHED_FIELDS}
            full["seq"] = (last["seq"] + 1) if last else 1
            prev = last["hash"] if last else GENESIS
            full["prev_hash"] = prev
            full["hash"] = entry_hash(prev, full)
            self.db.insert("audit_log", full)

    def record(self, p: Principal, action: str, *, module: str, result: str = "success",
               record_type: str | None = None, record_id: str | None = None, record_label: str | None = None,
               detail: str | None = None, request_text: str | None = None, plan: list[str] | None = None,
               tool: str | None = None, data_accessed: Any = None, approval_status: str | None = None,
               channel: str | None = None) -> None:
        """Write an audit entry for ``p``. Never raises into the caller's business logic for bad optional data."""
        self.append({
            "company_id": p.company_id, "timestamp": self.now(), "user_id": p.user_id, "user_name": p.name,
            "role": p.role, "department_id": p.department_id, "channel": channel or p.channel, "module": module,
            "action": action, "request_text": request_text, "plan": dumps(plan) if plan else None, "tool": tool,
            "record_type": record_type, "record_id": record_id, "record_label": record_label,
            "data_accessed": dumps(data_accessed) if data_accessed else None, "result": result,
            "approval_status": approval_status, "detail": detail,
        })

    # ------------------------------------------------------------------ reading
    def _scope(self, p: Principal) -> tuple[str, list[Any]]:
        """SQL condition limiting rows to what ``p`` may see."""
        if p.can("audit.read_all"):
            return "1 = 1", []
        clauses: list[str] = []
        params: list[Any] = []
        if p.can("audit.read_own"):
            clauses.append("a.user_id = ?")
            params.append(p.user_id)
        if p.can("audit.read_dept") and p.department_id:
            clauses.append("a.department_id = ?")
            params.append(p.department_id)
        for area in ("finance", "hr", "procurement"):
            if p.can(f"audit.read_{area}"):
                modules = ", ".join(f"'{m}'" for m in MODULE_NAMES[area])
                types = ", ".join(f"'{t}'" for t in MODULE_RECORD_TYPES[area])
                clauses.append(f"(a.module IN ({modules}) OR a.record_type IN ({types}))")
        if not clauses:
            raise self.deny(p, "audit.read_own", "You are not allowed to read the audit log.", action="audit.read")
        return "(" + " OR ".join(clauses) + ")", params

    @staticmethod
    def _decode(row: dict[str, Any]) -> dict[str, Any]:
        row["plan"] = loads(row.get("plan"), None)
        row["data_accessed"] = loads(row.get("data_accessed"), None)
        return row

    def list(self, p: Principal, *, user_id: str | None = None, module: str | None = None,
             result: str | None = None, channel: str | None = None, date_from: str | None = None,
             date_to: str | None = None, q: str | None = None, record_type: str | None = None,
             record_id: str | None = None, sort: str | None = None, order: str | None = None, page: int = 1,
             page_size: int = 50) -> dict[str, Any]:
        scope, params = self._scope(p)
        where = [f"a.company_id = ? AND {scope}"]
        params = [p.company_id, *params]
        for column, value in (("user_id", user_id), ("module", module), ("result", result), ("channel", channel),
                              ("record_type", record_type), ("record_id", record_id)):
            if value:
                where.append(f"a.{column} = ?")
                params.append(value)
        if result and result not in RESULTS:
            raise Invalid(f"result must be one of: {', '.join(RESULTS)}.")
        if date_from:
            where.append("a.timestamp >= ?")
            params.append(date_from)
        if date_to:
            where.append("a.timestamp <= ?")
            params.append(date_to + "T23:59:59Z" if len(date_to) == 10 else date_to)
        if q:
            where.append("(a.action LIKE ? ESCAPE '\\' OR a.detail LIKE ? ESCAPE '\\' OR a.record_label LIKE ? "
                         "ESCAPE '\\' OR a.user_name LIKE ? ESCAPE '\\' OR a.request_text LIKE ? ESCAPE '\\')")
            params.extend([like(q)] * 5)
        result_page = self.page("SELECT a.*", "FROM audit_log a WHERE " + " AND ".join(where), params, sort=sort,
                                order=order, page=page, page_size=page_size, default_sort="timestamp",
                                sortable={"timestamp": "a.seq", "user": "a.user_name", "module": "a.module",
                                          "action": "a.action", "result": "a.result"})
        result_page["items"] = [self._decode(r) for r in result_page["items"]]
        return result_page

    def recent(self, p: Principal, limit: int = 12) -> list[dict[str, Any]]:
        """The latest entries ``p`` may see, without sign-in noise (dashboard "recent activity")."""
        scope, params = self._scope(p)
        rows = self.db.all(
            f"SELECT a.* FROM audit_log a WHERE a.company_id = ? AND {scope} AND a.module <> 'auth' "
            "AND a.result <> 'denied' ORDER BY a.seq DESC LIMIT ?", [p.company_id, *params, limit])
        return [self._decode(r) for r in rows]

    def filters(self, p: Principal) -> dict[str, Any]:
        """Distinct values for the filter controls, limited to rows ``p`` may see."""
        scope, params = self._scope(p)
        base = f"FROM audit_log a WHERE a.company_id = ? AND {scope}"
        args = [p.company_id, *params]
        users = self.db.all(f"SELECT DISTINCT a.user_id AS id, a.user_name AS name {base} ORDER BY a.user_name", args)
        modules = [r["module"] for r in self.db.all(f"SELECT DISTINCT a.module {base} ORDER BY a.module", args)]
        return {"users": users, "modules": modules, "results": list(RESULTS), "channels": list(CHANNELS)}

    def verify(self, p: Principal) -> dict[str, Any]:
        """Recompute the hash chain of the caller's company. Reports the first row that does not match."""
        self.require(p, "audit.verify", action="audit.verify", what="verify the audit chain")
        prev = GENESIS
        checked = 0
        expected_seq = 1
        problem: dict[str, Any] | None = None
        for row in self.db.all("SELECT * FROM audit_log WHERE company_id = ? ORDER BY seq", (p.company_id,)):
            checked += 1
            if row["seq"] != expected_seq:
                problem = {"seq": row["seq"], "reason": f"sequence gap: expected {expected_seq}"}
                break
            if row["prev_hash"] != prev or entry_hash(prev, row) != row["hash"]:
                problem = {"seq": row["seq"], "reason": "hash mismatch: this entry or an earlier one was altered"}
                break
            prev = row["hash"]
            expected_seq += 1
        ok = problem is None
        self.record(p, "audit.verify", module="audit", result="success" if ok else "failed",
                    detail=f"Chain verified: {checked} entries." if ok else f"Chain broken at entry {problem}")
        return {"ok": ok, "entries_checked": checked, "last_hash": prev if ok else None, "problem": problem}
