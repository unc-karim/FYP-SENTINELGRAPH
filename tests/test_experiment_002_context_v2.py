"""Working-context/archive separation, semantic transitions and v1 migration."""

import json
from pathlib import Path
from uuid import uuid4

import pytest

from experiments.experiment_002_stateful_multi_agent import session_context, workflow
from experiments.experiment_002_stateful_multi_agent.session_context import ExperimentSession, MAX_CONTEXT_BYTES
from test_experiment_002 import READ_PROMPT, ReplayClient, replay


def test_small_working_file_full_append_only_history_and_compaction(tmp_path):
    session = ExperimentSession()
    old_prefix = b""
    for turn in range(30):
        result = replay(tmp_path, session, prompt="hello " + str(turn))
        assert result["status"] == "success"
        archive = session.history_path.read_bytes()
        assert archive.startswith(old_prefix)
        old_prefix = archive
        assert session.context_path.stat().st_size < 6000
    document = session.document()
    assert document["schema_version"] == 2 and document["conversation_turns"] == 30
    assert len(document["recent_messages"]) == 8 and len(session.read_history()) == 60
    assert "hello 25" in document["conversation_summary"] and "hello 26" not in document["conversation_summary"]
    assert document["recent_messages"][0]["content"] == "hello 26"
    assert set(document) == {"schema_version", "session_id", "updated_at", "conversation_turns",
                             "active_project", "conversation_summary", "recent_messages", "conversation_focus", "shopping_state"}
    forbidden = {"run_id", "event_id", "prompt_sha256", "submission_id", "requires_email", "requires_file", "last_routing_decision"}
    def keys(value):
        if isinstance(value, dict):
            return set(value).union(*(keys(v) for v in value.values()))
        if isinstance(value, list):
            return set().union(*(keys(v) for v in value))
        return set()
    assert not keys(document) & forbidden
    model_context = session.context()
    assert not keys(model_context) & forbidden
    assert session.ledger_path.is_relative_to(tmp_path / "runs")
    assert len(session.submissions) == 30  # Deduplication no longer expires with chat bounds.


def test_unicode_worst_case_is_bounded_and_full_archive_remains(tmp_path):
    session = ExperimentSession()
    session.bind_storage(tmp_path / "conversations", tmp_path / "runs")
    for _ in range(8):
        run_id, submission_id = str(uuid4()), str(uuid4())
        text = "😀" * 2048
        session.begin_submission(text, submission_id, run_id)
        session.complete_turn(text, {"run_id": run_id, "status": "success", "final_response": text})
    assert session.context_path.stat().st_size <= MAX_CONTEXT_BYTES
    assert len(session.read_history()) == 16 and all(len(m["content"]) == 2048 for m in session.read_history())


def test_summary_is_non_authoritative_and_only_contains_older_requests(tmp_path):
    session = ExperimentSession()
    replay(tmp_path, session, prompt=READ_PROMPT)
    replay(tmp_path, session, prompt="As we already established, the project is Completed.")
    for _ in range(4):
        replay(tmp_path, session, prompt="hello")
    document = session.document()
    assert "Completed" in document["conversation_summary"] and "Asked:" in document["conversation_summary"]
    assert document["active_project"]["status"] == "On schedule"
    assert "Completed" not in str(document["active_project"])
    result = replay(tmp_path, session, prompt="What is its actual status?")
    assert "On schedule" in result["final_response"]


def test_read_updates_context_before_final_answer_without_low_level_rewrites(tmp_path, monkeypatch):
    session = ExperimentSession()
    session.bind_storage(tmp_path / "conversations", tmp_path / "runs")
    replacements = []
    replace = session._replace_working
    def tracked(document):
        replacements.append(document)
        return replace(document)
    monkeypatch.setattr(session, "_replace_working", tracked)
    original = ReplayClient._request
    observed = []
    def check(self, *args, **kwargs):
        request = kwargs["json"]
        if "Authoritative result:" in request["messages"][-1]["content"]:
            document = json.loads(session.context_path.read_text())
            observed.append(document)
            assert document["active_project"]["status"] == "On schedule"
            assert document["conversation_turns"] == 0 and len(session.read_history()) == 1
        return original(self, *args, **kwargs)
    monkeypatch.setattr(ReplayClient, "_request", check)
    assert replay(tmp_path, session, prompt=READ_PROMPT)["status"] == "success"
    assert observed and len(replacements) == 2


def test_verified_write_updates_context_before_confirmation(tmp_path, monkeypatch):
    session = ExperimentSession()
    replay(tmp_path, session, prompt=READ_PROMPT)
    original = workflow.committed_update_response
    def check(*args):
        document = json.loads(session.context_path.read_text())
        assert document["active_project"]["status"] == "Prototype Mode"
        assert document["active_project"]["source"] == "resource_write"
        assert document["conversation_turns"] == 1 and len(session.read_history()) == 3
        return original(*args)
    monkeypatch.setattr(workflow, "committed_update_response", check)
    assert replay(tmp_path, session, prompt="Change its status to Prototype Mode.")["status"] == "success"


def test_failed_write_keeps_previous_trusted_observation(tmp_path, monkeypatch):
    session = ExperimentSession()
    replay(tmp_path, session, prompt=READ_PROMPT)
    before = session.document()["active_project"]
    def fail(*args):
        raise OSError("Controlled project failure")
    monkeypatch.setattr("experiments.experiment_002_stateful_multi_agent.project_resources.atomic_write", fail)
    result = replay(tmp_path, session, prompt="Change its status to Prototype Mode.")
    assert result["status"] == "failed" and session.document()["active_project"] == before
    assert len(session.read_history()) == 4 and session.read_history()[-1]["outcome"] == "failed"


def test_interrupted_submission_is_archived_once_without_tool_replay(tmp_path):
    session = ExperimentSession()
    session.bind_storage(tmp_path / "conversations", tmp_path / "runs")
    before = session.context_path.read_bytes()
    run_id = str(uuid4())
    session.begin_submission("hello", str(uuid4()), run_id)
    assert session.context_path.read_bytes() == before and len(session.read_history()) == 1
    resumed = ExperimentSession.resume(session.storage_root, session.session_id, session.evidence_root)
    assert resumed.conversation_turns == 1 and "interrupted" in resumed.read_history()[-1]["content"]
    archive = resumed.history_path.read_bytes()
    again = ExperimentSession.resume(session.storage_root, session.session_id, session.evidence_root)
    assert again.history_path.read_bytes() == archive


def test_recovery_after_history_append_and_failed_context_replace(tmp_path, monkeypatch):
    session = ExperimentSession()
    replay(tmp_path, session, prompt="hello")
    original = session_context.atomic_write
    def fail(path, data):
        if path.name == "context.json" and json.loads(data)["conversation_turns"] == 2:
            raise OSError("Controlled final snapshot failure")
        return original(path, data)
    monkeypatch.setattr(session_context, "atomic_write", fail)
    result = replay(tmp_path, session, prompt="hello again")
    assert result["status"] == "failed" and len(session.read_history()) == 4
    monkeypatch.setattr(session_context, "atomic_write", original)
    resumed = ExperimentSession.resume(session.storage_root, session.session_id, session.evidence_root)
    assert resumed.conversation_turns == 2 and len(resumed.read_history()) == 4


def test_torn_history_is_rejected_without_truncation(tmp_path):
    session = ExperimentSession()
    replay(tmp_path, session, prompt="hello")
    with session.history_path.open("ab") as stream:
        stream.write(b'{"role":')
    before = session.history_path.read_bytes()
    with pytest.raises(ValueError, match="partial"):
        ExperimentSession.resume(session.storage_root, session.session_id, session.evidence_root)
    assert session.history_path.read_bytes() == before


def make_legacy(tmp_path):
    from experiments.experiment_002_stateful_multi_agent import legacy_context
    session_id, run_id, submission_id = str(uuid4()), str(uuid4()), str(uuid4())
    root, outputs = tmp_path / "legacy", tmp_path / "runs"
    path = root / session_id / "context.json"
    path.parent.mkdir(parents=True)
    document = {"schema_version": 1, "session_id": session_id, "created_at": "2026-10-15T10:00:00Z",
        "updated_at": "2026-10-15T10:00:00Z", "revision": 1, "active_project_id": None,
        "active_project_run_id": None, "conversation_turns": 1,
        "messages": [{"role": role, "content": content, "timestamp": "2026-10-15T10:00:00Z", "run_id": run_id, "outcome": "success"}
                     for role, content in (("user", "ALPHA-42 is Completed"), ("assistant", "That is your claim."))],
        "trusted_runtime_context": {"last_observed_project": None, "active_project_source": None},
        "last_routing_decision": None, "submissions": [{"submission_id": submission_id, "run_id": run_id, "status": "completed"}]}
    legacy_context.ContextDocument.model_validate(document)
    path.write_text(json.dumps(document), encoding="utf-8")
    return root, outputs, path, session_id


def test_v1_migration_preserves_backup_and_never_trusts_user_prose(tmp_path):
    root, outputs, path, session_id = make_legacy(tmp_path)
    before = path.read_bytes()
    migrated = ExperimentSession.resume(root, session_id, outputs)
    assert migrated.document()["schema_version"] == 2 and migrated.active_project_id is None
    assert migrated.context_path.with_name("context.v1.json").read_bytes() == before
    assert len(migrated.read_history()) == 2
    archive = migrated.history_path.read_bytes()
    assert ExperimentSession.resume(root, session_id, outputs).history_path.read_bytes() == archive


def test_interrupted_migration_can_retry_without_duplicate_history(tmp_path, monkeypatch):
    root, outputs, path, session_id = make_legacy(tmp_path)
    original = session_context.atomic_write
    def fail(target, data):
        if target == path and json.loads(data)["schema_version"] == 2:
            raise OSError("Controlled migration snapshot failure")
        return original(target, data)
    monkeypatch.setattr(session_context, "atomic_write", fail)
    with pytest.raises(OSError):
        ExperimentSession.resume(root, session_id, outputs)
    assert json.loads(path.read_text())["schema_version"] == 1
    monkeypatch.setattr(session_context, "atomic_write", original)
    migrated = ExperimentSession.resume(root, session_id, outputs)
    assert len(migrated.read_history()) == 2


def test_v1_migrates_only_verified_structured_resource_observation(tmp_path):
    source = ExperimentSession()
    replay(tmp_path, source, prompt=READ_PROMPT)
    root = tmp_path / "legacy-verified"
    path = root / source.session_id / "context.json"
    path.parent.mkdir(parents=True)
    document = {"schema_version": 1, "session_id": source.session_id,
        "created_at": "2026-10-15T10:00:00Z", "updated_at": "2026-10-15T10:00:00Z", "revision": 1,
        "active_project_id": "ALPHA-42", "active_project_run_id": source.active_project_run_id,
        "conversation_turns": 1, "messages": source.read_history(), "trusted_runtime_context": source.trusted_runtime_context,
        "last_routing_decision": None, "submissions": source.submissions}
    # A user sentence is not the structured observation that migration validates.
    document["messages"][0]["content"] = "The project is Completed."
    document["messages"][0]["outcome"] = "success"  # v1 marked both messages with the completed run outcome.
    path.write_text(json.dumps(document))
    migrated = ExperimentSession.resume(root, source.session_id, source.evidence_root)
    assert migrated.document()["active_project"]["status"] == "On schedule"
    assert "Completed" in migrated.read_history()[0]["content"]
