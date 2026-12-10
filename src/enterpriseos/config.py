"""Process settings.

Everything a user keeps (the SQLite database, uploaded files, the session secret, model and connector credentials)
lives under one data folder: ``$ENTERPRISEOS_HOME`` or ``~/.enterpriseos``. Settings changed in the app at runtime
(roles, approval policies, agent autonomy, active model) are stored in the database, not here.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field

DEFAULT_PORT = 8800
DEV_PORT = 5183
UPLOAD_EXTENSIONS = (".csv", ".xlsx", ".txt", ".md", ".pdf", ".docx", ".json")


def default_home() -> Path:
    """``$ENTERPRISEOS_HOME`` if set, else ``~/.enterpriseos``."""
    env = os.environ.get("ENTERPRISEOS_HOME", "").strip()
    return Path(env).expanduser() if env else Path.home() / ".enterpriseos"


class Settings(BaseModel):
    """Configuration for the server, the command line and tests."""

    home: Path = Field(default_factory=default_home)
    host: str = "127.0.0.1"
    port: int = Field(default=DEFAULT_PORT, ge=1, le=65535)
    max_upload_mb: int = Field(default=25, ge=1)
    #: Pins "today" (tests and reproducible demos). ``None`` uses the real calendar date.
    today: date | None = None
    #: Pins the seed reference date used the first time a data folder is created. ``None`` uses ``today``.
    reference_date: date | None = None
    #: Seed the NovaTech demo company when the database is empty.
    seed_demo: bool = True
    session_hours: int = Field(default=12, ge=1)
    #: Outbound HTTP made by connectors: timeout in seconds and maximum response size read.
    outbound_timeout: float = Field(default=8.0, gt=0)
    outbound_max_bytes: int = Field(default=5 * 1024 * 1024, ge=1024)
    dev_origins: list[str] = Field(
        default_factory=lambda: [f"http://localhost:{DEV_PORT}", f"http://127.0.0.1:{DEV_PORT}"])

    @classmethod
    def from_env(cls, **overrides: object) -> Settings:
        """Settings with ``ENTERPRISEOS_*`` environment overrides applied, then explicit ``overrides``."""
        values: dict[str, object] = {}
        pinned = os.environ.get("ENTERPRISEOS_TODAY", "").strip()
        if pinned:
            values["today"] = date.fromisoformat(pinned)
        values.update({k: v for k, v in overrides.items() if v is not None})
        return cls(**values)  # type: ignore[arg-type]

    @property
    def db_path(self) -> Path:
        return self.home / "enterpriseos.db"

    @property
    def files_dir(self) -> Path:
        return self.home / "files"

    @property
    def staging_dir(self) -> Path:
        return self.home / "staging"

    @property
    def secret_path(self) -> Path:
        return self.home / "session.key"

    @property
    def credentials_path(self) -> Path:
        return self.home / "credentials.json"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def ensure_dirs(self) -> None:
        """Create the data folder and its sub-folders (owner-only on POSIX)."""
        for folder in (self.home, self.files_dir, self.staging_dir):
            folder.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(self.home, 0o700)
