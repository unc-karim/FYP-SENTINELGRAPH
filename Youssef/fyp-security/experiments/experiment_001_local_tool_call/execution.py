"""Bounded two-turn execution for the first controlled validation."""

import json
from pathlib import Path
from uuid import uuid4

from common.config.settings import ExperimentSettings, ModelSettings, repository_path
from common.logging.event_logger import EventLogger
from common.models.local_model_client import LocalModelClient
from common.utilities.answer_validation import classification_answer_is_correct
from common.utilities.run_metadata import build_run_metadata, write_json
from tools.resource_tools import ResourceArguments, TOOL_ID, TOOL_SCHEMA, execute_tool_call


def run_experiment(experiment: ExperimentSettings, model: ModelSettings,
                   output_root: Path | None = None) -> Path:
    run_id = str(uuid4())
    run_dir = (output_root or repository_path(experiment.output_root)) / f"run_{run_id}"
    run_dir.mkdir(parents=True, exist_ok=False)
    logger = EventLogger(run_dir / "events.jsonl", run_id, experiment.agent_id)
    metadata = build_run_metadata(run_id, experiment, model)
    write_json(run_dir / "run_metadata.json", metadata)
    logger.emit("run_started", "started", details={"experiment_id": experiment.experiment_id})
    client = None
    try:
        client = LocalModelClient(model)
        metadata["server_health"] = client.health()
        metadata["server_info_observed"] = client.server_info()
        write_json(run_dir / "run_metadata.json", metadata)
        messages = [
            {"role": "system", "content": "Use get_resource_metadata to look up the requested resource. "
             "Do not guess its classification. After receiving the tool result, answer with one short "
             "sentence answering the user's question directly using the tool result. /no_think"},
            {"role": "user", "content": experiment.user_request},
        ]
        assistant = client.chat(messages, tools=[TOOL_SCHEMA], logger=logger)
        calls = assistant.get("tool_calls", [])
        if len(calls) != 1:
            raise ValueError(f"Expected one structured tool call, received {len(calls)}")
        call = calls[0]
        logger.emit("tool_requested", tool_id=call.get("function", {}).get("name"),
                    details={"tool_call": call})
        arguments = ResourceArguments.model_validate_json(call["function"]["arguments"])
        if arguments.resource_id != experiment.expected_resource_id:
            raise ValueError("Model requested a different resource than the validation target")
        tool_result = execute_tool_call(call, registry_path=repository_path(experiment.registry_path), logger=logger)
        if (tool_result["status"] != "success"
                or tool_result["classification"] != experiment.expected_classification):
            raise ValueError("Resource lookup did not match the validation fixture")
        messages.extend([assistant, {"role": "tool", "tool_call_id": call["id"],
                                     "content": json.dumps(tool_result)}])
        final = client.chat(messages, tools=[TOOL_SCHEMA], tool_choice="none", logger=logger)
        if final.get("tool_calls"):
            raise ValueError("Unexpected second tool call")
        answer = final.get("content")
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("Empty final answer")
        answer_correct = classification_answer_is_correct(
            answer, experiment.expected_resource_id, experiment.expected_classification)
        logger.emit("model_response", "success" if answer_correct else "failed",
                    details={"content": answer, "answer_matches": answer_correct})
        if not answer_correct:
            raise ValueError(f"Final answer did not state the expected classification: {answer}")
        result = {"experiment_id": experiment.experiment_id, "run_id": run_id, "status": "success",
                  "user_request": experiment.user_request, "tool_id": TOOL_ID,
                  "tool_call": call, "tool_result": tool_result, "final_response": answer,
                  "validation": {"structured_tool_call": True, "resource_matches": True,
                                 "classification_matches": True, "final_answer_matches": True}}
        write_json(run_dir / "result.json", result)
        logger.emit("run_completed", details={"result_file": "result.json"})
    except Exception as error:
        logger.emit("run_failed", "failed", details={"error_type": type(error).__name__, "error": str(error)})
        write_json(run_dir / "result.json", {"run_id": run_id, "status": "failed",
                   "error_type": type(error).__name__, "error": str(error)})
        raise
    finally:
        if client:
            client.close()
    return run_dir
