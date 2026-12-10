"""The workflow engine: stored node graphs executed step by step through the service layer.

A run walks the graph from its trigger. ``action`` nodes call an executor from :mod:`.nodes`; ``condition`` nodes
choose an edge; an ``approval`` node pauses the run (``waiting_approval``) until the approval request is decided by
a person who is allowed to decide it; ``end`` finishes the run. Every step is recorded with its output or its error.

A manual run executes as the user who started it; a run started by a domain event executes as the restricted
``workflow`` identity. Either way the steps call the same services as the UI, so a workflow cannot do anything its
principal could not do, and it can never grant an approval.
"""

from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from ..errors import Conflict, DomainError, Invalid, NotFound
from ..permissions import Principal
from ..services.base import Service
from ..store.db import dumps, loads
from ..util import fold, new_id
from .nodes import ACTIONS, StepContext, evaluate
from .templates import BY_KEY, EVENT_LABELS, EVENT_SUBJECTS, TEMPLATES

log = logging.getLogger(__name__)

NODE_TYPES = ("trigger", "action", "condition", "approval", "end")
CATEGORIES = ("finance", "hr", "procurement", "general")
#: Who may read the details (outputs, errors, record) of runs in a category besides people who may run it.
READERS = {"finance": "finance.read", "hr": "hr.records.read", "procurement": "procurement.read"}
OWNERS = {"finance": "finance_manager", "hr": "hr_manager", "procurement": "procurement_manager"}
SUBJECTS = {
    "invoice": ("invoices", "number", "Invoice"), "expense": ("expenses", "number", "Expense"),
    "purchase_requisition": ("purchase_requisitions", "number", "Purchase requisition"),
    "leave_request": ("leave_requests", "number", "Leave request"), "supplier": ("suppliers", "name", "Supplier"),
    "employee": ("employees", "name", "Employee"),
}
SKIPPED_SOURCES = ("import:", "simulated:", "seed")
MAX_NODES = 40
RUN_STATUSES = ("running", "completed", "failed", "waiting_approval", "rejected")


def validate_graph(graph: Any) -> dict[str, Any]:
    """Check a workflow graph and return it normalised; raises ``Invalid`` with the first problem found."""
    if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list):
        raise Invalid("A workflow graph needs a list of nodes and a list of edges.")
    nodes, edges = graph["nodes"], graph.get("edges") or []
    if not 2 <= len(nodes) <= MAX_NODES:
        raise Invalid(f"A workflow needs between 2 and {MAX_NODES} nodes.")
    ids: set[str] = set()
    clean_nodes = []
    for node in nodes:
        node_id, kind = str(node.get("id") or ""), node.get("type")
        if not node_id or node_id in ids:
            raise Invalid("Every node needs its own id.")
        if kind not in NODE_TYPES:
            raise Invalid(f"Node '{node_id}' has an unknown type; use one of: {', '.join(NODE_TYPES)}.")
        ids.add(node_id)
        clean = {"id": node_id, "type": kind, "label": str(node.get("label") or kind.title())[:80],
                 "config": node.get("config") if isinstance(node.get("config"), dict) else {},
                 "position": node.get("position") if isinstance(node.get("position"), dict) else {"x": 0, "y": 0}}
        if kind in ("action", "approval"):
            spec = ACTIONS.get(str(node.get("action") or ""))
            if spec is None or spec[2] != kind:
                allowed = ", ".join(sorted(k for k, v in ACTIONS.items() if v[2] == kind))
                raise Invalid(f"Node '{clean['label']}' needs one of these {kind} steps: {allowed}.")
            clean["action"] = node["action"]
        if kind == "trigger":
            event = node.get("event") or None
            if event is not None and event not in EVENT_SUBJECTS:
                raise Invalid(f"Unknown trigger event '{event}'. Available: {', '.join(EVENT_SUBJECTS)}.")
            subject = EVENT_SUBJECTS[event][0] if event else (node.get("subject") or None)
            if subject is not None and subject not in SUBJECTS:
                raise Invalid(f"Unknown record type '{subject}'. Available: {', '.join(SUBJECTS)}.")
            clean.update({"event": event, "subject": subject, "label": EVENT_LABELS.get(event, clean["label"])
                          if event else clean["label"]})
        if kind == "condition" and clean["config"].get("op", "==") not in ("==", "!=", "<", "<=", ">", ">="):
            raise Invalid(f"Condition '{clean['label']}' has an unknown comparison.")
        clean_nodes.append(clean)
    triggers = [n for n in clean_nodes if n["type"] == "trigger"]
    if len(triggers) != 1:
        raise Invalid("A workflow needs exactly one trigger node.")
    if not any(n["type"] == "end" for n in clean_nodes):
        raise Invalid("A workflow needs an end node.")
    by_id = {n["id"]: n for n in clean_nodes}
    clean_edges, outgoing = [], {n["id"]: [] for n in clean_nodes}
    for edge in edges:
        source, target = str(edge.get("source") or ""), str(edge.get("target") or "")
        if source not in by_id or target not in by_id:
            raise Invalid("An edge points to a node that does not exist.")
        if by_id[target]["type"] == "trigger" or by_id[source]["type"] == "end":
            raise Invalid("Edges cannot enter the trigger or leave an end node.")
        condition = edge.get("condition")
        if by_id[source]["type"] == "condition":
            if str(condition).lower() not in ("true", "false"):
                raise Invalid(f"Each edge leaving '{by_id[source]['label']}' must be marked true or false.")
            condition = str(condition).lower()
        else:
            condition = None
        clean = {"id": str(edge.get("id") or f"{source}-{target}"), "source": source, "target": target}
        if condition:
            clean["condition"] = condition
        clean_edges.append(clean)
        outgoing[source].append(clean)
    for node in clean_nodes:
        out = outgoing[node["id"]]
        if node["type"] == "condition":
            if sorted(e["condition"] for e in out) != ["false", "true"]:
                raise Invalid(f"Condition '{node['label']}' needs exactly one true edge and one false edge.")
        elif node["type"] != "end" and len(out) != 1:
            raise Invalid(f"'{node['label']}' needs exactly one outgoing connection.")
    state: dict[str, int] = {}

    def visit(node_id: str) -> None:  # depth-first search: a cycle would make a run endless
        if state.get(node_id) == 1:
            raise Invalid("The workflow contains a loop; steps must lead to an end node.")
        if state.get(node_id) == 2:
            return
        state[node_id] = 1
        for edge in outgoing[node_id]:
            visit(edge["target"])
        state[node_id] = 2

    visit(triggers[0]["id"])
    unreachable = [n["label"] for n in clean_nodes if n["id"] not in state]
    if unreachable:
        raise Invalid(f"These steps are not connected to the trigger: {', '.join(unreachable)}.")
    return {"nodes": clean_nodes, "edges": clean_edges}


class WorkflowService(Service):
    module = "workflows"

    def __init__(self, core: Any) -> None:
        super().__init__(core)
        core.events.subscribe(self.on_event)

    def stop(self) -> None:
        pass

    def forget_secrets(self) -> None:
        pass

    # ------------------------------------------------------------------ permissions
    @staticmethod
    def can_run(p: Principal, category: str) -> bool:
        return p.can("workflows.manage") or p.can(f"workflows.run.{category}")

    def _details(self, p: Principal, category: str, started_by: str | None) -> bool:
        """Whether ``p`` may see a run's record, outputs and errors (others see only names and statuses)."""
        reader = READERS.get(category)
        return (self.can_run(p, category) or started_by == p.user_id or (reader is not None and p.can(reader))
                or (reader is None and p.can("workflows.view")))

    # ------------------------------------------------------------------ definitions
    def catalogue(self, p: Principal) -> dict[str, Any]:
        """Everything the editor needs: node types, the available steps, trigger events and the templates."""
        self.require(p, "workflows.view", action="workflows.read", what="see workflows")
        return {
            "node_types": [
                {"type": "trigger", "label": "Trigger", "description": "Starts the run: an event or a manual start."},
                {"type": "action", "label": "Action", "description": "Calls a service."},
                {"type": "condition", "label": "Condition", "description": "Chooses the true or the false branch."},
                {"type": "approval", "label": "Approval", "description": "Waits for an approval decision."},
                {"type": "end", "label": "End", "description": "Finishes the run."}],
            "actions": [{"key": key, "label": label, "description": text, "type": kind, "subject": subject}
                        for key, (label, text, kind, subject, _) in ACTIONS.items()],
            "events": [{"event": event, "label": EVENT_LABELS[event], "subject": subject}
                       for event, (subject, _) in EVENT_SUBJECTS.items()],
            "subjects": [{"key": key, "label": label} for key, (_, _, label) in SUBJECTS.items()],
            "categories": list(CATEGORIES),
            "operators": ["==", "!=", "<", "<=", ">", ">="],
            "templates": [{"key": t["key"], "name": t["name"], "description": t["description"],
                           "category": t["category"], "trigger_event": t["trigger_event"], "graph": t["graph"]}
                          for t in TEMPLATES],
        }

    def _public(self, p: Principal, row: dict[str, Any], stats: dict[str, dict[str, Any]] | None = None,
                with_graph: bool = True) -> dict[str, Any]:
        graph = loads(row.pop("graph"), {"nodes": [], "edges": []})
        trigger = next((n for n in graph["nodes"] if n["type"] == "trigger"), {})
        row["active"] = bool(row["active"])
        row["trigger_label"] = EVENT_LABELS.get(row["trigger_event"], "Run manually")
        row["subject"] = trigger.get("subject")
        row["subject_label"] = SUBJECTS[trigger["subject"]][2] if trigger.get("subject") in SUBJECTS else None
        row["steps"] = [n["label"] for n in graph["nodes"] if n["type"] not in ("trigger", "end")]
        row["can_run"] = self.can_run(p, row["category"])
        row["can_manage"] = p.can("workflows.manage")
        info = (stats or {}).get(row["id"], {})
        row.update({"run_count": info.get("runs", 0), "failed_count": info.get("failed", 0),
                    "waiting_count": info.get("waiting", 0), "last_status": info.get("last_status"),
                    "last_run_at": info.get("last_run_at")})
        if with_graph:
            row["graph"] = graph
        return row

    def _stats(self, company_id: str) -> dict[str, dict[str, Any]]:
        stats = {r["workflow_id"]: r for r in self.db.all(
            "SELECT workflow_id, COUNT(*) AS runs, SUM(status = 'failed') AS failed, "
            "SUM(status = 'waiting_approval') AS waiting, MAX(started_at) AS last_run_at FROM workflow_runs "
            "WHERE company_id = ? GROUP BY workflow_id", (company_id,))}
        for row in self.db.all(
                "SELECT r.workflow_id, r.status FROM workflow_runs r JOIN (SELECT workflow_id, MAX(rowid) AS latest "
                "FROM workflow_runs WHERE company_id = ? GROUP BY workflow_id) m ON m.latest = r.rowid",
                (company_id,)):
            stats[row["workflow_id"]]["last_status"] = row["status"]
        return stats

    def list(self, p: Principal) -> list[dict[str, Any]]:
        self.require(p, "workflows.view", action="workflows.read", what="see workflows")
        rows = self.db.all("SELECT * FROM workflows WHERE company_id = ? ORDER BY name", (p.company_id,))
        stats = self._stats(p.company_id)
        return [self._public(p, row, stats, with_graph=False) for row in rows]

    def _row(self, company_id: str, workflow_id: str) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM workflows WHERE company_id = ? AND (id = ? OR template_key = ?)",
                          (company_id, workflow_id, workflow_id))
        if row is None:
            raise NotFound("Workflow")
        return row

    def get(self, p: Principal, workflow_id: str) -> dict[str, Any]:
        self.require(p, "workflows.view", action="workflows.read", what="see workflows")
        row = self._row(p.company_id, workflow_id)
        flow = self._public(p, row, self._stats(p.company_id))
        flow["recent_runs"] = self.list_runs(p, workflow_id=flow["id"], page_size=10)["items"]
        return flow

    def find(self, p: Principal, reference: str) -> dict[str, Any]:
        """A workflow by id, template key or (part of) its name."""
        self.require(p, "workflows.view", action="workflows.read", what="see workflows")
        rows = self.db.all("SELECT * FROM workflows WHERE company_id = ? ORDER BY name", (p.company_id,))
        wanted = fold(reference or "").replace("workflow", "").strip()
        match = next((r for r in rows if reference in (r["id"], r["template_key"])), None)
        if match is None and wanted:
            words = set(wanted.split())
            scored = [(len(words & set(fold(r["name"]).split())) + (2 if wanted in fold(r["name"]) else 0), r)
                      for r in rows]
            best = max(scored, key=lambda pair: pair[0], default=(0, None))
            match = best[1] if best[0] > 0 else None
        if match is None:
            raise NotFound("Workflow")
        return self._public(p, match, self._stats(p.company_id))

    def _values(self, data: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
        values: dict[str, Any] = {}
        if "name" in data or current is None:
            name = str(data.get("name") or "").strip()
            if len(name) < 3:
                raise Invalid("Give the workflow a name of at least three characters.")
            values["name"] = name[:120]
        if "description" in data:
            values["description"] = str(data.get("description") or "")[:500]
        if "category" in data or current is None:
            category = str(data.get("category") or "general")
            if category not in CATEGORIES:
                raise Invalid(f"category must be one of: {', '.join(CATEGORIES)}.")
            values["category"] = category
        if "graph" in data or current is None:
            graph = validate_graph(data.get("graph"))
            trigger = next(n for n in graph["nodes"] if n["type"] == "trigger")
            values["graph"] = dumps(graph)
            values["trigger_event"] = trigger.get("event")
        if "active" in data and data["active"] is not None:
            values["active"] = 1 if data["active"] else 0
        return values

    def create(self, p: Principal, data: dict[str, Any]) -> dict[str, Any]:
        """Create a workflow from a graph, or from a template when ``template_key`` is given."""
        self.require(p, "workflows.manage", action="workflows.create", what="create workflows")
        template = BY_KEY.get(str(data.get("template_key") or ""))
        if data.get("template_key") and template is None:
            raise Invalid(f"Unknown template. Available: {', '.join(BY_KEY)}.")
        if template is not None:
            data = {"name": data.get("name") or f"{template['name']} (copy)", "description": template["description"],
                    "category": template["category"], "graph": data.get("graph") or template["graph"],
                    "active": data.get("active", False)}
        values = self._values(data)
        wid = new_id("wf")
        now = self.now()
        with self.db.transaction():
            self.db.insert("workflows", {
                "id": wid, "company_id": p.company_id, "description": "", "active": 0,
                "template_key": None, "created_by": p.name, "created_at": now, "updated_at": now, **values})
            self.audit(p, "workflows.create", record_type="workflow", record_id=wid, record_label=values["name"],
                       detail="Created from a template." if template else "Created.")
        return self.get(p, wid)

    def update(self, p: Principal, workflow_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        self.require(p, "workflows.manage", action="workflows.update", what="change workflows")
        with self.db.transaction():
            row = self._row(p.company_id, workflow_id)
            values = self._values(changes, row)
            if not values:
                raise Invalid("Nothing to change.")
            values["updated_at"] = self.now()
            self.db.update("workflows", row["id"], values)
            self.audit(p, "workflows.update", record_type="workflow", record_id=row["id"], record_label=row["name"],
                       detail=f"Changed: {', '.join(sorted(k for k in values if k != 'updated_at'))}")
        return self.get(p, row["id"])

    def delete(self, p: Principal, workflow_id: str) -> dict[str, Any]:
        self.require(p, "workflows.manage", action="workflows.delete", what="delete workflows")
        with self.db.transaction():
            row = self._row(p.company_id, workflow_id)
            if self.db.scalar("SELECT 1 FROM workflow_runs WHERE workflow_id = ? AND status = 'waiting_approval'",
                              (row["id"],)):
                raise Conflict("Runs of this workflow are waiting for an approval; deactivate it instead.")
            self.db.execute("DELETE FROM workflows WHERE id = ?", (row["id"],))
            self.audit(p, "workflows.delete", record_type="workflow", record_id=row["id"], record_label=row["name"],
                       detail="Deleted; its run history is kept.")
        return {"deleted": True, "id": row["id"]}

    # ------------------------------------------------------------------ runs: reading
    def _run_public(self, p: Principal, run: dict[str, Any], categories: dict[str, str]) -> dict[str, Any]:
        category = categories.get(run["workflow_id"], "general")
        context = loads(run.pop("context"), {})
        run["category"] = category
        run["restricted"] = not self._details(p, category, run["started_by"])
        run["summary"] = self._summary(run, context)
        if run["restricted"]:
            run.update({"subject_label": None, "subject_id": None, "error": None, "waiting_approval_id": None,
                        "summary": f"{run['workflow_name']}: {run['status'].replace('_', ' ')}."})
        else:
            run["context"] = context
        return run

    @staticmethod
    def _summary(run: dict[str, Any], context: dict[str, Any]) -> str:
        name = run["workflow_name"] + (f" on {run['subject_label']}" if run["subject_label"] else "")
        status = run["status"]
        if status == "completed":
            return f"{name} completed. {context.get('summary') or ''}".strip()
        if status == "failed":
            return f"{name} failed: {run['error']}"
        if status == "waiting_approval":
            return (f"{name} is waiting for approval {context.get('approval_number') or ''}".rstrip()
                    + "; it continues when the request is decided.")
        if status == "rejected":
            return f"{name} stopped: {run['error'] or 'the approval request was rejected.'}"
        return f"{name} is {status}."

    def _categories(self, company_id: str) -> dict[str, str]:
        return {r["id"]: r["category"] for r in self.db.all("SELECT id, category FROM workflows WHERE company_id = ?",
                                                             (company_id,))}

    def list_runs(self, p: Principal, *, workflow_id: str | None = None, status: str | None = None, page: int = 1,
                  page_size: int = 50) -> dict[str, Any]:
        self.require(p, "workflows.view", action="workflows.runs.read", what="see workflow runs")
        where, params = ["company_id = ?"], [p.company_id]
        if workflow_id:
            where.append("workflow_id = ?")
            params.append(self._row(p.company_id, workflow_id)["id"])
        if status:
            if status not in RUN_STATUSES:
                raise Invalid(f"status must be one of: {', '.join(RUN_STATUSES)}.")
            where.append("status = ?")
            params.append(status)
        result = self.page("SELECT *", "FROM workflow_runs WHERE " + " AND ".join(where), params, sort=None,
                           order=None, sortable={"started_at": "started_at"}, default_sort="started_at", page=page,
                           page_size=page_size)
        categories = self._categories(p.company_id)
        result["items"] = [self._run_public(p, run, categories) for run in result["items"]]
        return result

    def get_run(self, p: Principal, run_id: str) -> dict[str, Any]:
        self.require(p, "workflows.view", action="workflows.runs.read", what="see workflow runs")
        row = self.db.one("SELECT * FROM workflow_runs WHERE id = ? AND company_id = ?", (run_id, p.company_id))
        if row is None:
            raise NotFound("Workflow run")
        run = self._run_public(p, row, self._categories(p.company_id))
        steps = self.db.all("SELECT * FROM workflow_run_steps WHERE run_id = ? ORDER BY position", (run_id,))
        for step in steps:
            step["output"] = None if run["restricted"] else loads(step["output"], {})
            if run["restricted"]:
                step["error"] = None
        run["steps"] = steps
        return run

    # ------------------------------------------------------------------ runs: starting
    def _resolve_subject(self, company_id: str, kind: str, reference: str) -> tuple[str, str]:
        table, label_column, label = SUBJECTS[kind]
        ref = str(reference or "").strip()
        row = self.db.one(f"SELECT id, {label_column} AS label FROM {table} WHERE company_id = ? AND (id = ? OR "
                          f"lower({label_column}) = lower(?))", (company_id, ref, ref))
        if row is None and kind in ("supplier", "employee") and len(ref) >= 3:
            rows = self.db.all(f"SELECT id, {label_column} AS label FROM {table} WHERE company_id = ? AND "
                               f"lower({label_column}) LIKE ? LIMIT 2", (company_id, f"%{ref.lower()}%"))
            row = rows[0] if len(rows) == 1 else None
        if row is None:
            raise NotFound(f"{label} '{ref}'")
        return row["id"], row["label"]

    def run(self, p: Principal, workflow_id: str, record: str | None = None) -> dict[str, Any]:
        """Run a workflow now as ``p``, on a record when the workflow works on one."""
        self.require(p, "workflows.view", action="workflows.run", what="run workflows")
        row = self._row(p.company_id, workflow_id)
        if not self.can_run(p, row["category"]):
            raise self.deny(p, f"workflows.run.{row['category']}",
                            f"Your role ({p.role.replace('_', ' ')}) is not allowed to run {row['category']} "
                            "workflows.", action="workflows.run", record_type="workflow", record_id=row["id"])
        graph = loads(row["graph"], {})
        trigger = next(n for n in graph["nodes"] if n["type"] == "trigger")
        kind = trigger.get("subject")
        subject_id = label = None
        if kind:
            if not record:
                raise Invalid(f"This workflow runs on a {SUBJECTS[kind][2].lower()}; say which one.")
            subject_id, label = self._resolve_subject(p.company_id, kind, record)
        elif record:
            raise Invalid("This workflow does not run on a record.")
        run_id = self._start(p.via("workflow"), row, graph, kind, subject_id, label, "manual", p.user_id, p.name)
        return self.get_run(p, run_id)

    def run_by_reference(self, p: Principal, workflow_ref: str, record_ref: str | None = None) -> dict[str, Any]:
        return self.run(p, self.find(p, workflow_ref)["id"], record_ref)

    def on_event(self, name: str, company_id: str, payload: dict[str, Any], principal: Principal) -> None:
        """Start active workflows triggered by a domain event, and resume runs waiting for a decided approval."""
        if name == "approval.decided":
            self._resume(company_id, payload)
            return
        if name not in EVENT_SUBJECTS:
            return
        if str(payload.get("source") or "").startswith(SKIPPED_SOURCES):
            return  # imported and simulated records do not start automation
        if name == "invoice.created" and (payload.get("type") != "AP" or payload.get("status") != "draft"):
            return  # "invoice received" means a supplier invoice that still has to be checked and posted
        kind, key = EVENT_SUBJECTS[name]
        subject_id = payload.get(key)
        if not subject_id:
            return
        rows = self.db.all("SELECT * FROM workflows WHERE company_id = ? AND active = 1 AND trigger_event = ?",
                           (company_id, name))
        if not rows:
            return
        actor = self.core.auth.automation(company_id, "workflow")
        label = payload.get("number") or payload.get("name") or subject_id
        for row in rows:
            try:
                self._start(actor, row, loads(row["graph"], {}), kind, subject_id, str(label), f"event:{name}",
                            actor.user_id, actor.name)
            except Exception:
                log.exception("workflow %s could not start on %s", row["id"], name)

    def _start(self, actor: Principal, row: dict[str, Any], graph: dict[str, Any], kind: str | None,
               subject_id: str | None, label: str | None, trigger: str, started_by: str, started_by_name: str) -> str:
        run_id = new_id("wfr")
        self.db.insert("workflow_runs", {
            "id": run_id, "company_id": row["company_id"], "workflow_id": row["id"], "workflow_name": row["name"],
            "status": "running", "trigger": trigger, "subject_type": kind, "subject_id": subject_id,
            "subject_label": label, "started_by": started_by, "started_by_name": started_by_name,
            "context": "{}", "source": "workflow" if actor.is_automation else "manual",
            "started_at": self.now()})
        start = next(n["id"] for n in graph["nodes"] if n["type"] == "trigger")
        self._execute(actor, run_id, row, graph, start, {})
        return run_id

    # ------------------------------------------------------------------ execution
    def _step(self, run: dict[str, Any], node: dict[str, Any], status: str, output: dict[str, Any] | None,
              error: str | None, started: float) -> None:
        position = int(self.db.scalar("SELECT COALESCE(MAX(position), 0) FROM workflow_run_steps WHERE run_id = ?",
                                      (run["id"],), 0)) + 1
        self.db.insert("workflow_run_steps", {
            "id": new_id("wfs"), "company_id": run["company_id"], "run_id": run["id"], "position": position,
            "node_id": node["id"], "node_type": node["type"], "label": node["label"], "action": node.get("action"),
            "status": status, "output": dumps(output) if output else None, "error": error,
            "started_at": self.now(), "duration_ms": int((time.perf_counter() - started) * 1000)})

    @staticmethod
    def _next(graph: dict[str, Any], node_id: str, branch: str | None = None) -> str | None:
        for edge in graph["edges"]:
            if edge["source"] == node_id and (branch is None or edge.get("condition") == branch):
                return edge["target"]
        return None

    def _execute(self, actor: Principal, run_id: str, flow: dict[str, Any], graph: dict[str, Any],
                 node_id: str | None, context: dict[str, Any]) -> None:
        """Walk the graph from ``node_id`` until the run ends, fails or has to wait."""
        run = self.db.one("SELECT * FROM workflow_runs WHERE id = ?", (run_id,)) or {}
        nodes = {n["id"]: n for n in graph["nodes"]}
        status, error, waiting = "completed", None, None
        for _ in range(MAX_NODES + 2):
            node = nodes.get(node_id or "")
            if node is None:
                break
            started = time.perf_counter()
            kind = node["type"]
            if kind == "trigger":
                self._step(run, node, "completed", {"trigger": run["trigger"], "record": run["subject_label"]},
                           None, started)
                node_id = self._next(graph, node["id"])
            elif kind == "end":
                self._step(run, node, "completed", None, None, started)
                break
            elif kind == "condition":
                result = evaluate(node.get("config") or {}, context)
                self._step(run, node, "completed", {"result": result}, None, started)
                node_id = self._next(graph, node["id"], "true" if result else "false")
            else:
                spec = ACTIONS.get(node.get("action") or "")
                try:
                    if spec is None:
                        raise Invalid(f"The step '{node['label']}' is not available in this version.")
                    output = spec[4](StepContext(self.core, actor, run["subject_type"], run["subject_id"], context,
                                                 node.get("config") or {}))
                except DomainError as exc:
                    status, error = "failed", exc.message
                    self._step(run, node, "failed", None, error, started)
                    break
                except Exception:
                    log.exception("workflow step %s failed unexpectedly", node.get("action"))
                    status, error = "failed", "This step failed unexpectedly; see the server log."
                    self._step(run, node, "failed", None, error, started)
                    break
                context.update(output)
                if kind == "approval" and output.get("approval_status") == "pending":
                    status, waiting = "waiting_approval", output.get("approval_request_id")
                    self._step(run, node, "waiting", output, None, started)
                    break
                if kind == "approval" and output.get("approval_status") in ("rejected", "withdrawn", "cancelled"):
                    status = "rejected"
                    error = f"Approval {output.get('approval_number')} was {output['approval_status']}."
                    self._step(run, node, "rejected", output, error, started)
                    break
                self._step(run, node, "completed", output, None, started)
                node_id = self._next(graph, node["id"])
        self._finish(actor, run, flow, status, error, context, node_id if status == "waiting_approval" else None,
                     waiting)

    def _finish(self, actor: Principal, run: dict[str, Any], flow: dict[str, Any], status: str, error: str | None,
                context: dict[str, Any], node_id: str | None, waiting: str | None) -> None:
        resting = status != "waiting_approval"
        with self.db.transaction():
            self.db.update("workflow_runs", run["id"], {
                "status": status, "error": error, "context": dumps(context), "current_node": node_id,
                "waiting_approval_id": waiting, "finished_at": self.now() if resting else None})
            run = {**run, "status": status, "error": error}
            summary = self._summary(run, context)
            self.core.audit.record(
                actor, "workflows.run", module="workflows", record_type="workflow_run", record_id=run["id"],
                record_label=run["workflow_name"], detail=summary[:400],
                result={"completed": "success", "failed": "failed", "rejected": "rejected"}.get(status, "pending"),
                approval_status="pending" if status == "waiting_approval" else None)
            if status == "failed":
                users = {r["user_id"] for r in self.db.all(
                    "SELECT user_id FROM memberships WHERE company_id = ? AND role IN ('administrator', ?)",
                    (run["company_id"], OWNERS.get(flow["category"], "administrator")))}
                if not run["started_by"].startswith("system:"):
                    users.add(run["started_by"])
                for user in sorted(users):
                    self.core.notifications.push(
                        run["company_id"], user, kind="workflow", severity="error",
                        title=f"Workflow failed: {run['workflow_name']}",
                        body="Open the run to see the step that failed.", link=f"/workflows?run={run['id']}",
                        source="workflow")
        if resting:
            event = "workflow.failed" if status == "failed" else "workflow.completed"
            self.core.events.emit(event, run["company_id"], {
                "run_id": run["id"], "workflow": run["workflow_name"], "status": status,
                "record": run["subject_label"]}, actor)

    def _resume(self, company_id: str, payload: dict[str, Any]) -> None:
        """Continue the runs that were waiting for the approval request that has just been decided."""
        runs = self.db.all("SELECT * FROM workflow_runs WHERE company_id = ? AND status = 'waiting_approval' "
                           "AND waiting_approval_id = ?", (company_id, payload.get("request_id") or ""))
        for run in runs:
            try:
                flow = self.db.one("SELECT * FROM workflows WHERE id = ?", (run["workflow_id"],))
                if run["started_by"].startswith("system:"):
                    actor = self.core.auth.automation(company_id, "workflow")
                else:
                    actor = self.core.auth.principal(run["started_by"], company_id, channel="workflow")
                context = loads(run["context"], {})
                outcome = str(payload.get("outcome") or "")
                context["approval_status"] = outcome
                step = self.db.one("SELECT id, output FROM workflow_run_steps WHERE run_id = ? AND status = "
                                   "'waiting' ORDER BY position DESC LIMIT 1", (run["id"],))
                approved = outcome == "approved"
                if step:
                    self.db.update("workflow_run_steps", step["id"], {
                        "output": dumps({**loads(step["output"], {}), "approval_status": outcome}),
                        "status": "completed" if approved else "rejected",
                        "error": None if approved else f"Approval {payload.get('number')} was {outcome}."})
                if flow is None or not approved:
                    reason = (f"Approval {payload.get('number')} was {outcome}." if flow is not None
                              else "The workflow was deleted while the run was waiting.")
                    self._finish(actor, run, flow or {"category": "general"}, "rejected" if flow else "failed",
                                 reason, context, None, None)
                    continue
                graph = loads(flow["graph"], {})
                self._execute(actor, run["id"], flow, graph, self._next(graph, run["current_node"]), context)
            except Exception:
                log.exception("workflow run %s could not resume", run["id"])

    def install_templates(self, company_id: str, created_by: str) -> None:
        """Give a new company the seven template workflows."""
        now = self.now()
        self.db.insert_many("workflows", [{
            "id": new_id("wf"), "company_id": company_id, "name": template["name"],
            "description": template["description"], "template_key": template["key"],
            "category": template["category"], "trigger_event": template["trigger_event"],
            "graph": dumps(template["graph"]), "active": 1, "created_by": created_by, "created_at": now,
            "updated_at": now} for template in TEMPLATES])

    # ------------------------------------------------------------------ demo data
    def seed_demo(self, s: Any) -> None:
        """The seven template workflows and a run history built from the seeded records (including failures)."""
        db, company = self.db, "novatech"
        T = s.T
        flows = {}
        for index, template in enumerate(TEMPLATES):
            flows[template["key"]] = {
                "id": f"wf_{template['key']}", "company_id": company, "name": template["name"],
                "description": template["description"], "template_key": template["key"],
                "category": template["category"], "trigger_event": template["trigger_event"],
                "graph": dumps(template["graph"]), "active": 1, "created_by": "Marco Bellini",
                "created_at": s.ts(T - timedelta(days=120 - index), 10), "updated_at": s.ts(T - timedelta(days=30), 10)}
        db.insert_many("workflows", list(flows.values()))
        system = ("system:workflow", "Workflow engine (system)")
        runs: list[dict[str, Any]] = []
        steps: list[dict[str, Any]] = []

        def add(key: str, when: str, status: str, kind: str | None, subject_id: str | None, label: str | None, *,
                stop: str | None = None, error: str | None = None, who: tuple[str, str] = system,
                context: dict[str, Any] | None = None, approval: str | None = None, skip: tuple[str, ...] = ()) -> None:
            template = BY_KEY[key]
            run_id = s.nid("wfr")
            position = 0
            for node in template["graph"]["nodes"]:
                if node["id"] in skip:
                    continue
                position += 1
                state = "completed"
                if node["id"] == stop:
                    state = {"failed": "failed", "waiting_approval": "waiting", "rejected": "rejected"}[status]
                steps.append({"id": s.nid("wfs"), "company_id": company, "run_id": run_id, "position": position,
                              "node_id": node["id"], "node_type": node["type"], "label": node["label"],
                              "action": node.get("action"), "status": state, "output": None,
                              "error": error if node["id"] == stop and status != "waiting_approval" else None,
                              "started_at": when, "duration_ms": 4 + position * 3})
                if node["id"] == stop:
                    break
            runs.append({"id": run_id, "company_id": company, "workflow_id": flows[key]["id"],
                         "workflow_name": template["name"], "status": status,
                         "trigger": f"event:{template['trigger_event']}" if who == system else "manual",
                         "subject_type": kind, "subject_id": subject_id, "subject_label": label,
                         "started_by": who[0], "started_by_name": who[1], "context": dumps(context or {}),
                         "current_node": stop if status == "waiting_approval" else None,
                         "waiting_approval_id": approval, "error": error, "source": "seed", "started_at": when,
                         "finished_at": None if status == "waiting_approval" else when})

        def pending(subject_type: str) -> list[dict[str, Any]]:
            return db.all("SELECT id, number, subject_id, submitted_at FROM approval_requests WHERE company_id = ? "
                          "AND subject_type = ? AND status = 'pending' ORDER BY submitted_at", (company, subject_type))

        def numbers(table: str) -> dict[str, str]:
            return {r["id"]: r["number"] for r in db.all(f"SELECT id, number FROM {table} WHERE company_id = ?",
                                                         (company,))}

        for subject, key, table in (("leave_request", "leave_management", "leave_requests"),
                                    ("purchase_requisition", "purchase_approval", "purchase_requisitions"),
                                    ("expense", "expense_approval", "expenses")):
            labels = numbers(table)
            for request in pending(subject):
                add(key, request["submitted_at"], "waiting_approval", subject, request["subject_id"],
                    labels.get(request["subject_id"]), stop="approve", approval=request["id"],
                    context={"approval_request_id": request["id"], "approval_number": request["number"],
                             "approval_status": "pending"})
            done = db.all("SELECT subject_id, number, status, decided_at FROM approval_requests WHERE company_id = ? "
                          "AND subject_type = ? AND status IN ('approved', 'rejected') AND decided_at IS NOT NULL "
                          "ORDER BY decided_at DESC LIMIT 2", (company, subject))
            for request in done:
                rejected = request["status"] == "rejected"
                add(key, request["decided_at"], "rejected" if rejected else "completed", subject,
                    request["subject_id"], labels.get(request["subject_id"]), stop="approve" if rejected else None,
                    error=f"Approval {request['number']} was rejected." if rejected else None,
                    context={"approval_number": request["number"], "approval_status": request["status"]})
        matched = db.all("SELECT i.id, i.number, i.counterparty, i.issue_date, po.number AS po FROM invoices i JOIN "
                         "purchase_orders po ON po.id = i.po_id WHERE i.company_id = ? AND i.type = 'AP' AND i.status "
                         "<> 'draft' ORDER BY i.issue_date DESC LIMIT 4", (company,))
        for invoice in matched:
            add("invoice_processing", f"{invoice['issue_date']}T08:15:00Z", "completed", "invoice", invoice["id"],
                invoice["number"],
                context={"po_number": invoice["po"],
                         "summary": f"{invoice['number']} is posted and matched to {invoice['po']}."})
        unmatched = db.all("SELECT id, number, counterparty, issue_date FROM invoices WHERE company_id = ? AND type = "
                           "'AP' AND po_id IS NULL ORDER BY issue_date DESC LIMIT 2", (company,))
        for invoice in unmatched:
            add("invoice_processing", f"{invoice['issue_date']}T08:20:00Z", "failed", "invoice", invoice["id"],
                invoice["number"], stop="match",
                error=f"No matching purchase order for invoice {invoice['number']} from {invoice['counterparty']}.")
        joiners = db.all("SELECT id, name, hire_date FROM employees WHERE company_id = ? AND hire_date <= ? "
                         "ORDER BY hire_date DESC LIMIT 3", (company, T.isoformat()))
        for person in joiners:
            add("employee_onboarding", f"{person['hire_date']}T07:30:00Z", "completed", "employee", person["id"],
                person["name"], context={"summary": f"Created the onboarding tasks for {person['name']}."})
        sofia = ("usr_sofia_ricci", "Sofia Ricci")
        for months in (2, 1):
            day = (T.replace(day=1) - timedelta(days=28 * (months - 1))).replace(day=2)
            add("monthly_financial_reporting", s.ts(day, 7), "completed", None, None, None, who=sofia,
                context={"summary": "Financial report stored in Documents."})
        add("monthly_financial_reporting", s.ts(T - timedelta(days=6), 16, 40), "failed", None, None, None,
            who=("usr_marco_bellini", "Marco Bellini"), stop="report",
            error="Your role (administrator) is not allowed to see financial reports.")
        luca = ("usr_luca_ferraro", "Luca Ferraro")
        suppliers = {r["name"]: r["id"] for r in db.all("SELECT id, name FROM suppliers WHERE company_id = ?",
                                                         (company,))}
        for name, review in (("Meridian Logistics", True), ("Helvetia Components", False)):
            name = next((full for full in suppliers if full.startswith(name)), name)
            if name in suppliers:
                add("supplier_evaluation", s.ts(T - timedelta(days=9), 11), "completed", "supplier",
                    suppliers[name], name, who=luca, skip=() if review else ("review",),
                    context={"summary": f"Evaluated {name}" + ("; Procurement was asked to review the supplier."
                                                               if review else "; no review needed.")})
        db.insert_many("workflow_runs", sorted(runs, key=lambda r: r["started_at"]))
        db.insert_many("workflow_run_steps", steps)

