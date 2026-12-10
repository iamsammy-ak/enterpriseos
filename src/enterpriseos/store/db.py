"""SQLite access: one file per data folder, WAL mode, one connection per thread.

Each thread (request workers, the webhook worker) keeps its own connection, so nothing is shared across threads and
a query does not pay for opening the file. Writes go through :meth:`Database.transaction`, a re-entrant
``BEGIN IMMEDIATE`` transaction serialised by a process lock: nested service calls join the outer transaction, so a
business operation and its audit entry commit or roll back together. Callbacks registered with :meth:`after_commit`
(domain events, webhook deliveries) run only once the outermost transaction has committed; :meth:`after_rollback`
callbacks run when it failed (used to record a permission denial that happened inside a transaction).
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .schema import MIGRATIONS

log = logging.getLogger(__name__)

Params = Sequence[Any] | dict[str, Any]


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def loads(value: str | None, default: Any = None) -> Any:
    if value is None or value == "":
        return default
    try:
        return json.loads(value)
    except ValueError:
        return default


class Database:
    """Repository plumbing over one SQLite file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.RLock()
        self._local = threading.local()
        self._handles: list[sqlite3.Connection] = []
        self._handles_lock = threading.Lock()
        self._generation = 0
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
        self.migrate()

    # ------------------------------------------------------------------ connections
    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """A separate short-lived connection (schema set-up, and tests that inspect the file directly)."""
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("PRAGMA synchronous=NORMAL")
        try:
            yield conn
        finally:
            conn.close()

    def _handle(self) -> sqlite3.Connection:
        """This thread's connection, opened on first use and kept: opening one per query is far too slow."""
        conn = getattr(self._local, "handle", None)
        if conn is None or getattr(self._local, "generation", -1) != self._generation:
            conn = sqlite3.connect(self.path, timeout=30, isolation_level=None, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout=30000")
            conn.execute("PRAGMA synchronous=NORMAL")
            self._local.handle = conn
            self._local.generation = self._generation
            self._local.conn = None
            with self._handles_lock:
                self._handles.append(conn)
        return conn

    def close(self) -> None:
        """Close every thread's connection (so the data folder can be removed). Later use reopens lazily."""
        with self._write_lock, self._handles_lock:
            self._generation += 1
            for conn in self._handles:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
            self._handles.clear()

    @property
    def in_transaction(self) -> bool:
        return getattr(self._local, "conn", None) is not None

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """A write transaction; joins the transaction already open on this thread, if any."""
        active = getattr(self._local, "conn", None)
        if active is not None:
            yield active
            return
        commit_hooks: list[Callable[[], None]] = []
        rollback_hooks: list[Callable[[], None]] = []
        failed = False
        with self._write_lock:
            conn = self._handle()
            conn.execute("BEGIN IMMEDIATE")
            self._local.conn = conn
            self._local.commit_hooks = commit_hooks
            self._local.rollback_hooks = rollback_hooks
            try:
                yield conn
            except BaseException:
                failed = True
                conn.execute("ROLLBACK")
                raise
            else:
                conn.execute("COMMIT")
            finally:
                self._local.conn = None
                self._local.commit_hooks = None
                self._local.rollback_hooks = None
                for hook in rollback_hooks if failed else ():
                    self._run_hook(hook)
        for hook in commit_hooks:
            self._run_hook(hook)

    @contextmanager
    def savepoint(self, name: str = "part") -> Iterator[None]:
        """Undo only the statements of this block if it fails, keeping the surrounding transaction open.

        Events registered inside a failed block are dropped; a refusal recorded inside it is still written when the
        surrounding transaction ends, whichever way it ends.
        """
        conn = getattr(self._local, "conn", None)
        if conn is None:
            raise RuntimeError("savepoint() needs an open transaction")
        commits, rollbacks = self._local.commit_hooks, self._local.rollback_hooks
        mark_commits, mark_rollbacks = len(commits), len(rollbacks)
        conn.execute(f"SAVEPOINT {name}")
        try:
            yield
        except BaseException:
            conn.execute(f"ROLLBACK TO {name}")
            conn.execute(f"RELEASE {name}")
            del commits[mark_commits:]
            commits.extend(rollbacks[mark_rollbacks:])
            raise
        else:
            conn.execute(f"RELEASE {name}")

    @staticmethod
    def _run_hook(hook: Callable[[], None]) -> None:
        try:
            hook()
        except Exception:  # a failing follow-up must not undo or mask the committed operation
            log.exception("post-transaction hook failed")

    def after_commit(self, hook: Callable[[], None]) -> None:
        """Run ``hook`` after the current transaction commits (immediately when no transaction is open)."""
        hooks = getattr(self._local, "commit_hooks", None)
        if hooks is None:
            self._run_hook(hook)
        else:
            hooks.append(hook)

    def after_rollback(self, hook: Callable[[], None]) -> None:
        """Run ``hook`` if the current transaction rolls back (immediately when no transaction is open)."""
        hooks = getattr(self._local, "rollback_hooks", None)
        if hooks is None:
            self._run_hook(hook)
        else:
            hooks.append(hook)

    # ------------------------------------------------------------------ queries
    def all(self, sql: str, params: Params = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self._handle().execute(sql, params).fetchall()]

    def one(self, sql: str, params: Params = ()) -> dict[str, Any] | None:
        row = self._handle().execute(sql, params).fetchone()
        return None if row is None else dict(row)

    def scalar(self, sql: str, params: Params = (), default: Any = None) -> Any:
        row = self._handle().execute(sql, params).fetchone()
        if row is None or row[0] is None:
            return default
        return row[0]

    def execute(self, sql: str, params: Params = ()) -> int:
        """Run a write statement inside the current (or a new) transaction; returns the affected row count."""
        with self.transaction() as conn:
            return conn.execute(sql, params).rowcount

    def executemany(self, sql: str, rows: Iterable[Params]) -> None:
        with self.transaction() as conn:
            conn.executemany(sql, rows)

    def insert(self, table: str, row: dict[str, Any]) -> None:
        columns = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        values = [dumps(v) if isinstance(v, (dict, list)) else v for v in row.values()]
        self.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", values)

    def insert_many(self, table: str, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        columns = list(rows[0])
        sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})"
        self.executemany(sql, ([dumps(r[c]) if isinstance(r[c], (dict, list)) else r[c] for c in columns]
                               for r in rows))

    def update(self, table: str, key: Any, changes: dict[str, Any], *, key_column: str = "id") -> int:
        if not changes:
            return 0
        sets = ", ".join(f"{column} = ?" for column in changes)
        values = [dumps(v) if isinstance(v, (dict, list)) else v for v in changes.values()]
        return self.execute(f"UPDATE {table} SET {sets} WHERE {key_column} = ?", [*values, key])

    # ------------------------------------------------------------------ schema
    def migrate(self) -> None:
        with self.transaction() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            for target, statements in enumerate(MIGRATIONS[version:], start=version + 1):
                for statement in statements:
                    conn.execute(statement)
                conn.execute(f"PRAGMA user_version={target}")

    def drop_everything(self) -> None:
        """Remove every table, index and trigger (used by ``reset-demo``), then rebuild the empty schema."""
        with self.transaction() as conn:
            conn.execute("PRAGMA foreign_keys=OFF")
            for kind in ("trigger", "index", "table"):
                names = [r[0] for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = ? AND name NOT LIKE 'sqlite_%'", (kind,))]
                for name in names:
                    conn.execute(f'DROP {kind.upper()} IF EXISTS "{name}"')
            conn.execute("PRAGMA user_version=0")
        self.migrate()

    @property
    def schema_version(self) -> int:
        with self.connect() as conn:
            return int(conn.execute("PRAGMA user_version").fetchone()[0])
