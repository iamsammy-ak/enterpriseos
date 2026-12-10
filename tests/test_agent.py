"""The agent: every example from the brief, declined and incomplete requests, previews with bound confirmations,
permission enforcement through tools, the event stream and the optional model path (fake provider only)."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from enterpriseos.agent.narrate import unsupported
from enterpriseos.agent.schemas import STAGES
from enterpriseos.agent.tools import registry
from enterpriseos.core import Core
from enterpriseos.llm.base import BaseChatModel, ChatTurn, LLMError

from .conftest import USERS, client_for, sse_events

Login = Callable[[str], TestClient]

# (who asks, the request from the brief, the tool that must answer, a block type the answer must contain)
BRIEF_EXAMPLES = [
    ("finance", "Show me the outstanding invoices for this month.", "finance.list_invoices", "table"),
    ("finance", "Compare actual expenditure with our quarterly budget.", "finance.budget_vs_actual", "table"),
    ("finance", "Prepare a financial report for management.", "finance.financial_report", "report"),
    ("hr", "Show me employees currently on leave.", "hr.on_leave", "table"),
    ("hr", "Prepare the monthly attendance report.", "hr.attendance_report", "table"),
    ("hr", "How many employees joined this quarter?", "hr.new_joiners", "kpis"),
    ("procurement", "Compare our three latest supplier quotations.", "procurement.compare_quotations", "comparison"),
    ("employee", "Create a purchase requisition for 20 monitors.", "procurement.create_requisition", "record"),
    ("procurement", "Show all pending purchase orders.", "procurement.list_purchase_orders", "table"),
    ("executive", "Which projects are delayed?", "operations.delayed_projects", "table"),
    ("executive", "Identify operational bottlenecks.", "operations.bottlenecks", "table"),
    ("executive", "Prepare a weekly operational report.", "operations.weekly_report", "report"),
    ("finance", "Show me how recruitment expenditure has affected our quarterly budget.",
     "cross.recruitment_vs_budget", "table"),
    ("finance", "Compare employee headcount growth with revenue growth.", "cross.headcount_vs_revenue", "chart"),
    ("finance", "Identify suppliers with overdue deliveries and outstanding invoices.", "cross.supplier_risk",
     "table"),
]


def ask(client: TestClient, text: str, **body: Any) -> dict:
    response = client.post("/api/agent/ask", params={"stream": "false"}, json={"text": text, **body})
    assert response.status_code == 200, response.text
    return response.json()


def rows_of(run: dict) -> int:
    return sum(len(block.get("rows") or []) for block in run["blocks"] if block["type"] in ("table", "comparison"))


# ---------------------------------------------------------------------------------------------- brief examples
@pytest.mark.parametrize(("user", "text", "tool", "block"), BRIEF_EXAMPLES, ids=[c[2] for c in BRIEF_EXAMPLES])
def test_brief_example(user: str, text: str, tool: str, block: str, login: Login) -> None:
    run = ask(login(user), text)["run"]
    assert run["intent"] == tool and run["status"] == "completed", run["reply"]
    assert [t["name"] for t in run["tools"]] == [tool] and run["tools"][0]["status"] == "executed"
    assert [s["key"] for s in run["stages"]] == [key for key, _ in STAGES] and len(run["stages"]) == 9
    assert all(s["status"] == "ok" for s in run["stages"]), [(s["key"], s["status"]) for s in run["stages"]]
    assert block in [b["type"] for b in run["blocks"]]
    assert run["plan"] and run["data_accessed"] and run["engine"] == "deterministic"
    assert all(check["ok"] for check in run["tools"][0]["checks"])
    if block != "report":
        assert run["tools"][0]["checks"], "nothing was verified"
    assert unsupported(run["reply"], run["blocks"], text) == [], "the reply cites a figure that is not in the result"
    if block in ("table", "comparison"):
        assert rows_of(run) > 0


def test_brief_answers_match_the_records(login: Login, core: Core) -> None:
    on_leave = ask(login("hr"), "Show me employees currently on leave.")["run"]
    assert "6 people are on leave today" in on_leave["reply"] and rows_of(on_leave) == 6
    joined = ask(login("hr"), "How many employees joined this quarter?")["run"]
    count = core.db.scalar("SELECT COUNT(*) FROM employees WHERE hire_date BETWEEN '2026-10-01' AND '2026-11-18'")
    assert joined["reply"].startswith(f"{count} employees joined in Q4 2026")
    risk = ask(login("finance"), "Identify suppliers with overdue deliveries and outstanding invoices.")["run"]
    assert "Meridian Logistics S.r.l." in risk["reply"] and "contract ends in 40 days" in risk["reply"]
    recruitment = ask(login("finance"), "Show me how recruitment expenditure has affected our quarterly budget.")
    assert "EUR 7,200 (12%) over budget" in recruitment["run"]["reply"]
    delayed = ask(login("executive"), "Which projects are delayed?")["run"]
    late = core.projects.delayed_projects(core.auth.principal(USERS["executive"], "novatech"))
    assert rows_of(delayed) >= len(late["delayed"]) == 2
    assert all(project["name"] in delayed["reply"] for project in late["delayed"])


# ---------------------------------------------------------------------------------------------- declined, incomplete
@pytest.mark.parametrize("text", ["What is the meaning of life?", "Write me a poem about spring",
                                  "asdf qwerty zxcv", "Book a flight to Lisbon for Monday"])
def test_unknown_requests_are_declined_without_guessing(text: str, login: Login) -> None:
    run = ask(login("employee"), text)["run"]
    assert run["status"] == "completed" and run["outcome"] == "not_understood" and run["intent"] is None
    assert run["tools"] == [] and run["stages"][0]["status"] == "failed"
    assert "have not done anything" in run["reply"] and len(run["suggestions"]) == 3


def test_typos_are_tolerated(login: Login) -> None:
    assert ask(login("hr"), "show me employes curently on leave")["run"]["intent"] == "hr.on_leave"
    assert ask(login("finance"), "outstanding invoces this month")["run"]["intent"] == "finance.list_invoices"


def test_a_missing_detail_becomes_a_question_and_the_answer_continues(login: Login, core: Core) -> None:
    tom = login("employee")
    first = ask(tom, "Create a purchase requisition")
    run = first["run"]
    assert run["status"] == "needs_input" and run["blocks"][0]["type"] == "question"
    question = run["blocks"][0]
    assert question["field"] == "item_id" and len(question["options"]) > 3
    before = core.db.scalar("SELECT COUNT(*) FROM purchase_requisitions")
    monitor = next(o for o in question["options"] if "monitor" in o["label"].lower())
    second = ask(tom, "", conversation_id=first["conversation_id"],
                 answer={"run_id": run["id"], "field": "item_id", "value": monitor["value"], "label": monitor["label"]})
    follow = second["run"]
    if follow["status"] == "needs_input":  # the quantity is asked next
        assert follow["blocks"][0]["field"] == "quantity"
        follow = ask(tom, "3", conversation_id=first["conversation_id"])["run"]
    assert follow["status"] == "completed" and follow["outcome"] == "drafted", follow["reply"]
    assert core.db.scalar("SELECT COUNT(*) FROM purchase_requisitions") == before + 1
    created = core.db.one("SELECT status, source, requester_id FROM purchase_requisitions ORDER BY rowid DESC LIMIT 1")
    assert created == {"status": "draft", "source": "agent", "requester_id": "emp_tom_becker"}


# ---------------------------------------------------------------------------------------------- the PO example
def test_purchase_order_example_end_to_end(login: Login, core: Core) -> None:
    stefan, luca = login("buyer"), login("procurement")
    orders = core.db.scalar("SELECT COUNT(*) FROM purchase_orders")
    preview = ask(stefan, "Create a purchase order for 10 laptops.")["run"]
    assert preview["intent"] == "procurement.create_purchase_order"
    assert preview["status"] == "awaiting_confirmation" and preview["tools"][0]["status"] == "previewed"
    assert [step["text"] for step in preview["plan"]] == [
        "Identify the procurement department.", "Find approved suppliers.", "Retrieve the selected quotation.",
        "Calculate purchase value.", "Check the user's approval authority.", "Prepare the purchase order.",
        "Request approval if required.", "Execute the authorized action.",
        "Show you exactly what would be written and wait for your confirmation.", "Record the operation."]
    block = preview["blocks"][0]
    assert block["type"] == "action_preview" and block["risk"] == "high"
    assert block["approval"]["required"] and block["approval"]["steps"][0]["approvers"] == ["Luca Ferraro"]
    assert block["approval"]["policy_rule"] == "Purchase order, up to EUR 25,000: Procurement Manager"
    assert core.db.scalar("SELECT COUNT(*) FROM purchase_orders") == orders, "a preview writes nothing"

    done = stefan.post(f"/api/agent/runs/{preview['id']}/confirm",
                       json={"token": preview["confirmation"]["token"]}).json()["run"]
    assert done["status"] == "awaiting_approval" and done["approval_status"] == "pending"
    order = core.db.one("SELECT * FROM purchase_orders ORDER BY rowid DESC LIMIT 1")
    assert order["status"] == "pending_approval" and order["source"] == "agent" and order["net"] == 11800.0
    request = core.db.one("SELECT * FROM approval_requests WHERE id = ?", (done["approval_request_id"],))
    assert request["subject_id"] == order["id"] and request["status"] == "pending"
    assert request["requester_id"] == "emp_stefan_novak"

    # The agent cannot approve for the requester, and issuing is refused until someone else approved.
    mine = ask(stefan, f"Approve {order['number']}")["run"]
    assert mine["status"] in ("denied", "failed", "completed") and core.db.scalar(
        "SELECT status FROM approval_requests WHERE id = ?", (request["id"],)) == "pending"
    assert ask(stefan, f"Issue purchase order {order['number']}")["run"]["status"] == "denied"
    early = ask(luca, f"Issue purchase order {order['number']}")["run"]
    if early["status"] == "awaiting_confirmation":
        early = luca.post(f"/api/agent/runs/{early['id']}/confirm",
                          json={"token": early["confirmation"]["token"]}).json()["run"]
    assert early["status"] == "failed" and "approved" in early["reply"]
    assert core.db.scalar("SELECT status FROM purchase_orders WHERE id = ?", (order["id"],)) == "pending_approval"

    queue = ask(luca, "What is waiting for my approval?")["run"]
    assert queue["intent"] == "approvals.my_queue" and order["number"] in json.dumps(queue["blocks"])
    approve = ask(luca, f"Approve {order['number']}")["run"]
    assert approve["status"] == "awaiting_confirmation" and approve["blocks"][0]["risk"] == "high"
    approved = luca.post(f"/api/agent/runs/{approve['id']}/confirm",
                         json={"token": approve["confirmation"]["token"]}).json()["run"]
    assert approved["status"] == "completed"
    assert core.db.scalar("SELECT status FROM purchase_orders WHERE id = ?", (order["id"],)) == "approved"

    issue = ask(luca, f"Issue purchase order {order['number']}")["run"]
    assert issue["status"] == "awaiting_confirmation"
    issued = luca.post(f"/api/agent/runs/{issue['id']}/confirm",
                         json={"token": issue["confirmation"]["token"]}).json()["run"]
    assert issued["status"] == "completed"
    assert core.db.scalar("SELECT status FROM purchase_orders WHERE id = ?", (order["id"],)) == "issued"
    assert "No connector has confirmed a transmission" in issued["reply"], issued["reply"]
    trail = [(r["action"], r["result"]) for r in core.db.all(
        "SELECT action, result FROM audit_log WHERE channel = 'agent' AND record_id = ? ORDER BY seq",
        (order["id"],))]
    assert ("procurement.po.create", "success") in trail and ("procurement.po.issue", "success") in trail


# ---------------------------------------------------------------------------------------------- confirmations
def test_confirmation_is_bound_to_run_user_and_arguments(login: Login, core: Core) -> None:
    stefan, luca = login("buyer"), login("procurement")
    orders = core.db.scalar("SELECT COUNT(*) FROM purchase_orders")
    first = ask(stefan, "Create a purchase order for 10 laptops.")["run"]
    second = ask(stefan, "Create a purchase order for 12 laptops.")["run"]
    token = first["confirmation"]["token"]
    # Another run's token, a forged token, and another user are all refused.
    assert stefan.post(f"/api/agent/runs/{second['id']}/confirm", json={"token": token}).status_code == 409
    assert stefan.post(f"/api/agent/runs/{first['id']}/confirm", json={"token": token[:-2] + "00"}).status_code == 409
    assert luca.post(f"/api/agent/runs/{first['id']}/confirm", json={"token": token}).status_code in (403, 404)
    # Changing the stored arguments after the preview invalidates the token.
    stored = json.loads(core.db.scalar("SELECT confirmation FROM agent_runs WHERE id = ?", (first["id"],)))
    stored["args"]["quantity"] = 500.0
    core.db.execute("UPDATE agent_runs SET confirmation = ? WHERE id = ?", (json.dumps(stored), first["id"]))
    tampered = stefan.post(f"/api/agent/runs/{first['id']}/confirm", json={"token": token})
    assert tampered.status_code == 409 and "does not match the previewed action" in tampered.json()["error"]["message"]
    assert core.db.scalar("SELECT COUNT(*) FROM purchase_orders") == orders
    assert core.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action = 'agent.confirm' AND result = 'failed'") == 3
    # The real one works once.
    good = second["confirmation"]["token"]
    assert stefan.post(f"/api/agent/runs/{second['id']}/confirm", json={"token": good}).status_code == 200
    assert stefan.post(f"/api/agent/runs/{second['id']}/confirm", json={"token": good}).status_code == 409
    assert core.db.scalar("SELECT COUNT(*) FROM purchase_orders") == orders + 1


def test_confirmation_expires_and_can_be_cancelled(login: Login, core: Core) -> None:
    stefan = login("buyer")
    orders = core.db.scalar("SELECT COUNT(*) FROM purchase_orders")
    run = ask(stefan, "Create a purchase order for 10 laptops.")["run"]
    stored = json.loads(core.db.scalar("SELECT confirmation FROM agent_runs WHERE id = ?", (run["id"],)))
    stored["expires_at"] = "2026-01-01T00:00:00Z"
    core.db.execute("UPDATE agent_runs SET confirmation = ? WHERE id = ?", (json.dumps(stored), run["id"]))
    expired = stefan.post(f"/api/agent/runs/{run['id']}/confirm", json={"token": run["confirmation"]["token"]})
    assert expired.status_code == 409 and "expired" in expired.json()["error"]["message"]
    assert stefan.get(f"/api/agent/runs/{run['id']}").json()["status"] == "cancelled"
    other = ask(stefan, "Create a purchase order for 10 laptops.")["run"]
    cancelled = stefan.post(f"/api/agent/runs/{other['id']}/cancel").json()["run"]
    assert cancelled["status"] == "cancelled"
    assert stefan.post(f"/api/agent/runs/{other['id']}/confirm",
                       json={"token": other["confirmation"]["token"]}).status_code == 409
    assert core.db.scalar("SELECT COUNT(*) FROM purchase_orders") == orders


# ---------------------------------------------------------------------------------------------- permissions
def test_an_employee_cannot_reach_restricted_data_through_any_tool(login: Login, core: Core) -> None:
    tom = core.auth.principal(USERS["employee"], "novatech")
    permitted = {t.name for t in registry.permitted(core, tom.via("agent"))}
    restricted = [t for t in registry.all_tools() if t.name not in permitted]
    assert {"finance.list_invoices", "hr.payroll_summary", "finance.financial_report", "finance.ageing",
            "procurement.create_purchase_order", "approvals.decide", "sales.pipeline", "workflows.run"} <= {
        t.name for t in restricted}
    client = login("employee")
    ledger = core.db.scalar("SELECT COUNT(*) FROM ledger_entries")
    for tool in restricted:
        run = ask(client, tool.examples[0])["run"]
        executed = [t["name"] for t in run["tools"] if t["status"] == "executed"]
        assert not set(executed) - permitted, (tool.name, tool.examples[0], executed)
        if run["intent"] == tool.name:
            assert run["status"] == "denied" and run["blocks"][0]["type"] == "notice", tool.name
            assert run["stages"][2]["status"] == "blocked" and run["data_accessed"] == {}
    assert core.db.scalar("SELECT COUNT(*) FROM ledger_entries") == ledger
    denials = core.db.scalar("SELECT COUNT(*) FROM audit_log WHERE user_id = ? AND channel = 'agent' "
                             "AND result = 'denied'", (USERS["employee"],))
    assert denials >= 20


def test_scoped_tools_only_return_the_callers_own_records(login: Login, core: Core) -> None:
    payslips = ask(login("employee"), "Show my payslips")["run"]
    assert payslips["status"] == "completed"
    text = json.dumps(payslips["blocks"])
    others = [r["name"] for r in core.db.all("SELECT name FROM employees WHERE id <> 'emp_tom_becker' LIMIT 150")]
    assert not any(name in text for name in others)
    amounts = {str(int(r["salary"])) for r in core.db.all(
        "SELECT salary FROM employees WHERE name IN ('Elena Marchetti', 'Hannah Vogel')")}
    for question in ("What is Elena Marchetti's salary?", "Who is Hannah Vogel?"):
        answer = ask(login("employee"), question)["run"]
        shown = (json.dumps(answer["blocks"]) + answer["reply"]).replace(",", "")
        assert not any(amount in shown for amount in amounts), question
    team = ask(login("engineering_manager"), "Show me employees currently on leave")["run"]
    departments = {row.get("department") for block in team["blocks"] if block["type"] == "table"
                   for row in block["rows"]}
    assert departments <= {"Engineering"}


def test_tool_catalogue_is_filtered_by_role(ro_login: Login) -> None:
    employee = ro_login("employee").get("/api/agent/tools").json()
    finance = ro_login("finance").get("/api/agent/tools").json()
    assert employee["total"] == finance["total"] >= 45
    assert employee["permitted"] < finance["permitted"]
    assert all({"name", "title", "module", "risk", "permitted", "examples"} <= set(t) for t in employee["tools"])
    assert [s["key"] for s in employee["stages"]] == [key for key, _ in STAGES]
    assert employee["engine"]["engine"] == "deterministic"


# ---------------------------------------------------------------------------------------------- stream, history
def test_the_stream_reports_every_stage(login: Login) -> None:
    response = login("finance").post("/api/agent/ask", json={"text": "Show me the outstanding invoices for this "
                                                                     "month."})
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    events = sse_events(response.text)
    names = [name for name, _ in events]
    assert names[0] == "run" and names[-1] == "done" and "plan" in names and "block" in names and "message" in names
    finished = [data for name, data in events if name == "stage" and data["status"] != "running"]
    assert [s["key"] for s in finished] == [key for key, _ in STAGES]
    tools = [data for name, data in events if name == "tool"]
    assert tools[-1]["name"] == "finance.list_invoices" and tools[-1]["status"] == "executed"
    message = next(data for name, data in events if name == "message")
    assert message["role"] == "assistant" and message["run"]["status"] == "completed"
    assert names.index("plan") < names.index("tool") < names.index("block") < names.index("message")


def test_conversations_are_private_and_keep_history(login: Login) -> None:
    sofia, tom = login("finance"), login("employee")
    first = ask(sofia, "Show overdue invoices")
    conversation = first["conversation_id"]
    ask(sofia, "Which projects are delayed?", conversation_id=conversation)
    detail = sofia.get(f"/api/agent/conversations/{conversation}").json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]
    assert detail["title"] == "Show overdue invoices"
    assert tom.get(f"/api/agent/conversations/{conversation}").status_code == 404
    assert tom.get(f"/api/agent/runs/{first['run']['id']}").status_code in (403, 404)
    assert conversation not in [c["id"] for c in tom.get("/api/agent/conversations").json()]
    export = sofia.get(f"/api/agent/runs/{first['run']['id']}/blocks/1/export", params={"format": "csv"})
    assert export.status_code == 200 and export.text.count("\n") > 3
    assert sofia.delete(f"/api/agent/conversations/{conversation}").json()["deleted"] is True


def test_an_attached_file_is_imported_only_after_confirmation(login: Login, core: Core) -> None:
    buyer = login("procurement")
    content = b"Vendor,Country\nPolar Bearings,Finland\nQuartz Tooling,Italy\n"
    attachment = buyer.post("/api/agent/attachments", files={"file": ("vendors.csv", content, "text/csv")}).json()
    assert attachment["kind"] == "table" and attachment["detected"]["record_type"] == "suppliers"
    before = core.db.scalar("SELECT COUNT(*) FROM suppliers")
    preview = ask(buyer, "Import this file", attachment_ids=[attachment["id"]])["run"]
    assert preview["intent"] == "integrations.import_file" and preview["status"] == "awaiting_confirmation"
    assert core.db.scalar("SELECT COUNT(*) FROM suppliers") == before
    done = buyer.post(f"/api/agent/runs/{preview['id']}/confirm",
                      json={"token": preview["confirmation"]["token"]}).json()["run"]
    assert done["status"] == "completed" and core.db.scalar("SELECT COUNT(*) FROM suppliers") == before + 2


# ---------------------------------------------------------------------------------------------- the model path
class FakeModel(BaseChatModel):
    """Stands in for a provider: answers from a script and records what it was asked."""

    provider, model = "fake", "fake-1"

    def __init__(self, replies: Sequence[Any]) -> None:
        self.replies = list(replies)
        self.calls: list[tuple[str, list[ChatTurn]]] = []

    async def complete(self, system: str, turns: Sequence[ChatTurn]) -> str:
        self.calls.append((system, list(turns)))
        reply = self.replies.pop(0) if self.replies else "{}"
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply)


def model_app(make_app: Callable[..., FastAPI], replies: Sequence[Any]) -> tuple[TestClient, FakeModel, Core]:
    model = FakeModel(replies)
    app = make_app(chat_model=model)
    return client_for(app, "finance"), model, app.state.core


def test_model_plans_but_tools_still_run_deterministically(make_app: Callable[..., FastAPI]) -> None:
    plan = {"steps": [{"tool": "finance.ageing", "args": {"type": "AR"}}]}
    client, model, _ = model_app(make_app, [plan, "Receivables are listed by age below."])
    run = ask(client, "How old are our receivables?")["run"]
    assert run["engine"] == "model" and run["model"] == "fake:fake-1"
    assert [t["name"] for t in run["tools"]] == ["finance.ageing"] and run["status"] == "completed"
    assert run["reply"].startswith("Receivables are listed by age below.")
    system = model.calls[0][0]
    assert "finance.ageing" in system and "Sofia Ricci" in system
    assert "salary" not in model.calls[0][1][0].content.lower()


def test_model_wording_with_invented_figures_is_replaced(make_app: Callable[..., FastAPI]) -> None:
    plan = {"steps": [{"tool": "hr.on_leave", "args": {}}]}
    client, _, _ = model_app(make_app, [plan, "There are 4,321 people on leave, costing EUR 99,999.99."])
    hr = client_for(client.app, "hr")
    run = ask(hr, "Who is on leave?")["run"]
    assert run["engine"] == "model" and "4,321" not in run["reply"] and "99,999.99" not in run["reply"]
    assert "6 people are on leave today" in run["reply"]
    assert any("not in the results" in note for note in run["notes"])


def test_model_cannot_use_a_tool_the_user_is_not_permitted(make_app: Callable[..., FastAPI]) -> None:
    plan = {"steps": [{"tool": "hr.payroll_summary", "args": {}}]}
    model = FakeModel([plan, plan])
    app = make_app(chat_model=model)
    tom = client_for(app, "employee")
    run = ask(tom, "Summarise things for me please")["run"]
    assert "hr.payroll_summary" not in [t["name"] for t in run["tools"] if t["status"] == "executed"]
    assert "hr.payroll_summary" not in model.calls[0][0], "restricted tools are not even offered to the model"
    assert "payroll" not in json.dumps(run["blocks"]).lower()
    assert run["engine"] == "deterministic" and any("model failed" in note for note in run["notes"])


def test_model_failure_falls_back_to_the_deterministic_engine(make_app: Callable[..., FastAPI]) -> None:
    client, _, _ = model_app(make_app, [LLMError("rate_limited", "The provider is rate limiting requests.")])
    run = ask(client, "Show me the outstanding invoices for this month.")["run"]
    assert run["engine"] == "deterministic" and run["intent"] == "finance.list_invoices"
    assert run["status"] == "completed" and any("rate limiting" in note for note in run["notes"])
    garbage, _, _ = model_app(make_app, ["not json at all", "still not json"])
    again = ask(garbage, "Show me the outstanding invoices for this month.")["run"]
    assert again["engine"] == "deterministic" and again["status"] == "completed"


def test_model_planned_writes_still_need_confirmation(make_app: Callable[..., FastAPI]) -> None:
    plan = {"steps": [{"tool": "finance.record_payment", "args": {"invoice": "INV-2026-0001", "amount": 10}}]}
    client, _, core = model_app(make_app, [plan])
    payments = core.db.scalar("SELECT COUNT(*) FROM payments")
    run = ask(client, "Record a payment of 10 on INV-2026-0001")["run"]
    assert run["status"] in ("awaiting_confirmation", "needs_input", "failed"), run["reply"]
    assert core.db.scalar("SELECT COUNT(*) FROM payments") == payments
