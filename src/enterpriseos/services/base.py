"""Building blocks shared by every service: the clock, permission checks, numbering and paginated queries."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any

from ..config import Settings
from ..errors import Invalid, PermissionDenied
from ..permissions import Principal
from ..store.db import Database
from ..util import Period, iso, resolve_period

if TYPE_CHECKING:
    from ..core import Core


class Clock:
    """Today and now. Tests and reproducible demos pin the date through ``Settings.today``."""

    def __init__(self, settings: Settings) -> None:
        self._pinned = settings.today

    def today(self) -> date:
        return self._pinned or datetime.now().date()

    def now(self) -> datetime:
        now = datetime.now(timezone.utc)
        if self._pinned is not None:
            return datetime.combine(self._pinned, now.time(), tzinfo=timezone.utc)
        return now

    def now_iso(self) -> str:
        return iso(self.now())


class Service:
    """Base class: every service holds the core container and goes to the database only through it."""

    module = "platform"

    def __init__(self, core: Core) -> None:
        self.core = core
        self.db: Database = core.db

    # ------------------------------------------------------------------ time and numbering
    def today(self) -> date:
        return self.core.clock.today()

    def now(self) -> str:
        return self.core.clock.now_iso()

    def next_number(self, company_id: str, prefix: str, *, year: int | None = None) -> str:
        """The next human-readable record number, e.g. ``PO-2026-0071`` (per company, prefix and year)."""
        year = year or self.today().year
        key = f"{prefix}-{year}"
        with self.db.transaction():
            current = self.db.scalar("SELECT value FROM counters WHERE company_id = ? AND key = ?",
                                     (company_id, key), 0)
            self.db.execute("INSERT INTO counters (company_id, key, value) VALUES (?, ?, ?) "
                            "ON CONFLICT (company_id, key) DO UPDATE SET value = excluded.value",
                            (company_id, key, current + 1))
        return f"{prefix}-{year}-{current + 1:04d}"

    # ------------------------------------------------------------------ permissions
    def deny(self, p: Principal, permission: str, message: str, *, action: str = "", record_type: str | None = None,
             record_id: str | None = None) -> PermissionDenied:
        """Build a ``PermissionDenied`` and make sure the denial reaches the audit log.

        Inside a transaction the audit row is written after the rollback (the transaction that was refused must not
        leave anything behind, but the refusal itself must be recorded).
        """
        error = PermissionDenied(message, permission=permission)

        def write() -> None:
            self.core.audit.record(p, action or f"{self.module}.denied", module=self.module, result="denied",
                                   record_type=record_type, record_id=record_id,
                                   detail=f"{message} (missing permission: {permission})")

        if self.db.in_transaction:
            self.db.after_rollback(write)
        else:
            write()
        error.audited = True
        return error

    def require(self, p: Principal, *permissions: str, action: str = "", what: str = "do this") -> None:
        """Raise ``PermissionDenied`` (audited) unless ``p`` holds at least one of ``permissions``."""
        if any(p.can(permission) for permission in permissions):
            return
        missing = permissions[0]
        raise self.deny(p, missing, f"Your role ({p.role.replace('_', ' ')}) is not allowed to {what}.",
                        action=action)

    def audit(self, p: Principal, action: str, **fields: Any) -> None:
        self.core.audit.record(p, action, module=fields.pop("module", self.module), **fields)

    def emit(self, p: Principal, name: str, payload: dict[str, Any]) -> None:
        """Publish a domain event once the current transaction has committed."""
        company_id = p.company_id
        self.db.after_commit(lambda: self.core.events.emit(name, company_id, payload, p))

    @staticmethod
    def source_of(p: Principal, explicit: str | None = None) -> str:
        """The ``source`` tag for a record created by ``p``: where it came from, shown wherever it appears."""
        if explicit:
            return explicit
        return {"ui": "manual", "agent": "agent", "workflow": "workflow", "integration": "webhook"}.get(
            p.channel, "manual")

    def department_name(self, department_id: str | None) -> str | None:
        if not department_id:
            return None
        return self.db.scalar("SELECT name FROM departments WHERE id = ?", (department_id,))

    def period(self, key: str | None, default: str = "this_quarter") -> Period:
        try:
            return resolve_period(key or default, self.today())
        except ValueError as exc:
            raise Invalid(str(exc)) from exc

    # ------------------------------------------------------------------ queries
    def page(self, select: str, from_where: str, params: list[Any], *, sort: str | None, order: str | None,
             sortable: dict[str, str], default_sort: str, page: int = 1, page_size: int = 50,
             default_order: str = "desc") -> dict[str, Any]:
        """Run a filtered list query with server-side sorting and pagination.

        ``sortable`` maps public sort keys to SQL expressions, so a client can never inject SQL through ``sort``.
        """
        if sort and sort not in sortable:
            raise Invalid(f"Cannot sort by '{sort}'. Allowed: {', '.join(sorted(sortable))}.")
        direction = (order or default_order).lower()
        if direction not in ("asc", "desc"):
            raise Invalid("order must be 'asc' or 'desc'.")
        page = max(1, int(page or 1))
        page_size = max(1, min(int(page_size or 50), 500))
        total = int(self.db.scalar(f"SELECT COUNT(*) {from_where}", params, 0))
        expr = sortable[sort or default_sort]
        rows = self.db.all(f"{select} {from_where} ORDER BY {expr} {direction.upper()}, 1 LIMIT ? OFFSET ?",
                           [*params, page_size, (page - 1) * page_size])
        return {"items": rows, "total": total, "page": page, "page_size": page_size}


def like(term: str) -> str:
    """A ``LIKE`` pattern for a contains-search with wildcards in the term escaped."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
