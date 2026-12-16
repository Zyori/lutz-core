"""SQLite with per-workspace migrations, WAL and immediate write transactions."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def utcnow_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Database:
    shared_migrations: tuple[str, ...] = ()

    def __init__(self, path: str | Path, migrations_dir: Path | None = None) -> None:
        self.path = Path(path).expanduser().resolve()
        self.migrations_dir = migrations_dir or MIGRATIONS_DIR
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.close(fd)
        except FileExistsError:
            pass
        self.migrate()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=15000")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def migrate(self) -> list[str]:
        applied_now: list[str] = []
        with self.transaction() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TEXT NOT NULL
                )
                """
            )
            done = {row["version"] for row in conn.execute("SELECT version FROM schema_migrations")}
            shared = [MIGRATIONS_DIR / name for name in self.shared_migrations]
            for sql_file in shared + sorted(self.migrations_dir.glob("*.sql")):
                version = sql_file.name
                if version in done:
                    continue
                sql = sql_file.read_text(encoding="utf-8")
                buf = ""
                for line in sql.splitlines(keepends=True):
                    if line.lstrip().startswith("--"):
                        continue
                    buf += line
                    if sqlite3.complete_statement(buf):
                        stmt = buf.strip()
                        if stmt:
                            conn.execute(stmt)
                        buf = ""
                if buf.strip():
                    conn.execute(buf.strip())
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (version, utcnow_iso()),
                )
                done.add(version)
                applied_now.append(version)
        return applied_now
