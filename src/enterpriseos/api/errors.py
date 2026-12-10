"""One error shape for the whole API: ``{"error": {"code": "...", "message": "..."}}``.

401 ``unauthenticated`` · 403 ``permission_denied`` (also written to the audit log) · 404 ``not_found`` ·
409 ``conflict`` · 413 ``too_large`` · 422 ``validation_error`` · 502 ``upstream_error`` · 500 ``internal_error``.
"""

from __future__ import annotations

import logging
import sqlite3
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..errors import DomainError, PermissionDenied

log = logging.getLogger(__name__)

STATUS_CODES = {400: "invalid_request", 401: "unauthenticated", 403: "permission_denied", 404: "not_found",
                405: "method_not_allowed", 409: "conflict", 413: "too_large", 422: "validation_error"}


def body(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if details:
        error["details"] = details
    return {"error": error}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain(request: Request, exc: DomainError) -> JSONResponse:
        details = dict(exc.details)
        if isinstance(exc, PermissionDenied) and exc.permission:
            details["permission"] = exc.permission
        return JSONResponse(body(exc.code, exc.message, details), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        parts = []
        for err in exc.errors()[:4]:
            loc = ".".join(str(x) for x in err.get("loc", ()) if x not in ("body", "query", "path"))
            parts.append(f"{loc}: {err.get('msg')}" if loc else str(err.get("msg")))
        return JSONResponse(body("validation_error", "; ".join(parts) or "Invalid request."), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = STATUS_CODES.get(exc.status_code, "invalid_request")
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(body(code, message), status_code=exc.status_code)

    @app.exception_handler(sqlite3.IntegrityError)
    async def _integrity(_: Request, exc: sqlite3.IntegrityError) -> JSONResponse:
        # Database triggers are the last line of defence for approvals and the audit log.
        message = str(exc)
        if "approval required" in message or "append-only" in message:
            return JSONResponse(body("conflict", message[0].upper() + message[1:] + "."), status_code=409)
        log.exception("integrity error", exc_info=exc)
        return JSONResponse(body("conflict", "The change conflicts with existing records."), status_code=409)

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error", exc_info=exc)
        return JSONResponse(body("internal_error", f"Unexpected server error ({type(exc).__name__})."),
                            status_code=500)
