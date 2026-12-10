"""The service container: one object that owns the database and every service.

The API routers, the agent tools, the workflow engine, the import pipeline and the webhook receiver all reach the
data through the services held here, each call carrying the acting ``Principal``.
"""

from __future__ import annotations

import shutil
from datetime import date
from typing import Any

import httpx

from .config import Settings
from .llm.registry import CredentialStore, ModelService
from .services.approvals import ApprovalService
from .services.audit import AuditService
from .services.base import Clock
from .services.platform import AuthService, CompanyService, EventBus, NotificationService
from .store.db import Database, dumps, loads


class Core:
    def __init__(self, settings: Settings, *, transport: httpx.BaseTransport | None = None,
                 chat_model: Any = None) -> None:
        self.settings = settings
        settings.ensure_dirs()
        self.db = Database(settings.db_path)
        self.clock = Clock(settings)
        self.transport = transport
        self.chat_model_override = chat_model
        self.events = EventBus()
        self.credentials = CredentialStore(settings.credentials_path)
        self.audit = AuditService(self)
        self.notifications = NotificationService(self)
        self.approvals = ApprovalService(self)
        self.companies = CompanyService(self)
        self.auth = AuthService(self)
        self.models = ModelService(self)
        self._build_domain()
        if settings.seed_demo and not self.db.scalar("SELECT 1 FROM companies LIMIT 1"):
            self.seed()

    def _build_domain(self) -> None:
        """Create the domain services (imported here so the container stays importable on its own)."""
        from .agent.service import AgentService
        from .connectors.service import IntegrationService
        from .connectors.webhooks import WebhookService
        from .services.admin import AdminService
        from .services.analytics import AnalyticsService
        from .services.dashboard import DashboardService
        from .services.documents import DocumentService
        from .services.finance import FinanceService
        from .services.hr import HRService
        from .services.imports import ImportService
        from .services.procurement import ProcurementService
        from .services.projects import ProjectService
        from .services.sales import SalesService
        from .services.search import SearchService
        from .workflows.engine import WorkflowService

        self.finance = FinanceService(self)
        self.hr = HRService(self)
        self.procurement = ProcurementService(self)
        self.projects = ProjectService(self)
        self.sales = SalesService(self)
        self.documents = DocumentService(self)
        self.analytics = AnalyticsService(self)
        self.dashboard = DashboardService(self)
        self.search = SearchService(self)
        self.admin = AdminService(self)
        self.imports = ImportService(self)
        self.integrations = IntegrationService(self)
        self.webhooks = WebhookService(self)
        self.workflows = WorkflowService(self)
        self.agent = AgentService(self)

    # ------------------------------------------------------------------ settings
    def get_setting(self, company_id: str, key: str, default: Any = None) -> Any:
        row = self.db.one("SELECT value FROM settings WHERE company_id = ? AND key = ?", (company_id, key))
        return default if row is None else loads(row["value"], default)

    def set_setting(self, company_id: str, key: str, value: Any) -> None:
        self.db.execute("INSERT INTO settings (company_id, key, value) VALUES (?, ?, ?) "
                        "ON CONFLICT (company_id, key) DO UPDATE SET value = excluded.value",
                        (company_id, key, dumps(value)))

    def reference_date(self) -> date:
        """The date the demo data was built around (the day this data folder was first seeded)."""
        value = self.get_setting("", "reference_date")
        return date.fromisoformat(value) if value else self.clock.today()

    # ------------------------------------------------------------------ demo data
    def seed(self, reference: date | None = None) -> None:
        from .seed import seed_demo

        seed_demo(self, reference or self.settings.reference_date or self.clock.today())

    def reset_demo(self) -> None:
        """Drop everything and rebuild the demo company around today's date. Sessions of demo users survive."""
        sessions = self.db.all("SELECT * FROM sessions")
        self.db.drop_everything()
        for folder in (self.settings.files_dir, self.settings.staging_dir):
            shutil.rmtree(folder, ignore_errors=True)
        self.settings.ensure_dirs()
        self.integrations.forget_secrets()
        self.seed(self.settings.reference_date or self.clock.today())
        users = {r["id"] for r in self.db.all("SELECT id FROM users")}
        for session in sessions:
            if session["user_id"] in users:
                self.db.insert("sessions", {**session, "company_id": "novatech"})

    def close(self) -> None:
        """Stop background work and release the database file."""
        self.webhooks.stop()
        self.db.close()
