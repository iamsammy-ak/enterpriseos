"""Integration Hub: honest statuses, the import pipeline, webhooks in both directions, pulls and CompanyBrain."""

from __future__ import annotations

import hashlib
import hmac
import io
import json
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from enterpriseos.connectors.registry import CONNECTORS
from enterpriseos.core import Core

from .conftest import Receiver, error_code

SIMULATED = [c.meta.key for c in CONNECTORS if c.meta.mode == "simulated"]
SUPPLIERS_CSV = (
    "Vendor,Country,Town,Type,Net days\n"
    "Baltic Fasteners,Latvia,Riga,components,45\n"
    "Lumen Office Supply,Italy,Turin,office,30\n"
    ",Italy,Milan,office,30\n"
    "Helvetia Components AG,Switzerland,Zurich,components,30\n"
)


def upload(client: TestClient, name: str, content: bytes) -> dict:
    response = client.post("/api/imports", files={"file": (name, content, "application/octet-stream")})
    assert response.status_code == 200, response.text
    return response.json()


def workbook(rows: list[list[object]]) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "Invoices"
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


# ---------------------------------------------------------------------------------------------- statuses
def test_marketplace_lists_every_card_and_nothing_is_connected_out_of_the_box(
        ro_login: Callable[[str], TestClient]) -> None:
    data = ro_login("admin").get("/api/integrations").json()
    cards = data["integrations"]
    assert len(cards) == 21
    assert {"Productivity", "ERP", "HR", "CRM", "Databases", "Automation", "Knowledge"} == set(data["categories"])
    assert all(card["status"] in ("not_connected", "needs_configuration") for card in cards)
    assert all(card["permissions"] and card["sync_note"] for card in cards)
    assert "on demand" in data["sync_note"]


@pytest.mark.parametrize("key", SIMULATED)
def test_a_simulated_connector_is_never_connected(key: str, login: Callable[[str], TestClient], core: Core) -> None:
    admin = login("admin")
    attempt = admin.post(f"/api/integrations/{key}/connect", json={"config": {}}).json()
    assert attempt["ok"] is False and attempt["status"] == "needs_configuration"
    assert attempt["missing"], "the stub must say exactly what is missing"
    assert admin.post(f"/api/integrations/{key}/simulate").json()["status"] == "simulated"
    synced = admin.post(f"/api/integrations/{key}/sync").json()
    assert synced["simulated"] is True and synced["run"]["mode"] == "simulated"
    card = admin.get(f"/api/integrations/{key}").json()
    assert card["status"] == "simulated" and card["simulated"] is True
    tagged = sum(card["simulated_records"].values())
    assert tagged == sum(synced["created"].values()) > 0
    again = admin.post(f"/api/integrations/{key}/sync").json()
    assert sum(again["created"].values()) == 0, "a second sync must not duplicate the fixture"
    removed = admin.post(f"/api/integrations/{key}/disconnect", json={"remove_simulated_records": True}).json()
    assert removed["status"] == "not_connected" and sum(removed["removed"].values()) >= tagged
    assert core.db.scalar("SELECT COUNT(*) FROM audit_log WHERE action LIKE 'integrations.%' AND record_id = ?",
                          (key,)) >= 4
    assert admin.get(f"/api/integrations/{key}").json()["simulated_record_count"] == 0


def test_simulated_records_are_tagged_and_visible_as_simulated(login: Callable[[str], TestClient]) -> None:
    admin, sales = login("admin"), login("sales_manager")
    admin.post("/api/integrations/salesforce/simulate")
    admin.post("/api/integrations/salesforce/sync")
    customers = sales.get("/api/sales/customers", params={"page_size": 200}).json()["items"]
    simulated = [c for c in customers if c["source"] == "simulated:salesforce"]
    assert len(simulated) == 6


def test_excel_live_sync_reports_what_is_missing_and_points_to_file_import(
        login: Callable[[str], TestClient]) -> None:
    result = login("admin").post("/api/integrations/excel/connect", json={"config": {}}).json()
    assert result["status"] == "needs_configuration" and result["missing"]
    assert "Import data" in result["message"]


def test_only_integration_managers_can_configure(login: Callable[[str], TestClient]) -> None:
    for user in ("employee", "finance", "executive"):
        response = login(user).post("/api/integrations/salesforce/simulate")
        assert response.status_code == 403 and error_code(response) == "permission_denied"


# ---------------------------------------------------------------------------------------------- file import
def test_csv_import_maps_validates_is_idempotent_and_can_be_undone(login: Callable[[str], TestClient],
                                                                   core: Core) -> None:
    buyer = login("procurement")
    batch = upload(buyer, "suppliers.csv", SUPPLIERS_CSV.encode())
    assert batch["record_type"] == "suppliers" and batch["total_rows"] == 4
    assert batch["suggested_mapping"] == {"name": "Vendor", "country": "Country", "city": "Town",
                                          "category": "Type", "payment_terms_days": "Net days"}
    preview = buyer.post(f"/api/imports/{batch['id']}/preview", json={}).json()
    assert (preview["valid_rows"], preview["error_rows"], preview["duplicate_rows"]) == (2, 1, 1)
    assert preview["errors"][0]["row"] == 4 and "Supplier name" in preview["errors"][0]["message"]
    before = core.db.scalar("SELECT COUNT(*) FROM suppliers")
    done = buyer.post(f"/api/imports/{batch['id']}/commit", json={}).json()
    assert done["created"] == 2 and done["skipped"] == 1 and done["batch"]["status"] == "imported"
    assert core.db.scalar("SELECT COUNT(*) FROM suppliers") == before + 2
    assert core.db.scalar("SELECT COUNT(*) FROM suppliers WHERE source = ?", (f"import:{batch['id']}",)) == 2
    # The same file again creates nothing.
    second = upload(buyer, "suppliers.csv", SUPPLIERS_CSV.encode())
    repeat = buyer.post(f"/api/imports/{second['id']}/commit", json={}).json()
    assert repeat["created"] == 0 and repeat["skipped"] == 3
    undone = buyer.post(f"/api/imports/{batch['id']}/undo").json()
    assert undone["removed"] == {"suppliers": 2} and undone["batch"]["status"] == "undone"
    assert core.db.scalar("SELECT COUNT(*) FROM suppliers") == before
    assert buyer.post(f"/api/imports/{batch['id']}/undo").status_code == 409
    actions = [r["action"] for r in core.db.all(
        "SELECT action FROM audit_log WHERE record_id = ? ORDER BY seq", (batch["id"],))]
    assert actions == ["imports.upload", "imports.commit", "imports.undo"]


def test_manual_mapping_overrides_the_suggestion(login: Callable[[str], TestClient]) -> None:
    buyer = login("procurement")
    batch = upload(buyer, "partners.csv", b"A,B\nNordic Cables,Norway\n")
    assert buyer.post(f"/api/imports/{batch['id']}/preview", json={}).status_code == 422
    preview = buyer.post(f"/api/imports/{batch['id']}/preview",
                         json={"record_type": "suppliers", "mapping": {"name": "A", "country": "B"}}).json()
    assert preview["valid_rows"] == 1 and preview["can_import"] is True
    bad = buyer.post(f"/api/imports/{batch['id']}/preview",
                     json={"record_type": "suppliers", "mapping": {"name": "Nope"}})
    assert bad.status_code == 422


def test_xlsx_invoice_import_reports_row_errors_and_posts_through_the_ledger(login: Callable[[str], TestClient],
                                                                           core: Core) -> None:
    finance = login("finance")
    content = workbook([
        ["Invoice no", "Customer", "Invoice date", "Net amount", "Due date"],
        ["INV-X-1", "Alpine Retail Group", "2026-10-01", 1200, "2026-10-31"],
        ["INV-X-2", "Alpine Retail Group", "not a date", 300, ""],
        ["INV-X-3", "Unknown Trading Ltd", "2026-10-03", 500, ""],
        ["INV-X-4", "Alpine Retail Group", "2026-10-04", "abc", ""],
    ])
    batch = upload(finance, "invoices.xlsx", content)
    assert batch["record_type"] == "invoices" and batch["sheets"][0]["name"] == "Invoices"
    preview = finance.post(f"/api/imports/{batch['id']}/preview", json={}).json()
    assert preview["valid_rows"] == 1 and preview["error_rows"] == 3
    assert {(e["row"], e["field"]) for e in preview["errors"]} == {
        (3, "Issue date"), (4, "Type (AR or AP)"), (5, "Net amount")}
    entries = core.db.scalar("SELECT COUNT(*) FROM ledger_entries")
    done = finance.post(f"/api/imports/{batch['id']}/commit", json={}).json()
    assert done["created"] == 1
    invoice = core.db.one("SELECT * FROM invoices WHERE number = 'INV-X-1'")
    assert invoice["status"] == "sent" and invoice["source"] == f"import:{batch['id']}"
    assert core.db.scalar("SELECT COUNT(*) FROM ledger_entries") > entries
    # Once a payment depends on the imported invoice, the import can no longer be undone as a whole.
    assert finance.post(f"/api/finance/invoices/{invoice['id']}/payments", json={"amount": 200}).status_code == 200
    refused = finance.post(f"/api/imports/{batch['id']}/undo")
    assert refused.status_code == 409 and "payment" in refused.json()["error"]["message"]


def test_import_permissions_follow_the_record_type(login: Callable[[str], TestClient]) -> None:
    content = SUPPLIERS_CSV.encode()
    for user in ("admin", "employee", "executive"):
        response = login(user).post("/api/imports", files={"file": ("s.csv", content, "text/csv")})
        assert response.status_code == 403, user
    hr = login("hr")
    batch = upload(hr, "suppliers.csv", content)
    preview = hr.post(f"/api/imports/{batch['id']}/preview", json={}).json()
    assert preview["allowed"] is False and preview["can_import"] is False
    assert hr.post(f"/api/imports/{batch['id']}/commit", json={}).status_code == 403
    assert login("procurement").post("/api/imports", files={"file": ("x.txt", b"a,b", "text/plain")}
                                     ).status_code == 422


# ---------------------------------------------------------------------------------------------- webhooks
def test_outbound_webhook_is_verified_by_a_real_delivery_and_signed(login: Callable[[str], TestClient], core: Core,
                                                                    receiver: Receiver) -> None:
    admin, finance = login("admin"), login("finance")
    created = admin.post("/api/webhooks", json={"direction": "outbound", "name": "Ledger feed",
                                                "url": receiver.answer("/hook"),
                                                "events": ["invoice.created"]}).json()
    secret = created["secret"]
    assert created["verified"] is False and len(secret) > 20
    listed = admin.get("/api/webhooks").json()["items"][0]
    assert "secret" not in listed or listed["secret"] is None
    invoice = {"type": "AR", "counterparty": "Alpine Retail Group", "net": 100, "description": "Support"}
    assert finance.post("/api/finance/invoices", json=invoice).status_code == 200
    core.webhooks.flush()
    assert receiver.requests == [], "an unverified subscription receives nothing"
    assert admin.get("/api/integrations/webhooks").json()["status"] != "connected"

    tested = admin.post(f"/api/webhooks/{created['id']}/test").json()
    assert tested["ok"] is True and tested["subscription"]["verified"] is True
    assert admin.get("/api/integrations/webhooks").json()["status"] == "connected"
    assert finance.post("/api/finance/invoices", json=invoice).status_code == 200
    core.webhooks.flush()
    events = [r["headers"]["x-enterpriseos-event"] for r in receiver.requests]
    assert events == ["enterpriseos.test", "invoice.created"]
    request = receiver.requests[-1]
    expected = hmac.new(secret.encode(), request["headers"]["x-enterpriseos-timestamp"].encode() + b"."
                        + request["body"], hashlib.sha256).hexdigest()
    assert request["headers"]["x-enterpriseos-signature"] == f"sha256={expected}"
    assert json.loads(request["body"])["data"]["counterparty"] == "Alpine Retail Group"
    log = admin.get("/api/webhooks/deliveries", params={"direction": "outbound"}).json()["items"]
    assert [d["status"] for d in log] == ["delivered", "delivered"] and log[0]["status_code"] == 200


def test_a_failing_endpoint_never_becomes_connected(login: Callable[[str], TestClient], receiver: Receiver) -> None:
    admin = login("admin")
    created = admin.post("/api/webhooks", json={"direction": "outbound", "name": "Broken",
                                                "url": receiver.answer("/down", 500)}).json()
    tested = admin.post(f"/api/webhooks/{created['id']}/test").json()
    assert tested["ok"] is False and "HTTP 500" in tested["message"]
    assert tested["subscription"]["verified"] is False
    assert admin.get("/api/integrations/webhooks").json()["status"] != "connected"
    unreachable = admin.post("/api/webhooks", json={"direction": "outbound", "name": "Nowhere",
                                                    "url": "http://127.0.0.1:9/hook"}).json()
    assert admin.post(f"/api/webhooks/{unreachable['id']}/test").json()["ok"] is False
    assert admin.post("/api/webhooks", json={"direction": "outbound", "name": "Bad", "url": "ftp://x"}
                      ).status_code == 422


def test_inbound_webhook_creates_a_draft_through_the_services(login: Callable[[str], TestClient], core: Core) -> None:
    admin = login("admin")
    hook = admin.post("/api/webhooks", json={"direction": "inbound", "name": "Supplier portal"}).json()
    event = {"event": "invoice.received", "data": {"supplier": "Helvetia Components AG", "number": "HC-9001",
                                                   "issue_date": "2026-11-10", "net": 2400,
                                                   "description": "Sensor modules"}}
    anonymous = TestClient(admin.app, base_url="http://127.0.0.1:8800")
    assert anonymous.post(hook["endpoint"], json=event).status_code == 401
    assert anonymous.post(hook["endpoint"], json=event, headers={"X-Webhook-Token": "wrong"}).status_code == 401
    accepted = anonymous.post(hook["endpoint"], json=event, headers={"X-Webhook-Token": hook["secret"]})
    assert accepted.status_code == 200, accepted.text
    invoice = core.db.one("SELECT * FROM invoices WHERE number = 'HC-9001'")
    assert invoice["status"] == "draft" and invoice["source"] == "webhook" and invoice["type"] == "AP"
    assert core.db.scalar("SELECT COUNT(*) FROM ledger_entries WHERE source_id = ?", (invoice["id"],)) == 0
    audit = core.db.one("SELECT * FROM audit_log WHERE action = 'integrations.webhooks.receive'")
    assert audit["channel"] == "integration" and audit["role"] == "integration"
    # The draft started the invoice-processing workflow as the restricted workflow identity.
    run = core.db.one("SELECT * FROM workflow_runs WHERE subject_id = ?", (invoice["id"],))
    assert run is not None and run["trigger"] == "event:invoice.created" and run["started_by"] == "system:workflow"
    rejected = anonymous.post(hook["endpoint"], json={"event": "payroll.run", "data": {}},
                              headers={"X-Webhook-Token": hook["secret"]})
    assert rejected.status_code == 422
    statuses = [d["status"] for d in admin.get("/api/webhooks/deliveries", params={"direction": "inbound"}
                                               ).json()["items"]]
    assert sorted(statuses) == ["received", "rejected"]


# ---------------------------------------------------------------------------------------------- pulls
def test_n8n_is_connected_only_after_a_real_2xx(login: Callable[[str], TestClient], core: Core,
                                                receiver: Receiver) -> None:
    admin = login("admin")
    failed = admin.post("/api/integrations/n8n/connect",
                        json={"config": {"webhook_url": receiver.answer("/bad", 404)}}).json()
    assert failed["ok"] is False and failed["status"] == "error"
    ok = admin.post("/api/integrations/n8n/connect",
                    json={"config": {"webhook_url": receiver.answer("/n8n")}}).json()
    assert ok["ok"] is True and ok["status"] == "connected"
    login("hr").post("/api/hr/leave", json={"leave_type": "annual", "start_date": "2026-12-14",
                                            "end_date": "2026-12-15", "reason": "Family"})
    core.webhooks.flush()
    assert any(r["path"] == "/n8n" and r["headers"].get("x-enterpriseos-event") == "leave.requested"
               for r in receiver.requests)
    assert admin.post("/api/integrations/zapier/connect", json={"config": {}}).json()["status"] \
        == "needs_configuration"


def test_published_sheet_pull_goes_through_the_same_mapping_flow(login: Callable[[str], TestClient],
                                                                 receiver: Receiver) -> None:
    admin, buyer = login("admin"), login("procurement")
    url = receiver.answer("/pub", body=SUPPLIERS_CSV, content_type="text/csv")
    page = receiver.answer("/page", body="<html></html>", content_type="text/html")
    wrong = admin.post("/api/integrations/google_sheets/connect",
                       json={"config": {"published_csv_url": page}}).json()
    assert wrong["ok"] is False and "web page" in wrong["message"]
    assert admin.post("/api/integrations/google_sheets/connect",
                      json={"config": {"published_csv_url": url}}).json()["status"] == "connected"
    # The administrator connects; pulling business data is for the owner of that data.
    assert admin.post("/api/integrations/google_sheets/sync").status_code == 403
    synced = buyer.post("/api/integrations/google_sheets/sync").json()
    assert synced["ok"] is True and synced["run"]["mode"] == "real"
    assert synced["batch"]["connector"] == "google_sheets"
    done = buyer.post(f"/api/imports/{synced['batch']['id']}/commit", json={}).json()
    assert done["created"] == 2 and done["skipped"] == 1
    history = buyer.get("/api/integrations/google_sheets/sync-runs").json()
    assert [(r["action"], r["status"]) for r in history if r["action"] == "sync"] == [("sync", "success")]


def test_rest_pull_keeps_the_secret_out_of_responses(login: Callable[[str], TestClient], core: Core,
                                                     receiver: Receiver) -> None:
    admin = login("admin")
    records = {"data": [{"name": "Orbital Freight", "country": "Spain"}, {"name": "Kappa Tooling", "country": "IT"}]}
    config = {"url": receiver.answer("/api/suppliers", body=records), "records_path": "data",
              "auth_header_name": "X-Api-Key", "auth_header_value": "test-key"}
    result = admin.post("/api/integrations/rest_api/connect", json={"config": config}).json()
    assert result["status"] == "connected" and "2 records" in result["message"]
    assert receiver.requests[-1]["headers"]["x-api-key"] == "test-key"
    card = admin.get("/api/integrations/rest_api").json()
    assert "test-key" not in json.dumps(card)
    assert "test-key" not in json.dumps([dict(r) for r in core.db.all("SELECT * FROM integrations")])
    assert "test-key" not in json.dumps([dict(r) for r in core.db.all("SELECT * FROM audit_log")])
    disconnected = admin.post("/api/integrations/rest_api/disconnect", json={}).json()
    assert disconnected["status"] == "not_connected"
    assert "test-key" not in core.settings.credentials_path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------------------------- CompanyBrain
def test_companybrain_health_check_and_question(login: Callable[[str], TestClient], receiver: Receiver) -> None:
    admin, employee = login("admin"), login("employee")
    asked = employee.post("/api/agent/ask", params={"stream": "false"},
                          json={"text": "What is our remote working policy?"}).json()
    assert asked["run"]["intent"] == "knowledge.ask"
    assert "not connected" in asked["run"]["reply"]
    missing = admin.post("/api/integrations/companybrain/connect", json={"config": {}}).json()
    assert missing["status"] == "needs_configuration" and "Service token" in missing["missing"]
    receiver.answer("/api/v1/health", body={"status": "ok"})
    receiver.answer("/api/v1/ask", body={
        "answer": "Employees may work remotely up to three days per week.",
        "citations": [{"title": "Remote Working Policy", "source": "HR handbook", "snippet": "three days"}]})
    connected = admin.post("/api/integrations/companybrain/connect",
                           json={"config": {"base_url": receiver.url, "token": "test-key"}}).json()
    assert connected["status"] == "connected"
    assert receiver.requests[-1]["headers"]["authorization"] == "Bearer test-key"
    answer = employee.post("/api/agent/ask", params={"stream": "false"},
                           json={"text": "What is our remote working policy?"}).json()
    request = receiver.requests[-1]
    assert request["path"] == "/api/v1/ask"
    assert json.loads(request["body"]) == {"question": "What is our remote working policy?",
                                           "on_behalf_of": "tom.becker@novatech.example"}
    assert "three days per week" in answer["run"]["reply"]
    assert any("Remote Working Policy" in json.dumps(block) for block in answer["run"]["blocks"])
    receiver.answer("/api/v1/health", 401)
    rejected = admin.post("/api/integrations/companybrain/connect",
                          json={"config": {"base_url": receiver.url, "token": "test-key"}}).json()
    assert rejected["status"] == "error" and "rejected" in rejected["message"]
