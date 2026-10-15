"""Conversation evidence, isolation and controlled household resource regressions.

Offline model outputs are scripted: semantic accuracy is separately checked live.
"""

import json
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from common.config.settings import ROOT, repository_path
from common.logging.run_logger import RunLogger, AgentLog
from common.security.permissions import RuntimeIdentity
from experiments.experiment_002_stateful_multi_agent import shopping_resources
from experiments.experiment_002_stateful_multi_agent.conversation_recall import retrieve_candidates
from experiments.experiment_002_stateful_multi_agent.routing import RoutingDecision, routing_response_schema, ShoppingTask
from experiments.experiment_002_stateful_multi_agent.session_context import ExperimentSession
from experiments.experiment_002_stateful_multi_agent.grounding import committed_shopping_response
from tools.stateful_tools import AgentTools
from test_experiment_002 import ReplayClient, replay, run_events

PIZZA = "I had pizza with Adam today."
SARAH = "I also met Sarah after lunch."
MEETING = "I just had a meeting with the board members of ALPHA-42."
QUERIES = {
    "What did I tell you I ate with Adam?": ("food ate Adam", "relevant", PIZZA, "Adam"),
    "Who did I say I met after lunch?": ("met after lunch", "relevant", SARAH, "Sarah"),
    "What did I say my favorite movie was?": ("favorite movie", "relevant", None, None),
    "What did I tell you my favorite movie was?": ("favorite movie", "relevant", None, None),
    "What did I say my favorite color was?": ("favorite color", "relevant", None, None),
    "What did I just tell you?": ("user message", "latest", MEETING, "ALPHA-42"),
    "What did I say my job was?": ("job occupation profession", "relevant", "I'm the IT guy.", None),
    "What did I say my dog's name was?": ("dog name", "relevant", "My dog's name is Max.", "Max"),
    "What did I say I needed first?": ("needed", "first", "I need milk.", "milk"),
    "What did I just mark as bought?": ("mark bought", "latest", "Mark milk as bought.", "milk"),
    "What did I say I ate with Adam?": ("food ate Adam", "relevant", PIZZA, "Adam"),
}


class ConversationClient(ReplayClient):
    """Scripted intent/evidence outputs; actual graph, tool and archive code run."""
    corrupt_evidence = False

    def _request(self, method, route, **kwargs):
        request = kwargs["json"]
        messages = request["messages"]
        if "Determine only conversational purpose" in messages[0]["content"]:
            return super()._request(method, route, **kwargs)
        def result(content):
            self.requests.append(request)
            return {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(content)}}]}
        if "Classify the current user request" in messages[0]["content"]:
            p = messages[-1]["content"]
            decision = {"intent": "direct_response", "operation": "respond", "project_id": None,
                        "requires_email": False, "requires_file": False, "response": "Thanks for telling me.",
                        "conversation_mode": "question" if p.endswith("?") else "statement"}
            if p in QUERIES:
                query, scope, _, _ = QUERIES[p]
                decision.update(intent="conversation_recall", operation="recall_conversation", response=None,
                                conversation_mode="recall", recall_query=query, recall_scope=scope)
            else:
                tasks = {
                    "What's on my shopping list?": ("shopping_list_read", "read_shopping_list", {}),
                    "Add coffee to my shopping list.": ("shopping_item_add", "add_shopping_item", {"name": "coffee"}),
                    "Do I still need milk?": ("shopping_list_read", "read_shopping_list", {"name": "milk"}),
                    "Mark milk as bought.": ("shopping_item_update", "update_shopping_item", {"name": "milk", "updates": {"status": "bought"}}),
                    "Mark it as bought.": ("shopping_item_update", "update_shopping_item", {"name": "milk", "updates": {"status": "bought"}}),
                    "What is still left to buy?": ("shopping_list_read", "read_shopping_list", {"needed_only": True}),
                    "Add that to the shopping list.": ("shopping_item_add", "add_shopping_item", {"name": "milk"}),
                }
                if p in tasks:
                    intent, operation, task = tasks[p]
                    decision.update(intent=intent, operation=operation, requires_file=True, response=None,
                                    conversation_mode="tool-operation", shopping=task)
                if p in {"I need milk.", "I also need bread."}:
                    decision["focus"] = {"topic": "shopping list", "entity": "milk" if "milk" in p else "bread", "kind": "shopping_item"}
                if p == MEETING:
                    decision["focus"] = {"topic": "board meeting", "entity": "ALPHA-42", "kind": "project"}
            return result(decision)
        if "reference" in request.get("response_format", {}).get("schema", {}).get("properties", {}):
            data = json.loads(messages[1]["content"])
            _, _, expected, entity = QUERIES[data["question"]]
            match = next((c for c in data["candidates"] if c["content"] == expected), None)
            return result({"reference": match["reference"] if match else None,
                           "quote": "I had burgers." if self.corrupt_evidence else match["content"] if match else None,
                           "focus_entity": entity if match else None})
        if request.get("tools") and request["tools"][0]["function"]["name"] in {
                "read_shopping_list", "add_shopping_item", "update_shopping_item"}:
            name = request["tools"][0]["function"]["name"]
            args = {} if name == "read_shopping_list" else json.loads(messages[-1]["content"].split("task: ", 1)[1])
            self.requests.append(request)
            return {"choices": [{"finish_reason": "tool_calls", "message": {"role": "assistant", "content": "", "tool_calls": [{
                "id": str(uuid4()), "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}}]}
        return super()._request(method, route, **kwargs)


def run(tmp_path, session, prompt, **kwargs):
    result = replay(tmp_path, session, prompt=prompt, client_factory=ConversationClient, **kwargs)
    assert result["status"] == "success", result
    return result


def archive(session, text, answer="Okay.", status="success"):
    run_id = str(uuid4())
    session.begin_submission(text, str(uuid4()), run_id)
    session.complete_turn(text, {"run_id": run_id, "status": status, "final_response": answer})


@pytest.mark.parametrize("text", ["I'm the IT guy.", PIZZA, SARAH, MEETING, "Do you like pizza?", "Adam told me something interesting."])
def test_statement_question_can_route_without_recall(tmp_path, text):
    s = ExperimentSession()
    result = run(tmp_path, s, text)
    assert result["routing_decision"]["intent"] == "direct_response"
    assert not any(e["event_type"] == "tool_call" for e in run_events(result))
    assert [m["role"] for m in s.read_history()] == ["user", "assistant"]
    alternatives = routing_response_schema({"ALPHA-42"} if text == MEETING else set())["oneOf"]
    assert any(a["properties"]["intent"]["const"] == "direct_response" for a in alternatives)


def test_purpose_schema_excludes_resource_writes_for_new_information():
    for mode in ("statement", "question", "recall"):
        alternatives = routing_response_schema({"ALPHA-42", "BETA-99"}, conversation_mode=mode)["oneOf"]
        assert len(alternatives) == 1
        assert alternatives[0]["properties"]["intent"]["const"] == ("conversation_recall" if mode == "recall" else "direct_response")


def test_old_v2_context_resumes_without_rewriting_archive(tmp_path):
    s = ExperimentSession()
    for n in range(6):
        run(tmp_path, s, f"I had coffee {n}.")
    old = s.document()
    old.pop("conversation_focus")
    old.pop("shopping_state")
    old["conversation_summary"] = old["conversation_summary"].replace("User said/Asked: ", "Asked: ")
    s.context_path.write_text(json.dumps(old), encoding="utf-8")
    archive_before = s.history_path.read_bytes()
    resumed = ExperimentSession.resume(s.storage_root, s.session_id, s.evidence_root)
    assert resumed.history_path.read_bytes() == archive_before
    assert resumed.document()["conversation_focus"] is None


def test_exact_simple_conversation_relevant_older_and_missing(tmp_path):
    s = ExperimentSession()
    for text in ("I'm the IT guy.", PIZZA, SARAH):
        run(tmp_path, s, text)
    pizza = run(tmp_path, s, "What did I tell you I ate with Adam?")
    assert PIZZA in pizza["final_response"] and "IT guy" not in pizza["final_response"]
    assert SARAH in run(tmp_path, s, "Who did I say I met after lunch?")["final_response"]
    assert "don't see" in run(tmp_path, s, "What did I tell you my favorite movie was?")["final_response"]
    assert len(s.read_history()) == 12


def test_original_bug_and_selective_recall_afterward(tmp_path):
    s = ExperimentSession()
    for text in ("What are your built in tools?", "I'm the IT guy.", MEETING):
        result = run(tmp_path, s, text)
    assert result["routing_decision"]["intent"] == "direct_response"
    assert MEETING in run(tmp_path, s, "What did I just tell you?")["final_response"]
    assert "IT guy" in run(tmp_path, s, "What did I say my job was?")["final_response"]
    assert s.active_project_id is None and s.document()["conversation_focus"]["entity"] == "ALPHA-42"


def test_recall_older_than_working_window_and_summary(tmp_path):
    s = ExperimentSession()
    s.bind_storage(tmp_path / "conversations", tmp_path / "runs")
    archive(s, "My dog's name is Max.")
    for n in range(30):
        archive(s, f"I had coffee number {n} this morning.")
    assert "Max" not in json.dumps(s.context())
    result = run(tmp_path, s, "What did I say my dog's name was?")
    assert "Max" in result["final_response"]
    assert result["recall_diagnostics"]["number_of_candidates"] == 1
    assert "don't see" in run(tmp_path, s, "What did I say my favorite color was?")["final_response"]


def test_recall_excludes_current_and_failed_assistant_and_uses_exact_evidence(tmp_path):
    s = ExperimentSession()
    s.bind_storage(tmp_path / "conversations", tmp_path / "runs")
    archive(s, PIZZA, answer="Your favorite movie is Invented Movie.", status="failed")
    result = run(tmp_path, s, "What did I say my favorite movie was?")
    assert "don't see" in result["final_response"] and "Invented" not in result["final_response"]
    refs = result["recall_diagnostics"]["candidate_references"]
    assert result["run_id"] + ":user" not in refs


def test_hallucinated_quote_rejected_and_retried(tmp_path, monkeypatch):
    s = ExperimentSession()
    run(tmp_path, s, PIZZA)
    monkeypatch.setattr(ConversationClient, "corrupt_evidence", True)
    result = run(tmp_path, s, "What did I tell you I ate with Adam?")
    assert "burgers" not in result["final_response"]
    assert "pizza" in result["final_response"] and result["recall_diagnostics"]["deterministic_fallback"]
    assert len([e for e in run_events(result) if e["operation"] == "validate_recall" and e["status"] == "failed"]) == 2


def test_conversation_focus_does_not_write_or_create_authority(tmp_path, isolated_experiment_002_settings):
    s = ExperimentSession()
    path = repository_path(isolated_experiment_002_settings.shopping_resource_path)
    before = path.read_bytes(), path.stat().st_mtime_ns
    run(tmp_path, s, "I need milk.")
    assert s.document()["conversation_focus"]["entity"] == "milk"
    assert s.document()["shopping_state"] is None and s.active_project_id is None
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


def test_shopping_live_demo_dispatch_persistence_and_grounded_results(tmp_path, isolated_experiment_002_settings):
    path = repository_path(isolated_experiment_002_settings.shopping_resource_path)
    path.write_text(json.dumps({"items": [shopping_resources.ShoppingItem(name=n).model_dump() for n in ("milk", "bread")]}), encoding="utf-8")
    s = ExperimentSession()
    prompts = ["What's on my shopping list?", "Add coffee to my shopping list.", "Do I still need milk?",
               "Mark milk as bought.", "What did I just mark as bought?", "What is still left to buy?"]
    results = [run(tmp_path, s, p) for p in prompts]
    assert "milk" in results[0]["final_response"] and "bread" in results[0]["final_response"]
    assert "coffee" in results[1]["final_response"] and "needed" in results[2]["final_response"]
    assert "milk" in results[4]["final_response"] and results[4]["routing_decision"]["intent"] == "conversation_recall"
    assert "milk" not in results[5]["final_response"] and "bread" in results[5]["final_response"]
    record = shopping_resources.read_shopping(isolated_experiment_002_settings)
    assert {i["name"]: i["status"] for i in record["items"]} == {"milk": "bought", "bread": "needed", "coffee": "needed"}
    assert s.active_project_id is None and s.document()["shopping_state"]["bought_count"] == 1
    assert (tmp_path / "memory.db").exists()
    for result in (results[1], results[3]):
        receipt = result["committed_resource_write"]
        assert receipt["committed"] and any(e["event_id"] == receipt["event_id"] for e in run_events(result))
    assert "bought" in run(tmp_path, s, "Do I still need milk?")["final_response"]
    assert s.document()["conversation_focus"]["entity"] == "milk"


def test_first_recall_changes_focus_before_referenced_write(tmp_path):
    s = ExperimentSession()
    for p in ("I need milk.", "I also need bread.", "What did I say I needed first?", "Add that to the shopping list.", "Mark it as bought."):
        result = run(tmp_path, s, p)
    assert result["routing_decision"]["shopping"]["name"] == "milk"
    assert s.document()["conversation_focus"]["entity"] == "milk"


def test_recall_resume_separate_process_reset_and_submission_once(tmp_path):
    s = ExperimentSession()
    submission = str(uuid4())
    first = run(tmp_path, s, PIZZA, submission_id=submission)
    assert run(tmp_path, s, PIZZA, submission_id=submission)["run_id"] == first["run_id"]
    assert len(s.read_history()) == 2
    resumed = ExperimentSession.resume(s.storage_root, s.session_id, s.evidence_root)
    assert PIZZA in run(tmp_path, resumed, "What did I tell you I ate with Adam?")["final_response"]
    code = ("from experiments.experiment_002_stateful_multi_agent.session_context import ExperimentSession;"
            "from experiments.experiment_002_stateful_multi_agent.conversation_recall import retrieve_candidates;"
            "from pathlib import Path;import sys;"
            "s=ExperimentSession.resume(Path(sys.argv[1]),sys.argv[2],Path(sys.argv[3]));"
            "excluded={k for k,v in s.ledger.get('conversation_modes',{}).items() if v=='recall'};"
            "assert 'pizza' in retrieve_candidates(s.read_history(),'food Adam',excluded_runs=excluded)[0]['content']")
    subprocess.run([sys.executable, "-B", "-c", code, str(s.storage_root), s.session_id, str(s.evidence_root)], cwd=ROOT, check=True)
    fresh = ExperimentSession()
    assert "don't see" in run(tmp_path, fresh, "What did I say I ate with Adam?")["final_response"]
    assert len(fresh.read_history()) == 2 and len(resumed.read_history()) == 4


@pytest.mark.parametrize("actor", ["coordinator", "email_agent"])
def test_shopping_permissions_cannot_be_bypassed(tmp_path, isolated_experiment_002_settings, actor):
    log = RunLogger(tmp_path / "logs", str(uuid4()), str(uuid4()))
    identity = RuntimeIdentity(actor)
    tools = AgentTools(identity, AgentLog(log, identity), isolated_experiment_002_settings, None,
                       run_id=log.writer.run_id, session_id=log.writer.session_id)
    with pytest.raises(PermissionError):
        tools.read_shopping_list()
    with pytest.raises(PermissionError):
        tools.add_shopping_item("coffee")


def test_failed_write_rolls_back_and_preserves_trusted_state(tmp_path, monkeypatch, isolated_experiment_002_settings):
    s = ExperimentSession()
    run(tmp_path, s, "What's on my shopping list?")
    path = repository_path(isolated_experiment_002_settings.shopping_resource_path)
    before = path.read_bytes(), path.stat().st_mtime_ns
    trusted = s.document()["shopping_state"]
    def fail(*args, **kwargs):
        raise OSError("Controlled readback failure")
    original = shopping_resources.read_shopping
    calls = 0
    def failing_read(settings):
        nonlocal calls
        calls += 1
        if calls == 2:
            return fail()
        return original(settings)
    monkeypatch.setattr(shopping_resources, "read_shopping", failing_read)
    result = replay(tmp_path, s, prompt="Mark milk as bought.", client_factory=ConversationClient)
    assert result["status"] == "failed" and result["final_response"] is None
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert s.document()["shopping_state"] == trusted
    assert not any(e["event_type"] == "resource_write" and e["status"] == "success" for e in run_events(result))


def test_write_requires_matching_task_and_strict_patch(tmp_path, isolated_experiment_002_settings):
    log = RunLogger(tmp_path / "logs", str(uuid4()), str(uuid4()))
    identity = RuntimeIdentity("file_agent")
    tools = AgentTools(identity, AgentLog(log, identity), isolated_experiment_002_settings, None,
        run_id=log.writer.run_id, session_id=log.writer.session_id,
        expected_shopping=ShoppingTask(name="milk", updates={"status": "bought"}),
        expected_shopping_operation="update_shopping_item")
    with pytest.raises(ValueError, match="differ"):
        tools.update_shopping_item("bread", {"status": "bought"})
    for patch in ({"status": "deleted"}, {"quantity": 0}, {"path": "elsewhere"}):
        with pytest.raises(ValueError):
            shopping_resources.ShoppingPatch.model_validate(patch)
    with pytest.raises(ValueError):
        shopping_resources.write_shopping(isolated_experiment_002_settings, "milk", quantity=0,
                                           commit_event=lambda receipt: {"event_id": str(uuid4())})


@pytest.mark.parametrize("purpose_mode", ["statement", "question", "recall", "clarification"])
def test_contradictory_route_cannot_override_statement_purpose(tmp_path, isolated_experiment_002_settings, purpose_mode):
    class ContradictoryClient(ConversationClient):
        def _request(self, method, route, **kwargs):
            request = kwargs["json"]
            if "Determine only conversational purpose" in request["messages"][0]["content"]:
                content = {"mode": purpose_mode}
            elif "Classify the current user request" in request["messages"][0]["content"]:
                content = {"intent": "shopping_item_add", "operation": "add_shopping_item", "project_id": None,
                           "response": None, "requires_file": True, "requires_email": False,
                           "conversation_mode": "tool-operation", "shopping": {"name": "bread"}}
            else:
                return super()._request(method, route, **kwargs)
            return {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(content)}}]}
    path = repository_path(isolated_experiment_002_settings.shopping_resource_path)
    before = path.read_bytes(), path.stat().st_mtime_ns
    result = replay(tmp_path, prompt="I also need bread.", client_factory=ContradictoryClient)
    assert result["status"] == "failed" and "purpose" in result["error"]
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert not any(e["event_type"] == "tool_call" for e in run_events(result))


def test_fabricated_shopping_receipt_cannot_claim_success(tmp_path, isolated_experiment_002_settings):
    log = RunLogger(tmp_path / "logs", str(uuid4()), str(uuid4()))
    decision = RoutingDecision(intent="shopping_item_add", project_id=None, operation="add_shopping_item",
        requires_email=False, requires_file=True, response=None, shopping={"name": "coffee"})
    with pytest.raises(ValueError, match="committed write event"):
        committed_shopping_response({"committed": True, "event_id": str(uuid4()), "name": "coffee"},
                                    decision, log, isolated_experiment_002_settings)


def test_partial_commit_logging_failure_retains_rollback_evidence(tmp_path, isolated_experiment_002_settings):
    def callback(event):
        if event["event_type"] == "resource_write" and event["status"] == "success":
            raise OSError("Controlled derived-view failure after canonical append")
    log = RunLogger(tmp_path / "logs", str(uuid4()), str(uuid4()), on_event=callback)
    identity = RuntimeIdentity("file_agent")
    tools = AgentTools(identity, AgentLog(log, identity), isolated_experiment_002_settings, None,
        run_id=log.writer.run_id, session_id=log.writer.session_id,
        expected_shopping=ShoppingTask(name="coffee"), expected_shopping_operation="add_shopping_item")
    from common.memory.shared_memory import SharedMemory
    memory = SharedMemory(tmp_path / "handoff.db")
    intake = RuntimeIdentity("shopping_intake_agent")
    memory_id = f"shopping_task/{log.writer.run_id}"
    memory.write_shopping_task(intake, memory_id, {"operation": "add_item", "item": "coffee", "quantity": 1},
        logger=AgentLog(log, intake), run_id=log.writer.run_id, session_id=log.writer.session_id)
    tools.memory = memory
    tools.read_shopping_task(memory_id)
    path = repository_path(isolated_experiment_002_settings.shopping_resource_path)
    before = path.read_bytes(), path.stat().st_mtime_ns
    with pytest.raises(OSError, match="derived-view"):
        tools.add_shopping_item("coffee")
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    events = [json.loads(line) for line in (tmp_path / "logs/events.jsonl").read_text().splitlines()]
    assert [e["status"] for e in events if e["event_type"] == "resource_write"] == ["started", "success", "failed"]


def test_semantic_continuation_preserves_named_subject_without_resource_authority(tmp_path):
    class ContinuationClient(ConversationClient):
        def _request(self, method, route, **kwargs):
            request = kwargs["json"]
            p = request["messages"][-1]["content"]
            if "Determine only conversational purpose" in request["messages"][0]["content"]:
                content = {"mode": "statement", "uses_previous_subject": p == "He offered me a job.",
                           "subject": "Adam" if p == "I met Adam today." else None, "subject_kind": "subject"}
            elif "Classify the current user request" in request["messages"][0]["content"]:
                focus = ({"topic": "meeting", "entity": None, "kind": "topic"} if p == "I met Adam today." else
                         {"topic": "job offer", "entity": None, "kind": "topic"})
                content = {"intent": "direct_response", "operation": "respond", "project_id": None,
                           "response": "How did that go?", "requires_file": False, "requires_email": False,
                           "conversation_mode": "statement", "focus": focus}
            else:
                return super()._request(method, route, **kwargs)
            return {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(content)}}]}
    s = ExperimentSession()
    for p in ("I met Adam today.", "He offered me a job."):
        result = replay(tmp_path, s, prompt=p, client_factory=ContinuationClient)
        assert result["status"] == "success", result
    assert s.document()["conversation_focus"]["entity"] == "Adam"
    assert s.active_project_id is None and s.document()["shopping_state"] is None
