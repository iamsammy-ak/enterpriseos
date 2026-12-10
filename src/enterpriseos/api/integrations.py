"""Integration Hub routes: connectors, the import pipeline and webhooks."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Header, Query, Request, UploadFile
from pydantic import BaseModel, Field

from ..core import Core
from ..errors import TooLarge
from ..permissions import Principal
from . import schemas as s
from .deps import PUBLIC, CoreDep, UserDep, perm

router = APIRouter(prefix="/api")
VIEW = perm("integrations.view")
MANAGE = perm("integrations.manage")
IMPORT = perm("imports.finance", "imports.hr", "imports.procurement",
              note="Committing needs the import permission of the record type and the write permission of the "
                   "module, because rows are written through the same services.")


class Integration(s.Model):
    """One integration card."""

    key: str
    name: str
    category: str
    description: str
    auth: str
    initials: str = Field(description="Lettermark for the card tile (no third-party logos).")
    color: str
    mode: str = Field(description="real: a working path exists in this version; simulated: demo simulator only")
    status: str = Field(description="not_connected | needs_configuration | connected | simulated | error. "
                                    "`connected` only after a real check against the real system succeeded.")
    simulated: bool
    working_mode: str = Field(description="What actually works today, in one sentence.")
    requires: list[str] = []
    permissions: list[str] = Field(description="Scopes the integration would use.")
    directions: list[str]
    record_types: list[str]
    file_import: bool = False
    simulator_available: bool = False
    fixture_records: int = 0
    simulated_record_count: int = 0
    simulated_records: dict[str, int] = {}
    config_fields: list[dict[str, Any]] = []
    config: dict[str, Any] = Field({}, description="Non-secret values; secret fields are always empty.")
    settings: dict[str, Any] = {}
    frequencies: list[str] = []
    last_sync_at: str | None = None
    last_error: str | None = None
    connected_at: str | None = None
    sync_note: str
    can_manage: bool = False
    sync_runs: list[dict[str, Any]] | None = None


class IntegrationOverview(s.Model):
    integrations: list[Integration]
    categories: list[str]
    counts: dict[str, int]
    sync_note: str


class ConnectIn(BaseModel):
    config: dict[str, Any] = Field({}, description="Values for the connector's config_fields.")


class ConnectionOutcome(s.Model):
    ok: bool
    status: str
    message: str
    missing: list[str] = []
    removed: dict[str, int] | None = None
    integration: Integration


class DisconnectIn(BaseModel):
    remove_simulated_records: bool = True


class SettingsIn(BaseModel):
    direction: str | None = Field(None, description="inbound | outbound | both")
    frequency: str | None = Field(None, description="manual | hourly | daily | weekly (stored; sync is on demand)")
    record_types: list[str] | None = None
    events: list[str] | None = None


class SyncRun(s.Model):
    id: str
    connector: str
    connector_name: str | None = None
    mode: str = Field(description="real | simulated")
    simulated: bool = False
    action: str
    status: str
    records_read: int = 0
    records_created: int = 0
    records_skipped: int = 0
    message: str | None = None
    triggered_by: str | None = None
    batch_id: str | None = None
    started_at: str


class SyncOutcome(s.Model):
    ok: bool
    simulated: bool
    message: str
    created: dict[str, int] = {}
    run: SyncRun
    batch: dict[str, Any] | None = Field(None, description="The staged import to map and commit (real syncs).")
    integration: Integration


class ImportBatch(s.Model):
    id: str
    connector: str
    filename: str
    sheets: list[dict[str, Any]] = []
    sheet: str | None = None
    record_type: str | None = None
    status: str = Field(description="staged | imported | undone")
    mapping: dict[str, str] = {}
    suggested_mapping: dict[str, str] | None = None
    headers: list[str] | None = None
    sample: list[dict[str, Any]] | None = None
    total_rows: int = 0
    created_count: int = 0
    skipped_count: int = 0
    error_count: int = 0
    errors: list[dict[str, Any]] = []
    created_by_name: str | None = None
    created_at: str
    committed_at: str | None = None
    undone_at: str | None = None
    can_undo: bool = False


class MappingIn(BaseModel):
    record_type: str | None = Field(None, description="invoices, expenses, employees, suppliers, customers, "
                                                      "purchase_orders or budgets")
    mapping: dict[str, str] | None = Field(None, description="field key -> column header; omit to auto-map")
    sheet: str | None = None


class ImportPreview(s.Model):
    batch_id: str
    filename: str
    sheet: str
    record_type: str
    record_type_label: str
    mapping: dict[str, str]
    headers: list[str]
    fields: list[dict[str, Any]]
    total_rows: int
    valid_rows: int
    error_rows: int
    duplicate_rows: int
    missing_columns: list[str]
    errors: list[dict[str, Any]] = Field(description="Row-level problems: {row, field, message}")
    sample: list[dict[str, Any]]
    allowed: bool
    permission: str
    note: str | None = None
    can_import: bool


class ImportResult(s.Model):
    batch: ImportBatch
    created: int
    skipped: int
    errors: list[dict[str, Any]]
    message: str


class UndoResult(s.Model):
    batch: ImportBatch
    removed: dict[str, int]
    approval_requests_removed: int = 0
    message: str


class Subscription(s.Model):
    id: str
    direction: str = Field(description="inbound | outbound")
    connector: str
    name: str
    url: str | None = None
    events: list[str]
    active: bool
    verified: bool
    verified_at: str | None = None
    last_status: str | None = None
    secret_hint: str
    secret: str | None = Field(None, description="Returned only when created or rotated.")
    endpoint: str | None = Field(None, description="Inbound: the path other systems post to.")
    token_header: str | None = None
    created_at: str


class Subscriptions(s.Model):
    items: list[Subscription]
    outbound_events: list[str]
    inbound_events: list[dict[str, str]]
    signature: str


class SubscriptionIn(BaseModel):
    direction: str = Field(description="inbound | outbound")
    name: str
    url: str | None = Field(None, description="Outbound: where events are delivered.")
    events: list[str] = []


class Delivery(s.Model):
    id: str
    subscription_id: str
    subscription: str | None = None
    direction: str
    event: str
    status: str = Field(description="pending | delivered | failed | received | rejected")
    status_code: int | None = None
    attempts: int = 0
    error: str | None = None
    duration_ms: int | None = None
    payload: dict[str, Any] = {}
    result: dict[str, Any] | None = None
    created_at: str
    delivered_at: str | None = None


class TestResult(s.Model):
    ok: bool
    message: str
    delivery: Delivery
    subscription: Subscription


class InboundResult(s.Model):
    status: str
    delivery_id: str
    event: str
    result: dict[str, Any]


# ---------------------------------------------------------------------------------------------- integrations
@router.get("/integrations", response_model=IntegrationOverview, tags=["Integrations"], openapi_extra=VIEW,
            summary="The integration marketplace: all 21 cards with status, grouped by category")
def list_integrations(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.integrations.overview(p)


@router.get("/integrations/sync-runs", response_model=list[SyncRun], tags=["Integrations"], openapi_extra=VIEW,
            summary="Sync history across all integrations")
def all_sync_runs(limit: int = 50, c: Core = CoreDep, p: Principal = UserDep) -> list[dict]:
    return c.integrations.sync_runs(p, None, limit)


@router.get("/integrations/{key}", response_model=Integration, tags=["Integrations"], openapi_extra=VIEW,
            summary="One integration with its configuration fields, settings and recent sync runs")
def get_integration(key: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.integrations.get(p, key)


@router.post("/integrations/{key}/connect", response_model=ConnectionOutcome, tags=["Integrations"],
             openapi_extra=perm("integrations.manage", note="Runs a real check; the status becomes `connected` only "
                                                            "if it succeeds."),
             summary="Save configuration and test the real connection")
def connect(key: str, body: ConnectIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.integrations.connect(p, key, body.config)


@router.post("/integrations/{key}/simulate", response_model=ConnectionOutcome, tags=["Integrations"],
             openapi_extra=MANAGE, summary="Start the demo simulator (status `simulated`, never `connected`)")
def simulate(key: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.integrations.simulate(p, key)


@router.post("/integrations/{key}/sync", response_model=SyncOutcome, tags=["Integrations"],
             openapi_extra=perm("integrations.manage", "imports.* (real pulls)"),
             summary="Synchronise now: a simulator loads its fixture; a real pull stages rows for mapping")
def sync(key: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.integrations.sync(p, key)


@router.post("/integrations/{key}/disconnect", response_model=ConnectionOutcome, tags=["Integrations"],
             openapi_extra=MANAGE, summary="Disconnect or stop the simulator, removing simulated records")
def disconnect(key: str, body: DisconnectIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.integrations.disconnect(p, key, body.remove_simulated_records)


@router.patch("/integrations/{key}/settings", response_model=Integration, tags=["Integrations"],
              openapi_extra=MANAGE, summary="Data synchronisation settings: direction, frequency, record types")
def update_settings(key: str, body: SettingsIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.integrations.update_settings(p, key, body.model_dump(exclude_unset=True))


@router.get("/integrations/{key}/sync-runs", response_model=list[SyncRun], tags=["Integrations"],
            openapi_extra=VIEW, summary="Sync history of one integration")
def sync_runs(key: str, limit: int = 50, c: Core = CoreDep, p: Principal = UserDep) -> list[dict]:
    return c.integrations.sync_runs(p, key, limit)


# ---------------------------------------------------------------------------------------------- imports
@router.get("/imports/record-types", tags=["Imports"], openapi_extra=VIEW,
            summary="What can be imported, with the fields of each record type")
def record_types(c: Core = CoreDep, p: Principal = UserDep) -> list[dict]:
    return c.imports.record_types(p)


@router.get("/imports", response_model=list[ImportBatch], tags=["Imports"], openapi_extra=IMPORT,
            summary="Import history")
def list_imports(status: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> list[dict]:
    return c.imports.list(p, status)


@router.post("/imports", response_model=ImportBatch, tags=["Imports"], openapi_extra=IMPORT,
             summary="Upload a .xlsx or .csv file (multipart): returns sheets, headers, detected type and mapping")
async def upload_import(file: UploadFile = File(...), c: Core = CoreDep, p: Principal = UserDep) -> dict:
    content = await file.read(c.settings.max_upload_bytes + 1)
    if len(content) > c.settings.max_upload_bytes:
        raise TooLarge(f"The file is larger than {c.settings.max_upload_mb} MB.")
    return c.imports.stage(p, file.filename or "upload", content)


@router.get("/imports/{batch_id}", response_model=ImportBatch, tags=["Imports"], openapi_extra=IMPORT,
            summary="One import; while staged it carries headers, sample rows and the suggested mapping")
def get_import(batch_id: str, sheet: str | None = Query(None, description="Pick another sheet"),
               c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.imports.get(p, batch_id, sheet)


@router.post("/imports/{batch_id}/preview", response_model=ImportPreview, tags=["Imports"], openapi_extra=IMPORT,
             summary="Validate every row with a mapping; nothing is written")
def preview_import(batch_id: str, body: MappingIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.imports.preview(p, batch_id, record_type=body.record_type, mapping=body.mapping, sheet=body.sheet)


@router.post("/imports/{batch_id}/commit", response_model=ImportResult, tags=["Imports"], openapi_extra=IMPORT,
             summary="Import the valid rows in one transaction; existing rows are skipped")
def commit_import(batch_id: str, body: MappingIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.imports.commit(p, batch_id, record_type=body.record_type, mapping=body.mapping, sheet=body.sheet)


@router.post("/imports/{batch_id}/undo", response_model=UndoResult, tags=["Imports"], openapi_extra=IMPORT,
             summary="Remove everything the import created (refused if later records depend on it)")
def undo_import(batch_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.imports.undo(p, batch_id)


# ---------------------------------------------------------------------------------------------- webhooks
@router.get("/webhooks", response_model=Subscriptions, tags=["Webhooks"], openapi_extra=VIEW,
            summary="Webhook subscriptions and the events available")
def list_webhooks(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.webhooks.list_subscriptions(p)


@router.post("/webhooks", response_model=Subscription, tags=["Webhooks"], openapi_extra=MANAGE,
             summary="Create an inbound endpoint or an outbound subscription; the secret is returned once")
def create_webhook(body: SubscriptionIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.webhooks.create_subscription(p, body.model_dump())


@router.get("/webhooks/deliveries", response_model=s.Page[Delivery], tags=["Webhooks"], openapi_extra=VIEW,
            summary="Delivery log (outbound attempts and inbound events)")
def deliveries(subscription_id: str | None = None, direction: str | None = None, status: str | None = None,
               page: int = 1, page_size: int = 50, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.webhooks.list_deliveries(p, subscription_id=subscription_id, direction=direction, status=status,
                                      page=page, page_size=page_size)


@router.post("/webhooks/deliveries/{delivery_id}/retry", response_model=Delivery, tags=["Webhooks"],
             openapi_extra=MANAGE, summary="Retry a failed outbound delivery")
def retry_delivery(delivery_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.webhooks.retry_delivery(p, delivery_id)


@router.post("/webhooks/inbound/{subscription_id}", response_model=InboundResult, tags=["Webhooks"],
             openapi_extra={**PUBLIC, "x-permission": "none (public): authenticated by the subscription's secret "
                                                      "token in the X-Webhook-Token header"},
             summary="Inbound endpoint for other systems. Body: {\"event\": \"invoice.received\", \"data\": {...}}")
async def inbound(subscription_id: str, request: Request, c: Core = CoreDep,
                  x_webhook_token: str | None = Header(None)) -> dict:
    body = await request.body()
    bearer = request.headers.get("authorization", "")
    token = x_webhook_token or (bearer[7:] if bearer.lower().startswith("bearer ") else None)
    result = c.webhooks.receive(subscription_id, token, body)
    c.webhooks.flush()
    return result


@router.post("/webhooks/{subscription_id}/test", response_model=TestResult, tags=["Webhooks"], openapi_extra=MANAGE,
             summary="Send a test delivery now; a 2xx answer verifies an outbound subscription")
def test_webhook(subscription_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.webhooks.test_subscription(p, subscription_id)


@router.post("/webhooks/{subscription_id}/rotate-secret", response_model=Subscription, tags=["Webhooks"],
             openapi_extra=MANAGE, summary="Replace the secret; the new one is returned once")
def rotate_secret(subscription_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.webhooks.rotate_secret(p, subscription_id)


@router.delete("/webhooks/{subscription_id}", response_model=s.Deleted, tags=["Webhooks"], openapi_extra=MANAGE,
               summary="Delete a subscription")
def delete_webhook(subscription_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.webhooks.delete_subscription(p, subscription_id)
