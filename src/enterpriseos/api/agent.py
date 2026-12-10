"""Universal agent routes: conversations, messages (server-sent events or JSON), confirm/cancel, attachments."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, File, Query, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from ..core import Core
from ..errors import DomainError, TooLarge
from ..permissions import Principal
from . import schemas as s
from .deps import CoreDep, UserDep, perm

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/agent", tags=["Agent"])
USE = perm("agent.use", note="The agent acts with the caller's own permissions; each tool has its own.")


class PageContext(BaseModel):
    """Where the user is in the app, so the agent can use it as context."""

    module: str | None = None
    record_type: str | None = None
    record_id: str | None = None


class Answer(BaseModel):
    """A selected option for the agent's clarifying question."""

    field: str | None = None
    value: Any = None
    label: str | None = None


class MessageIn(BaseModel):
    text: str = Field("", max_length=4000)
    page: PageContext | None = None
    attachment_ids: list[str] = []
    answer: Answer | None = None


class AskIn(MessageIn):
    conversation_id: str | None = Field(None, description="Omit to start a new conversation.")


class ConversationIn(BaseModel):
    title: str | None = None
    module: str | None = None


class TitleIn(BaseModel):
    title: str


class ConfirmIn(BaseModel):
    token: str = Field(description="The confirmation token from the action preview.")


class Stage(s.Model):
    index: int
    key: str
    name: str
    status: str = Field(description="ok | skipped | failed | blocked | waiting | running")
    detail: str
    duration_ms: int


class ToolCall(s.Model):
    name: str
    title: str
    module: str
    risk: str = Field(description="read | low | medium | high")
    args: dict[str, Any]
    status: str = Field(description="planned | started | executed | previewed | denied | failed")
    result_status: str | None = Field(None, description="executed | drafted | submitted_for_approval | "
                                                        "auto_approved | simulated | not_connected | info")
    summary: str = ""
    duration_ms: int = 0
    checks: list[dict[str, Any]] = []


class Confirmation(s.Model):
    tool: str
    summary: str
    token: str
    expires_at: str
    expired: bool = False


class Run(s.Model):
    """One request through the nine stages."""

    id: str
    conversation_id: str
    request_text: str
    status: str = Field(description="completed | needs_input | awaiting_confirmation | awaiting_approval | denied "
                                    "| failed | cancelled | running")
    outcome: str | None = None
    intent: str | None = None
    confidence: float | None = None
    engine: str = Field(description="deterministic | model")
    engine_label: str
    model: str | None = None
    stages: list[Stage]
    plan: list[dict[str, Any]]
    tools: list[ToolCall]
    blocks: list[dict[str, Any]] = Field(description="Result blocks; see docs/AGENT.md for each type.")
    reply: str
    confirmation: Confirmation | None = None
    approval_request_id: str | None = None
    approval_status: str | None = None
    approval: dict[str, Any] | None = None
    suggestions: list[str] = []
    data_accessed: dict[str, int] = {}
    notes: list[str] = []
    created_at: str
    completed_at: str | None = None


class Message(s.Model):
    id: str
    conversation_id: str
    role: str = Field(description="user | assistant")
    text: str
    blocks: list[dict[str, Any]] = []
    run_id: str | None = None
    attachments: list[dict[str, Any]] = []
    meta: dict[str, Any] = {}
    created_at: str
    run: Run | None = None


class Conversation(s.Model):
    id: str
    title: str
    module: str | None = None
    created_at: str
    updated_at: str
    message_count: int = 0
    last_status: str | None = None
    messages: list[Message] | None = None


class Reply(s.Model):
    """The JSON (non-streaming) result of sending a message."""

    conversation_id: str
    message: Message
    run: Run
    events: list[str] = []


class RunResult(s.Model):
    run: Run
    message: Message


class ToolCatalogue(s.Model):
    tools: list[dict[str, Any]]
    permitted: int
    total: int
    risk_tiers: list[str]
    stages: list[dict[str, Any]]
    engine: dict[str, Any]


class Suggestions(s.Model):
    module: str
    suggestions: list[dict[str, Any]]


class Attachment(s.Model):
    id: str
    filename: str
    kind: str = Field(description="table (CSV/XLSX staged for import) or document (stored in Documents)")
    size: int
    batch_id: str | None = None
    document_id: str | None = None
    detected: dict[str, Any]


def sse(events: Iterator[tuple[str, dict[str, Any]]]) -> Iterator[str]:
    """Serialise orchestrator events; an error during the stream becomes an ``error`` event, not a broken pipe."""
    try:
        for name, data in events:
            yield f"event: {name}\ndata: {json.dumps(data, default=str)}\n\n"
    except DomainError as exc:
        yield f"event: error\ndata: {json.dumps({'code': exc.code, 'message': exc.message})}\n\n"
    except Exception as exc:
        log.exception("agent stream failed")
        payload = {"code": "internal_error", "message": f"Unexpected server error ({type(exc).__name__})."}
        yield f"event: error\ndata: {json.dumps(payload)}\n\n"


def _send(c: Core, p: Principal, conversation_id: str, body: MessageIn, stream: bool):  # type: ignore[no-untyped-def]
    kwargs = {"page": body.page.model_dump() if body.page else None, "attachment_ids": body.attachment_ids,
              "answer": body.answer.model_dump() if body.answer else None}
    if not stream:
        return c.agent.send_collect(p, conversation_id, body.text, **kwargs)
    events = c.agent.send(p, conversation_id, body.text, **kwargs)
    return StreamingResponse(sse(events), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/tools", response_model=ToolCatalogue, openapi_extra=USE,
            summary="Every tool with risk tier, arguments, examples and whether the caller may use it")
def tools(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.agent.tools(p)


@router.get("/suggestions", response_model=Suggestions, openapi_extra=USE,
            summary="Suggested prompts for a module, limited to what the caller's role can do")
def suggestions(module: str | None = Query(None, description="dashboard, agent, finance, hr, procurement, "
                                                             "operations, projects, sales, documents, integrations, "
                                                             "workflows, approvals, audit, administration"),
                c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.agent.suggestions(p, module)


@router.get("/conversations", response_model=list[Conversation], openapi_extra=USE,
            summary="The caller's conversations, newest first")
def list_conversations(c: Core = CoreDep, p: Principal = UserDep) -> list[dict]:
    return c.agent.list_conversations(p)


@router.post("/conversations", response_model=Conversation, openapi_extra=USE, summary="Start a conversation")
def create_conversation(body: ConversationIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.agent.create_conversation(p, body.title, body.module)


@router.get("/conversations/{conversation_id}", response_model=Conversation, openapi_extra=USE,
            summary="A conversation with its messages; assistant messages embed their run")
def get_conversation(conversation_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.agent.get_conversation(p, conversation_id)


@router.patch("/conversations/{conversation_id}", response_model=Conversation, openapi_extra=USE,
              summary="Rename a conversation")
def rename_conversation(conversation_id: str, body: TitleIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.agent.rename_conversation(p, conversation_id, body.title)


@router.delete("/conversations/{conversation_id}", response_model=s.Deleted, openapi_extra=USE,
               summary="Delete a conversation (audit entries of its runs remain)")
def delete_conversation(conversation_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.agent.delete_conversation(p, conversation_id)


@router.post("/conversations/{conversation_id}/messages", response_model=Reply, openapi_extra=USE,
             summary="Send a message. Default: server-sent events (run, stage, plan, tool, block, confirmation, "
                     "message, done). `?stream=false` returns JSON.")
def send_message(conversation_id: str, body: MessageIn,
                 stream: bool = Query(True, description="false = one JSON response instead of an event stream"),
                 c: Core = CoreDep, p: Principal = UserDep):  # type: ignore[no-untyped-def]
    return _send(c, p, conversation_id, body, stream)


@router.post("/ask", response_model=Reply, openapi_extra=USE,
             summary="Send a message, creating a conversation when `conversation_id` is omitted (for the agent "
                     "dock). Same streaming behaviour as the messages route.")
def ask(body: AskIn, stream: bool = Query(True), c: Core = CoreDep,
        p: Principal = UserDep):  # type: ignore[no-untyped-def]
    conversation_id = body.conversation_id
    if not conversation_id:
        module = body.page.module if body.page else None
        conversation_id = c.agent.create_conversation(p, None, module)["id"]
    return _send(c, p, conversation_id, body, stream)


@router.get("/runs/{run_id}", response_model=Run, openapi_extra=USE,
            summary="One run with stages, plan, tools, blocks and the live approval status")
def get_run(run_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.agent.get_run(p, run_id)


@router.post("/runs/{run_id}/confirm", response_model=RunResult,
             openapi_extra=perm("agent.use", note="Only the user who received the preview; the token is bound to "
                                                  "the run, the user and the previewed arguments."),
             summary="Confirm a previewed action; executes exactly the previewed arguments")
def confirm(run_id: str, body: ConfirmIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.agent.confirm(p, run_id, body.token)


@router.post("/runs/{run_id}/cancel", response_model=RunResult, openapi_extra=USE,
             summary="Cancel a run that waits for confirmation or for an answer; nothing is executed")
def cancel(run_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.agent.cancel(p, run_id)


@router.get("/runs/{run_id}/blocks/{index}/export", openapi_extra=USE, response_class=Response,
            summary="Download a table block of a run as CSV or XLSX")
def export_block(run_id: str, index: int, format: str = Query("csv", description="csv or xlsx"),
                 c: Core = CoreDep, p: Principal = UserDep) -> Response:
    content, media, name = c.agent.export_block(p, run_id, index, format)
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/attachments", response_model=Attachment, openapi_extra=USE,
             summary="Attach a file for the next message (CSV/XLSX is staged for import; TXT/MD/PDF/DOCX/JSON goes "
                     "to Documents)")
async def upload_attachment(file: UploadFile = File(...), c: Core = CoreDep, p: Principal = UserDep) -> dict:
    content = await file.read(c.settings.max_upload_bytes + 1)
    if len(content) > c.settings.max_upload_bytes:
        raise TooLarge(f"The file is larger than {c.settings.max_upload_mb} MB.")
    return c.agent.upload(p, file.filename or "upload", content)
