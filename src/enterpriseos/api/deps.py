"""Shared router helpers: the service container, the acting principal and export responses."""

from __future__ import annotations

from typing import Any

from fastapi import Depends, Request
from fastapi.responses import Response

from ..core import Core
from ..errors import Invalid
from ..permissions import Principal
from ..services.export import Column, to_csv, to_xlsx
from ..services.platform import SESSION_COOKIE


def core(request: Request) -> Core:
    return request.app.state.core


def principal(request: Request) -> Principal:
    """The signed-in user, resolved from the session cookie only. Nothing the client claims is trusted."""
    return request.app.state.core.auth.resolve(request.cookies.get(SESSION_COOKIE))


CoreDep = Depends(core)
UserDep = Depends(principal)


def perm(*permissions: str, note: str | None = None) -> dict[str, Any]:
    """OpenAPI annotation naming the permission(s) a route needs; ``docs/API.md`` is generated from it."""
    extra: dict[str, Any] = {"x-permission": " or ".join(permissions) if permissions else "signed in"}
    if note:
        extra["x-permission-note"] = note
    return extra


PUBLIC = {"x-permission": "none (public)"}
SIGNED_IN = {"x-permission": "signed in"}


def export_response(rows: list[dict[str, Any]], columns: list[Column], name: str, fmt: str) -> Response:
    """A CSV or XLSX download of ``rows`` (already permission-filtered by the service that produced them)."""
    if fmt == "csv":
        return Response(to_csv(rows, columns), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})
    if fmt == "xlsx":
        return Response(
            to_xlsx([(name, columns, rows)]),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})
    raise Invalid("format must be 'csv' or 'xlsx'.")


def export_list(c: Core, p: Principal, area: str, fetch: Any, columns: list[Column], name: str, fmt: str,
                **filters: Any) -> Response:
    """Export every row of a paginated service list with the caller's filters, and audit the export."""
    if fmt not in ("csv", "xlsx"):
        raise Invalid("format must be 'csv' or 'xlsx'.")
    rows = all_pages(fetch, **filters)
    c.audit.record(p, f"{area}.export", module=area, record_type="export", record_label=name,
                   data_accessed={"rows": len(rows), "format": fmt})
    return export_response(rows, columns, name, fmt)


def all_pages(fetch: Any, **filters: Any) -> list[dict[str, Any]]:
    """Collect every page of a paginated service list (for exports, capped at 20,000 rows)."""
    rows: list[dict[str, Any]] = []
    page = 1
    while len(rows) < 20000:
        result = fetch(page=page, page_size=500, **filters)
        rows.extend(result["items"])
        if len(rows) >= result["total"] or not result["items"]:
            break
        page += 1
    return rows
