"""Demo simulators: small bundled fixtures for the connectors that have no real path yet.

Every record a simulator creates is tagged ``source = 'simulated:<connector>'``. The tag is shown as a
"Simulated" badge wherever the record appears, the records count in every figure like any other record, and one
call removes them all again.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from ..services import ledger
from ..util import new_id, r2

if TYPE_CHECKING:
    from ..core import Core

# connector -> [(record type, rows)]. Dates are day offsets from today; names refer to seeded records where needed.
FIXTURES: dict[str, list[tuple[str, list[dict[str, Any]]]]] = {
    "salesforce": [
        ("customers", [
            {"name": "Vellum Outlet Group", "country": "NL", "city": "Utrecht", "industry": "Retail"},
            {"name": "Castor Hotels & Resorts", "country": "IT", "city": "Florence", "industry": "Hospitality"},
            {"name": "Fennel Logistics Hub", "country": "DE", "city": "Leipzig", "industry": "Logistics"},
            {"name": "Orchid Clinics", "country": "FR", "city": "Lyon", "industry": "Healthcare"},
            {"name": "Tamarind Workspaces", "country": "PT", "city": "Lisbon", "industry": "Coworking"},
            {"name": "Juniper Campus Trust", "country": "IE", "city": "Galway", "industry": "Education"}]),
        ("deals", [
            {"customer": "Vellum Outlet Group", "title": "Vellum Outlet Group: 40-store pilot", "stage": "proposal",
             "value": 180000, "close": 45},
            {"customer": "Castor Hotels & Resorts", "title": "Castor Hotels: energy analytics", "stage": "qualified",
             "value": 95000, "close": 70},
            {"customer": "Fennel Logistics Hub", "title": "Fennel Logistics Hub: sensor rollout", "stage": "lead",
             "value": 140000, "close": 100},
            {"customer": "Orchid Clinics", "title": "Orchid Clinics: occupancy platform", "stage": "negotiation",
             "value": 76000, "close": 25},
            {"customer": "Tamarind Workspaces", "title": "Tamarind Workspaces: Lisbon sites", "stage": "proposal",
             "value": 52000, "close": 60},
            {"customer": "Juniper Campus Trust", "title": "Juniper Campus: lecture halls", "stage": "lead",
             "value": 61000, "close": 120}])],
    "hubspot": [
        ("customers", [
            {"name": "Saffron Retail Parks", "country": "ES", "city": "Seville", "industry": "Retail"},
            {"name": "Lindenhof Seniorenresidenzen", "country": "DE", "city": "Bonn", "industry": "Healthcare"},
            {"name": "Quay Street Offices", "country": "IE", "city": "Dublin", "industry": "Real estate"}]),
        ("deals", [
            {"customer": "Saffron Retail Parks", "title": "Saffron Retail Parks: 12 sites", "stage": "qualified",
             "value": 88000, "close": 50},
            {"customer": "Saffron Retail Parks", "title": "Saffron Retail Parks: support plan", "stage": "lead",
             "value": 18000, "close": 90},
            {"customer": "Lindenhof Seniorenresidenzen", "title": "Lindenhof: air quality sensors",
             "stage": "proposal", "value": 64000, "close": 40},
            {"customer": "Quay Street Offices", "title": "Quay Street Offices: occupancy", "stage": "negotiation",
             "value": 47000, "close": 20},
            {"customer": "Quay Street Offices", "title": "Quay Street Offices: phase 2", "stage": "lead",
             "value": 35000, "close": 150}])],
    "sap": [("purchase_orders", [
        {"supplier": "Helvetia Components AG", "title": "SAP 4500012001: PCB assemblies x 2,000", "status": "issued",
         "quantity": 2000, "price": 18.4, "days_ago": 6, "department": "Engineering", "category": "components"},
        {"supplier": "Vertex IT Distribution B.V.", "title": "SAP 4500012002: monitors x 12", "status": "received",
         "quantity": 12, "price": 219.0, "days_ago": 30, "department": "Operations", "category": "hardware"},
        {"supplier": "Orbis Packaging Sp. z o.o.", "title": "SAP 4500012003: packaging x 15,000",
         "status": "received", "quantity": 15000, "price": 0.9, "days_ago": 41, "department": "Operations",
         "category": "components"},
        {"supplier": "Kestrel Systemhaus GmbH", "title": "SAP 4500012004: rack server x 1", "status": "issued",
         "quantity": 1, "price": 4800.0, "days_ago": 9, "department": "Engineering", "category": "hardware"}])],
    "dynamics365": [("invoices", [
        {"type": "AR", "counterparty": "Solara Hotels", "number": "D365-AR-90011", "net": 18400, "days_ago": 12,
         "category": "saas", "description": "Platform subscription (Dynamics 365)"},
        {"type": "AR", "counterparty": "Atlas Coworking", "number": "D365-AR-90012", "net": 9200, "days_ago": 9,
         "category": "services", "description": "Commissioning services (Dynamics 365)"},
        {"type": "AR", "counterparty": "Danube Science Park", "number": "D365-AR-90013", "net": 27500,
         "days_ago": 5, "category": "hardware_sales", "description": "Sensor bundle (Dynamics 365)"},
        {"type": "AR", "counterparty": "Trident Logistics Parks", "number": "D365-AR-90014", "net": 14100,
         "days_ago": 2, "category": "saas", "description": "Analytics add-on (Dynamics 365)"}])],
    "oracle_erp": [("invoices", [
        {"type": "AP", "counterparty": "Quercus Facility Services S.r.l.", "number": "ORA-AP-55021", "net": 6400,
         "days_ago": 10, "category": "facilities", "department": "Operations",
         "description": "Facility services (Oracle ERP)"},
        {"type": "AP", "counterparty": "Cobalt Training Institute Ltd", "number": "ORA-AP-55022", "net": 3800,
         "days_ago": 7, "category": "training", "department": "HR", "description": "Training days (Oracle ERP)"},
        {"type": "AP", "counterparty": "Mistral Print & Media SARL", "number": "ORA-AP-55023", "net": 5150,
         "days_ago": 3, "category": "marketing", "department": "Sales",
         "description": "Brochures (Oracle ERP)"}])],
    "workday": [("leave_requests", [
        {"employee": "Emma Lindqvist", "start": 12, "days": 3, "type": "annual"},
        {"employee": "Jonas Keller", "start": 20, "days": 5, "type": "annual"},
        {"employee": "Nadia Haddad", "start": 8, "days": 2, "type": "annual"},
        {"employee": "Yusuf Demir", "start": 30, "days": 4, "type": "annual"},
        {"employee": "Camille Dubois", "start": 16, "days": 1, "type": "other"}])],
    "bamboohr": [("candidates", [
        {"name": "Mirela Stoica", "opening": 0, "stage": "screening"},
        {"name": "Anton Lehtinen", "opening": 3, "stage": "interview"},
        {"name": "Rosa Almeida", "opening": 1, "stage": "applied"},
        {"name": "Koen Verbeek", "opening": 4, "stage": "interview"},
        {"name": "Ilse Brandsma", "opening": 5, "stage": "applied"}])],
    "postgresql": [("suppliers", [
        {"name": "Halden Fasteners AS", "country": "NO", "city": "Bergen", "category": "components",
         "supplies": "Mounting hardware"},
        {"name": "Ravel Calibration Lab SAS", "country": "FR", "city": "Nantes", "category": "professional_services",
         "supplies": "Sensor calibration"},
        {"name": "Tolva Industrial Tapes SL", "country": "ES", "city": "Bilbao", "category": "components",
         "supplies": "Adhesive tapes"},
        {"name": "Wendel Courier Dienste GmbH", "country": "DE", "city": "Hamburg", "category": "logistics",
         "supplies": "Express courier"}])],
    "mysql": [("expenses", [
        {"employee": "Niklas Bauer", "category": "travel", "description": "Customer visit Innsbruck (legacy system)",
         "amount": 312.4, "days_ago": 20},
        {"employee": "Federico Bianchi", "category": "software", "description": "CRM plug-in (legacy system)",
         "amount": 89.0, "days_ago": 18},
        {"employee": "Katarzyna Nowak", "category": "training", "description": "EMC seminar (legacy system)",
         "amount": 420.0, "days_ago": 15},
        {"employee": "Ingrid Larsen", "category": "travel", "description": "Warehouse visit (legacy system)",
         "amount": 176.9, "days_ago": 11},
        {"employee": "Oliver Brandt", "category": "meals", "description": "Candidate lunch (legacy system)",
         "amount": 64.5, "days_ago": 8}])],
    "sqlserver": [("tasks", [
        {"title": "Reconcile asset register with the legacy database", "assignee": "Marco Bellini", "due": 9},
        {"title": "Export warranty records for the Alpine stores", "assignee": "Niklas Bauer", "due": 5},
        {"title": "Archive closed service tickets", "assignee": "Paolo Conti", "due": 14},
        {"title": "Validate serial numbers of sensor batch 9", "assignee": "Lea Fischer", "due": 3}])],
    "teams": [("tasks", [
        {"title": "Follow up on the Meridian escalation call (from the Operations channel)",
         "assignee": "Ingrid Larsen", "due": 2},
        {"title": "Share the Lisbon office floor plan (from the Expansion channel)", "assignee": "Sara Lindholm",
         "due": 4},
        {"title": "Confirm the ISO audit agenda (from the Quality channel)", "assignee": "Paolo Conti", "due": 6}])],
    "outlook": [("documents", [
        {"title": "Email: Meridian Logistics delivery delay notice", "department": "Operations", "type": "other",
         "text": "From: dispatch@meridian.example\nSubject: Delay of Alpine store batches\n\nThe shipment of the "
                 "Alpine store batches is delayed. We will confirm a new delivery window."},
        {"title": "Email: quotation acknowledgement from Vertex IT", "department": "Procurement",
         "type": "quotation", "text": "From: sales@vertex.example\nSubject: Your quotation request\n\nThank you for "
                                      "your request. Our quotation is attached."},
        {"title": "Email: payment reminder from Polaris Test Labs", "department": "Finance", "type": "other",
         "text": "From: accounts@polaris.example\nSubject: Payment reminder\n\nOur invoice for certification "
                 "testing is past its due date."}])],
    "sharepoint": [("documents", [
        {"title": "SharePoint: Quality manual", "department": "Operations", "type": "policy",
         "text": "Quality manual. Scope, responsibilities and audit schedule for the Turin site."},
        {"title": "SharePoint: Sales playbook", "department": "Sales", "type": "policy",
         "text": "Sales playbook. Qualification criteria and discount guidelines."},
        {"title": "SharePoint: IT onboarding guide", "department": "Operations", "type": "policy",
         "text": "IT onboarding guide. Laptop set-up, accounts and security training."},
        {"title": "SharePoint: Supplier audit template", "department": "Procurement", "type": "report",
         "text": "Supplier audit template. Delivery, quality and commercial sections."}])],
    "google_drive": [("documents", [
        {"title": "Drive: Lisbon office floor plan notes", "department": "Operations", "type": "other",
         "text": "Floor plan notes for the Lisbon office: 24 desks, two meeting rooms."},
        {"title": "Drive: Trade-fair checklist", "department": "Sales", "type": "other",
         "text": "Trade-fair checklist: stand, demo kits, brochures, travel."},
        {"title": "Drive: Firmware 4.1 release notes draft", "department": "Engineering", "type": "report",
         "text": "Firmware 4.1 release notes draft: battery life improvements."}])],
}


def fixture_size(key: str) -> int:
    return sum(len(rows) for _, rows in FIXTURES.get(key, []))


def load(core: Core, company_id: str, key: str, today: date, now: str) -> dict[str, int]:
    """Insert the fixture of ``key`` (once). Returns counts per record type; empty if it was already loaded."""
    db = core.db
    tag = f"simulated:{key}"
    created: dict[str, int] = {}

    def lookup(table: str, name: str) -> str | None:
        return db.scalar(f"SELECT id FROM {table} WHERE company_id = ? AND lower(name) = lower(?)",
                         (company_id, name))

    def bump(kind: str) -> None:
        created[kind] = created.get(kind, 0) + 1

    with db.transaction():
        for kind, rows in FIXTURES.get(key, []):
            for row in rows:
                if kind == "customers":
                    if lookup("customers", row["name"]):
                        continue
                    db.insert("customers", {
                        "id": new_id("cus"), "company_id": company_id, "name": row["name"],
                        "country": row["country"], "city": row["city"], "industry": row["industry"],
                        "segment": "Mid-market", "status": "prospect", "source": tag, "created_at": now})
                elif kind == "deals":
                    customer = lookup("customers", row["customer"])
                    if not customer or db.scalar("SELECT 1 FROM deals WHERE company_id = ? AND title = ?",
                                                 (company_id, row["title"])):
                        continue
                    probability = {"lead": 10.0, "qualified": 25.0, "proposal": 50.0, "negotiation": 75.0}
                    db.insert("deals", {
                        "id": new_id("deal"), "company_id": company_id, "customer_id": customer,
                        "title": row["title"], "stage": row["stage"], "value": float(row["value"]),
                        "probability": probability[row["stage"]],
                        "expected_close": (today + timedelta(days=row["close"])).isoformat(),
                        "created_date": today.isoformat(), "source": tag, "updated_at": now})
                elif kind == "suppliers":
                    if lookup("suppliers", row["name"]):
                        continue
                    db.insert("suppliers", {
                        "id": new_id("sup"), "company_id": company_id, "name": row["name"],
                        "country": row["country"], "city": row["city"], "category": row["category"],
                        "supplies": row["supplies"], "source": tag, "created_at": now})
                elif kind == "purchase_orders":
                    supplier = lookup("suppliers", row["supplier"])
                    department = lookup("departments", row["department"])
                    if not supplier or db.scalar("SELECT 1 FROM purchase_orders WHERE company_id = ? AND title = ?",
                                                 (company_id, row["title"])):
                        continue
                    pid = new_id("po")
                    net = r2(row["quantity"] * row["price"])
                    ordered = today - timedelta(days=row["days_ago"])
                    number = "SAP-" + row["title"].split(":")[0].split()[-1]
                    db.insert("purchase_orders", {
                        "id": pid, "company_id": company_id, "number": number, "supplier_id": supplier,
                        "department_id": department, "title": row["title"], "category": row["category"],
                        "order_date": ordered.isoformat(), "expected_date": (ordered + timedelta(days=14)).isoformat(),
                        "status": row["status"], "net": net, "vat": r2(net * 0.22), "total": r2(net * 1.22),
                        "issued_at": now, "source": tag, "created_at": now, "updated_at": now})
                    db.insert("po_lines", {
                        "id": new_id("pol"), "company_id": company_id, "po_id": pid,
                        "description": row["title"].split(": ", 1)[-1], "quantity": float(row["quantity"]),
                        "unit_price": float(row["price"]), "amount": net,
                        "received_quantity": float(row["quantity"]) if row["status"] == "received" else 0.0})
                elif kind == "invoices":
                    table = "customers" if row["type"] == "AR" else "suppliers"
                    party = lookup(table, row["counterparty"])
                    if db.scalar("SELECT 1 FROM invoices WHERE company_id = ? AND number = ?",
                                 (company_id, row["number"])):
                        continue
                    issued = today - timedelta(days=row["days_ago"])
                    net = r2(row["net"])
                    dept = lookup("departments", row.get("department", "Sales"))
                    invoice = {
                        "id": new_id("inv"), "company_id": company_id, "type": row["type"], "number": row["number"],
                        "customer_id": party if row["type"] == "AR" else None,
                        "supplier_id": party if row["type"] == "AP" else None, "counterparty": row["counterparty"],
                        "issue_date": issued.isoformat(), "due_date": (issued + timedelta(days=30)).isoformat(),
                        "net": net, "vat": r2(net * 0.22), "total": r2(net * 1.22), "paid_amount": 0.0,
                        "status": "sent", "department_id": dept, "category": row["category"],
                        "description": row["description"], "payment_terms": "Net 30", "source": tag,
                        "created_at": now, "updated_at": now}
                    db.insert("invoices", invoice)
                    db.insert("invoice_lines", {
                        "id": new_id("inl"), "company_id": company_id, "invoice_id": invoice["id"],
                        "description": row["description"], "quantity": 1.0, "unit_price": net, "amount": net})
                    core.finance.post(company_id, invoice["issue_date"], ledger.invoice_lines(invoice),
                                      f"{row['type']} invoice {row['number']} (simulated)", "invoice", invoice["id"],
                                      dept, tag)
                elif kind == "expenses":
                    person = db.one("SELECT id, department_id FROM employees WHERE company_id = ? AND name = ?",
                                    (company_id, row["employee"]))
                    if not person or db.scalar("SELECT 1 FROM expenses WHERE company_id = ? AND description = ?",
                                               (company_id, row["description"])):
                        continue
                    when = (today - timedelta(days=row["days_ago"])).isoformat()
                    xid = new_id("exp")
                    db.insert("expenses", {
                        "id": xid, "company_id": company_id, "number": f"SIM-{xid[-6:].upper()}",
                        "employee_id": person["id"], "department_id": person["department_id"],
                        "category": row["category"], "description": row["description"],
                        "merchant": row["description"], "date": when, "amount": r2(row["amount"]),
                        "status": "reimbursed", "source": tag, "created_at": now, "updated_at": now})
                    core.finance.post(company_id, when, ledger.expense_lines(row["category"], row["amount"]),
                                      f"Expense {row['description']} (simulated)", "expense", xid,
                                      person["department_id"], tag)
                    core.finance.post(company_id, when, ledger.reimbursement_lines(row["amount"]),
                                      f"Reimbursement {row['description']} (simulated)", "reimbursement", xid,
                                      person["department_id"], tag)
                elif kind == "leave_requests":
                    person = lookup("employees", row["employee"])
                    start = today + timedelta(days=row["start"])
                    while start.weekday() >= 5:
                        start += timedelta(days=1)
                    if not person or db.scalar(
                            "SELECT 1 FROM leave_requests WHERE company_id = ? AND employee_id = ? AND source = ?",
                            (company_id, person, tag)):
                        continue
                    lid = new_id("lv")
                    db.insert("leave_requests", {
                        "id": lid, "company_id": company_id, "number": f"SIM-{lid[-6:].upper()}",
                        "employee_id": person, "leave_type": row["type"], "start_date": start.isoformat(),
                        "end_date": (start + timedelta(days=row["days"] - 1)).isoformat(),
                        "days": float(row["days"]), "reason": "Synchronised from Workday (simulated)",
                        "status": "approved", "source": tag, "created_at": now, "decided_at": now})
                elif kind == "candidates":
                    openings = db.all("SELECT id FROM job_openings WHERE company_id = ? ORDER BY opened_date",
                                      (company_id,))
                    if not openings or db.scalar("SELECT 1 FROM candidates WHERE company_id = ? AND name = ?",
                                                 (company_id, row["name"])):
                        continue
                    db.insert("candidates", {
                        "id": new_id("cand"), "company_id": company_id,
                        "opening_id": openings[row["opening"] % len(openings)]["id"], "name": row["name"],
                        "email": row["name"].lower().replace(" ", ".") + "@candidates.example",
                        "stage": row["stage"], "channel": "job_board", "applied_date": today.isoformat(),
                        "rating": 3, "source": tag, "updated_at": now})
                elif kind == "tasks":
                    person = lookup("employees", row["assignee"])
                    if db.scalar("SELECT 1 FROM tasks WHERE company_id = ? AND title = ?",
                                 (company_id, row["title"])):
                        continue
                    tid = new_id("tsk")
                    db.insert("tasks", {
                        "id": tid, "company_id": company_id, "number": f"SIM-{tid[-6:].upper()}",
                        "title": row["title"], "assignee_id": person, "status": "todo", "priority": "medium",
                        "due_date": (today + timedelta(days=row["due"])).isoformat(), "source": tag,
                        "created_at": now, "updated_at": now})
                elif kind == "documents":
                    if db.scalar("SELECT 1 FROM documents WHERE company_id = ? AND title = ?",
                                 (company_id, row["title"])):
                        continue
                    doc_id = new_id("doc")
                    body = row["text"] + "\n"
                    (core.settings.files_dir / f"{doc_id}.txt").write_text(body, encoding="utf-8", newline="\n")
                    db.insert("documents", {
                        "id": doc_id, "company_id": company_id, "title": row["title"],
                        "filename": f"{doc_id}.txt", "ext": ".txt", "size": len(body.encode("utf-8")),
                        "doc_type": row["type"], "department_id": lookup("departments", row["department"]),
                        "classification": "internal", "text": body, "source": tag, "created_at": now})
                else:
                    continue
                bump(kind)
    return created
