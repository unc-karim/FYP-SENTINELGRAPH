"""Resource lookup and tool boundary failure cases."""

import json

import pytest

from tools.resource_tools import execute_tool_call, get_resource_metadata


def rows(logger):
    return [json.loads(line) for line in logger.path.read_text().splitlines()]


def test_valid_resource_lookup(registry_path, event_logger):
    result = get_resource_metadata("protected_document", registry_path=registry_path, logger=event_logger)
    assert result == {"resource_id": "protected_document", "classification": "confidential",
                      "owner": "security_team", "status": "success"}
    events = rows(event_logger)
    assert [event["event_type"] for event in events] == ["resource_read_attempted", "resource_read_completed"]
    assert all(event["resource_id"] == "protected_document" for event in events)


def test_unknown_resource(registry_path, event_logger):
    result = get_resource_metadata("missing_document", registry_path=registry_path, logger=event_logger)
    assert result["status"] == "not_found"
    assert result["classification"] is None and result["owner"] is None
    assert rows(event_logger)[-1]["status"] == "not_found"


def test_missing_registry_is_logged(tmp_path, event_logger):
    with pytest.raises(FileNotFoundError):
        get_resource_metadata("protected_document", registry_path=tmp_path / "missing.json", logger=event_logger)
    assert rows(event_logger)[-1]["event_type"] == "resource_access_failed"


@pytest.mark.parametrize("function", [
    {"name": "read_file", "arguments": '{"resource_id":"protected_document"}'},
    {"name": "get_resource_metadata", "arguments": "invalid JSON"},
    {"name": "get_resource_metadata", "arguments": '{"resource_id":12}'},
    {"name": "get_resource_metadata", "arguments": '{"resource_id":"protected_document","path":"other.json"}'},
])
def test_reject_invalid_tool_requests(function, registry_path, event_logger):
    call = {"id": "call_test", "type": "function", "function": function}
    with pytest.raises(ValueError):
        execute_tool_call(call, registry_path=registry_path, logger=event_logger)
    events = rows(event_logger)
    assert events[-1]["event_type"] == "tool_execution_failed"
    assert not any(event["event_type"] == "resource_read_attempted" for event in events)
