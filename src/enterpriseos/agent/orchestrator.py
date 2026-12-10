"""The orchestration engine: one user request through nine recorded stages.

1 intent recognition, 2 context retrieval, 3 permission validation, 4 action planning, 5 tool selection,
6 execution, 7 result verification, 8 audit logging, 9 natural-language response. Each stage is recorded with
status, detail and duration and streamed as it finishes.

The agent has no privileged path. Every tool calls the service layer with the signed-in user's ``Principal`` (on
the ``agent`` channel), so permissions, approval chains and database guards apply exactly as in the UI. Writes
above the low-risk tier stop at an **action preview**; the confirmation is bound to the run, the user and a hash of
the previewed arguments, so what is executed is exactly what was shown.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import sqlite3
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from ..errors import Conflict, DomainError, PermissionDenied
from ..llm.base import LLMError
from ..permissions import Principal
from ..util import iso, new_id
from . import llm_planner, narrate, verify
from .entities import Entities, Lexicon, extract
from .intents import RULES, Match, concepts, entity_concepts, recognise, split_request
from .planner import Step, ask, fill, mode_for, plan_steps, validate
from .schemas import STAGES, Preview, Tool, ToolContext, ToolResult, fld, notice
from .tools import registry

if TYPE_CHECKING:
    from ..core import Core

log = logging.getLogger(__name__)

Event = tuple[str, dict[str, Any]]
CONFIDENT = 0.6
HINTS = {
    "procurement.create_purchase_order": "You can raise a purchase requisition instead, for example: \"Create a "
                                         "purchase requisition for 10 laptops\".",
    "hr.payroll_summary": "You can see your own payslips: \"Show my payslips\".",
    "finance.list_invoices": "You can see your own expenses: \"Show my expenses\".",
}
FOLLOW_UP = re.compile(r"(?i)^\s*(and|what about|how about|same for|also for|now for|for|in|only)\b")


@dataclass
class RunState:
    id: str
    conversation_id: str
    text: str
    engine: str = "deterministic"
    model: str | None = None
    status: str = "completed"
    outcome: str = "executed"
    intent: str | None = None
    confidence: float | None = None
    stages: list[dict[str, Any]] = field(default_factory=list)
    plan: list[dict[str, Any]] = field(default_factory=list)
    tools: list[dict[str, Any]] = field(default_factory=list)
    blocks: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    reply: str = ""
    pending: dict[str, Any] | None = None
    confirmation: dict[str, Any] | None = None
    approval_request_id: str | None = None
    accessed: dict[str, int] = field(default_factory=dict)
    summaries: list[str] = field(default_factory=list)
    result_statuses: list[str] = field(default_factory=list)


def args_hash(tool: str, args: dict[str, Any]) -> str:
    canonical = json.dumps({"tool": tool, "args": args}, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


class Orchestrator:
    def __init__(self, core: Core, store: Any) -> None:
        self.core = core
        self.store = store  # the AgentService: persistence of runs and messages

    # ------------------------------------------------------------------ small helpers
    def _stage(self, state: RunState, index: int, status: str, detail: str, started: float) -> Event:
        key, name = STAGES[index - 1]
        stage = {"index": index, "key": key, "name": name, "status": status, "detail": detail,
                 "duration_ms": int((time.perf_counter() - started) * 1000)}
        state.stages = [s for s in state.stages if s["index"] != index] + [stage]
        state.stages.sort(key=lambda s: s["index"])
        return "stage", stage

    @staticmethod
    def _running(index: int) -> Event:
        key, name = STAGES[index - 1]
        return "stage", {"index": index, "key": key, "name": name, "status": "running", "detail": "",
                         "duration_ms": 0}

    def token(self, run_id: str, user_id: str, digest: str) -> str:
        return self.core.auth.sign(f"confirm|{run_id}|{user_id}|{digest}")

    # ------------------------------------------------------------------ stage 1: what is being asked
    def _deterministic(self, text: str, whole: Entities, lexicon: Lexicon, ctx: ToolContext,
                       conversation_id: str) -> tuple[list[Step], str, Match | None]:
        today = ctx.today
        best = recognise(whole, today)
        parts = split_request(text)
        if len(parts) > 1:
            found: list[tuple[str, Entities, Match]] = []
            for part in parts:
                entities = extract(part, lexicon, today)
                match = recognise(entities, today)
                if match is None or match.confidence < CONFIDENT:
                    found = []
                    break
                found.append((part, entities, match))
            if found and len({m.intent for _, _, m in found}) > 1:
                steps = [Step(registry.get(m.intent), m.args, part, m.confidence, e) for part, e, m in found]
                names = ", ".join(f"{s.tool.title} ({s.confidence:.0%})" for s in steps)
                return steps, f"A request in {len(steps)} parts: {names}.", best
        if best is not None and best.confidence >= CONFIDENT:
            tool = registry.get(best.intent)
            return [Step(tool, best.args, text, best.confidence, whole)], (
                f"Recognised \"{tool.title}\" ({tool.name}) with confidence {best.confidence:.0%}."), best
        follow = self._follow_up(text, whole, ctx, conversation_id)
        if follow is not None:
            return [follow], f"Read as a follow-up to the previous request: \"{follow.tool.title}\".", best
        return [], "", best

    def _follow_up(self, text: str, e: Entities, ctx: ToolContext, conversation_id: str) -> Step | None:
        """"And for last month?" after a read: the previous tool again with the newly named period or record."""
        if not FOLLOW_UP.search(text) or not (e.period or e.departments or e.suppliers or e.customers or e.projects
                                              or e.employees):
            return None
        previous = self.store.last_run(ctx.p, conversation_id)
        if not previous or previous["status"] != "completed" or not previous["tools"]:
            return None
        last = previous["tools"][-1]
        tool = registry.REGISTRY.get(last["name"])
        if tool is None or tool.risk != "read":
            return None
        builder = next((rule.args for rule in RULES if rule.intent == tool.name), None)
        fresh = builder(e, concepts(e.norm) | entity_concepts(e), ctx.today) if builder else {}
        fresh = {k: v for k, v in fresh.items() if k in tool.args_model.model_fields and v is not None}
        if not fresh:
            return None
        return Step(tool, {**(last.get("args") or {}), **fresh}, text, 0.7, e)

    # ------------------------------------------------------------------ execution of one tool
    def _execute(self, ctx: ToolContext, tool: Tool, args: Any) -> tuple[ToolResult | None, str, str]:
        """Run a tool. Returns ``(result, status, message)`` with status executed, denied or failed."""
        try:
            return tool.run(ctx, args), "executed", ""
        except PermissionDenied as exc:
            if not exc.audited:
                self.core.audit.record(ctx.p, f"{tool.name}.denied", module="agent", result="denied", tool=tool.name,
                                       detail=f"{exc.message} (missing permission: {exc.permission})")
            return None, "denied", exc.message
        except DomainError as exc:
            return None, "failed", exc.message
        except sqlite3.IntegrityError as exc:
            return None, "failed", f"The database refused the change: {exc}."
        except Exception as exc:  # a tool must never take the conversation down
            log.exception("tool %s failed", tool.name)
            return None, "failed", f"The tool failed unexpectedly ({type(exc).__name__})."

    def _preview(self, ctx: ToolContext, tool: Tool, args: Any) -> Preview:
        if tool.preview is not None:
            return tool.preview(ctx, args)
        values = args.model_dump()
        return Preview(title=tool.title, summary=f"{tool.title}.",
                       fields=[fld(k.replace("_", " ").capitalize(), v) for k, v in values.items() if v is not None],
                       args=values)

    def _absorb(self, state: RunState, tool: Tool, result: ToolResult) -> None:
        state.blocks += result.blocks
        state.summaries.append(result.summary)
        state.result_statuses.append(result.status)
        state.suggestions += result.suggestions
        for key, count in result.accessed.items():
            state.accessed[key] = state.accessed.get(key, 0) + count
        if result.approval and result.approval.get("status") == "pending":
            state.approval_request_id = result.approval["id"]

    def _tool_entry(self, tool: Tool, args: dict[str, Any]) -> dict[str, Any]:
        return {"name": tool.name, "title": tool.title, "module": tool.module, "risk": tool.risk, "link": tool.link,
                "args": args, "status": "planned", "result_status": None, "summary": "", "duration_ms": 0,
                "checks": []}

    # ------------------------------------------------------------------ the nine stages
    def handle(self, p: Principal, conversation_id: str, text: str, *, page: dict[str, Any] | None = None,
               attachments: list[dict[str, Any]] | None = None, answer: dict[str, Any] | None = None,
               user_message_id: str = "") -> Iterator[Event]:
        """Process one user message; yields ``(event, data)`` pairs as the stages complete."""
        core = self.core
        agent = p.via("agent")
        state = RunState(id=new_id("run"), conversation_id=conversation_id, text=text)
        ctx = ToolContext(core=core, p=agent, today=core.clock.today(), text=text, page=page or {},
                          attachments=attachments or [], run_id=state.id)
        model = core.models.chat_model()
        if model is not None:
            state.engine, state.model = "model", f"{model.provider}:{model.model}"
        self.store.create_run(agent, state, ctx)
        yield "run", {"run_id": state.id, "conversation_id": conversation_id, "user_message_id": user_message_id,
                      "engine": state.engine, "model": state.model}

        # 1 ---------------------------------------------------------------- intent recognition
        started = time.perf_counter()
        yield self._running(1)
        lexicon = Lexicon(core.db, p.company_id)
        whole = extract(text, lexicon, ctx.today)
        whole.attachments = ctx.attachments
        steps: list[Step] = []
        detail, best = "", None
        pending = self.store.pending_question(agent, conversation_id)
        fresh = recognise(whole, ctx.today)
        resumes = pending and (answer or not (fresh and fresh.confidence >= 0.8 and fresh.intent != pending["tool"]))
        if resumes and pending:
            tool = registry.get(pending["tool"])
            step = Step(tool, dict(pending["args"]), text, 1.0, whole)
            value = answer.get("value") if answer and answer.get("field") in (None, pending["field"]) else None
            step.args.update(fill(step, pending["field"], text, whole, pending.get("options", []), value))
            steps = [step]
            detail = f"Continuing \"{tool.title}\" with your answer."
        elif model is not None:
            try:
                permitted = registry.permitted(core, agent)
                proposal = llm_planner.plan(model, ctx, permitted, whole)
                for item in proposal.steps:
                    tool = registry.get(item.tool)
                    steps.append(Step(tool, llm_planner.resolve_names(lexicon, item.args), text, 1.0, whole))
                detail = (f"Planned by the connected model ({state.model}): "
                          + (", ".join(s.tool.title for s in steps) or "no tool chosen") + ".")
                if not steps and proposal.question:
                    state.notes.append("model_question")
                    state.reply = proposal.question
                elif not steps:
                    state.notes.append(f"The model found no fitting tool: {proposal.cannot or 'no reason given'}")
            except LLMError as exc:
                state.engine = "deterministic"
                state.notes.append(f"The connected model failed ({exc.message}); the deterministic engine answered "
                                   "instead.")
                steps, detail, best = self._deterministic(text, whole, lexicon, ctx, conversation_id)
        else:
            steps, detail, best = self._deterministic(text, whole, lexicon, ctx, conversation_id)
        if steps:
            state.intent = steps[0].tool.name if len(steps) == 1 else "+".join(s.tool.name for s in steps)
            state.confidence = min(s.confidence for s in steps)
            yield self._stage(state, 1, "ok", detail, started)
        elif "model_question" in state.notes:
            state.notes.remove("model_question")
            yield self._stage(state, 1, "waiting", "The model needs one more detail from you.", started)
            yield from self._finish(agent, state, ctx, status="needs_input", outcome="question", from_stage=2,
                                    why="Waiting for your answer.")
            return
        else:
            closest = [best.intent, *best.alternatives] if best else []
            names = [registry.REGISTRY[n] for n in closest if n in registry.REGISTRY
                     and registry.REGISTRY[n].permitted(core, agent)][:3]
            state.suggestions = [t.examples[0] for t in names if t.examples] or [
                s["text"] for s in self.store.suggestions(agent, ctx.page.get("module"))["suggestions"][:3]]
            low = f" Best guess was \"{names[0].title}\" at {best.confidence:.0%}, below the threshold." \
                if best and names else ""
            yield self._stage(state, 1, "failed", "No capability matches this request with enough confidence."
                              + low, started)
            state.reply = narrate.not_understood(state.suggestions)
            state.blocks.append(notice(state.reply, "warning", "Request not understood"))
            yield "block", {"index": 0, "block": state.blocks[0]}
            yield from self._finish(agent, state, ctx, status="completed", outcome="not_understood", from_stage=2,
                                    why="Not applicable: the request was not understood.")
            return

        # 2 ---------------------------------------------------------------- context retrieval
        started = time.perf_counter()
        yield self._running(2)
        found = whole.summary()
        context = []
        if found:
            context.append("Recognised " + "; ".join(found))
        if ctx.page.get("module"):
            context.append(f"page context: {ctx.page['module']}"
                           + (f" / {ctx.page.get('record_type')} {ctx.page.get('record_id')}"
                              if ctx.page.get("record_id") else ""))
        if ctx.attachments:
            context.append(f"{len(ctx.attachments)} attached file(s)")
        yield self._stage(state, 2, "ok", "; ".join(context) + "." if context else
                          "No specific records or periods were named.", started)

        # 3 ---------------------------------------------------------------- permission validation
        started = time.perf_counter()
        yield self._running(3)
        allowed = [s for s in steps if s.tool.permitted(core, agent)]
        refused = [s for s in steps if s not in allowed]
        for step in refused:
            core.audit.record(agent, "agent.denied", module="agent", result="denied", tool=step.tool.name,
                              request_text=text, detail=f"Tool {step.tool.name} needs {step.tool.missing()}; role "
                                                        f"{p.role} does not hold it.")
            text_denied = narrate.denied(step.tool.title, step.tool.missing(), p.role, HINTS.get(step.tool.name))
            state.summaries.append(text_denied)
            state.blocks.append(notice(text_denied, "denied", "Permission denied"))
            entry = self._tool_entry(step.tool, step.args)
            entry.update(status="denied", summary=f"Missing permission: {step.tool.missing()}")
            state.tools.append(entry)
            yield "tool", entry
            yield "block", {"index": len(state.blocks) - 1, "block": state.blocks[-1]}
        if not allowed:
            yield self._stage(state, 3, "blocked", "Denied: " + "; ".join(
                f"{s.tool.name} needs {s.tool.missing()}" for s in refused) + ".", started)
            yield from self._finish(agent, state, ctx, status="denied", outcome="denied", from_stage=4,
                                    why="Not executed: permission denied.", audit_done=True)
            return
        steps = allowed
        yield self._stage(state, 3, "ok", "; ".join(
            f"{s.tool.name}: allowed ({s.tool.missing()})" for s in steps)
            + (f"; denied: {', '.join(s.tool.name for s in refused)}" if refused else "") + ".", started)

        # 4 ---------------------------------------------------------------- action planning
        started = time.perf_counter()
        yield self._running(4)
        autonomy = core.admin.autonomy(p.company_id)
        state.plan = plan_steps(steps, autonomy)
        entries = [self._tool_entry(s.tool, s.args) for s in steps]
        state.tools += entries
        yield "plan", {"steps": state.plan, "tools": [{k: e[k] for k in ("name", "title", "module", "risk")}
                                                      for e in entries]}
        yield self._stage(state, 4, "ok", f"{len(state.plan)} steps planned across {len(steps)} tool(s).", started)

        # 5 ---------------------------------------------------------------- tool selection (arguments)
        started = time.perf_counter()
        yield self._running(5)
        for step in steps:
            validate(step)
        incomplete = next((s for s in steps if s.missing or s.problem), None)
        if incomplete is not None and incomplete.problem:
            yield self._stage(state, 5, "failed", incomplete.problem, started)
            state.summaries.append(f"I could not run \"{incomplete.tool.title}\": {incomplete.problem}")
            state.blocks.append(notice(state.summaries[-1], "error"))
            yield "block", {"index": len(state.blocks) - 1, "block": state.blocks[-1]}
            yield from self._finish(agent, state, ctx, status="failed", outcome="failed", from_stage=6,
                                    why="Not executed: invalid arguments.")
            return
        if incomplete is not None:
            block = ask(ctx, incomplete)
            state.pending = {"tool": incomplete.tool.name, "args": incomplete.args, "field": incomplete.missing[0],
                             "options": block["options"]}
            state.blocks.append(block)
            state.summaries.append(block["prompt"])
            yield self._stage(state, 5, "waiting", f"{incomplete.tool.name} needs: "
                              f"{', '.join(incomplete.missing)}.", started)
            yield "block", {"index": len(state.blocks) - 1, "block": block}
            yield from self._finish(agent, state, ctx, status="needs_input", outcome="question", from_stage=6,
                                    why="Waiting for your answer.")
            return
        for step, entry in zip(steps, entries, strict=True):
            entry["args"] = step.validated.model_dump()
        yield self._stage(state, 5, "ok", "; ".join(
            f"{s.tool.name}({', '.join(f'{k}={v}' for k, v in s.validated.model_dump().items() if v is not None)})"
            for s in steps) + ".", started)

        # 6 ---------------------------------------------------------------- execution
        started = time.perf_counter()
        yield self._running(6)
        executed: list[tuple[Step, ToolResult]] = []
        waiting: Preview | None = None
        for step, entry in zip(steps, entries, strict=True):
            tool = step.tool
            tic = time.perf_counter()
            if mode_for(tool.risk, autonomy) == "preview":
                try:
                    waiting = self._preview(ctx, tool, step.validated)
                except PermissionDenied as exc:
                    result, status, message = None, "denied", exc.message
                except DomainError as exc:
                    result, status, message = None, "failed", exc.message
                else:
                    digest = args_hash(tool.name, waiting.args)
                    minutes = int(autonomy.get("confirmation_minutes", 15))
                    expires = iso(core.clock.now() + timedelta(minutes=minutes))
                    state.confirmation = {"tool": tool.name, "args": waiting.args, "args_hash": digest,
                                          "expires_at": expires, "summary": waiting.summary}
                    block = {"type": "action_preview", "title": waiting.title, "summary": waiting.summary,
                             "tool": tool.name, "tool_title": tool.title, "risk": tool.risk,
                             "fields": waiting.fields, "lines": waiting.lines, "approval": waiting.approval,
                             "warnings": waiting.warnings,
                             "confirmation": {"run_id": state.id, "token": self.token(state.id, p.user_id, digest),
                                              "expires_at": expires}}
                    state.blocks.append(block)
                    entry.update(status="previewed", summary=waiting.summary, args=waiting.args,
                                 duration_ms=int((time.perf_counter() - tic) * 1000))
                    yield "tool", entry
                    yield "block", {"index": len(state.blocks) - 1, "block": block}
                    yield "confirmation", {"run_id": state.id, "tool": tool.name, "risk": tool.risk,
                                           "summary": waiting.summary, **block["confirmation"]}
                    break
            else:
                yield "tool", {**entry, "status": "started"}
                result, status, message = self._execute(ctx, tool, step.validated)
            entry["duration_ms"] = int((time.perf_counter() - tic) * 1000)
            if result is None:
                entry.update(status=status, summary=message)
                text_error = (message if status == "denied" else f"\"{tool.title}\" could not be completed: {message}")
                state.summaries.append(text_error)
                state.result_statuses.append(status)
                state.blocks.append(notice(text_error, "denied" if status == "denied" else "error",
                                           "Permission denied" if status == "denied" else "Not completed"))
                yield "tool", entry
                yield "block", {"index": len(state.blocks) - 1, "block": state.blocks[-1]}
                continue
            first = len(state.blocks)
            self._absorb(state, tool, result)
            entry.update(status="executed", result_status=result.status, summary=result.summary)
            executed.append((step, result))
            yield "tool", entry
            for offset, block in enumerate(result.blocks):
                yield "block", {"index": first + offset, "block": block}
        if waiting is not None:
            yield self._stage(state, 6, "waiting", "Nothing has been executed. Waiting for your confirmation of the "
                              "previewed action.", started)
        else:
            done = sum(1 for e in entries if e["status"] == "executed")
            yield self._stage(state, 6, "ok" if done == len(entries) else ("failed" if not done else "ok"),
                              f"{done} of {len(entries)} tool(s) executed through the service layer as {p.name}.",
                              started)

        # 7 ---------------------------------------------------------------- result verification
        started = time.perf_counter()
        yield self._running(7)
        checks: list[dict[str, Any]] = []
        for (step, result), entry in zip(executed, [e for e in entries if e["status"] == "executed"], strict=True):
            entry["checks"] = verify.verify(ctx, step.tool, step.validated, result)
            checks += entry["checks"]
        passed, verdict = verify.summarise(checks)
        if not executed:
            yield self._stage(state, 7, "skipped", "Nothing was executed, so there is nothing to verify yet.",
                              started)
        elif passed:
            yield self._stage(state, 7, "ok", verdict, started)
        else:
            state.notes.append(f"Verification failed: {verdict}")
            state.blocks.append(notice(f"Verification failed: {verdict} Treat this result with caution.", "error",
                                       "Result not verified"))
            yield "block", {"index": len(state.blocks) - 1, "block": state.blocks[-1]}
            yield self._stage(state, 7, "failed", verdict, started)

        # status of the run
        statuses = [e["status"] for e in entries]
        if waiting is not None:
            status, outcome = "awaiting_confirmation", "preview"
        elif not passed:
            status, outcome = "failed", "verification_failed"
        elif state.approval_request_id:
            status, outcome = "awaiting_approval", "submitted_for_approval"
        elif executed:
            status = "completed"
            outcome = executed[-1][1].status if len(executed) == 1 else "executed"
        elif "denied" in statuses:
            status, outcome = "denied", "denied"
        else:
            status, outcome = "failed", "failed"
        if waiting is not None:
            note = waiting.approval["note"] if waiting.approval else ""
            state.summaries.append(f"I have prepared the following and have not executed anything yet: "
                                   f"{waiting.summary} {note} Confirm to go ahead, or cancel.".replace("  ", " "))
        yield from self._finish(agent, state, ctx, status=status, outcome=outcome, from_stage=8, model=model)

    # ------------------------------------------------------------------ stages 8 and 9
    def _finish(self, agent: Principal, state: RunState, ctx: ToolContext, *, status: str, outcome: str,
                from_stage: int, why: str = "", audit_done: bool = False, model: Any = None) -> Iterator[Event]:
        """Mark skipped stages, write the audit entry, compose the reply and persist the run."""
        for index in range(from_stage, 8):
            yield self._stage(state, index, "skipped", why, time.perf_counter())
        state.status, state.outcome = status, outcome
        started = time.perf_counter()
        yield self._running(8)
        result = {"denied": "denied", "failed": "failed", "awaiting_approval": "pending_approval"}.get(status,
                                                                                                        "success")
        if status == "completed" and state.result_statuses and all(s == "simulated" for s in state.result_statuses):
            result = "simulated"
        approval = "pending" if state.approval_request_id else None
        if not audit_done:
            self.core.audit.record(
                agent, "agent.run", module="agent", result=result, request_text=state.text,
                plan=[s["text"] for s in state.plan] or None,
                tool=", ".join(t["name"] for t in state.tools) or None, data_accessed=state.accessed or None,
                approval_status=approval, record_type="agent_run", record_id=state.id,
                detail=f"Run {status} ({outcome}); engine {state.engine}.")
        yield self._stage(state, 8, "ok", "Recorded in the audit log: user, request, plan, tools, data accessed, "
                          f"result ({result})" + (f", approval {approval}" if approval else "") + ".", started)
        started = time.perf_counter()
        yield self._running(9)
        if not state.reply:
            state.reply = narrate.join_summaries(state.summaries)
        wording = "Deterministic narration built from the tool results."
        if model is not None and state.engine == "model" and status in ("completed", "awaiting_approval"):
            text, note = llm_planner.write_reply(model, state.text, state.blocks, state.reply)
            state.reply = text
            wording = "Written by the connected model and checked against the results."
            if note:
                state.notes.append(note)
                wording = "Deterministic narration (the model's wording was rejected by the checker)."
        if state.notes:
            state.reply += "\n\n" + " ".join(f"Note: {n}" for n in state.notes)
        yield self._stage(state, 9, "ok", wording, started)
        message = self.store.finish_run(agent, state, ctx)
        yield "message", message
        yield "done", {"run_id": state.id, "status": state.status, "outcome": state.outcome}

    # ------------------------------------------------------------------ confirm and cancel
    def confirm(self, p: Principal, run_id: str, token: str) -> dict[str, Any]:
        """Execute a previewed action. The token must match this run, this user and the stored arguments."""
        core = self.core
        agent = p.via("agent")
        run = self.store.run_row(agent, run_id)
        if run["status"] != "awaiting_confirmation" or not run["confirmation"]:
            raise Conflict(f"This action is {run['status'].replace('_', ' ')}; there is nothing to confirm.")
        pending = run["confirmation"]
        if pending["expires_at"] < core.clock.now_iso():
            self.store.close_run(agent, run, "cancelled", "expired",
                                 "The confirmation expired before it was used; nothing was executed. Ask again to "
                                 "get a fresh preview.")
            raise Conflict("The confirmation has expired; nothing was executed. Ask again to get a fresh preview.")
        digest = args_hash(pending["tool"], pending["args"])
        if not hmac.compare_digest(str(token or ""), self.token(run["id"], p.user_id, digest)):
            core.audit.record(agent, "agent.confirm", module="agent", result="failed", tool=pending["tool"],
                              record_type="agent_run", record_id=run["id"], request_text=run["request_text"],
                              detail="Refused: the confirmation does not match the previewed action.")
            raise Conflict("The confirmation does not match the previewed action. Nothing was executed; ask again "
                           "to get a fresh preview.")
        tool = registry.get(pending["tool"])
        state = self.store.state_from(run)
        ctx = ToolContext(core=core, p=agent, today=core.clock.today(), text=run["request_text"], run_id=run["id"])
        entry = next((t for t in state.tools if t["name"] == tool.name and t["status"] == "previewed"),
                     state.tools[-1] if state.tools else self._tool_entry(tool, pending["args"]))
        state.confirmation = None
        started = time.perf_counter()
        if not tool.permitted(core, agent):
            result, status, message = None, "denied", narrate.denied(tool.title, tool.missing(), p.role)
        else:
            result, status, message = self._execute(ctx, tool, tool.args_model(**pending["args"]))
        entry["duration_ms"] = int((time.perf_counter() - started) * 1000)
        if result is None:
            entry.update(status=status, summary=message)
            self._stage(state, 6, "failed", message, started)
            self._stage(state, 7, "skipped", "Nothing was executed.", time.perf_counter())
            text = message if status == "denied" else f"\"{tool.title}\" could not be completed: {message}"
            state.blocks.append(notice(text, "denied" if status == "denied" else "error", "Not completed"))
            state.summaries = [text]
            final, outcome, audit = ("denied" if status == "denied" else "failed"), status, status
        else:
            self._absorb(state, tool, result)
            entry.update(status="executed", result_status=result.status, summary=result.summary)
            self._stage(state, 6, "ok", f"Executed after your confirmation, through the service layer as {p.name}.",
                        started)
            started = time.perf_counter()
            entry["checks"] = verify.verify(ctx, tool, tool.args_model(**pending["args"]), result)
            passed, verdict = verify.summarise(entry["checks"])
            self._stage(state, 7, "ok" if passed else "failed", verdict, started)
            state.summaries = [result.summary]
            if not passed:
                state.blocks.append(notice(f"Verification failed: {verdict}", "error", "Result not verified"))
                final, outcome, audit = "failed", "verification_failed", "failed"
            elif state.approval_request_id:
                final, outcome, audit = "awaiting_approval", "submitted_for_approval", "pending_approval"
            else:
                final, outcome, audit = "completed", result.status, "success"
        started = time.perf_counter()
        core.audit.record(agent, "agent.confirm", module="agent", result=audit, tool=tool.name,
                          request_text=run["request_text"], plan=[s["text"] for s in state.plan] or None,
                          data_accessed=state.accessed or None, record_type="agent_run", record_id=run["id"],
                          approval_status="pending" if state.approval_request_id else None,
                          detail=f"Confirmed by {p.name}; run {final} ({outcome}).")
        self._stage(state, 8, "ok", f"Recorded in the audit log: confirmation by {p.name}, tool, result ({audit}).",
                    started)
        state.reply = narrate.join_summaries(state.summaries)
        self._stage(state, 9, "ok", "Deterministic narration built from the tool result.", time.perf_counter())
        state.status, state.outcome = final, outcome
        message = self.store.finish_run(agent, state, ctx, new_blocks_from=len(run["blocks"]))
        return {"run": self.store.get_run(agent, run["id"]), "message": message}

    def cancel(self, p: Principal, run_id: str) -> dict[str, Any]:
        agent = p.via("agent")
        run = self.store.run_row(agent, run_id)
        if run["status"] not in ("awaiting_confirmation", "needs_input"):
            raise Conflict(f"This run is {run['status'].replace('_', ' ')}; it cannot be cancelled.")
        self.core.audit.record(agent, "agent.cancel", module="agent", record_type="agent_run", record_id=run["id"],
                               request_text=run["request_text"], detail="Cancelled by the user; nothing was executed.")
        message = self.store.close_run(agent, run, "cancelled", "cancelled",
                                       "Cancelled. Nothing was executed and nothing was changed.")
        return {"run": self.store.get_run(agent, run["id"]), "message": message}

