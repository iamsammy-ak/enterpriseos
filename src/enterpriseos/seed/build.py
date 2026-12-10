"""Deterministic demo seeder for NovaTech Solutions.

Everything is generated from a fixed random seed relative to a reference date ``T`` (the day the data folder was
first created), so "this month", "last quarter" and "overdue" always have data. The seeder writes history directly
(in final states, tagged ``source = 'seed'``) but uses the same ledger postings and approval policies as the live
services, and it arranges the situations the product talks about so that they are literally true of the records:

* recruitment spend this quarter is 12% over the HR recruitment budget (Castellan Talent Partners fees);
* procurement spend this quarter is 12% above the same period of the previous quarter;
* exactly five supplier invoices are overdue, three purchase requisitions and eight leave requests await approval;
* Alpine Retail Group owes EUR 184,000 that is more than 60 days overdue;
* Meridian Logistics has late deliveries and unpaid invoices, and its framework agreement ends in about 40 days.
"""

from __future__ import annotations

import random
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from ..services import ledger
from ..services.approvals import DEFAULT_POLICIES, rule_text
from ..store.db import dumps
from ..util import add_months, fold, iso, month_end, month_start, quarter_of, quarter_start, r2, shift_quarter, slug
from . import canon

if TYPE_CHECKING:
    from ..core import Core

CID = "novatech"
VAT = 0.22
SPEND_STATUSES = ("approved", "issued", "partially_received", "received")


def weekday(d: date) -> date:
    """Move a weekend date to the following Monday."""
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


class Seeder:
    def __init__(self, core: Core, reference: date) -> None:
        self.core = core
        self.db = core.db
        self.T = reference
        self.rng = random.Random(42170)
        self.rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.ids: dict[str, int] = defaultdict(int)
        self.numbers: dict[str, int] = defaultdict(int)
        self.emp: dict[str, dict[str, Any]] = {}  # by name
        self.by_dept: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.sup: dict[str, dict[str, Any]] = {}
        self.cus: dict[str, dict[str, Any]] = {}
        self.cus_weight: dict[str, float] = {}
        self.item: dict[str, dict[str, Any]] = {}
        self.proj: dict[str, dict[str, Any]] = {}
        self.events: list[dict[str, Any]] = []  # audit history, sorted and hashed at the end
        self.qy, self.qn = reference.year, quarter_of(reference)
        self.qstart = quarter_start(self.qy, self.qn)
        self.elapsed = (reference - self.qstart).days

    # ------------------------------------------------------------------ helpers
    def add(self, table: str, row: dict[str, Any]) -> dict[str, Any]:
        self.rows[table].append(row)
        return row

    def flush(self) -> None:
        for table, rows in self.rows.items():
            self.db.insert_many(table, rows)
        self.rows.clear()

    def nid(self, prefix: str) -> str:
        self.ids[prefix] += 1
        return f"{prefix}_{self.ids[prefix]:05d}"

    def number(self, prefix: str, d: date) -> str:
        key = f"{prefix}-{d.year}"
        self.numbers[key] += 1
        return f"{prefix}-{d.year}-{self.numbers[key]:04d}"

    def d(self, offset: int) -> date:
        return self.T + timedelta(days=offset)

    def ts(self, d: date, hour: int = 9, minute: int = 0) -> str:
        return iso(datetime(d.year, d.month, d.day, hour, minute, tzinfo=timezone.utc))

    def dep(self, key: str) -> str:
        return f"dep_{key}"

    def eid(self, name: str) -> str:
        return self.emp[name]["id"]

    def uid(self, name: str) -> str:
        return f"usr_{slug(name)}"

    def audit(self, when: str, name: str, role: str, module: str, action: str, *, label: str | None = None,
              record_type: str | None = None, record_id: str | None = None, result: str = "success",
              detail: str | None = None, channel: str = "ui", approval: str | None = None,
              request_text: str | None = None, plan: list[str] | None = None, tool: str | None = None,
              data: Any = None) -> None:
        person = self.emp.get(name)
        self.events.append({
            "company_id": CID, "timestamp": when, "user_id": self.uid(name) if person else name,
            "user_name": name if person else "Workflow engine (system)", "role": role,
            "department_id": person["department_id"] if person else None, "channel": channel, "module": module,
            "action": action, "request_text": request_text, "plan": dumps(plan) if plan else None, "tool": tool,
            "record_type": record_type, "record_id": record_id, "record_label": label,
            "data_accessed": dumps(data) if data else None, "result": result, "approval_status": approval,
            "detail": detail})

    # ------------------------------------------------------------------ run
    def run(self) -> None:
        from . import more

        self.company()
        self.people()
        self.flush()
        self.leave()
        self.attendance()
        self.payroll()
        self.partners()
        self.quotations()
        self.purchasing()
        self.receivables()
        self.expenses()
        self.payables()
        self.budgets()
        self.ledger()
        more.projects(self)
        more.sales(self)
        more.recruitment(self)
        more.documents(self)
        more.approvals(self)
        more.notifications(self)
        self.flush()
        more.workflows(self)
        more.audit_history(self)
        self.flush()
        self.db.insert_many("counters", [{"company_id": CID, "key": key, "value": value}
                                         for key, value in sorted(self.numbers.items())])

    # ------------------------------------------------------------------ company and people
    def company(self) -> None:
        now = self.ts(self.T, 7)
        self.db.insert("companies", {**canon.COMPANY, "is_demo": 1, "created_at": now})
        self.core.companies.bootstrap(CID)
        for key, name, code, _ in canon.DEPARTMENTS:
            self.add("departments", {"id": self.dep(key), "company_id": CID, "name": name, "code": code,
                                     "head_employee_id": f"emp_{slug(canon.DEPARTMENT_HEADS[key])}",
                                     "created_at": now})

    def _employee(self, name: str, title: str, dept: str, manager: str | None, salary: float, hire: date,
                  location: str, *, status: str = "active", terminated: date | None = None) -> dict[str, Any]:
        first, _, last = name.partition(" ")
        n = len(self.emp) + 1
        rng = self.rng
        row = {
            "id": f"emp_{slug(name)}", "company_id": CID, "number": f"E-{n:04d}", "first_name": first,
            "last_name": last, "name": name, "email": f"{fold(first)}.{fold(last).replace(' ', '')}@novatech.example",
            "title": title, "department_id": self.dep(dept), "manager_id": f"emp_{slug(manager)}" if manager else None,
            "location": location, "employment_type": "full_time" if rng.random() > 0.06 else "part_time",
            "status": status, "hire_date": hire.isoformat(),
            "termination_date": terminated.isoformat() if terminated else None, "salary": float(salary),
            "birth_date": date(rng.randint(1968, 2001), rng.randint(1, 12), rng.randint(1, 28)).isoformat(),
            "phone": f"+39 011 555 {rng.randint(100, 999):03d}",
            "address": f"Via Esempio {rng.randint(1, 140)}, {location}",
            "national_id": f"NT-{rng.randint(100000, 999999)}",
            "emergency_contact": f"{rng.choice(canon.FIRST_NAMES)} {last}, +39 011 555 {rng.randint(100, 999):03d}",
            "source": "seed", "created_at": self.ts(hire, 8), "updated_at": self.ts(hire, 8)}
        row["dept"] = dept
        self.emp[name] = row
        if status == "active":
            self.by_dept[dept].append(row)
        return row

    def people(self) -> None:
        rng = self.rng
        T = self.T
        for name, title, dept, manager, salary, years, location in canon.PEOPLE:
            self._employee(name, title, dept, manager, salary, weekday(T - timedelta(days=int(years * 365))),
                           location)
        # Recent joiners per quarter (current quarter first) make headcount growth visible.
        joiner_dates: list[date] = []
        for back, count in enumerate((5, 7, 6, 6, 4)):
            year, quarter = shift_quarter(self.qy, self.qn, -back)
            start = quarter_start(year, quarter)
            span = self.elapsed if back == 0 else 88
            joiner_dates += [min(T, weekday(start + timedelta(days=(span * (i + 1)) // (count + 1))))
                             for i in range(count)]
        names = [f"{first} {last}" for first in canon.FIRST_NAMES for last in canon.LAST_NAMES]
        rng.shuffle(names)
        taken = {slug(n) for n in self.emp}
        pool = [n for n in names if slug(n) not in taken]
        needed = [(dept, count - sum(1 for p in canon.PEOPLE if p[2] == dept)) for dept, _, _, count in
                  canon.DEPARTMENTS]
        slots = [dept for dept, count in needed for _ in range(count)]
        rng.shuffle(slots)
        lisbon_left = 4
        for i, dept in enumerate(slots):
            title, low, high = rng.choice(canon.STAFF_TITLES[dept])
            if i < len(joiner_dates):
                hire = joiner_dates[i]
            else:
                hire = weekday(T - timedelta(days=rng.randint(480, 2100)))
            location = rng.choice(["Turin", "Turin", "Turin", "Munich"])
            if i < 12 and dept in ("sales", "operations") and lisbon_left:
                location, lisbon_left = "Lisbon", lisbon_left - 1
            self._employee(pool[i], title, dept, rng.choice(canon.STAFF_MANAGERS[dept]),
                           round(rng.randint(low, high), -2), hire, location)
        for j in range(6):  # leavers: extra records, not part of the 120 active employees
            dept = ("engineering", "sales", "operations", "engineering", "finance", "sales")[j]
            title, low, high = rng.choice(canon.STAFF_TITLES[dept])
            left = T - timedelta(days=40 + j * 52)
            self._employee(pool[len(slots) + j], title, dept, rng.choice(canon.STAFF_MANAGERS[dept]),
                           round(rng.randint(low, high), -2), weekday(left - timedelta(days=rng.randint(400, 1500))),
                           "Turin", status="terminated", terminated=left)
        for row in self.emp.values():
            self.add("employees", {k: v for k, v in row.items() if k != "dept"})
            for year in (T.year - 1, T.year):
                self.add("leave_balances", {"company_id": CID, "employee_id": row["id"], "year": year,
                                            "entitled": 26.0, "carried_over": float(rng.randint(0, 5))})
        now = self.ts(T, 7)
        for name, role in canon.DEMO_USERS:
            person = self.emp[name]
            self.add("users", {"id": self.uid(name), "name": name, "email": person["email"],
                               "title": person["title"], "is_demo": 1, "created_at": now})
            self.add("memberships", {"user_id": self.uid(name), "company_id": CID, "role": role,
                                     "employee_id": person["id"], "created_at": now})

    def staff(self, dept: str, *, exclude: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        return [e for e in self.by_dept[dept] if e["name"] not in exclude]

    def active_on(self, d: date) -> list[dict[str, Any]]:
        iso_day = d.isoformat()
        return [e for e in self.emp.values() if e["hire_date"] <= iso_day
                and (e["termination_date"] is None or e["termination_date"] > iso_day)]

    # ------------------------------------------------------------------ leave, attendance, payroll
    def _leave(self, person: dict[str, Any], kind: str, start: date, days: int, status: str, reason: str,
               created: date) -> dict[str, Any]:
        end = start
        counted = 1 if start.weekday() < 5 else 0
        while counted < days:
            end += timedelta(days=1)
            if end.weekday() < 5:
                counted += 1
        return self.add("leave_requests", {
            "id": self.nid("lv"), "company_id": CID, "number": self.number("LV", created),
            "employee_id": person["id"], "leave_type": kind, "start_date": start.isoformat(),
            "end_date": end.isoformat(), "days": float(days), "reason": reason, "status": status,
            "approval_request_id": None, "source": "seed", "created_at": self.ts(created, 10),
            "decided_at": self.ts(created + timedelta(days=1), 11) if status in ("approved", "rejected") else None})

    def leave(self) -> None:
        rng = self.rng
        T = self.T
        active = [e for e in self.emp.values() if e["status"] == "active"]
        reasons = {"annual": ["Family holiday", "Summer break", "Long weekend", "Travel", "Personal time"],
                   "sick": ["Flu", "Medical appointment", "Recovery"], "parental": ["Parental leave"],
                   "unpaid": ["Personal matter"]}
        self.leave_rows: list[dict[str, Any]] = []
        for person in active:
            hired = date.fromisoformat(person["hire_date"])
            for _ in range(rng.choice([0, 1, 1, 2])):
                start = weekday(T - timedelta(days=rng.randint(20, 330)))
                if start <= hired:
                    continue
                kind = "annual" if rng.random() < 0.82 else "sick"
                days = rng.randint(2, 9) if kind == "annual" else rng.randint(1, 3)
                status = "approved" if rng.random() < 0.95 else "rejected"
                self.leave_rows.append(self._leave(person, kind, start, days, status, rng.choice(reasons[kind]),
                                                   start - timedelta(days=rng.randint(6, 30))))
        veterans = [e for e in active if e["hire_date"] < (T - timedelta(days=200)).isoformat()
                    and e["name"] not in dict(canon.DEMO_USERS)]
        rng.shuffle(veterans)
        # On leave today: six people whose approved leave covers the reference date.
        self.on_leave_today = veterans[:6]
        for i, person in enumerate(self.on_leave_today):
            kind = "sick" if i == 5 else "parental" if i == 4 else "annual"
            start = T - timedelta(days=1 + i)
            while start.weekday() >= 5:
                start -= timedelta(days=1)
            self.leave_rows.append(self._leave(person, kind, start, 6 + i, "approved", rng.choice(reasons[kind]),
                                               start - timedelta(days=12)))
        # Upcoming approved leave.
        for person in veterans[6:16]:
            start = weekday(T + timedelta(days=rng.randint(6, 45)))
            self.leave_rows.append(self._leave(person, "annual", start, rng.randint(2, 8), "approved",
                                               rng.choice(reasons["annual"]), T - timedelta(days=rng.randint(3, 20))))
        # Exactly eight pending requests, spread so each demo approver has something to decide.
        pending_plan = [("engineering", 3), ("sales", 2), ("finance", 1), ("hr", 1), ("procurement", 1)]
        self.pending_leave: list[dict[str, Any]] = []
        used = {p["name"] for p in veterans[:16]}
        for dept, count in pending_plan:
            people = [e for e in self.staff(dept, exclude=tuple(dict(canon.DEMO_USERS))) if e["name"] not in used]
            if dept == "engineering":
                people = [self.emp["Tom Becker"], *people]
            for person in people[:count]:
                used.add(person["name"])
                start = weekday(T + timedelta(days=rng.randint(8, 40)))
                row = self._leave(person, "annual", start, rng.randint(2, 6), "pending",
                                  rng.choice(reasons["annual"]), T - timedelta(days=rng.randint(0, 4)))
                self.pending_leave.append(row)

    def attendance(self) -> None:
        rng = self.rng
        T = self.T
        on_leave: dict[str, set[str]] = defaultdict(set)
        for row in self.leave_rows:
            if row["status"] != "approved":
                continue
            day = date.fromisoformat(row["start_date"])
            end = date.fromisoformat(row["end_date"])
            while day <= end:
                on_leave[row["employee_id"]].add(day.isoformat())
                day += timedelta(days=1)
        rows = self.rows["attendance"]
        for offset in range(90, -1, -1):
            day = T - timedelta(days=offset)
            if day.weekday() >= 5:
                continue
            iso_day = day.isoformat()
            for person in self.active_on(day):
                if iso_day in on_leave[person["id"]]:
                    status, check_in, check_out, hours = "leave", None, None, 0.0
                else:
                    roll = rng.random()
                    if roll < 0.022:
                        status, check_in, check_out, hours = "sick", None, None, 0.0
                    elif roll < 0.034:
                        status, check_in, check_out, hours = "absent", None, None, 0.0
                    else:
                        remote = day.weekday() != 1 and rng.random() < 0.36  # Tuesday is the office anchor day
                        status = "remote" if remote else "present"
                        start_min = 8 * 60 + rng.randint(5, 95)
                        worked = 7.5 + rng.randint(0, 6) * 0.25
                        end_min = start_min + int(worked * 60) + 45
                        check_in = f"{start_min // 60:02d}:{start_min % 60:02d}"
                        check_out = f"{end_min // 60:02d}:{end_min % 60:02d}"
                        hours = worked
                rows.append({"company_id": CID, "employee_id": person["id"], "date": iso_day, "status": status,
                             "check_in": check_in, "check_out": check_out, "hours": hours})

    def payroll(self) -> None:
        """Twelve monthly runs paid on the 27th (simulated administrative records; nothing is paid)."""
        T = self.T
        pay = date(T.year, T.month, 27)
        if pay > T:
            pay = add_months(pay, -1)
        self.payroll_runs: list[dict[str, Any]] = []
        for back in range(11, -1, -1):
            pay_date = add_months(pay, -back)
            run_id = self.nid("pay")
            gross_total = cost_total = net_total = 0.0
            staff = self.active_on(pay_date)
            for person in staff:
                gross = r2(person["salary"] / 12)
                cost = r2(gross * 1.30)
                deductions = r2(gross * 0.31)
                net = r2(gross - deductions)
                gross_total, cost_total, net_total = gross_total + gross, cost_total + cost, net_total + net
                self.add("payslips", {"id": self.nid("psl"), "company_id": CID, "run_id": run_id,
                                      "employee_id": person["id"], "department_id": person["department_id"],
                                      "gross": gross, "employer_cost": cost, "deductions": deductions, "net": net})
            run = self.add("payroll_runs", {
                "id": run_id, "company_id": CID, "period": pay_date.strftime("%Y-%m"),
                "pay_date": pay_date.isoformat(), "status": "completed", "employee_count": len(staff),
                "gross_total": r2(gross_total), "employer_cost_total": r2(cost_total), "net_total": r2(net_total),
                "simulated": 1, "source": "seed", "created_at": self.ts(pay_date, 14)})
            self.payroll_runs.append(run)

    # ------------------------------------------------------------------ suppliers, catalogue, customers
    def partners(self) -> None:
        now = self.ts(self.T - timedelta(days=700), 9)
        for (key, name, country, city, category, supplies, quality, reliability, terms, lead, defect, preferred,
             notes) in canon.SUPPLIERS:
            self.sup[key] = self.add("suppliers", {
                "id": f"sup_{key}", "company_id": CID, "name": name, "country": country, "city": city,
                "category": category, "supplies": supplies, "quality_rating": quality, "reliability": reliability,
                "payment_terms": f"Net {terms}", "payment_terms_days": terms, "lead_time_days": lead,
                "defect_rate": defect, "contact_name": f"{self.rng.choice(canon.FIRST_NAMES)} "
                                                       f"{self.rng.choice(canon.LAST_NAMES)}",
                "contact_email": f"orders@{slug(name.split()[0])}.example", "status": "active",
                "preferred": preferred,
                "contract_end_date": self.d(40).isoformat() if key == "meridian" else None, "notes": notes,
                "source": "seed", "created_at": now})
        for key, sku, name, category, unit, price, keywords in canon.CATALOG:
            self.item[key] = self.add("catalog_items", {
                "id": f"itm_{key}", "company_id": CID, "sku": sku, "name": name, "category": category, "unit": unit,
                "typical_price": price, "keywords": keywords})
        for key, name, country, city, industry, manager, weight in canon.CUSTOMERS:
            self.cus[key] = self.add("customers", {
                "id": f"cus_{key}", "company_id": CID, "name": name, "country": country, "city": city,
                "industry": industry, "segment": "Enterprise" if weight >= 8 else "Mid-market",
                "account_manager_id": self.eid(manager), "status": "active",
                "payment_terms_days": 30 if key == "alpine" else self.rng.choice([30, 30, 45, 60]),
                "notes": "Biggest customer: 140-store sensor rollout; asked for a 7% renewal discount."
                if key == "alpine" else None, "source": "seed", "created_at": now})
            self.cus_weight[self.cus[key]["id"]] = weight

    def _quotation(self, supplier: str, title: str, when: date, lines: list[tuple[str, float, float]], *,
                   delivery: int, terms: int, warranty: int | None, status: str = "received",
                   valid_days: int = 45, notes: str | None = None) -> dict[str, Any]:
        qid = self.nid("quo")
        total = 0.0
        for item_key, quantity, price in lines:
            amount = r2(quantity * price)
            total += amount
            self.add("quotation_lines", {"id": self.nid("qln"), "company_id": CID, "quotation_id": qid,
                                         "item_id": f"itm_{item_key}", "description": self.item[item_key]["name"],
                                         "quantity": float(quantity), "unit_price": float(price), "amount": amount})
        return self.add("quotations", {
            "id": qid, "company_id": CID, "number": self.number("QUO", when), "supplier_id": f"sup_{supplier}",
            "title": title, "date": when.isoformat(), "valid_until": (when + timedelta(days=valid_days)).isoformat(),
            "delivery_days": delivery, "payment_terms": f"Net {terms}", "payment_terms_days": terms,
            "warranty_months": warranty, "status": status, "total": r2(total), "notes": notes, "source": "seed",
            "created_at": self.ts(when, 11)})

    def quotations(self) -> None:
        rng = self.rng
        d = self.d
        # Historic quotations: the PCB sourcing decision and assorted office/IT requests.
        self._quotation("helvetia", "Sensor PCB assembly S3: annual supply", d(-210), [("pcb", 60000, 18.40)],
                        delivery=28, terms=45, warranty=24, status="accepted",
                        notes="Pilot batch defect rate 0.6%. Selected for quality and lead time.")
        self._quotation("baltic", "Sensor PCB assembly S3: annual supply", d(-212), [("pcb", 60000, 16.93)],
                        delivery=42, terms=30, warranty=12, status="rejected",
                        notes="8% cheaper per unit; pilot batch defect rate 3.1%; six-week lead time.")
        history = [("aurum", "chair", 310.0, 9, 30), ("arcadia", "chair", 298.0, 21, 30),
                   ("aurum", "desk", 520.0, 9, 30), ("arcadia", "desk", 495.0, 21, 30),
                   ("vertex", "dock", 139.0, 6, 30), ("lumen", "dock", 131.0, 12, 45),
                   ("vertex", "headset", 89.0, 6, 30), ("lumen", "headset", 84.0, 12, 45),
                   ("kestrel", "server", 4800.0, 14, 14), ("vertex", "server", 4950.0, 9, 30),
                   ("vertex", "phone", 610.0, 6, 30), ("tessera", "phone", 598.0, 10, 30),
                   ("orbis", "packaging", 0.9, 8, 30), ("vertex", "keyboard", 54.0, 6, 30),
                   ("lumen", "keyboard", 51.0, 12, 45), ("aurum", "whiteboard", 145.0, 9, 30)]
        for i in range(31):
            supplier, item, price, delivery, terms = history[i % len(history)]
            when = d(-rng.randint(60, 480))
            quantity = rng.choice([4, 6, 8, 10, 12, 20, 30]) if item != "packaging" else rng.choice([20000, 40000])
            self._quotation(supplier, f"{self.item[item]['name']} x {quantity}", when,
                            [(item, quantity, round(price * rng.uniform(0.97, 1.04), 2))], delivery=delivery,
                            terms=terms, warranty=24, status=rng.choice(["accepted", "expired", "expired",
                                                                         "rejected"]))
        # Three laptop quotations (a week old) and the three latest: monitors.
        self.laptop_quotes = [
            self._quotation("vertex", "Business laptop 14-inch x 10", d(-9), [("laptop", 10, 1180.0)], delivery=6,
                            terms=30, warranty=36),
            self._quotation("tessera", "Business laptop 14-inch x 10", d(-8), [("laptop", 10, 1150.0)], delivery=10,
                            terms=30, warranty=24),
            self._quotation("kestrel", "Business laptop 14-inch x 10", d(-7), [("laptop", 10, 1215.0)], delivery=14,
                            terms=14, warranty=36)]
        self.monitor_quotes = [
            self._quotation("vertex", "27-inch monitor x 20", d(-3), [("monitor", 20, 219.0)], delivery=6, terms=30,
                            warranty=36),
            self._quotation("lumen", "27-inch monitor x 20", d(-2), [("monitor", 20, 205.0)], delivery=12, terms=45,
                            warranty=24),
            self._quotation("aurum", "27-inch monitor x 20", d(-1), [("monitor", 20, 232.0)], delivery=9, terms=30,
                            warranty=36)]

    # ------------------------------------------------------------------ requisitions, purchase orders, deliveries
    def _po(self, supplier: str, title: str, when: date, lines: list[tuple[str | None, str, float, float]], *,
            status: str, dept: str, category: str, creator: str = "Nadia Haddad",
            requisition_id: str | None = None, expected: date | None = None) -> dict[str, Any]:
        pid = self.nid("po")
        net = 0.0
        ratio = {"received": 1.0, "partially_received": 0.5}.get(status, 0.0)
        for item_key, description, quantity, price in lines:
            amount = r2(quantity * price)
            net += amount
            self.add("po_lines", {"id": self.nid("pol"), "company_id": CID, "po_id": pid,
                                  "item_id": f"itm_{item_key}" if item_key else None, "description": description,
                                  "quantity": float(quantity), "unit_price": float(price), "amount": amount,
                                  "received_quantity": float(int(quantity * ratio))})
        net = r2(net)
        lead = self.sup[supplier]["lead_time_days"] or 10
        issued = status in ("issued", "partially_received", "received")
        return self.add("purchase_orders", {
            "id": pid, "company_id": CID, "number": self.number("PO", when), "supplier_id": f"sup_{supplier}",
            "requisition_id": requisition_id, "quotation_id": None, "department_id": self.dep(dept), "title": title,
            "category": category, "order_date": when.isoformat(),
            "expected_date": (expected or when + timedelta(days=lead + 2)).isoformat(), "status": status, "net": net,
            "vat": r2(net * VAT), "total": r2(net * (1 + VAT)),
            "payment_terms": self.sup[supplier]["payment_terms"], "approval_request_id": None,
            "created_by": self.eid(creator), "issued_at": self.ts(when + timedelta(days=1), 10) if issued else None,
            "transmitted_via": None, "notes": None, "source": "seed", "created_at": self.ts(when, 9),
            "updated_at": self.ts(when + timedelta(days=1), 10)})

    def _delivery(self, po: dict[str, Any], expected: date, actual: date | None, *, description: str | None = None,
                  quality_ok: int | None = 1, note: str | None = None) -> dict[str, Any]:
        status = "delivered" if actual else ("in_transit" if expected <= self.T + timedelta(days=3) else "scheduled")
        return self.add("deliveries", {
            "id": self.nid("dlv"), "company_id": CID, "number": self.number("DEL", expected), "po_id": po["id"],
            "supplier_id": po["supplier_id"], "description": description or po["title"],
            "expected_date": expected.isoformat(), "actual_date": actual.isoformat() if actual else None,
            "status": status, "quality_ok": quality_ok if actual else None, "note": note, "source": "seed",
            "created_at": po["created_at"]})

    def _po_template(self, kind: str) -> tuple[str, str, str, str, list[tuple[str | None, str, float, float]]]:
        """(supplier, title, department, category, lines) for a routine purchase."""
        rng = self.rng
        item = self.item
        if kind == "laptops":
            n = rng.choice([4, 6, 8, 10, 12])
            return ("vertex", f"Business laptops x {n}", "operations", "hardware",
                    [("laptop", item["laptop"]["name"], n, rng.choice([1180.0, 1195.0, 1240.0]))])
        if kind == "monitors":
            n = rng.choice([10, 16, 20, 24])
            return (rng.choice(["vertex", "lumen"]), f"27-inch monitors x {n}", "operations", "hardware",
                    [("monitor", item["monitor"]["name"], n, rng.choice([215.0, 219.0, 229.0])),
                     ("dock", item["dock"]["name"], n // 2, 139.0)])
        if kind == "furniture":
            n = rng.choice([6, 8, 12])
            return ("aurum", f"Office chairs and desks x {n}", "operations", "office",
                    [("chair", item["chair"]["name"], n, 310.0), ("desk", item["desk"]["name"], n, 520.0)])
        if kind == "packaging":
            n = rng.choice([20000, 30000, 40000])
            return ("orbis", f"Sensor retail packaging x {n:,}", "operations", "components",
                    [("packaging", item["packaging"]["name"], n, 0.9)])
        if kind == "gateways":
            n = rng.choice([300, 400, 600])
            return ("helvetia", f"IoT gateway modules x {n}", "engineering", "components",
                    [("gateway", item["gateway"]["name"], n, 64.0)])
        if kind == "testing":
            return ("polaris", "Sensor certification testing", "engineering", "professional_services",
                    [(None, "Certification test campaign", 1, float(rng.choice([12500, 16800, 21400])))])
        if kind == "security":
            return ("sentinel", "Security assessment", "operations", "professional_services",
                    [(None, "Penetration test and report", 1, float(rng.choice([18500, 24000, 28500])))])
        if kind == "marketing":
            return ("mistral", "Trade-fair materials", "sales", "marketing",
                    [(None, "Stand graphics and brochures", 1, float(rng.choice([4200, 7600, 11800])))])
        if kind == "training":
            return ("cobalt", "Technical training programme", "hr", "training",
                    [(None, "Training days", rng.choice([4, 6, 8]), 950.0)])
        if kind == "servers":
            n = rng.choice([2, 3, 4])
            return ("kestrel", f"Rack servers x {n}", "engineering", "hardware",
                    [("server", item["server"]["name"], n, 4800.0)])
        n = rng.choice([8, 12, 16])
        return ("meridian", f"Alpine rollout freight: {n} store shipments", "sales", "logistics",
                [(None, "Store shipment", n, float(rng.choice([980, 1150, 1320])))])

    def purchasing(self) -> None:
        rng = self.rng
        T = self.T
        d = self.d
        self.pos: list[dict[str, Any]] = []
        kinds = ["laptops", "monitors", "furniture", "packaging", "gateways", "testing", "security", "marketing",
                 "training", "servers", "freight", "freight", "packaging", "monitors"]
        # Routine purchases older than the current quarter, about three a month.
        first = add_months(month_start(T), -17)
        month = first
        index = 0
        while month < self.qstart:
            for slot in range(3):
                when = weekday(month + timedelta(days=4 + slot * 9 + rng.randint(0, 3)))
                supplier, title, dept, category, lines = self._po_template(kinds[index % len(kinds)])
                index += 1
                age = (T - when).days
                roll = rng.random()
                if age > 75:
                    status = "received" if roll < 0.86 else "cancelled" if roll < 0.92 else "rejected"
                elif age > 35:
                    status = "received" if roll < 0.6 else "partially_received"
                else:
                    status = "issued"
                self.pos.append(self._po(supplier, title, when, lines, status=status, dept=dept, category=category,
                                         creator=rng.choice(["Nadia Haddad", "Stefan Novak", "Giulia Fontana"])))
            month = add_months(month, 1)
        # A quarterly cloud capacity reservation on the first day of every quarter.
        for back in range(5, 0, -1):
            year, quarter = shift_quarter(self.qy, self.qn, -back)
            when = quarter_start(year, quarter)
            if when >= first:
                self.pos.append(self._po("nordlicht", f"Reserved cloud capacity Q{quarter} {year}", when,
                                         [(None, "Reserved compute and storage, quarter", 1, 45000.0)],
                                         status="received", dept="engineering", category="cloud",
                                         creator="Stefan Novak"))
        # Current quarter so far: a light base of routine orders.
        base: list[dict[str, Any]] = [self._po(
            "nordlicht", f"Reserved cloud capacity Q{self.qn} {self.qy}", self.qstart,
            [(None, "Reserved compute and storage, quarter", 1, 45000.0)], status="received" if self.elapsed > 20
            else "issued", dept="engineering", category="cloud", creator="Stefan Novak")]
        for slot in range(max(0, self.elapsed // 13)):
            when = weekday(self.qstart + timedelta(days=5 + slot * 12))
            if when >= T - timedelta(days=2):
                break
            supplier, title, dept, category, lines = self._po_template(
                ["monitors", "freight", "marketing", "training", "furniture", "testing"][slot % 6])
            age = (T - when).days
            status = "received" if age > 30 else "partially_received" if age > 18 else "issued"
            base.append(self._po(supplier, title, when, lines, status=status, dept=dept, category=category,
                                 creator=rng.choice(["Nadia Haddad", "Stefan Novak"])))
        self.pos += base
        # Open items the demo users can act on.
        self.pending_pos = [
            self._po("vertex", "Business laptops x 15 for the Lisbon office", d(-3),
                     [("laptop", self.item["laptop"]["name"], 15, 1180.0)], status="pending_approval",
                     dept="operations", category="hardware", creator="Nadia Haddad"),
            self._po("aurum", "Lisbon office chairs and desks x 12", d(-2),
                     [("chair", self.item["chair"]["name"], 12, 310.0), ("desk", self.item["desk"]["name"], 12, 520.0)],
                     status="pending_approval", dept="operations", category="office", creator="Stefan Novak"),
            self._po("orbis", "Sensor retail packaging x 40,000", d(-2),
                     [("packaging", self.item["packaging"]["name"], 40000, 0.9)], status="pending_approval",
                     dept="operations", category="components", creator="Nadia Haddad"),
            self._po("helvetia", "Sensor PCB assemblies x 12,000 (Project Alpha)", d(-4),
                     [("pcb", self.item["pcb"]["name"], 12000, 18.4)], status="pending_approval", dept="engineering",
                     category="components", creator="Nadia Haddad"),
            self._po("sentinel", "ISO 27001 penetration test", d(-1),
                     [(None, "Penetration test and report", 1, 28500.0)], status="pending_approval",
                     dept="operations", category="professional_services", creator="Giulia Fontana")]
        self.approved_pos = [
            self._po("lumen", "Wireless headsets x 30", d(-5), [("headset", self.item["headset"]["name"], 30, 89.0)],
                     status="approved", dept="sales", category="hardware", creator="Stefan Novak"),
            self._po("cobalt", "Compliance training programme", d(-6), [(None, "Training days", 7, 950.0)],
                     status="approved", dept="hr", category="training", creator="Giulia Fontana")]
        self.draft_pos = [
            self._po("vertex", "USB-C docking stations x 20", d(-1), [("dock", self.item["dock"]["name"], 20, 139.0)],
                     status="draft", dept="engineering", category="hardware", creator="Stefan Novak"),
            self._po("mistral", "Customer event materials", d(-1), [(None, "Event materials", 1, 5400.0)],
                     status="draft", dept="sales", category="marketing", creator="Nadia Haddad"),
            self._po("fjordline", "Nordic freight trial", d(0), [(None, "Trial shipments", 6, 890.0)],
                     status="draft", dept="operations", category="logistics", creator="Stefan Novak")]
        # The Lisbon furniture order whose invoice is overdue and whose second delivery is late, and the Meridian
        # freight order whose shipments are overdue right now.
        self.arcadia_po = self._po("arcadia", "Lisbon office fit-out furniture", d(-52),
                                   [(None, "Workstations and meeting-room furniture", 1, 38600.0)],
                                   status="partially_received", dept="operations", category="office",
                                   creator="Giulia Fontana", expected=d(-30))
        self.meridian_po = self._po("meridian", "Alpine rollout freight: 10 store shipments", d(-34),
                                    [(None, "Store shipment", 10, 1150.0)], status="issued", dept="sales",
                                    category="logistics", creator="Nadia Haddad", expected=d(-20))
        self.pos += self.pending_pos + self.approved_pos + self.draft_pos + [self.arcadia_po, self.meridian_po]
        # One Helvetia order sized so that committed spend this quarter is 12% above the same days of the
        # previous quarter (every order above is taken into account).
        py, pq = shift_quarter(self.qy, self.qn, -1)
        prev_start = quarter_start(py, pq)
        prev_end = prev_start + timedelta(days=self.elapsed)

        def spend(start: date, end: date) -> float:
            return sum(po["net"] for po in self.pos if po["status"] in SPEND_STATUSES
                       and start.isoformat() <= po["order_date"] <= end.isoformat())

        previous = spend(prev_start, prev_end)
        top_up = r2(previous * 1.12 - spend(self.qstart, T))
        when = min(T, weekday(self.qstart + timedelta(days=self.elapsed // 2)))
        if top_up >= 2000:
            quantity = max(100, int(top_up // 18.4))
            remainder = r2(top_up - quantity * 18.4)
            pcb_lines: list[tuple[str | None, str, float, float]] = [
                ("pcb", self.item["pcb"]["name"], quantity, 18.4)]
            if remainder > 0:
                pcb_lines.append((None, "Tooling and freight surcharge", 1, remainder))
            self.pos.append(self._po("helvetia", f"Sensor PCB assemblies x {quantity:,}", when, pcb_lines,
                                     status="received" if (T - when).days > 30 else "issued", dept="engineering",
                                     category="components", creator="Nadia Haddad"))
        else:  # the routine orders already exceed the target: scale them down
            routine = sum(po["net"] for po in base if po["status"] in SPEND_STATUSES)
            other = spend(self.qstart, T) - routine
            if routine > 0 and previous * 1.12 > other:
                factor = (previous * 1.12 - other) / routine
                for po in base:
                    scale_po(self, po, factor)
        self.pos.sort(key=lambda po: po["order_date"])
        self._deliveries()
        self._requisitions()

    def _deliveries(self) -> None:
        rng = self.rng
        T = self.T
        services = ("professional_services", "training", "cloud", "marketing")
        for po in self.pos:
            if po["status"] not in ("issued", "partially_received", "received") or po["category"] in services:
                continue
            if po is self.arcadia_po:
                self._delivery(po, self.d(-30), self.d(-27), description="Fit-out furniture, first delivery")
                self._delivery(po, self.d(-12), None, description="Fit-out furniture, second delivery",
                               note="Supplier reports a production delay.")
                continue
            if po is self.meridian_po:
                for n, offset in enumerate((-20, -15, -9, -4)):
                    self._delivery(po, self.d(offset), None, description=f"Alpine store batch {n + 7} shipment",
                                   note="Late: Meridian missed the delivery window.")
                continue
            expected = date.fromisoformat(po["expected_date"])
            supplier = po["supplier_id"]
            done = po["status"] in ("received", "partially_received")
            if supplier == "sup_meridian":
                for n in range(2):
                    due = expected + timedelta(days=n * 6)
                    late = rng.randint(5, 19)
                    arrived = po["status"] == "received" or (po["status"] == "partially_received" and n == 0)
                    actual = min(T, due + timedelta(days=late)) if arrived else None
                    self._delivery(po, due, actual, description=f"{po['title']}: batch {n + 1}",
                                   note="Delivered late." if actual else "Late: carrier capacity problem."
                                   if due < T else None)
                continue
            slip = rng.choice([-2, -1, 0, 0, 0, 1, 1, 2]) + (rng.randint(3, 8) if rng.random() < 0.07 else 0)
            actual = min(T, expected + timedelta(days=slip)) if done else None
            self._delivery(po, expected, actual, quality_ok=1)
            if po["status"] == "partially_received":
                later = max(expected + timedelta(days=14), T + timedelta(days=rng.randint(4, 18)))
                self._delivery(po, later, None, description=f"{po['title']}: remainder")

    def _requisition(self, requester: str, title: str, when: date, lines: list[tuple[str, float]], status: str,
                     *, po: dict[str, Any] | None = None, justification: str = "") -> dict[str, Any]:
        rid = self.nid("req")
        person = self.emp[requester]
        total = 0.0
        for item_key, quantity in lines:
            price = self.item[item_key]["typical_price"]
            amount = r2(quantity * price)
            total += amount
            self.add("requisition_lines", {"id": self.nid("rql"), "company_id": CID, "requisition_id": rid,
                                           "item_id": f"itm_{item_key}", "description": self.item[item_key]["name"],
                                           "quantity": float(quantity), "unit_price": price, "amount": amount})
        return self.add("purchase_requisitions", {
            "id": rid, "company_id": CID, "number": self.number("PR", when), "requester_id": person["id"],
            "department_id": person["department_id"], "title": title, "justification": justification,
            "needed_by": (when + timedelta(days=21)).isoformat(), "status": status, "total": r2(total),
            "approval_request_id": None, "po_id": po["id"] if po else None, "source": "seed",
            "created_at": self.ts(when, 10), "submitted_at": self.ts(when, 10) if status != "draft" else None,
            "updated_at": self.ts(when + timedelta(days=1), 10)})

    def _requisitions(self) -> None:
        rng = self.rng
        T = self.T
        everyone = [e for e in self.emp.values() if e["status"] == "active"]
        options = [("monitor", [2, 4, 6]), ("laptop", [1, 2, 3]), ("dock", [2, 4, 8]), ("chair", [1, 2, 4]),
                   ("desk", [1, 2]), ("headset", [2, 5, 10]), ("keyboard", [3, 6]), ("phone", [1, 2]),
                   ("whiteboard", [1, 2])]
        self.requisitions: list[dict[str, Any]] = []
        for i in range(37):
            person = rng.choice(everyone)
            item_key, quantities = options[i % len(options)]
            quantity = rng.choice(quantities)
            when = weekday(T - timedelta(days=rng.randint(12, 420)))
            if when.isoformat() <= person["hire_date"]:
                when = weekday(date.fromisoformat(person["hire_date"]) + timedelta(days=20))
            roll = rng.random()
            status = "converted" if roll < 0.62 else "approved" if roll < 0.74 else "rejected" if roll < 0.86 \
                else "cancelled"
            if (T - when).days < 25 and status == "converted":
                status = "approved"
            self.requisitions.append(self._requisition(
                person["name"], f"{self.item[item_key]['name']} x {quantity}", when, [(item_key, quantity)], status,
                justification=rng.choice(["Replacement for worn equipment", "New joiner setup", "Team growth",
                                          "Meeting room upgrade", "Field work"])))
        self.requisitions.append(self._requisition("Tom Becker", "Wireless headset x 1", self.d(-16),
                                                   [("headset", 1)], "approved", justification="Remote calls"))
        ops = self.staff("operations", exclude=tuple(dict(canon.DEMO_USERS)))[0]
        sales = self.staff("sales", exclude=tuple(dict(canon.DEMO_USERS)))[0]
        self.pending_reqs = [
            self._requisition("Tom Becker", "27-inch monitor x 6 for the platform team", self.d(-2),
                              [("monitor", 6)], "pending_approval", justification="Second screens for new joiners"),
            self._requisition(sales["name"], "Business laptop 14-inch x 4 (trade-fair demo kits)", self.d(-3),
                              [("laptop", 4)], "pending_approval", justification="Demo kits for the spring fairs"),
            self._requisition(ops["name"], "Height-adjustable desk x 8 for the warehouse office", self.d(-1),
                              [("desk", 8)], "pending_approval", justification="Ergonomic workplace assessment")]
        self.rejected_reqs = [
            self._requisition(self.staff("engineering", exclude=tuple(dict(canon.DEMO_USERS)))[2]["name"],
                              "Smartphone x 2", self.d(-8), [("phone", 2)], "rejected",
                              justification="Test devices"),
            self._requisition(sales["name"], "Whiteboard 180x120 x 8", self.d(-10), [("whiteboard", 8)], "rejected",
                              justification="Sales war room")]
        self.draft_reqs = [
            self._requisition("Stefan Novak", "USB-C docking station x 3", self.d(-1), [("dock", 3)], "draft"),
            self._requisition(self.staff("finance", exclude=tuple(dict(canon.DEMO_USERS)))[0]["name"],
                              "Ergonomic office chair x 2", self.d(0), [("chair", 2)], "draft")]

    # ------------------------------------------------------------------ receivables
    def _invoice(self, kind: str, number: str, counterparty: dict[str, Any], issue: date, terms: int, net: float,
                 *, category: str, dept: str, description: str, po: dict[str, Any] | None = None,
                 total: float | None = None) -> dict[str, Any]:
        if total is not None:
            net = r2(total / (1 + VAT))
            vat = r2(total - net)
        else:
            net = r2(net)
            vat = r2(net * VAT)
            total = r2(net + vat)
        iid = self.nid("inv")
        self.add("invoice_lines", {"id": self.nid("inl"), "company_id": CID, "invoice_id": iid,
                                   "description": description, "quantity": 1.0, "unit_price": net, "amount": net})
        return self.add("invoices", {
            "id": iid, "company_id": CID, "type": kind, "number": number,
            "customer_id": counterparty["id"] if kind == "AR" else None,
            "supplier_id": counterparty["id"] if kind == "AP" else None, "counterparty": counterparty["name"],
            "issue_date": issue.isoformat(), "due_date": (issue + timedelta(days=terms)).isoformat(), "net": net,
            "vat": vat, "total": total, "paid_amount": 0.0, "status": "sent", "po_id": po["id"] if po else None,
            "department_id": self.dep(dept), "category": category, "description": description,
            "payment_terms": f"Net {terms}", "document_id": None, "created_by": None, "source": "seed",
            "created_at": self.ts(issue, 9), "updated_at": self.ts(issue, 9)})

    def _pay(self, invoice: dict[str, Any], when: date, amount: float | None = None) -> None:
        amount = r2(invoice["total"] if amount is None else amount)
        invoice["paid_amount"] = r2(invoice["paid_amount"] + amount)
        invoice["status"] = "paid" if invoice["paid_amount"] >= invoice["total"] - 0.005 else "partially_paid"
        invoice["updated_at"] = self.ts(when, 15)
        self.add("payments", {
            "id": self.nid("pmt"), "company_id": CID, "invoice_id": invoice["id"], "date": when.isoformat(),
            "amount": amount, "direction": "in" if invoice["type"] == "AR" else "out", "method": "bank_transfer",
            "reference": f"{'RCPT' if invoice['type'] == 'AR' else 'PAY'}-{self.ids['pmt']:05d}",
            "approval_request_id": None, "created_by": None, "source": "seed", "created_at": self.ts(when, 15)})

    def receivables(self) -> None:
        rng = self.rng
        T = self.T
        self.ar: list[dict[str, Any]] = []
        others = [c for key, c in self.cus.items() if key != "alpine"]
        descriptions = {
            "saas": ["Occupancy platform subscription", "Energy analytics subscription", "Platform licence renewal"],
            "hardware_sales": ["Sensor hardware shipment", "Sensor hub delivery", "Gateway and sensor bundle"],
            "services": ["Installation services", "Site survey and commissioning", "Integration services"]}
        first = add_months(month_start(T), -17)
        overdue_left = 8
        for k in range(18):
            start = add_months(first, k)
            end = min(month_end(start), T)
            fraction = (end - start).days + 1
            full = month_end(start).day
            target = 1_560_000 * (1.012 ** k) * rng.uniform(0.95, 1.06) * fraction / full
            count = max(1, round(12 * fraction / full))
            alpine_count = 2 if count >= 6 else 1 if count >= 3 else 0
            picks = rng.sample(others, min(len(others), max(1, count - alpine_count)))
            weights = [self.cus_weight[c["id"]] * rng.uniform(0.7, 1.3) for c in picks]
            plan = [(self.cus["alpine"], target * 0.18 / alpine_count) for _ in range(alpine_count)]
            share = target * (0.82 if alpine_count else 1.0)
            plan += [(c, share * w / sum(weights)) for c, w in zip(picks, weights, strict=True)]
            rng.shuffle(plan)
            for i, (customer, net) in enumerate(plan):
                issue = start + timedelta(days=min(fraction - 1, (fraction * (i + 1)) // (len(plan) + 1)))
                category = rng.choices(["saas", "hardware_sales", "services"], [45, 40, 15])[0]
                invoice = self._invoice("AR", self.number("INV", issue), customer, issue,
                                        customer["payment_terms_days"], round(net, -1), category=category,
                                        dept="sales", description=rng.choice(descriptions[category]))
                due = date.fromisoformat(invoice["due_date"])
                is_alpine = customer["id"] == "cus_alpine"
                if due < T:
                    late_ok = (not is_alpine and overdue_left and (T - due).days <= 45 and rng.random() < 0.3)
                    if late_ok:
                        overdue_left -= 1
                        if overdue_left % 4 == 0:
                            self._pay(invoice, min(T, due + timedelta(days=2)), r2(invoice["total"] * 0.4))
                    else:
                        paid_on = min(T, max(issue + timedelta(days=3), due + timedelta(days=rng.randint(-9, 4))))
                        if is_alpine:
                            paid_on = min(paid_on, due)
                        self._pay(invoice, paid_on)
                elif rng.random() < 0.22 and issue + timedelta(days=12) <= T:
                    self._pay(invoice, issue + timedelta(days=rng.randint(6, 12)))
                self.ar.append(invoice)
        # Alpine Retail Group: EUR 184,000 more than 60 days overdue (three rollout invoices).
        for total, issued in ((78000.0, -125), (61500.0, -112), (44500.0, -96)):
            issue = self.d(issued)
            self.ar.append(self._invoice("AR", self.number("INV", issue), self.cus["alpine"], issue, 30, 0,
                                         category="hardware_sales", dept="sales", total=total,
                                         description="Store rollout batch: sensors and installation"))
        self.ar.sort(key=lambda inv: (inv["issue_date"], inv["id"]))
        for key in [k for k in self.numbers if k.startswith("INV-")]:
            del self.numbers[key]
        for invoice in self.ar:  # number in date order, as a real invoice run would
            invoice["number"] = self.number("INV", date.fromisoformat(invoice["issue_date"]))

    # ------------------------------------------------------------------ expenses
    def expenses(self) -> None:
        rng = self.rng
        T = self.T
        self.exp: list[dict[str, Any]] = []
        by_dept = {"engineering": ["travel", "software", "training", "meals", "office"],
                   "sales": ["travel", "meals", "marketing", "travel", "software"],
                   "operations": ["travel", "office", "training", "meals"],
                   "finance": ["software", "training", "travel", "office"],
                   "hr": ["recruitment", "training", "travel", "recruitment"],
                   "procurement": ["travel", "training", "software", "office"]}
        ranges = {"travel": (60, 880), "meals": (15, 140), "software": (20, 320), "training": (150, 1250),
                  "office": (10, 160), "marketing": (120, 2400), "recruitment": (150, 900)}
        weights = {"engineering": 30, "sales": 34, "operations": 14, "finance": 6, "hr": 9, "procurement": 7}
        depts = list(weights)
        start = add_months(month_start(T), -17)
        span = (T - start).days
        for _ in range(440):
            dept = rng.choices(depts, [weights[x] for x in depts])[0]
            when = start + timedelta(days=rng.randint(0, span))
            people = [e for e in self.by_dept[dept] if e["hire_date"] < when.isoformat()]
            if not people:
                continue
            person = rng.choice(people)
            category = rng.choice(by_dept[dept])
            low, high = ranges[category]
            amount = float(round(rng.uniform(low, high), 2))
            age = (T - when).days
            roll = rng.random()
            if age > 30:
                status = "reimbursed" if roll < 0.93 else "rejected" if roll < 0.97 else "approved"
            elif age > 7:
                status = "reimbursed" if roll < 0.5 else "approved"
            else:
                status = "approved" if amount <= 500 else "reimbursed"
            if category == "recruitment" and when >= self.qstart:
                status = "approved" if status == "rejected" else status
            self.exp.append(self._expense(person, category, when, amount, status,
                                          rng.choice(canon.EXPENSE_MERCHANTS[category])))
        # Waiting for a decision: six expenses above the auto-approval limit.
        javier_team = self.staff("sales", exclude=tuple(dict(canon.DEMO_USERS)))
        eng_team = self.staff("engineering", exclude=tuple(dict(canon.DEMO_USERS)))
        self.pending_exp = [
            self._expense(self.emp["Tom Becker"], "travel", self.d(-3), 640.0, "submitted",
                          "Rail and hotel: Turin platform workshop"),
            self._expense(eng_team[0], "training", self.d(-2), 1180.0, "submitted", "Cloud architecture course"),
            self._expense(javier_team[0], "travel", self.d(-4), 912.5, "submitted", "Customer visit Innsbruck"),
            self._expense(javier_team[1], "marketing", self.d(-2), 6200.0, "submitted",
                          "Trade-fair stand deposit"),
            self._expense(self.staff("finance", exclude=tuple(dict(canon.DEMO_USERS)))[1], "training", self.d(-5),
                          760.0, "submitted", "IFRS update seminar"),
            self._expense(self.staff("hr", exclude=tuple(dict(canon.DEMO_USERS)))[0], "recruitment", self.d(-1),
                          845.0, "submitted", "Job board listings: Lisbon roles")]
        self.exp += self.pending_exp
        self.rejected_exp = [
            self._expense(javier_team[2], "meals", self.d(-9), 890.0, "rejected", "Team dinner after the trade fair"),
            self._expense(eng_team[1], "software", self.d(-12), 1450.0, "rejected", "Annual licence: diagramming tool")]
        self.exp += self.rejected_exp

    def _expense(self, person: dict[str, Any], category: str, when: date, amount: float, status: str,
                 merchant: str) -> dict[str, Any]:
        return self.add("expenses", {
            "id": self.nid("exp"), "company_id": CID, "number": self.number("EXP", when),
            "employee_id": person["id"], "department_id": person["department_id"], "category": category,
            "description": merchant, "merchant": merchant, "date": when.isoformat(), "amount": r2(amount),
            "status": status, "approval_request_id": None, "project_id": None, "document_id": None,
            "source": "seed", "created_at": self.ts(when, 17),
            "updated_at": self.ts(min(self.T, when + timedelta(days=2)), 9)})

    # ------------------------------------------------------------------ payables
    def payables(self) -> None:
        rng = self.rng
        T = self.T
        self.ap: list[dict[str, Any]] = []
        scaled: list[dict[str, Any]] = []
        keep_open: set[str] = set()
        counters: dict[str, int] = defaultdict(lambda: rng.randint(20000, 60000))

        def bill(supplier: str, issue: date, net: float, category: str, dept: str, description: str, *,
                 po: dict[str, Any] | None = None, scale: bool = False) -> dict[str, Any]:
            counters[supplier] += rng.randint(3, 40)
            row = self.sup[supplier]
            invoice = self._invoice("AP", f"{supplier[:3].upper()}-{counters[supplier]}", row, issue,
                                    row["payment_terms_days"], net, category=category, dept=dept,
                                    description=description, po=po)
            self.ap.append(invoice)
            if scale:
                scaled.append(invoice)
            return invoice

        # (a) invoices for delivered purchase orders
        for po in self.pos:
            if po["status"] not in ("received", "partially_received"):
                continue
            issue = min(T, date.fromisoformat(po["expected_date"]) + timedelta(days=rng.randint(1, 5)))
            net = po["net"] if po["status"] == "received" else r2(po["net"] * 0.5)
            invoice = bill(po["supplier_id"][4:], issue, net, po["category"], po["department_id"][4:],
                           f"Invoice for {po['number']}: {po['title']}", po=po)
            if po is self.arcadia_po:
                invoice["issue_date"] = self.d(-39).isoformat()
                invoice["due_date"] = self.d(-9).isoformat()
                keep_open.add(invoice["id"])
        # (b) recurring supplier invoices without a purchase order (scaled below to hit the margin)
        first = add_months(month_start(T), -17)
        for k in range(18):
            start = add_months(first, k)

            def on(day: int, start: date = start) -> date | None:
                when = start + timedelta(days=day - 1)
                return when if when <= T else None

            plan = [("helvetia", 6, 185000, "components", "operations", "PCB call-off under the supply agreement"),
                    ("helvetia", 20, 185000, "components", "operations", "PCB call-off under the supply agreement"),
                    ("nordlicht", 3, 62000, "cloud", "engineering", "Cloud hosting, monthly usage"),
                    ("meridian", 16, 96000, "logistics", "operations", "Freight and warehousing"),
                    ("quercus", 2, 21000, "facilities", "operations", "Facility services, Turin HQ")]
            if k % 2 == 0:
                plan.append(("fjordline", 12, 18000, "logistics", "operations", "Nordic freight forwarding"))
                plan.append(("mistral", 18, 9000, "marketing", "sales", "Marketing collateral"))
            if k % 3 == 1:
                plan.append(("cobalt", 10, 7000, "training", "hr", "Training programme"))
                plan.append(("polaris", 22, 15000, "professional_services", "engineering", "Certification testing"))
            for supplier, day, base, category, dept, description in plan:
                when = on(day)
                if when is not None:
                    bill(supplier, when, base * rng.uniform(0.9, 1.1), category, dept, description, scale=True)
            # Castellan agency fees: every other month before this quarter (exact amounts, not scaled).
            when = on(14)
            if k % 2 == 1 and when is not None and when < self.qstart:
                bill("castellan", when, float(rng.choice([14500, 16800, 18200])), "recruitment", "hr",
                     "Recruitment agency fee")
        bill("sentinel", self.d(-140), 24000.0, "professional_services", "operations", "ISO 27001 gap analysis")
        # Meridian: three invoices on hold (overdue) and one not yet due.
        for issued in (-58, -47, -39):
            keep_open.add(bill("meridian", self.d(issued), 41000 * rng.uniform(0.9, 1.1), "logistics", "operations",
                               "Freight: Alpine rollout shipments (on hold: delivery dispute)", scale=True)["id"])
        bill("meridian", self.d(-11), 39500.0, "logistics", "operations", "Freight: Alpine rollout shipments")
        keep_open.add(bill("polaris", self.d(-35), 13800.0, "professional_services", "engineering",
                           "Certification testing: sensor hub")["id"])
        # (c) Castellan fees this quarter: sized so recruitment spend is 12% over the HR recruitment budget.
        self.recruitment_budget = 60000.0
        spent = sum(e["amount"] for e in self.exp if e["category"] == "recruitment"
                    and e["status"] in ("approved", "reimbursed") and e["date"] >= self.qstart.isoformat())
        remaining = r2(self.recruitment_budget * 1.12 - spent)
        parts = [r2(remaining * 0.4), r2(remaining * 0.35)]
        parts.append(r2(remaining - sum(parts)))
        for i, net in enumerate(parts):
            when = min(T, self.qstart + timedelta(days=(self.elapsed * (i + 1)) // 4))
            bill("castellan", when, net, "recruitment", "hr", "Recruitment agency fee: Lisbon hires")
        # Scale the recurring invoices so that costs over the last 12 months are 92% of revenue (8% net margin).
        window = (T - timedelta(days=364)).isoformat()
        revenue = sum(inv["net"] for inv in self.ar if inv["issue_date"] >= window)
        payroll = sum(run["employer_cost_total"] for run in self.payroll_runs if run["pay_date"] >= window)
        expenses = sum(e["amount"] for e in self.exp if e["status"] in ("approved", "reimbursed")
                       and e["date"] >= window)
        scaled_ids = {inv["id"] for inv in scaled}
        fixed = sum(inv["net"] for inv in self.ap if inv["id"] not in scaled_ids and inv["issue_date"] >= window)
        base = sum(inv["net"] for inv in scaled if inv["issue_date"] >= window)
        factor = max(0.2, (revenue * 0.92 - payroll - expenses - fixed) / base) if base else 1.0
        lines = {line["invoice_id"]: line for line in self.rows["invoice_lines"]}
        for invoice in scaled:
            net = float(round(invoice["net"] * factor, -1))
            invoice["net"], invoice["vat"] = net, r2(net * VAT)
            invoice["total"] = r2(net + invoice["vat"])
            lines[invoice["id"]]["unit_price"] = lines[invoice["id"]]["amount"] = net
        # Settle everything that is past due except the five invoices Finance still has to pay.
        for invoice in self.ap:
            due = date.fromisoformat(invoice["due_date"])
            issue = date.fromisoformat(invoice["issue_date"])
            if due < T and invoice["id"] not in keep_open:
                self._pay(invoice, max(issue, due - timedelta(days=rng.randint(0, 5))))
        self.ap.sort(key=lambda inv: (inv["issue_date"], inv["number"]))

    # ------------------------------------------------------------------ budgets
    def actuals(self) -> dict[tuple[str, str, int, int], float]:
        """Spend by (department, category, year, quarter): supplier invoices plus approved expenses."""
        out: dict[tuple[str, str, int, int], float] = defaultdict(float)
        for invoice in self.ap:
            day = date.fromisoformat(invoice["issue_date"])
            out[(invoice["department_id"], invoice["category"], day.year, quarter_of(day))] += invoice["net"]
        for expense in self.exp:
            if expense["status"] in ("approved", "reimbursed"):
                day = date.fromisoformat(expense["date"])
                out[(expense["department_id"], expense["category"], day.year, quarter_of(day))] += expense["amount"]
        return out

    def budgets(self) -> None:
        rng = self.rng
        T = self.T
        actuals = self.actuals()
        lines = sorted({(dept, category) for dept, category, _, _ in actuals})
        complete = [shift_quarter(self.qy, self.qn, -back) for back in range(1, 5)]
        now = self.ts(date(T.year, 1, 5), 9)
        for dept, category in lines:
            known = [actuals.get((dept, category, y, q), 0.0) for y, q in complete]
            known = [v for v in known if v > 0]
            every = [v for (d, c, _, _), v in actuals.items() if d == dept and c == category]
            typical = sum(known) / len(known) if known else max(every) * 1.2
            for year in (T.year - 1, T.year):
                for quarter in (1, 2, 3, 4):
                    actual = actuals.get((dept, category, year, quarter), 0.0)
                    is_current = (year, quarter) == (self.qy, self.qn)
                    past = quarter_start(year, quarter) < self.qstart
                    if dept == "dep_hr" and category == "recruitment" and is_current:
                        amount = self.recruitment_budget
                    elif past and actual > 0 and (year, quarter) in complete:
                        amount = actual * rng.uniform(0.94, 1.16)
                    else:
                        amount = typical * rng.uniform(1.0, 1.1)
                    amount = float(max(500, round(amount / 500) * 500)) if not (
                        dept == "dep_hr" and category == "recruitment" and is_current) else amount
                    self.add("budgets", {
                        "id": self.nid("bud"), "company_id": CID, "department_id": dept, "category": category,
                        "fiscal_year": year, "quarter": quarter, "amount": amount, "notes": None, "source": "seed",
                        "created_by": self.eid("Jonas Keller"), "created_at": now, "updated_at": now})

    # ------------------------------------------------------------------ ledger
    def _journal(self, when: str, lines: list[ledger.Line], memo: str, source_type: str, source_id: str,
                 dept: str | None) -> None:
        journal = self.nid("jrn")
        rows = self.rows["ledger_entries"]
        for account, debit, credit in lines:
            rows.append({"company_id": CID, "journal_id": journal, "date": when, "account_code": account,
                         "debit": debit, "credit": credit, "memo": memo, "source_type": source_type,
                         "source_id": source_id, "department_id": dept, "source": "seed",
                         "created_at": f"{when}T09:00:00Z"})

    def ledger(self) -> None:
        invoices = {inv["id"]: inv for inv in self.ar + self.ap}
        for invoice in invoices.values():
            self._journal(invoice["issue_date"], ledger.invoice_lines(invoice),
                          f"{invoice['type']} invoice {invoice['number']} {invoice['counterparty']}", "invoice",
                          invoice["id"], invoice["department_id"])
        for payment in self.rows["payments"]:
            invoice = invoices[payment["invoice_id"]]
            self._journal(payment["date"], ledger.payment_lines(invoice["type"], payment["amount"]),
                          f"Payment {payment['reference']} for {invoice['number']}", "payment", payment["id"],
                          invoice["department_id"])
        for expense in self.exp:
            if expense["status"] in ("approved", "reimbursed"):
                self._journal(expense["date"], ledger.expense_lines(expense["category"], expense["amount"]),
                              f"Expense {expense['number']}", "expense", expense["id"], expense["department_id"])
            if expense["status"] == "reimbursed":
                self._journal(expense["updated_at"][:10], ledger.reimbursement_lines(expense["amount"]),
                              f"Reimbursement {expense['number']}", "reimbursement", expense["id"],
                              expense["department_id"])
        by_run: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, 0.0]))
        for slip in self.rows["payslips"]:
            totals = by_run[slip["run_id"]][slip["department_id"]]
            totals[0] += slip["gross"]
            totals[1] += slip["employer_cost"]
            totals[2] += slip["net"]
        for run in self.payroll_runs:
            for dept, (gross, cost, net) in sorted(by_run[run["id"]].items()):
                self._journal(run["pay_date"], ledger.payroll_lines(gross, cost, net),
                              f"Payroll {run['period']} (simulated)", "payroll", run["id"], dept)


def scale_po(seeder: Seeder, po: dict[str, Any], factor: float) -> None:
    """Scale a purchase order's line prices (used when the current-quarter base overshoots the target)."""
    net = 0.0
    for line in seeder.rows["po_lines"]:
        if line["po_id"] == po["id"]:
            line["unit_price"] = round(line["unit_price"] * factor, 2)
            line["amount"] = r2(line["quantity"] * line["unit_price"])
            net += line["amount"]
    po["net"] = r2(net)
    po["vat"] = r2(net * VAT)
    po["total"] = r2(net * (1 + VAT))


def policy_rule(request_type: str, amount: float | None) -> tuple[str, str, list[str]]:
    """(policy id, rule text, approver roles) for a request, from the default policies."""
    value = r2(amount)
    for i, (kind, name, low, high, roles) in enumerate(DEFAULT_POLICIES, start=1):
        if kind == request_type and (value > low or low == 0) and (high is None or value <= high):
            policy = {"request_type": kind, "name": name, "min_amount": low, "max_amount": high,
                      "approver_roles": roles}
            return f"pol_{i:02d}", rule_text(policy), roles
    raise ValueError(f"no policy for {request_type} {amount}")


def seed_demo(core: Core, reference: date) -> None:
    """Build the NovaTech demo company in one transaction."""
    with core.db.transaction():
        core.db.execute("INSERT INTO settings (company_id, key, value) VALUES ('', 'reference_date', ?) "
                        "ON CONFLICT (company_id, key) DO UPDATE SET value = excluded.value",
                        (dumps(reference.isoformat()),))
        Seeder(core, reference).run()
