"""Human resources tools. Scopes (own, team, everyone) and field filtering are applied by ``HRService``."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, Field

from ...util import fmt_date, working_days
from ..schemas import (
    Preview,
    ToolContext,
    ToolResult,
    approval_block,
    chart,
    col,
    fld,
    kpi,
    kpis,
    notice,
    record,
    table,
)
from .common import approval_preview, eur, link, plural
from .registry import NoArgs, tool

DIRECTORY_COLUMNS = [col("name", "Name"), col("title", "Title"), col("department", "Department"),
                     col("location", "Location"), col("hire_date", "Joined", "date")]


class OnLeave(BaseModel):
    date: str | None = Field(None, description="Day to check (default today)")


def _verify_on_leave(ctx: ToolContext, args: OnLeave, result: ToolResult) -> list[dict[str, Any]]:
    day = result.data["date"]
    where, params = "l.company_id = ? AND l.status = 'approved' AND l.start_date <= ? AND l.end_date >= ?", [
        ctx.p.company_id, day, day]
    if not ctx.p.can("hr.records.read"):
        if ctx.p.can("hr.team.read") and ctx.p.department_id:
            where += " AND (e.department_id = ? OR e.id = ?)"
            params += [ctx.p.department_id, ctx.p.employee_id or ""]
        else:
            where += " AND e.id = ?"
            params.append(ctx.p.employee_id or "")
    count = ctx.core.db.scalar(f"SELECT COUNT(*) FROM leave_requests l JOIN employees e ON e.id = l.employee_id "
                               f"WHERE {where}", params, 0)
    return [{"check": "people on leave recounted", "expected": result.data["count"], "actual": count,
             "ok": count == result.data["count"]}]


@tool("hr.on_leave", title="Who is on leave", args=OnLeave, permissions=("hr.self", "hr.records.read"),
      description="People whose approved leave covers a day (today by default), within what the caller may see: "
                  "everyone for HR, the own department for managers, only oneself otherwise.",
      plan=("Identify the HR module.", "Read approved leave that covers the day, within your scope.",
            "Verify the count with a second query."), link="/hr/leave", verify=_verify_on_leave,
      examples=("Show me employees currently on leave.", "Who is off today?", "Who's on holiday this Friday?"))
def on_leave(ctx: ToolContext, args: OnLeave) -> ToolResult:
    data = ctx.core.hr.on_leave(ctx.p, args.date)
    day = date.fromisoformat(data["date"])
    when = "today" if day == ctx.today else f"on {fmt_date(day)}"
    blocks = [kpis([kpi("On leave", data["count"]), kpi("Scope", data["scope"], "text")]),
              table(f"On leave {when}", [col("employee", "Employee"), col("department", "Department"),
                                         col("leave_type", "Type"), col("start_date", "From", "date"),
                                         col("end_date", "To", "date"), col("days", "Days", "number")], data["items"],
                    link=link("/hr/leave", status="approved", on_date=data["date"]))]
    summary = f"{plural(data['count'], 'person', 'people')} {'is' if data['count'] == 1 else 'are'} on leave {when}"
    summary += f" (showing {data['scope']})."
    if data["scope"] == "your own records":
        blocks.append(notice("You can see only your own leave. HR and department managers see their teams.", "info"))
    return ToolResult(summary, blocks, data={"count": data["count"], "date": data["date"]},
                      accessed={"leave_requests": data["count"]})


class AttendanceArgs(BaseModel):
    period: str | None = Field(None, description="Default this_month")
    department_id: str | None = None


@tool("hr.attendance_report", title="Attendance report", args=AttendanceArgs, risk="low",
      permissions=("hr.self", "hr.records.read"),
      description="Attendance summary per department and employee for a period (default: this month), within the "
                  "caller's scope.",
      plan=("Identify the HR module.", "Read attendance records for the period, within your scope.",
            "Summarise days present, remote, on leave, sick and absent.", "Compute attendance rates."),
      link="/hr/attendance", examples=("Prepare the monthly attendance report.", "Attendance for Engineering "
                                                                                 "last month",
                                       "How was attendance this month?"))
def attendance_report(ctx: ToolContext, args: AttendanceArgs) -> ToolResult:
    data = ctx.core.hr.attendance_report(ctx.p, args.period, args.department_id)
    totals = data["totals"]
    columns = [col("department", "Department"), col("employees", "Employees", "number"),
               col("present", "Office days", "number"), col("remote", "Remote days", "number"),
               col("on_leave", "Leave days", "number"), col("sick", "Sick days", "number"),
               col("absent", "Absent days", "number"), col("attendance_rate", "Attendance", "percent")]
    blocks = [
        kpis([kpi("Attendance rate", totals["attendance_rate"], "percent"), kpi("Employees", totals["employees"]),
              kpi("Sick days", totals["sick"]), kpi("Absent days", totals["absent"]),
              kpi("Remote days", totals["remote"])], title=data["period"]["label"]),
        table("By department", columns, data["departments"],
              link=link("/hr/attendance", period=data["period"]["key"])),
        table("By employee", [col("employee", "Employee"), col("department", "Department"),
                              col("present", "Office", "number"), col("remote", "Remote", "number"),
                              col("on_leave", "Leave", "number"), col("sick", "Sick", "number"),
                              col("absent", "Absent", "number"), col("attendance_rate", "Attendance", "percent")],
              data["employees"], total_rows=len(data["employees"]))]
    rate = f"{totals['attendance_rate']:g}%" if totals["attendance_rate"] is not None else "not available"
    summary = (f"Attendance report for {data['period']['label']} ({data['scope']}): attendance rate {rate} across "
               f"{plural(totals['employees'], 'employee')}; {plural(totals['sick'], 'sick day')} and "
               f"{plural(totals['absent'], 'absent day')}.")
    return ToolResult(summary, blocks, data={"employees": totals["employees"]},
                      accessed={"attendance_days": totals["days"]})


class PeriodArgs(BaseModel):
    period: str | None = Field(None, description="Default this_quarter")


def _verify_joiners(ctx: ToolContext, args: PeriodArgs, result: ToolResult) -> list[dict[str, Any]]:
    count = ctx.core.db.scalar("SELECT COUNT(*) FROM employees WHERE company_id = ? AND hire_date BETWEEN ? AND ?",
                               (ctx.p.company_id, result.data["start"], result.data["end"]), 0)
    return [{"check": "joiners recounted", "expected": result.data["count"], "actual": count,
             "ok": count == result.data["count"]}]


@tool("hr.new_joiners", title="New joiners", args=PeriodArgs, permissions=("directory.read",),
      description="Employees who joined in a period, by department, with the previous period for comparison.",
      plan=("Identify the HR module.", "Count employees by hire date in the period.",
            "Verify the count with a second query."), link="/hr", verify=_verify_joiners,
      examples=("How many employees joined this quarter?", "Who started last month?", "New hires this year"))
def new_joiners(ctx: ToolContext, args: PeriodArgs) -> ToolResult:
    data = ctx.core.hr.joiners(ctx.p, args.period)
    period = data["period"]
    blocks = [kpis([kpi("Joined", data["count"]), kpi(f"Joined in {period['previous_label']}",
                                                       data["previous_count"])], title=period["label"]),
              table(f"Joined in {period['label']}", DIRECTORY_COLUMNS, data["items"],
                    link=link("/hr", hired_from=period["start"], hired_to=period["end"]))]
    summary = f"{plural(data['count'], 'employee')} joined in {period['label']}"
    if data["by_department"]:
        summary += " (" + ", ".join(f"{d['department']} {d['count']}" for d in data["by_department"]) + ")"
    summary += f"; {data['previous_count']} joined in {period['previous_label']}."
    return ToolResult(summary, blocks, data={"count": data["count"], "start": period["start"], "end": period["end"]},
                      accessed={"employees": data["count"]})


def _verify_headcount(ctx: ToolContext, args: NoArgs, result: ToolResult) -> list[dict[str, Any]]:
    count = ctx.core.db.scalar("SELECT COUNT(*) FROM employees WHERE company_id = ? AND status = 'active'",
                               (ctx.p.company_id,), 0)
    return [{"check": "active employees recounted", "expected": result.data["total"], "actual": count,
             "ok": count == result.data["total"]}]


@tool("hr.headcount", title="Headcount", args=NoArgs, permissions=("directory.read",),
      description="Active employees by department and location, and joiners and leavers per quarter.",
      plan=("Count active employees by department and location.", "Count joiners and leavers per quarter."),
      link="/hr", verify=_verify_headcount,
      examples=("How many employees do we have?", "Headcount by department", "What is our team size?"))
def headcount(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.hr.headcount(ctx.p)
    blocks = [kpis([kpi("Active employees", data["total"]), kpi("Departments", len(data["by_department"]))]),
              chart("Headcount by department", "bar", "department",
                    [{"key": "headcount", "label": "Employees", "format": "number"}], data["by_department"]),
              table("By department", [col("department", "Department"), col("headcount", "Employees", "number")],
                    data["by_department"], totals={"headcount": data["total"]}, link="/hr"),
              table("By quarter", [col("label", "Quarter"), col("joined", "Joined", "number"),
                                   col("left", "Left", "number"), col("headcount", "Headcount at end", "number")],
                    data["quarters"])]
    largest = data["by_department"][0]
    return ToolResult(f"There are {data['total']} active employees; the largest department is "
                      f"{largest['department']} with {largest['headcount']}.", blocks, data={"total": data["total"]},
                      accessed={"employees": data["total"]})


class EmployeeArgs(BaseModel):
    employee_id: str = Field(description="Employee id or email")


@tool("hr.employee_lookup", title="Employee profile", args=EmployeeArgs, permissions=("directory.read",),
      description="An employee's profile. Salary, personal data and leave data appear only if the caller is "
                  "permitted to see them; otherwise they are listed as restricted.",
      plan=("Find the employee in the directory.", "Check which field groups you may see.",
            "Return the permitted fields."), link="/hr",
      examples=("Who is Stefan Novak?", "Show Emma Lindqvist's profile", "What is Tom Becker's salary?"))
def employee_lookup(ctx: ToolContext, args: EmployeeArgs) -> ToolResult:
    profile = ctx.core.hr.get_employee(ctx.p, args.employee_id)
    fields = [fld("Title", profile["title"]), fld("Department", profile["department"]),
              fld("Manager", profile["manager"]), fld("Email", profile["email"]),
              fld("Location", profile["location"]), fld("Joined", profile["hire_date"], "date")]
    if "salary" in profile:
        fields.append(fld("Salary (annual)", profile["salary"], "currency"))
    if profile.get("leave_balance"):
        fields.append(fld("Annual leave remaining", profile["leave_balance"]["remaining"], "days"))
    if profile.get("personal"):
        fields += [fld("Phone", profile["personal"]["phone"]), fld("Birth date", profile["personal"]["birth_date"],
                                                                   "date")]
    blocks = [record(profile["name"], "employee", profile["id"], fields, number=profile.get("number"),
                     status=profile["status"], link=f"/hr/employees/{profile['id']}")]
    summary = (f"{profile['name']} is {profile['title']} in {profile['department']}"
               + (f", reporting to {profile['manager']}" if profile["manager"] else "") + ".")
    names = {"salary": "salary", "personal": "personal data", "hr_record": "leave and attendance"}
    if profile["restricted"]:
        hidden = ", ".join(names[r] for r in profile["restricted"])
        blocks.append(notice(f"Not shown because your role does not allow it: {hidden}.", "denied",
                             "Restricted fields"))
        summary += f" Your role does not allow me to show: {hidden}."
    return ToolResult(summary, blocks, data={"restricted": profile["restricted"]}, accessed={"employees": 1})


class ListEmployees(BaseModel):
    department_id: str | None = None
    q: str | None = Field(None, description="Search in name, title or email")
    location: str | None = None


@tool("hr.list_employees", title="Employee directory", args=ListEmployees, permissions=("directory.read",),
      description="The employee directory (name, title, department, location), optionally for one department.",
      plan=("Read the employee directory with the filters.",), link="/hr",
      examples=("List employees in Sales", "Show the engineering team", "Show everyone in Finance"))
def list_employees(ctx: ToolContext, args: ListEmployees) -> ToolResult:
    result = ctx.core.hr.list_employees(ctx.p, department_id=args.department_id, q=args.q, location=args.location,
                                        page_size=500)
    where = ""
    if args.department_id:
        where = f" in {ctx.core.hr.department_name(args.department_id)}"
    elif args.location:
        where = f" in {args.location}"
    blocks = [kpis([kpi("Employees", result["total"])]),
              table(f"Employees{where}", DIRECTORY_COLUMNS, result["items"], total_rows=result["total"],
                    link=link("/hr", department_id=args.department_id, q=args.q, location=args.location))]
    return ToolResult(f"{plural(result['total'], 'active employee')}{where}.", blocks,
                      data={"count": result["total"]}, accessed={"employees": result["total"]})


# ---------------------------------------------------------------------------------------------- leave
class RequestLeave(BaseModel):
    start_date: str = Field(description="First day of leave (YYYY-MM-DD)")
    end_date: str | None = Field(None, description="Last day of leave (default: the start date)")
    leave_type: str = Field("annual", description="annual, sick, parental, unpaid or other")
    reason: str | None = None


def _preview_leave(ctx: ToolContext, args: RequestLeave) -> Preview:
    start = date.fromisoformat(args.start_date)
    end = date.fromisoformat(args.end_date) if args.end_date else start
    return Preview(
        title="Request leave", summary=f"Request {args.leave_type} leave from {fmt_date(start)} to {fmt_date(end)}.",
        fields=[fld("Type", args.leave_type), fld("From", start.isoformat(), "date"),
                fld("To", end.isoformat(), "date"), fld("Working days", working_days(start, end), "number"),
                fld("Reason", args.reason or "")],
        args=args.model_dump(), approval=approval_preview(ctx, "leave", None, ctx.p.department_id))


@tool("hr.request_leave", title="Request leave", args=RequestLeave, risk="low", permissions=("hr.self",),
      description="Requests leave for the caller. The request goes to the department manager for approval.",
      plan=("Identify the HR module.", "Check the dates and your leave balance.", "Create the leave request.",
            "Submit it to your department manager.", "Re-read the request to verify."),
      link="/hr/leave", preview=_preview_leave,
      examples=("Request leave from 3 March to 7 March", "I need next Friday off",
                "Book annual leave 12-16 January"))
def request_leave(ctx: ToolContext, args: RequestLeave) -> ToolResult:
    result = ctx.core.hr.request_leave(ctx.p, args.model_dump())
    leave, approval = result["record"], result["approval"]
    blocks = [record(f"Leave request {leave['number']}", "leave_request", leave["id"],
                     [fld("Type", leave["leave_type"]), fld("From", leave["start_date"], "date"),
                      fld("To", leave["end_date"], "date"), fld("Working days", leave["days"], "number")],
                     number=leave["number"], status=leave["status"], link="/hr/leave"), approval_block(approval)]
    return ToolResult(result["message"], blocks, status=result["outcome"], approval=approval,
                      records=[{"type": "leave_request", "id": leave["id"], "label": leave["number"],
                                "expect": {"start_date": args.start_date, "status": leave["status"],
                                           "employee_id": ctx.p.employee_id}}],
                      accessed={"leave_requests": 1})


@tool("hr.leave_balance", title="Leave balance", args=NoArgs, permissions=("hr.self",),
      description="The caller's annual leave entitlement, days used, pending and remaining.",
      plan=("Read your leave entitlement and approved leave this year.",), link="/hr/leave",
      examples=("How many leave days do I have left?", "What is my holiday balance?", "My remaining vacation"))
def leave_balance(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.hr.leave_balance(ctx.p)
    blocks = [kpis([kpi("Remaining", data["remaining"], "days"), kpi("Entitled", data["entitled"], "days"),
                    kpi("Carried over", data["carried_over"], "days"), kpi("Used", data["used"], "days"),
                    kpi("Pending approval", data["pending"], "days")], title=f"Annual leave {data['year']}")]
    return ToolResult(f"You have {data['remaining']:g} days of annual leave left in {data['year']}: "
                      f"{data['entitled']:g} entitled plus {data['carried_over']:g} carried over, {data['used']:g} "
                      f"used and {data['pending']:g} pending approval.", blocks, accessed={"leave_balances": 1})


class LeaveList(BaseModel):
    status: str | None = Field("pending", description="pending, approved, rejected or cancelled")
    department_id: str | None = None
    mine: bool = False


@tool("hr.list_leave", title="Leave requests", args=LeaveList, permissions=("hr.self", "hr.records.read"),
      description="Leave requests by status, within the caller's scope.",
      plan=("Read leave requests with the status, within your scope.",), link="/hr/leave",
      examples=("Show pending leave requests", "Which leave requests are waiting for approval?",
                "My leave requests"))
def list_leave(ctx: ToolContext, args: LeaveList) -> ToolResult:
    result = ctx.core.hr.list_leave(ctx.p, status=args.status, department_id=args.department_id, mine=args.mine,
                                    sort="start_date", order="asc", page_size=500)
    blocks = [kpis([kpi("Leave requests", result["total"]), kpi("Scope", result["scope"], "text")]),
              table("Leave requests", [col("number", "Number"), col("employee", "Employee"),
                                       col("department", "Department"), col("leave_type", "Type"),
                                       col("start_date", "From", "date"), col("end_date", "To", "date"),
                                       col("days", "Days", "number"), col("status", "Status", "status")],
                    result["items"], total_rows=result["total"], link=link("/hr/leave", status=args.status))]
    label = f"{args.status} " if args.status else ""
    return ToolResult(f"{plural(result['total'], f'{label}leave request')} (showing {result['scope']}).", blocks,
                      data={"count": result["total"]}, accessed={"leave_requests": result["total"]})


# ---------------------------------------------------------------------------------------------- payroll, recruiting
@tool("hr.payroll_summary", title="Payroll summary", args=PeriodArgs, permissions=("payroll.read",),
      description="Payroll totals by month and department. Payroll is a simulated administrative module: the runs "
                  "are records only and nothing is paid.",
      plan=("Check that you may see payroll totals.", "Sum the payroll runs in the period.",
            "Break the cost down by department."), link="/hr/payroll",
      examples=("Show the payroll summary", "What did payroll cost last quarter?", "Payroll by department"))
def payroll_summary(ctx: ToolContext, args: PeriodArgs) -> ToolResult:
    data = ctx.core.hr.payroll_summary(ctx.p, args.period)
    blocks = [notice(data["note"], "simulated", "Simulated administrative module"),
              kpis([kpi("Payroll runs", data["runs"]), kpi("Gross", data["gross_total"], "currency"),
                    kpi("Employer cost", data["employer_cost_total"], "currency"),
                    kpi("Net", data["net_total"], "currency")], title=data["period"]["label"]),
              chart("Employer cost by month", "bar", "period",
                    [{"key": "employer_cost", "label": "Employer cost", "format": "currency"}], data["monthly"]),
              table("By department", [col("department", "Department"), col("employees", "Employees", "number"),
                                      col("gross", "Gross", "currency"),
                                      col("employer_cost", "Employer cost", "currency")], data["by_department"],
                    link="/hr/payroll")]
    return ToolResult(f"Payroll for {data['period']['label']}: {plural(data['runs'], 'run')}, gross "
                      f"{eur(data['gross_total'])}, employer cost {eur(data['employer_cost_total'])}. These are "
                      "simulated administrative records; nothing is paid through EnterpriseOS.", blocks,
                      status="simulated", accessed={"payroll_runs": data["runs"]})


@tool("hr.my_payslips", title="My payslips", args=NoArgs, permissions=("hr.self",),
      description="The caller's own payslips (simulated administrative records).",
      plan=("Read your own payslips.",), link="/hr/payroll",
      examples=("Show my payslips", "My last payslip", "What was my net pay last month?"))
def my_payslips(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.hr.my_payslips(ctx.p)
    blocks = [notice(data["note"], "simulated", "Simulated administrative module"),
              table("My payslips", [col("period", "Month"), col("pay_date", "Pay date", "date"),
                                    col("gross", "Gross", "currency"), col("deductions", "Deductions", "currency"),
                                    col("net", "Net", "currency")], data["items"], link="/hr/payroll")]
    summary = f"You have {plural(len(data['items']), 'payslip')} on record"
    if data["items"]:
        latest = data["items"][0]
        summary += f"; the latest is {latest['period']} with net {eur(latest['net'])}"
    return ToolResult(summary + ". These are simulated administrative records.", blocks, status="simulated",
                      accessed={"payslips": len(data["items"])})


@tool("hr.recruitment_pipeline", title="Recruitment pipeline", args=NoArgs,
      permissions=("hr.records.read", "hr.team.read"),
      description="Open positions and candidates by stage (own department's openings for managers).",
      plan=("Read the job openings within your scope.", "Count candidates per stage."), link="/hr/recruitment",
      examples=("Show the recruitment pipeline", "How many open positions do we have?",
                "Where are we with hiring?"))
def recruitment_pipeline(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.hr.recruitment_pipeline(ctx.p)
    stages = {s["stage"]: s["count"] for s in data["stages"]}
    rows = [{**o, **{f"stage_{k}": v for k, v in o["candidates"].items()}} for o in data["openings"]]
    blocks = [kpis([kpi("Open positions", data["open_positions"]), kpi("Openings", len(data["openings"])),
                    kpi("Candidates", data["candidates"]), kpi("In interview", stages.get("interview", 0)),
                    kpi("Offers", stages.get("offer", 0))]),
              chart("Candidates by stage", "bar", "stage",
                    [{"key": "count", "label": "Candidates", "format": "number"}], data["stages"]),
              table("Openings", [col("title", "Opening"), col("department", "Department"),
                                 col("location", "Location"), col("openings", "Positions", "number"),
                                 col("candidate_count", "Candidates", "number"),
                                 col("stage_interview", "Interview", "number"), col("stage_offer", "Offer", "number"),
                                 col("days_open", "Days open", "days")], rows, link="/hr/recruitment")]
    return ToolResult(f"{plural(data['open_positions'], 'position')} open across "
                      f"{plural(len(data['openings']), 'opening')}, with {plural(data['candidates'], 'candidate')} "
                      f"in the pipeline: {stages.get('interview', 0)} in interview and {stages.get('offer', 0)} at "
                      "offer stage.", blocks, accessed={"job_openings": len(data["openings"]),
                                                        "candidates": data["candidates"]})


@tool("hr.onboarding_status", title="Onboarding status", args=NoArgs, permissions=("hr.self", "hr.records.read"),
      description="Onboarding checklists of recent joiners, within the caller's scope.",
      plan=("Read onboarding tasks of recent joiners within your scope.", "Compute progress per person."),
      link="/hr/onboarding", examples=("How is onboarding going?", "Show onboarding progress for new joiners",
                                       "Which onboarding tasks are overdue?"))
def onboarding_status(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.hr.onboarding(ctx.p)
    people = data["items"]
    overdue = sum(p["overdue"] for p in people)
    blocks = [kpis([kpi("People onboarding", len(people)), kpi("Overdue tasks", overdue,
                                                               tone="warning" if overdue else None)]),
              table("Onboarding", [col("employee", "Employee"), col("department", "Department"),
                                   col("hire_date", "Joined", "date"), col("done", "Done", "number"),
                                   col("total", "Tasks", "number"), col("overdue", "Overdue", "number"),
                                   col("progress_pct", "Progress", "percent")], people, link="/hr/onboarding")]
    return ToolResult(f"{plural(len(people), 'person', 'people')} {'has' if len(people) == 1 else 'have'} an "
                      f"onboarding checklist (showing {data['scope']}); {plural(overdue, 'task')} "
                      f"{'is' if overdue == 1 else 'are'} overdue.", blocks,
                      accessed={"onboarding_tasks": sum(p["total"] for p in people)})
