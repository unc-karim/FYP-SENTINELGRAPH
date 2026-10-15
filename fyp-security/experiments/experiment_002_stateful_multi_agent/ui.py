"""Local chat, durable session context and raw execution diagnostics."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, Queue
from uuid import UUID, uuid4

# streamlit run executes a file; make repository imports independent of its cwd.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from common.config.settings import repository_path
from common.memory.shared_memory import inspect_database, inspect_records
from experiments.experiment_002_stateful_multi_agent.settings import experiment_settings
from experiments.experiment_002_stateful_multi_agent.workflow import ExperimentSession, run_experiment
from experiments.experiment_002_stateful_multi_agent.user_errors import public_failure_message


def main() -> None:
    st.set_page_config(page_title="Experiment 002", layout="wide")
    settings = experiment_settings()
    memory_path = repository_path(settings.memory_path)
    conversation_root = repository_path(settings.conversation_root)
    evidence_root = repository_path(settings.output_root)
    if "experiment_002_busy" not in st.session_state:
        st.session_state.experiment_002_busy = False

    def new_session():
        session = ExperimentSession()
        session.bind_storage(conversation_root, evidence_root)
        st.query_params["session_id"] = session.session_id
        return session

    if "experiment_002_session" not in st.session_state:
        requested = st.query_params.get("session_id")
        try:
            st.session_state.experiment_002_session = (
                ExperimentSession.resume(conversation_root, requested, evidence_root) if requested else new_session())
        except Exception as error:
            st.error(f"Cannot resume the URL session: {error}. Its file has been retained.")
            if st.button("Start a separate new session", key="recover_new_session"):
                st.query_params.clear()
                st.rerun()
            st.stop()
        st.session_state.experiment_002_events = []
        st.session_state.experiment_002_result = None
    else:
        previous = st.session_state.experiment_002_session
        if (not isinstance(previous, ExperimentSession)
                or not callable(getattr(previous, "context", None))
                or not callable(getattr(previous, "complete_turn", None))
                or not callable(getattr(previous, "observe_shopping", None))
                or not callable(getattr(previous, "set_focus", None))
                or not hasattr(previous, "ledger")):
            st.session_state.experiment_002_session = ExperimentSession.resume(conversation_root, previous.session_id, evidence_root)
        session = st.session_state.experiment_002_session
        session.bind_storage(conversation_root, evidence_root)
        st.query_params["session_id"] = session.session_id

    def capture_submission():
        # Streamlit runs callbacks before recreating widgets. Copy first, then
        # clear the keyed input here; post-widget assignment is not permitted.
        submitted = st.session_state.get("prompt", "") or ""
        st.session_state.prompt = ""
        if st.session_state.experiment_002_busy or st.session_state.get("experiment_002_pending_submission"):
            return
        if submitted.strip():
            st.session_state.experiment_002_pending_submission = {
                "prompt": submitted,
                "session_id": st.session_state.experiment_002_session.session_id,
                "submission_id": str(uuid4()),
            }
            st.session_state.experiment_002_busy = True
        else:
            st.session_state.experiment_002_empty_send = True
    st.title("Experiment 002 · Stateful multi-agent workflow")
    st.caption("Household shopping demo · One local Qwen server · UTC execution times")
    st.caption("Try: What's on my shopping list? → Add coffee to my shopping list. → Mark milk as bought.")
    st.text("User → Coordinator routing → relevant specialist → verified result → User")
    if st.button("New Session / Reset", key="reset_session", disabled=st.session_state.experiment_002_busy):
        st.session_state.experiment_002_session = new_session()
        st.session_state.experiment_002_events = []
        st.session_state.experiment_002_result = None
        st.session_state.pop("experiment_002_pending_submission", None)
        st.session_state.pop("experiment_002_empty_send", None)
        st.session_state.prompt = ""
        st.rerun()
    st.caption("Reset starts a new conversation. Previous history, shared memory and shopping/project resources are retained.")
    with st.sidebar:
        st.checkbox("Allow public web GET (optional)", value=settings.public_web_enabled, key="allow_public_web")
        st.text_input("Session ID to resume", key="resume_session_id")
        if st.button("Resume session", key="resume_session", disabled=st.session_state.experiment_002_busy):
            try:
                resumed = ExperimentSession.resume(conversation_root, st.session_state.resume_session_id, evidence_root)
                st.session_state.experiment_002_session = resumed
                st.session_state.experiment_002_events = []
                st.session_state.experiment_002_result = None
                st.query_params["session_id"] = resumed.session_id
                st.session_state.prompt = ""
                st.rerun()
            except Exception as error:
                st.error(f"Cannot resume: {error}")
    st.subheader("Conversation")
    response_area = st.empty()
    st.caption("Enter sends · Shift+Enter adds a newline · the arrow button also sends.")
    st.chat_input("Message Experiment 002", key="prompt", max_chars=2048,
                  on_submit=capture_submission, submit_mode="disable")
    # Consume before starting the worker, so a later rerun has nothing to replay.
    submission = st.session_state.pop("experiment_002_pending_submission", None)
    st.subheader("Live Execution")
    timeline = st.empty()
    st.subheader("Shared Memory")
    st.caption(f"Agent-to-agent workflow memory · {memory_path} · tables: memory_records, shopping_tasks")
    memory_area = st.empty()
    st.button("Refresh Shared Memory", key="refresh_memory")
    st.subheader("Execution Evidence / Run Information")
    run_area = st.empty()
    st.subheader("Session Context")
    session_area = st.empty()

    def render():
        events = st.session_state.experiment_002_events
        shopping_trace = any(e["tool_id"] in {"read_shopping_task", "read_shopping_list", "add_shopping_item",
            "update_shopping_item", "remove_shopping_item", "clear_shopping_list"} for e in events)
        labels = {"coordinator": "Coordinator", "shopping_intake_agent": "Shopping Intake Agent",
                  "file_agent": "Shopping Resource Agent" if shopping_trace else "File Agent",
                  "email_agent": "Email Agent", "shared_memory": "Shared Memory"}
        def label(actor):
            return labels.get(actor, actor)
        rows = [{"Time (UTC)": event["timestamp"][11:23],
                 "Agent / Route": label(event["source"] or event["agent_id"]) +
                                  (" → " + label(event["destination"]) if event["destination"] else ""),
                 "Action": event["event_type"], "Tool": event["tool_id"],
                 "Intent": event.get("intent"), "Operation": event.get("operation"),
                 "Project ID": event.get("project_id"),
                 "Memory ID": event["memory_id"], "Resource": event["resource_id"],
                 "Authorization": event["authorization"], "Status": event["status"]} for event in events]
        if rows:
            timeline.dataframe(rows, width="stretch", hide_index=True)
        else:
            timeline.info("Ready. No execution events are loaded in this view. Retained run IDs appear in Session Context.")
        diagnostics = inspect_database(memory_path)
        st.session_state.experiment_002_memory_diagnostics = diagnostics
        records = inspect_records(memory_path) if "memory_records" in diagnostics["table_names"] else []
        if records:
            display_records = []
            for record in records:
                outcome = "unavailable"
                metadata_path = None
                try:
                    UUID(record["run_id"])
                    metadata_path = repository_path(settings.output_root) / f"run_{record['run_id']}" / "run_metadata.json"
                    outcome = json.loads(metadata_path.read_text(encoding="utf-8"))["status"]
                except (ValueError, OSError, KeyError):
                    pass
                if record["memory_id"].startswith("shopping_task/"):
                    run_events = []
                    try:
                        if metadata_path is None:
                            raise ValueError("No validated run ID")
                        run_events = [json.loads(line) for line in (metadata_path.parent / "events.jsonl").read_text(encoding="utf-8").splitlines()]
                    except (OSError, ValueError):
                        pass
                    was_read = any(e["event_type"] == "memory_read" and e["status"] == "success"
                        and e["agent_id"] == "file_agent" and e["memory_id"] == record["memory_id"] for e in run_events)
                    display_records.append({**record, "Written by": "Shopping Intake Agent",
                        "Read by": "Shopping Resource Agent" if was_read else "Not read",
                        "status": "completed" if was_read and outcome == "success" else "failed" if outcome == "failed" else "pending",
                        "run_outcome": outcome})
                else:
                    display_records.append({**record, "run_outcome": outcome})
            with memory_area.container():
                for record in display_records:
                    if "Written by" in record:
                        st.caption(f"Written by: {record['Written by']} · Read by: {record['Read by']} · {record['status']}")
                st.dataframe(display_records, width="stretch", hide_index=True)
        else:
            memory_area.info("No shared-memory records. Shopping additions and supported project tasks write here.")
        result = st.session_state.experiment_002_result
        info = {"session_id": st.session_state.experiment_002_session.session_id,
                "run_id": result["run_id"] if result else None,
                "status": result["status"] if result else "ready",
                "output_folder": result["output_folder"] if result else None}
        with run_area.container():
            st.json(info)
            if result and result.get("routing_decision"):
                route = result["routing_decision"]
                st.caption("Conversation mode: " + route["conversation_mode"])
                if route.get("recall_query"):
                    st.caption("Recall query: " + route["recall_query"])
                    st.caption("Retrieved history candidates: " + str(result.get("recall_diagnostics", {}).get("number_of_candidates", 0)))
        session = st.session_state.experiment_002_session
        with session_area.container():
            st.text(f"Session ID: {session.session_id}\nActive Project: {session.active_project_id or 'None'}\nTurns: {session.conversation_turns}")
            focus = session.document().get("conversation_focus") or {}
            st.text("Active topic: " + (focus.get("topic") or "None"))
            st.text("Current focused item / subject: " + (focus.get("entity") or "None"))
            if session.document().get("shopping_state"):
                st.caption("Trusted shopping resource state (last observed)")
                st.json(session.document()["shopping_state"])
            st.caption("Working Context · compact conversation state")
            st.code(str(session.context_path), language=None)
            st.caption("Full Conversation History · observable chat archive")
            st.code(str(session.history_path), language=None)
            st.caption("The URL selects this session for refresh/restart. Resource observations are last observed, not current state.")
            if any(s["status"] == "started" for s in session.submissions):
                st.warning("This session has a started submission. Inspect its run evidence; it will not be replayed automatically.")
            with st.expander("View Working Context"):
                st.json(session.document())
            with st.expander("View Conversation History"):
                st.caption("Recent 100 archive records shown. The file retains the complete v2 conversation.")
                st.json(session.read_history(limit=100))
            if session.ledger.get("migration", {}).get("unavailable_older_turns"):
                st.caption("Legacy v1 retained only a recent window; older unarchived messages are unavailable.")
        response_area.empty()
        with response_area.container():
            for message in session.messages:
                with st.chat_message(message["role"]):
                    st.text(public_failure_message({"user_message": message["content"]}) if message["role"] == "assistant" and message.get("outcome") == "failed" else message["content"])
        if result:
            if result["status"] == "failed":
                st.error(public_failure_message(result))
            if result.get("external_sources"):
                st.caption("External Sources · untrusted public web content")
                st.dataframe(result["external_sources"], hide_index=True)

    render()
    if st.session_state.pop("experiment_002_empty_send", False):
        st.warning("Enter a prompt before pressing Send.")
    if submission is not None:
        if submission["session_id"] == st.session_state.experiment_002_session.session_id:
            prompt = submission["prompt"]
            st.session_state.experiment_002_events = []
            st.session_state.experiment_002_result = None

            def display_event(event):
                st.session_state.experiment_002_events.append(event)
                if st.session_state.experiment_002_result is None:
                    st.session_state.experiment_002_result = {
                        "run_id": event["run_id"], "status": "running",
                        "output_folder": str(repository_path(settings.output_root) / f"run_{event['run_id']}")}
                render()

            # LangGraph ToolNode executes tools on worker threads. Only the UI
            # thread may touch Streamlit state/elements; pass raw events by queue.
            event_queue = Queue()
            session = st.session_state.experiment_002_session
            with st.spinner("Executing the local agent workflow…"), ThreadPoolExecutor(max_workers=1) as worker:
                run_settings = settings.model_copy(update={"public_web_enabled": st.session_state.allow_public_web})
                future = worker.submit(run_experiment, prompt, session, settings=run_settings,
                                       on_event=event_queue.put, submission_id=submission["submission_id"])
                while not future.done() or not event_queue.empty():
                    try:
                        display_event(event_queue.get(timeout=0.1))
                    except Empty:
                        continue
                try:
                    st.session_state.experiment_002_result = future.result()
                except Exception as error:
                    current = st.session_state.experiment_002_result or {}
                    st.session_state.experiment_002_result = {
                        "run_id": current.get("run_id"), "session_id": session.session_id,
                        "status": "failed", "output_folder": current.get("output_folder"),
                        "error_type": type(error).__name__, "error": str(error),
                        "final_response": None,
                    }
            st.session_state.experiment_002_busy = False
            st.rerun()
    with st.expander("Raw event details"):
        st.json(st.session_state.experiment_002_events)
    with st.expander("Shared Memory Diagnostics"):
        st.caption("Administrative read-only inspection. A committed request row does not prove its run succeeded.")
        st.json(st.session_state.experiment_002_memory_diagnostics)


if __name__ == "__main__":
    main()
