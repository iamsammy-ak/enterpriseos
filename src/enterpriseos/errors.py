"""Domain errors raised by the service layer.

Every error carries an API ``code`` and an HTTP ``status``; the API turns them into
``{"error": {"code": ..., "message": ...}}`` and the agent turns them into honest replies.
"""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    """Base class: a business rule said no."""

    status = 400
    code = "invalid_request"

    def __init__(self, message: str, *, code: str | None = None, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details or {}


class Unauthenticated(DomainError):
    status = 401
    code = "unauthenticated"


class PermissionDenied(DomainError):
    """The caller lacks a permission. ``permission`` names it; the denial is written to the audit log."""

    status = 403
    code = "permission_denied"

    def __init__(self, message: str, *, permission: str = "", details: dict[str, Any] | None = None) -> None:
        super().__init__(message, details=details)
        self.permission = permission
        self.audited = False


class NotFound(DomainError):
    status = 404
    code = "not_found"

    def __init__(self, what: str = "Record") -> None:
        super().__init__(f"{what} not found.")


class Conflict(DomainError):
    """The request is valid but the current state does not allow it (wrong status, duplicate, approval missing)."""

    status = 409
    code = "conflict"


class Invalid(DomainError):
    status = 422
    code = "validation_error"


class TooLarge(DomainError):
    status = 413
    code = "too_large"


class UpstreamError(DomainError):
    """An external system (connector target, model provider) failed or refused."""

    status = 502
    code = "upstream_error"
