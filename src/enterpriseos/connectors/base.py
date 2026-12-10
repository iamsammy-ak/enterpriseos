"""The connector interface every integration implements.

A connector declares its metadata (category, authentication type, scopes, sync directions, record types) and
implements two operations: ``test_connection`` (a real check against the real system) and ``sync``. ``mode`` says
whether the real path works in this version (``real``) or whether only a demo simulator exists (``simulated``).

The rule that matters: an integration is ``connected`` only after ``test_connection`` succeeded against the real
system. A connector whose real path is not implemented returns ``needs_configuration`` and says exactly what is
missing; it can never become ``connected``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from .http import SafeHttp

if TYPE_CHECKING:
    from ..core import Core

STATUSES = ("not_connected", "needs_configuration", "connected", "simulated", "error")
AUTH_TYPES = ("oauth2", "api_key", "basic", "file", "webhook", "none")
FREQUENCIES = ("manual", "hourly", "daily", "weekly")
DIRECTIONS = ("inbound", "outbound", "both")


@dataclass(frozen=True)
class ConfigField:
    """A value the user enters to configure a connector. Secret fields are kept out of the database."""

    key: str
    label: str
    kind: str = "text"  # text | url | secret
    required: bool = True
    placeholder: str = ""
    help: str = ""


@dataclass(frozen=True)
class ConnectorMeta:
    key: str
    name: str
    category: str
    description: str
    auth: str
    #: Lettermark shown on the integration card (no third-party logos are used).
    initials: str
    color: str
    scopes: tuple[str, ...]
    directions: tuple[str, ...]
    record_types: tuple[str, ...]
    #: ``real``: a working path exists in this version. ``simulated``: only the demo simulator works.
    mode: str
    #: One sentence saying what actually works today.
    working_mode: str
    config_fields: tuple[ConfigField, ...] = ()
    #: What the real integration still needs (shown when it is not implemented or not configured).
    requires: tuple[str, ...] = ()
    file_import: bool = False


@dataclass
class ConnectionResult:
    ok: bool
    status: str  # connected | needs_configuration | error
    message: str
    missing: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class SyncResult:
    ok: bool
    message: str
    #: Rows fetched from the other system, to be staged for the column-mapping flow.
    rows: list[dict[str, Any]] | None = None
    filename: str = ""
    records_read: int = 0


@dataclass
class ConnectorContext:
    core: Core
    company_id: str
    http: SafeHttp


class Connector:
    """Base class: a connector without a real path. Subclasses override the two operations."""

    meta: ConnectorMeta

    def __init__(self, meta: ConnectorMeta) -> None:
        self.meta = meta

    def test_connection(self, ctx: ConnectorContext, config: dict[str, Any],
                        secrets: dict[str, Any]) -> ConnectionResult:
        """A real check against the real system. The default says honestly that there is no real path yet."""
        return ConnectionResult(
            ok=False, status="needs_configuration",
            message=f"{self.meta.name} cannot be connected in this version. The real integration needs: "
                    f"{'; '.join(self.meta.requires)}. No connection was attempted. A demo simulator with "
                    "clearly labelled fixture data is available.",
            missing=list(self.meta.requires))

    def sync(self, ctx: ConnectorContext, config: dict[str, Any], secrets: dict[str, Any],
             options: dict[str, Any]) -> SyncResult:
        return SyncResult(ok=False, message=f"{self.meta.name} has no real synchronisation in this version.")

    def missing_config(self, config: dict[str, Any], secrets: dict[str, Any]) -> list[str]:
        return [f.label for f in self.meta.config_fields
                if f.required and not (secrets.get(f.key) if f.kind == "secret" else config.get(f.key))]
