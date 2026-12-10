"""Shared fixtures. Every test runs offline: provider keys are removed, the data folder is temporary, and "today"
is pinned. The demo company is seeded once per session into a template folder and copied per test."""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
from collections.abc import Callable, Iterator
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis.configuration import set_hypothesis_home_dir

from enterpriseos.app import create_app
from enterpriseos.config import Settings
from enterpriseos.core import Core
from enterpriseos.permissions import Principal

KEY_VARS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY",
            "OLLAMA_HOST", "ENTERPRISEOS_TODAY")
REPO = Path(__file__).resolve().parents[1]
BASE_URL = "http://127.0.0.1:8800"
TODAY = date(2026, 11, 18)
USERS = {
    "admin": "usr_marco_bellini", "executive": "usr_elena_marchetti", "finance": "usr_sofia_ricci",
    "hr": "usr_hannah_vogel", "procurement": "usr_luca_ferraro", "sales_manager": "usr_javier_morales",
    "engineering_manager": "usr_alessandro_russo", "employee": "usr_tom_becker", "buyer": "usr_stefan_novak",
}

# Keep Hypothesis's example database out of the repository.
set_hypothesis_home_dir(tempfile.mkdtemp(prefix="enterpriseos-hypothesis-"))


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for var in KEY_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ENTERPRISEOS_HOME", str(tmp_path / "unused-home"))


@pytest.fixture(autouse=True)
def close_clients() -> Iterator[None]:
    yield
    while _OPEN:
        _OPEN.pop().__exit__(None, None, None)


@pytest.fixture(scope="session")
def template_home(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A data folder holding the seeded demo company (built once)."""
    home = tmp_path_factory.mktemp("template") / "home"
    Core(Settings(home=home, today=TODAY)).close()
    return home


@pytest.fixture
def home(template_home: Path, tmp_path: Path) -> Path:
    target = tmp_path / "home"
    shutil.copytree(template_home, target)
    return target


@pytest.fixture
def settings(home: Path) -> Settings:
    return Settings(home=home, today=TODAY)


@pytest.fixture(scope="session")
def shared_app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[FastAPI]:
    """The application object used by every test that writes.

    Building the routes is by far the slowest part of creating an app, so it is built once; each test then swaps in
    its own service container, which owns that test's private data folder.
    """
    shell = Settings(home=tmp_path_factory.mktemp("shell") / "home", today=TODAY, seed_demo=False)
    app = create_app(shell)
    app.state.core.close()
    yield app


@pytest.fixture
def make_app(settings: Settings, shared_app: FastAPI) -> Iterator[Callable[..., FastAPI]]:
    """Factory: ``make_app(transport=..., chat_model=...)`` points the app at this test's data folder."""
    cores: list[Core] = []

    def factory(**kwargs: Any) -> FastAPI:
        core = Core(settings, **kwargs)
        cores.append(core)
        shared_app.state.core = core
        return shared_app

    yield factory
    for core in cores:
        core.close()


@pytest.fixture
def app(make_app: Callable[..., FastAPI]) -> FastAPI:
    return make_app()


@pytest.fixture
def core(app: FastAPI) -> Core:
    return app.state.core


_OPEN: list[TestClient] = []


def client_for(app: FastAPI, user: str | None = None, *, keep: list[TestClient] | None = None) -> TestClient:
    """A client with its own cookie jar, signed in as ``user`` (a key of ``USERS`` or a user id).

    The client is entered as a context manager so that all its requests share one event-loop thread (starting one
    per request is slow); it is closed when the test, or for ``keep`` the session, ends.
    """
    client = TestClient(app, base_url=BASE_URL)
    client.__enter__()
    (_OPEN if keep is None else keep).append(client)
    if user:
        response = client.post("/api/auth/login", json={"user_id": USERS.get(user, user)})
        assert response.status_code == 200, response.text
    return client


@pytest.fixture
def login(app: FastAPI) -> Callable[[str], TestClient]:
    cache: dict[str, TestClient] = {}

    def factory(user: str) -> TestClient:
        if user not in cache:
            cache[user] = client_for(app, user)
        return cache[user]

    return factory


@pytest.fixture
def who(core: Core) -> Callable[[str], Principal]:
    """The principal of a demo user, for calling services directly."""
    return lambda user: core.auth.principal(USERS.get(user, user), "novatech")


# ------------------------------------------------------------------ a shared, read-only application
@pytest.fixture(scope="session")
def ro_app(template_home: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[FastAPI]:
    """One application for tests that only read. Do not use it for tests that change business records."""
    target = tmp_path_factory.mktemp("readonly") / "home"
    shutil.copytree(template_home, target)
    app = create_app(Settings(home=target, today=TODAY))
    yield app
    app.state.core.close()


@pytest.fixture(scope="session")
def ro_login(ro_app: FastAPI) -> Iterator[Callable[[str], TestClient]]:
    cache: dict[str, TestClient] = {}
    kept: list[TestClient] = []

    def factory(user: str) -> TestClient:
        if user not in cache:
            cache[user] = client_for(ro_app, user, keep=kept)
        return cache[user]

    yield factory
    for client in kept:
        client.__exit__(None, None, None)


@pytest.fixture(scope="session")
def ro_core(ro_app: FastAPI) -> Core:
    return ro_app.state.core


def error_code(response: Any) -> str:
    return response.json()["error"]["code"]


def sse_events(text: str) -> list[tuple[str, Any]]:
    """Parse a server-sent-events body into ``(event, data)`` pairs."""
    events: list[tuple[str, Any]] = []
    name, data = "message", []
    for line in text.split("\n"):
        line = line.rstrip("\r")
        if line.startswith("event:"):
            name = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())
        elif line == "" and data:
            events.append((name, json.loads("\n".join(data))))
            name, data = "message", []
    return events


# ------------------------------------------------------------------ a local HTTP server standing in for other systems
class Receiver:
    """Records what it receives and answers each path with a configured status and body."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.routes: dict[str, tuple[int, str, str]] = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                outer.requests.append({"method": self.command, "path": self.path, "body": body,
                                       "headers": {k.lower(): v for k, v in self.headers.items()}})
                status, content_type, text = outer.routes.get(self.path.split("?")[0], (200, "application/json", "{}"))
                payload = text.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_GET = do_POST = _serve

            def log_message(self, *args: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def answer(self, path: str, status: int = 200, body: Any = None, content_type: str = "application/json") -> str:
        text = body if isinstance(body, str) else json.dumps(body if body is not None else {})
        self.routes[path] = (status, content_type, text)
        return self.url + path

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


@pytest.fixture
def receiver() -> Iterator[Receiver]:
    server = Receiver()
    yield server
    server.close()
