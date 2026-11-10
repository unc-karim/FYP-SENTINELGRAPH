"""Validate persistence, schema, identifiers, timestamps, and append semantics."""

import json
from datetime import datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from common.logging.event_logger import Event, EventLogger


def test_jsonl_fields_and_consistent_run_ids(event_logger):
    event_logger.emit("run_started", "started")
    event_logger.emit("run_completed")
    assert event_logger.path.exists()
    rows = [json.loads(line) for line in event_logger.path.read_text().splitlines()]
    required = {"schema_version", "event_id", "run_id", "timestamp_utc", "event_type", "agent_id", "status"}
    assert len(rows) == 2
    assert len({row["event_id"] for row in rows}) == 2
    for row in rows:
        assert required <= row.keys()
        Event.model_validate(row)
        UUID(row["event_id"])
        assert row["run_id"] == "unit-test-run"
        assert row["timestamp_utc"].endswith("Z")
        assert datetime.fromisoformat(row["timestamp_utc"].replace("Z", "+00:00")).utcoffset().total_seconds() == 0


def test_reject_invalid_event_before_writing(event_logger):
    with pytest.raises(ValidationError):
        event_logger.emit("invented_event")
    assert event_logger.path.read_text() == ""


def test_reject_reusing_an_existing_log(event_logger):
    event_logger.emit("run_started", "started")
    with pytest.raises(FileExistsError):
        EventLogger(event_logger.path, "another-run")
    assert len(event_logger.path.read_text().splitlines()) == 1


def test_details_are_valid_json(event_logger):
    event_logger.emit("tool_requested", tool_id="get_resource_metadata", details={"resource_id": "protected_document"})
    row = json.loads(event_logger.path.read_text())
    assert row["details"]["resource_id"] == "protected_document"
