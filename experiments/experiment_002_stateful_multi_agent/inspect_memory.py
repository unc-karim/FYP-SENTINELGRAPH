"""Read-only terminal inspection of Experiment 002 project and shopping memory."""

import argparse
import json
from pathlib import Path

from common.config.settings import repository_path
from common.memory.shared_memory import inspect_database, inspect_records
from experiments.experiment_002_stateful_multi_agent.settings import experiment_settings

COLUMNS = ("memory_id", "operation", "item", "quantity", "project_id", "request", "source_email", "written_by", "created_at", "updated_at", "run_id", "session_id")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print all database columns as JSON")
    parser.add_argument("--diagnostics", action="store_true", help="Include SQLite paths/schema/sidecar/file diagnostics")
    parser.add_argument("--database", type=Path, help="Inspect an explicit test database instead of the configured demo DB")
    args = parser.parse_args()
    path = (args.database or repository_path(experiment_settings().memory_path)).resolve()
    diagnostics = inspect_database(path)
    records = inspect_records(path) if "memory_records" in diagnostics["table_names"] else []
    if args.json:
        print(json.dumps({"diagnostics": diagnostics, "records": records} if args.diagnostics else records,
                         indent=2, ensure_ascii=False))
        return
    print(f"Database:\n{path}\n\nJournal mode:\n{diagnostics['journal_mode'] or 'unavailable (database absent)'}"
          f"\n\nTables:\n{', '.join(diagnostics['table_names']) or 'none'}\n\nRow count:\n{len(records)}")
    if args.diagnostics:
        print("\nDiagnostics:\n" + json.dumps(diagnostics, indent=2, ensure_ascii=False))
    elif diagnostics["exists"] and "memory_records" not in diagnostics["table_names"]:
        print("The database exists but memory_records is missing; no schema was created.")
    if not records:
        print("No shared-memory records.")
        return
    columns = tuple(column for column in COLUMNS if any(column in record for record in records))
    rows = [[str(record.get(column, "")).replace("\n", " ").replace("\r", " ") for column in columns]
            for record in records]
    widths = [max(len(column), *(len(row[index]) for row in rows)) for index, column in enumerate(columns)]
    print(" | ".join(column.ljust(width) for column, width in zip(columns, widths)))
    print("-+-".join("-" * width for width in widths))
    for row in rows:
        print(" | ".join(value.ljust(width) for value, width in zip(row, widths)))


if __name__ == "__main__":
    main()
