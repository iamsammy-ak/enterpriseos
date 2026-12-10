"""Approvals: policies, multi-step chains and the only code path that can approve anything.

A business record (purchase order, requisition, expense, leave request) or a proposed change (budget, salary,
employee record, supplier payment, approval policy) is approved only by :meth:`ApprovalService.decide`, called by a
person whose role the policy names for the current step and who is not the requester. There is no force flag and
no caller (UI, agent, workflow, import, webhook) has another route: the owning services react to the decision
through handlers registered here, and database triggers refuse the approved state without an approved request.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..errors import Conflict, Invalid, NotFound
from ..permissions import APPROVER_ROLES, ROLE_NAMES, Principal
from ..store.db import dumps, loads
from ..util import fmt_eur, new_id, r2
from .base import Service, like

REQUEST_TYPES = {
    "purchase_order": "Purchase order",
    "purchase_requisition": "Purchase requisition",
    "expense": "Expense",
    "leave": "Leave request",
    "budget": "Budget change",
    "salary_change": "Salary change",
    "employee_change": "Employee record change",
    "payment": "Supplier payment",
    "invoice": "Supplier invoice posting",
    "policy_change": "Approval policy change",
}
#: Roles that count as "the manager of a department" for department-manager steps.
MANAGER_ROLES = ("department_manager", "finance_manager", "hr_manager", "procurement_manager")
# (request type, name, min exclusive, max inclusive or None, approver roles in order)
DEFAULT_POLICIES: list[tuple[str, str, float, float | None, list[str]]] = [
    ("purchase_requisition", "Small requisitions", 0, 1000, []),
    ("purchase_requisition", "Requisitions above EUR 1,000", 1000, None, ["department_manager"]),
    ("purchase_order", "Purchase orders up to EUR 25,000", 0, 25000, ["procurement_manager"]),
    ("purchase_order", "Purchase orders above EUR 25,000", 25000, 100000, ["procurement_manager", "finance_manager"]),
    ("purchase_order", "Purchase orders above EUR 100,000", 100000, None,
     ["procurement_manager", "finance_manager", "executive"]),
    ("expense", "Small expenses", 0, 500, []),
    ("expense", "Expenses above EUR 500", 500, 5000, ["department_manager"]),
    ("expense", "Expenses above EUR 5,000", 5000, None, ["department_manager", "finance_manager"]),
    ("leave", "Leave requests", 0, None, ["department_manager"]),
    ("budget", "Budget changes", 0, None, ["executive"]),
    ("salary_change", "Salary changes", 0, None, ["finance_manager", "executive"]),
    ("employee_change", "Employee record changes", 0, None, ["hr_manager"]),
    ("payment", "Supplier payments up to EUR 10,000", 0, 10000, ["finance_manager"]),
    ("payment", "Supplier payments above EUR 10,000", 10000, None, ["finance_manager", "executive"]),
    ("invoice", "Supplier invoice posting", 0, None, ["finance_manager"]),
    ("policy_change", "Approval policy changes", 0, None, ["executive"]),
]

Handler = Callable[[dict[str, Any], str, Principal], None]


def band_text(min_amount: float, max_amount: float | None) -> str:
    if max_amount is None:
        return f"above {fmt_eur(min_amount)}" if min_amount else "any amount"
    if not min_amount:
        return f"up to {fmt_eur(max_amount)}"
    return f"above {fmt_eur(min_amount)} up to {fmt_eur(max_amount)}"


def rule_text(policy: dict[str, Any]) -> str:
    """One line describing a policy rule, stored on each request as a snapshot."""
    roles = policy["approver_roles"]
    chain = ", then ".join(ROLE_NAMES.get(r, r) for r in roles) if roles else "approved automatically"
    label = REQUEST_TYPES.get(policy["request_type"], policy["request_type"])
    return f"{label}, {band_text(policy['min_amount'], policy['max_amount'])}: {chain}"


class ApprovalService(Service):
    module = "approvals"

    def __init__(self, core: Any) -> None:
        super().__init__(core)
        self._handlers: dict[str, Handler] = {"policy_change": self._policy_change_decided}

    def register(self, request_type: str, handler: Handler) -> None:
        """Register the owning service's reaction to a decision (``approved``, ``rejected`` or ``withdrawn``)."""
        self._handlers[request_type] = handler

    # ------------------------------------------------------------------ policies
    @staticmethod
    def _policy(row: dict[str, Any]) -> dict[str, Any]:
        row["approver_roles"] = loads(row["approver_roles"], [])
        row["active"] = bool(row["active"])
        row["type_label"] = REQUEST_TYPES.get(row["request_type"], row["request_type"])
        row["rule"] = rule_text(row)
        row["approver_role_names"] = [ROLE_NAMES.get(r, r) for r in row["approver_roles"]]
        return row

    def seed_policies(self, company_id: str) -> None:
        now = self.now()
        self.db.insert_many("approval_policies", [
            {"id": f"pol_{company_id}_{i:02d}" if company_id != "novatech" else f"pol_{i:02d}",
             "company_id": company_id, "request_type": kind, "name": name, "min_amount": low, "max_amount": high,
             "approver_roles": dumps(roles), "active": 1, "position": i, "updated_at": now}
            for i, (kind, name, low, high, roles) in enumerate(DEFAULT_POLICIES, start=1)])

    def list_policies(self, p: Principal) -> list[dict[str, Any]]:
        rows = self.db.all("SELECT * FROM approval_policies WHERE company_id = ? ORDER BY request_type, min_amount",
                           (p.company_id,))
        return [self._policy(r) for r in rows]

    def policy_for(self, company_id: str, request_type: str, amount: float | None) -> dict[str, Any] | None:
        value = r2(amount)
        rows = self.db.all("SELECT * FROM approval_policies WHERE company_id = ? AND request_type = ? AND active = 1 "
                           "ORDER BY min_amount", (company_id, request_type))
        for row in rows:
            low, high = row["min_amount"], row["max_amount"]
            if (value > low or (low == 0 and value >= 0)) and (high is None or value <= high):
                return self._policy(row)
        return None

    def _validate_policy(self, data: dict[str, Any]) -> dict[str, Any]:
        roles = list(data.get("approver_roles") or [])
        bad = [r for r in roles if r not in APPROVER_ROLES]
        if bad:
            raise Invalid(f"Approver roles must be chosen from: {', '.join(APPROVER_ROLES)}. Not allowed: "
                          f"{', '.join(bad)}.")
        if len(set(roles)) != len(roles):
            raise Invalid("An approver role can appear only once in a chain.")
        low = r2(data.get("min_amount"))
        high = data.get("max_amount")
        high = None if high in (None, "") else r2(high)
        if low < 0 or (high is not None and high <= low):
            raise Invalid("The amount band is invalid: max_amount must be greater than min_amount.")
        return {"approver_roles": roles, "min_amount": low, "max_amount": high}

    def propose_policy_change(self, p: Principal, policy_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Propose a change to an approval rule. High risk: applied only after the executive approves it."""
        self.require(p, "approvals.policies.manage", action="approvals.policy.change",
                     what="change approval policies")
        policy = self.db.one("SELECT * FROM approval_policies WHERE id = ? AND company_id = ?",
                             (policy_id, p.company_id))
        if policy is None:
            raise NotFound("Approval policy")
        policy = self._policy(policy)
        merged = {"approver_roles": changes.get("approver_roles", policy["approver_roles"]),
                  "min_amount": changes.get("min_amount", policy["min_amount"]),
                  "max_amount": changes["max_amount"] if "max_amount" in changes else policy["max_amount"]}
        clean = self._validate_policy(merged)
        if "active" in changes and changes["active"] is not None:
            clean["active"] = 1 if changes["active"] else 0
        if "name" in changes and changes["name"]:
            clean["name"] = str(changes["name"]).strip()[:120]
        if policy["request_type"] == "policy_change" and not clean["approver_roles"]:
            raise Conflict("Changes to approval policies must always be approved by someone.")
        after = {**policy, **clean}
        with self.db.transaction():
            request = self.submit(p, request_type="policy_change", subject_type="approval_policy",
                                  subject_id=policy_id, title=f"Change approval rule: {policy['name']}",
                                  amount=None, department_id=p.department_id,
                                  payload={"policy_id": policy_id, "changes": clean, "before": policy["rule"],
                                           "after": rule_text(after)})
        return {"outcome": "submitted_for_approval", "approval": request, "policy": policy,
                "message": f"The change was submitted for approval ({request['number']}). The current rule stays "
                           "in force until it is approved."}

    def _policy_change_decided(self, request: dict[str, Any], outcome: str, p: Principal) -> None:
        if outcome != "approved":
            return
        payload = request.get("payload") or {}
        changes = dict(payload.get("changes") or {})
        if "approver_roles" in changes:
            changes["approver_roles"] = dumps(changes["approver_roles"])
        changes["updated_at"] = self.now()
        self.db.update("approval_policies", payload.get("policy_id"), changes)
        self.audit(p, "approvals.policy.changed", record_type="approval_policy", record_id=payload.get("policy_id"),
                   record_label=request["title"], detail=f"{payload.get('before')} -> {payload.get('after')}",
                   approval_status="approved")

    # ------------------------------------------------------------------ who may approve
    def _users_with_role(self, company_id: str, role: str, department_id: str | None) -> list[dict[str, Any]]:
        """People who can act on a step for ``role``; department-manager steps are limited to that department."""
        if role == "department_manager":
            marks = ", ".join("?" for _ in MANAGER_ROLES)
            return self.db.all(
                f"SELECT u.id, u.name, m.employee_id FROM memberships m JOIN users u ON u.id = m.user_id "
                f"JOIN employees e ON e.id = m.employee_id WHERE m.company_id = ? AND m.role IN ({marks}) "
                "AND e.department_id = ? ORDER BY u.name", [company_id, *MANAGER_ROLES, department_id])
        return self.db.all(
            "SELECT u.id, u.name, m.employee_id FROM memberships m JOIN users u ON u.id = m.user_id "
            "WHERE m.company_id = ? AND m.role = ? ORDER BY u.name", (company_id, role))

    def resolve_chain(self, company_id: str, roles: list[str], department_id: str | None,
                      requester_id: str | None) -> list[dict[str, Any]]:
        """Turn policy roles into concrete steps, escalating a step nobody but the requester could decide.

        Escalation goes to the executive, or to the finance manager when the requester is the executive. Two
        consecutive steps that end up with the same role are merged.
        """
        steps: list[dict[str, Any]] = []
        for role in roles:
            effective, escalated_from = role, None
            people = [u for u in self._users_with_role(company_id, role, department_id)
                      if u["employee_id"] != requester_id]
            if not people:
                for fallback in ("executive", "finance_manager"):
                    if fallback == role:
                        continue
                    people = [u for u in self._users_with_role(company_id, fallback, None)
                              if u["employee_id"] != requester_id]
                    if people:
                        effective, escalated_from = fallback, role
                        break
            if steps and steps[-1]["approver_role"] == effective and effective != "department_manager":
                continue
            steps.append({"approver_role": effective, "role_name": ROLE_NAMES.get(effective, effective),
                          "department_id": department_id if effective == "department_manager" else None,
                          "escalated_from": escalated_from, "approvers": [u["name"] for u in people],
                          "approver_ids": [u["id"] for u in people]})
        return steps

    def describe_chain(self, p: Principal, request_type: str, amount: float | None,
                       department_id: str | None = None, requester_id: str | None = None) -> dict[str, Any]:
        """What would happen if this were submitted now: the matching rule and who would have to approve."""
        policy = self.policy_for(p.company_id, request_type, amount)
        if policy is None:
            return {"required": True, "policy_rule": "No approval policy matches this request.", "steps": [],
                    "auto_approved": False, "blocked": True}
        steps = self.resolve_chain(p.company_id, policy["approver_roles"], department_id,
                                   requester_id if requester_id is not None else p.employee_id)
        public = [{k: s[k] for k in ("approver_role", "role_name", "escalated_from", "approvers")} for s in steps]
        return {"required": bool(steps), "policy_rule": policy["rule"], "steps": public,
                "auto_approved": not steps, "blocked": False}

    def _step_matches(self, p: Principal, step: dict[str, Any]) -> bool:
        if step["approver_role"] == "department_manager":
            return p.role in MANAGER_ROLES and bool(p.department_id) and step["department_id"] == p.department_id
        return p.role == step["approver_role"]

    # ------------------------------------------------------------------ submitting
    def submit(self, p: Principal, *, request_type: str, subject_type: str, subject_id: str | None, title: str,
               amount: float | None, department_id: str | None, requester_id: str | None = None,
               payload: dict[str, Any] | None = None, source: str | None = None) -> dict[str, Any]:
        """Create the approval request for a record or proposed change; auto-approve only if the policy says so."""
        if request_type not in REQUEST_TYPES:
            raise Invalid(f"Unknown approval request type '{request_type}'.")
        requester = requester_id or p.employee_id
        if not requester:
            raise Conflict("Only a person with an employee record can request approval.")
        policy = self.policy_for(p.company_id, request_type, amount)
        if policy is None:
            raise Conflict(f"No active approval policy covers a {REQUEST_TYPES[request_type].lower()} of "
                           f"{fmt_eur(amount)}; it cannot be submitted.")
        steps = self.resolve_chain(p.company_id, policy["approver_roles"], department_id, requester)
        if policy["approver_roles"] and not steps:
            raise Conflict("Nobody other than the requester is able to approve this request.")
        now = self.now()
        rid = new_id("apr")
        auto = not steps
        with self.db.transaction():
            number = self.next_number(p.company_id, "APR")
            self.db.insert("approval_requests", {
                "id": rid, "company_id": p.company_id, "number": number, "request_type": request_type,
                "subject_type": subject_type, "subject_id": subject_id, "title": title, "requester_id": requester,
                "department_id": department_id, "amount": None if amount is None else r2(amount),
                "status": "approved" if auto else "pending", "policy_id": policy["id"],
                "policy_rule": policy["rule"], "auto_approved": 1 if auto else 0,
                "payload": dumps(payload) if payload is not None else None, "channel": p.channel,
                "source": source or ("agent" if p.channel == "agent" else p.channel if p.channel != "ui" else "manual"),
                "submitted_at": now, "decided_at": now if auto else None})
            for position, step in enumerate(steps, start=1):
                self.db.insert("approval_steps", {
                    "id": new_id("aps"), "company_id": p.company_id, "request_id": rid, "position": position,
                    "approver_role": step["approver_role"], "department_id": step["department_id"],
                    "status": "pending" if position == 1 else "waiting", "escalated_from": step["escalated_from"]})
            self.audit(p, "approvals.submit", record_type=subject_type, record_id=subject_id, record_label=title,
                       result="success" if auto else "pending_approval",
                       approval_status="auto_approved" if auto else "pending",
                       detail=f"{number}: {policy['rule']}")
            request = self._get(p.company_id, rid)
            if auto:
                self._dispatch(request, "approved", p)
            else:
                self._notify_step(request, steps[0]["approver_ids"])
        return self._get(p.company_id, rid)

    def _notify_step(self, request: dict[str, Any], user_ids: list[str]) -> None:
        amount = f" ({fmt_eur(request['amount'])})" if request.get("amount") else ""
        for uid in user_ids:
            self.core.notifications.push(request["company_id"], uid, kind="approval",
                                         title=f"Approval needed: {request['title']}{amount}",
                                         body=f"{request['number']} from {request['requester_name']}. "
                                              f"{request['policy_rule']}.",
                                         link=f"/approvals?request={request['id']}", severity="action")

    def _dispatch(self, request: dict[str, Any], outcome: str, p: Principal) -> None:
        handler = self._handlers.get(request["request_type"])
        if handler is not None:
            handler(request, outcome, p)
        company_id = request["company_id"]
        event = {"request_id": request["id"], "number": request["number"], "request_type": request["request_type"],
                 "subject_type": request["subject_type"], "subject_id": request["subject_id"], "outcome": outcome,
                 "title": request["title"], "amount": request["amount"]}
        self.db.after_commit(lambda: self.core.events.emit("approval.decided", company_id, event, p))

    # ------------------------------------------------------------------ reading
    def _get(self, company_id: str, request_id: str) -> dict[str, Any]:
        row = self.db.one(
            "SELECT a.*, e.name AS requester_name, d.name AS department FROM approval_requests a "
            "LEFT JOIN employees e ON e.id = a.requester_id LEFT JOIN departments d ON d.id = a.department_id "
            "WHERE a.id = ? AND a.company_id = ?", (request_id, company_id))
        if row is None:
            raise NotFound("Approval request")
        return self._decorate([row], None)[0]

    def _decorate(self, rows: list[dict[str, Any]], p: Principal | None) -> list[dict[str, Any]]:
        if not rows:
            return rows
        marks = ", ".join("?" for _ in rows)
        steps = self.db.all(
            f"SELECT s.*, u.name AS decided_by_name FROM approval_steps s LEFT JOIN users u ON u.id = s.decided_by "
            f"WHERE s.request_id IN ({marks}) ORDER BY s.position", [r["id"] for r in rows])
        by_request: dict[str, list[dict[str, Any]]] = {}
        cache: dict[tuple[str, str | None], list[dict[str, Any]]] = {}
        for step in steps:
            by_request.setdefault(step["request_id"], []).append(step)
        for row in rows:
            row["payload"] = loads(row.get("payload"), None)
            row["auto_approved"] = bool(row["auto_approved"])
            row["type_label"] = REQUEST_TYPES.get(row["request_type"], row["request_type"])
            row["requester_name"] = row.get("requester_name") or "Unknown"
            chain = by_request.get(row["id"], [])
            current = None
            for step in chain:
                key = (step["approver_role"], step["department_id"])
                if key not in cache:
                    cache[key] = self._users_with_role(row["company_id"], step["approver_role"],
                                                       step["department_id"])
                people = [u for u in cache[key] if u["employee_id"] != row["requester_id"]]
                step["role_name"] = ROLE_NAMES.get(step["approver_role"], step["approver_role"])
                step["approvers"] = [u["name"] for u in people]
                step["approver_ids"] = [u["id"] for u in people]
                if step["status"] == "pending":
                    current = step
            row["steps"] = chain
            row["current_step"] = current["position"] if current else None
            row["waiting_for"] = current["approvers"] if current else []
            row["waiting_for_role"] = current["role_name"] if current else None
            row["can_decide"] = bool(p and current and self._may_decide(p, row, current))
            row["can_withdraw"] = bool(p and row["status"] == "pending" and row["requester_id"] == p.employee_id)
        return rows

    def _may_decide(self, p: Principal, request: dict[str, Any], step: dict[str, Any]) -> bool:
        return (p.can("approvals.decide") and not p.is_automation and request["status"] == "pending"
                and request["requester_id"] != p.employee_id and self._step_matches(p, step))

    def _visibility(self, p: Principal) -> tuple[str, list[Any]]:
        if p.can("approvals.read_all"):
            return "1 = 1", []
        clauses = ["a.requester_id = ?"]
        params: list[Any] = [p.employee_id or ""]
        if p.can("approvals.decide"):
            if p.role != "department_manager":
                clauses.append("EXISTS (SELECT 1 FROM approval_steps s WHERE s.request_id = a.id "
                               "AND s.approver_role = ?)")
                params.append(p.role)
            if p.role in MANAGER_ROLES and p.department_id:
                clauses.append("EXISTS (SELECT 1 FROM approval_steps s WHERE s.request_id = a.id "
                               "AND s.approver_role = 'department_manager' AND s.department_id = ?)")
                params.append(p.department_id)
            clauses.append("EXISTS (SELECT 1 FROM approval_steps s WHERE s.request_id = a.id AND s.decided_by = ?)")
            params.append(p.user_id)
        return "(" + " OR ".join(clauses) + ")", params

    def _queue_clause(self, p: Principal) -> tuple[str, list[Any]]:
        """Pending requests whose current step ``p`` may decide."""
        if not p.can("approvals.decide"):
            return "0 = 1", []
        role_match = "s.approver_role = ?"
        params: list[Any] = [p.role]
        if p.role in MANAGER_ROLES and p.department_id:
            role_match = "(s.approver_role = ? OR (s.approver_role = 'department_manager' AND s.department_id = ?))"
            params.append(p.department_id)
        if p.role == "department_manager":
            role_match = "(s.approver_role = 'department_manager' AND s.department_id = ?)"
            params = [p.department_id or ""]
        clause = ("a.status = 'pending' AND a.requester_id <> ? AND EXISTS (SELECT 1 FROM approval_steps s "
                  f"WHERE s.request_id = a.id AND s.status = 'pending' AND {role_match})")
        return clause, [p.employee_id or "", *params]

    def list(self, p: Principal, *, scope: str = "all", status: str | None = None,
             request_type: str | None = None, q: str | None = None, sort: str | None = None,
             order: str | None = None, page: int = 1, page_size: int = 50) -> dict[str, Any]:
        """Requests ``p`` may see. ``scope``: ``to_decide`` (my queue), ``mine`` (I requested) or ``all``."""
        self.require(p, "approvals.request", "approvals.read_all", action="approvals.read", what="see approvals")
        visible, params = self._visibility(p)
        where = [f"a.company_id = ? AND {visible}"]
        params = [p.company_id, *params]
        if scope == "to_decide":
            clause, extra = self._queue_clause(p)
            where.append(clause)
            params.extend(extra)
        elif scope == "mine":
            where.append("a.requester_id = ?")
            params.append(p.employee_id or "")
        elif scope != "all":
            raise Invalid("scope must be 'to_decide', 'mine' or 'all'.")
        if status:
            where.append("a.status = ?")
            params.append(status)
        if request_type:
            where.append("a.request_type = ?")
            params.append(request_type)
        if q:
            where.append("(a.title LIKE ? ESCAPE '\\' OR a.number LIKE ? ESCAPE '\\' OR e.name LIKE ? ESCAPE '\\')")
            params.extend([like(q)] * 3)
        result = self.page(
            "SELECT a.*, e.name AS requester_name, d.name AS department",
            "FROM approval_requests a LEFT JOIN employees e ON e.id = a.requester_id "
            "LEFT JOIN departments d ON d.id = a.department_id WHERE " + " AND ".join(where), params,
            sort=sort, order=order, page=page, page_size=page_size, default_sort="submitted_at",
            sortable={"submitted_at": "a.submitted_at", "amount": "a.amount", "status": "a.status",
                      "number": "a.number", "type": "a.request_type", "requester": "e.name",
                      "department": "d.name"})
        result["items"] = self._decorate(result["items"], p)
        return result

    def counts(self, p: Principal) -> dict[str, int]:
        """Queue sizes for the navigation badge and the dashboard."""
        visible, params = self._visibility(p)
        base = f"FROM approval_requests a WHERE a.company_id = ? AND {visible}"
        args = [p.company_id, *params]
        out = {s: 0 for s in ("pending", "approved", "rejected", "withdrawn")}
        for row in self.db.all(f"SELECT a.status, COUNT(*) AS n {base} GROUP BY a.status", args):
            out[row["status"]] = row["n"]
        clause, extra = self._queue_clause(p)
        out["to_decide"] = int(self.db.scalar(
            f"SELECT COUNT(*) FROM approval_requests a WHERE a.company_id = ? AND {clause}", [p.company_id, *extra],
            0))
        out["mine_pending"] = int(self.db.scalar(
            "SELECT COUNT(*) FROM approval_requests WHERE company_id = ? AND requester_id = ? AND status = 'pending'",
            (p.company_id, p.employee_id or ""), 0))
        return out

    def get(self, p: Principal, request_id: str) -> dict[str, Any]:
        visible, params = self._visibility(p)
        row = self.db.one(
            "SELECT a.*, e.name AS requester_name, d.name AS department FROM approval_requests a "
            "LEFT JOIN employees e ON e.id = a.requester_id LEFT JOIN departments d ON d.id = a.department_id "
            f"WHERE (a.id = ? OR a.number = ?) AND a.company_id = ? AND {visible}",
            [request_id, request_id.upper(), p.company_id, *params])
        if row is None:
            if self.db.scalar("SELECT 1 FROM approval_requests WHERE (id = ? OR number = ?) AND company_id = ?",
                              (request_id, request_id.upper(), p.company_id)):
                raise self.deny(p, "approvals.read_all", "You are not allowed to see this approval request.",
                                action="approvals.read", record_type="approval_request", record_id=request_id)
            raise NotFound("Approval request")
        return self._decorate([row], p)[0]

    def for_subject(self, company_id: str, subject_type: str, subject_id: str) -> dict[str, Any] | None:
        """The latest approval request of a record (no permission check: callers already hold the record)."""
        row = self.db.one("SELECT id FROM approval_requests WHERE company_id = ? AND subject_type = ? "
                          "AND subject_id = ? ORDER BY submitted_at DESC, rowid DESC LIMIT 1",
                          (company_id, subject_type, subject_id))
        return self._get(company_id, row["id"]) if row else None

    def resolve_reference(self, company_id: str, reference: str) -> str | None:
        """The approval request meant by an approval number (APR-...) or by the number of its record
        (PO-, PR-, EXP-, LV-, INV-/BILL-). For a record: its latest request. No permission check."""
        ref = (reference or "").strip()
        row = self.db.one("SELECT id FROM approval_requests WHERE company_id = ? AND (id = ? OR number = ?)",
                          (company_id, ref, ref.upper()))
        if row:
            return row["id"]
        subjects = {"PO": ("purchase_orders", "purchase_order"), "PR": ("purchase_requisitions",
                                                                       "purchase_requisition"),
                    "EXP": ("expenses", "expense"), "LV": ("leave_requests", "leave_request"),
                    "INV": ("invoices", "invoice"), "BILL": ("invoices", "invoice")}
        table, subject = subjects.get(ref.upper().split("-")[0], (None, None))
        if table is None:
            return None
        record = self.db.one(f"SELECT id FROM {table} WHERE company_id = ? AND number = ?", (company_id, ref.upper()))
        if record is None:
            return None
        latest = self.db.one(
            "SELECT id FROM approval_requests WHERE company_id = ? AND subject_type = ? AND subject_id = ? "
            "ORDER BY status = 'pending' DESC, submitted_at DESC, rowid DESC LIMIT 1",
            (company_id, subject, record["id"]))
        return latest["id"] if latest else None

    def is_approved(self, company_id: str, subject_type: str, subject_id: str) -> bool:
        """True only if a request for this record is approved and every one of its steps is approved."""
        return bool(self.db.scalar(
            "SELECT 1 FROM approval_requests a WHERE a.company_id = ? AND a.subject_type = ? AND a.subject_id = ? "
            "AND a.status = 'approved' AND NOT EXISTS (SELECT 1 FROM approval_steps s WHERE s.request_id = a.id "
            "AND s.status <> 'approved')", (company_id, subject_type, subject_id)))

    # ------------------------------------------------------------------ deciding
    def decide(self, p: Principal, request_id: str, decision: str, comment: str | None = None) -> dict[str, Any]:
        """Approve or reject the current step as ``p``. Every refusal is audited."""
        if decision not in ("approve", "reject"):
            raise Invalid("decision must be 'approve' or 'reject'.")
        self.require(p, "approvals.decide", action="approvals.decide", what="decide approval requests")
        with self.db.transaction():
            request = self._get(p.company_id, self._resolve_id(p.company_id, request_id))
            label = f"{request['number']} {request['title']}"
            if request["status"] != "pending":
                raise Conflict(f"{request['number']} is already {request['status']}.")
            if request["requester_id"] == p.employee_id:
                raise self.deny(p, "approvals.decide", "You cannot decide your own request.",
                                action="approvals.decide", record_type=request["subject_type"],
                                record_id=request["subject_id"])
            step = next((s for s in request["steps"] if s["status"] == "pending"), None)
            if step is None:
                raise Conflict(f"{request['number']} has no step waiting for a decision.")
            if p.is_automation or not self._step_matches(p, step):
                raise self.deny(p, "approvals.decide",
                                f"{request['number']} is waiting for {step['role_name']}"
                                f"{' of the requesting department' if step['department_id'] else ''}; "
                                "your role cannot decide this step.", action="approvals.decide",
                                record_type=request["subject_type"], record_id=request["subject_id"])
            if decision == "reject" and not (comment or "").strip():
                raise Invalid("A comment is required when rejecting a request.")
            now = self.now()
            self.db.update("approval_steps", step["id"], {
                "status": "approved" if decision == "approve" else "rejected", "decided_by": p.user_id,
                "decided_at": now, "comment": (comment or "").strip() or None})
            following = [s for s in request["steps"] if s["position"] > step["position"]]
            if decision == "reject":
                for later in following:
                    self.db.update("approval_steps", later["id"], {"status": "skipped"})
                self.db.update("approval_requests", request["id"], {"status": "rejected", "decided_at": now})
                outcome = "rejected"
            elif following:
                self.db.update("approval_steps", following[0]["id"], {"status": "pending"})
                outcome = "pending"
            else:
                self.db.update("approval_requests", request["id"], {"status": "approved", "decided_at": now})
                outcome = "approved"
            self.audit(p, f"approvals.{decision}", record_type=request["subject_type"],
                       record_id=request["subject_id"], record_label=label, approval_status=outcome,
                       detail=f"Step {step['position']} ({step['role_name']}) "
                              f"{'approved' if decision == 'approve' else 'rejected'}"
                              f"{': ' + comment.strip() if comment and comment.strip() else ''}")
            updated = self._get(p.company_id, request["id"])
            if outcome == "pending":
                self._notify_step(updated, following[0]["approver_ids"])
            else:
                self._dispatch(updated, outcome, p)
                self._notify_requester(updated, outcome, p)
        return self.get(p, request["id"])

    def _resolve_id(self, company_id: str, request_id: str) -> str:
        row = self.db.one("SELECT id FROM approval_requests WHERE (id = ? OR number = ?) AND company_id = ?",
                          (request_id, request_id.upper(), company_id))
        if row is None:
            raise NotFound("Approval request")
        return row["id"]

    def _notify_requester(self, request: dict[str, Any], outcome: str, p: Principal) -> None:
        user = self.db.one("SELECT user_id FROM memberships WHERE company_id = ? AND employee_id = ?",
                           (request["company_id"], request["requester_id"]))
        if user:
            self.core.notifications.push(
                request["company_id"], user["user_id"], kind="approval",
                title=f"{request['number']} {outcome}: {request['title']}",
                body=f"Decided by {p.name}.", link=f"/approvals?request={request['id']}",
                severity="success" if outcome == "approved" else "warning")

    def withdraw(self, p: Principal, request_id: str) -> dict[str, Any]:
        """The requester takes back a pending request; the record returns to its previous state."""
        with self.db.transaction():
            request = self._get(p.company_id, self._resolve_id(p.company_id, request_id))
            if request["requester_id"] != p.employee_id:
                raise self.deny(p, "approvals.request", "Only the requester can withdraw a request.",
                                action="approvals.withdraw", record_type=request["subject_type"],
                                record_id=request["subject_id"])
            if request["status"] != "pending":
                raise Conflict(f"{request['number']} is already {request['status']}.")
            now = self.now()
            self.db.execute("UPDATE approval_steps SET status = 'skipped' WHERE request_id = ? "
                            "AND status IN ('pending', 'waiting')", (request["id"],))
            self.db.update("approval_requests", request["id"], {"status": "withdrawn", "decided_at": now})
            self.audit(p, "approvals.withdraw", record_type=request["subject_type"],
                       record_id=request["subject_id"], record_label=f"{request['number']} {request['title']}",
                       approval_status="withdrawn")
            self._dispatch(self._get(p.company_id, request["id"]), "withdrawn", p)
        return self.get(p, request["id"])
