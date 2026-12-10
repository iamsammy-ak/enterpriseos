"""Human resources routes. Field-level filtering and scopes are applied in ``HRService``."""

from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import Response

from ..core import Core
from ..permissions import Principal
from . import schemas as s
from .deps import SIGNED_IN, CoreDep, UserDep, export_list, perm

router = APIRouter(prefix="/api/hr", tags=["HR"])

EMPLOYEE_COLUMNS = [("number", "Number"), ("name", "Name"), ("title", "Title"), ("department", "Department"),
                    ("email", "Email"), ("manager", "Manager"), ("location", "Location"),
                    ("employment_type", "Employment type"), ("status", "Status"), ("hire_date", "Hire date")]
LEAVE_COLUMNS = [("number", "Number"), ("employee", "Employee"), ("department", "Department"),
                 ("leave_type", "Type"), ("start_date", "From"), ("end_date", "To"), ("days", "Days"),
                 ("status", "Status")]
ATTENDANCE_COLUMNS = [("date", "Date"), ("employee", "Employee"), ("department", "Department"),
                      ("status", "Status"), ("check_in", "Check-in"), ("check_out", "Check-out"), ("hours", "Hours")]
RECORDS = perm("hr.self (own)", "hr.team.read (own department)", "hr.records.read (all)")
FORMAT = Query("csv", description="csv or xlsx")


# ---------------------------------------------------------------------------------------------- directory
@router.get("/employees", response_model=s.Page[s.Employee], openapi_extra=perm("directory.read"),
            summary="Employee directory (never contains salary or personal data)")
def list_employees(q: str | None = None, department_id: str | None = None,
                   status: str | None = Query("active", description="active, terminated or all"),
                   location: str | None = None, manager_id: str | None = None, hired_from: str | None = None,
                   hired_to: str | None = None,
                   sort: str | None = Query(None, description="name, title, department, hire_date, location, number"),
                   order: str | None = None, page: int = 1, page_size: int = 50, c: Core = CoreDep,
                   p: Principal = UserDep) -> dict:
    return c.hr.list_employees(p, q=q, department_id=department_id, status=status, location=location,
                               manager_id=manager_id, hired_from=hired_from, hired_to=hired_to, sort=sort,
                               order=order, page=page, page_size=page_size)


@router.get("/employees/export", openapi_extra=perm("directory.read"), response_class=Response,
            summary="Export the directory as CSV or XLSX (directory fields only)")
def export_employees(format: str = FORMAT, q: str | None = None, department_id: str | None = None,
                     status: str | None = "active", location: str | None = None, c: Core = CoreDep,
                     p: Principal = UserDep) -> Response:
    return export_list(c, p, "hr", lambda **kw: c.hr.list_employees(p, **kw), EMPLOYEE_COLUMNS, "employees", format,
                       q=q, department_id=department_id, status=status, location=location)


@router.post("/employees", response_model=s.EmployeeProfile, openapi_extra=perm("hr.manage"),
             summary="Add an employee (a hire); starts onboarding workflows")
def create_employee(body: s.EmployeeIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.create_employee(p, body.model_dump())


@router.get("/employees/{employee_id}", response_model=s.EmployeeProfile,
            openapi_extra=perm("directory.read", note="salary needs hr.salary.read, personal data hr.personal.read, "
                                                      "leave data hr.team.read or hr.records.read; own profile "
                                                      "shows everything. Withheld groups are listed in "
                                                      "`restricted`."),
            summary="Employee profile filtered to what the caller may see")
def get_employee(employee_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.get_employee(p, employee_id)


@router.post("/employees/{employee_id}/salary-change", response_model=s.ActionOutcome,
             openapi_extra=perm("hr.manage", note="High risk: applied only after the approval chain approves."),
             summary="Propose a salary change (goes to approval)")
def salary_change(employee_id: str, body: s.SalaryChangeIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.propose_salary_change(p, employee_id, body.new_salary, body.reason)


@router.post("/employees/{employee_id}/change", response_model=s.ActionOutcome,
             openapi_extra=perm("hr.manage", note="High risk: applied only after the approval chain approves."),
             summary="Propose a change to title, department, manager, location or employment type")
def employee_change(employee_id: str, body: s.EmployeeChangeIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.propose_employee_change(p, employee_id, body.model_dump(exclude_unset=True))


@router.get("/organisation", response_model=s.Organisation, openapi_extra=perm("directory.read"),
            summary="Departments, heads, headcount and the reporting tree")
def organisation(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.org_structure(p)


@router.get("/headcount", response_model=s.Headcount, openapi_extra=perm("directory.read"),
            summary="Headcount by department and location; joiners and leavers per quarter")
def headcount(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.headcount(p)


@router.get("/joiners", response_model=s.Joiners, openapi_extra=perm("directory.read"),
            summary="Employees who joined in a period")
def joiners(period: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.joiners(p, period)


# ---------------------------------------------------------------------------------------------- leave
def _leave_filters(status: str | None, employee_id: str | None, department_id: str | None,
                   leave_type: str | None, mine: bool, on_date: str | None, date_from: str | None,
                   date_to: str | None) -> dict:
    return {"status": status, "employee_id": employee_id, "department_id": department_id, "leave_type": leave_type,
            "mine": mine, "on_date": on_date, "date_from": date_from, "date_to": date_to}


@router.get("/leave", response_model=s.LeavePage, openapi_extra=RECORDS, summary="Leave requests")
def list_leave(status: str | None = None, employee_id: str | None = None, department_id: str | None = None,
               leave_type: str | None = None, mine: bool = False,
               on_date: str | None = Query(None, description="Only leave that covers this day"),
               date_from: str | None = None, date_to: str | None = None,
               sort: str | None = Query(None, description="start_date, end_date, employee, status, days, "
                                                          "department, created_at"),
               order: str | None = None, page: int = 1, page_size: int = 50, c: Core = CoreDep,
               p: Principal = UserDep) -> dict:
    filters = _leave_filters(status, employee_id, department_id, leave_type, mine, on_date, date_from, date_to)
    return c.hr.list_leave(p, **filters, sort=sort, order=order, page=page, page_size=page_size)


@router.get("/leave/export", openapi_extra=RECORDS, response_class=Response,
            summary="Export leave requests (same scope) as CSV or XLSX")
def export_leave(format: str = FORMAT, status: str | None = None, employee_id: str | None = None,
                 department_id: str | None = None, leave_type: str | None = None, mine: bool = False,
                 on_date: str | None = None, date_from: str | None = None, date_to: str | None = None,
                 c: Core = CoreDep, p: Principal = UserDep) -> Response:
    filters = _leave_filters(status, employee_id, department_id, leave_type, mine, on_date, date_from, date_to)
    return export_list(c, p, "hr", lambda **kw: c.hr.list_leave(p, **kw), LEAVE_COLUMNS, "leave", format, **filters)


@router.get("/leave/on-leave", response_model=s.OnLeave, openapi_extra=RECORDS,
            summary="Who is on approved leave on a day (default today), within the caller's scope")
def on_leave(date: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.on_leave(p, date)


@router.get("/leave/balance", response_model=s.LeaveBalance, openapi_extra=RECORDS,
            summary="Annual leave balance (own by default)")
def leave_balance(employee_id: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.leave_balance(p, employee_id)


@router.post("/leave", response_model=s.ActionOutcome,
             openapi_extra=perm("hr.self", note="Own leave; hr.manage may enter leave for someone else. Goes to "
                                                "the approval chain."),
             summary="Request leave")
def request_leave(body: s.LeaveIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.request_leave(p, body.model_dump())


@router.get("/leave/{leave_id}", response_model=s.LeaveRequest, openapi_extra=RECORDS,
            summary="One leave request with its approval request")
def get_leave(leave_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.get_leave(p, leave_id)


# ---------------------------------------------------------------------------------------------- attendance
@router.get("/attendance", response_model=s.AttendancePage, openapi_extra=RECORDS,
            summary="Attendance records (last 90 days are kept)")
def attendance(employee_id: str | None = None, department_id: str | None = None, period: str | None = None,
               date_from: str | None = None, date_to: str | None = None, status: str | None = None,
               sort: str | None = Query(None, description="date, employee, status, hours"),
               order: str | None = None, page: int = 1, page_size: int = 100, c: Core = CoreDep,
               p: Principal = UserDep) -> dict:
    return c.hr.attendance(p, employee_id=employee_id, department_id=department_id, period=period,
                           date_from=date_from, date_to=date_to, status=status, sort=sort, order=order, page=page,
                           page_size=page_size)


@router.get("/attendance/export", openapi_extra=RECORDS, response_class=Response,
            summary="Export attendance (same scope) as CSV or XLSX")
def export_attendance(format: str = FORMAT, employee_id: str | None = None, department_id: str | None = None,
                      period: str | None = None, date_from: str | None = None, date_to: str | None = None,
                      status: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> Response:
    return export_list(c, p, "hr", lambda **kw: c.hr.attendance(p, **kw), ATTENDANCE_COLUMNS, "attendance", format,
                       employee_id=employee_id, department_id=department_id, period=period, date_from=date_from,
                       date_to=date_to, status=status)


@router.get("/attendance/report", response_model=s.AttendanceReport, openapi_extra=RECORDS,
            summary="Attendance summary per employee and department (default: this month)")
def attendance_report(period: str | None = None, department_id: str | None = None, c: Core = CoreDep,
                      p: Principal = UserDep) -> dict:
    return c.hr.attendance_report(p, period, department_id)


# ---------------------------------------------------------------------------------------------- recruitment
@router.get("/recruitment/openings", response_model=list[s.Opening],
            openapi_extra=perm("hr.records.read", "hr.team.read (own department)"),
            summary="Job openings with candidate counts per stage")
def openings(status: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> list[dict]:
    return c.hr.list_openings(p, status)


@router.get("/recruitment/candidates", response_model=s.Page[s.Candidate], openapi_extra=perm("hr.records.read"),
            summary="Candidates")
def candidates(opening_id: str | None = None, stage: str | None = None, q: str | None = None, page: int = 1,
               page_size: int = 100, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.list_candidates(p, opening_id=opening_id, stage=stage, q=q, page=page, page_size=page_size)


@router.get("/recruitment/pipeline", response_model=s.Pipeline,
            openapi_extra=perm("hr.records.read", "hr.team.read (own department)"),
            summary="Recruitment pipeline: openings and candidates by stage")
def recruitment_pipeline(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.recruitment_pipeline(p)


@router.post("/recruitment/candidates/{candidate_id}/move", response_model=s.Candidate,
             openapi_extra=perm("hr.manage"), summary="Move a candidate to another stage")
def move_candidate(candidate_id: str, body: s.StageIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.move_candidate(p, candidate_id, body.stage)


# ---------------------------------------------------------------------------------------------- payroll
@router.get("/payroll/runs", response_model=s.PayrollRuns, openapi_extra=perm("payroll.read"),
            summary="Payroll runs (simulated administrative records; nothing is paid)")
def payroll_runs(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.payroll_runs(p)


@router.post("/payroll/runs", response_model=s.PayrollRun, openapi_extra=perm("payroll.manage"),
             summary="Prepare a draft payroll run for a month (a record only)")
def prepare_payroll(body: s.PayrollRunIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.prepare_payroll_run(p, body.period)


@router.get("/payroll/runs/{run_id}", response_model=s.PayrollRun,
            openapi_extra=perm("payroll.read", note="Individual payslips only with payroll.manage."),
            summary="One payroll run with totals by department")
def payroll_run(run_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.payroll_run(p, run_id)


@router.get("/payroll/summary", response_model=s.PayrollSummary, openapi_extra=perm("payroll.read"),
            summary="Payroll totals by month and department")
def payroll_summary(period: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.payroll_summary(p, period)


@router.get("/payroll/my-payslips", response_model=s.Payslips, openapi_extra=perm("hr.self"),
            summary="The caller's own payslips")
def my_payslips(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.my_payslips(p)


# ---------------------------------------------------------------------------------------------- onboarding
@router.get("/onboarding", response_model=s.Onboarding, openapi_extra=RECORDS,
            summary="Onboarding checklists of recent joiners")
def onboarding(employee_id: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.onboarding(p, employee_id)


@router.post("/onboarding/tasks/{task_id}/complete", openapi_extra=SIGNED_IN | {
    "x-permission": "hr.manage, the employee's department manager, or the employee"},
             summary="Mark an onboarding task done (or reopen it)")
def complete_onboarding(task_id: str, body: s.DoneIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.complete_onboarding_task(p, task_id, body.done)


@router.post("/onboarding/{employee_id}", response_model=s.OnboardingCreated, openapi_extra=perm("hr.manage"),
             summary="Create the standard onboarding checklist for an employee")
def create_onboarding(employee_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.hr.create_onboarding_tasks(p, employee_id)
