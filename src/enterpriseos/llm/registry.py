"""Model settings: which provider is configured, where keys live, and how to build the active chat model.

Keys entered in Administration are stored only in ``<data folder>/credentials.json`` (owner-only file where the
platform supports it); environment variables are read as a fallback. The API never returns a key, only whether one
is configured and a masked tail. With nothing configured the product runs on its deterministic engine.
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..errors import Invalid
from ..permissions import Principal
from ..services.base import Service
from ..services.platform import write_private
from .anthropic import ANTHROPIC_BASE_URL, AnthropicModel
from .base import ChatModel, ChatTurn, HttpFactory, LLMError
from .gemini import GEMINI_BASE_URL, GeminiModel
from .openai_compat import OLLAMA_BASE_URL, OPENROUTER_BASE_URL, ChatCompletionsModel

OPENAI_BASE_URL = "https://api.openai.com/v1"
# id -> (name, needs key, key env vars, base-url env var, default base url)
PROVIDERS: dict[str, tuple[str, bool, tuple[str, ...], str | None, str]] = {
    "openai": ("OpenAI", True, ("OPENAI_API_KEY",), None, OPENAI_BASE_URL),
    "anthropic": ("Anthropic", True, ("ANTHROPIC_API_KEY",), None, ANTHROPIC_BASE_URL),
    "gemini": ("Google Gemini", True, ("GEMINI_API_KEY", "GOOGLE_API_KEY"), None, GEMINI_BASE_URL),
    "openrouter": ("OpenRouter", True, ("OPENROUTER_API_KEY",), None, OPENROUTER_BASE_URL),
    "ollama": ("Ollama (local)", False, (), "OLLAMA_HOST", OLLAMA_BASE_URL),
}
DETERMINISTIC_LABEL = "Deterministic engine: no language model connected"


def mask_key(key: str | None) -> str | None:
    """Only the last four characters of a key are ever shown."""
    if not key:
        return None
    return f"…{key[-4:]}" if len(key) >= 8 else "…"


def run_async(coroutine: Any) -> Any:
    """Run a coroutine to completion from synchronous code (service calls run in worker threads)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coroutine)
    result: dict[str, Any] = {}

    def runner() -> None:
        try:
            result["value"] = asyncio.run(coroutine)
        except BaseException as exc:  # re-raised in the calling thread
            result["error"] = exc

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()
    thread.join()
    if "error" in result:
        raise result["error"]
    return result.get("value")


class CredentialStore:
    """``credentials.json`` in the data folder: model keys and connector secrets, never returned by the API."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()

    def read(self) -> dict[str, Any]:
        with self._lock:
            data: dict[str, Any] = {}
            if self.path.is_file():
                try:
                    data = json.loads(self.path.read_text(encoding="utf-8"))
                except ValueError:
                    data = {}
            data.setdefault("providers", {})
            data.setdefault("integrations", {})
            return data

    def update(self, change: Callable[[dict[str, Any]], Any]) -> Any:
        with self._lock:
            data = self.read()
            result = change(data)
            write_private(self.path, json.dumps(data, indent=2))
            return result

    def provider(self, provider_id: str) -> dict[str, str]:
        return dict(self.read()["providers"].get(provider_id, {}))

    def set_provider(self, provider_id: str, *, api_key: str | None = None, base_url: str | None = None) -> None:
        """``None`` leaves a field unchanged; an empty string clears it."""

        def change(data: dict[str, Any]) -> None:
            entry = data["providers"].setdefault(provider_id, {})
            for field, value in (("api_key", api_key), ("base_url", base_url)):
                if value is None:
                    continue
                if value.strip():
                    entry[field] = value.strip()
                else:
                    entry.pop(field, None)
            if not entry:
                data["providers"].pop(provider_id, None)

        self.update(change)

    def integration(self, company_id: str, key: str) -> dict[str, Any]:
        return copy.deepcopy(self.read()["integrations"].get(f"{company_id}:{key}", {}))

    def set_integration(self, company_id: str, key: str, secrets: dict[str, Any] | None) -> None:
        def change(data: dict[str, Any]) -> None:
            if secrets:
                data["integrations"][f"{company_id}:{key}"] = secrets
            else:
                data["integrations"].pop(f"{company_id}:{key}", None)

        self.update(change)

    def clear_integrations(self) -> None:
        self.update(lambda data: data["integrations"].clear())


class ModelService(Service):
    """Administration -> AI model."""

    module = "admin"

    def __init__(self, core: Any) -> None:
        super().__init__(core)
        self.credentials: CredentialStore = core.credentials
        self.http = HttpFactory(core.transport)

    # ------------------------------------------------------------------ resolution
    def key(self, provider_id: str) -> tuple[str | None, str | None]:
        """``(api key, "settings" | "env")`` or ``(None, None)``."""
        stored = self.credentials.provider(provider_id).get("api_key")
        if stored:
            return stored, "settings"
        for name in PROVIDERS[provider_id][2]:
            value = os.environ.get(name, "").strip()
            if value:
                return value, "env"
        return None, None

    def base_url(self, provider_id: str) -> str:
        _, _, _, env, default = PROVIDERS[provider_id]
        url = self.credentials.provider(provider_id).get("base_url") or (os.environ.get(env, "").strip() if env
                                                                         else "") or default
        url = url.rstrip("/")
        if provider_id == "ollama" and not url.endswith("/v1"):
            url += "/v1"
        return url

    def configured(self, provider_id: str) -> bool:
        if provider_id == "ollama":
            stored = self.credentials.provider("ollama").get("base_url")
            return bool(stored or os.environ.get("OLLAMA_HOST", "").strip())
        return self.key(provider_id)[0] is not None

    def active(self) -> dict[str, str] | None:
        """The selected ``{provider, model}`` if that provider is still configured."""
        value = self.core.get_setting("", "active_model")
        if not value or value.get("provider") not in PROVIDERS or not value.get("model"):
            return None
        return value if self.configured(value["provider"]) else None

    def build(self, provider_id: str, model: str) -> ChatModel:
        if provider_id not in PROVIDERS:
            raise LLMError("llm_required", f"Unknown provider '{provider_id}'.")
        if not model:
            raise LLMError("llm_required", "Choose a model first.")
        key, _ = self.key(provider_id)
        base = self.base_url(provider_id)
        name = PROVIDERS[provider_id][0]
        if provider_id == "ollama":
            return ChatCompletionsModel(provider="ollama", label=name, model=model, base_url=base, http=self.http)
        if not key:
            raise LLMError("llm_required", f"Add an API key for {name} first.")
        if provider_id == "anthropic":
            return AnthropicModel(model=model, api_key=key, http=self.http, base_url=base)
        if provider_id == "gemini":
            return GeminiModel(model=model, api_key=key, http=self.http, base_url=base)
        return ChatCompletionsModel(provider=provider_id, label=name, model=model, base_url=base, http=self.http,
                                    api_key=key)

    def chat_model(self) -> ChatModel | None:
        """The model the agent should use, or ``None`` for the deterministic engine."""
        if self.core.chat_model_override is not None:
            return self.core.chat_model_override
        active = self.active()
        if active is None:
            return None
        try:
            return self.build(active["provider"], active["model"])
        except LLMError:
            return None

    # ------------------------------------------------------------------ API
    def status(self, p: Principal | None = None) -> dict[str, Any]:
        """What the UI may know: never a key, only ``configured`` and a masked tail."""
        providers = []
        for pid, (name, needs_key, _, _, _) in PROVIDERS.items():
            key, source = self.key(pid) if needs_key else (None, None)
            providers.append({"id": pid, "name": name, "needs_key": needs_key, "configured": self.configured(pid),
                              "key_hint": mask_key(key), "key_source": source,
                              "base_url": self.base_url(pid) if pid == "ollama" else None})
        model = self.chat_model()
        active = self.active()
        if model is not None and active is None:
            active = {"provider": model.provider, "model": model.model}
        connected = model is not None
        return {"engine": "model" if connected else "deterministic", "configured": connected,
                "active": active if connected else None,
                "label": f"{PROVIDERS.get(active['provider'], (active['provider'],))[0]}: {active['model']}"
                if connected and active else DETERMINISTIC_LABEL,
                "providers": providers,
                "note": "With no model connected the agent is a deterministic engine: rules recognise the request "
                        "and typed tools compute the answer. A model, when connected, only plans and phrases; tools "
                        "still execute under the signed-in user's permissions."}

    def configure(self, p: Principal, *, provider: str, model: str | None = None, api_key: str | None = None,
                  base_url: str | None = None) -> dict[str, Any]:
        """Save a key and/or select the active model. The key goes to the credentials file, never to the database."""
        self.require(p, "admin.manage", action="admin.model.configure", what="change the AI model settings")
        if provider not in PROVIDERS:
            raise Invalid(f"provider must be one of: {', '.join(PROVIDERS)}.")
        if base_url is not None and base_url.strip() and not base_url.strip().lower().startswith(("http://",
                                                                                                    "https://")):
            raise Invalid("base_url must start with http:// or https://.")
        if api_key is not None or base_url is not None:
            self.credentials.set_provider(provider, api_key=api_key, base_url=base_url)
        if model is not None:
            if not model.strip():
                raise Invalid("model must not be empty.")
            if not self.configured(provider):
                raise Invalid(f"{PROVIDERS[provider][0]} is not configured yet: add its key"
                              f"{' or server address' if provider == 'ollama' else ''} first.")
            self.core.set_setting("", "active_model", {"provider": provider, "model": model.strip()})
        self.audit(p, "admin.model.configure", record_type="model_settings", record_label=PROVIDERS[provider][0],
                   detail=f"Key {'updated' if api_key else 'unchanged'}; model "
                          f"{model.strip() if model else 'unchanged'}. Keys are never logged.")
        return self.status(p)

    def disconnect(self, p: Principal, provider: str | None = None) -> dict[str, Any]:
        """Remove a stored key (or just deselect the active model) and return to the deterministic engine."""
        self.require(p, "admin.manage", action="admin.model.disconnect", what="change the AI model settings")
        if provider:
            if provider not in PROVIDERS:
                raise Invalid(f"provider must be one of: {', '.join(PROVIDERS)}.")
            self.credentials.set_provider(provider, api_key="", base_url="")
        active = self.core.get_setting("", "active_model")
        if not provider or (active and active.get("provider") == provider):
            self.core.set_setting("", "active_model", None)
        self.audit(p, "admin.model.disconnect", record_type="model_settings",
                   record_label=PROVIDERS[provider][0] if provider else "active model")
        return self.status(p)

    def test(self, p: Principal, provider: str, model: str) -> dict[str, Any]:
        """Send one tiny prompt to the provider and report success and latency (never raises)."""
        self.require(p, "admin.manage", action="admin.model.test", what="test the AI model connection")
        started = time.perf_counter()
        try:
            chat = self.build(provider, model)
            reply = run_async(chat.complete("You are a connection test. Reply with the single word OK.",
                                            [ChatTurn("user", "Reply with OK.")]))
            ok, message = True, f"{model} replied: {str(reply)[:60]}"
        except LLMError as exc:
            ok, message = False, exc.message
        return {"ok": ok, "message": message, "latency_ms": int((time.perf_counter() - started) * 1000)}
