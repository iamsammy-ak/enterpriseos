"""Second half of the demo seeder: projects, sales, recruitment, documents, approvals, notifications, audit."""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from ..store.db import dumps
from ..util import fmt_date, fmt_eur, r2
from . import canon
from .build import CID, policy_rule

if TYPE_CHECKING:
    from .build import Seeder

BLOCKERS = {
    "alpine_rollout": "Waiting for Meridian Logistics to deliver the store batches",
    "warehouse": "Awaiting the vendor decision from the steering group",
    "alpha": "Waiting for the next PCB batch from Helvetia Components",
    "iso": "Waiting for the audit date from Sentinel Security Services",
}
MILESTONES = ["Kick-off", "Design approved", "Pilot complete", "Roll-out complete"]


def projects(s: Seeder) -> None:
    rng = s.rng
    T = s.T
    over = {"Yusuf Demir": [("cloud", 70), ("data", 50)], "Katarzyna Nowak": [("alpha", 60), ("firmware", 60)],
            "Rahul Mehta": [("data", 80), ("cloud", 30)]}
    allocated: set[tuple[str, str]] = set()
    for (key, code, name, dept, lead, sponsor, status, start_off, end_off, forecast_off, budget, cost_ratio,
         updated_ago, description, note) in canon.PROJECTS:
        pid = f"prj_{key}"
        start, end, forecast = s.d(start_off), s.d(end_off), s.d(forecast_off)
        s.proj[key] = s.add("projects", {
            "id": pid, "company_id": CID, "code": code, "name": name, "department_id": s.dep(dept),
            "lead_id": s.eid(lead), "sponsor_id": s.eid(sponsor), "status": status, "start_date": start.isoformat(),
            "end_date": end.isoformat(), "forecast_end_date": forecast.isoformat(),
            "completed_date": forecast.isoformat() if status == "completed" else None, "budget": float(budget),
            "actual_cost": r2(budget * cost_ratio), "description": description,
            "last_update_at": s.ts(s.d(-updated_ago), 16), "last_update_note": note, "source": "seed",
            "created_at": s.ts(start - timedelta(days=14), 9)})
        delayed = key in ("alpine_rollout", "warehouse")
        for i, label in enumerate(MILESTONES):
            due = start + (end - start) * (i + 1) / len(MILESTONES)
            done = status == "completed" or (due < T - timedelta(days=5) and not (delayed and i >= 2))
            s.add("milestones", {"id": s.nid("mil"), "company_id": CID, "project_id": pid, "name": label,
                                 "due_date": due.isoformat(), "status": "done" if done else "pending",
                                 "completed_date": min(T, due + timedelta(days=rng.randint(-3, 4))).isoformat()
                                 if done else None})
        team = [s.emp[lead]] + rng.sample(s.staff(dept, exclude=(lead,)), min(5, len(s.staff(dept)) - 1))
        if key == "cloud":
            team = [s.emp[lead], s.emp["Tom Becker"], s.emp["Yusuf Demir"]] + [m for m in team[1:] if m["name"] not in
                                                                              ("Tom Becker", "Yusuf Demir")][:3]
        count = min(16, 8 + int(budget // 60000))
        titles = canon.TASK_TITLES[dept]
        previous_id: str | None = None
        previous_open = False
        for i in range(count):
            due = start + (forecast - start) * (i + 1) / (count + 1) + timedelta(days=rng.randint(-4, 4))
            assignee = team[i % len(team)]
            blocked_by = reason = None
            if status == "completed":
                state = "done"
            elif status == "planned":
                state = "todo"
            elif due < T - timedelta(days=10):
                state = "done" if rng.random() > (0.4 if delayed else 0.1) else rng.choice(["in_progress", "blocked"])
            elif due < T:
                state = rng.choice(["done", "in_progress", "in_progress", "blocked" if delayed else "done"])
            elif due < T + timedelta(days=14):
                state = rng.choice(["in_progress", "todo", "todo"])
            else:
                state = "todo"
            if state == "blocked":
                reason = BLOCKERS.get(key, "Waiting on a dependency from another team")
                blocked_by = previous_id if previous_open else None
            task_id = s.nid("tsk")
            s.add("tasks", {
                "id": task_id, "company_id": CID, "project_id": pid, "number": f"{code[4:]}-{i + 1:02d}",
                "title": f"{titles[i % len(titles)]}{'' if i < len(titles) else ' (phase 2)'}", "description": None,
                "assignee_id": assignee["id"], "status": state,
                "priority": rng.choice(["low", "medium", "medium", "high"]), "due_date": due.isoformat(),
                "estimate_hours": float(rng.choice([4, 8, 8, 16, 24, 40])), "blocked_by": blocked_by,
                "blocked_reason": reason,
                "completed_at": s.ts(min(T, due + timedelta(days=rng.randint(-3, 3))), 16) if state == "done"
                else None, "created_by": s.eid(lead), "source": "seed", "created_at": s.ts(start, 10),
                "updated_at": s.ts(min(T, due), 16)})
            previous_id, previous_open = task_id, state != "done"
        if status != "completed":
            for member in team:
                planned = dict(over.get(member["name"], [])).get(key)
                if (member["id"], pid) in allocated:
                    continue
                allocated.add((member["id"], pid))
                s.add("allocations", {
                    "id": s.nid("alc"), "company_id": CID, "employee_id": member["id"], "project_id": pid,
                    "percent": float(planned or rng.choice([20, 30, 40, 50])), "start_date": start.isoformat(),
                    "end_date": forecast.isoformat()})
    for person, plan in over.items():  # the deliberate over-allocations
        for key, percent in plan:
            pid = f"prj_{key}"
            if (s.eid(person), pid) not in allocated:
                allocated.add((s.eid(person), pid))
                s.add("allocations", {
                    "id": s.nid("alc"), "company_id": CID, "employee_id": s.eid(person), "project_id": pid,
                    "percent": float(percent), "start_date": s.proj[key]["start_date"],
                    "end_date": s.proj[key]["forecast_end_date"]})


def sales(s: Seeder) -> None:
    rng = s.rng
    T = s.T
    probability = {"lead": 10.0, "qualified": 25.0, "proposal": 50.0, "negotiation": 75.0, "won": 100.0, "lost": 0.0}
    offers = ["platform subscription", "sensor rollout", "energy analytics add-on", "pilot extension",
              "multi-site expansion", "support upgrade"]
    sellers = ["Camille Dubois", "Federico Bianchi", "Sara Lindholm", "Niklas Bauer"]
    sellers += [e["name"] for e in s.staff("sales") if "Account" in e["title"]][:4]

    def deal(customer: dict[str, Any], title: str, stage: str, value: float, created: date, close: date,
             owner: str, notes: str | None = None) -> None:
        closed = stage in ("won", "lost")
        s.add("deals", {
            "id": s.nid("deal"), "company_id": CID, "customer_id": customer["id"], "title": title, "stage": stage,
            "value": float(value), "probability": probability[stage], "owner_id": s.eid(owner),
            "expected_close": close.isoformat(), "created_date": created.isoformat(),
            "closed_date": close.isoformat() if closed else None, "notes": notes, "source": "seed",
            "updated_at": s.ts(min(T, close if closed else T - timedelta(days=rng.randint(0, 12))), 15)})

    deal(s.cus["alpine"], "Alpine Retail Group: platform renewal", "negotiation", 1150000, s.d(-70), s.d(35),
         "Camille Dubois", "Customer asked for a 7% renewal discount; overdue receivables to be settled first.")
    for key, customer in s.cus.items():
        weight = s.cus_weight[customer["id"]]
        for n in range(4 if weight >= 5 else 3):
            stage = ["won", "won", "lost", "lead", "qualified", "proposal", "negotiation"][(n * 3 + len(key)) % 7]
            if n == 0:
                stage = "won"
            value = round(rng.uniform(40000, 90000) * (1 + weight / 6), -3)
            created = T - timedelta(days=rng.randint(40, 400))
            close = created + timedelta(days=rng.randint(30, 110))
            if stage in ("won", "lost"):
                close = min(close, T - timedelta(days=rng.randint(2, 30)))
                created = min(created, close - timedelta(days=20))
            else:
                close = T + timedelta(days=rng.randint(8, 140))
            deal(customer, f"{customer['name']}: {offers[(n + len(key)) % len(offers)]}", stage, value, created,
                 close, rng.choice(sellers))


def recruitment(s: Seeder) -> None:
    rng = s.rng
    T = s.T
    stages = ["applied", "applied", "screening", "screening", "interview", "interview", "offer", "rejected",
              "rejected", "hired"]
    names = [f"{first} {last}" for first in canon.FIRST_NAMES[40:] for last in canon.LAST_NAMES[25:]]
    rng.shuffle(names)
    used = 0
    for i, (title, dept, location, openings, manager, opened) in enumerate(canon.OPENINGS):
        oid = f"job_{i + 1:02d}"
        s.add("job_openings", {
            "id": oid, "company_id": CID, "number": f"JOB-{T.year}-{i + 1:03d}", "title": title,
            "department_id": s.dep(dept), "location": location, "employment_type": "full_time", "status": "open",
            "openings": openings, "hiring_manager_id": s.eid(manager), "opened_date": s.d(opened).isoformat(),
            "target_date": s.d(opened + 90).isoformat(),
            "description": f"{title} based in {location}." + (" Part of the European Expansion project."
                                                              if location == "Lisbon" else ""),
            "source": "seed", "created_at": s.ts(s.d(opened), 9)})
        for n in range(8 if location == "Lisbon" else 6):
            name = names[used]
            used += 1
            agency = location == "Lisbon" and n % 2 == 0
            applied = s.d(opened + rng.randint(2, max(3, -opened - 2)))
            s.add("candidates", {
                "id": s.nid("cand"), "company_id": CID, "opening_id": oid, "name": name,
                "email": f"{name.lower().replace(' ', '.')}@candidates.example", "stage": stages[(n + i) % len(stages)],
                "channel": "agency" if agency else rng.choice(["job_board", "referral", "direct"]),
                "agency_supplier_id": "sup_castellan" if agency else None, "applied_date": applied.isoformat(),
                "rating": rng.randint(2, 5), "notes": None, "source": "seed",
                "updated_at": s.ts(min(T, applied + timedelta(days=9)), 12)})
    # Onboarding checklists for this quarter's joiners.
    checklist = [("Sign employment documents", "hr", 0), ("Laptop and accounts ready", "operations", 0),
                 ("Security and privacy training", "operations", 5), ("Meet your buddy", "hr", 2),
                 ("Team introduction and first-week plan", "manager", 3), ("30-day check-in with HR", "hr", 30)]
    joiners = sorted((e for e in s.emp.values() if e["status"] == "active" and e["hire_date"] >= s.qstart.isoformat()),
                     key=lambda e: e["hire_date"])
    for person in joiners:
        hired = date.fromisoformat(person["hire_date"])
        for label, owner, offset in checklist:
            due = hired + timedelta(days=offset)
            done = due < T - timedelta(days=2) and rng.random() < 0.85
            s.add("onboarding_tasks", {
                "id": s.nid("onb"), "company_id": CID, "employee_id": person["id"], "title": label,
                "category": "onboarding", "owner_department": owner, "due_date": due.isoformat(),
                "status": "done" if done else "pending", "completed_at": s.ts(due, 15) if done else None,
                "source": "seed", "created_at": s.ts(hired, 8)})


def _document(s: Seeder, title: str, doc_type: str, dept: str, classification: str, owner: str, text: str, *,
              linked: tuple[str, str] | None = None, days_ago: int = 30) -> dict[str, Any]:
    doc_id = s.nid("doc")
    body = text.strip() + "\n"
    path = s.core.settings.files_dir / f"{doc_id}.txt"
    path.write_text(body, encoding="utf-8", newline="\n")
    filename = "".join(ch if ch.isalnum() else "-" for ch in title.lower()).strip("-") + ".txt"
    while "--" in filename:
        filename = filename.replace("--", "-")
    return s.add("documents", {
        "id": doc_id, "company_id": CID, "title": title, "filename": filename, "ext": ".txt",
        "size": len(body.encode("utf-8")), "doc_type": doc_type, "department_id": s.dep(dept),
        "classification": classification, "owner_id": s.eid(owner), "linked_type": linked[0] if linked else None,
        "linked_id": linked[1] if linked else None, "text": body, "extracted": None, "source": "seed",
        "created_at": s.ts(s.d(-days_ago), 11)})


def documents(s: Seeder) -> None:
    T = s.T
    d = s.d
    meridian_bill = next(inv for inv in s.ap if inv["supplier_id"] == "sup_meridian" and inv["status"] == "sent"
                         and inv["due_date"] < T.isoformat())
    castellan_bill = next(inv for inv in reversed(s.ap) if inv["supplier_id"] == "sup_castellan")
    alpine_due = [inv for inv in s.ar if inv["customer_id"] == "cus_alpine" and inv["status"] == "sent"
                  and inv["due_date"] < d(-60).isoformat()]
    quotes = {q["supplier_id"]: q for q in s.monitor_quotes}

    def quote_text(supplier: str, key: str, price: float) -> str:
        q = quotes[f"sup_{key}"]
        return (f"QUOTATION {q['number']}\nFrom: {supplier}\nTo: NovaTech Solutions S.p.A., Procurement\n"
                f"Date: {fmt_date(q['date'])}\nValid until: {fmt_date(q['valid_until'])}\n\n"
                f"Item: 27-inch monitor, quantity 20, unit price {fmt_eur(price)}\nTotal (net): {fmt_eur(q['total'])}\n"
                f"Delivery: {q['delivery_days']} days from order\nPayment terms: {q['payment_terms']}\n"
                f"Warranty: {q['warranty_months']} months")

    _document(s, "Master Supply Agreement: Helvetia Components AG", "contract", "procurement", "confidential",
              "Giulia Fontana", f"""
MASTER SUPPLY AGREEMENT
Between NovaTech Solutions S.p.A. and Helvetia Components AG
Signed: {fmt_date(d(-205))}

Scope: sensor PCB assemblies (S3 family) for NovaTech sensor hardware.
Payment terms: Net 45 days from invoice date.
Lead time: four weeks from call-off.
Quality: maximum defect rate 1.0% per batch; pilot batch measured 0.6%.
Term: three years, renewable.
""", linked=("supplier", "sup_helvetia"), days_ago=205)
    _document(s, "Supplier selection: sensor PCB assemblies", "report", "procurement", "internal", "Luca Ferraro", f"""
SUPPLIER SELECTION: SENSOR PCB ASSEMBLIES
Recommended by Luca Ferraro (Head of Procurement) with test data from Katarzyna Nowak (Lead Hardware Engineer).
Approved by Sofia Ricci (Chief Financial Officer) on {fmt_date(d(-207))}.

Decision: Helvetia Components AG is the primary PCB supplier.
Rejected alternative: Baltic Circuit Works OU. It was 8% cheaper per unit, but the pilot batch showed a 3.1% defect
rate against 0.6% for Helvetia, and its lead time is six weeks against four.
Reason: quality and lead time were weighted above unit price.
""", linked=("supplier", "sup_helvetia"), days_ago=207)
    _document(s, "Framework agreement: Meridian Logistics S.r.l.", "contract", "procurement", "confidential",
              "Giulia Fontana", f"""
FRAMEWORK AGREEMENT: FREIGHT AND WAREHOUSING
Supplier: Meridian Logistics S.r.l., Milan
Expiry date: {fmt_date(d(40))}
Service level: delivery within the agreed window in 95% of shipments.
Notes: several deliveries for the Alpine Retail rollout were late; renewal is under review.
""", linked=("supplier", "sup_meridian"), days_ago=320)
    _document(s, "Quotation: Vertex IT Distribution, 27-inch monitors", "quotation", "procurement", "internal",
              "Nadia Haddad", quote_text("Vertex IT Distribution B.V.", "vertex", 219.0),
              linked=("quotation", quotes["sup_vertex"]["id"]), days_ago=3)
    _document(s, "Quotation: Lumen Workspace, 27-inch monitors", "quotation", "procurement", "internal",
              "Nadia Haddad", quote_text("Lumen Workspace Ltd", "lumen", 205.0),
              linked=("quotation", quotes["sup_lumen"]["id"]), days_ago=2)
    _document(s, "Quotation: Aurum Office Supply, 27-inch monitors", "quotation", "procurement", "internal",
              "Nadia Haddad", quote_text("Aurum Office Supply S.p.A.", "aurum", 232.0),
              linked=("quotation", quotes["sup_aurum"]["id"]), days_ago=1)
    _document(s, "Remote Working Policy v2", "policy", "hr", "public", "Hannah Vogel", f"""
REMOTE WORKING POLICY, VERSION 2 (CURRENT)
Owner: Hannah Vogel, Head of People. Effective: {fmt_date(d(-120))}. Supersedes version 1.

Employees may work remotely up to three days per week.
Core hours are 10:00 to 16:00 CET.
Tuesday is the team anchor day in the office.
Working from another country is limited to 20 days per year and needs HR approval.
""", days_ago=120)
    _document(s, "Travel and expense policy", "policy", "finance", "public", "Matteo Greco", """
TRAVEL AND EXPENSE POLICY
Expenses up to EUR 500 are approved automatically. Above EUR 500 the department manager approves; above EUR 5,000
Finance approves as well. Nobody approves their own expense. Submit receipts within 30 days.
""", days_ago=260)
    _document(s, "Procurement policy and approval authority", "policy", "procurement", "public", "Luca Ferraro", """
PROCUREMENT POLICY
Purchase requisitions up to EUR 1,000 are approved automatically; above that the department manager approves.
Every purchase order needs the Procurement Manager. Above EUR 25,000 the Finance Manager approves as well; above
EUR 100,000 also the Executive. Nobody approves their own request.
""", days_ago=240)
    _document(s, "Monthly finance review: minutes", "report", "finance", "confidential", "Sofia Ricci", f"""
MONTHLY FINANCE REVIEW (chaired by Sofia Ricci), {fmt_date(d(-24))}
1. Alpine Retail Group: overdue receivables of {fmt_eur(sum(i['total'] for i in alpine_due))}, more than 60 days.
2. Recruitment costs are about 12% over budget because of Castellan Talent Partners agency fees.
3. Month-end close still takes nine working days.
4. Open question: classify Cloud Migration costs as capex or opex.
""", days_ago=24)
    _document(s, "Payroll summary (simulated administrative record)", "report", "hr", "restricted", "Marta Silva", f"""
PAYROLL SUMMARY {s.payroll_runs[-1]['period']} (simulated administrative record; no payment was executed)
Employees paid: {s.payroll_runs[-1]['employee_count']}
Gross total: {fmt_eur(s.payroll_runs[-1]['gross_total'])}
Employer cost: {fmt_eur(s.payroll_runs[-1]['employer_cost_total'])}
""", days_ago=20)
    _document(s, "Salary review proposal", "report", "hr", "restricted", "Hannah Vogel", """
SALARY REVIEW PROPOSAL (DRAFT)
Scope: Engineering and Sales, effective next quarter. Individual figures are held in the HR system.
Salary changes need approval by the Finance Manager and the Executive.
""", days_ago=11)
    _document(s, "Cloud Migration: management decision", "report", "engineering", "internal", "Alessandro Russo", """
CLOUD MIGRATION: MANAGEMENT DECISION
Decision: phased migration to Nordlicht Cloud (Frankfurt, EU data residency) in three waves over nine months.
Budget: EUR 480,000. Rejected options: a big-bang cutover, and staying hybrid/on-premises.
Status: wave 1 done, wave 2 in progress.
""", linked=("project", "prj_cloud"), days_ago=150)
    _document(s, "Project Alpha: status report", "report", "engineering", "internal", "Emma Lindqvist", """
PROJECT ALPHA STATUS
Next-generation sensor hub. On track, in the hardware validation phase. Depends on PCB deliveries from Helvetia
Components AG. Sponsor: Priya Nair.
""", linked=("project", "prj_alpha"), days_ago=6)
    _document(s, "Alpine Retail Group: account review", "report", "sales", "confidential", "Camille Dubois", f"""
ALPINE RETAIL GROUP ACCOUNT REVIEW
Biggest customer (about 18% of revenue). 140-store sensor rollout. The customer asked for a 7% renewal discount.
Overdue invoices more than 60 days: {fmt_eur(sum(i['total'] for i in alpine_due))}.
The rollout is delayed about three weeks by late Meridian Logistics deliveries.
""", linked=("customer", "cus_alpine"), days_ago=9)
    _document(s, "Weekly operations review: notes", "report", "operations", "internal", "Ingrid Larsen", """
WEEKLY OPERATIONS REVIEW
Late Meridian Logistics deliveries remain the main issue: four Alpine store batches are overdue.
Warehouse Automation Pilot: no update for more than six weeks; vendor decision pending.
""", days_ago=4)
    _document(s, "ISO 27001: scope statement", "report", "operations", "internal", "Paolo Conti", """
ISO 27001 CERTIFICATION: SCOPE
Scope: the SaaS platform, corporate IT and the Turin and Munich offices. External audit partner: Sentinel Security
Services GmbH. Sponsor: Daniel Weiss.
""", linked=("project", "prj_iso"), days_ago=95)
    _document(s, "New joiner onboarding checklist", "policy", "hr", "public", "Chiara Romano", """
ONBOARDING CHECKLIST
Before day one: sign documents, laptop and accounts ready. Week one: buddy, team introduction, security training.
Day 30: check-in with HR.
""", days_ago=60)
    _document(s, f"Supplier invoice {meridian_bill['number']}: Meridian Logistics", "invoice", "finance", "internal",
              "Amélie Laurent", f"""
INVOICE
Supplier: Meridian Logistics S.r.l.
Invoice number: {meridian_bill['number']}
Invoice date: {meridian_bill['issue_date']}
Due date: {meridian_bill['due_date']}
Description: {meridian_bill['description']}
Net amount: EUR {meridian_bill['net']:.2f}
VAT 22%: EUR {meridian_bill['vat']:.2f}
Total: EUR {meridian_bill['total']:.2f}
""", linked=("invoice", meridian_bill["id"]), days_ago=30)
    _document(s, f"Supplier invoice {castellan_bill['number']}: Castellan Talent Partners", "invoice", "finance",
              "internal", "Amélie Laurent", f"""
INVOICE
Supplier: Castellan Talent Partners Lda
Invoice number: {castellan_bill['number']}
Invoice date: {castellan_bill['issue_date']}
Due date: {castellan_bill['due_date']}
Description: {castellan_bill['description']}
Net amount: EUR {castellan_bill['net']:.2f}
VAT 22%: EUR {castellan_bill['vat']:.2f}
Total: EUR {castellan_bill['total']:.2f}
""", linked=("invoice", castellan_bill["id"]), days_ago=8)
    _document(s, "Board summary: quarterly outlook", "report", "operations", "confidential", "Elena Marchetti", """
QUARTERLY OUTLOOK FOR THE BOARD
Priorities: European Expansion (Lisbon office), Cloud Migration, Alpine Retail renewal.
Risks: receivables concentration at Alpine Retail Group; logistics performance of Meridian Logistics.
""", days_ago=18)
    _document(s, "European Expansion: plan", "report", "sales", "internal", "Sara Lindholm", """
EUROPEAN EXPANSION PLAN
Open the Lisbon office, hire six people, budget EUR 350,000; then grow DACH. Executive sponsor: Javier Morales.
Recruitment through Castellan Talent Partners.
""", linked=("project", "prj_expansion"), days_ago=110)
    _document(s, "Decision note: laptop refresh cycle", "report", "operations", "internal", "Marco Bellini", """
DECISION NOTE
The laptop refresh cycle is standardised to four years. Owner: not assigned.
""", days_ago=75)
    _document(s, "Employee handbook: working hours and leave", "policy", "hr", "public", "Hannah Vogel", """
EMPLOYEE HANDBOOK (EXCERPT)
Annual leave: 26 days. Request leave in EnterpriseOS; your department manager approves it.
Sick leave: inform your manager on the first day.
""", days_ago=300)
    _document(s, "Budget guidelines", "policy", "finance", "internal", "Jonas Keller", """
BUDGET GUIDELINES
Budgets are set per department, category and quarter. Changes need approval by the Executive.
Budget versus actual is reviewed in the monthly finance review.
""", days_ago=200)
    _document(s, "Warehouse Automation Pilot: vendor shortlist", "report", "operations", "internal", "Ingrid Larsen",
              """
WAREHOUSE AUTOMATION PILOT: VENDOR SHORTLIST
Three vendors shortlisted for automated picking. Decision pending; the project is behind schedule.
""", linked=("project", "prj_warehouse"), days_ago=48)


def _request(s: Seeder, kind: str, subject_type: str, subject: dict[str, Any] | None, title: str,
             requester: dict[str, Any], dept_id: str | None, amount: float | None, submitted: date,
             outcome: str = "pending", *, progress: int = 0, comment: str | None = None,
             payload: dict[str, Any] | None = None, subject_id: str | None = None) -> dict[str, Any]:
    """Create an approval request with its step chain in a given state and log it in the audit history."""
    policy_id, rule, roles = policy_rule(kind, amount)
    steps = s.core.approvals.resolve_chain(CID, roles, dept_id, requester["id"])
    rid = s.nid("apr")
    T = s.T
    number = s.number("APR", submitted)
    auto = not steps
    status = "approved" if auto else outcome
    decided: date | None = None
    label = f"{number} {title}"
    s.audit(s.ts(submitted, 10, 5), requester["name"], _role(requester), "approvals", "approvals.submit",
            label=title, record_type=subject_type, record_id=subject_id or (subject or {}).get("id"),
            result="success" if auto else "pending_approval", approval="auto_approved" if auto else "pending",
            detail=f"{number}: {rule}")
    for position, step in enumerate(steps, start=1):
        state, by, at, note = "waiting", None, None, None
        when = min(T, submitted + timedelta(days=position))
        if outcome == "approved" or (outcome == "pending" and position <= progress):
            state, by, at = "approved", step["approver_ids"][0], s.ts(when, 14, position)
        elif outcome == "rejected":
            state = "rejected" if position == 1 else "skipped"
            if position == 1:
                by, at, note = step["approver_ids"][0], s.ts(when, 14), comment or "Not justified at this time."
        elif position == progress + 1:
            state = "pending"
        if by:
            decided = when
            s.audit(at, step["approvers"][0], step["approver_role"], "approvals",
                    "approvals.approve" if state == "approved" else "approvals.reject", label=label,
                    record_type=subject_type, record_id=subject_id or (subject or {}).get("id"),
                    approval=status if position == len(steps) or state == "rejected" else "pending",
                    detail=f"Step {position} ({step['role_name']}) {state}" + (f": {note}" if note else ""))
        s.add("approval_steps", {
            "id": s.nid("aps"), "company_id": CID, "request_id": rid, "position": position,
            "approver_role": step["approver_role"], "department_id": step["department_id"], "status": state,
            "escalated_from": step["escalated_from"], "decided_by": by, "decided_at": at, "comment": note})
    row = s.add("approval_requests", {
        "id": rid, "company_id": CID, "number": number, "request_type": kind, "subject_type": subject_type,
        "subject_id": subject_id or (subject or {}).get("id"), "title": title, "requester_id": requester["id"],
        "department_id": dept_id, "amount": None if amount is None else r2(amount), "status": status,
        "policy_id": policy_id, "policy_rule": rule, "auto_approved": 1 if auto else 0,
        "payload": dumps(payload) if payload is not None else None, "channel": "ui", "source": "seed",
        "submitted_at": s.ts(submitted, 10, 5),
        "decided_at": s.ts(decided or submitted, 14) if status != "pending" else None})
    if subject is not None:
        subject["approval_request_id"] = rid
    return row


def _role(person: dict[str, Any]) -> str:
    return dict(canon.DEMO_USERS).get(person["name"], "employee")


def approvals(s: Seeder) -> None:
    T = s.T
    by_id = {e["id"]: e for e in s.emp.values()}
    # --- waiting for a decision -------------------------------------------------------------------------------
    for req in s.pending_reqs:
        _request(s, "purchase_requisition", "purchase_requisition", req, req["title"], by_id[req["requester_id"]],
                 req["department_id"], req["total"], date.fromisoformat(req["created_at"][:10]))
    for i, po in enumerate(s.pending_pos):
        _request(s, "purchase_order", "purchase_order", po, f"{po['number']} {po['title']}",
                 by_id[po["created_by"]], po["department_id"], po["net"], date.fromisoformat(po["order_date"]),
                 progress=1 if i == 3 else 0)  # the Helvetia order already passed Procurement
    for expense in s.pending_exp:
        _request(s, "expense", "expense", expense, f"{expense['number']} {expense['description']}",
                 by_id[expense["employee_id"]], expense["department_id"], expense["amount"],
                 date.fromisoformat(expense["date"]))
    for leave in s.pending_leave:
        person = by_id[leave["employee_id"]]
        _request(s, "leave", "leave_request", leave,
                 f"{leave['number']} {person['name']}: {int(leave['days'])} days {leave['leave_type']} leave",
                 person, person["department_id"], None, date.fromisoformat(leave["created_at"][:10]))
    budget = next(b for b in s.rows["budgets"] if b["department_id"] == "dep_hr" and b["category"] == "recruitment"
                  and (b["fiscal_year"], b["quarter"]) == (s.qy, s.qn))
    _request(s, "budget", "budget", None, "Raise the HR recruitment budget for this quarter to EUR 70,000",
             s.emp["Sofia Ricci"], "dep_hr", 70000.0, T - timedelta(days=2), subject_id=budget["id"],
             payload={"action": "update", "budget_id": budget["id"], "department_id": "dep_hr",
                      "category": "recruitment", "fiscal_year": s.qy, "quarter": s.qn, "amount": 70000.0,
                      "previous_amount": budget["amount"],
                      "notes": "Castellan Talent Partners fees for the Lisbon hires"})
    engineer = s.staff("engineering", exclude=tuple(dict(canon.DEMO_USERS)))[3]
    _request(s, "salary_change", "employee", None, f"Salary change for {engineer['name']}", s.emp["Hannah Vogel"],
             engineer["department_id"], round(engineer["salary"] * 1.06, -2), T - timedelta(days=3),
             subject_id=engineer["id"],
             payload={"employee_id": engineer["id"], "new_salary": round(engineer["salary"] * 1.06, -2),
                      "reason": "Promotion to senior level"})
    # --- rejected ---------------------------------------------------------------------------------------------
    for expense, why in zip(s.rejected_exp, ("The receipt is missing.", "Use the company-wide licence instead."),
                            strict=True):
        _request(s, "expense", "expense", expense, f"{expense['number']} {expense['description']}",
                 by_id[expense["employee_id"]], expense["department_id"], expense["amount"],
                 date.fromisoformat(expense["date"]), "rejected", comment=why)
    for req, why in zip(s.rejected_reqs, ("Use the shared test devices in the lab.",
                                          "Two whiteboards are enough for that room."), strict=True):
        _request(s, "purchase_requisition", "purchase_requisition", req, req["title"], by_id[req["requester_id"]],
                 req["department_id"], req["total"], date.fromisoformat(req["created_at"][:10]), "rejected",
                 comment=why)
    # --- recent history ---------------------------------------------------------------------------------------
    recent = (T - timedelta(days=40)).isoformat()
    for po in s.approved_pos:
        _request(s, "purchase_order", "purchase_order", po, f"{po['number']} {po['title']}", by_id[po["created_by"]],
                 po["department_id"], po["net"], date.fromisoformat(po["order_date"]), "approved")
    history = [po for po in s.pos if po["order_date"] >= recent and po["approval_request_id"] is None
               and po["status"] in ("issued", "partially_received", "received", "rejected")]
    for po in history[:9]:
        _request(s, "purchase_order", "purchase_order", po, f"{po['number']} {po['title']}", by_id[po["created_by"]],
                 po["department_id"], po["net"], date.fromisoformat(po["order_date"]),
                 "rejected" if po["status"] == "rejected" else "approved")
    for req in [r for r in s.requisitions if r["created_at"][:10] >= recent][:6]:
        if req["status"] in ("approved", "converted", "rejected"):
            _request(s, "purchase_requisition", "purchase_requisition", req, req["title"],
                     by_id[req["requester_id"]], req["department_id"], req["total"],
                     date.fromisoformat(req["created_at"][:10]),
                     "rejected" if req["status"] == "rejected" else "approved",
                     comment="Use the existing stock in the Turin store room.")
    expenses = [e for e in s.exp if e["date"] >= recent and e["amount"] > 500 and e["approval_request_id"] is None
                and e["status"] in ("approved", "reimbursed", "rejected")]
    for expense in expenses[:9]:
        _request(s, "expense", "expense", expense, f"{expense['number']} {expense['description']}",
                 by_id[expense["employee_id"]], expense["department_id"], expense["amount"],
                 date.fromisoformat(expense["date"]), "rejected" if expense["status"] == "rejected" else "approved",
                 comment="Missing receipt.")
    leaves = [row for row in s.leave_rows if row["created_at"][:10] >= recent and row["status"] in
              ("approved", "rejected")]
    for leave in leaves[:10]:
        person = by_id[leave["employee_id"]]
        _request(s, "leave", "leave_request", leave,
                 f"{leave['number']} {person['name']}: {int(leave['days'])} days {leave['leave_type']} leave",
                 person, person["department_id"], None, date.fromisoformat(leave["created_at"][:10]),
                 "rejected" if leave["status"] == "rejected" else "approved",
                 comment="Team coverage is too thin that week.")


def notifications(s: Seeder) -> None:
    T = s.T
    items = [
        ("Sofia Ricci", "approval", "Approval needed: Sensor PCB assemblies x 12,000 (Project Alpha)",
         "Waiting for the Finance Manager after Procurement approved.", "/approvals", "action"),
        ("Sofia Ricci", "overdue", "Five supplier invoices are overdue", "Three are from Meridian Logistics.",
         "/finance/payables?status=overdue", "warning"),
        ("Luca Ferraro", "approval", "Purchase orders are waiting for your approval",
         "Open the Approval Center to review them.", "/approvals", "action"),
        ("Luca Ferraro", "overdue", "Meridian Logistics: deliveries overdue",
         "Four Alpine store batches have missed their delivery window.", "/procurement/deliveries?status=overdue",
         "warning"),
        ("Hannah Vogel", "approval", "A leave request is waiting for your decision", "", "/approvals", "action"),
        ("Hannah Vogel", "budget", "Recruitment spend is over the quarterly budget",
         "Castellan Talent Partners agency fees pushed it about 12% over.", "/finance/budgets", "warning"),
        ("Elena Marchetti", "approval", "Requests escalated to you are waiting", "", "/approvals", "action"),
        ("Javier Morales", "approval", "Team requests are waiting for your decision", "", "/approvals", "action"),
        ("Alessandro Russo", "approval", "Team requests are waiting for your decision", "", "/approvals", "action"),
        ("Tom Becker", "info", "Your leave request was submitted", "Your department manager will decide it.",
         "/approvals", "info"),
        ("Marco Bellini", "workflow", "A workflow run failed", "Invoice processing: no matching purchase order.",
         "/workflows", "warning"),
        ("Stefan Novak", "info", "Draft requisition saved", "USB-C docking station x 3 is still a draft.",
         "/procurement/requisitions", "info"),
    ]
    for i, (name, kind, title, body, link, severity) in enumerate(items):
        s.add("notifications", {
            "id": s.nid("ntf"), "company_id": CID, "user_id": s.uid(name), "kind": kind, "title": title,
            "body": body, "link": link, "severity": severity, "read_at": None, "source": "seed",
            "created_at": s.ts(T - timedelta(days=i % 3), 8, i)})


def workflows(s: Seeder) -> None:
    """Workflow definitions from the templates plus a run history that includes failures."""
    engine = getattr(s.core, "workflows", None)
    if engine is not None and hasattr(engine, "seed_demo"):
        engine.seed_demo(s)


def audit_history(s: Seeder) -> None:
    """About 250 audit entries over the last weeks, hashed into the chain in time order."""
    rng = s.rng
    T = s.T
    users = [(name, role) for name, role in canon.DEMO_USERS]
    for offset in range(30, 0, -1):
        day = T - timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        for name, role in rng.sample(users, 5):
            s.audit(s.ts(day, 8, rng.randint(0, 50)), name, role, "auth", "auth.login",
                    detail="Demo sign-in (no password).")
    recent = (T - timedelta(days=21)).isoformat()
    for invoice in [i for i in s.ar + s.ap if i["issue_date"] >= recent][:34]:
        actor = ("Sofia Ricci", "finance_manager")
        s.audit(s.ts(date.fromisoformat(invoice["issue_date"]), 9, 30), *actor, "finance", "finance.invoice.create",
                label=f"{invoice['number']} {invoice['counterparty']}", record_type="invoice",
                record_id=invoice["id"], detail=f"{invoice['type']} invoice {fmt_eur(invoice['total'])}")
    for payment in [p for p in s.rows["payments"] if p["date"] >= recent][:24]:
        s.audit(s.ts(date.fromisoformat(payment["date"]), 15, 10), "Sofia Ricci", "finance_manager", "finance",
                "finance.payment.record", label=payment["reference"], record_type="payment",
                record_id=payment["id"], detail=f"Internal record of {fmt_eur(payment['amount'])}; no bank transfer.")
    for po in [p for p in s.pos if p["order_date"] >= recent and p["status"] != "draft"][:12]:
        s.audit(s.ts(date.fromisoformat(po["order_date"]), 9, 40), "Luca Ferraro", "procurement_manager",
                "procurement", "procurement.po.create", label=f"{po['number']} {po['title']}",
                record_type="purchase_order", record_id=po["id"], detail=f"Net {fmt_eur(po['net'])}")
    denials = [
        ("Tom Becker", "employee", "payroll", "payroll.read", "You are not allowed to see payroll runs. "
                                                              "(missing permission: payroll.read)"),
        ("Stefan Novak", "employee", "hr", "hr.employee.read_salary", "You are not allowed to see salaries. "
                                                                      "(missing permission: hr.salary.read)"),
        ("Marco Bellini", "administrator", "approvals", "approvals.decide",
         "Your role (administrator) is not allowed to decide approval requests. (missing permission: "
         "approvals.decide)"),
        ("Tom Becker", "employee", "finance", "finance.invoices.read", "You are not allowed to see invoices. "
                                                                       "(missing permission: finance.read)"),
        ("Javier Morales", "department_manager", "hr", "hr.employee.read_salary",
         "You are not allowed to see salaries. (missing permission: hr.salary.read)"),
        ("Stefan Novak", "employee", "admin", "admin.roles.update", "Your role (employee) is not allowed to change "
                                                                    "roles. (missing permission: admin.manage)"),
    ]
    for i, (name, role, module, action, detail) in enumerate(denials):
        s.audit(s.ts(T - timedelta(days=2 + i * 2), 11, 12 + i), name, role, module, action, result="denied",
                detail=detail, channel="agent" if i % 2 == 0 else "ui")
    runs = [
        ("Sofia Ricci", "finance_manager", "Show me the outstanding invoices for this month",
         "finance.list_invoices", ["Identify the finance module.", "Filter invoices that are unpaid and due this "
                                   "month.", "Verify the totals.", "Record the operation."],
         {"invoices": 14}),
        ("Luca Ferraro", "procurement_manager", "Compare our three latest supplier quotations",
         "procurement.compare_quotations", ["Find the three latest quotations.", "Score price, delivery, quality, "
                                            "payment terms and reliability.", "Recommend a supplier."],
         {"quotations": 3, "suppliers": 3}),
        ("Hannah Vogel", "hr_manager", "Show me employees currently on leave", "hr.on_leave",
         ["Read approved leave that covers today.", "Verify the count."], {"leave_requests": 6}),
        ("Elena Marchetti", "executive", "Which projects are delayed?", "operations.delayed_projects",
         ["Compare each project's forecast with its deadline.", "List the delayed projects."], {"projects": 14}),
        ("Tom Becker", "employee", "Create a purchase requisition for 2 monitors", "procurement.create_requisition",
         ["Find the catalogue item.", "Prepare a draft requisition.", "Record the operation."],
         {"purchase_requisitions": 1}),
        ("Sofia Ricci", "finance_manager", "Compare actual expenditure with our quarterly budget",
         "finance.budget_vs_actual", ["Sum budgets for the quarter.", "Sum supplier invoices and approved expenses.",
                                      "Compute the variance per department."], {"budgets": 22, "invoices": 40}),
    ]
    for i, (name, role, text, tool, plan, data) in enumerate(runs * 2):
        s.audit(s.ts(T - timedelta(days=1 + i), 10, 20 + i), name, role, "agent", "agent.run", request_text=text,
                plan=plan, tool=tool, data=data, channel="agent", detail="Completed and verified.")
    for i in range(10):
        failed = i % 4 == 3
        s.audit(s.ts(T - timedelta(days=1 + i * 2), 6, 30), "system:workflow", "workflow", "workflows",
                "workflows.run", channel="workflow", result="failed" if failed else "success",
                label="Invoice processing" if i % 2 else "Monthly financial reporting",
                detail="No matching purchase order for the invoice." if failed else "Run completed.")
    s.events.sort(key=lambda e: e["timestamp"])
    for event in s.events:
        s.core.audit.append(event)

