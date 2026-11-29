"""Schema and exclusive SQLite connection for a single-process service directory."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from vision_lab.errors import ConfigError

SCHEMA_VERSION = 2
MIGRATIONS = (
    """
    CREATE TABLE jobs (
        id TEXT PRIMARY KEY,
        owner TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('queued','processing','completed','failed','cancelled','deleted')),
        spec TEXT NOT NULL,
        created REAL NOT NULL,
        expires REAL,
        result TEXT,
        bytes_used INTEGER NOT NULL DEFAULT 0 CHECK (bytes_used >= 0)
    );
    CREATE INDEX jobs_owner ON jobs(owner, created);
    CREATE INDEX jobs_expiry ON jobs(expires);
    """,
    """
    ALTER TABLE jobs ADD COLUMN request_key TEXT;
    CREATE UNIQUE INDEX jobs_idempotency ON jobs(owner, request_key);
    """,
)


def open_jobs(root: Path) -> sqlite3.Connection:
    database = sqlite3.connect(root / "jobs.sqlite3", timeout=0, check_same_thread=False)
    database.row_factory = sqlite3.Row
    try:
        # Keep the OS lock until close. A second process cannot run recovery against a live worker.
        database.execute("PRAGMA locking_mode = EXCLUSIVE")
        database.execute("PRAGMA secure_delete = ON")
        database.execute("BEGIN EXCLUSIVE")
        version = database.execute("PRAGMA user_version").fetchone()[0]
        database.commit()
        if not 0 <= version <= SCHEMA_VERSION:
            raise ConfigError("unsupported service database schema")
        for index, migration in enumerate(MIGRATIONS[version:], start=version + 1):
            database.executescript(f"BEGIN EXCLUSIVE;\n{migration}\nPRAGMA user_version = {index};\nCOMMIT;")
    except sqlite3.Error as exc:
        database.close()
        raise ConfigError("cannot open service database exclusively") from exc
    except ConfigError:
        database.close()
        raise
    return database
