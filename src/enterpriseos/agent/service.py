"""Agent conversations, runs, attachments and suggestions: the API-facing side of the orchestrator."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ..errors import Conflict, Invalid, NotFound
from ..llm.registry import DETERMINISTIC_LABEL
from ..permissions import Principal
from ..services.base import Service
from ..services.export import to_csv, to_xlsx
from ..store.db import dumps, loads
from ..util import new_id
from .orchestrator import Event, Orchestrator, RunState
from .schemas import RISKS, STAGES, ToolContext, approval_block
from .tools import registry

MAX_TEXT = 4000
TABLE_EXTENSIONS = (".csv", ".xlsx")
DOCUMENT_EXTENSIONS = (".txt", ".md", ".pdf", ".docx", ".json")
RUN_JSON = ("stages", "plan", "tools", "blocks", "pending", "confirmation", "context", "notes")
SUGGESTED = {
    "dashboard": ["platform.attention", "approvals.my_queue", "finance.overview", "operations.delayed_projects",
                  "cross.supplier_risk", "hr.on_leave", "projects.tasks_due", "hr.leave_balance"],
    "agent": ["finance.list_invoices", "hr.on_leave", "procurement.compare_quotations",
              "procurement.create_requisition", "operations.delayed_projects", "cross.recruitment_vs_budget",
              "cross.supplier_risk", "procurement.create_purchase_order", "projects.tasks_due",
              "hr.request_leave", "platform.capabilities"],
    "finance": ["finance.list_invoices", "finance.budget_vs_actual", "finance.financial_report", "finance.ageing",
                "cross.recruitment_vs_budget", "finance.record_expense", "finance.list_expenses"],
    "hr": ["hr.on_leave", "hr.attendance_report", "hr.new_joiners", "hr.headcount", "cross.headcount_vs_revenue",
           "hr.request_leave", "hr.leave_balance", "hr.recruitment_pipeline"],
    "procurement": ["procurement.compare_quotations", "procurement.create_requisition",
                    "procurement.list_purchase_orders", "procurement.create_purchase_order",
                    "procurement.overdue_deliveries", "cross.supplier_risk", "procurement.spend_analysis",
                    "procurement.list_requisitions"],
    "operations": ["operations.delayed_projects", "operations.bottlenecks", "operations.weekly_report",
                   "operations.kpis", "cross.department_scorecards", "projects.tasks_due"],
    "projects": ["projects.status", "projects.tasks_due", "operations.delayed_projects",
                 "projects.resource_allocation", "projects.create_task"],
    "sales": ["sales.pipeline", "sales.customer_summary", "finance.ageing", "projects.tasks_due"],
    "documents": ["documents.search", "knowledge.ask", "projects.tasks_due"],
    "integrations": ["integrations.status", "integrations.import_file", "knowledge.ask"],
    "workflows": ["workflows.status", "workflows.run", "approvals.my_queue"],
    "approvals": ["approvals.my_queue", "approvals.request_status", "approvals.decide"],
    "audit": ["platform.capabilities", "approvals.request_status"],
    "administration": ["platform.capabilities", "integrations.status", "workflows.status"],
}


class AgentService(Service):
    module = "agent"

    def __init__(self, core: Any) -> None:
        super().__init__(core)
        self.orchestrator = Orchestrator(core, self)

    # ------------------------------------------------------------------ engine and catalogue
    def engine(self) -> dict[str, Any]:
        status = self.core.models.status()
        return {"engine": status["engine"], "label": status["label"], "model": status["active"]}

    def tools(self, p: Principal) -> dict[str, Any]:
        """Every tool with its risk tier and whether the caller's role may use it."""
        self.require(p, "agent.use", action="agent.tools", what="use the agent")
        items = []
        for tool in registry.all_tools():
            entry = tool.describe()
            entry["permitted"] = tool.permitted(self.core, p)
            items.append(entry)
        return {"tools": items, "permitted": sum(1 for i in items if i["permitted"]), "total": len(items),
                "risk_tiers": list(RISKS), "stages": [{"index": i + 1, "key": key, "name": name}
                                                     for i, (key, name) in enumerate(STAGES)],
                "engine": self.engine()}

    def suggestions(self, p: Principal, module: str | None = None) -> dict[str, Any]:
        """Example prompts for a module, limited to what the caller's role can actually do."""
        self.require(p, "agent.use", action="agent.suggestions", what="use the agent")
        key = (module or "agent").lower().replace("-", "_")
        names = SUGGESTED.get(key) or SUGGESTED["agent"]
        out = []
        for name in names:
            tool = registry.REGISTRY.get(name)
            if tool and tool.examples and tool.permitted(self.core, p):
                out.append({"text": tool.examples[0], "tool": tool.name, "title": tool.title, "risk": tool.risk})
        return {"module": key, "suggestions": out[:6]}

    # ------------------------------------------------------------------ conversations
    def _conversation(self, p: Principal, conversation_id: str) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM agent_conversations WHERE id = ? AND company_id = ? AND user_id = ?",
                          (conversation_id, p.company_id, p.user_id))
        if row is None:
            raise NotFound("Conversation")
        return row

    def list_conversations(self, p: Principal) -> list[dict[str, Any]]:
        self.require(p, "agent.use", action="agent.conversations", what="use the agent")
        return self.db.all(
            "SELECT c.*, (SELECT COUNT(*) FROM agent_messages m WHERE m.conversation_id = c.id) AS message_count, "
            "(SELECT r.status FROM agent_runs r WHERE r.conversation_id = c.id ORDER BY r.created_at DESC, r.rowid "
            "DESC LIMIT 1) AS last_status FROM agent_conversations c WHERE c.company_id = ? AND c.user_id = ? "
            "ORDER BY c.updated_at DESC, c.rowid DESC", (p.company_id, p.user_id))

    def create_conversation(self, p: Principal, title: str | None = None, module: str | None = None) -> dict:
        self.require(p, "agent.use", action="agent.conversations", what="use the agent")
        cid, now = new_id("cnv"), self.now()
        self.db.insert("agent_conversations", {
            "id": cid, "company_id": p.company_id, "user_id": p.user_id,
            "title": (title or "New conversation").strip()[:120], "module": module, "created_at": now,
            "updated_at": now})
        return self.get_conversation(p, cid)

    def get_conversation(self, p: Principal, conversation_id: str) -> dict[str, Any]:
        conversation = self._conversation(p, conversation_id)
        rows = self.db.all("SELECT * FROM agent_messages WHERE conversation_id = ? ORDER BY created_at, rowid",
                           (conversation_id,))
        runs: dict[str, dict[str, Any]] = {}
        messages = []
        for row in rows:
            message = self._message(row)
            if row["run_id"] and row["role"] == "assistant":
                if row["run_id"] not in runs:
                    runs[row["run_id"]] = self.get_run(p, row["run_id"])
                message["run"] = runs[row["run_id"]]
            messages.append(message)
        conversation["messages"] = messages
        conversation["message_count"] = len(messages)
        return conversation

    def rename_conversation(self, p: Principal, conversation_id: str, title: str) -> dict[str, Any]:
        self._conversation(p, conversation_id)
        if not title.strip():
            raise Invalid("The title must not be empty.")
        self.db.update("agent_conversations", conversation_id, {"title": title.strip()[:120]})
        return self.get_conversation(p, conversation_id)

    def delete_conversation(self, p: Principal, conversation_id: str) -> dict[str, Any]:
        self._conversation(p, conversation_id)
        with self.db.transaction():
            for table in ("agent_messages", "agent_runs"):
                self.db.execute(f"DELETE FROM {table} WHERE conversation_id = ?", (conversation_id,))
            self.db.execute("DELETE FROM agent_conversations WHERE id = ?", (conversation_id,))
        return {"deleted": True, "id": conversation_id}

    @staticmethod
    def _message(row: dict[str, Any]) -> dict[str, Any]:
        return {"id": row["id"], "conversation_id": row["conversation_id"], "role": row["role"], "text": row["text"],
                "blocks": loads(row["blocks"], []), "run_id": row["run_id"],
                "attachments": loads(row["attachments"], []), "meta": loads(row["meta"], {}),
                "created_at": row["created_at"]}

    def _add_message(self, p: Principal, conversation_id: str, role: str, text: str, *, blocks: list | None = None,
                     run_id: str | None = None, attachments: list | None = None,
                     meta: dict[str, Any] | None = None) -> dict[str, Any]:
        mid, now = new_id("msg"), self.now()
        self.db.insert("agent_messages", {
            "id": mid, "company_id": p.company_id, "conversation_id": conversation_id, "role": role, "text": text,
            "blocks": dumps(blocks or []), "run_id": run_id, "attachments": dumps(attachments or []),
            "meta": dumps(meta or {}), "created_at": now})
        self.db.update("agent_conversations", conversation_id, {"updated_at": now})
        return self._message(self.db.one("SELECT * FROM agent_messages WHERE id = ?", (mid,)) or {})

    # ------------------------------------------------------------------ runs (called by the orchestrator)
    def create_run(self, p: Principal, state: RunState, ctx: ToolContext) -> None:
        self.db.insert("agent_runs", {
            "id": state.id, "company_id": p.company_id, "conversation_id": state.conversation_id,
            "user_id": p.user_id, "request_text": state.text, "status": "running", "engine": state.engine,
            "model": state.model, "context": dumps({"page": ctx.page, "attachments": ctx.attachments}),
            "created_at": self.now()})

    def _meta(self, state: RunState) -> dict[str, Any]:
        label = DETERMINISTIC_LABEL if state.engine == "deterministic" else f"Model: {state.model}"
        return {"engine": state.engine, "engine_label": label, "model": state.model, "status": state.status,
                "outcome": state.outcome, "intent": state.intent, "confidence": state.confidence,
                "suggestions": list(dict.fromkeys(state.suggestions))[:4]}

    def finish_run(self, p: Principal, state: RunState, ctx: ToolContext, new_blocks_from: int = 0) -> dict:
        """Persist the run and append the assistant message; returns the message with the run embedded."""
        done = state.status not in ("needs_input", "awaiting_confirmation")
        with self.db.transaction():
            stored = loads(self.db.scalar("SELECT context FROM agent_runs WHERE id = ?", (state.id,)), {}) or {}
            stored.update({"outcome": state.outcome, "suggestions": list(dict.fromkeys(state.suggestions))[:4],
                           "accessed": state.accessed})
            self.db.update("agent_runs", state.id, {
                "status": state.status, "intent": state.intent, "confidence": state.confidence,
                "engine": state.engine, "model": state.model, "stages": dumps(state.stages),
                "plan": dumps(state.plan), "tools": dumps(state.tools), "blocks": dumps(state.blocks),
                "reply": state.reply, "pending": dumps(state.pending) if state.pending else None,
                "confirmation": dumps(state.confirmation) if state.confirmation else None,
                "approval_request_id": state.approval_request_id, "context": dumps(stored),
                "notes": dumps(state.notes), "completed_at": self.now() if done else None})
            message = self._add_message(p, state.conversation_id, "assistant", state.reply,
                                        blocks=state.blocks[new_blocks_from:], run_id=state.id,
                                        meta=self._meta(state))
        message["run"] = self.get_run(p, state.id)
        return message

    def close_run(self, p: Principal, run: dict[str, Any], status: str, outcome: str, text: str) -> dict[str, Any]:
        """End a waiting run without executing anything (cancelled or expired)."""
        with self.db.transaction():
            context = {**(run["context"] or {}), "outcome": outcome}
            self.db.update("agent_runs", run["id"], {"status": status, "confirmation": None, "pending": None,
                                                     "context": dumps(context), "completed_at": self.now()})
            state = self.state_from({**run, "status": status})
            state.outcome = outcome
            message = self._add_message(p, run["conversation_id"], "assistant", text, run_id=run["id"],
                                        meta=self._meta(state))
        message["run"] = self.get_run(p, run["id"])
        return message

    def run_row(self, p: Principal, run_id: str) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM agent_runs WHERE id = ? AND company_id = ?", (run_id, p.company_id))
        if row is None:
            raise NotFound("Agent run")
        if row["user_id"] != p.user_id:
            raise self.deny(p, "agent.use", "This run belongs to another user; only they can see or confirm it.",
                            action="agent.run.access", record_type="agent_run", record_id=run_id)
        for key in RUN_JSON:
            row[key] = loads(row[key], [] if key in ("stages", "plan", "tools", "blocks", "notes") else None)
        row["context"] = row["context"] or {}
        return row

    def state_from(self, run: dict[str, Any]) -> RunState:
        context = run.get("context") or {}
        return RunState(
            id=run["id"], conversation_id=run["conversation_id"], text=run["request_text"], engine=run["engine"],
            model=run["model"], status=run["status"], outcome=context.get("outcome", "executed"),
            intent=run["intent"], confidence=run["confidence"], stages=list(run["stages"]), plan=list(run["plan"]),
            tools=list(run["tools"]), blocks=list(run["blocks"]), notes=list(run["notes"]),
            suggestions=list(context.get("suggestions", [])), pending=run["pending"],
            confirmation=run["confirmation"], approval_request_id=run["approval_request_id"],
            accessed=dict(context.get("accessed", {})))

    def get_run(self, p: Principal, run_id: str) -> dict[str, Any]:
        """A run with its stages, plan, tools and blocks; the approval status is read live."""
        run = self.run_row(p, run_id)
        context = run.pop("context")
        approval = None
        if run["approval_request_id"]:
            try:
                request = self.core.approvals._get(p.company_id, run["approval_request_id"])
            except NotFound:
                request = None
            if request:
                approval = approval_block(request)
                if run["status"] == "awaiting_approval" and request["status"] != "pending":
                    self.db.update("agent_runs", run["id"], {"status": "completed", "completed_at": self.now()})
                    run["status"] = "completed"
        confirmation = run.pop("confirmation")
        run.pop("pending")
        run.update({
            "outcome": context.get("outcome"), "suggestions": context.get("suggestions", []),
            "data_accessed": context.get("accessed", {}), "page": context.get("page", {}),
            "approval": approval, "approval_status": approval["status"] if approval else None,
            "engine_label": DETERMINISTIC_LABEL if run["engine"] == "deterministic" else f"Model: {run['model']}",
            "confirmation": None})
        if confirmation and run["status"] == "awaiting_confirmation":
            run["confirmation"] = {
                "tool": confirmation["tool"], "summary": confirmation["summary"],
                "expires_at": confirmation["expires_at"],
                "expired": confirmation["expires_at"] < self.now(),
                "token": self.orchestrator.token(run["id"], p.user_id, confirmation["args_hash"])}
        return run

    def last_run(self, p: Principal, conversation_id: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT id FROM agent_runs WHERE conversation_id = ? AND company_id = ? AND user_id = ? "
                          "AND status <> 'running' ORDER BY created_at DESC, rowid DESC LIMIT 1",
                          (conversation_id, p.company_id, p.user_id))
        return self.run_row(p, row["id"]) if row else None

    def pending_question(self, p: Principal, conversation_id: str) -> dict[str, Any] | None:
        """The open clarifying question of the conversation's latest run, if it is still waiting."""
        run = self.last_run(p, conversation_id)
        if run and run["status"] == "needs_input" and run["pending"]:
            return run["pending"]
        return None

    # ------------------------------------------------------------------ sending a message
    def _attachments(self, p: Principal, ids: list[str]) -> list[dict[str, Any]]:
        out = []
        for attachment_id in ids:
            row = self.db.one("SELECT * FROM agent_attachments WHERE id = ? AND company_id = ? AND user_id = ?",
                              (attachment_id, p.company_id, p.user_id))
            if row is None:
                raise NotFound("Attachment")
            out.append({"id": row["id"], "filename": row["filename"], "kind": row["kind"],
                        "batch_id": row["batch_id"], "document_id": row["document_id"]})
        return out

    def send(self, p: Principal, conversation_id: str, text: str, *, page: dict[str, Any] | None = None,
             attachment_ids: list[str] | None = None, answer: dict[str, Any] | None = None) -> Iterator[Event]:
        """Handle one user message; yields the orchestrator's events (``run`` ... ``message``, ``done``)."""
        self.require(p, "agent.use", action="agent.send", what="use the agent")
        conversation = self._conversation(p, conversation_id)
        attachments = self._attachments(p, attachment_ids or [])
        text = (text or "").strip()
        if not text and answer and answer.get("value") is not None:
            text = str(answer.get("label") or answer["value"])
        if not text and attachments:
            text = "Process the attached file."
        if not text:
            raise Invalid("Write a request.")
        if len(text) > MAX_TEXT:
            raise Invalid(f"The request is too long (limit {MAX_TEXT} characters).")
        running = self.db.scalar("SELECT COUNT(*) FROM agent_runs WHERE conversation_id = ? AND status = 'running'",
                                 (conversation_id,), 0)
        if running:
            self.db.execute("UPDATE agent_runs SET status = 'failed', completed_at = ? WHERE conversation_id = ? "
                            "AND status = 'running'", (self.now(), conversation_id))
        if not self.db.scalar("SELECT 1 FROM agent_messages WHERE conversation_id = ? LIMIT 1", (conversation_id,)) \
                and conversation["title"] == "New conversation":
            self.db.update("agent_conversations", conversation_id, {"title": text[:60]})
        user_message = self._add_message(p, conversation_id, "user", text, attachments=attachments)
        return self.orchestrator.handle(p, conversation_id, text, page=page, attachments=attachments, answer=answer,
                                        user_message_id=user_message["id"])

    def send_collect(self, p: Principal, conversation_id: str, text: str, **kwargs: Any) -> dict[str, Any]:
        """The non-streaming variant: run everything and return the final message with its run."""
        message: dict[str, Any] = {}
        events = []
        for name, data in self.send(p, conversation_id, text, **kwargs):
            events.append(name)
            if name == "message":
                message = data
        if not message:
            raise Conflict("The agent produced no reply.")
        return {"conversation_id": conversation_id, "message": message, "run": message["run"], "events": events}

    def confirm(self, p: Principal, run_id: str, token: str) -> dict[str, Any]:
        self.require(p, "agent.use", action="agent.confirm", what="use the agent")
        return self.orchestrator.confirm(p, run_id, token)

    def cancel(self, p: Principal, run_id: str) -> dict[str, Any]:
        self.require(p, "agent.use", action="agent.cancel", what="use the agent")
        return self.orchestrator.cancel(p, run_id)

    # ------------------------------------------------------------------ attachments and block export
    def upload(self, p: Principal, filename: str, content: bytes) -> dict[str, Any]:
        """Attach a file to the next message. CSV/XLSX is staged for import; other files go to Documents."""
        self.require(p, "agent.use", action="agent.upload", what="use the agent")
        name = Path(filename or "upload").name
        ext = Path(name).suffix.lower()
        detected: dict[str, Any]
        batch_id = document_id = None
        if ext in TABLE_EXTENSIONS:
            batch = self.core.imports.stage(p, name, content, connector="agent")
            batch_id, kind = batch["id"], "table"
            detected = {"record_type": batch["record_type"], "rows": batch["total_rows"], "sheets": batch["sheets"],
                        "headers": batch["headers"]}
        elif ext in DOCUMENT_EXTENSIONS:
            document = self.core.documents.upload(p, name, content, source="agent")
            document_id, kind = document["id"], "document"
            detected = {"doc_type": document["doc_type"], "extracted": document["extracted"]}
        else:
            raise Invalid(f"Files of type '{ext or 'unknown'}' cannot be attached. Allowed: "
                          f"{', '.join(TABLE_EXTENSIONS + DOCUMENT_EXTENSIONS)}.")
        aid = new_id("att")
        self.db.insert("agent_attachments", {
            "id": aid, "company_id": p.company_id, "user_id": p.user_id, "filename": name, "ext": ext,
            "size": len(content), "kind": kind, "document_id": document_id, "batch_id": batch_id,
            "created_at": self.now()})
        return {"id": aid, "filename": name, "kind": kind, "size": len(content), "batch_id": batch_id,
                "document_id": document_id, "detected": detected}

    def export_block(self, p: Principal, run_id: str, index: int, fmt: str) -> tuple[bytes, str, str]:
        """A table block of a run as CSV or XLSX: ``(content, media type, file name)``."""
        run = self.run_row(p, run_id)
        if not 0 <= index < len(run["blocks"]) or run["blocks"][index].get("type") != "table":
            raise NotFound("Table block")
        block = run["blocks"][index]
        columns = [(c["key"], c["label"]) for c in block["columns"]]
        name = "".join(ch if ch.isalnum() else "-" for ch in block["title"].lower()).strip("-")[:60] or "table"
        self.audit(p, "agent.export", record_type="agent_run", record_id=run_id, record_label=block["title"],
                   data_accessed={"rows": len(block["rows"]), "format": fmt})
        if fmt == "csv":
            return to_csv(block["rows"], columns), "text/csv; charset=utf-8", f"{name}.csv"
        if fmt == "xlsx":
            return (to_xlsx([(block["title"], columns, block["rows"])]),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{name}.xlsx")
        raise Invalid("format must be 'csv' or 'xlsx'.")
