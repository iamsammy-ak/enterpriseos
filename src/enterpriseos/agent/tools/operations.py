"""Operations, projects and sales tools."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ...services import reports
from ..schemas import Preview, ToolContext, ToolResult, chart, col, fld, kpi, kpis, notice, record, report, table
from .common import eur, link, plural
from .registry import NoArgs, tool

PROJECT_COLUMNS = [col("name", "Project"), col("department", "Department"), col("lead", "Lead"),
                   col("health", "Health", "status"), col("progress_pct", "Progress", "percent"),
                   col("end_date", "Deadline", "date"), col("forecast_end_date", "Forecast", "date"),
                   col("days_late", "Days late", "days")]


def _sales(core: Any, p: Any) -> bool:
    return core.sales.can_read(p)


# ---------------------------------------------------------------------------------------------- projects
def _verify_delayed(ctx: ToolContext, args: NoArgs, result: ToolResult) -> list[dict[str, Any]]:
    today = ctx.today.isoformat()
    count = ctx.core.db.scalar(
        "SELECT COUNT(*) FROM projects WHERE company_id = ? AND status = 'in_progress' AND "
        "(COALESCE(forecast_end_date, end_date) > end_date OR end_date < ?)", (ctx.p.company_id, today), 0)
    return [{"check": "delayed projects recounted", "expected": result.data["delayed"], "actual": count,
             "ok": count == result.data["delayed"]}]


@tool("operations.delayed_projects", title="Delayed projects", args=NoArgs, permissions=("projects.read",),
      description="Projects whose forecast or current date is past the planned deadline, and projects with no "
                  "update for 45 days or more.",
      plan=("Identify the operations module.", "Compare each project's forecast with its deadline.",
            "Flag projects without a recent update.", "Verify the count with a second query."),
      link="/projects", verify=_verify_delayed,
      examples=("Which projects are delayed?", "Are any projects behind schedule?", "Show projects at risk"))
def delayed_projects(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.projects.delayed_projects(ctx.p)
    delayed, stale = data["delayed"], data["stale"]
    blocks = [kpis([kpi("Delayed", len(delayed), tone="warning" if delayed else None),
                    kpi("Without recent update", len(stale) + sum(1 for d in delayed if d["stale"])),
                    kpi("Active projects", data["active"])]),
              table("Delayed projects", [*PROJECT_COLUMNS, col("days_since_update", "Days since update", "days"),
                                         col("last_update_note", "Latest update")], delayed,
                    link=link("/projects", health="delayed"),
                    note="A project is flagged as without recent update after 45 days.")]
    if stale:
        blocks.append(table("No update for 45 days or more", [col("name", "Project"), col("lead", "Lead"),
                                                             col("days_since_update", "Days since update", "days")],
                            stale, link=link("/projects", health="stale")))
    if not delayed:
        return ToolResult(f"None of the {data['active']} active projects is delayed.", blocks,
                          data={"delayed": 0}, accessed={"projects": data["active"]})
    parts = [f"{d['name']} ({d['days_late']} days late, lead {d['lead']})" for d in delayed]
    summary = (f"{plural(len(delayed), 'project is', 'projects are')} delayed out of {data['active']} active: "
               + "; ".join(parts) + ".")
    quiet = [d for d in delayed if d["stale"]] + stale
    if quiet:
        summary += " No update for 45 days or more: " + ", ".join(
            f"{q['name']} ({q['days_since_update']} days)" for q in quiet) + "."
    return ToolResult(summary, blocks, data={"delayed": len(delayed)}, accessed={"projects": data["active"]})


class ProjectArgs(BaseModel):
    project_id: str | None = Field(None, description="Project id, code or name; omit for all projects")


@tool("projects.status", title="Project status", args=ProjectArgs, permissions=("projects.read",),
      description="Status of one project (progress, health, deadline, open and blocked tasks) or the list of all "
                  "projects. Budget and cost only for callers allowed to see them.",
      plan=("Read the project and its tasks.", "Compute progress and health."), link="/projects",
      examples=("How is Project Alpha doing?", "Status of the Cloud Migration", "Show all active projects"))
def project_status(ctx: ToolContext, args: ProjectArgs) -> ToolResult:
    if not args.project_id:
        data = ctx.core.projects.list_projects(ctx.p)
        health = data["by_health"]
        blocks = [kpis([kpi("Projects", data["total"]), kpi("Active", data["active"]),
                        kpi("On track", health.get("on_track", 0)), kpi("At risk", health.get("at_risk", 0)),
                        kpi("Delayed", health.get("delayed", 0))]),
                  table("Projects", PROJECT_COLUMNS, data["items"], link="/projects")]
        return ToolResult(f"{data['total']} projects, {data['active']} active: {health.get('on_track', 0)} on track, "
                          f"{health.get('at_risk', 0)} at risk and {health.get('delayed', 0)} delayed.", blocks,
                          accessed={"projects": data["total"]})
    project = ctx.core.projects.get_project(ctx.p, args.project_id)
    fields = [fld("Department", project["department"]), fld("Lead", project["lead"]),
              fld("Sponsor", project["sponsor"]), fld("Deadline", project["end_date"], "date"),
              fld("Forecast", project["forecast_end_date"], "date"),
              fld("Progress", project["progress_pct"], "percent"), fld("Latest update", project["last_update_note"])]
    if project["financials_visible"]:
        fields += [fld("Budget", project["budget"], "currency"), fld("Cost to date", project["actual_cost"],
                                                                     "currency")]
    blocks = [record(project["name"], "project", project["id"], fields, number=project["code"],
                     status=project["health"], link=f"/projects/{project['id']}"),
              kpis([kpi("Tasks", project["tasks_total"]), kpi("Done", project["tasks_done"]),
                    kpi("Overdue", project["tasks_overdue"], tone="warning" if project["tasks_overdue"] else None),
                    kpi("Blocked", project["tasks_blocked"])]),
              table(f"Tasks ({project['tasks_scope']})", [col("number", "Task"), col("title", "Title"),
                                                           col("assignee", "Assignee"),
                                                           col("status", "Status", "status"),
                                                           col("due_date", "Due", "date"),
                                                           col("blocked_reason", "Blocked by")],
                    [t for t in project["tasks"] if t["status"] != "done"], link=f"/projects/{project['id']}")]
    summary = (f"{project['name']} is {project['health'].replace('_', ' ')}: {project['progress_pct']}% complete, "
               f"{project['tasks_overdue']} overdue and {project['tasks_blocked']} blocked tasks out of "
               f"{project['tasks_total']}.")
    if project["days_late"]:
        summary += f" It is {project['days_late']} days behind its deadline."
    if project["last_update_note"]:
        summary += f" Latest update: {project['last_update_note']}"
    if not project["financials_visible"]:
        blocks.append(notice("Budget and cost are not shown for your role; you see your own tasks.", "denied"))
    return ToolResult(summary, blocks, accessed={"projects": 1, "tasks": project["tasks_total"]})


class TasksArgs(BaseModel):
    mine: bool = Field(True, description="Only tasks assigned to the caller")
    overdue: bool = False
    due_within_days: int | None = Field(None, description="Tasks due within this many days")
    project_id: str | None = None


@tool("projects.tasks_due", title="Tasks", args=TasksArgs, permissions=("projects.read",),
      description="Open tasks: the caller's own by default, or all tasks of a project for managers.",
      plan=("Read open tasks within your scope.", "Order them by due date."), link="/projects",
      examples=("What are my tasks?", "Show my overdue tasks", "Tasks due this week"))
def tasks_due(ctx: ToolContext, args: TasksArgs) -> ToolResult:
    result = ctx.core.projects.list_tasks(ctx.p, mine=args.mine, overdue=args.overdue or None, status="open",
                                          due_within_days=args.due_within_days, project_id=args.project_id,
                                          page_size=500)
    overdue = sum(1 for t in result["items"] if t["overdue"])
    blocks = [kpis([kpi("Open tasks", result["total"]), kpi("Overdue", overdue,
                                                            tone="warning" if overdue else None)]),
              table("Tasks", [col("number", "Task"), col("title", "Title"), col("project", "Project"),
                              col("assignee", "Assignee"), col("status", "Status", "status"),
                              col("due_date", "Due", "date"), col("days_overdue", "Days overdue", "days")],
                    result["items"], total_rows=result["total"],
                    link=link("/projects", mine=args.mine, overdue=args.overdue))]
    whose = "You have" if args.mine else "There are"
    return ToolResult(f"{whose} {plural(result['total'], 'open task')}, {overdue} overdue.", blocks,
                      data={"count": result["total"]}, accessed={"tasks": result["total"]})


class CreateTask(BaseModel):
    title: str = Field(description="What has to be done")
    project_id: str | None = None
    due_date: str | None = None
    priority: str = "medium"


def _preview_task(ctx: ToolContext, args: CreateTask) -> Preview:
    return Preview(title="Create a task", summary=f"Create the task \"{args.title}\" assigned to you.",
                   fields=[fld("Title", args.title), fld("Project", args.project_id or "none"),
                           fld("Due", args.due_date or "not set", "date" if args.due_date else "text"),
                           fld("Assignee", ctx.p.name)], args=args.model_dump())


@tool("projects.create_task", title="Create a task", args=CreateTask, risk="low", permissions=("projects.read",),
      description="Creates a task assigned to the caller, optionally in a project.",
      plan=("Identify the project, if one is named.", "Create the task assigned to you.",
            "Re-read the record to verify."), link="/projects", preview=_preview_task,
      examples=("Create a task to review the vendor shortlist by Friday", "Add a task: update the API documentation",
                "Remind me to call Meridian tomorrow"))
def create_task(ctx: ToolContext, args: CreateTask) -> ToolResult:
    task = ctx.core.projects.create_task(ctx.p, args.model_dump())
    blocks = [record(f"Task {task['number']}", "task", task["id"],
                     [fld("Title", task["title"]), fld("Project", task["project"] or "none"),
                      fld("Due", task["due_date"], "date"), fld("Assignee", task["assignee"])],
                     number=task["number"], status=task["status"],
                     link=f"/projects/{task['project_id']}" if task["project_id"] else "/projects")]
    return ToolResult(f"Task {task['number']} \"{task['title']}\" was created and assigned to you.", blocks,
                      records=[{"type": "task", "id": task["id"], "label": task["number"],
                                "expect": {"title": args.title[:200], "status": "todo",
                                           "assignee_id": ctx.p.employee_id}}], accessed={"tasks": 1})


@tool("projects.resource_allocation", title="Resource allocation", args=NoArgs, permissions=("projects.read",),
      description="Who is allocated to which project and who is allocated above 100%.",
      plan=("Read allocations of active projects.", "Sum each person's allocation.", "Flag totals above 100%."),
      link="/projects", examples=("Who is over-allocated?", "Show resource allocation", "Is anyone overbooked?"))
def resource_allocation(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.projects.allocations(ctx.p)
    people = [{**p, "projects_text": ", ".join(f"{x['project']} {x['percent']:g}%" for x in p["projects"])}
              for p in data["people"]]
    over = [p for p in people if p["over_allocated"]]
    blocks = [kpis([kpi("People allocated", len(people)), kpi("Over 100%", len(over),
                                                              tone="warning" if over else None)]),
              table("Allocation by person", [col("employee", "Employee"), col("department", "Department"),
                                             col("total_percent", "Allocated", "percent"),
                                             col("projects_text", "Projects")], people,
                    link="/projects?view=allocation")]
    summary = f"{plural(len(people), 'person is', 'people are')} allocated to active projects"
    if over:
        summary += "; over 100%: " + ", ".join(f"{p['employee']} ({p['total_percent']:g}%)" for p in over)
    return ToolResult(summary + ".", blocks, accessed={"allocations": len(data["items"])})


# ---------------------------------------------------------------------------------------------- operations
@tool("operations.bottlenecks", title="Operational bottlenecks", args=NoArgs, permissions=("operations.read",),
      description="Where work is stuck: blocked tasks, overdue deliveries by supplier, slow approvals, stale "
                  "projects, overdue task clusters and over-allocated people.",
      plan=("Identify the operations module.", "Group blocked tasks by what blocks them.",
            "Find overdue deliveries, slow approvals and stale projects.", "Rank the findings by severity."),
      link="/operations", examples=("Identify operational bottlenecks.", "What is holding work up?",
                                    "Where are we stuck?"))
def bottlenecks(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.projects.bottlenecks(ctx.p)
    findings = data["findings"]
    severity = data["by_severity"]
    blocks = [kpis([kpi("Findings", len(findings)), kpi("High", severity["high"],
                                                        tone="warning" if severity["high"] else None),
                    kpi("Medium", severity["medium"]), kpi("Low", severity["low"])]),
              table("Bottlenecks", [col("severity", "Severity", "status"), col("title", "Finding"),
                                    col("detail", "Detail"), col("count", "Count", "number")], findings,
                    link="/operations?view=bottlenecks")]
    if not findings:
        return ToolResult("No bottlenecks were found in the records.", blocks, accessed={"findings": 0})
    top = "; ".join(f["title"].rstrip(".") for f in findings[:3])
    return ToolResult(f"I found {plural(len(findings), 'bottleneck')}: {severity['high']} high, "
                      f"{severity['medium']} medium and {severity['low']} low severity. The most severe: {top}.",
                      blocks, accessed={"findings": len(findings)})


@tool("operations.weekly_report", title="Weekly operational report", args=NoArgs, risk="low",
      permissions=("operations.read",),
      description="The last seven days of operations: tasks, deliveries, approvals, project changes and "
                  "bottlenecks. Downloadable as Markdown and Excel.",
      plan=("Identify the operations module.", "Count tasks completed, due and overdue in the last seven days.",
            "Count deliveries received and late.", "Count approvals submitted and decided.",
            "List delayed projects and bottlenecks.", "Assemble the report and record that it was generated."),
      link="/operations", examples=("Prepare a weekly operational report.", "Weekly ops summary",
                                    "What happened in operations this week?"))
def weekly_report(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.projects.weekly_report(ctx.p)
    sections = reports.weekly_sections(data)
    markdown = reports.to_markdown(data["title"], sections, "Computed from live records.")
    downloads = [{"format": "md", "label": "Markdown", "url": "/api/operations/weekly-report?format=md"},
                 {"format": "xlsx", "label": "Excel", "url": "/api/operations/weekly-report?format=xlsx"}]
    tasks, deliveries, approvals = data["tasks"], data["deliveries"], data["approvals"]
    blocks = [kpis([kpi("Tasks completed", tasks["completed"]), kpi("Tasks overdue", tasks["overdue"]),
                    kpi("Deliveries received", deliveries["received"]),
                    kpi("Deliveries overdue", deliveries["overdue"]),
                    kpi("Approvals decided", approvals["approved"] + approvals["rejected"]),
                    kpi("Approvals pending", approvals["pending"])]),
              report(data["title"], sections, markdown, downloads)]
    delayed = data["projects"]["delayed"]
    summary = (f"The weekly operational report is ready: {tasks['completed']} tasks completed and "
               f"{tasks['overdue']} overdue; {deliveries['received']} deliveries received and "
               f"{deliveries['overdue']} overdue; {approvals['pending']} approvals pending; "
               f"{plural(len(delayed), 'delayed project')}. It can be downloaded as Markdown or Excel.")
    return ToolResult(summary, blocks, accessed={"projects": data["projects"]["active"],
                                                 "findings": len(data["bottlenecks"])})


@tool("operations.kpis", title="Operational KPIs", args=NoArgs, permissions=("operations.read",),
      description="On-time delivery rate, overdue tasks, approval cycle time and project health, each with the "
                  "counts behind it.",
      plan=("Compute the on-time delivery rate from deliveries.", "Count overdue and blocked tasks.",
            "Measure the approval cycle time.", "Summarise project health."), link="/operations",
      examples=("Show the operational KPIs", "What is our on-time delivery rate?", "Operations metrics"))
def operational_kpis(ctx: ToolContext, args: NoArgs) -> ToolResult:
    k = ctx.core.projects.kpis(ctx.p)
    blocks = [kpis([kpi("On-time delivery", k["on_time_delivery_rate"], "percent",
                        detail=f"{k['deliveries_on_time']} of {k['deliveries_judged']} deliveries"),
                    kpi("Overdue tasks", k["overdue_tasks"], detail=f"{k['open_tasks']} open"),
                    kpi("Blocked tasks", k["blocked_tasks"]),
                    kpi("Approval cycle", k["approval_cycle_days"], "days",
                        detail=f"{k['approvals_decided']} decided"),
                    kpi("Projects on track", k["projects_on_track"], detail=f"{k['projects_active']} active"),
                    kpi("Projects delayed", k["projects_delayed"])], title="Last 90 days")]
    rate = f"{k['on_time_delivery_rate']:g}%" if k["on_time_delivery_rate"] is not None else "not available"
    cycle = f"{k['approval_cycle_days']:g} days" if k["approval_cycle_days"] is not None else "not available"
    return ToolResult(f"Over the last 90 days: on-time delivery rate {rate}, {k['overdue_tasks']} overdue tasks, "
                      f"average approval cycle {cycle}, and {k['projects_delayed']} of {k['projects_active']} active "
                      "projects delayed.", blocks, accessed={"deliveries": k["deliveries_judged"],
                                                              "tasks": k["open_tasks"]})


# ---------------------------------------------------------------------------------------------- sales
@tool("sales.pipeline", title="Sales pipeline", args=NoArgs, permissions=("sales.read", "sales.manage"),
      allowed_if=_sales,
      description="Deals by stage, open and weighted value, win rate and the forecast by expected close month.",
      plan=("Read the deals by stage.", "Compute the weighted value and the win rate.",
            "Build the forecast by close month."), link="/sales",
      examples=("Show the sales pipeline", "What does the forecast look like?", "How many open deals do we have?"))
def sales_pipeline(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.sales.pipeline(ctx.p)
    forecast = ctx.core.sales.forecast(ctx.p)
    blocks = [kpis([kpi("Open deals", data["open_deals"]), kpi("Open value", data["open_value"], "currency"),
                    kpi("Weighted value", data["weighted_value"], "currency"),
                    kpi("Win rate, 12 months", data["win_rate_pct"], "percent")]),
              table("Pipeline by stage", [col("stage", "Stage", "status"), col("count", "Deals", "number"),
                                          col("value", "Value", "currency"),
                                          col("weighted_value", "Weighted", "currency")], data["stages"],
                    link="/sales"),
              chart("Forecast by expected close", "bar", "label",
                    [{"key": "weighted_value", "label": "Weighted value", "format": "currency"}],
                    forecast["months"])]
    rate = f"{data['win_rate_pct']:g}%" if data["win_rate_pct"] is not None else "not available"
    return ToolResult(f"{plural(data['open_deals'], 'open deal')} worth {eur(data['open_value'])}, weighted "
                      f"{eur(data['weighted_value'])}; win rate over the last 12 months {rate}.", blocks,
                      accessed={"deals": sum(s["count"] for s in data["stages"])})


class CustomerArgs(BaseModel):
    customer_id: str | None = Field(None, description="Customer id or name; omit for the customer list")


@tool("sales.customer_summary", title="Customer summary", args=CustomerArgs,
      permissions=("sales.read", "sales.manage"), allowed_if=_sales,
      description="A customer's revenue, open deals and receivables, or the customer list ranked by revenue.",
      plan=("Find the customer.", "Sum revenue and open invoices.", "List the open deals."), link="/sales/customers",
      examples=("Tell me about Alpine Retail Group", "Who are our biggest customers?",
                "How much does Solara Hotels owe us?"))
def customer_summary(ctx: ToolContext, args: CustomerArgs) -> ToolResult:
    if not args.customer_id:
        result = ctx.core.sales.list_customers(ctx.p, sort="revenue", order="desc", page_size=200)
        blocks = [table("Customers by revenue", [col("name", "Customer"), col("country", "Country"),
                                                 col("revenue_total", "Revenue", "currency"),
                                                 col("outstanding", "Outstanding", "currency"),
                                                 col("overdue", "Overdue", "currency"),
                                                 col("open_deals", "Open deals", "number")], result["items"],
                        link="/sales/customers")]
        top = result["items"][0] if result["items"] else None
        summary = f"{plural(result['total'], 'customer')}."
        if top:
            summary += f" The largest by revenue is {top['name']} with {eur(top['revenue_total'])}."
        return ToolResult(summary, blocks, accessed={"customers": result["total"]})
    c = ctx.core.sales.get_customer(ctx.p, args.customer_id)
    open_deals = [d for d in c["deals"] if d["stage"] not in ("won", "lost")]
    blocks = [record(c["name"], "customer", c["id"],
                     [fld("Industry", c["industry"]), fld("Location", f"{c['city']}, {c['country']}"),
                      fld("Account manager", c["account_manager"]), fld("Notes", c["notes"])],
                     status=c["status"], link=f"/sales/customers/{c['id']}", simulated=c["simulated"]),
              kpis([kpi("Revenue, last 12 months", c["revenue_12_months"], "currency"),
                    kpi("Outstanding", c["outstanding"], "currency"),
                    kpi("Overdue", c["overdue"], "currency", tone="warning" if c["overdue"] else None),
                    kpi("Open deals", len(open_deals))]),
              table("Open invoices", [col("number", "Invoice"), col("due_date", "Due", "date"),
                                      col("total", "Total", "currency"), col("status", "Status", "status")],
                    c["open_invoice_list"], link=link("/finance/receivables", customer_id=c["id"])),
              table("Open deals", [col("title", "Deal"), col("stage", "Stage", "status"),
                                   col("value", "Value", "currency"), col("expected_close", "Expected close", "date")],
                    open_deals, link="/sales")]
    summary = (f"{c['name']}: revenue of {eur(c['revenue_12_months'])} in the last 12 months, "
               f"{eur(c['outstanding'])} outstanding of which {eur(c['overdue'])} is overdue, and "
               f"{plural(len(open_deals), 'open deal')}.")
    if c["oldest_days_overdue"]:
        summary += f" The oldest overdue invoice is {c['oldest_days_overdue']} days past due."
    return ToolResult(summary, blocks, accessed={"customers": 1, "invoices": c["open_invoices"],
                                                 "deals": len(c["deals"])})
