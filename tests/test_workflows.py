"""Workflow engine: template runs, approval pause and resume, failure recording, permissions and the editor."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from enterpriseos.core import Core
from enterpriseos.workflows.engine import validate_graph
from enterpriseos.workflows.templates import TEMPLATES

from .conftest import error_code


def last_run(core: Core, subject_id: str) -> dict:
    row = core.db.one("SELECT id FROM workflow_runs WHERE subject_id = ? ORDER BY rowid DESC LIMIT 1", (subject_id,))
    assert row is not None, "no workflow run was started"
    return row


def steps(run: dict) -> list[tuple[str, str]]:
    return [(step["node_id"], step["status"]) for step in run["steps"]]


def open_order(core: Core) -> dict:
    """An issued purchase order for goods that has no delivery receipt and no invoice yet, and its supplier."""
    row = core.db.one(
        "SELECT o.id, o.number, o.net, s.name AS supplier FROM purchase_orders o JOIN suppliers s "
        "ON s.id = o.supplier_id WHERE o.status = 'issued' AND o.category = 'components' AND NOT EXISTS "
        "(SELECT 1 FROM invoices i WHERE i.po_id = o.id)")
    assert row is not None
    return row


def receive_goods(core: Core, buyer: TestClient, order: dict) -> None:
    for delivery in core.db.all("SELECT id FROM deliveries WHERE po_id = ? AND actual_date IS NULL", (order["id"],)):
        response = buyer.post(f"/api/procurement/deliveries/{delivery['id']}/receive", json={})
        assert response.status_code == 200, response.text


# ---------------------------------------------------------------------------------------------- definitions
def test_the_seven_templates_are_installed_with_a_run_history(ro_login: Callable[[str], TestClient]) -> None:
    flows = ro_login("finance").get("/api/workflows").json()
    assert {f["template_key"] for f in flows} == {t["key"] for t in TEMPLATES} and len(flows) == 7
    assert all(f["active"] and f["trigger_label"] and f["steps"] and f["run_count"] > 0 for f in flows)
    by_key = {f["template_key"]: f for f in flows}
    assert by_key["invoice_processing"]["failed_count"] == 2
    assert by_key["leave_management"]["waiting_count"] == 8
    assert [f["template_key"] for f in flows if f["can_run"]] == [
        "expense_approval", "invoice_processing", "monthly_financial_reporting"]
    detail = ro_login("finance").get("/api/workflows/wf_invoice_processing").json()
    assert [n["label"] for n in detail["graph"]["nodes"]][1:6] == [
        "Extract information", "Validate invoice", "Match purchase order", "Request approval",
        "Update finance records"]
    failed = ro_login("finance").get("/api/workflows/runs", params={"status": "failed",
                                                                    "workflow_id": "wf_invoice_processing"}).json()
    assert failed["total"] == 2 and all("No matching purchase order" in r["error"] for r in failed["items"])


def test_every_template_graph_is_valid() -> None:
    for template in TEMPLATES:
        graph = validate_graph(template["graph"])
        assert len(graph["nodes"]) == len(template["graph"]["nodes"])


def test_run_details_are_hidden_from_people_who_may_not_read_the_domain(
        ro_login: Callable[[str], TestClient]) -> None:
    runs = ro_login("employee").get("/api/workflows/runs", params={"page_size": 200}).json()["items"]
    assert runs and all(r["restricted"] for r in runs)
    assert all(r["subject_label"] is None and r["error"] is None and r["context"] is None for r in runs)
    detail = ro_login("employee").get(f"/api/workflows/runs/{runs[0]['id']}").json()
    assert all(step["output"] is None and step["error"] is None for step in detail["steps"])
    finance = ro_login("finance").get("/api/workflows/runs", params={"page_size": 200}).json()["items"]
    assert any(r["restricted"] for r in finance) and any(not r["restricted"] and r["subject_label"] for r in finance)
    assert all(r["restricted"] == (r["category"] == "hr") for r in finance), "finance reads procurement too"


def test_a_new_company_gets_the_templates_and_no_history(login: Callable[[str], TestClient]) -> None:
    tom = login("employee")
    company = tom.post("/api/companies", json={"name": "Becker Consulting"}).json()
    assert tom.post("/api/auth/switch-company", json={"company_id": company["id"]}).status_code == 200
    flows = tom.get("/api/workflows").json()
    assert len(flows) == 7 and all(f["run_count"] == 0 and f["can_manage"] for f in flows)
    assert tom.get("/api/workflows/runs").json()["total"] == 0
    assert tom.get("/api/workflows/wf_invoice_processing").status_code == 404, "ids of another company are unknown"


# ---------------------------------------------------------------------------------------------- manual runs
def test_supplier_evaluation_takes_the_branch_the_data_supports(login: Callable[[str], TestClient]) -> None:
    buyer = login("procurement")
    weak = buyer.post("/api/workflows/wf_supplier_evaluation/run", json={"record": "Meridian Logistics"}).json()
    assert weak["status"] == "completed" and weak["context"]["score"] < 70
    assert steps(weak) == [("trigger", "completed"), ("evaluate", "completed"), ("check", "completed"),
                           ("review", "completed"), ("end", "completed")]
    strong = buyer.post("/api/workflows/wf_supplier_evaluation/run", json={"record": "Helvetia Components AG"}).json()
    assert strong["context"]["score"] >= 70 and ("review", "completed") not in steps(strong)
    notified = buyer.get("/api/notifications").json()["items"]
    assert any(n["title"] == "Supplier review needed" for n in notified)
    assert buyer.post("/api/workflows/wf_supplier_evaluation/run", json={}).status_code == 422
    assert buyer.post("/api/workflows/wf_supplier_evaluation/run", json={"record": "Nobody Ltd"}).status_code == 404


def test_monthly_report_runs_for_finance_and_fails_for_a_role_that_may_not_read_finance(
        login: Callable[[str], TestClient], core: Core) -> None:
    finance, admin = login("finance"), login("admin")
    run = finance.post("/api/workflows/wf_monthly_financial_reporting/run", json={}).json()
    assert run["status"] == "completed" and run["started_by_name"] == "Sofia Ricci"
    document = core.db.one("SELECT * FROM documents WHERE id = ?", (run["context"]["document_id"],))
    assert document["source"] == "workflow" and document["doc_type"] == "report"
    assert document["title"] == "Financial report: October 2026"
    # The administrator may start any workflow, but each step runs with the administrator's own permissions.
    denied = admin.post("/api/workflows/wf_monthly_financial_reporting/run", json={}).json()
    assert denied["status"] == "failed"
    assert steps(denied) == [("trigger", "completed"), ("report", "failed")]
    assert denied["steps"][1]["error"] == "Your role (administrator) is not allowed to see financial reports."
    audit = core.db.all("SELECT action, result, channel FROM audit_log WHERE user_id = 'usr_marco_bellini' "
                        "ORDER BY seq DESC LIMIT 2")
    assert {(a["action"], a["result"], a["channel"]) for a in audit} == {
        ("workflows.run", "failed", "workflow"), ("finance.report.read", "denied", "workflow")}
    assert any(n["title"] == "Workflow failed: Monthly financial reporting"
               for n in admin.get("/api/notifications").json()["items"])


def test_running_a_workflow_needs_the_permission_for_its_category(login: Callable[[str], TestClient],
                                                                  core: Core) -> None:
    for user in ("employee", "hr", "executive", "procurement"):
        response = login(user).post("/api/workflows/wf_monthly_financial_reporting/run", json={})
        assert response.status_code == 403 and error_code(response) == "permission_denied", user
    assert core.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'workflows.run' AND result = 'denied'") == 4
    assert login("employee").post("/api/workflows", json={"template_key": "leave_management"}).status_code == 403


# ---------------------------------------------------------------------------------------------- event runs
def test_invoice_processing_pauses_for_approval_and_resumes(login: Callable[[str], TestClient], core: Core) -> None:
    finance = login("finance")
    order = open_order(core)
    invoice = finance.post("/api/finance/invoices", json={
        "type": "AP", "counterparty": order["supplier"], "number": "SUP-7001", "net": order["net"],
        "description": "Delivery invoice"}).json()
    early = finance.get(f"/api/workflows/runs/{last_run(core, invoice['id'])['id']}").json()
    assert early["status"] == "failed" and early["trigger"] == "event:invoice.created"
    assert early["error"] == f"Goods for {order['number']} have not been received yet; the invoice cannot be matched."
    # Three-way match: once the delivery is received, the same invoice passes when the workflow is run on it.
    receive_goods(core, login("procurement"), order)
    run = finance.post("/api/workflows/wf_invoice_processing/run", json={"record": "SUP-7001"}).json()
    run_id = run["id"]
    assert run["status"] == "waiting_approval" and run["trigger"] == "manual"
    assert steps(run) == [("trigger", "completed"), ("extract", "completed"), ("validate", "completed"),
                          ("match", "completed"), ("approve", "waiting")]
    assert run["context"]["po_number"] == order["number"]
    # The workflow could only ask: the invoice is still a draft and nothing is in the ledger.
    assert core.db.scalar("SELECT status FROM invoices WHERE id = ?", (invoice["id"],)) == "draft"
    assert core.db.scalar("SELECT COUNT(*) FROM ledger_entries WHERE source_id = ?", (invoice["id"],)) == 0
    request = core.db.one("SELECT * FROM approval_requests WHERE id = ?", (run["waiting_approval_id"],))
    assert request["status"] == "pending" and request["request_type"] == "invoice"
    assert login("admin").post(f"/api/approvals/{request['id']}/decide",
                               json={"decision": "approve"}).status_code == 403
    # Sofia started this run, so the request is hers and she cannot approve it herself; it escalates.
    own = finance.post(f"/api/approvals/{request['id']}/decide", json={"decision": "approve"})
    assert own.status_code == 403
    assert login("executive").post(f"/api/approvals/{request['id']}/decide",
                                   json={"decision": "approve"}).status_code == 200
    done = finance.get(f"/api/workflows/runs/{run_id}").json()
    assert done["status"] == "completed" and done["finished_at"]
    assert steps(done)[4:] == [("approve", "completed"), ("post", "completed"), ("notify", "completed"),
                               ("end", "completed")]
    posted = core.db.one("SELECT status, po_id FROM invoices WHERE id = ?", (invoice["id"],))
    assert posted == {"status": "sent", "po_id": order["id"]}
    assert core.db.scalar("SELECT COUNT(*) FROM ledger_entries WHERE source_id = ?", (invoice["id"],)) == 3


def test_a_rejected_approval_ends_the_run(login: Callable[[str], TestClient], core: Core) -> None:
    finance = login("finance")
    order = open_order(core)
    receive_goods(core, login("procurement"), order)
    invoice = finance.post("/api/finance/invoices", json={
        "type": "AP", "counterparty": order["supplier"], "number": "SUP-7002", "net": order["net"]}).json()
    run_id = last_run(core, invoice["id"])["id"]
    request_id = finance.get(f"/api/workflows/runs/{run_id}").json()["waiting_approval_id"]
    finance.post(f"/api/approvals/{request_id}/decide", json={"decision": "reject", "comment": "Wrong amount"})
    run = finance.get(f"/api/workflows/runs/{run_id}").json()
    assert run["status"] == "rejected" and "was rejected" in run["error"]
    assert steps(run)[-1] == ("approve", "rejected")
    assert core.db.scalar("SELECT status FROM invoices WHERE id = ?", (invoice["id"],)) == "draft"


def test_a_failing_step_is_recorded_with_its_error(login: Callable[[str], TestClient], core: Core) -> None:
    finance = login("finance")
    invoice = finance.post("/api/finance/invoices", json={
        "type": "AP", "counterparty": "Nordlicht Cloud GmbH", "number": "NC-55", "net": 777.77}).json()
    run = finance.get(f"/api/workflows/runs/{last_run(core, invoice['id'])['id']}").json()
    assert run["status"] == "failed"
    assert run["error"] == "No matching purchase order for invoice NC-55 from Nordlicht Cloud GmbH."
    assert steps(run)[-1] == ("match", "failed") and run["steps"][-1]["error"] == run["error"]
    assert any(n["title"] == "Workflow failed: Invoice processing"
               for n in finance.get("/api/notifications").json()["items"])
    listed = finance.get("/api/workflows/runs", params={"status": "failed"}).json()["items"]
    assert listed[0]["id"] == run["id"]
    # A receivable, or an invoice posted directly, is not an "invoice received" event.
    before = core.db.scalar("SELECT COUNT(*) FROM workflow_runs")
    finance.post("/api/finance/invoices", json={"type": "AR", "counterparty": "Alpine Retail Group", "net": 10})
    assert core.db.scalar("SELECT COUNT(*) FROM workflow_runs") == before


def test_leave_request_starts_the_leave_workflow_and_the_manager_decides(login: Callable[[str], TestClient],
                                                                         core: Core) -> None:
    employee, manager, hr = login("employee"), login("engineering_manager"), login("hr")
    outcome = employee.post("/api/hr/leave", json={"leave_type": "annual", "start_date": "2026-12-14",
                                                   "end_date": "2026-12-15", "reason": "Family"}).json()
    leave_id = outcome["record"]["id"]
    run_id = last_run(core, leave_id)["id"]
    waiting = hr.get(f"/api/workflows/runs/{run_id}").json()
    assert waiting["status"] == "waiting_approval" and waiting["context"]["remaining_days"] > 0
    assert employee.get(f"/api/workflows/runs/{run_id}").json()["restricted"] is True
    request_id = waiting["waiting_approval_id"]
    assert employee.post(f"/api/approvals/{request_id}/decide", json={"decision": "approve"}).status_code == 403
    assert manager.post(f"/api/approvals/{request_id}/decide", json={"decision": "approve"}).status_code == 200
    done = hr.get(f"/api/workflows/runs/{run_id}").json()
    assert done["status"] == "completed" and steps(done)[-2:] == [("notify", "completed"), ("end", "completed")]
    assert core.db.scalar("SELECT status FROM leave_requests WHERE id = ?", (leave_id,)) == "approved"
    assert any(n["kind"] == "workflow" for n in employee.get("/api/notifications").json()["items"])


def test_small_expense_and_new_hire_run_to_completion(login: Callable[[str], TestClient], core: Core) -> None:
    expense = login("employee").post("/api/finance/expenses", json={
        "amount": 80, "category": "travel", "description": "Taxi to client", "date": "2026-11-17"}).json()
    run = login("finance").get(f"/api/workflows/runs/{last_run(core, expense['record']['id'])['id']}").json()
    assert run["status"] == "completed" and run["context"]["approval_status"] == "approved"
    hired = login("hr").post("/api/hr/employees", json={
        "name": "Greta Lindqvist", "email": "greta.lindqvist@novatech.example", "department_id": "dep_engineering",
        "title": "Software Engineer", "hire_date": "2026-12-01", "salary": 52000})
    assert hired.status_code == 200, hired.text
    onboarding = login("hr").get(f"/api/workflows/runs/{last_run(core, hired.json()['id'])['id']}").json()
    assert onboarding["status"] == "completed" and onboarding["context"]["tasks_created"] > 0
    assert core.db.scalar("SELECT COUNT(*) FROM onboarding_tasks WHERE employee_id = ?", (hired.json()["id"],)) \
        == onboarding["context"]["tasks_created"]


# ---------------------------------------------------------------------------------------------- editor
def test_graph_validation_names_the_problem(login: Callable[[str], TestClient]) -> None:
    admin = login("admin")
    end = {"id": "end", "type": "end", "label": "Done"}
    trigger = {"id": "t", "type": "trigger", "label": "Start"}
    step = {"id": "a", "type": "action", "label": "Notify", "action": "notify.role", "config": {"role": "executive"}}
    cases = [
        ({"nodes": [step, end], "edges": [{"source": "a", "target": "end"}]}, "exactly one trigger"),
        ({"nodes": [trigger, {**step, "action": "nope"}, end], "edges": []}, "needs one of these action steps"),
        ({"nodes": [trigger, step, end], "edges": [{"source": "t", "target": "a"}]}, "exactly one outgoing"),
        ({"nodes": [trigger, step, {**step, "id": "b"}, end],
          "edges": [{"source": "t", "target": "a"}, {"source": "a", "target": "b"}, {"source": "b", "target": "a"}]},
         "loop"),
        ({"nodes": [trigger, {"id": "c", "type": "condition", "label": "Check"}, end],
          "edges": [{"source": "t", "target": "c"}, {"source": "c", "target": "end"}]}, "true or false"),
    ]
    for graph, expected in cases:
        response = admin.post("/api/workflows/validate", json=graph)
        assert response.status_code == 422 and expected in response.json()["error"]["message"], expected
    good = {"nodes": [trigger, step, end],
            "edges": [{"source": "t", "target": "a"}, {"source": "a", "target": "end"}]}
    assert admin.post("/api/workflows/validate", json=good).json()["valid"] is True


def test_create_edit_deactivate_and_delete(login: Callable[[str], TestClient], core: Core) -> None:
    admin, employee = login("admin"), login("employee")
    catalogue = admin.get("/api/workflows/catalogue").json()
    assert len(catalogue["templates"]) == 7 and {a["type"] for a in catalogue["actions"]} == {"action", "approval"}
    copy = admin.post("/api/workflows", json={"template_key": "leave_management", "name": "Leave (strict)"}).json()
    assert copy["active"] is False and copy["template_key"] is None and copy["category"] == "hr"
    renamed = admin.patch(f"/api/workflows/{copy['id']}", json={"name": "Leave review", "active": True}).json()
    assert renamed["name"] == "Leave review" and renamed["active"] is True
    # Two active workflows on the same event both start.
    outcome = employee.post("/api/hr/leave", json={"leave_type": "annual", "start_date": "2026-12-21",
                                                   "end_date": "2026-12-21"}).json()
    assert core.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE subject_id = ?", (outcome["record"]["id"],)) == 2
    assert admin.delete(f"/api/workflows/{copy['id']}").status_code == 409, "a run is waiting for approval"
    admin.patch("/api/workflows/wf_leave_management", json={"active": False})
    admin.patch(f"/api/workflows/{copy['id']}", json={"active": False})
    later = employee.post("/api/hr/leave", json={"leave_type": "annual", "start_date": "2026-12-22",
                                                 "end_date": "2026-12-22"}).json()
    assert core.db.scalar("SELECT COUNT(*) FROM workflow_runs WHERE subject_id = ?", (later["record"]["id"],)) == 0
    fresh = admin.post("/api/workflows", json={"name": "Tell executives", "category": "general", "graph": {
        "nodes": [{"id": "t", "type": "trigger", "label": "Start"},
                  {"id": "a", "type": "action", "label": "Notify", "action": "notify.role",
                   "config": {"role": "executive", "title": "Hello from a workflow"}},
                  {"id": "end", "type": "end", "label": "Done"}],
        "edges": [{"source": "t", "target": "a"}, {"source": "a", "target": "end"}]}}).json()
    run = admin.post(f"/api/workflows/{fresh['id']}/run", json={}).json()
    assert run["status"] == "completed"
    assert any(n["title"] == "Hello from a workflow"
               for n in login("executive").get("/api/notifications").json()["items"])
    assert admin.delete(f"/api/workflows/{fresh['id']}").json()["deleted"] is True
    assert admin.get(f"/api/workflows/runs/{run['id']}").status_code == 200, "run history is kept"


def test_the_agent_runs_a_workflow_after_confirmation(login: Callable[[str], TestClient]) -> None:
    buyer = login("procurement")
    asked = buyer.post("/api/agent/ask", params={"stream": "false"}, json={
        "text": "Run the supplier evaluation workflow for Meridian Logistics"}).json()["run"]
    assert asked["intent"] == "workflows.run" and asked["status"] == "awaiting_confirmation"
    done = buyer.post(f"/api/agent/runs/{asked['id']}/confirm", json={"token": asked["confirmation"]["token"]}).json()
    assert done["run"]["status"] == "completed"
    assert "Supplier evaluation on Meridian Logistics S.r.l. completed" in done["run"]["reply"]
