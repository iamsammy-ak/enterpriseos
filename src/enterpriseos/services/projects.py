"""Projects, tasks, resource allocation and operations analytics (KPIs, department performance, bottlenecks).

Project health, progress and every operational KPI are computed from tasks, milestones, deliveries and approval
requests when asked for; nothing here is stored as a figure that could drift.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..errors import Invalid, NotFound
from ..permissions import Principal
from ..util import fmt_date, new_id, parse_date, r2
from .base import Service, like

TASK_STATUSES = ("todo", "in_progress", "blocked", "done")
PROJECT_STATUSES = ("planned", "in_progress", "on_hold", "completed", "cancelled")
STALE_DAYS = 45


class ProjectService(Service):
    module = "projects"

    # ------------------------------------------------------------------ helpers
    def manages(self, p: Principal, department_id: str | None) -> bool:
        """Department-scoped: a manager manages the projects of their own department."""
        return p.can("projects.manage_dept") and bool(p.department_id) and department_id == p.department_id

    def _stats(self, company_id: str) -> dict[str, dict[str, Any]]:
        today = self.today().isoformat()
        rows = self.db.all(
            "SELECT project_id, COUNT(*) AS total, SUM(status = 'done') AS done, SUM(status = 'blocked') AS blocked, "
            "SUM(status <> 'done' AND due_date < ?) AS overdue, SUM(status <> 'done') AS open, "
            "COALESCE(SUM(estimate_hours), 0) AS hours, "
            "COALESCE(SUM(CASE WHEN status = 'done' THEN estimate_hours ELSE 0 END), 0) AS hours_done "
            "FROM tasks WHERE company_id = ? AND project_id IS NOT NULL GROUP BY project_id", (today, company_id))
        return {r["project_id"]: r for r in rows}

    def _decorate(self, row: dict[str, Any], stats: dict[str, Any] | None, full: bool) -> dict[str, Any]:
        today = self.today()
        stats = stats or {"total": 0, "done": 0, "blocked": 0, "overdue": 0, "open": 0, "hours": 0, "hours_done": 0}
        end = date.fromisoformat(row["end_date"])
        forecast = date.fromisoformat(row["forecast_end_date"] or row["end_date"])
        updated = date.fromisoformat(row["last_update_at"][:10]) if row.get("last_update_at") else None
        row["progress_pct"] = round(stats["hours_done"] / stats["hours"] * 100) if stats["hours"] else (
            100 if row["status"] == "completed" else 0)
        row["tasks_total"], row["tasks_done"] = stats["total"], stats["done"]
        row["tasks_open"], row["tasks_overdue"], row["tasks_blocked"] = stats["open"], stats["overdue"], stats[
            "blocked"]
        row["days_late"] = max((forecast - end).days, (today - end).days if row["status"] == "in_progress" else 0, 0)
        row["stale"] = bool(row["status"] == "in_progress" and updated and (today - updated).days >= STALE_DAYS)
        row["days_since_update"] = (today - updated).days if updated else None
        row["over_budget"] = bool(row["budget"]) and row["actual_cost"] > row["budget"]
        if row["status"] in ("completed", "planned", "on_hold", "cancelled"):
            health = row["status"]
        elif row["days_late"] > 0:
            health = "delayed"
        elif row["over_budget"] or row["stale"] or (stats["open"] and stats["overdue"] / stats["open"] >= 0.25) \
                or stats["blocked"] >= 2:
            health = "at_risk"
        else:
            health = "on_track"
        row["health"] = health
        row["budget_used_pct"] = round(row["actual_cost"] / row["budget"] * 100, 1) if row["budget"] else None
        row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        if not full:  # the company project list is public inside the company; money is not
            for key in ("budget", "actual_cost", "budget_used_pct", "over_budget"):
                row[key] = None
        row["financials_visible"] = full
        return row

    _SELECT = ("SELECT pr.*, d.name AS department, l.name AS lead, s.name AS sponsor FROM projects pr "
               "LEFT JOIN departments d ON d.id = pr.department_id LEFT JOIN employees l ON l.id = pr.lead_id "
               "LEFT JOIN employees s ON s.id = pr.sponsor_id")

    # ------------------------------------------------------------------ projects
    def list_projects(self, p: Principal, *, status: str | None = None, department_id: str | None = None,
                      health: str | None = None, q: str | None = None, mine: bool = False) -> dict[str, Any]:
        """The company project list (everyone). Budget and cost only for callers with ``projects.read_all``."""
        self.require(p, "projects.read", action="projects.read", what="see projects")
        where = ["pr.company_id = ?"]
        params: list[Any] = [p.company_id]
        if status:
            if status == "active":
                where.append("pr.status = 'in_progress'")
            elif status in PROJECT_STATUSES:
                where.append("pr.status = ?")
                params.append(status)
            else:
                raise Invalid(f"status must be 'active' or one of: {', '.join(PROJECT_STATUSES)}.")
        if department_id:
            where.append("pr.department_id = ?")
            params.append(department_id)
        if q:
            where.append("(pr.name LIKE ? ESCAPE '\\' OR pr.code LIKE ? ESCAPE '\\' OR pr.description LIKE ? "
                         "ESCAPE '\\')")
            params.extend([like(q)] * 3)
        if mine:
            where.append("(pr.lead_id = ? OR EXISTS (SELECT 1 FROM tasks t WHERE t.project_id = pr.id "
                         "AND t.assignee_id = ?) OR EXISTS (SELECT 1 FROM allocations a WHERE a.project_id = pr.id "
                         "AND a.employee_id = ?))")
            params.extend([p.employee_id or ""] * 3)
        rows = self.db.all(f"{self._SELECT} WHERE {' AND '.join(where)} ORDER BY pr.status = 'completed', pr.name",
                           params)
        stats = self._stats(p.company_id)
        full = p.can("projects.read_all")
        items = [self._decorate(r, stats.get(r["id"]), full) for r in rows]
        if health:
            items = [i for i in items if i["health"] == health or (health == "stale" and i["stale"])]
        counts: dict[str, int] = {}
        for item in items:
            counts[item["health"]] = counts.get(item["health"], 0) + 1
        return {"items": items, "total": len(items), "by_health": counts,
                "active": sum(1 for i in items if i["status"] == "in_progress")}

    def _project_row(self, company_id: str, project_id: str) -> dict[str, Any]:
        row = self.db.one(f"{self._SELECT} WHERE pr.company_id = ? AND (pr.id = ? OR pr.code = ? OR lower(pr.name) = "
                          "lower(?))", (company_id, project_id, project_id.upper(), project_id))
        if row is None:
            raise NotFound("Project")
        return row

    def get_project(self, p: Principal, project_id: str) -> dict[str, Any]:
        """A project with milestones, tasks and allocation. Without ``projects.read_all`` only own tasks."""
        self.require(p, "projects.read", action="projects.read", what="see projects")
        row = self._project_row(p.company_id, project_id)
        full = p.can("projects.read_all")
        project = self._decorate(row, self._stats(p.company_id).get(row["id"]), full)
        today = self.today().isoformat()
        milestones = self.db.all("SELECT id, name, due_date, status, completed_date FROM milestones "
                                 "WHERE project_id = ? ORDER BY due_date", (row["id"],))
        for m in milestones:
            m["missed"] = m["status"] != "done" and m["due_date"] < today
        project["milestones"] = milestones
        project["tasks"] = self.list_tasks(p, project_id=row["id"], page_size=500)["items"]
        project["tasks_scope"] = "all tasks" if full else "your tasks only"
        project["allocations"] = self.allocations(p, project_id=row["id"])["items"] if full else []
        project["can_manage"] = self.manages(p, row["department_id"])
        return project

    def update_project(self, p: Principal, project_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Post a status update: status, forecast end date, cost to date and a note (own department only)."""
        with self.db.transaction():
            row = self._project_row(p.company_id, project_id)
            if not self.manages(p, row["department_id"]):
                raise self.deny(p, "projects.manage_dept", "You can only manage projects of your own department.",
                                action="projects.update", record_type="project", record_id=row["id"])
            updates: dict[str, Any] = {}
            if changes.get("status") is not None:
                if changes["status"] not in PROJECT_STATUSES:
                    raise Invalid(f"status must be one of: {', '.join(PROJECT_STATUSES)}.")
                updates["status"] = changes["status"]
                if changes["status"] == "completed":
                    updates["completed_date"] = self.today().isoformat()
            if changes.get("forecast_end_date") is not None:
                parsed = parse_date(changes["forecast_end_date"])
                if parsed is None:
                    raise Invalid("forecast_end_date is not a valid date.")
                updates["forecast_end_date"] = parsed.isoformat()
            if changes.get("actual_cost") is not None:
                if float(changes["actual_cost"]) < 0:
                    raise Invalid("actual_cost cannot be negative.")
                updates["actual_cost"] = r2(changes["actual_cost"])
            if changes.get("note") is not None:
                updates["last_update_note"] = str(changes["note"])[:500]
            if not updates:
                raise Invalid("Nothing to update.")
            updates["last_update_at"] = self.now()
            self.db.update("projects", row["id"], updates)
            self.audit(p, "projects.update", record_type="project", record_id=row["id"], record_label=row["name"],
                       detail=f"Changed: {', '.join(sorted(k for k in updates if k != 'last_update_at'))}")
        return self.get_project(p, row["id"])

    # ------------------------------------------------------------------ tasks
    def _task(self, row: dict[str, Any]) -> dict[str, Any]:
        today = self.today()
        row["overdue"] = row["status"] != "done" and bool(row["due_date"]) and row["due_date"] < today.isoformat()
        row["days_overdue"] = (today - date.fromisoformat(row["due_date"])).days if row["overdue"] else 0
        row["simulated"] = str(row.get("source") or "").startswith("simulated:")
        return row

    _TASK_SELECT = ("SELECT t.*, pr.name AS project, pr.code AS project_code, pr.department_id AS department_id, "
                    "a.name AS assignee, b.number AS blocked_by_number, b.title AS blocked_by_title")
    _TASK_FROM = ("FROM tasks t LEFT JOIN projects pr ON pr.id = t.project_id LEFT JOIN employees a "
                  "ON a.id = t.assignee_id LEFT JOIN tasks b ON b.id = t.blocked_by")

    def list_tasks(self, p: Principal, *, project_id: str | None = None, status: str | None = None,
                   assignee_id: str | None = None, mine: bool = False, overdue: bool | None = None,
                   due_within_days: int | None = None, q: str | None = None, sort: str | None = None,
                   order: str | None = None, page: int = 1, page_size: int = 100) -> dict[str, Any]:
        """Tasks: all of them for callers with ``projects.read_all``, otherwise only tasks assigned to the caller."""
        self.require(p, "projects.read", action="projects.tasks.read", what="see tasks")
        where = ["t.company_id = ?"]
        params: list[Any] = [p.company_id]
        if not p.can("projects.read_all") or mine:
            where.append("t.assignee_id = ?")
            params.append(p.employee_id or "")
        if project_id:
            where.append("t.project_id = ?")
            params.append(project_id)
        if status == "open":
            where.append("t.status <> 'done'")
        elif status:
            if status not in TASK_STATUSES:
                raise Invalid(f"status must be 'open' or one of: {', '.join(TASK_STATUSES)}.")
            where.append("t.status = ?")
            params.append(status)
        if assignee_id:
            where.append("t.assignee_id = ?")
            params.append(assignee_id)
        today = self.today()
        if overdue:
            where.append("t.status <> 'done' AND t.due_date < ?")
            params.append(today.isoformat())
        if due_within_days is not None:
            where.append("t.status <> 'done' AND t.due_date <= ?")
            params.append((today + timedelta(days=int(due_within_days))).isoformat())
        if q:
            where.append("(t.title LIKE ? ESCAPE '\\' OR t.number LIKE ? ESCAPE '\\')")
            params.extend([like(q)] * 2)
        result = self.page(self._TASK_SELECT, f"{self._TASK_FROM} WHERE {' AND '.join(where)}", params, sort=sort,
                           order=order, page=page, page_size=page_size, default_sort="due_date", default_order="asc",
                           sortable={"due_date": "t.due_date", "status": "t.status", "priority": "t.priority",
                                     "assignee": "a.name", "project": "pr.name", "number": "t.number"})
        result["items"] = [self._task(r) for r in result["items"]]
        return result

    def _task_row(self, company_id: str, task_id: str) -> dict[str, Any]:
        row = self.db.one(f"{self._TASK_SELECT} {self._TASK_FROM} WHERE t.company_id = ? AND (t.id = ? "
                          "OR t.number = ?)", (company_id, task_id, task_id.upper()))
        if row is None:
            raise NotFound("Task")
        return self._task(row)

    def create_task(self, p: Principal, data: dict[str, Any], *, source: str | None = None) -> dict[str, Any]:
        """Create a task. Anyone may create a task for themselves; managers assign within their department."""
        self.require(p, "projects.read", action="projects.task.create", what="create tasks")
        title = str(data.get("title") or "").strip()
        if len(title) < 3:
            raise Invalid("Give the task a title.")
        project = self._project_row(p.company_id, data["project_id"]) if data.get("project_id") else None
        assignee_id = data.get("assignee_id") or p.employee_id
        manager = bool(project) and self.manages(p, project["department_id"])
        if assignee_id != p.employee_id and not manager:
            raise self.deny(p, "projects.manage_dept",
                            "You can create tasks for yourself; assigning tasks to others needs the manager of the "
                            "project's department.", action="projects.task.create")
        if not self.db.scalar("SELECT 1 FROM employees WHERE id = ? AND company_id = ?",
                              (assignee_id or "", p.company_id)):
            raise Invalid("Unknown assignee.")
        due = parse_date(data.get("due_date"))
        priority = str(data.get("priority") or "medium")
        if priority not in ("low", "medium", "high"):
            raise Invalid("priority must be low, medium or high.")
        tid = new_id("tsk")
        now = self.now()
        with self.db.transaction():
            if project:
                count = int(self.db.scalar("SELECT COUNT(*) FROM tasks WHERE project_id = ?", (project["id"],), 0))
                number = f"{project['code'][4:]}-{count + 1:02d}"
            else:
                number = self.next_number(p.company_id, "TSK")
            self.db.insert("tasks", {
                "id": tid, "company_id": p.company_id, "project_id": project["id"] if project else None,
                "number": number, "title": title[:200], "description": data.get("description"),
                "assignee_id": assignee_id, "status": "todo", "priority": priority,
                "due_date": due.isoformat() if due else None,
                "estimate_hours": float(data.get("estimate_hours") or 8), "created_by": p.employee_id,
                "source": self.source_of(p, source), "created_at": now, "updated_at": now})
            self.audit(p, "projects.task.create", record_type="task", record_id=tid,
                       record_label=f"{number} {title[:80]}",
                       detail=f"Project: {project['name'] if project else 'none'}"
                              + (f", due {fmt_date(due)}" if due else ""))
        return self._task_row(p.company_id, tid)

    def update_task(self, p: Principal, task_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Assignees update the status of their own tasks; the department's manager can change everything."""
        with self.db.transaction():
            task = self._task_row(p.company_id, task_id)
            manager = self.manages(p, task["department_id"])
            own = task["assignee_id"] == p.employee_id
            if not (manager or own):
                raise self.deny(p, "projects.manage_dept", "You can only update tasks assigned to you.",
                                action="projects.task.update", record_type="task", record_id=task["id"])
            updates: dict[str, Any] = {}
            if changes.get("status") is not None:
                if changes["status"] not in TASK_STATUSES:
                    raise Invalid(f"status must be one of: {', '.join(TASK_STATUSES)}.")
                updates["status"] = changes["status"]
                updates["completed_at"] = self.now() if changes["status"] == "done" else None
                if changes["status"] != "blocked":
                    updates["blocked_reason"], updates["blocked_by"] = None, None
            if changes.get("blocked_reason") is not None:
                updates["blocked_reason"] = str(changes["blocked_reason"])[:300]
            for key in ("title", "description", "priority", "assignee_id", "due_date", "estimate_hours"):
                if changes.get(key) is None:
                    continue
                if not manager and key in ("assignee_id", "due_date", "priority"):
                    raise self.deny(p, "projects.manage_dept",
                                    "Only the manager of the project's department can reassign or reschedule tasks.",
                                    action="projects.task.update", record_type="task", record_id=task["id"])
                value = changes[key]
                if key == "due_date":
                    parsed = parse_date(value)
                    if parsed is None:
                        raise Invalid("due_date is not a valid date.")
                    value = parsed.isoformat()
                if key == "assignee_id" and not self.db.scalar(
                        "SELECT 1 FROM employees WHERE id = ? AND company_id = ?", (value, p.company_id)):
                    raise Invalid("Unknown assignee.")
                if key == "priority" and value not in ("low", "medium", "high"):
                    raise Invalid("priority must be low, medium or high.")
                updates[key] = value
            if not updates:
                raise Invalid("Nothing to update.")
            if updates.get("status") == "blocked" and not (updates.get("blocked_reason") or task["blocked_reason"]):
                raise Invalid("Say what is blocking the task (blocked_reason).")
            updates["updated_at"] = self.now()
            self.db.update("tasks", task["id"], updates)
            self.audit(p, "projects.task.update", record_type="task", record_id=task["id"],
                       record_label=f"{task['number']} {task['title'][:80]}",
                       detail=f"Changed: {', '.join(sorted(k for k in updates if k != 'updated_at'))}")
        return self._task_row(p.company_id, task["id"])

    # ------------------------------------------------------------------ allocation
    def allocations(self, p: Principal, *, project_id: str | None = None,
                    over_allocated_only: bool = False) -> dict[str, Any]:
        """Who is allocated where; people above 100% are flagged. Without ``projects.read_all`` only own rows."""
        self.require(p, "projects.read", action="projects.allocations.read", what="see resource allocation")
        today = self.today().isoformat()
        rows = self.db.all(
            "SELECT a.id, a.employee_id, e.name AS employee, e.title, d.name AS department, a.project_id, "
            "pr.name AS project, a.percent, a.start_date, a.end_date FROM allocations a JOIN employees e "
            "ON e.id = a.employee_id JOIN projects pr ON pr.id = a.project_id LEFT JOIN departments d "
            "ON d.id = e.department_id WHERE a.company_id = ? AND pr.status IN ('in_progress', 'planned') "
            "AND (a.end_date IS NULL OR a.end_date >= ?) ORDER BY e.name, pr.name", (p.company_id, today))
        totals: dict[str, float] = {}
        for row in rows:
            totals[row["employee_id"]] = totals.get(row["employee_id"], 0.0) + row["percent"]
        if not p.can("projects.read_all"):
            rows = [r for r in rows if r["employee_id"] == p.employee_id]
        for row in rows:
            row["total_percent"] = totals[row["employee_id"]]
            row["over_allocated"] = totals[row["employee_id"]] > 100
        people = {}
        for row in rows:
            person = people.setdefault(row["employee_id"], {
                "employee_id": row["employee_id"], "employee": row["employee"], "title": row["title"],
                "department": row["department"], "total_percent": row["total_percent"],
                "over_allocated": row["over_allocated"], "projects": []})
            person["projects"].append({"project_id": row["project_id"], "project": row["project"],
                                       "percent": row["percent"]})
        summary = sorted(people.values(), key=lambda x: -x["total_percent"])
        if project_id:
            rows = [r for r in rows if r["project_id"] == project_id]
        if over_allocated_only:
            rows = [r for r in rows if r["over_allocated"]]
            summary = [s for s in summary if s["over_allocated"]]
        return {"items": rows, "people": summary,
                "over_allocated": sum(1 for s in people.values() if s["over_allocated"])}

    # ------------------------------------------------------------------ operations analytics
    def delayed_projects(self, p: Principal) -> dict[str, Any]:
        """Projects whose forecast or current date is past the planned end, plus stale ones."""
        result = self.list_projects(p)
        delayed = [i for i in result["items"] if i["health"] == "delayed"]
        stale = [i for i in result["items"] if i["stale"] and i["health"] != "delayed"]
        delayed.sort(key=lambda i: -i["days_late"])
        return {"delayed": delayed, "stale": stale, "active": result["active"]}

    def kpis(self, p: Principal) -> dict[str, Any]:
        """Operational KPIs over the last 90 days, each with the counts it was computed from."""
        self.require(p, "operations.read", action="operations.kpis.read", what="see operational KPIs")
        today = self.today()
        since = (today - timedelta(days=90)).isoformat()
        d = self.db.one(
            "SELECT COALESCE(SUM(actual_date IS NOT NULL AND actual_date <= expected_date), 0) AS on_time, "
            "COALESCE(SUM(actual_date IS NOT NULL), 0) AS delivered, "
            "COALESCE(SUM(actual_date IS NULL AND expected_date < ?), 0) AS overdue FROM deliveries "
            "WHERE company_id = ? AND expected_date >= ?", (today.isoformat(), p.company_id, since)) or {}
        judged = d["delivered"] + d["overdue"]
        t = self.db.one(
            "SELECT COALESCE(SUM(status <> 'done' AND due_date < ?), 0) AS overdue, "
            "COALESCE(SUM(status <> 'done'), 0) AS open, COALESCE(SUM(status = 'blocked'), 0) AS blocked, "
            "COALESCE(SUM(status = 'done' AND completed_at >= ?), 0) AS completed_90 FROM tasks "
            "WHERE company_id = ?", (today.isoformat(), since, p.company_id)) or {}
        on_time_tasks = self.db.one(
            "SELECT COALESCE(SUM(substr(completed_at, 1, 10) <= due_date), 0) AS on_time, COUNT(*) AS done "
            "FROM tasks WHERE company_id = ? AND status = 'done' AND completed_at >= ?",
            (p.company_id, since)) or {}
        cycle = self.db.one(
            "SELECT AVG(julianday(decided_at) - julianday(submitted_at)) AS days, COUNT(*) AS n "
            "FROM approval_requests WHERE company_id = ? AND status IN ('approved', 'rejected') "
            "AND auto_approved = 0 AND decided_at >= ?", (p.company_id, since)) or {}
        projects = self.list_projects(p)
        health = projects["by_health"]
        return {
            "as_of": today.isoformat(), "window_days": 90,
            "on_time_delivery_rate": round(d["on_time"] / judged * 100, 1) if judged else None,
            "deliveries_on_time": d["on_time"], "deliveries_judged": judged, "deliveries_overdue": d["overdue"],
            "overdue_tasks": t["overdue"], "open_tasks": t["open"], "blocked_tasks": t["blocked"],
            "tasks_completed": t["completed_90"],
            "task_on_time_rate": round(on_time_tasks["on_time"] / on_time_tasks["done"] * 100, 1)
            if on_time_tasks["done"] else None,
            "approval_cycle_days": round(cycle["days"], 1) if cycle.get("days") is not None else None,
            "approvals_decided": cycle.get("n", 0),
            "approvals_pending": int(self.db.scalar(
                "SELECT COUNT(*) FROM approval_requests WHERE company_id = ? AND status = 'pending'",
                (p.company_id,), 0)),
            "projects_active": projects["active"], "projects_on_track": health.get("on_track", 0),
            "projects_at_risk": health.get("at_risk", 0), "projects_delayed": health.get("delayed", 0),
            "projects_stale": sum(1 for i in projects["items"] if i["stale"])}

    def department_performance(self, p: Principal) -> dict[str, Any]:
        """Per department: headcount, projects, task discipline and (where permitted) budget use this quarter."""
        self.require(p, "operations.read", action="operations.performance.read",
                     what="see department performance")
        today = self.today()
        since = (today - timedelta(days=90)).isoformat()
        departments = self.db.all(
            "SELECT d.id AS department_id, d.name AS department, "
            "(SELECT COUNT(*) FROM employees e WHERE e.department_id = d.id AND e.status = 'active') AS headcount "
            "FROM departments d WHERE d.company_id = ? ORDER BY d.name", (p.company_id,))
        projects = self.list_projects(p)["items"]
        tasks = {r["department_id"]: r for r in self.db.all(
            "SELECT pr.department_id, SUM(t.status <> 'done') AS open, "
            "SUM(t.status <> 'done' AND t.due_date < ?) AS overdue, "
            "SUM(t.status = 'done' AND t.completed_at >= ?) AS done, "
            "SUM(t.status = 'done' AND t.completed_at >= ? AND substr(t.completed_at, 1, 10) <= t.due_date) "
            "AS on_time FROM tasks t JOIN projects pr ON pr.id = t.project_id WHERE t.company_id = ? "
            "GROUP BY pr.department_id", (today.isoformat(), since, since, p.company_id))}
        pending = {r["department_id"]: r["n"] for r in self.db.all(
            "SELECT department_id, COUNT(*) AS n FROM approval_requests WHERE company_id = ? AND status = 'pending' "
            "GROUP BY department_id", (p.company_id,))}
        budgets: dict[str, dict[str, Any]] = {}
        if p.can_any("finance.read", "finance.dept.read"):
            try:
                for row in self.core.finance.budget_vs_actual(p)["departments"]:
                    budgets[row["department_id"]] = row
            except Exception:  # budgets are an optional column here
                budgets = {}
        for dept in departments:
            own = [x for x in projects if x["department_id"] == dept["department_id"]]
            stat = tasks.get(dept["department_id"], {"open": 0, "overdue": 0, "done": 0, "on_time": 0})
            budget = budgets.get(dept["department_id"])
            dept.update({
                "active_projects": sum(1 for x in own if x["status"] == "in_progress"),
                "delayed_projects": sum(1 for x in own if x["health"] == "delayed"),
                "open_tasks": stat["open"] or 0, "overdue_tasks": stat["overdue"] or 0,
                "task_on_time_rate": round(stat["on_time"] / stat["done"] * 100, 1) if stat["done"] else None,
                "pending_approvals": pending.get(dept["department_id"], 0),
                "budget": budget["budget"] if budget else None, "actual": budget["actual"] if budget else None,
                "budget_used_pct": budget["used_pct"] if budget else None,
                "budget_visible": budget is not None})
        return {"as_of": today.isoformat(), "departments": departments,
                "note": "Task figures cover the last 90 days; budget use is the current quarter to date."}

    def bottlenecks(self, p: Principal) -> dict[str, Any]:
        """Where work is stuck right now, each finding computed from records and linked to them."""
        self.require(p, "operations.read", action="operations.bottlenecks.read", what="see bottlenecks")
        today = self.today()
        findings: list[dict[str, Any]] = []
        blocked = self.db.all(
            "SELECT t.blocked_reason AS reason, COUNT(*) AS n, GROUP_CONCAT(DISTINCT pr.name) AS projects "
            "FROM tasks t LEFT JOIN projects pr ON pr.id = t.project_id WHERE t.company_id = ? "
            "AND t.status = 'blocked' GROUP BY t.blocked_reason ORDER BY n DESC", (p.company_id,))
        for row in blocked:
            findings.append({"kind": "blocked_tasks", "severity": "high" if row["n"] >= 3 else "medium",
                             "count": row["n"], "title": f"{row['n']} blocked tasks: {row['reason'] or 'no reason'}",
                             "detail": f"Projects: {row['projects'] or 'none'}", "link": "/projects?task_status="
                                                                                         "blocked"})
        late = self.db.all(
            "SELECT s.id, s.name, COUNT(*) AS n, MIN(v.expected_date) AS oldest FROM deliveries v JOIN suppliers s "
            "ON s.id = v.supplier_id WHERE v.company_id = ? AND v.actual_date IS NULL AND v.expected_date < ? "
            "GROUP BY s.id, s.name ORDER BY n DESC", (p.company_id, today.isoformat()))
        for row in late:
            days = (today - date.fromisoformat(row["oldest"])).days
            findings.append({"kind": "overdue_deliveries", "severity": "high" if row["n"] >= 3 else "medium",
                             "count": row["n"], "title": f"{row['n']} overdue deliveries from {row['name']}",
                             "detail": f"The oldest is {days} days late.",
                             "link": f"/procurement/deliveries?state=overdue&supplier_id={row['id']}"})
        waiting = self.db.all(
            "SELECT s.approver_role, COUNT(*) AS n, MIN(a.submitted_at) AS oldest FROM approval_requests a "
            "JOIN approval_steps s ON s.request_id = a.id AND s.status = 'pending' WHERE a.company_id = ? "
            "AND a.status = 'pending' AND a.submitted_at <= ? GROUP BY s.approver_role ORDER BY n DESC",
            (p.company_id, (today - timedelta(days=2)).isoformat() + "T23:59:59Z"))
        for row in waiting:
            days = (today - date.fromisoformat(row["oldest"][:10])).days
            findings.append({"kind": "slow_approvals", "severity": "medium", "count": row["n"],
                             "title": f"{row['n']} approvals waiting more than two days for "
                                      f"{row['approver_role'].replace('_', ' ')}",
                             "detail": f"The oldest has waited {days} days.", "link": "/approvals?status=pending"})
        projects = self.list_projects(p)["items"]
        for item in projects:
            if item["stale"]:
                findings.append({"kind": "stale_project", "severity": "medium", "count": 1,
                                 "title": f"{item['name']} has had no update for {item['days_since_update']} days",
                                 "detail": f"Lead: {item['lead']}.", "link": f"/projects/{item['id']}"})
            if item["status"] == "in_progress" and item["tasks_overdue"] >= 3:
                findings.append({"kind": "overdue_tasks", "severity": "high" if item["tasks_overdue"] >= 5
                                 else "medium", "count": item["tasks_overdue"],
                                 "title": f"{item['tasks_overdue']} overdue tasks in {item['name']}",
                                 "detail": f"{item['tasks_open']} tasks open, {item['tasks_blocked']} blocked.",
                                 "link": f"/projects/{item['id']}"})
        over = self.allocations(p, over_allocated_only=True)["people"] if p.can("projects.read_all") else []
        for person in over:
            findings.append({"kind": "over_allocation", "severity": "low", "count": 1,
                             "title": f"{person['employee']} is allocated {person['total_percent']:g}%",
                             "detail": ", ".join(f"{x['project']} {x['percent']:g}%" for x in person["projects"]),
                             "link": "/projects?view=allocation"})
        rank = {"high": 0, "medium": 1, "low": 2}
        findings.sort(key=lambda f: (rank[f["severity"]], -f["count"]))
        return {"as_of": today.isoformat(), "findings": findings,
                "by_severity": {s: sum(1 for f in findings if f["severity"] == s) for s in rank}}

    def weekly_report(self, p: Principal) -> dict[str, Any]:
        """The last seven days of operations: tasks, deliveries, approvals, project changes, bottlenecks."""
        self.require(p, "operations.read", action="operations.report.read", what="see operational reports")
        today = self.today()
        start = today - timedelta(days=6)
        since, until = start.isoformat(), today.isoformat() + "T23:59:59Z"
        tasks = self.db.one(
            "SELECT COALESCE(SUM(status = 'done' AND completed_at >= ?), 0) AS completed, "
            "COALESCE(SUM(due_date BETWEEN ? AND ?), 0) AS due, "
            "COALESCE(SUM(status <> 'done' AND due_date < ?), 0) AS overdue, "
            "COALESCE(SUM(created_at >= ?), 0) AS created FROM tasks WHERE company_id = ?",
            (since, since, today.isoformat(), today.isoformat(), since, p.company_id)) or {}
        deliveries = self.db.one(
            "SELECT COALESCE(SUM(actual_date BETWEEN ? AND ?), 0) AS received, "
            "COALESCE(SUM(actual_date BETWEEN ? AND ? AND actual_date > expected_date), 0) AS received_late, "
            "COALESCE(SUM(actual_date IS NULL AND expected_date < ?), 0) AS overdue FROM deliveries "
            "WHERE company_id = ?", (since, today.isoformat(), since, today.isoformat(), today.isoformat(),
                                     p.company_id)) or {}
        approvals = self.db.one(
            "SELECT COALESCE(SUM(submitted_at >= ?), 0) AS submitted, "
            "COALESCE(SUM(status = 'approved' AND decided_at >= ?), 0) AS approved, "
            "COALESCE(SUM(status = 'rejected' AND decided_at >= ?), 0) AS rejected, "
            "COALESCE(SUM(status = 'pending'), 0) AS pending FROM approval_requests WHERE company_id = ? "
            "AND submitted_at <= ?", (since, since, since, p.company_id, until)) or {}
        projects = self.list_projects(p)
        updated = [i for i in projects["items"] if i.get("last_update_at") and i["last_update_at"][:10] >= since]
        bottlenecks = self.bottlenecks(p)
        self.audit(p, "operations.report.generate", module="operations", record_type="report",
                   record_label="Weekly operational report",
                   data_accessed={"projects": projects["total"], "findings": len(bottlenecks["findings"])})
        return {"title": f"Weekly operational report: {fmt_date(start)} to {fmt_date(today)}",
                "start": since, "end": today.isoformat(), "generated_at": self.now(), "tasks": tasks,
                "deliveries": deliveries, "approvals": approvals,
                "projects": {"active": projects["active"], "by_health": projects["by_health"],
                             "updated_this_week": [{"id": i["id"], "name": i["name"], "health": i["health"],
                                                    "note": i["last_update_note"]} for i in updated],
                             "delayed": [{"id": i["id"], "name": i["name"], "days_late": i["days_late"],
                                          "lead": i["lead"]} for i in projects["items"] if i["health"] == "delayed"]},
                "bottlenecks": bottlenecks["findings"][:8]}


