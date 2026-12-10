"""All 21 connectors: the 20 named in the product brief plus CompanyBrain (the knowledge layer).

Working for real in this version: file import (the Excel card), Google Sheets by published CSV link, webhooks,
REST API pull, n8n, Zapier and CompanyBrain. Every other connector has only a demo simulator; its real path reports
exactly what is missing and never becomes ``connected``. Product names are trademarks of their owners; the cards
use lettermarks, not logos.
"""

from __future__ import annotations

from typing import Any

from ..errors import DomainError
from .base import ConfigField, ConnectionResult, Connector, ConnectorContext, ConnectorMeta, SyncResult
from .tabular import read_csv, read_json

OAUTH_M365 = ("an Azure AD app registration (client id, tenant id, client secret)", "an OAuth redirect URI",
              "admin consent for the Microsoft Graph scopes")
OAUTH_GOOGLE = ("a Google Cloud OAuth client (client id and secret)", "an OAuth redirect URI",
                "consent for the Google API scopes")


def _meta(key: str, name: str, category: str, description: str, auth: str, initials: str, color: str,
          scopes: tuple[str, ...], directions: tuple[str, ...], record_types: tuple[str, ...], mode: str,
          working_mode: str, **extra: Any) -> ConnectorMeta:
    return ConnectorMeta(key=key, name=name, category=category, description=description, auth=auth,
                         initials=initials, color=color, scopes=scopes, directions=directions,
                         record_types=record_types, mode=mode, working_mode=working_mode, **extra)


class ExcelConnector(Connector):
    """File import works without any connection; live Microsoft 365 sync is not implemented."""

    def test_connection(self, ctx: ConnectorContext, config: dict[str, Any],
                        secrets: dict[str, Any]) -> ConnectionResult:
        return ConnectionResult(
            ok=False, status="needs_configuration",
            message="Live synchronisation with Excel workbooks in Microsoft 365 is not available in this version; "
                    f"it needs {'; '.join(OAUTH_M365)}. Importing .xlsx and .csv files works now and needs no "
                    "connection: use Import data.", missing=list(OAUTH_M365))


class GoogleSheetsConnector(Connector):
    """Reads a sheet that was published to the web as CSV (File > Share > Publish to web)."""

    def _fetch(self, ctx: ConnectorContext, config: dict[str, Any]) -> tuple[ConnectionResult, list[dict] | None]:
        url = str(config.get("published_csv_url") or "").strip()
        if not url:
            return ConnectionResult(
                ok=False, status="needs_configuration",
                message="Paste the link of a sheet published to the web as CSV. Private sheets through Google "
                        f"sign-in are not available in this version; that needs {'; '.join(OAUTH_GOOGLE)}.",
                missing=["Published CSV link"]), None
        try:
            response = ctx.http.request("GET", url)
        except DomainError as exc:
            return ConnectionResult(ok=False, status="error", message=exc.message), None
        if not response.ok:
            return ConnectionResult(ok=False, status="error",
                                    message=f"The link answered with HTTP {response.status}."), None
        if "html" in response.content_type.lower():
            return ConnectionResult(
                ok=False, status="error",
                message="The link returned a web page, not CSV. Publish the sheet as CSV (File > Share > Publish to "
                        "web > Comma-separated values) and paste that link."), None
        try:
            sheets = read_csv(response.body, "Published sheet")
        except DomainError as exc:
            return ConnectionResult(ok=False, status="error", message=exc.message), None
        rows = sheets[0]["rows"]
        return ConnectionResult(ok=True, status="connected",
                                message=f"Read the published sheet: {len(sheets[0]['headers'])} columns, "
                                        f"{len(rows)} rows.",
                                details={"columns": sheets[0]["headers"], "rows": len(rows)}), rows

    def test_connection(self, ctx: ConnectorContext, config: dict[str, Any],
                        secrets: dict[str, Any]) -> ConnectionResult:
        return self._fetch(ctx, config)[0]

    def sync(self, ctx: ConnectorContext, config: dict[str, Any], secrets: dict[str, Any],
             options: dict[str, Any]) -> SyncResult:
        result, rows = self._fetch(ctx, config)
        if rows is None:
            return SyncResult(ok=False, message=result.message)
        return SyncResult(ok=True, message=result.message, rows=rows, filename="google-sheet.csv",
                          records_read=len(rows))


class RestApiConnector(Connector):
    """GET a JSON endpoint; an optional authentication header is stored in the data folder only."""

    def _fetch(self, ctx: ConnectorContext, config: dict[str, Any],
               secrets: dict[str, Any]) -> tuple[ConnectionResult, list[dict] | None]:
        url = str(config.get("url") or "").strip()
        if not url:
            return ConnectionResult(ok=False, status="needs_configuration", message="Enter the URL of a JSON "
                                    "endpoint that returns a list of records.", missing=["Endpoint URL"]), None
        headers = {"Accept": "application/json"}
        name = str(config.get("auth_header_name") or "").strip()
        if name and secrets.get("auth_header_value"):
            headers[name] = str(secrets["auth_header_value"])
        try:
            response = ctx.http.request("GET", url, headers=headers)
        except DomainError as exc:
            return ConnectionResult(ok=False, status="error", message=exc.message), None
        if not response.ok:
            return ConnectionResult(ok=False, status="error",
                                    message=f"The endpoint answered with HTTP {response.status}."), None
        try:
            sheets = read_json(response.json(), config.get("records_path"))
        except ValueError:
            return ConnectionResult(ok=False, status="error", message="The endpoint did not return JSON."), None
        except DomainError as exc:
            return ConnectionResult(ok=False, status="error", message=exc.message), None
        rows = sheets[0]["rows"]
        return ConnectionResult(ok=True, status="connected",
                                message=f"The endpoint returned {len(rows)} records with "
                                        f"{len(sheets[0]['headers'])} fields.",
                                details={"fields": sheets[0]["headers"], "rows": len(rows)}), rows

    def test_connection(self, ctx: ConnectorContext, config: dict[str, Any],
                        secrets: dict[str, Any]) -> ConnectionResult:
        return self._fetch(ctx, config, secrets)[0]

    def sync(self, ctx: ConnectorContext, config: dict[str, Any], secrets: dict[str, Any],
             options: dict[str, Any]) -> SyncResult:
        result, rows = self._fetch(ctx, config, secrets)
        if rows is None:
            return SyncResult(ok=False, message=result.message)
        return SyncResult(ok=True, message=result.message, rows=rows, filename="rest-api.json",
                          records_read=len(rows))


class AutomationConnector(Connector):
    """n8n and Zapier: events are posted to the workflow's webhook URL."""

    def test_connection(self, ctx: ConnectorContext, config: dict[str, Any],
                        secrets: dict[str, Any]) -> ConnectionResult:
        url = str(config.get("webhook_url") or "").strip()
        if not url:
            return ConnectionResult(ok=False, status="needs_configuration",
                                    message=f"Paste the webhook URL of your {self.meta.name} workflow.",
                                    missing=["Webhook URL"])
        try:
            response = ctx.http.request("POST", url, json={
                "event": "enterpriseos.test", "source": "EnterpriseOS",
                "message": f"Connection test from EnterpriseOS to {self.meta.name}."})
        except DomainError as exc:
            return ConnectionResult(ok=False, status="error", message=exc.message)
        if not response.ok:
            return ConnectionResult(ok=False, status="error",
                                    message=f"The webhook answered with HTTP {response.status}; a 2xx answer is "
                                            "needed to mark it connected.")
        return ConnectionResult(ok=True, status="connected",
                                message=f"The {self.meta.name} webhook accepted a test event (HTTP "
                                        f"{response.status}, {response.elapsed_ms} ms).")


class WebhooksConnector(Connector):
    """Generic webhooks; the connection state is derived from verified subscriptions by the webhook service."""

    def test_connection(self, ctx: ConnectorContext, config: dict[str, Any],
                        secrets: dict[str, Any]) -> ConnectionResult:
        verified = ctx.core.webhooks.verified_count(ctx.company_id)
        if verified:
            return ConnectionResult(ok=True, status="connected",
                                    message=f"{verified} webhook subscription(s) verified by a real delivery.")
        return ConnectionResult(
            ok=False, status="needs_configuration",
            message="Create a subscription. An outbound subscription counts as connected after a test delivery got "
                    "a 2xx answer; an inbound one after it received a valid event.",
            missing=["A verified webhook subscription"])


class CompanyBrainConnector(Connector):
    """The knowledge layer. Health is checked for real; questions are asked on behalf of the signed-in user."""

    def test_connection(self, ctx: ConnectorContext, config: dict[str, Any],
                        secrets: dict[str, Any]) -> ConnectionResult:
        base = str(config.get("base_url") or "").strip().rstrip("/")
        missing = [label for label, value in (("Base URL", base), ("Service token", secrets.get("token")))
                   if not value]
        if missing:
            return ConnectionResult(ok=False, status="needs_configuration",
                                    message="Enter the CompanyBrain address and a service token created there.",
                                    missing=missing)
        try:
            response = ctx.http.request("GET", f"{base}/api/v1/health",
                                        headers={"Authorization": f"Bearer {secrets['token']}"})
        except DomainError as exc:
            return ConnectionResult(ok=False, status="error", message=exc.message)
        if response.status in (401, 403):
            return ConnectionResult(ok=False, status="error", message="CompanyBrain rejected the service token.")
        if not response.ok:
            return ConnectionResult(ok=False, status="error",
                                    message=f"CompanyBrain answered the health check with HTTP {response.status}.")
        return ConnectionResult(ok=True, status="connected",
                                message=f"CompanyBrain answered the health check ({response.elapsed_ms} ms).")


def _simulated(key: str, name: str, category: str, description: str, auth: str, initials: str, color: str,
               scopes: tuple[str, ...], record_types: tuple[str, ...], requires: tuple[str, ...],
               directions: tuple[str, ...] = ("inbound",)) -> Connector:
    return Connector(_meta(
        key, name, category, description, auth, initials, color, scopes, directions, record_types, "simulated",
        "Demo simulator only: loads a small set of fixture records labelled Simulated. No real connection.",
        requires=requires))


DB_SCOPES = ("read tables", "read views")


def _database(key: str, name: str, initials: str, color: str, driver: str, record_types: tuple[str, ...]) -> Connector:
    return _simulated(key, name, "Databases", f"Read tables from a {name} database into EnterpriseOS records.",
                      "basic", initials, color, DB_SCOPES, record_types,
                      (f"the {driver} database driver installed", "host, port and database name",
                       "a read-only user and password", "network access to the database server"))


CONNECTORS: list[Connector] = [
    # ---------------------------------------------------------------------------------------- productivity
    ExcelConnector(_meta(
        "excel", "Microsoft Excel", "Productivity", "Import invoices, expenses, employees, suppliers, customers, "
        "purchase orders and budgets from .xlsx and .csv files with column mapping, validation and undo.", "file",
        "XL", "#1D6F42", ("read uploaded files",), ("inbound",),
        ("invoices", "expenses", "employees", "suppliers", "customers", "purchase_orders", "budgets"), "real",
        "File import works now and needs no connection. Live Microsoft 365 sync is not available.",
        requires=OAUTH_M365, file_import=True)),
    _simulated("outlook", "Microsoft Outlook", "Productivity", "Capture invoices and documents that arrive by "
               "email; send notifications.", "oauth2", "OL", "#0F6CBD", ("Mail.Read", "Mail.Send"), ("documents",),
               OAUTH_M365, ("inbound", "outbound")),
    _simulated("sharepoint", "Microsoft SharePoint", "Productivity", "Index documents from SharePoint sites.",
               "oauth2", "SP", "#03787C", ("Sites.Read.All", "Files.Read.All"), ("documents",), OAUTH_M365),
    _simulated("teams", "Microsoft Teams", "Productivity", "Post approvals and alerts to channels; turn channel "
               "action items into tasks.", "oauth2", "TM", "#4B53BC", ("ChannelMessage.Send", "Tasks.ReadWrite"),
               ("tasks",), OAUTH_M365, ("inbound", "outbound")),
    GoogleSheetsConnector(_meta(
        "google_sheets", "Google Sheets", "Productivity", "Pull rows from a sheet published to the web as CSV and "
        "map its columns to business records.", "none", "GS", "#188038", ("read a published sheet",), ("inbound",),
        ("invoices", "expenses", "employees", "suppliers", "customers", "purchase_orders", "budgets"), "real",
        "Works with a published-to-web CSV link (a real HTTP read). Private sheets via Google sign-in are not "
        "available.",
        config_fields=(ConfigField("published_csv_url", "Published CSV link", "url", True,
                                   "https://docs.google.com/spreadsheets/d/e/.../pub?output=csv",
                                   "File > Share > Publish to web > Comma-separated values"),),
        requires=OAUTH_GOOGLE)),
    _simulated("google_drive", "Google Drive", "Productivity", "Index documents from shared drives.", "oauth2",
               "GD", "#1A73E8", ("drive.readonly",), ("documents",), OAUTH_GOOGLE),
    # ---------------------------------------------------------------------------------------- ERP
    _simulated("sap", "SAP", "ERP", "Exchange purchase orders, supplier master data and postings with SAP S/4HANA.",
               "oauth2", "SA", "#0A6ED1", ("purchase orders", "business partners", "journal entries"),
               ("purchase_orders",),
               ("an SAP communication arrangement with OAuth client credentials", "the OData service URLs",
                "a technical user with the purchasing roles"), ("inbound", "outbound")),
    _simulated("dynamics365", "Microsoft Dynamics 365", "ERP", "Exchange customer invoices and accounts with "
               "Dynamics 365 Finance.", "oauth2", "D3", "#002050", ("invoices", "accounts"), ("invoices",),
               OAUTH_M365 + ("the Dynamics 365 environment URL",), ("inbound", "outbound")),
    _simulated("oracle_erp", "Oracle ERP", "ERP", "Exchange supplier invoices and payables with Oracle Fusion "
               "Cloud ERP.", "basic", "OR", "#C74634", ("payables invoices", "suppliers"), ("invoices",),
               ("the Oracle Fusion REST endpoint", "an integration user and password",
                "the Payables Invoice roles for that user"), ("inbound", "outbound")),
    # ---------------------------------------------------------------------------------------- HR
    _simulated("workday", "Workday", "HR", "Synchronise workers, time off and organisations with Workday.",
               "oauth2", "WD", "#005CB9", ("workers", "time off", "organisations"), ("leave_requests",),
               ("a Workday API client (client id, secret, refresh token)", "the tenant REST endpoint",
                "an integration system user with the worker and time-off domains")),
    _simulated("bamboohr", "BambooHR", "HR", "Synchronise employees and applicants with BambooHR.", "api_key",
               "BH", "#73C41D", ("employees", "applicant tracking"), ("candidates",),
               ("a BambooHR API key", "the company subdomain")),
    # ---------------------------------------------------------------------------------------- CRM
    _simulated("salesforce", "Salesforce", "CRM", "Synchronise accounts and opportunities with Salesforce.",
               "oauth2", "SF", "#00A1E0", ("accounts", "opportunities", "contacts"), ("customers", "deals"),
               ("a Salesforce connected app (consumer key and secret)", "an OAuth callback URL",
                "the instance URL and API access for the integration user"), ("inbound", "outbound")),
    _simulated("hubspot", "HubSpot", "CRM", "Synchronise companies and deals with HubSpot.", "oauth2", "HS",
               "#FF7A59", ("crm.objects.companies.read", "crm.objects.deals.read"), ("customers", "deals"),
               ("a HubSpot private app access token", "the CRM scopes for companies and deals")),
    # ---------------------------------------------------------------------------------------- databases
    _database("postgresql", "PostgreSQL", "PG", "#336791", "psycopg", ("suppliers",)),
    _database("mysql", "MySQL", "MY", "#00758F", "mysqlclient", ("expenses",)),
    _database("sqlserver", "Microsoft SQL Server", "MS", "#A91D22", "pyodbc with the ODBC driver", ("tasks",)),
    # ---------------------------------------------------------------------------------------- automation
    AutomationConnector(_meta(
        "n8n", "n8n", "Automation", "Send EnterpriseOS events to an n8n workflow through its webhook node.",
        "webhook", "N8", "#EA4B71", ("post events",), ("outbound",), ("events",), "real",
        "Works: events are posted to the workflow's webhook URL. Connected only after a test event got a 2xx "
        "answer.",
        config_fields=(ConfigField("webhook_url", "Webhook URL", "url", True,
                                   "http://localhost:5678/webhook/enterpriseos", "The URL of the Webhook node"),))),
    AutomationConnector(_meta(
        "zapier", "Zapier", "Automation", "Send EnterpriseOS events to a Zap through Webhooks by Zapier.",
        "webhook", "ZP", "#FF4F00", ("post events",), ("outbound",), ("events",), "real",
        "Works: events are posted to the Zap's catch-hook URL. Connected only after a test event got a 2xx answer.",
        config_fields=(ConfigField("webhook_url", "Catch hook URL", "url", True,
                                   "https://hooks.zapier.com/hooks/catch/...", "Webhooks by Zapier > Catch Hook"),))),
    WebhooksConnector(_meta(
        "webhooks", "Webhooks", "Automation", "Receive events from other systems (each inbound endpoint has a "
        "secret token) and send signed events to your own endpoints.", "webhook", "WH", "#475569",
        ("receive events", "send signed events"), ("inbound", "outbound"), ("invoices", "customers", "events"),
        "real", "Works: inbound endpoints create records as a restricted integration identity; outbound deliveries "
                "are signed with HMAC-SHA256 and logged.")),
    RestApiConnector(_meta(
        "rest_api", "REST APIs", "Automation", "Pull a list of records from any JSON endpoint and map its fields "
        "to business records.", "api_key", "{}", "#334155", ("read one endpoint",), ("inbound",),
        ("invoices", "expenses", "employees", "suppliers", "customers", "purchase_orders", "budgets"), "real",
        "Works: a real GET against the endpoint, then the same column-mapping flow as file import.",
        config_fields=(ConfigField("url", "Endpoint URL", "url", True, "https://example.org/api/records"),
                       ConfigField("records_path", "Records path", "text", False, "data.items",
                                   "Dotted path to the list inside the JSON, if it is not at the top"),
                       ConfigField("auth_header_name", "Auth header name", "text", False, "Authorization"),
                       ConfigField("auth_header_value", "Auth header value", "secret", False, "Bearer ...",
                                   "Stored in the data folder, never shown again")))),
    # ---------------------------------------------------------------------------------------- knowledge
    CompanyBrainConnector(_meta(
        "companybrain", "CompanyBrain", "Knowledge", "The company knowledge layer: policies, decisions and "
        "documents. The agent asks it on behalf of the signed-in user and shows its cited answer.", "api_key",
        "CB", "#7C3AED", ("ask questions on behalf of a user",), ("outbound",), ("knowledge answers",), "real",
        "Works when a CompanyBrain server is reachable: the health check and every question are real calls.",
        config_fields=(ConfigField("base_url", "Base URL", "url", True, "http://127.0.0.1:8810"),
                       ConfigField("token", "Service token", "secret", True, "", "Created in CompanyBrain")))),
]
BY_KEY = {connector.meta.key: connector for connector in CONNECTORS}
CATEGORIES = ["Productivity", "ERP", "HR", "CRM", "Databases", "Automation", "Knowledge"]
