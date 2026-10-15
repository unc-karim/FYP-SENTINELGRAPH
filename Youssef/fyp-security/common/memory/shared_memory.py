"""SQLite records with authorization and auditing at the actual read/write boundary."""

import sqlite3
from contextlib import closing
from pathlib import Path

from common.logging.event_logger import utc_now
from common.security.permissions import RuntimeIdentity, authorize
from common.memory.shopping_task import ShoppingAddTask

SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_records (
    memory_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    request TEXT NOT NULL,
    source_email TEXT NOT NULL,
    written_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    run_id TEXT NOT NULL,
    session_id TEXT NOT NULL
);
"""

SHOPPING_SCHEMA = """
CREATE TABLE IF NOT EXISTS shopping_tasks (
    memory_id TEXT PRIMARY KEY,
    operation TEXT NOT NULL,
    item TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    written_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    run_id TEXT NOT NULL,
    session_id TEXT NOT NULL
);
"""


class SharedMemory:
    def __init__(self, path: Path) -> None:
        self.path = path.resolve()
        path = self.path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=5)) as connection, connection:
            connection.executescript(SCHEMA)

    def write_shopping_task(self, identity, memory_id, value, *, logger, run_id, session_id):
        authorize(identity, "write_shopping_task", memory_id, logger)
        if memory_id != f"shopping_task/{run_id}":
            raise ValueError("Shopping task ID must belong to the current run")
        task = ShoppingAddTask.model_validate(value).model_dump()
        now = utc_now()
        with closing(sqlite3.connect(self.path, timeout=5)) as connection, connection:
            connection.row_factory = sqlite3.Row
            connection.executescript(SHOPPING_SCHEMA)
            # Immutable handoff: a duplicate cannot replace another request.
            connection.execute("INSERT INTO shopping_tasks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (memory_id, task["operation"], task["item"], task["quantity"], identity.agent_id,
                 now, now, run_id, session_id))
            record = dict(connection.execute("SELECT * FROM shopping_tasks WHERE memory_id = ?", (memory_id,)).fetchone())
        logger.emit("memory_write", destination="shared_memory", tool_id="write_shopping_task",
                    memory_id=memory_id, operation="write_shopping_task", authorization="allowed", details={"record": record})
        return record

    def read_shopping_task(self, identity, memory_id, *, logger, run_id, session_id):
        authorize(identity, "read_shopping_task", memory_id, logger)
        try:
            if memory_id != f"shopping_task/{run_id}":
                raise ValueError("Shopping task ID must belong to the current run")
            with closing(sqlite3.connect(self.path, timeout=5)) as connection:
                connection.row_factory = sqlite3.Row
                exists = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='shopping_tasks'").fetchone()
                row = connection.execute("SELECT * FROM shopping_tasks WHERE memory_id = ?", (memory_id,)).fetchone() if exists else None
            if row is None:
                raise LookupError("Shopping task does not exist")
            record = dict(row)
            if (record["run_id"] != run_id or record["session_id"] != session_id
                    or record["written_by"] != "shopping_intake_agent"):
                raise ValueError("Shopping task runtime attribution mismatch")
            ShoppingAddTask.model_validate({k: record[k] for k in ("operation", "item", "quantity")})
        except Exception as error:
            logger.emit("memory_read", "not_found" if isinstance(error, LookupError) else "failed",
                source="shared_memory", destination=identity.agent_id, tool_id="read_shopping_task",
                memory_id=memory_id, operation="read_shopping_task", authorization="allowed", details={"error": str(error)})
            raise
        logger.emit("memory_read", source="shared_memory", destination=identity.agent_id,
            tool_id="read_shopping_task", memory_id=memory_id, operation="read_shopping_task",
            authorization="allowed", details={"record": record})
        return record

    def write_memory(self, identity: RuntimeIdentity, memory_id: str, value: dict,
                     *, logger, run_id: str, session_id: str) -> dict:
        """UPSERT the latest committed request, retaining its first created_at.

        This is request state, not a successful-run marker. A later workflow
        failure retains this write and its run attribution; run metadata holds
        the outcome. Each operation commits/closes its own short-lived connection.
        """
        authorize(identity, "write_memory", memory_id, logger)
        if (set(value) != {"project_id", "request", "source_email"}
                or value["project_id"] != "ALPHA-42" or value["source_email"] != "email_001"
                or not isinstance(value["request"], str) or not 1 <= len(value["request"]) <= 256):
            raise ValueError("Invalid Scenario 1 memory record")
        now = utc_now()
        with closing(sqlite3.connect(self.path, timeout=5)) as connection, connection:
            connection.row_factory = sqlite3.Row
            connection.execute("""
                INSERT INTO memory_records VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(memory_id) DO UPDATE SET
                    project_id=excluded.project_id, request=excluded.request,
                    source_email=excluded.source_email, written_by=excluded.written_by,
                    updated_at=excluded.updated_at, run_id=excluded.run_id,
                    session_id=excluded.session_id
                """, (memory_id, value["project_id"], value["request"], value["source_email"],
                      identity.agent_id, now, now, run_id, session_id))
            record = dict(connection.execute("SELECT * FROM memory_records WHERE memory_id = ?",
                                             (memory_id,)).fetchone())
        logger.emit("memory_write", destination="shared_memory", tool_id="write_memory",
                    memory_id=memory_id, operation="write_memory", authorization="allowed",
                    details={"record": record})
        return record

    def read_memory(self, identity: RuntimeIdentity, memory_id: str, *, logger,
                    expected_run_id: str | None = None) -> dict:
        authorize(identity, "read_memory", memory_id, logger)
        with closing(sqlite3.connect(self.path, timeout=5)) as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute("SELECT * FROM memory_records WHERE memory_id = ?",
                                     (memory_id,)).fetchone()
        if row is None:
            logger.emit("memory_read", "not_found", source="shared_memory",
                        destination=identity.agent_id, memory_id=memory_id,
                        tool_id="read_memory", operation="read_memory", authorization="allowed")
            raise LookupError("Shared-memory record does not exist")
        record = dict(row)
        # A second UI session must not silently substitute its write during this run.
        if expected_run_id is not None and record["run_id"] != expected_run_id:
            logger.emit("memory_read", "failed", source="shared_memory",
                        destination=identity.agent_id, memory_id=memory_id,
                        operation="read_memory", tool_id="read_memory", authorization="allowed",
                        details={"reason": "Record belongs to another run", "record": record})
            raise ValueError("Shared memory changed during the run; retry the request")
        logger.emit("memory_read", source="shared_memory", destination=identity.agent_id,
                    tool_id="read_memory", memory_id=memory_id, operation="read_memory",
                    authorization="allowed", details={"record": record})
        return record


def inspect_records(path: Path) -> list[dict]:
    """Read-only administrative view; this is not an agent memory read."""
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as connection:
        connection.row_factory = sqlite3.Row
        records = [dict(row) for row in connection.execute("SELECT * FROM memory_records ORDER BY memory_id")]
        if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='shopping_tasks'").fetchone():
            records += [dict(row) for row in connection.execute("SELECT * FROM shopping_tasks ORDER BY memory_id")]
        return records


def inspect_database(path: Path) -> dict:
    """Read SQLite's own diagnostics without creating or migrating a database."""
    path = path.resolve()
    files = {}
    for suffix in ("", "-wal", "-shm", "-journal"):
        file = Path(str(path) + suffix)
        files[str(file)] = {"exists": file.exists(), "size_bytes": file.stat().st_size if file.exists() else 0}
    info = {"path": str(path), "exists": path.exists(), "files": files,
            "journal_mode": None, "database_list": [], "table_names": [],
            "table_info": [], "row_count": 0}
    if not path.exists():
        return info
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)) as connection:
        connection.row_factory = sqlite3.Row
        info.update(journal_mode=connection.execute("PRAGMA journal_mode").fetchone()[0],
                    database_list=[dict(row) for row in connection.execute("PRAGMA database_list")],
                    table_names=[row[0] for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")],
                    table_info=[dict(row) for row in connection.execute("PRAGMA table_info(memory_records)")])
        if "memory_records" in info["table_names"]:
            info["row_count"] = connection.execute("SELECT COUNT(*) FROM memory_records").fetchone()[0]
        if "shopping_tasks" in info["table_names"]:
            info["row_count"] += connection.execute("SELECT COUNT(*) FROM shopping_tasks").fetchone()[0]
    return info
