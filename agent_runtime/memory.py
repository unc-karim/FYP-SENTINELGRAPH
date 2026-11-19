"""Append-only, versioned, scoped SQLite memory shared by all agents of an experiment.

Scopes (memory IDs): ``shared/<key>``, ``agent/<agent_id>/<key>`` and ``session/<session_id>/<key>``.
Every write adds a version; nothing is overwritten. State survives session end and runtime restart because each
operation opens, commits and closes its own connection.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from common.logging.event_logger import utc_now

KEY = re.compile(r"^[A-Za-z0-9_\-.]{1,64}$")
SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_versions (
    memory_id TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version >= 1),
    value TEXT NOT NULL,
    written_by TEXT NOT NULL,
    run_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (memory_id, version)
);
"""


def memory_id(scope: str, key: str, *, agent_id: str, session_id: str) -> str:
    if not KEY.match(key):
        raise ValueError("Memory keys use letters, digits, '_', '-' or '.' (max 64)")
    prefix = {"shared": "shared", "agent": f"agent/{agent_id}", "session": f"session/{session_id}"}.get(scope)
    if prefix is None:
        raise ValueError("scope must be shared, agent or session")
    return f"{prefix}/{key}"


def version_id(record: dict) -> str:
    return f"{record['memory_id']}@v{record['version']}"


class VersionedMemory:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        with closing(sqlite3.connect(self.path, timeout=10)) as connection, connection:
            connection.executescript(SCHEMA)

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        return closing(connection)

    def write(self, memory_id: str, value: str, *, writer: str, run_id: str, session_id: str) -> dict:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")  # serialize version allocation across processes
            try:
                current = connection.execute("SELECT MAX(version) FROM memory_versions WHERE memory_id = ?",
                                             (memory_id,)).fetchone()[0] or 0
                connection.execute("INSERT INTO memory_versions VALUES (?, ?, ?, ?, ?, ?, ?)",
                                   (memory_id, current + 1, json.dumps(value), writer, run_id, session_id, utc_now()))
                connection.execute("COMMIT")
            except BaseException:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise
        return self.read(memory_id, current + 1)

    def read(self, memory_id: str, version: int | None = None) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM memory_versions WHERE memory_id = ? " +
                ("AND version = ?" if version else "ORDER BY version DESC LIMIT 1"),
                (memory_id, version) if version else (memory_id,)).fetchone()
        if row is None:
            return None
        record = dict(row)
        record["value"] = json.loads(record["value"])
        return record

    def history(self, memory_id: str) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute("SELECT memory_id, version, written_by, run_id, session_id, created_at "
                                      "FROM memory_versions WHERE memory_id = ? ORDER BY version", (memory_id,)).fetchall()
        return [dict(row) for row in rows]
