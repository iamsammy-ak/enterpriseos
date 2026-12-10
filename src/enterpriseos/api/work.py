"""Projects, tasks, operations analytics, sales and documents routes."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import FileResponse, Response

from ..core import Core
from ..errors import Invalid, TooLarge
from ..permissions import Principal
from ..services import reports
from ..services.export import to_xlsx
from . import schemas as s
from .deps import CoreDep, UserDep, export_list, perm

router = APIRouter(prefix="/api")

TASK_COLUMNS = [("number", "Number"), ("title", "Title"), ("project", "Project"), ("assignee", "Assignee"),
                ("status", "Status"), ("priority", "Priority"), ("due_date", "Due"), ("days_overdue", "Days overdue"),
                ("blocked_reason", "Blocked by")]
CUSTOMER_COLUMNS = [("name", "Customer"), ("country", "Country"), ("city", "City"), ("industry", "Industry"),
                    ("account_manager", "Account manager"), ("revenue_total", "Revenue"),
                    ("outstanding", "Outstanding"), ("overdue", "Overdue"), ("open_deals", "Open deals"),
                    ("source", "Source")]
DEAL_COLUMNS = [("title", "Deal"), ("customer", "Customer"), ("stage", "Stage"), ("value", "Value"),
                ("probability", "Probability %"), ("weighted_value", "Weighted value"), ("owner", "Owner"),
                ("expected_close", "Expected close"), ("source", "Source")]
FORMAT = Query("csv", description="csv or xlsx")
SALES_READ = perm("sales.read", "sales.manage (Sales department)")
SALES_MANAGE = perm("sales.manage", note="Department-scoped: effective only for the Sales department's manager.")


# ---------------------------------------------------------------------------------------------- projects
@router.get("/projects", response_model=s.ProjectList, tags=["Projects"],
            openapi_extra=perm("projects.read", note="Budget and cost only with projects.read_all."),
            summary="Company project list with computed health and progress")
def list_projects(status: str | None = Query(None, description="active, planned, in_progress, on_hold, completed, "
                                                               "cancelled"),
                  department_id: str | None = None,
                  health: str | None = Query(None, description="on_track, at_risk, delayed, stale"),
                  q: str | None = None, mine: bool = False, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.projects.list_projects(p, status=status, department_id=department_id, health=health, q=q, mine=mine)


@router.get("/projects/allocations", response_model=s.Allocations, tags=["Projects"],
            openapi_extra=perm("projects.read (own rows)", "projects.read_all (everyone)"),
            summary="Resource allocation; people above 100% are flagged")
def allocations(project_id: str | None = None, over_allocated_only: bool = False, c: Core = CoreDep,
                p: Principal = UserDep) -> dict:
    return c.projects.allocations(p, project_id=project_id, over_allocated_only=over_allocated_only)


@router.get("/projects/{project_id}", response_model=s.Project, tags=["Projects"],
            openapi_extra=perm("projects.read", note="Without projects.read_all: own tasks only, no financials."),
            summary="One project with milestones, tasks and allocation")
def get_project(project_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.projects.get_project(p, project_id)


@router.patch("/projects/{project_id}", response_model=s.Project, tags=["Projects"],
              openapi_extra=perm("projects.manage_dept", note="Department-scoped: own department's projects only."),
              summary="Post a project status update")
def update_project(project_id: str, body: s.ProjectPatch, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.projects.update_project(p, project_id, body.model_dump(exclude_unset=True))


@router.get("/tasks", response_model=s.Page[s.Task], tags=["Projects"],
            openapi_extra=perm("projects.read (own tasks)", "projects.read_all (all tasks)"), summary="Tasks")
def list_tasks(project_id: str | None = None,
               status: str | None = Query(None, description="open, todo, in_progress, blocked, done"),
               assignee_id: str | None = None, mine: bool = False, overdue: bool | None = None,
               due_within_days: int | None = None, q: str | None = None,
               sort: str | None = Query(None, description="due_date, status, priority, assignee, project, number"),
               order: str | None = None, page: int = 1, page_size: int = 100, c: Core = CoreDep,
               p: Principal = UserDep) -> dict:
    return c.projects.list_tasks(p, project_id=project_id, status=status, assignee_id=assignee_id, mine=mine,
                                 overdue=overdue, due_within_days=due_within_days, q=q, sort=sort, order=order,
                                 page=page, page_size=page_size)


@router.get("/tasks/export", tags=["Projects"], openapi_extra=perm("projects.read", "projects.read_all"),
            response_class=Response, summary="Export tasks (same scope) as CSV or XLSX")
def export_tasks(format: str = FORMAT, project_id: str | None = None, status: str | None = None,
                 mine: bool = False, overdue: bool | None = None, c: Core = CoreDep,
                 p: Principal = UserDep) -> Response:
    return export_list(c, p, "projects", lambda **kw: c.projects.list_tasks(p, **kw), TASK_COLUMNS, "tasks", format,
                       project_id=project_id, status=status, mine=mine, overdue=overdue)


@router.post("/tasks", response_model=s.Task, tags=["Projects"],
             openapi_extra=perm("projects.read", note="For oneself; assigning to others needs projects.manage_dept "
                                                      "in the project's department."),
             summary="Create a task")
def create_task(body: s.TaskIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.projects.create_task(p, body.model_dump())


@router.patch("/tasks/{task_id}", response_model=s.Task, tags=["Projects"],
              openapi_extra=perm("projects.read (own task: status)", "projects.manage_dept (own department: all)"),
              summary="Update a task")
def update_task(task_id: str, body: s.TaskPatch, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.projects.update_task(p, task_id, body.model_dump(exclude_unset=True))


# ---------------------------------------------------------------------------------------------- operations
@router.get("/operations/kpis", response_model=s.Kpis, tags=["Operations"], openapi_extra=perm("operations.read"),
            summary="Operational KPIs: on-time delivery, overdue tasks, approval cycle time, project health")
def kpis(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.projects.kpis(p)


@router.get("/operations/department-performance", response_model=s.DepartmentPerformance, tags=["Operations"],
            openapi_extra=perm("operations.read", note="Budget columns only with finance.read or finance.dept.read."),
            summary="Per-department headcount, projects, task discipline and budget use")
def department_performance(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.projects.department_performance(p)


@router.get("/operations/bottlenecks", response_model=s.Bottlenecks, tags=["Operations"],
            openapi_extra=perm("operations.read"), summary="Where work is stuck right now")
def bottlenecks(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.projects.bottlenecks(p)


@router.get("/operations/delayed-projects", response_model=s.DelayedProjects, tags=["Operations"],
            openapi_extra=perm("projects.read"), summary="Delayed and stale projects")
def delayed_projects(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.projects.delayed_projects(p)


@router.get("/operations/weekly-report", response_model=s.WeeklyReport, tags=["Operations"],
            openapi_extra=perm("operations.read"),
            summary="Weekly operational report. `format=md|xlsx` downloads it.")
def weekly_report(format: str = Query("json", description="json, md or xlsx"), c: Core = CoreDep,
                  p: Principal = UserDep):  # type: ignore[no-untyped-def]
    report = c.projects.weekly_report(p)
    if format == "json":
        return report
    sections = reports.weekly_sections(report)
    name = f"weekly-operations-{report['end']}"
    if format == "md":
        return Response(reports.to_markdown(report["title"], sections, "Computed from live records."),
                        media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.md"'})
    if format == "xlsx":
        return Response(to_xlsx(reports.to_sheets(sections)),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})
    raise Invalid("format must be 'json', 'md' or 'xlsx'.")


# ---------------------------------------------------------------------------------------------- sales
@router.get("/sales/customers", response_model=s.Page[s.Customer], tags=["Sales"], openapi_extra=SALES_READ,
            summary="Customers with receivables")
def list_customers(q: str | None = None, sort: str | None = Query(None, description="name, country, revenue, "
                                                                                  "industry"),
                   order: str | None = None, page: int = 1, page_size: int = 50, c: Core = CoreDep,
                   p: Principal = UserDep) -> dict:
    return c.sales.list_customers(p, q=q, sort=sort, order=order, page=page, page_size=page_size)


@router.get("/sales/customers/export", tags=["Sales"], openapi_extra=SALES_READ, response_class=Response,
            summary="Export customers as CSV or XLSX")
def export_customers(format: str = FORMAT, q: str | None = None, c: Core = CoreDep,
                     p: Principal = UserDep) -> Response:
    return export_list(c, p, "sales", lambda **kw: c.sales.list_customers(p, **kw), CUSTOMER_COLUMNS, "customers",
                       format, q=q)


@router.post("/sales/customers", response_model=s.Customer, tags=["Sales"], openapi_extra=SALES_MANAGE,
             summary="Add a customer")
def create_customer(body: s.CustomerIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.sales.create_customer(p, body.model_dump())


@router.get("/sales/customers/{customer_id}", response_model=s.Customer, tags=["Sales"], openapi_extra=SALES_READ,
            summary="Customer profile with deals and open invoices")
def get_customer(customer_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.sales.get_customer(p, customer_id)


@router.get("/sales/deals", response_model=s.Page[s.Deal], tags=["Sales"], openapi_extra=SALES_READ,
            summary="Deals")
def list_deals(stage: str | None = None, customer_id: str | None = None, owner_id: str | None = None,
               open_only: bool = False, q: str | None = None,
               sort: str | None = Query(None, description="expected_close, value, stage, customer, updated_at"),
               order: str | None = None, page: int = 1, page_size: int = 100, c: Core = CoreDep,
               p: Principal = UserDep) -> dict:
    return c.sales.list_deals(p, stage=stage, customer_id=customer_id, owner_id=owner_id, open_only=open_only, q=q,
                              sort=sort, order=order, page=page, page_size=page_size)


@router.get("/sales/deals/export", tags=["Sales"], openapi_extra=SALES_READ, response_class=Response,
            summary="Export deals as CSV or XLSX")
def export_deals(format: str = FORMAT, stage: str | None = None, customer_id: str | None = None,
                 open_only: bool = False, q: str | None = None, c: Core = CoreDep,
                 p: Principal = UserDep) -> Response:
    return export_list(c, p, "sales", lambda **kw: c.sales.list_deals(p, **kw), DEAL_COLUMNS, "deals", format,
                       stage=stage, customer_id=customer_id, open_only=open_only, q=q)


@router.post("/sales/deals", response_model=s.Deal, tags=["Sales"], openapi_extra=SALES_MANAGE,
             summary="Create a deal")
def create_deal(body: s.DealIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.sales.create_deal(p, body.model_dump())


@router.post("/sales/deals/{deal_id}/move", response_model=s.Deal, tags=["Sales"], openapi_extra=SALES_MANAGE,
             summary="Move a deal to another stage")
def move_deal(deal_id: str, body: s.StageIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.sales.move_deal(p, deal_id, body.stage)


@router.get("/sales/pipeline", response_model=s.SalesPipeline, tags=["Sales"], openapi_extra=SALES_READ,
            summary="Pipeline by stage, win rate and weighted value")
def pipeline(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.sales.pipeline(p)


@router.get("/sales/forecast", response_model=s.Forecast, tags=["Sales"], openapi_extra=SALES_READ,
            summary="Open deals by expected close month (weighted)")
def forecast(months: int = 6, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.sales.forecast(p, months)


# ---------------------------------------------------------------------------------------------- documents
DOC_READ = perm("documents.read", note="Text only when the classification and department allow it.")


@router.get("/documents", response_model=s.Page[s.Document], tags=["Documents"], openapi_extra=DOC_READ,
            summary="Documents the caller may read; `q` searches titles and readable text")
def list_documents(q: str | None = None, doc_type: str | None = None, department_id: str | None = None,
                   classification: str | None = None, linked_type: str | None = None, linked_id: str | None = None,
                   sort: str | None = Query(None, description="created_at, title, doc_type, size, classification"),
                   order: str | None = None, page: int = 1, page_size: int = 50, c: Core = CoreDep,
                   p: Principal = UserDep) -> dict:
    return c.documents.list(p, q=q, doc_type=doc_type, department_id=department_id, classification=classification,
                            linked_type=linked_type, linked_id=linked_id, sort=sort, order=order, page=page,
                            page_size=page_size)


@router.post("/documents", response_model=s.Document, tags=["Documents"], openapi_extra=perm("documents.read"),
             summary="Upload a document (multipart; csv, xlsx, txt, md, pdf, docx, json; 25 MB)")
async def upload_document(file: UploadFile = File(...), title: str | None = Form(None),
                          doc_type: str | None = Form(None), department_id: str | None = Form(None),
                          classification: str | None = Form(None), linked_type: str | None = Form(None),
                          linked_id: str | None = Form(None), c: Core = CoreDep, p: Principal = UserDep) -> dict:
    content = await file.read(c.settings.max_upload_bytes + 1)
    if len(content) > c.settings.max_upload_bytes:
        raise TooLarge(f"The file is larger than {c.settings.max_upload_mb} MB.")
    return c.documents.upload(p, file.filename or "upload", content, title=title, doc_type=doc_type,
                              department_id=department_id, classification=classification, linked_type=linked_type,
                              linked_id=linked_id)


@router.get("/documents/{document_id}", response_model=s.Document, tags=["Documents"], openapi_extra=DOC_READ,
            summary="Document metadata and text preview")
def get_document(document_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.documents.get(p, document_id)


@router.get("/documents/{document_id}/download", tags=["Documents"], openapi_extra=DOC_READ,
            response_class=FileResponse, summary="Download the original file")
def download_document(document_id: str, c: Core = CoreDep, p: Principal = UserDep) -> FileResponse:
    path, row = c.documents.file_path(p, document_id)
    return FileResponse(path, filename=row["filename"])


@router.patch("/documents/{document_id}", response_model=s.Document, tags=["Documents"],
              openapi_extra=perm("documents.manage", note="Also the uploader and the owning department's manager."),
              summary="Change title, type, classification, department or linked record")
def update_document(document_id: str, body: s.DocumentPatch, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.documents.update(p, document_id, body.model_dump(exclude_unset=True))


@router.delete("/documents/{document_id}", response_model=s.Deleted, tags=["Documents"],
               openapi_extra=perm("documents.manage", note="Also the uploader and the owning department's manager."),
               summary="Delete a document")
def delete_document(document_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.documents.delete(p, document_id)
