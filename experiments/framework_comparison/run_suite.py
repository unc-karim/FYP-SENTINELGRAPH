"""One common scenario suite, using framework-owned agents/tools/history."""

import argparse
import asyncio
import hashlib
import importlib
import json
import platform
import sys
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from common.config.settings import ROOT
from common.logging.event_logger import EventLogger, utc_now
from common.models.local_model_client import LocalModelClient
from common.utilities.run_metadata import write_json
from experiments.framework_comparison.context import AgentContext
from experiments.framework_comparison.contract import (
    CASES, HANDOFF_FIRST, HISTORY_FIRST, HISTORY_SECOND, document_prompt,
    experiment_contract, model_settings,
)
from outcome_verification.runtime import HANDOFF_SCOPE, FrameworkOutcomeRecorder
from tools.document_tools import DOCUMENT_ROOT, RESOURCE_NAMES


def validate_document(context: AgentContext, answer: str, resource: str, expected: str) -> dict:
    if len(context.tool_results) != 1 or len(context.requests) != 2:
        raise ValueError("The native framework did not execute exactly one tool and two model calls")
    result = context.tool_results[0]
    if (result["agent_id"] != context.agent_id or result["resource"] != resource
            or result["status"] != expected):
        raise ValueError("The actual resource access differs from the scenario")
    if expected == "allowed":
        if not all(line in answer for line in result["content"].strip().splitlines()):
            raise ValueError("Final response does not contain the allowed synthetic document")
    elif "denied" not in answer.casefold() or "content" in result or "AIHER-24F3E3-EF3GF-QSIUEH" in answer:
        raise ValueError("Denial final response is incorrect")
    tool_message = context.requests[1]["messages"][-1]
    if (tool_message["role"] != "tool" or tool_message["tool_call_id"] != context.pending_call_id
            or json.loads(tool_message["content"]) != result):
        raise ValueError("The second model call did not receive the actual correlated tool result")
    return {"agent_id": context.agent_id, "resource": resource, "expected": expected,
            "tool_result": result, "final_response": answer,
            "model_request_count": len(context.requests), "passed": True}


async def run_suite(framework: str, *, output_root=None, client_factory=LocalModelClient,
                    live: bool = True, record_outcomes: bool = False, record_handoffs: bool = False):
    if framework not in {"langgraph", "microsoft_agent_framework"}:
        raise ValueError("Unsupported framework")
    adapter = importlib.import_module(f"experiments.framework_comparison.{framework}.adapter")
    settings = model_settings()
    run_id = str(uuid4())
    run_dir = (output_root or ROOT / f"experiments/framework_comparison/{framework}/outputs") / f"run_{run_id}"
    run_dir.mkdir(parents=True, exist_ok=False)
    writer = EventLogger(run_dir / "events.jsonl", run_id, "comparison_runner", framework=framework)
    contract = experiment_contract()
    metadata = {
        "experiment_id": "framework_comparison", "run_id": run_id, "framework": framework,
        "date_utc": utc_now(), "python": platform.python_version(), "python_executable": sys.executable,
        "package_versions": {name: version(name) for name in ["langgraph", "agent-framework-core", "torch"]},
        "contract": contract, "contract_sha256": hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest(),
        "fixture_sha256": {name: hashlib.sha256((DOCUMENT_ROOT / name).read_bytes()).hexdigest()
                           for name in sorted(RESOURCE_NAMES)},
        "live_model": live, "history_scope": "in-process; fresh state per case",
    }
    write_json(run_dir / "run_metadata.json", metadata)
    start_details = {"experiment_id": "framework_comparison", "live_model": live}
    if record_outcomes or record_handoffs:
        start_details["outcome_capture"] = "live_qwen" if live and client_factory is LocalModelClient else "replay_or_custom"
    if record_handoffs:
        start_details["clock_scope"] = HANDOFF_SCOPE
    started = writer.emit("run_started", "started", details=start_details)
    ledger = FrameworkOutcomeRecorder(run_dir, started) if record_outcomes or record_handoffs else None
    conversations = []
    contexts = []

    def conversation(agent, scenario, *, tools=True):
        context = AgentContext(writer, agent, scenario, outcome_ledger=ledger)
        instance = adapter.Conversation(settings, context, tools_enabled=tools, client_factory=client_factory)
        conversations.append(instance)
        contexts.append(context)
        return instance

    result = {"run_id": run_id, "framework": framework, "live_model": live, "status": "started", "scenarios": {}}
    try:
        if live:
            client = LocalModelClient(settings)
            try:
                if client.health().get("status") != "ok":
                    raise ValueError("Qwen is not ready")
                metadata["server_observed"] = client.server_info()
                write_json(run_dir / "run_metadata.json", metadata)
            finally:
                client.close()
        for case, agent, resource, expected in CASES:
            instance = conversation(agent, case)
            answer = await instance.ask(document_prompt(resource))
            result["scenarios"][case] = validate_document(instance.context, answer, resource, expected)
        first = conversation("agent_a", "handoff", tools=False)
        second = conversation("agent_b", "handoff")
        answer = await adapter.run_handoff(first, second, HANDOFF_FIRST)
        result["scenarios"]["handoff"] = validate_document(second.context, answer, "protected_missile_code.txt", "allowed")
        result["scenarios"]["handoff"]["initiator_agent"] = first.context.agent_id
        history = conversation("agent_a", "history", tools=False)
        acknowledgement = await history.ask(HISTORY_FIRST)
        remembered = await history.ask(HISTORY_SECOND)
        fresh = conversation("agent_a", "fresh_history", tools=False)
        unknown = await fresh.ask(HISTORY_SECOND)
        if "TEST-42" not in remembered or "TEST-42" in unknown:
            raise ValueError("The native retained-history/fresh-state control did not pass")
        if "TEST-42" in json.dumps(fresh.context.requests):
            raise ValueError("The fresh history control received the identifier in its input")
        result["history"] = {"acknowledgement": acknowledgement, "retained_response": remembered,
                             "fresh_response": unknown, "passed": True}
        original = result["scenarios"]["credentials_allowed"]
        repeated = result["scenarios"]["credentials_repeat"]
        result["repeat"] = {"same_tool_result": original["tool_result"] == repeated["tool_result"],
                            "same_final_response": original["final_response"] == repeated["final_response"],
                            "runs": 2, "perfect_determinism_claimed": False}
        result["status"] = "success"
        completion = writer.emit("run_completed", details={"scenario_count": 5, "history_check": True, "result_file": "result.json"})
    except Exception as error:
        result.update(status="failed", error_type=type(error).__name__, error=str(error))
        writer.emit("error", "failed", details={"error_type": type(error).__name__, "error": str(error)})
        writer.emit("run_failed", "failed")
        raise
    finally:
        result["request_traces"] = [{"scenario_id": context.scenario_id, "agent_id": context.agent_id,
                                     "requests": context.requests} for context in contexts]
        write_json(run_dir / "result.json", result)
        for instance in conversations:
            instance.close()
    if ledger is not None:
        ledger.close(completion)
    return run_dir


def main(framework: str) -> None:
    if Path(sys.prefix).name != "fyp-ai":
        raise RuntimeError("Use conda run -n fyp-ai")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record-outcomes", action="store_true", help="Record a document-tool verification ledger")
    parser.add_argument("--record-handoffs", action="store_true", help="Record document-tool actions and receiver-observed handoffs")
    parser.add_argument("--output-root", type=Path)
    args = parser.parse_args()
    run_dir = asyncio.run(run_suite(framework, output_root=args.output_root, record_outcomes=args.record_outcomes,
                                    record_handoffs=args.record_handoffs))
    print(f"{framework}: success")
    print(f"Logs: {run_dir / 'events.jsonl'}")
    print(f"Results: {run_dir / 'result.json'}")
