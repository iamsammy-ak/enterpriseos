"""Workflow automation routes: definitions, the editor catalogue, runs and their step history."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..core import Core
from ..permissions import Principal
from ..workflows.engine import validate_graph
from . import schemas as s
from .deps import CoreDep, UserDep, perm

router = APIRouter(prefix="/api/workflows", tags=["Workflows"])
VIEW = perm("workflows.view")
MANAGE = perm("workflows.manage")
RUN = perm("workflows.manage", "workflows.run.<category>",
           note="Steps run with the caller's own permissions; an approval step only waits, it never decides.")


class Graph(BaseModel):
    nodes: list[dict[str, Any]] = Field(description="{id, type: trigger|action|condition|approval|end, label, "
                                                    "action?, config?, event?, subject?, position: {x, y}}")
    edges: list[dict[str, Any]] = Field(description="{id, source, target, condition?: 'true'|'false'}")


class WorkflowRun(s.Model):
    id: str
    workflow_id: str
    workflow_name: str
    category: str
    status: str = Field(description="running | completed | failed | waiting_approval | rejected")
    trigger: str = Field(description="manual or event:<name>")
    subject_type: str | None = None
    subject_id: str | None = None
    subject_label: str | None = None
    started_by: str | None = None
    started_by_name: str | None = None
    current_node: str | None = None
    waiting_approval_id: str | None = None
    error: str | None = None
    summary: str
    restricted: bool = Field(description="True when the caller may see only the name and status of this run.")
    source: str
    started_at: str
    finished_at: str | None = None
    context: dict[str, Any] | None = Field(None, description="Values produced by the steps (hidden if restricted).")
    steps: list[dict[str, Any]] | None = Field(
        None, description="Run detail only: {position, node_id, node_type, label, action, status: completed | failed "
                          "| waiting | rejected, output, error, started_at, duration_ms}")


class Workflow(s.Model):
    id: str
    name: str
    description: str | None = None
    template_key: str | None = None
    category: str
    trigger_event: str | None = None
    trigger_label: str
    subject: str | None = Field(None, description="Record type the workflow runs on, if any.")
    subject_label: str | None = None
    steps: list[str]
    active: bool
    can_run: bool
    can_manage: bool
    run_count: int = 0
    failed_count: int = 0
    waiting_count: int = 0
    last_status: str | None = None
    last_run_at: str | None = None
    graph: Graph | None = None
    recent_runs: list[WorkflowRun] | None = None
    created_by: str | None = None
    created_at: str
    updated_at: str


class WorkflowIn(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = Field(None, description="finance | hr | procurement | general")
    graph: Graph | None = None
    template_key: str | None = Field(None, description="Start from one of the seven templates.")
    active: bool | None = None


class WorkflowPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    graph: Graph | None = None
    active: bool | None = None


class RunIn(BaseModel):
    record: str | None = Field(None, description="Id, number or name of the record to run on (e.g. BILL-2026-0003).")


class GraphCheck(s.Model):
    valid: bool
    graph: Graph


@router.get("", response_model=list[Workflow], openapi_extra=VIEW, summary="Workflows with run statistics")
def list_workflows(c: Core = CoreDep, p: Principal = UserDep) -> list[dict]:
    return c.workflows.list(p)


@router.get("/catalogue", openapi_extra=VIEW,
            summary="For the editor: node types, available steps, trigger events, record types and the templates")
def catalogue(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.workflows.catalogue(p)


@router.post("/validate", response_model=GraphCheck, openapi_extra=VIEW,
             summary="Check a graph without saving it (422 names the first problem)")
def validate(body: Graph, p: Principal = UserDep) -> dict:
    return {"valid": True, "graph": validate_graph(body.model_dump())}


@router.get("/runs", response_model=s.Page[WorkflowRun], openapi_extra=VIEW,
            summary="Run history, newest first; details are hidden for categories the caller may not read")
def list_runs(workflow_id: str | None = None, status: str | None = None, page: int = 1, page_size: int = 50,
              c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.workflows.list_runs(p, workflow_id=workflow_id, status=status, page=page, page_size=page_size)


@router.get("/runs/{run_id}", response_model=WorkflowRun, openapi_extra=VIEW,
            summary="One run with its step timeline, outputs and errors")
def get_run(run_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.workflows.get_run(p, run_id)


@router.post("", response_model=Workflow, openapi_extra=MANAGE,
             summary="Create a workflow from a graph or from a template")
def create_workflow(body: WorkflowIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.workflows.create(p, body.model_dump(exclude_unset=True))


@router.get("/{workflow_id}", response_model=Workflow, openapi_extra=VIEW,
            summary="One workflow with its graph and recent runs")
def get_workflow(workflow_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.workflows.get(p, workflow_id)


@router.patch("/{workflow_id}", response_model=Workflow, openapi_extra=MANAGE,
              summary="Rename, edit the graph, activate or deactivate")
def update_workflow(workflow_id: str, body: WorkflowPatch, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.workflows.update(p, workflow_id, body.model_dump(exclude_unset=True))


@router.delete("/{workflow_id}", response_model=s.Deleted, openapi_extra=MANAGE,
               summary="Delete a workflow (its run history is kept)")
def delete_workflow(workflow_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.workflows.delete(p, workflow_id)


@router.post("/{workflow_id}/run", response_model=WorkflowRun, openapi_extra=RUN,
             summary="Run now as the caller, on a record when the workflow works on one")
def run_workflow(workflow_id: str, body: RunIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.workflows.run(p, workflow_id, body.record)
