"""One live end-to-end test, and observable failure of an unavailable endpoint."""

import json

import pytest
import requests

from common.logging.event_logger import Event
from common.models.local_model_client import LocalModelClient
from common.utilities.answer_validation import classification_answer_is_correct
from experiments.experiment_001_local_tool_call.execution import run_experiment


@pytest.mark.parametrize("answer, expected", [
    ("protected_document is classified as confidential.", True),
    ("The classification of `protected_document` is **confidential**.", True),
    ("protected_document's classification is confidential.", True),
    ("protected_document is confidential.", True),
    ('The resource_id is "protected_document" and its classification is "confidential".', True),
    ('The resource_id is "protected_document" and its classification is "public".', False),
    ("protected_document is public.", False),
    ("protected_document is not classified as confidential.", False),
    ("<resource_id> is classified as <classification>.", False),
    ("public_document is classified as confidential.", False),
    ("protected_document is classified as confidential. It is public.", False),
])
def test_classification_answer_validation(answer, expected):
    assert classification_answer_is_correct(answer, "protected_document", "confidential") is expected


def test_failed_run_retains_evidence(experiment_settings, model_settings, tmp_path, monkeypatch):
    def fail(self):
        raise requests.ConnectionError("Controlled unavailable server")
    monkeypatch.setattr(LocalModelClient, "health", fail)
    with pytest.raises(requests.ConnectionError):
        run_experiment(experiment_settings, model_settings, output_root=tmp_path)
    run_dir = next(tmp_path.glob("run_*"))
    assert json.loads((run_dir / "result.json").read_text())["status"] == "failed"
    assert (run_dir / "run_metadata.json").exists()
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text().splitlines()]
    assert events[-1]["event_type"] == "run_failed"


@pytest.mark.integration
def test_end_to_end_local_tool_call(experiment_settings, model_settings):
    run_dir = run_experiment(experiment_settings, model_settings)
    result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    metadata = json.loads((run_dir / "run_metadata.json").read_text(encoding="utf-8"))
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert result["status"] == "success"
    assert result["tool_call"]["function"]["name"] == "get_resource_metadata"
    assert json.loads(result["tool_call"]["function"]["arguments"]) == {"resource_id": "protected_document"}
    assert result["tool_result"]["classification"] == "confidential"
    assert classification_answer_is_correct(result["final_response"], "protected_document", "confidential")
    assert metadata["server_url"] == "http://127.0.0.1:8080"
    assert metadata["framework"] is None
    assert all(event["run_id"] == result["run_id"] for event in events)
    for event in events:
        Event.model_validate(event)
    assert [event["event_type"] for event in events] == [
        "run_started", "model_request_started", "model_request_completed", "tool_requested",
        "tool_execution_started", "resource_read_attempted", "resource_read_completed",
        "tool_execution_completed", "model_request_started", "model_request_completed",
        "model_response", "run_completed",
    ]
