"""Integration Hub: connector state, real connection checks, demo simulators, synchronisation and the sync log.

Status values and what they mean:

* ``not_connected``: nothing configured.
* ``needs_configuration``: the real path is not implemented or lacks configuration; the message says what is missing.
* ``connected``: a real check against the real system succeeded (and only then).
* ``simulated``: the demo simulator is running; data it loads is fixture data labelled Simulated.
* ``error``: a real check or sync was attempted and failed.
"""

from __future__ import annotations

from typing import Any

from ..errors import Conflict, Invalid, NotFound, UpstreamError
from ..permissions import Principal
from ..services import sources
from ..services.base import Service
from ..store.db import dumps, loads
from ..util import new_id
from . import simulated
from .base import DIRECTIONS, FREQUENCIES, Connector, ConnectorContext
from .http import SafeHttp, check_url
from .registry import BY_KEY, CATEGORIES, CONNECTORS

SYNC_NOTE = "Scheduled frequency is stored and shown; this version synchronises on demand only."
DEFAULT_SETTINGS = {"direction": "inbound", "frequency": "manual", "record_types": []}


class IntegrationService(Service):
    module = "integrations"

    def __init__(self, core: Any) -> None:
        super().__init__(core)
        self.http = SafeHttp(core.settings.outbound_timeout, core.settings.outbound_max_bytes, core.transport)

    # ------------------------------------------------------------------ state
    def _connector(self, key: str) -> Connector:
        if key not in BY_KEY:
            raise NotFound("Integration")
        return BY_KEY[key]

    def _state(self, company_id: str, key: str) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM integrations WHERE company_id = ? AND key = ?", (company_id, key))
        if row is None:
            return {"company_id": company_id, "key": key, "status": "not_connected", "mode": None, "config": {},
                    "settings": {}, "last_sync_at": None, "last_error": None, "connected_at": None}
        row["config"] = loads(row["config"], {})
        row["settings"] = loads(row["settings"], {})
        return row

    def _save(self, company_id: str, key: str, **changes: Any) -> None:
        current = self._state(company_id, key)
        merged = {**current, **changes}
        self.db.execute(
            "INSERT INTO integrations (company_id, key, status, mode, config, settings, last_sync_at, last_error, "
            "connected_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (company_id, key) DO UPDATE "
            "SET status = excluded.status, mode = excluded.mode, config = excluded.config, settings = "
            "excluded.settings, last_sync_at = excluded.last_sync_at, last_error = excluded.last_error, "
            "connected_at = excluded.connected_at, updated_at = excluded.updated_at",
            (company_id, key, merged["status"], merged["mode"], dumps(merged["config"]), dumps(merged["settings"]),
             merged["last_sync_at"], merged["last_error"], merged["connected_at"], self.now()))

    def _ctx(self, company_id: str) -> ConnectorContext:
        return ConnectorContext(core=self.core, company_id=company_id, http=self.http)

    def _card(self, p: Principal, connector: Connector, state: dict[str, Any]) -> dict[str, Any]:
        meta = connector.meta
        settings = {**DEFAULT_SETTINGS, "direction": meta.directions[0], "record_types": list(meta.record_types),
                    **state["settings"]}
        secrets = self.core.credentials.integration(p.company_id, meta.key)
        config = {f.key: ("" if f.kind == "secret" else state["config"].get(f.key, "")) for f in meta.config_fields}
        tag = f"simulated:{meta.key}"
        simulated_records = sources.counts(self.db, p.company_id, tag) if meta.mode == "simulated" else {}
        return {
            "key": meta.key, "name": meta.name, "category": meta.category, "description": meta.description,
            "auth": meta.auth, "initials": meta.initials, "color": meta.color, "mode": meta.mode,
            "status": state["status"], "simulated": state["status"] == "simulated",
            "working_mode": meta.working_mode, "requires": list(meta.requires),
            "permissions": list(meta.scopes), "directions": list(meta.directions),
            "record_types": list(meta.record_types), "file_import": meta.file_import,
            "simulator_available": meta.mode == "simulated", "fixture_records": simulated.fixture_size(meta.key),
            "simulated_records": simulated_records, "simulated_record_count": sum(simulated_records.values()),
            "config_fields": [{"key": f.key, "label": f.label, "kind": f.kind, "required": f.required,
                               "placeholder": f.placeholder, "help": f.help,
                               "has_value": bool(secrets.get(f.key)) if f.kind == "secret"
                               else bool(state["config"].get(f.key))} for f in meta.config_fields],
            "config": config, "settings": settings, "frequencies": list(FREQUENCIES),
            "last_sync_at": state["last_sync_at"], "last_error": state["last_error"],
            "connected_at": state["connected_at"], "sync_note": SYNC_NOTE,
            "can_manage": p.can("integrations.manage")}

    def list(self, p: Principal) -> list[dict[str, Any]]:
        """All 21 integration cards with their state."""
        self.require(p, "integrations.view", action="integrations.read", what="see integrations")
        self._refresh_webhooks(p.company_id)
        return [self._card(p, c, self._state(p.company_id, c.meta.key)) for c in CONNECTORS]

    def overview(self, p: Principal) -> dict[str, Any]:
        cards = self.list(p)
        counts: dict[str, int] = {}
        for card in cards:
            counts[card["status"]] = counts.get(card["status"], 0) + 1
        return {"integrations": cards, "categories": CATEGORIES, "counts": counts, "sync_note": SYNC_NOTE}

    def get(self, p: Principal, key: str) -> dict[str, Any]:
        self.require(p, "integrations.view", action="integrations.read", what="see integrations")
        connector = self._connector(key)
        if key == "webhooks":
            self._refresh_webhooks(p.company_id)
        card = self._card(p, connector, self._state(p.company_id, key))
        card["sync_runs"] = self.sync_runs(p, key, limit=10)
        return card

    def _refresh_webhooks(self, company_id: str) -> None:
        """The Webhooks card is ``connected`` exactly while a verified subscription exists."""
        state = self._state(company_id, "webhooks")
        verified = self.core.webhooks.verified_count(company_id)
        total = self.core.webhooks.subscription_count(company_id)
        wanted = "connected" if verified else ("needs_configuration" if total else "not_connected")
        if state["status"] != wanted:
            self._save(company_id, "webhooks", status=wanted, mode="real" if verified else None,
                       connected_at=state["connected_at"] or (self.now() if verified else None))

    # ------------------------------------------------------------------ connect, simulate, disconnect
    def _log(self, p: Principal, key: str, mode: str, action: str, status: str, message: str, *, read: int = 0,
             created: int = 0, skipped: int = 0, batch_id: str | None = None) -> dict[str, Any]:
        run_id, now = new_id("syn"), self.now()
        self.db.insert("sync_runs", {
            "id": run_id, "company_id": p.company_id, "connector": key, "mode": mode, "action": action,
            "status": status, "records_read": read, "records_created": created, "records_skipped": skipped,
            "message": message[:500], "triggered_by": p.name, "batch_id": batch_id, "started_at": now,
            "finished_at": now})
        return self.db.one("SELECT * FROM sync_runs WHERE id = ?", (run_id,)) or {}

    def connect(self, p: Principal, key: str, config: dict[str, Any] | None = None) -> dict[str, Any]:
        """Save the configuration and run the real connection check. ``connected`` only if that check passes."""
        self.require(p, "integrations.manage", action="integrations.connect", what="connect integrations")
        connector = self._connector(key)
        state = self._state(p.company_id, key)
        given = dict(config or {})
        public = dict(state["config"])
        secrets = self.core.credentials.integration(p.company_id, key)
        for item in connector.meta.config_fields:
            if item.key not in given:
                continue
            value = str(given[item.key] or "").strip()
            if item.kind == "url" and value:
                value = check_url(value)
            if item.kind == "secret":
                if value:
                    secrets[item.key] = value
            else:
                public[item.key] = value
        self.core.credentials.set_integration(p.company_id, key, secrets)
        result = connector.test_connection(self._ctx(p.company_id), public, secrets)
        with self.db.transaction():
            if result.ok:
                self._save(p.company_id, key, status="connected", mode="real", config=public, last_error=None,
                           connected_at=self.now())
                if key in ("n8n", "zapier"):  # from now on the workflow receives every event
                    self.core.webhooks.set_connector_subscription(p, key, public["webhook_url"])
            elif state["status"] == "simulated":
                self._save(p.company_id, key, config=public, last_error=result.message)
            else:
                self._save(p.company_id, key, status=result.status, mode=None, config=public,
                           last_error=result.message, connected_at=None)
            self._log(p, key, "real", "connection_check", "success" if result.ok else "failed", result.message)
            self.audit(p, "integrations.connect", record_type="integration", record_id=key,
                       record_label=connector.meta.name, result="success" if result.ok else "failed",
                       detail=result.message)
        card = self.get(p, key)
        return {"ok": result.ok, "status": card["status"], "message": result.message, "missing": result.missing,
                "integration": card}

    def simulate(self, p: Principal, key: str) -> dict[str, Any]:
        """Start the demo simulator of a connector that has no real path. The status becomes ``simulated``."""
        self.require(p, "integrations.manage", action="integrations.simulate", what="start simulators")
        connector = self._connector(key)
        if connector.meta.mode != "simulated":
            raise Conflict(f"{connector.meta.name} has a real connection path in this version and no simulator.")
        message = (f"Demo simulator started for {connector.meta.name}. Nothing is connected: synchronising loads "
                   f"{simulated.fixture_size(key)} fixture records labelled Simulated.")
        with self.db.transaction():
            self._save(p.company_id, key, status="simulated", mode="simulated", last_error=None, connected_at=None)
            self._log(p, key, "simulated", "simulator_started", "success", message)
            self.audit(p, "integrations.simulate", record_type="integration", record_id=key,
                       record_label=connector.meta.name, result="simulated", detail=message)
        return {"ok": True, "status": "simulated", "message": message, "missing": [],
                "integration": self.get(p, key)}

    def disconnect(self, p: Principal, key: str, remove_simulated_records: bool = True) -> dict[str, Any]:
        """Disconnect (or stop the simulator). Simulated records are removed unless told otherwise."""
        self.require(p, "integrations.manage", action="integrations.disconnect", what="disconnect integrations")
        connector = self._connector(key)
        state = self._state(p.company_id, key)
        removed: dict[str, int] = {}
        with self.db.transaction():
            if remove_simulated_records and connector.meta.mode == "simulated":
                removed = sources.remove(self.db, p.company_id, f"simulated:{key}", self.core.settings.files_dir)
            if key in ("n8n", "zapier"):
                self.core.webhooks.remove_connector_subscriptions(p.company_id, key)
            self._save(p.company_id, key, status="not_connected", mode=None, config={}, last_error=None,
                       connected_at=None)
            total = sum(removed.values())
            message = (f"{connector.meta.name} disconnected." if state["status"] != "simulated"
                       else f"Simulator for {connector.meta.name} stopped.")
            if total:
                message += f" Removed {total} simulated records."
            self._log(p, key, state["mode"] or "real", "disconnect", "success", message)
            self.audit(p, "integrations.disconnect", record_type="integration", record_id=key,
                       record_label=connector.meta.name, detail=message, data_accessed=removed or None)
        self.core.credentials.set_integration(p.company_id, key, None)
        return {"ok": True, "status": "not_connected", "message": message, "removed": removed,
                "integration": self.get(p, key)}

    def update_settings(self, p: Principal, key: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Data synchronisation settings: direction, frequency, record types."""
        self.require(p, "integrations.manage", action="integrations.settings", what="change integration settings")
        connector = self._connector(key)
        state = self._state(p.company_id, key)
        settings = dict(state["settings"])
        if changes.get("direction") is not None:
            if changes["direction"] not in DIRECTIONS:
                raise Invalid(f"direction must be one of: {', '.join(DIRECTIONS)}.")
            settings["direction"] = changes["direction"]
        if changes.get("frequency") is not None:
            if changes["frequency"] not in FREQUENCIES:
                raise Invalid(f"frequency must be one of: {', '.join(FREQUENCIES)}.")
            settings["frequency"] = changes["frequency"]
        if changes.get("record_types") is not None:
            unknown = sorted(set(changes["record_types"]) - set(connector.meta.record_types))
            if unknown:
                raise Invalid(f"{connector.meta.name} does not offer: {', '.join(unknown)}.")
            settings["record_types"] = list(changes["record_types"])
        if changes.get("events") is not None:
            settings["events"] = [str(e) for e in changes["events"]]
        with self.db.transaction():
            self._save(p.company_id, key, settings=settings)
            self.audit(p, "integrations.settings", record_type="integration", record_id=key,
                       record_label=connector.meta.name, detail=f"Settings: {settings}. {SYNC_NOTE}")
        return self.get(p, key)

    # ------------------------------------------------------------------ synchronisation
    def sync(self, p: Principal, key: str) -> dict[str, Any]:
        """Synchronise now. Simulated: load the fixture. Connected: fetch real rows and stage them for mapping."""
        self.require(p, "integrations.manage", "imports.finance", "imports.hr", "imports.procurement",
                     action="integrations.sync", what="synchronise integrations")
        connector = self._connector(key)
        state = self._state(p.company_id, key)
        name = connector.meta.name
        if state["status"] == "simulated":
            self.require(p, "integrations.manage", action="integrations.sync", what="run simulators")
            total = simulated.fixture_size(key)
            with self.db.transaction():
                created = simulated.load(self.core, p.company_id, key, self.today(), self.now())
                count = sum(created.values())
                message = (f"Simulated: loaded {count} fixture records tagged simulated:{key}"
                           f" ({', '.join(f'{v} {k}' for k, v in created.items())}). {name} was not contacted."
                           if count else f"Simulated: the {total} fixture records are already loaded. {name} was "
                                         "not contacted.")
                run = self._log(p, key, "simulated", "sync", "success", message, read=total, created=count,
                                skipped=total - count)
                self._save(p.company_id, key, last_sync_at=self.now(), last_error=None)
                self.audit(p, "integrations.sync", record_type="integration", record_id=key, record_label=name,
                           result="simulated", detail=message, data_accessed=created or None)
            return {"ok": True, "simulated": True, "message": message, "created": created, "run": run,
                    "batch": None, "integration": self.get(p, key)}
        if state["status"] != "connected":
            raise Conflict(f"{name} is not connected, so there is nothing to synchronise. "
                           + ("Start the demo simulator to load fixture data." if connector.meta.mode == "simulated"
                              else "Connect it first."))
        if key in ("webhooks", "n8n", "zapier", "companybrain"):
            raise Conflict(f"{name} works by events and requests; it has no pull synchronisation.")
        # Pulled rows become business records, so the pull belongs to the people who may import that data.
        self.core.imports._require_importer(p, "integrations.sync")
        secrets = self.core.credentials.integration(p.company_id, key)
        result = connector.sync(self._ctx(p.company_id), state["config"], secrets, state["settings"])
        if not result.ok or result.rows is None:
            with self.db.transaction():
                run = self._log(p, key, "real", "sync", "failed", result.message)
                self._save(p.company_id, key, status="error", last_error=result.message)
                self.audit(p, "integrations.sync", record_type="integration", record_id=key, record_label=name,
                           result="failed", detail=result.message)
            return {"ok": False, "simulated": False, "message": result.message, "created": {}, "run": run,
                    "batch": None, "integration": self.get(p, key)}
        batch = self.core.imports.stage_rows(p, result.filename, result.rows, connector=key)
        message = (f"{result.message} The rows are staged as import {batch['id']}: map the columns and import "
                   "them.")
        with self.db.transaction():
            run = self._log(p, key, "real", "sync", "success", message, read=result.records_read,
                            batch_id=batch["id"])
            self._save(p.company_id, key, last_sync_at=self.now(), last_error=None)
            self.audit(p, "integrations.sync", record_type="integration", record_id=key, record_label=name,
                       detail=message, data_accessed={"rows": result.records_read})
        return {"ok": True, "simulated": False, "message": message, "created": {}, "run": run, "batch": batch,
                "integration": self.get(p, key)}

    def sync_runs(self, p: Principal, key: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        self.require(p, "integrations.view", action="integrations.read", what="see the sync history")
        where = "company_id = ?" + (" AND connector = ?" if key else "")
        rows = self.db.all(f"SELECT * FROM sync_runs WHERE {where} ORDER BY started_at DESC, rowid DESC LIMIT ?",
                           [p.company_id, *([key] if key else []), max(1, min(limit, 200))])
        for row in rows:
            row["simulated"] = row["mode"] == "simulated"
            row["connector_name"] = BY_KEY[row["connector"]].meta.name if row["connector"] in BY_KEY \
                else row["connector"]
        return rows

    # ------------------------------------------------------------------ CompanyBrain
    def knowledge_ask(self, p: Principal, question: str) -> dict[str, Any]:
        """Ask CompanyBrain on behalf of ``p``. Says ``connected: False`` instead of answering when it is not."""
        self.require(p, "knowledge.ask", action="integrations.knowledge.ask", what="ask the knowledge layer")
        state = self._state(p.company_id, "companybrain")
        if state["status"] != "connected":
            return {"connected": False, "answer": None, "citations": []}
        secrets = self.core.credentials.integration(p.company_id, "companybrain")
        base = str(state["config"].get("base_url") or "").rstrip("/")
        response = self.http.request("POST", f"{base}/api/v1/ask",
                                     headers={"Authorization": f"Bearer {secrets.get('token', '')}"},
                                     json={"question": question, "on_behalf_of": p.email})
        if not response.ok:
            self._save(p.company_id, "companybrain", last_error=f"HTTP {response.status} on ask")
            raise UpstreamError(f"CompanyBrain answered with HTTP {response.status}; no answer is shown.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise UpstreamError("CompanyBrain did not return a readable answer.") from exc
        answer = str(payload.get("answer") or "").strip()
        if not answer:
            raise UpstreamError("CompanyBrain returned no answer.")
        citations = [c for c in (payload.get("citations") or []) if isinstance(c, dict)]
        self.audit(p, "integrations.knowledge.ask", record_type="integration", record_id="companybrain",
                   record_label="CompanyBrain", request_text=question,
                   data_accessed={"citations": len(citations)}, detail="Answered by CompanyBrain.")
        return {"connected": True, "answer": answer, "citations": citations,
                "confidence": payload.get("confidence")}

    def forget_secrets(self) -> None:
        self.core.credentials.clear_integrations()
