"""Human resources: directory, profiles, leave, attendance, recruitment, onboarding and the payroll module.

Field-level filtering happens here: an employee profile returned to a caller without the permission simply has no
salary or personal data, whichever way it was requested (page, search, export, agent). Payroll is a simulated
administrative module: runs are records, nothing is ever paid.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..errors import Conflict, Invalid, NotFound
from ..permissions import Principal
from ..util import (
    add_months,
    fmt_date,
    fmt_eur,
    fold,
    new_id,
    parse_date,
    quarter_end,
    quarter_of,
    quarter_start,
    r2,
    shift_quarter,
    working_days,
)
from .base import Service, like
from .finance import outcome, waiting_text

LEAVE_TYPES = ("annual", "sick", "parental", "unpaid", "other")
LEAVE_STATUSES = ("pending", "approved", "rejected", "cancelled")
CANDIDATE_STAGES = ("applied", "screening", "interview", "offer", "hired", "rejected")
ATTENDANCE_STATUSES = ("present", "remote", "leave", "sick", "absent")
PAYROLL_NOTE = "Simulated administrative module: payroll runs are records only, nothing is paid."
DIRECTORY = ("e.id, e.number, e.name, e.first_name, e.last_name, e.email, e.title, e.department_id, "
             "d.name AS department, e.manager_id, m.name AS manager, e.location, e.employment_type, e.status, "
             "e.hire_date, e.source")
ONBOARDING_TEMPLATE = [("Sign employment documents", "hr", 0), ("Laptop and accounts ready", "operations", 0),
                       ("Security and privacy training", "operations", 5), ("Meet your buddy", "hr", 2),
                       ("Team introduction and first-week plan", "manager", 3), ("30-day check-in with HR", "hr", 30)]
EMPLOYEE_CHANGE_FIELDS = ("title", "department_id", "manager_id", "location", "employment_type")


class HRService(Service):
    module = "hr"

    def __init__(self, core: Any) -> None:
        super().__init__(core)
        core.approvals.register("leave", self._leave_decided)
        core.approvals.register("salary_change", self._salary_decided)
        core.approvals.register("employee_change", self._employee_change_decided)

    # ------------------------------------------------------------------ scopes
    def _records_scope(self, p: Principal, alias: str = "e") -> tuple[str, list[Any]]:
        """Whose HR records (leave, attendance, onboarding) ``p`` may read: everyone, the team, or only own."""
        if p.can("hr.records.read") or p.can("automation.hr"):
            return "1 = 1", []
        clauses, params = [f"{alias}.id = ?"], [p.employee_id or ""]
        if p.can("hr.team.read") and p.department_id:
            clauses.append(f"{alias}.department_id = ?")
            params.append(p.department_id)
        return "(" + " OR ".join(clauses) + ")", params

    def scope_label(self, p: Principal) -> str:
        if p.can("hr.records.read"):
            return "all employees"
        if p.can("hr.team.read") and p.department:
            return f"the {p.department} department"
        return "your own records"

    def can_see_records(self, p: Principal, employee: dict[str, Any]) -> bool:
        if p.can("hr.records.read") or employee["id"] == p.employee_id:
            return True
        return p.can("hr.team.read") and bool(p.department_id) and employee["department_id"] == p.department_id

    # ------------------------------------------------------------------ directory
    def list_employees(self, p: Principal, *, q: str | None = None, department_id: str | None = None,
                       status: str | None = "active", location: str | None = None, manager_id: str | None = None,
                       hired_from: str | None = None, hired_to: str | None = None, sort: str | None = None,
                       order: str | None = None, page: int = 1, page_size: int = 50) -> dict[str, Any]:
        """The employee directory. Everyone may read it; it never contains salary or personal data."""
        self.require(p, "directory.read", action="hr.directory.read", what="see the employee directory")
        where = ["e.company_id = ?"]
        params: list[Any] = [p.company_id]
        if status and status != "all":
            where.append("e.status = ?")
            params.append(status)
        for column, value in (("department_id", department_id), ("location", location),
                              ("manager_id", manager_id)):
            if value:
                where.append(f"e.{column} = ?")
                params.append(value)
        if hired_from:
            where.append("e.hire_date >= ?")
            params.append(hired_from)
        if hired_to:
            where.append("e.hire_date <= ?")
            params.append(hired_to)
        if q:
            where.append("(e.name LIKE ? ESCAPE '\\' OR e.title LIKE ? ESCAPE '\\' OR e.email LIKE ? ESCAPE '\\' "
                         "OR d.name LIKE ? ESCAPE '\\')")
            params.extend([like(q)] * 4)
        result = self.page(
            f"SELECT {DIRECTORY}",
            "FROM employees e LEFT JOIN departments d ON d.id = e.department_id "
            "LEFT JOIN employees m ON m.id = e.manager_id WHERE " + " AND ".join(where), params, sort=sort,
            order=order, page=page, page_size=page_size, default_sort="name", default_order="asc",
            sortable={"name": "e.last_name", "title": "e.title", "department": "d.name", "hire_date": "e.hire_date",
                      "location": "e.location", "number": "e.number"})
        for row in result["items"]:
            row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        return result

    def _employee_row(self, company_id: str, employee_id: str) -> dict[str, Any]:
        row = self.db.one(
            "SELECT e.*, d.name AS department, m.name AS manager FROM employees e "
            "LEFT JOIN departments d ON d.id = e.department_id LEFT JOIN employees m ON m.id = e.manager_id "
            "WHERE e.company_id = ? AND (e.id = ? OR e.number = ? OR lower(e.email) = lower(?))",
            (company_id, employee_id, employee_id, employee_id))
        if row is None:
            raise NotFound("Employee")
        return row

    def get_employee(self, p: Principal, employee_id: str) -> dict[str, Any]:
        """A profile filtered to what ``p`` may see. ``restricted`` lists the field groups that were withheld."""
        self.require(p, "directory.read", action="hr.employee.read", what="see employee profiles")
        row = self._employee_row(p.company_id, employee_id)
        own = row["id"] == p.employee_id
        profile = {k: row[k] for k in ("id", "number", "name", "first_name", "last_name", "email", "title",
                                       "department_id", "department", "manager_id", "manager", "location",
                                       "employment_type", "status", "hire_date", "termination_date", "source")}
        profile["direct_reports"] = self.db.all(
            "SELECT id, name, title FROM employees WHERE company_id = ? AND manager_id = ? AND status = 'active' "
            "ORDER BY name", (p.company_id, row["id"]))
        restricted: list[str] = []
        accessed: list[str] = []
        if own or p.can("hr.salary.read"):
            profile["salary"] = row["salary"]
            accessed.append("salary")
        else:
            restricted.append("salary")
        if own or p.can("hr.personal.read"):
            profile["personal"] = {k: row[k] for k in ("birth_date", "phone", "address", "national_id",
                                                       "emergency_contact")}
            accessed.append("personal data")
        else:
            restricted.append("personal")
        if self.can_see_records(p, row):
            profile["leave_balance"] = self._balance(p.company_id, row["id"])
            profile["upcoming_leave"] = self.db.all(
                "SELECT id, number, leave_type, start_date, end_date, days, status FROM leave_requests "
                "WHERE company_id = ? AND employee_id = ? AND end_date >= ? AND status IN ('pending', 'approved') "
                "ORDER BY start_date", (p.company_id, row["id"], self.today().isoformat()))
        else:
            restricted.append("hr_record")
        profile["restricted"] = restricted
        if accessed and not own:
            self.audit(p, "hr.employee.read_sensitive", record_type="employee", record_id=row["id"],
                       record_label=row["name"], data_accessed={"fields": accessed})
        return profile

    def find_employees(self, company_id: str, name: str, limit: int = 5) -> list[dict[str, Any]]:
        """Directory lookup by (partial, accent-insensitive) name. Directory data only."""
        wanted = fold(name).strip()
        if not wanted:
            return []
        rows = self.db.all("SELECT id, name, title, department_id, status FROM employees WHERE company_id = ? "
                           "ORDER BY status = 'active' DESC, name", (company_id,))
        exact = [r for r in rows if fold(r["name"]) == wanted]
        if exact:
            return exact[:limit]
        parts = wanted.split()
        return [r for r in rows if all(part in fold(r["name"]) for part in parts)][:limit]

    def org_structure(self, p: Principal) -> dict[str, Any]:
        """Departments with heads and headcount, and the reporting tree."""
        self.require(p, "directory.read", action="hr.directory.read", what="see the organisation")
        people = self.db.all(
            "SELECT e.id, e.name, e.title, e.department_id, d.name AS department, e.manager_id, e.location "
            "FROM employees e LEFT JOIN departments d ON d.id = e.department_id WHERE e.company_id = ? "
            "AND e.status = 'active' ORDER BY e.last_name", (p.company_id,))
        ids = {person["id"] for person in people}
        children: dict[str | None, list[dict[str, Any]]] = {}
        for person in people:
            parent = person["manager_id"] if person["manager_id"] in ids else None
            children.setdefault(parent, []).append(person)

        def node(person: dict[str, Any]) -> dict[str, Any]:
            reports = [node(child) for child in children.get(person["id"], [])]
            return {**person, "reports": reports, "report_count": len(reports)}

        departments = self.db.all(
            "SELECT d.id, d.name, d.code, d.head_employee_id, h.name AS head, h.title AS head_title, "
            "(SELECT COUNT(*) FROM employees x WHERE x.department_id = d.id AND x.status = 'active') AS headcount "
            "FROM departments d LEFT JOIN employees h ON h.id = d.head_employee_id WHERE d.company_id = ? "
            "ORDER BY d.name", (p.company_id,))
        return {"departments": departments, "tree": [node(person) for person in children.get(None, [])],
                "headcount": len(people)}

    def headcount(self, p: Principal) -> dict[str, Any]:
        """Active employees by department and location, and joiners/leavers per quarter (non-sensitive)."""
        self.require(p, "directory.read", action="hr.headcount.read", what="see headcount")
        today = self.today()
        by_department = self.db.all(
            "SELECT d.id AS department_id, d.name AS department, COUNT(e.id) AS headcount FROM departments d "
            "LEFT JOIN employees e ON e.department_id = d.id AND e.status = 'active' WHERE d.company_id = ? "
            "GROUP BY d.id, d.name ORDER BY headcount DESC", (p.company_id,))
        by_location = self.db.all(
            "SELECT COALESCE(location, 'Unknown') AS location, COUNT(*) AS headcount FROM employees "
            "WHERE company_id = ? AND status = 'active' GROUP BY location ORDER BY headcount DESC", (p.company_id,))
        quarters = []
        for back in range(5, -1, -1):
            year, q = shift_quarter(today.year, quarter_of(today), -back)
            start, end = quarter_start(year, q), min(quarter_end(year, q), today)
            joined = int(self.db.scalar("SELECT COUNT(*) FROM employees WHERE company_id = ? AND hire_date "
                                        "BETWEEN ? AND ?", (p.company_id, start.isoformat(), end.isoformat()), 0))
            left = int(self.db.scalar("SELECT COUNT(*) FROM employees WHERE company_id = ? AND termination_date "
                                      "BETWEEN ? AND ?", (p.company_id, start.isoformat(), end.isoformat()), 0))
            quarters.append({"label": f"Q{q} {year}", "year": year, "quarter": q, "joined": joined, "left": left,
                             "headcount": self.headcount_on(p.company_id, end), "to_date": end == today
                             and end != quarter_end(year, q)})
        return {"total": self.headcount_on(p.company_id, today), "by_department": by_department,
                "by_location": by_location, "quarters": quarters}

    def headcount_on(self, company_id: str, day: date) -> int:
        return int(self.db.scalar(
            "SELECT COUNT(*) FROM employees WHERE company_id = ? AND hire_date <= ? "
            "AND (termination_date IS NULL OR termination_date > ?)", (company_id, day.isoformat(), day.isoformat()),
            0))

    def joiners(self, p: Principal, period: str | None = None) -> dict[str, Any]:
        """Employees who joined in a period (directory data)."""
        window = self.period(period)
        result = self.list_employees(p, status="all", hired_from=window.start.isoformat(),
                                     hired_to=window.end.isoformat(), sort="hire_date", order="asc", page_size=500)
        by_department: dict[str, int] = {}
        for row in result["items"]:
            by_department[row["department"] or "Unassigned"] = by_department.get(row["department"] or "Unassigned",
                                                                                 0) + 1
        previous = int(self.db.scalar(
            "SELECT COUNT(*) FROM employees WHERE company_id = ? AND hire_date BETWEEN ? AND ?",
            (p.company_id, window.prev_start.isoformat(), window.prev_end.isoformat()), 0))
        return {"period": window.as_dict(), "count": result["total"], "previous_count": previous,
                "items": result["items"],
                "by_department": [{"department": k, "count": v} for k, v in sorted(by_department.items(),
                                                                                   key=lambda kv: -kv[1])]}

    def create_employee(self, p: Principal, data: dict[str, Any], *, source: str | None = None) -> dict[str, Any]:
        """Add an employee record (a hire). Emits ``employee.hired`` so onboarding workflows can start."""
        self.require(p, "hr.manage", action="hr.employee.create", what="add employees")
        name = str(data.get("name") or f"{data.get('first_name', '')} {data.get('last_name', '')}").strip()
        if len(name) < 3 or " " not in name:
            raise Invalid("Give the employee's first and last name.")
        first, _, last = name.partition(" ")
        email = str(data.get("email") or "").strip().lower()
        if "@" not in email:
            raise Invalid("A valid email address is required.")
        if self.db.scalar("SELECT 1 FROM employees WHERE company_id = ? AND lower(email) = ?",
                          (p.company_id, email)):
            raise Conflict(f"An employee with the email {email} already exists.")
        department_id = data.get("department_id")
        if not department_id and data.get("department"):
            department_id = self.db.scalar("SELECT id FROM departments WHERE company_id = ? AND lower(name) = "
                                           "lower(?)", (p.company_id, str(data["department"])))
        if not department_id or not self.department_name(department_id):
            raise Invalid("Unknown department.")
        hire = parse_date(data.get("hire_date")) or self.today()
        salary = r2(data.get("salary"))
        if salary < 0:
            raise Invalid("Salary cannot be negative.")
        eid = new_id("emp")
        now = self.now()
        with self.db.transaction():
            count = int(self.db.scalar("SELECT COUNT(*) FROM employees WHERE company_id = ?", (p.company_id,), 0))
            self.db.insert("employees", {
                "id": eid, "company_id": p.company_id, "number": f"E-{count + 1:04d}", "first_name": first,
                "last_name": last, "name": name, "email": email, "title": str(data.get("title") or "Employee"),
                "department_id": department_id, "manager_id": data.get("manager_id"),
                "location": data.get("location"), "employment_type": data.get("employment_type") or "full_time",
                "status": "active", "hire_date": hire.isoformat(), "salary": salary,
                "source": self.source_of(p, source), "created_at": now, "updated_at": now})
            self.db.execute("INSERT OR IGNORE INTO leave_balances (company_id, employee_id, year, entitled, "
                            "carried_over) VALUES (?, ?, ?, 26, 0)", (p.company_id, eid, self.today().year))
            self.audit(p, "hr.employee.create", record_type="employee", record_id=eid, record_label=name,
                       detail=f"Hired as {data.get('title') or 'Employee'} from {fmt_date(hire)}.")
            self.emit(p, "employee.hired", {"employee_id": eid, "name": name, "department_id": department_id,
                                            "hire_date": hire.isoformat(), "source": self.source_of(p, source)})
        return self.get_employee(p, eid)

    # ------------------------------------------------------------------ changes that need approval
    def propose_salary_change(self, p: Principal, employee_id: str, new_salary: float,
                              reason: str | None = None) -> dict[str, Any]:
        """Propose a salary change. High risk: applied only after the approval chain approves it."""
        self.require(p, "hr.manage", action="hr.salary.change", what="change salaries")
        employee = self._employee_row(p.company_id, employee_id)
        value = r2(new_salary)
        if value <= 0:
            raise Invalid("The new salary must be greater than zero.")
        if abs(value - employee["salary"]) < 0.005:
            raise Conflict(f"{employee['name']} already has this salary.")
        with self.db.transaction():
            request = self.core.approvals.submit(
                p, request_type="salary_change", subject_type="employee", subject_id=employee["id"],
                title=f"Salary change for {employee['name']}", amount=value,
                department_id=employee["department_id"],
                payload={"employee_id": employee["id"], "new_salary": value, "reason": reason})
        return outcome("submitted_for_approval",
                       f"The salary change for {employee['name']} was submitted for approval: "
                       f"{waiting_text(request)}. The salary is unchanged until it is approved.", "employee",
                       self.get_employee(p, employee["id"]), request)

    def _salary_decided(self, request: dict[str, Any], result: str, p: Principal) -> None:
        if result != "approved":
            return
        payload = request.get("payload") or {}
        self.db.update("employees", payload["employee_id"], {"salary": r2(payload["new_salary"]),
                                                             "updated_at": self.now()})
        self.audit(p, "hr.salary.apply", record_type="employee", record_id=payload["employee_id"],
                   record_label=request["title"], approval_status="approved",
                   detail=f"Salary changed after approval {request['number']}.")

    def propose_employee_change(self, p: Principal, employee_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Propose a change to title, department, manager, location or employment type (applied after approval)."""
        self.require(p, "hr.manage", action="hr.employee.change", what="change employee records")
        employee = self._employee_row(p.company_id, employee_id)
        clean = {k: v for k, v in changes.items() if k in EMPLOYEE_CHANGE_FIELDS and v is not None
                 and v != employee.get(k)}
        if not clean:
            raise Invalid(f"Nothing to change. Changeable fields: {', '.join(EMPLOYEE_CHANGE_FIELDS)}.")
        if "department_id" in clean and not self.department_name(clean["department_id"]):
            raise Invalid("Unknown department.")
        if "manager_id" in clean:
            if clean["manager_id"] == employee["id"]:
                raise Invalid("An employee cannot be their own manager.")
            self._employee_row(p.company_id, clean["manager_id"])
        summary = ", ".join(f"{k.replace('_id', '').replace('_', ' ')}" for k in clean)
        with self.db.transaction():
            request = self.core.approvals.submit(
                p, request_type="employee_change", subject_type="employee", subject_id=employee["id"],
                title=f"Change {summary} of {employee['name']}", amount=None,
                department_id=employee["department_id"],
                payload={"employee_id": employee["id"], "changes": clean})
        return outcome("submitted_for_approval",
                       f"The change to {employee['name']}'s record ({summary}) was submitted for approval: "
                       f"{waiting_text(request)}. The record is unchanged until it is approved.", "employee",
                       self.get_employee(p, employee["id"]), request)

    def _employee_change_decided(self, request: dict[str, Any], result: str, p: Principal) -> None:
        if result != "approved":
            return
        payload = request.get("payload") or {}
        changes = {k: v for k, v in (payload.get("changes") or {}).items() if k in EMPLOYEE_CHANGE_FIELDS}
        changes["updated_at"] = self.now()
        self.db.update("employees", payload["employee_id"], changes)
        self.audit(p, "hr.employee.apply_change", record_type="employee", record_id=payload["employee_id"],
                   record_label=request["title"], approval_status="approved",
                   detail=f"Record changed after approval {request['number']}.")

    # ------------------------------------------------------------------ leave
    def _balance(self, company_id: str, employee_id: str, year: int | None = None) -> dict[str, Any]:
        year = year or self.today().year
        row = self.db.one("SELECT entitled, carried_over FROM leave_balances WHERE company_id = ? "
                          "AND employee_id = ? AND year = ?", (company_id, employee_id, year))
        entitled, carried = (row["entitled"], row["carried_over"]) if row else (26.0, 0.0)
        used = pending = 0.0
        for leave in self.db.all(
                "SELECT status, days FROM leave_requests WHERE company_id = ? AND employee_id = ? "
                "AND leave_type = 'annual' AND status IN ('approved', 'pending') AND substr(start_date, 1, 4) = ?",
                (company_id, employee_id, str(year))):
            if leave["status"] == "approved":
                used += leave["days"]
            else:
                pending += leave["days"]
        return {"year": year, "entitled": entitled, "carried_over": carried, "used": used, "pending": pending,
                "remaining": entitled + carried - used - pending}

    def leave_balance(self, p: Principal, employee_id: str | None = None) -> dict[str, Any]:
        employee = self._employee_row(p.company_id, employee_id or p.employee_id or "")
        if not self.can_see_records(p, employee):
            raise self.deny(p, "hr.records.read", "You can only see your own leave balance.",
                            action="hr.leave.balance", record_type="employee", record_id=employee["id"])
        return {"employee_id": employee["id"], "employee": employee["name"],
                **self._balance(p.company_id, employee["id"])}

    def list_leave(self, p: Principal, *, status: str | None = None, employee_id: str | None = None,
                   department_id: str | None = None, leave_type: str | None = None, mine: bool = False,
                   on_date: str | None = None, date_from: str | None = None, date_to: str | None = None,
                   sort: str | None = None, order: str | None = None, page: int = 1,
                   page_size: int = 50) -> dict[str, Any]:
        """Leave requests ``p`` may see: everyone's (HR), the own department's (managers) or only own."""
        self.require(p, "hr.self", "hr.records.read", action="hr.leave.read", what="see leave requests")
        scope, params = self._records_scope(p)
        where = [f"l.company_id = ? AND {scope}"]
        params = [p.company_id, *params]
        if mine:
            employee_id = p.employee_id or ""
        if status:
            if status not in LEAVE_STATUSES:
                raise Invalid(f"status must be one of: {', '.join(LEAVE_STATUSES)}.")
            where.append("l.status = ?")
            params.append(status)
        for clause, value in (("l.employee_id = ?", employee_id), ("e.department_id = ?", department_id),
                              ("l.leave_type = ?", leave_type), ("l.end_date >= ?", date_from),
                              ("l.start_date <= ?", date_to)):
            if value is not None and value != "":
                where.append(clause)
                params.append(value)
        if on_date:
            where.append("l.start_date <= ? AND l.end_date >= ?")
            params.extend([on_date, on_date])
        result = self.page(
            "SELECT l.*, e.name AS employee, e.title AS employee_title, e.department_id, d.name AS department",
            "FROM leave_requests l JOIN employees e ON e.id = l.employee_id "
            "LEFT JOIN departments d ON d.id = e.department_id WHERE " + " AND ".join(where), params, sort=sort,
            order=order, page=page, page_size=page_size, default_sort="start_date",
            sortable={"start_date": "l.start_date", "end_date": "l.end_date", "employee": "e.name",
                      "status": "l.status", "days": "l.days", "department": "d.name", "created_at": "l.created_at"})
        for row in result["items"]:
            row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        result["scope"] = self.scope_label(p)
        return result

    def on_leave(self, p: Principal, on_date: str | None = None) -> dict[str, Any]:
        """People whose approved leave covers a day (today by default), within what ``p`` may see."""
        day = (parse_date(on_date) or self.today()).isoformat()
        result = self.list_leave(p, status="approved", on_date=day, sort="employee", order="asc", page_size=500)
        return {"date": day, "count": result["total"], "items": result["items"], "scope": result["scope"]}

    def request_leave(self, p: Principal, data: dict[str, Any], *, source: str | None = None) -> dict[str, Any]:
        """Request leave for oneself (HR may enter it for someone else). Goes to the approval chain."""
        self.require(p, "hr.self", "hr.manage", action="hr.leave.request", what="request leave")
        employee = self._employee_row(p.company_id, data.get("employee_id") or p.employee_id or "")
        if employee["id"] != p.employee_id and not p.can("hr.manage"):
            raise self.deny(p, "hr.manage", "You can only request leave for yourself.", action="hr.leave.request")
        start, end = parse_date(data.get("start_date")), parse_date(data.get("end_date"))
        if start is None:
            raise Invalid("A start date is required.")
        end = end or start
        if end < start:
            raise Invalid("The end date cannot be before the start date.")
        kind = str(data.get("leave_type") or "annual")
        if kind not in LEAVE_TYPES:
            raise Invalid(f"leave_type must be one of: {', '.join(LEAVE_TYPES)}.")
        days = float(working_days(start, end))
        if days <= 0:
            raise Invalid("The requested period contains no working days.")
        if self.db.scalar("SELECT 1 FROM leave_requests WHERE company_id = ? AND employee_id = ? AND status IN "
                          "('pending', 'approved') AND start_date <= ? AND end_date >= ?",
                          (p.company_id, employee["id"], end.isoformat(), start.isoformat())):
            raise Conflict("This period overlaps another leave request that is pending or approved.")
        if kind == "annual":
            balance = self._balance(p.company_id, employee["id"], start.year)
            if days > balance["remaining"]:
                raise Conflict(f"Not enough annual leave: {days:g} days requested, {balance['remaining']:g} "
                               "remaining.")
        lid = new_id("lv")
        with self.db.transaction():
            number = self.next_number(p.company_id, "LV")
            self.db.insert("leave_requests", {
                "id": lid, "company_id": p.company_id, "number": number, "employee_id": employee["id"],
                "leave_type": kind, "start_date": start.isoformat(), "end_date": end.isoformat(), "days": days,
                "reason": (data.get("reason") or None), "status": "pending", "source": self.source_of(p, source),
                "created_at": self.now()})
            self.audit(p, "hr.leave.request", record_type="leave_request", record_id=lid,
                       record_label=f"{number} {employee['name']}",
                       detail=f"{days:g} days {kind} leave, {fmt_date(start)} to {fmt_date(end)}")
            request = self.core.approvals.submit(
                p, request_type="leave", subject_type="leave_request", subject_id=lid,
                title=f"{number} {employee['name']}: {days:g} days {kind} leave", amount=None,
                department_id=employee["department_id"], requester_id=employee["id"])
            self.db.update("leave_requests", lid, {"approval_request_id": request["id"]})
            self.emit(p, "leave.requested", {"leave_request_id": lid, "number": number,
                                             "employee_id": employee["id"], "days": days})
        leave = self.get_leave(p, lid)
        if request["status"] == "approved":
            return outcome("auto_approved", f"{number} was approved automatically.", "leave_request", leave, request)
        return outcome("submitted_for_approval",
                       f"{number} ({days:g} days from {fmt_date(start)}) was submitted for approval: "
                       f"{waiting_text(request)}.", "leave_request", leave, request)

    def get_leave(self, p: Principal, leave_id: str) -> dict[str, Any]:
        scope, params = self._records_scope(p)
        row = self.db.one(
            "SELECT l.*, e.name AS employee, e.title AS employee_title, e.department_id, d.name AS department "
            "FROM leave_requests l JOIN employees e ON e.id = l.employee_id LEFT JOIN departments d "
            f"ON d.id = e.department_id WHERE (l.id = ? OR l.number = ?) AND l.company_id = ? AND {scope}",
            [leave_id, leave_id, p.company_id, *params])
        if row is None:
            if self.db.scalar("SELECT 1 FROM leave_requests WHERE (id = ? OR number = ?) AND company_id = ?",
                              (leave_id, leave_id, p.company_id)):
                raise self.deny(p, "hr.records.read", "You are not allowed to see this leave request.",
                                action="hr.leave.read", record_type="leave_request", record_id=leave_id)
            raise NotFound("Leave request")
        row["approval"] = self.core.approvals.for_subject(p.company_id, "leave_request", row["id"])
        return row

    def _leave_decided(self, request: dict[str, Any], result: str, p: Principal) -> None:
        status = {"approved": "approved", "rejected": "rejected"}.get(result, "cancelled")
        self.db.update("leave_requests", request["subject_id"], {"status": status, "decided_at": self.now()})

    # ------------------------------------------------------------------ attendance
    def attendance(self, p: Principal, *, employee_id: str | None = None, department_id: str | None = None,
                   period: str | None = None, date_from: str | None = None, date_to: str | None = None,
                   status: str | None = None, sort: str | None = None, order: str | None = None, page: int = 1,
                   page_size: int = 100) -> dict[str, Any]:
        self.require(p, "hr.self", "hr.records.read", action="hr.attendance.read", what="see attendance")
        scope, params = self._records_scope(p)
        where = [f"a.company_id = ? AND {scope}"]
        params = [p.company_id, *params]
        if period:
            window = self.period(period)
            date_from, date_to = window.start.isoformat(), window.end.isoformat()
        for clause, value in (("a.employee_id = ?", employee_id), ("e.department_id = ?", department_id),
                              ("a.date >= ?", date_from), ("a.date <= ?", date_to), ("a.status = ?", status)):
            if value:
                where.append(clause)
                params.append(value)
        result = self.page(
            "SELECT a.id, a.employee_id, e.name AS employee, d.name AS department, a.date, a.status, a.check_in, "
            "a.check_out, a.hours",
            "FROM attendance a JOIN employees e ON e.id = a.employee_id LEFT JOIN departments d "
            "ON d.id = e.department_id WHERE " + " AND ".join(where), params, sort=sort, order=order, page=page,
            page_size=page_size, default_sort="date",
            sortable={"date": "a.date", "employee": "e.name", "status": "a.status", "hours": "a.hours"})
        result["scope"] = self.scope_label(p)
        return result

    def attendance_report(self, p: Principal, period: str | None = None,
                          department_id: str | None = None) -> dict[str, Any]:
        """Attendance summary per employee and per department for a period (default: this month)."""
        self.require(p, "hr.self", "hr.records.read", action="hr.attendance.report", what="see attendance")
        window = self.period(period, "this_month")
        scope, params = self._records_scope(p)
        where = f"a.company_id = ? AND {scope} AND a.date BETWEEN ? AND ?"
        args: list[Any] = [p.company_id, *params, window.start.isoformat(), window.end.isoformat()]
        if department_id:
            where += " AND e.department_id = ?"
            args.append(department_id)
        rows = self.db.all(
            "SELECT e.id AS employee_id, e.name AS employee, d.name AS department, "
            "SUM(a.status = 'present') AS present, SUM(a.status = 'remote') AS remote, "
            "SUM(a.status = 'leave') AS on_leave, SUM(a.status = 'sick') AS sick, SUM(a.status = 'absent') AS absent, "
            "COUNT(*) AS days, COALESCE(SUM(a.hours), 0) AS hours FROM attendance a JOIN employees e "
            f"ON e.id = a.employee_id LEFT JOIN departments d ON d.id = e.department_id WHERE {where} "
            "GROUP BY e.id, e.name, d.name ORDER BY d.name, e.name", args)
        departments: dict[str, dict[str, Any]] = {}
        for row in rows:
            worked = row["present"] + row["remote"]
            expected = row["days"] - row["on_leave"]
            row["hours"] = round(row["hours"], 2)
            row["attendance_rate"] = round(worked / expected * 100, 1) if expected else None
            dept = departments.setdefault(row["department"] or "Unassigned", {
                "department": row["department"] or "Unassigned", "employees": 0, "present": 0, "remote": 0,
                "on_leave": 0, "sick": 0, "absent": 0, "days": 0, "hours": 0.0})
            dept["employees"] += 1
            for key in ("present", "remote", "on_leave", "sick", "absent", "days"):
                dept[key] += row[key]
            dept["hours"] = round(dept["hours"] + row["hours"], 2)
        for dept in departments.values():
            expected = dept["days"] - dept["on_leave"]
            dept["attendance_rate"] = round((dept["present"] + dept["remote"]) / expected * 100, 1) \
                if expected else None
        totals = {key: sum(d[key] for d in departments.values())
                  for key in ("employees", "present", "remote", "on_leave", "sick", "absent", "days")}
        totals["hours"] = round(sum(d["hours"] for d in departments.values()), 2)
        expected = totals["days"] - totals["on_leave"]
        totals["attendance_rate"] = round((totals["present"] + totals["remote"]) / expected * 100, 1) \
            if expected else None
        return {"period": window.as_dict(), "scope": self.scope_label(p), "employees": rows,
                "departments": sorted(departments.values(), key=lambda d: d["department"]), "totals": totals}

    # ------------------------------------------------------------------ recruitment
    def _recruitment_scope(self, p: Principal) -> tuple[str, list[Any]]:
        if p.can("hr.records.read"):
            return "1 = 1", []
        if p.can("hr.team.read") and p.department_id:
            return "o.department_id = ?", [p.department_id]
        raise self.deny(p, "hr.records.read", "You are not allowed to see recruitment.",
                        action="hr.recruitment.read")

    def list_openings(self, p: Principal, status: str | None = None) -> list[dict[str, Any]]:
        scope, params = self._recruitment_scope(p)
        where = f"o.company_id = ? AND {scope}" + (" AND o.status = ?" if status else "")
        rows = self.db.all(
            "SELECT o.*, d.name AS department, m.name AS hiring_manager FROM job_openings o "
            "LEFT JOIN departments d ON d.id = o.department_id LEFT JOIN employees m ON m.id = o.hiring_manager_id "
            f"WHERE {where} ORDER BY o.opened_date DESC", [p.company_id, *params, *([status] if status else [])])
        counts: dict[str, dict[str, int]] = {}
        for row in self.db.all("SELECT opening_id, stage, COUNT(*) AS n FROM candidates WHERE company_id = ? "
                               "GROUP BY opening_id, stage", (p.company_id,)):
            counts.setdefault(row["opening_id"], {})[row["stage"]] = row["n"]
        today = self.today()
        for row in rows:
            stages = counts.get(row["id"], {})
            row["candidates"] = {stage: stages.get(stage, 0) for stage in CANDIDATE_STAGES}
            row["candidate_count"] = sum(stages.values())
            row["days_open"] = (today - date.fromisoformat(row["opened_date"])).days
        return rows

    def list_candidates(self, p: Principal, *, opening_id: str | None = None, stage: str | None = None,
                        q: str | None = None, page: int = 1, page_size: int = 100) -> dict[str, Any]:
        self.require(p, "hr.records.read", action="hr.candidates.read", what="see candidates")
        where = ["c.company_id = ?"]
        params: list[Any] = [p.company_id]
        for clause, value in (("c.opening_id = ?", opening_id), ("c.stage = ?", stage)):
            if value:
                where.append(clause)
                params.append(value)
        if q:
            where.append("c.name LIKE ? ESCAPE '\\'")
            params.append(like(q))
        result = self.page(
            "SELECT c.*, o.title AS opening, s.name AS agency",
            "FROM candidates c JOIN job_openings o ON o.id = c.opening_id LEFT JOIN suppliers s "
            "ON s.id = c.agency_supplier_id WHERE " + " AND ".join(where), params, sort=None, order=None, page=page,
            page_size=page_size, default_sort="applied_date", sortable={"applied_date": "c.applied_date"})
        for row in result["items"]:
            row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        return result

    def recruitment_pipeline(self, p: Principal) -> dict[str, Any]:
        openings = self.list_openings(p)
        stages = {stage: sum(o["candidates"][stage] for o in openings) for stage in CANDIDATE_STAGES}
        return {"openings": openings, "open_positions": sum(o["openings"] for o in openings if o["status"] == "open"),
                "stages": [{"stage": stage, "count": count} for stage, count in stages.items()],
                "candidates": sum(stages.values())}

    def move_candidate(self, p: Principal, candidate_id: str, stage: str) -> dict[str, Any]:
        self.require(p, "hr.manage", action="hr.candidate.move", what="manage candidates")
        if stage not in CANDIDATE_STAGES:
            raise Invalid(f"stage must be one of: {', '.join(CANDIDATE_STAGES)}.")
        with self.db.transaction():
            row = self.db.one("SELECT * FROM candidates WHERE id = ? AND company_id = ?",
                              (candidate_id, p.company_id))
            if row is None:
                raise NotFound("Candidate")
            self.db.update("candidates", candidate_id, {"stage": stage, "updated_at": self.now()})
            self.audit(p, "hr.candidate.move", record_type="candidate", record_id=candidate_id,
                       record_label=row["name"], detail=f"{row['stage']} -> {stage}")
        return self.db.one(
            "SELECT c.*, o.title AS opening, s.name AS agency FROM candidates c JOIN job_openings o "
            "ON o.id = c.opening_id LEFT JOIN suppliers s ON s.id = c.agency_supplier_id WHERE c.id = ?",
            (candidate_id,)) or {}

    # ------------------------------------------------------------------ onboarding
    def onboarding(self, p: Principal, employee_id: str | None = None) -> dict[str, Any]:
        """Onboarding checklists of recent joiners, within what ``p`` may see."""
        self.require(p, "hr.self", "hr.records.read", action="hr.onboarding.read", what="see onboarding")
        scope, params = self._records_scope(p)
        where = f"t.company_id = ? AND {scope}" + (" AND t.employee_id = ?" if employee_id else "")
        rows = self.db.all(
            "SELECT t.*, e.name AS employee, e.title AS employee_title, e.hire_date, d.name AS department "
            "FROM onboarding_tasks t JOIN employees e ON e.id = t.employee_id LEFT JOIN departments d "
            f"ON d.id = e.department_id WHERE {where} ORDER BY e.hire_date DESC, e.name, t.due_date",
            [p.company_id, *params, *([employee_id] if employee_id else [])])
        today = self.today().isoformat()
        people: dict[str, dict[str, Any]] = {}
        for row in rows:
            person = people.setdefault(row["employee_id"], {
                "employee_id": row["employee_id"], "employee": row["employee"], "title": row["employee_title"],
                "department": row["department"], "hire_date": row["hire_date"], "tasks": [], "done": 0, "total": 0,
                "overdue": 0})
            row["overdue"] = row["status"] != "done" and bool(row["due_date"]) and row["due_date"] < today
            person["tasks"].append({k: row[k] for k in ("id", "title", "category", "owner_department", "due_date",
                                                        "status", "completed_at", "overdue", "source")})
            person["total"] += 1
            person["done"] += row["status"] == "done"
            person["overdue"] += row["overdue"]
        items = list(people.values())
        for person in items:
            person["progress_pct"] = round(person["done"] / person["total"] * 100) if person["total"] else 0
        return {"items": items, "scope": self.scope_label(p)}

    def create_onboarding_tasks(self, p: Principal, employee_id: str, *, source: str | None = None) -> dict[str, Any]:
        """Create the standard onboarding checklist for an employee (idempotent)."""
        self.require(p, "hr.manage", "automation.hr", action="hr.onboarding.create",
                     what="create onboarding checklists")
        employee = self._employee_row(p.company_id, employee_id)
        with self.db.transaction():
            if self.db.scalar("SELECT 1 FROM onboarding_tasks WHERE company_id = ? AND employee_id = ?",
                              (p.company_id, employee["id"])):
                return {"created": 0, "employee_id": employee["id"], "employee": employee["name"],
                        "message": f"{employee['name']} already has an onboarding checklist."}
            hired = date.fromisoformat(employee["hire_date"])
            now = self.now()
            self.db.insert_many("onboarding_tasks", [
                {"id": new_id("onb"), "company_id": p.company_id, "employee_id": employee["id"], "title": title,
                 "category": "onboarding", "owner_department": owner,
                 "due_date": (hired + timedelta(days=offset)).isoformat(), "status": "pending",
                 "source": self.source_of(p, source), "created_at": now}
                for title, owner, offset in ONBOARDING_TEMPLATE])
            self.audit(p, "hr.onboarding.create", record_type="employee", record_id=employee["id"],
                       record_label=employee["name"], detail=f"{len(ONBOARDING_TEMPLATE)} onboarding tasks created.")
        return {"created": len(ONBOARDING_TEMPLATE), "employee_id": employee["id"], "employee": employee["name"],
                "message": f"Created {len(ONBOARDING_TEMPLATE)} onboarding tasks for {employee['name']}."}

    def complete_onboarding_task(self, p: Principal, task_id: str, done: bool = True) -> dict[str, Any]:
        with self.db.transaction():
            row = self.db.one("SELECT t.*, e.department_id, e.name AS employee FROM onboarding_tasks t "
                              "JOIN employees e ON e.id = t.employee_id WHERE t.id = ? AND t.company_id = ?",
                              (task_id, p.company_id))
            if row is None:
                raise NotFound("Onboarding task")
            team = p.can("hr.team.read") and row["department_id"] == p.department_id
            if not (p.can("hr.manage") or team or row["employee_id"] == p.employee_id):
                raise self.deny(p, "hr.manage", "You are not allowed to update this onboarding task.",
                                action="hr.onboarding.update", record_type="onboarding_task", record_id=task_id)
            self.db.update("onboarding_tasks", task_id, {"status": "done" if done else "pending",
                                                         "completed_at": self.now() if done else None})
            self.audit(p, "hr.onboarding.update", record_type="onboarding_task", record_id=task_id,
                       record_label=f"{row['employee']}: {row['title']}", detail="done" if done else "reopened")
        return self.db.one("SELECT * FROM onboarding_tasks WHERE id = ?", (task_id,)) or {}

    # ------------------------------------------------------------------ payroll (simulated administrative module)
    def payroll_runs(self, p: Principal) -> dict[str, Any]:
        self.require(p, "payroll.read", action="payroll.read", what="see payroll runs")
        rows = self.db.all("SELECT * FROM payroll_runs WHERE company_id = ? ORDER BY pay_date DESC", (p.company_id,))
        for row in rows:
            row["simulated"] = True
        self.audit(p, "payroll.read", module="payroll", record_type="payroll_run",
                   data_accessed={"payroll_runs": len(rows)})
        return {"items": rows, "note": PAYROLL_NOTE}

    def payroll_run(self, p: Principal, run_id: str) -> dict[str, Any]:
        """One run with totals by department; individual payslips only for the payroll manager."""
        self.require(p, "payroll.read", action="payroll.read", what="see payroll runs")
        run = self.db.one("SELECT * FROM payroll_runs WHERE (id = ? OR period = ?) AND company_id = ?",
                          (run_id, run_id, p.company_id))
        if run is None:
            raise NotFound("Payroll run")
        run["simulated"] = True
        run["by_department"] = self.db.all(
            "SELECT d.name AS department, COUNT(*) AS employees, ROUND(SUM(s.gross), 2) AS gross, "
            "ROUND(SUM(s.employer_cost), 2) AS employer_cost, ROUND(SUM(s.net), 2) AS net FROM payslips s "
            "LEFT JOIN departments d ON d.id = s.department_id WHERE s.run_id = ? GROUP BY d.name ORDER BY d.name",
            (run["id"],))
        run["payslips"] = None
        if p.can("payroll.manage"):
            run["payslips"] = self.db.all(
                "SELECT s.id, s.employee_id, e.name AS employee, d.name AS department, s.gross, s.employer_cost, "
                "s.deductions, s.net FROM payslips s JOIN employees e ON e.id = s.employee_id LEFT JOIN departments "
                "d ON d.id = s.department_id WHERE s.run_id = ? ORDER BY e.name", (run["id"],))
        run["note"] = PAYROLL_NOTE
        self.audit(p, "payroll.read", module="payroll", record_type="payroll_run", record_id=run["id"],
                   record_label=f"Payroll {run['period']}",
                   data_accessed={"payslips": len(run["payslips"] or []), "departments": len(run["by_department"])})
        return run

    def payroll_summary(self, p: Principal, period: str | None = None) -> dict[str, Any]:
        """Payroll totals by department over a period (default: the last 12 months)."""
        self.require(p, "payroll.read", action="payroll.read", what="see payroll totals")
        window = self.period(period, "last_12_months")
        runs = self.db.all("SELECT * FROM payroll_runs WHERE company_id = ? AND pay_date BETWEEN ? AND ? "
                           "ORDER BY pay_date", (p.company_id, window.start.isoformat(), window.end.isoformat()))
        by_department = self.db.all(
            "SELECT d.name AS department, ROUND(SUM(s.gross), 2) AS gross, ROUND(SUM(s.employer_cost), 2) "
            "AS employer_cost, ROUND(SUM(s.net), 2) AS net, COUNT(DISTINCT s.employee_id) AS employees "
            "FROM payslips s JOIN payroll_runs r ON r.id = s.run_id LEFT JOIN departments d "
            "ON d.id = s.department_id WHERE s.company_id = ? AND r.pay_date BETWEEN ? AND ? GROUP BY d.name "
            "ORDER BY employer_cost DESC", (p.company_id, window.start.isoformat(), window.end.isoformat()))
        self.audit(p, "payroll.read", module="payroll", record_type="payroll_run",
                   data_accessed={"payroll_runs": len(runs)})
        return {"period": window.as_dict(), "runs": len(runs),
                "gross_total": r2(sum(r["gross_total"] for r in runs)),
                "employer_cost_total": r2(sum(r["employer_cost_total"] for r in runs)),
                "net_total": r2(sum(r["net_total"] for r in runs)),
                "monthly": [{"period": r["period"], "pay_date": r["pay_date"], "employees": r["employee_count"],
                             "gross": r["gross_total"], "employer_cost": r["employer_cost_total"],
                             "net": r["net_total"]} for r in runs],
                "by_department": by_department, "simulated": True, "note": PAYROLL_NOTE}

    def my_payslips(self, p: Principal) -> dict[str, Any]:
        self.require(p, "hr.self", action="payroll.read_own", what="see your payslips")
        rows = self.db.all(
            "SELECT s.id, r.period, r.pay_date, s.gross, s.deductions, s.net FROM payslips s JOIN payroll_runs r "
            "ON r.id = s.run_id WHERE s.company_id = ? AND s.employee_id = ? ORDER BY r.pay_date DESC",
            (p.company_id, p.employee_id or ""))
        return {"items": rows, "note": PAYROLL_NOTE}

    def prepare_payroll_run(self, p: Principal, period: str | None = None) -> dict[str, Any]:
        """Prepare a draft run for a month from current salaries. A record only: nothing is paid or posted."""
        self.require(p, "payroll.manage", action="payroll.prepare", what="prepare payroll runs")
        today = self.today()
        month = parse_date(f"{period}-01") if period else today.replace(day=1)
        if month is None:
            raise Invalid("period must look like 2026-11.")
        key = month.strftime("%Y-%m")
        if self.db.scalar("SELECT 1 FROM payroll_runs WHERE company_id = ? AND period = ?", (p.company_id, key)):
            raise Conflict(f"A payroll run for {key} already exists.")
        pay_date = min(add_months(month, 1) - timedelta(days=1), month.replace(day=27))
        staff = self.db.all(
            "SELECT id, department_id, salary FROM employees WHERE company_id = ? AND hire_date <= ? "
            "AND (termination_date IS NULL OR termination_date > ?)",
            (p.company_id, pay_date.isoformat(), month.isoformat()))
        if not staff:
            raise Conflict("There are no employees to include in this run.")
        run_id = new_id("pay")
        slips = []
        for person in staff:
            gross = r2(person["salary"] / 12)
            deductions = r2(gross * 0.31)
            slips.append({"id": new_id("psl"), "company_id": p.company_id, "run_id": run_id,
                          "employee_id": person["id"], "department_id": person["department_id"], "gross": gross,
                          "employer_cost": r2(gross * 1.30), "deductions": deductions, "net": r2(gross - deductions)})
        with self.db.transaction():
            self.db.insert("payroll_runs", {
                "id": run_id, "company_id": p.company_id, "period": key, "pay_date": pay_date.isoformat(),
                "status": "draft", "employee_count": len(slips), "gross_total": r2(sum(s["gross"] for s in slips)),
                "employer_cost_total": r2(sum(s["employer_cost"] for s in slips)),
                "net_total": r2(sum(s["net"] for s in slips)), "simulated": 1, "source": self.source_of(p),
                "created_at": self.now()})
            self.db.insert_many("payslips", slips)
            self.audit(p, "payroll.prepare", module="payroll", record_type="payroll_run", record_id=run_id,
                       record_label=f"Payroll {key}", result="simulated",
                       detail=f"Draft run for {len(slips)} employees, gross "
                              f"{fmt_eur(sum(s['gross'] for s in slips))}. {PAYROLL_NOTE}")
        return self.payroll_run(p, run_id)
