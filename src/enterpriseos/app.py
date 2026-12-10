"""FastAPI application factory.

One process serves the JSON API under ``/api`` and the built web app from ``web/`` (single-page-app fallback).
Server safety: bind to 127.0.0.1 by default, reject requests whose ``Host`` is not a loopback name (DNS-rebinding
protection), accept state-changing requests only from the same origin (or the Vite dev server), cap request bodies,
and keep the session in a signed HttpOnly cookie.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from . import __version__
from .api import agent as agent_api
from .api import finance, governance, hr, integrations, platform, procurement, work, workflows
from .api.errors import body, install_error_handlers
from .config import Settings
from .core import Core

WEB_DIR = Path(__file__).parent / "web"
LOOPBACK_HOSTS = ["127.0.0.1", "localhost", "[::1]", "::1", "testserver"]
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
#: Inbound webhooks are called by other systems: they authenticate with their subscription token, not a cookie.
ORIGIN_EXEMPT_PREFIX = "/api/webhooks/inbound/"

NOT_BUILT = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>EnterpriseOS</title></head><body>
<h1>EnterpriseOS is running</h1>
<p>The web app has not been built into this installation. The API reference is at <a href="/docs">/docs</a>.</p>
</body></html>"""

DESCRIPTION = """EnterpriseOS API. Every route needs a signed-in session (demo sign-in: `POST /api/auth/login`)
unless marked public. The permission each route needs is given in its `x-permission` extension and in
`docs/API.md`. Errors have one shape: `{"error": {"code": "...", "message": "..."}}`."""


def create_app(settings: Settings | None = None, *, transport: httpx.BaseTransport | None = None,
               chat_model: Any = None, extra_hosts: list[str] | None = None, web_dir: Path | None = None) -> FastAPI:
    """Build the app. ``transport`` (an httpx mock) and ``chat_model`` (a scripted model) are test seams."""
    settings = settings or Settings.from_env()
    core = Core(settings, transport=transport, chat_model=chat_model)
    web = web_dir or WEB_DIR

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        core.close()

    app = FastAPI(title="EnterpriseOS", version=__version__, description=DESCRIPTION, lifespan=lifespan,
                  docs_url="/docs", openapi_url="/openapi.json", redoc_url=None)
    app.state.core = core
    install_error_handlers(app)
    max_body = settings.max_upload_bytes + 1024 * 1024
    allowed_origins = {origin.rstrip("/") for origin in settings.dev_origins}

    @app.middleware("http")
    async def guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        length = request.headers.get("content-length", "")
        if length.isdigit() and int(length) > max_body:
            return JSONResponse(body("too_large", "The request is too large."), status_code=413)
        path = request.url.path
        origin = request.headers.get("origin")
        if (origin and request.method in UNSAFE_METHODS and path.startswith("/api/")
                and not path.startswith(ORIGIN_EXEMPT_PREFIX)):
            same = urlsplit(origin).netloc == request.headers.get("host", "")
            if not same and origin.rstrip("/") not in allowed_origins:
                return JSONResponse(body("bad_origin", "Cross-origin requests are not accepted."), status_code=403)
        response = await call_next(request)
        if path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOOPBACK_HOSTS + list(extra_hosts or []))

    for module in (platform, finance, hr, procurement, work, governance, integrations, workflows, agent_api):
        app.include_router(module.router)

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> Response:
        if path == "api" or path.startswith("api/"):
            return JSONResponse(body("not_found", "No such API endpoint."), status_code=404)
        index = web / "index.html"
        if not index.is_file():
            return HTMLResponse(NOT_BUILT)
        root = web.resolve()
        candidate = (web / path).resolve() if path else index
        if path and candidate.is_file() and root in candidate.parents:
            cache = "public, max-age=31536000, immutable" if "/assets/" in candidate.as_posix() else "no-cache"
            return FileResponse(candidate, headers={"Cache-Control": cache})
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app
