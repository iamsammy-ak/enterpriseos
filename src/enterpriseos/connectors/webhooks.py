"""Webhooks in both directions.

**Outbound.** Domain events are delivered to subscribed URLs as JSON with an HMAC-SHA256 signature
(``X-EnterpriseOS-Signature: sha256=<hex>`` over ``"<timestamp>.<body>"``). Deliveries run on a background worker
and every attempt is logged with status code and duration. A subscription receives events only after a test
delivery got a 2xx answer.

**Inbound.** Each subscription has its own endpoint and secret token. A valid event creates records through the
service layer as the restricted ``integration`` identity (drafts only), so approvals and permissions apply.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import queue
import secrets
import threading
import time
from typing import Any

from ..errors import Conflict, DomainError, Invalid, NotFound, Unauthenticated
from ..permissions import Principal
from ..services.base import Service
from ..store.db import dumps, loads
from ..util import new_id
from .http import SafeHttp, check_url

log = logging.getLogger(__name__)

OUTBOUND_EVENTS = [
    "invoice.created", "invoice.posted", "invoice.paid", "expense.submitted", "leave.requested",
    "requisition.submitted", "purchase_order.submitted", "purchase_order.approved", "purchase_order.issued",
    "employee.hired", "approval.decided", "import.completed", "workflow.completed", "workflow.failed",
    "workflow.message",
]
INBOUND_EVENTS = {
    "invoice.received": "Creates a draft supplier invoice (supplier, number, issue_date, due_date, net or total, "
                        "vat, description, po_number).",
    "customer.created": "Creates a customer (name, country, city, industry).",
    "ping": "Checks the endpoint; creates nothing.",
}
MAX_INBOUND_BYTES = 256 * 1024


def sign(secret: str, timestamp: str, body: bytes) -> str:
    return hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


class WebhookService(Service):
    module = "integrations"

    def __init__(self, core: Any) -> None:
        super().__init__(core)
        self.http = SafeHttp(core.settings.outbound_timeout, 64 * 1024, core.transport)
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._worker: threading.Thread | None = None
        self._lock = threading.Lock()
        core.events.subscribe(self.on_event)

    # ------------------------------------------------------------------ subscriptions
    def _public(self, row: dict[str, Any], reveal: bool = False) -> dict[str, Any]:
        row["events"] = loads(row["events"], [])
        row["active"] = bool(row["active"])
        row["verified"] = bool(row["verified_at"])
        secret = row.pop("secret")
        row["secret_hint"] = f"…{secret[-4:]}"
        if reveal:
            row["secret"] = secret
        if row["direction"] == "inbound":
            row["endpoint"] = f"/api/webhooks/inbound/{row['id']}"
            row["token_header"] = "X-Webhook-Token"
        return row

    def _row(self, company_id: str, subscription_id: str) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM webhook_subscriptions WHERE id = ? AND company_id = ?",
                          (subscription_id, company_id))
        if row is None:
            raise NotFound("Webhook subscription")
        return row

    def list_subscriptions(self, p: Principal) -> dict[str, Any]:
        self.require(p, "integrations.view", action="integrations.webhooks.read", what="see webhooks")
        rows = self.db.all("SELECT * FROM webhook_subscriptions WHERE company_id = ? ORDER BY created_at DESC",
                           (p.company_id,))
        return {"items": [self._public(r) for r in rows], "outbound_events": OUTBOUND_EVENTS,
                "inbound_events": [{"event": k, "description": v} for k, v in INBOUND_EVENTS.items()],
                "signature": "X-EnterpriseOS-Signature: sha256=HMAC_SHA256(secret, timestamp + '.' + body); the "
                             "timestamp is sent in X-EnterpriseOS-Timestamp."}

    def create_subscription(self, p: Principal, data: dict[str, Any]) -> dict[str, Any]:
        """Create an inbound endpoint or an outbound subscription. The secret is returned once, here."""
        self.require(p, "integrations.manage", action="integrations.webhooks.create", what="manage webhooks")
        direction = str(data.get("direction") or "")
        if direction not in ("inbound", "outbound"):
            raise Invalid("direction must be 'inbound' or 'outbound'.")
        name = str(data.get("name") or "").strip()
        if len(name) < 2:
            raise Invalid("Give the subscription a name.")
        url = None
        events = [str(e) for e in (data.get("events") or [])]
        if direction == "outbound":
            url = check_url(str(data.get("url") or ""))
            unknown = sorted(set(events) - set(OUTBOUND_EVENTS) - {"*"})
            if unknown:
                raise Invalid(f"Unknown events: {', '.join(unknown)}. Available: {', '.join(OUTBOUND_EVENTS)}.")
            events = events or ["*"]
        else:
            events = events or list(INBOUND_EVENTS)
        sid = new_id("whk")
        with self.db.transaction():
            self.db.insert("webhook_subscriptions", {
                "id": sid, "company_id": p.company_id, "direction": direction,
                "connector": str(data.get("connector") or "webhooks"), "name": name[:120], "url": url,
                "secret": secrets.token_urlsafe(24), "events": dumps(events), "active": 1, "created_by": p.name,
                "created_at": self.now()})
            self.audit(p, "integrations.webhooks.create", record_type="webhook_subscription", record_id=sid,
                       record_label=name, detail=f"{direction} webhook" + (f" to {url}" if url else ""))
        return self._public(self._row(p.company_id, sid), reveal=True)

    def delete_subscription(self, p: Principal, subscription_id: str) -> dict[str, Any]:
        self.require(p, "integrations.manage", action="integrations.webhooks.delete", what="manage webhooks")
        with self.db.transaction():
            row = self._row(p.company_id, subscription_id)
            self.db.execute("DELETE FROM webhook_subscriptions WHERE id = ?", (subscription_id,))
            self.audit(p, "integrations.webhooks.delete", record_type="webhook_subscription",
                       record_id=subscription_id, record_label=row["name"])
        return {"deleted": True, "id": subscription_id}

    def rotate_secret(self, p: Principal, subscription_id: str) -> dict[str, Any]:
        self.require(p, "integrations.manage", action="integrations.webhooks.rotate", what="manage webhooks")
        with self.db.transaction():
            row = self._row(p.company_id, subscription_id)
            self.db.update("webhook_subscriptions", subscription_id, {"secret": secrets.token_urlsafe(24)})
            self.audit(p, "integrations.webhooks.rotate", record_type="webhook_subscription",
                       record_id=subscription_id, record_label=row["name"], detail="Secret rotated.")
        return self._public(self._row(p.company_id, subscription_id), reveal=True)

    def verified_count(self, company_id: str) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM webhook_subscriptions WHERE company_id = ? AND active = 1 "
                                  "AND connector = 'webhooks' AND verified_at IS NOT NULL", (company_id,), 0))

    def subscription_count(self, company_id: str) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM webhook_subscriptions WHERE company_id = ? "
                                  "AND connector = 'webhooks'", (company_id,), 0))

    def set_connector_subscription(self, p: Principal, connector: str, url: str) -> None:
        """n8n and Zapier: one verified outbound subscription that receives every event."""
        self.remove_connector_subscriptions(p.company_id, connector)
        self.db.insert("webhook_subscriptions", {
            "id": new_id("whk"), "company_id": p.company_id, "direction": "outbound", "connector": connector,
            "name": f"{connector} events", "url": url, "secret": secrets.token_urlsafe(24), "events": dumps(["*"]),
            "active": 1, "verified_at": self.now(), "last_status": "verified", "created_by": p.name,
            "created_at": self.now()})

    def remove_connector_subscriptions(self, company_id: str, connector: str) -> None:
        self.db.execute("DELETE FROM webhook_subscriptions WHERE company_id = ? AND connector = ?",
                        (company_id, connector))

    # ------------------------------------------------------------------ outbound delivery
    def _send(self, delivery_id: str) -> dict[str, Any]:
        """Perform one delivery attempt and record its result."""
        row = self.db.one(
            "SELECT d.*, s.url, s.secret, s.connector FROM webhook_deliveries d JOIN webhook_subscriptions s "
            "ON s.id = d.subscription_id WHERE d.id = ?", (delivery_id,))
        if row is None:
            return {}
        payload = loads(row["payload"], {})
        body = json.dumps({"id": row["id"], "event": row["event"], "created_at": row["created_at"],
                           "data": payload}, default=str).encode()
        timestamp = str(int(time.time()))
        headers = {"Content-Type": "application/json", "X-EnterpriseOS-Event": row["event"],
                   "X-EnterpriseOS-Delivery": row["id"], "X-EnterpriseOS-Timestamp": timestamp,
                   "X-EnterpriseOS-Signature": f"sha256={sign(row['secret'], timestamp, body)}"}
        status, code, error, elapsed = "failed", None, None, None
        try:
            response = self.http.request("POST", row["url"], headers=headers, content=body)
            code, elapsed = response.status, response.elapsed_ms
            status = "delivered" if response.ok else "failed"
            error = None if response.ok else f"The endpoint answered with HTTP {response.status}."
        except DomainError as exc:
            error = exc.message
        now = self.now()
        with self.db.transaction():
            self.db.update("webhook_deliveries", row["id"], {
                "status": status, "status_code": code, "attempts": row["attempts"] + 1, "error": error,
                "duration_ms": elapsed, "delivered_at": now if status == "delivered" else None})
            self.db.update("webhook_subscriptions", row["subscription_id"], {"last_status": status})
            if status == "delivered" and row["event"] == "purchase_order.issued" and payload.get("purchase_order_id"):
                # Only now may the purchase order say that a connector transmitted it.
                self.core.procurement.mark_transmitted(row["company_id"], payload["purchase_order_id"],
                                                       row["connector"])
        return self.db.one("SELECT * FROM webhook_deliveries WHERE id = ?", (row["id"],)) or {}

    def _enqueue(self, company_id: str, subscription_id: str, event: str, payload: dict[str, Any]) -> str:
        delivery_id = new_id("dlv")
        self.db.insert("webhook_deliveries", {
            "id": delivery_id, "company_id": company_id, "subscription_id": subscription_id,
            "direction": "outbound", "event": event, "payload": dumps(payload), "status": "pending",
            "created_at": self.now()})
        return delivery_id

    def on_event(self, name: str, company_id: str, payload: dict[str, Any], principal: Principal) -> None:
        """Queue a delivery for every verified outbound subscription that wants this event."""
        rows = self.db.all("SELECT id, events FROM webhook_subscriptions WHERE company_id = ? AND direction = "
                           "'outbound' AND active = 1 AND verified_at IS NOT NULL", (company_id,))
        for row in rows:
            wanted = loads(row["events"], [])
            if "*" in wanted or name in wanted:
                self._queue.put(self._enqueue(company_id, row["id"], name, payload))
        if rows:
            self._ensure_worker()

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._work, name="enterpriseos-webhooks", daemon=True)
                self._worker.start()

    def _work(self) -> None:
        while True:
            delivery_id = self._queue.get()
            try:
                if delivery_id is None:
                    return
                self._send(delivery_id)
            except Exception:
                log.exception("webhook delivery failed")
            finally:
                self._queue.task_done()

    def flush(self) -> None:
        """Wait until every queued delivery has been attempted (tests and the command line use this)."""
        if self._worker is not None and self._worker.is_alive():
            self._queue.join()

    def stop(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            self._queue.put(None)
            self._worker.join(timeout=5)
        self._worker = None

    def test_subscription(self, p: Principal, subscription_id: str) -> dict[str, Any]:
        """Send a test event now. An outbound subscription is verified (and starts receiving events) on a 2xx."""
        self.require(p, "integrations.manage", action="integrations.webhooks.test", what="manage webhooks")
        row = self._row(p.company_id, subscription_id)
        if row["direction"] != "outbound":
            raise Conflict("An inbound endpoint is verified when it receives its first valid event.")
        delivery_id = self._enqueue(p.company_id, subscription_id, "enterpriseos.test",
                                    {"message": "Test delivery from EnterpriseOS.", "requested_by": p.name})
        delivery = self._send(delivery_id)
        ok = delivery.get("status") == "delivered"
        with self.db.transaction():
            if ok:
                self.db.update("webhook_subscriptions", subscription_id, {"verified_at": self.now(),
                                                                          "last_status": "verified"})
            self.audit(p, "integrations.webhooks.test", record_type="webhook_subscription",
                       record_id=subscription_id, record_label=row["name"], result="success" if ok else "failed",
                       detail=f"HTTP {delivery.get('status_code')}" if delivery.get("status_code")
                       else str(delivery.get("error")))
        message = (f"The endpoint accepted the test delivery (HTTP {delivery['status_code']}, "
                   f"{delivery['duration_ms']} ms). The subscription is verified and now receives events."
                   if ok else f"The test delivery failed: {delivery.get('error')} The subscription stays "
                              "unverified and receives no events.")
        return {"ok": ok, "message": message, "delivery": self._delivery(delivery),
                "subscription": self._public(self._row(p.company_id, subscription_id))}

    @staticmethod
    def _delivery(row: dict[str, Any]) -> dict[str, Any]:
        row["payload"] = loads(row.get("payload"), {})
        row["result"] = loads(row.get("result"), None)
        return row

    def list_deliveries(self, p: Principal, *, subscription_id: str | None = None, direction: str | None = None,
                        status: str | None = None, page: int = 1, page_size: int = 50) -> dict[str, Any]:
        self.require(p, "integrations.view", action="integrations.webhooks.read", what="see webhook deliveries")
        where = ["d.company_id = ?"]
        params: list[Any] = [p.company_id]
        for clause, value in (("d.subscription_id = ?", subscription_id), ("d.direction = ?", direction),
                              ("d.status = ?", status)):
            if value:
                where.append(clause)
                params.append(value)
        result = self.page("SELECT d.*, s.name AS subscription, s.url",
                           "FROM webhook_deliveries d LEFT JOIN webhook_subscriptions s ON s.id = d.subscription_id "
                           "WHERE " + " AND ".join(where), params, sort=None, order=None, page=page,
                           page_size=page_size, default_sort="created_at", sortable={"created_at": "d.rowid"})
        result["items"] = [self._delivery(r) for r in result["items"]]
        return result

    def retry_delivery(self, p: Principal, delivery_id: str) -> dict[str, Any]:
        self.require(p, "integrations.manage", action="integrations.webhooks.retry", what="manage webhooks")
        row = self.db.one("SELECT * FROM webhook_deliveries WHERE id = ? AND company_id = ? AND direction = "
                          "'outbound'", (delivery_id, p.company_id))
        if row is None:
            raise NotFound("Webhook delivery")
        if row["status"] == "delivered":
            raise Conflict("This delivery already succeeded.")
        return self._delivery(self._send(delivery_id))

    # ------------------------------------------------------------------ inbound
    def receive(self, subscription_id: str, token: str | None, body: bytes) -> dict[str, Any]:
        """Handle an event posted to an inbound endpoint. Authentication is the subscription's secret token."""
        row = self.db.one("SELECT * FROM webhook_subscriptions WHERE id = ? AND direction = 'inbound' AND active = 1",
                          (subscription_id,))
        if row is None or not token or not hmac.compare_digest(str(token), row["secret"]):
            raise Unauthenticated("Unknown webhook endpoint or wrong token.")
        company_id = row["company_id"]
        actor = self.core.auth.automation(company_id, "integration")

        def log_delivery(event: str, payload: Any, status: str, error: str | None, result: Any) -> str:
            delivery_id = new_id("dlv")
            self.db.insert("webhook_deliveries", {
                "id": delivery_id, "company_id": company_id, "subscription_id": subscription_id,
                "direction": "inbound", "event": event, "payload": dumps(payload if isinstance(payload, dict)
                                                                         else {}), "status": status,
                "attempts": 1, "error": error, "result": dumps(result) if result else None,
                "created_at": self.now(), "delivered_at": self.now() if status == "received" else None})
            return delivery_id

        if len(body) > MAX_INBOUND_BYTES:
            log_delivery("unknown", {}, "rejected", "Payload too large.", None)
            raise Invalid("The payload is too large.")
        try:
            payload = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            log_delivery("unknown", {}, "rejected", "The body is not JSON.", None)
            raise Invalid("The body must be a JSON object with 'event' and 'data'.") from exc
        event = str(payload.get("event") or "") if isinstance(payload, dict) else ""
        data = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), dict) else {}
        if event not in INBOUND_EVENTS or event not in loads(row["events"], list(INBOUND_EVENTS)):
            log_delivery(event or "unknown", data, "rejected", "Event not accepted by this endpoint.", None)
            raise Invalid(f"Unknown or unsubscribed event '{event}'. Accepted: "
                          f"{', '.join(loads(row['events'], list(INBOUND_EVENTS)))}.")
        try:
            result = self._handle(actor, event, data)
        except DomainError as exc:
            log_delivery(event, data, "failed", exc.message, None)
            self.core.audit.record(actor, "integrations.webhooks.receive", module="integrations", result="failed",
                                   record_type="webhook_subscription", record_id=subscription_id,
                                   record_label=row["name"], detail=f"{event}: {exc.message}")
            raise
        with self.db.transaction():
            delivery_id = log_delivery(event, data, "received", None, result)
            self.db.update("webhook_subscriptions", subscription_id, {
                "verified_at": row["verified_at"] or self.now(), "last_status": "received"})
            self.core.audit.record(actor, "integrations.webhooks.receive", module="integrations",
                                   record_type=result.get("record_type"), record_id=result.get("id"),
                                   record_label=result.get("label"), detail=f"Inbound webhook {row['name']}: {event}")
        return {"status": "accepted", "delivery_id": delivery_id, "event": event, "result": result}

    def _handle(self, actor: Principal, event: str, data: dict[str, Any]) -> dict[str, Any]:
        if event == "ping":
            return {"record_type": None, "id": None, "label": "ping", "message": "pong"}
        if event == "customer.created":
            customer = self.core.sales.create_customer(actor, data, source="webhook")
            return {"record_type": "customer", "id": customer["id"], "label": customer["name"],
                    "message": f"Customer {customer['name']} created."}
        net = data.get("net")
        if net in (None, "") and data.get("total") not in (None, ""):
            net = round(float(data["total"]) - float(data.get("vat") or 0), 2) if data.get("vat") not in (None, "") \
                else round(float(data["total"]) / 1.22, 2)
        po_id = None
        if data.get("po_number"):
            po_id = self.db.scalar("SELECT id FROM purchase_orders WHERE company_id = ? AND number = ?",
                                   (actor.company_id, str(data["po_number"]).upper()))
        department_id = None
        if data.get("department"):
            department_id = self.db.scalar("SELECT id FROM departments WHERE company_id = ? AND lower(name) = "
                                           "lower(?)", (actor.company_id, str(data["department"])))
        invoice = self.core.finance.create_invoice(actor, {
            "type": "AP", "counterparty": data.get("supplier"), "supplier_id": data.get("supplier_id"),
            "number": data.get("number"), "issue_date": data.get("issue_date"), "due_date": data.get("due_date"),
            "net": net, "vat": data.get("vat"), "description": data.get("description"),
            "category": data.get("category"), "po_id": po_id, "department_id": department_id}, source="webhook")
        return {"record_type": "invoice", "id": invoice["id"], "label": invoice["number"],
                "message": f"Draft supplier invoice {invoice['number']} created; it is not posted."}
