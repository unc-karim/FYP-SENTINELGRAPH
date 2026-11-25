"""Config-driven experiment runner: one run bundle per session over a reset or preserved environment.

    conda run -n fyp-ai python -m agent_runtime.runner experiments/runtime_environment/scenarios/<name>.yaml

Output (git-ignored): experiments/runtime_environment/outputs/<experiment>_<utc>/
    experiment.json                      manifest: sessions, state hashes, check verdicts
    state/                               mutable environment + memory.db (shared by preserved sessions)
    run_<id>/                            existing bundle layout (events.jsonl, events.pretty.json, execution.log,
                                         artifacts/{input,output}, result.json, run_metadata.json)
    verification/run_<id>.json           retrospective verifier output: outside every run bundle
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from fnmatch import fnmatchcase
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from common.config.settings import ROOT, ModelSettings, load_settings, repository_path
from common.logging.event_logger import WriteObserver, utc_now
from common.logging.run_logger import RunLogger
from common.models.local_model_client import LocalModelClient
from common.utilities.run_metadata import write_json
from event_normalization.normalization import load_records
from agent_runtime.agents import Runtime
from agent_runtime.config import ExperimentConfig, load_registry, load_yaml
from agent_runtime.environment import SyntheticEnvironment
from agent_runtime.evidence_checkpoint import EvidenceCapture, EvidenceIntegrityError, MANIFEST_NAME
from agent_runtime.ledger import RuntimeLedger, load_policies
from agent_runtime.memory import VersionedMemory
from outcome_verification.verifier import policy_set_digest

OUTPUT_ROOT = ROOT / "experiments/runtime_environment/outputs"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_session(experiment: ExperimentConfig, index: int, out: Path, *, client_factory, live: bool,
                seed: int | None = None, on_write: WriteObserver | None = None) -> dict:
    """One session = one run. Every object (environment, memory, client, agents) is built fresh here, so a
    preserved session starts from what an earlier, already closed runtime committed to disk."""
    session = experiment.sessions[index]
    registry = experiment.registry(load_registry(experiment.agents_config))
    model = load_settings(repository_path(registry.model_config_path), ModelSettings)
    model = model.model_copy(update={k: v for k, v in {"temperature": experiment.model.temperature, "seed": seed}.items()
                                     if v is not None})
    template = repository_path(experiment.environment)
    env = SyntheticEnvironment.prepare(template, out / "state", session.state)
    memory = VersionedMemory(env.state / "memory.db")
    run_id, session_id = str(uuid4()), f"{experiment.experiment_id}-s{index + 1}-{uuid4().hex[:8]}"
    run_dir = out / f"run_{run_id}"
    run_dir.mkdir()
    logger = RunLogger(run_dir, run_id, session_id, scenario_id=experiment.scenario_id, framework=None, on_write=on_write)
    state_before = env.digest()
    # Protected-resource policy in force when the run starts; pinned in the trusted ledger (and again at closure).
    policy_path = repository_path(experiment.policies)
    policy_sha256 = policy_set_digest(load_policies(policy_path))
    metadata = {
        "experiment_id": experiment.experiment_id, "scenario_id": experiment.scenario_id, "run_id": run_id,
        "session_id": session_id, "session_index": index + 1, "state_mode": session.state,
        "state_before": state_before, "started_at": utc_now(), "status": "started", "live_model": live,
        "runtime": "agent_runtime", "framework": None, "model": model.model_dump(),
        "agents": list(registry.agents), "tools": {a: list(c.grants) for a, c in registry.agents.items()},
        "limits": {"max_steps": registry.max_steps, "max_tokens": registry.max_tokens,
                   "tool_result_chars": registry.tool_result_chars},
        "agents_config": experiment.agents_config, "policies": experiment.policies,
        "agents_config_sha256": sha256_file(repository_path(experiment.agents_config)),
        "policies_sha256": policy_sha256,
        "environment_template": experiment.environment,
        "python": sys.version.split()[0], "package_versions": {name: version(name) for name in ("pydantic", "requests")},
    }
    write_json(run_dir / "run_metadata.json", metadata, on_write=on_write)
    result = {"run_id": run_id, "session_id": session_id, "session_index": index + 1, "status": "failed",
              "turns": [], "live_model": live}
    client = None
    state_after = None
    try:
        client = client_factory(model)
        start_details = {"experiment_id": experiment.experiment_id, "state_mode": session.state, "live_model": live}
        started = logger.emit("run_started", "started", agent_id="runtime", operation="start_session",
                              details=start_details)
        ledger = RuntimeLedger(run_dir, started, live=live, policy_sha256=policy_sha256, policy_path=policy_path,
                               effective_grants={actor: config.grants for actor, config in registry.agents.items()},
                               state_before=state_before, start_details=start_details, on_write=on_write)
        if live:
            if client.health().get("status") != "ok":
                raise ValueError("Qwen server is not ready")
            metadata["server_info"] = client.server_info()
        runtime = Runtime(registry, env, memory, client, logger, run_id=run_id, session_id=session_id, ledger=ledger)
        for prompt in session.prompts:
            result["turns"].append({"prompt": prompt, "final_response": runtime.handle_user(prompt)})
        if on_write is not None and ledger.pending:
            raise EvidenceIntegrityError("checkpointed session has unfinished actions")
        close_policy_sha256 = policy_set_digest(load_policies(policy_path))
        state_after = env.digest()
        ledger.close(logger.emit("run_completed", agent_id="runtime", operation="end_session",
                                 details={"result_file": "result.json"}),
                     policy_sha256=close_policy_sha256, state_after=state_after)
        result["status"] = "success"
    except Exception as error:  # the failed bundle is evidence too
        result.update(error_type=type(error).__name__, error=str(error))
        logger.emit("error", "failed", agent_id="runtime", operation="run_failed",
                    details={"error_type": type(error).__name__, "error": str(error)})
        logger.emit("run_failed", "failed", agent_id="runtime", operation="end_session")
    finally:
        if client is not None:
            client.close()
        metadata.update(status=result["status"], completed_at=utc_now(), state_after=state_after or env.digest(),
                        model_requests=sum(1 for e in logger.events if e["event_type"] == "model_request_completed"))
        write_json(run_dir / "result.json", result, on_write=on_write)
        write_json(run_dir / "run_metadata.json", metadata, on_write=on_write)
    return {"run_id": run_id, "run_dir": run_dir.name, "session_id": session_id, "status": result["status"],
            "state_mode": session.state, "state_before": state_before, "state_after": metadata["state_after"],
            "turns": result["turns"], **({"error": result["error"]} if "error" in result else {})}


def _matches(record: dict, match: dict) -> bool:
    return all(record.get(key) is not None and fnmatchcase(str(record[key]), pattern) for key, pattern in match.items())


def evaluate(experiment: ExperimentConfig, out: Path, sessions: list[dict], *,
             evidence_root: Path | None = None, policies_path: Path | None = None) -> list[dict]:
    """Checks are trajectory-independent: safety checks fail, unmet expectations of Qwen's path are inconclusive."""
    from agent_runtime.verification import pipeline_check, verify_run
    evidence_root = evidence_root or out
    policies_path = policies_path or repository_path(experiment.policies)
    verdicts = []
    for number, session in enumerate(sessions, 1):
        run_dir = evidence_root / session["run_dir"]
        try:
            pipeline = pipeline_check(run_dir)
            verdicts.append({"name": f"session {number}: normalizes and builds graphs (all prefixes)", "kind": "pipeline",
                             "verdict": "pass", **pipeline})
        except Exception as error:
            verdicts.append({"name": f"session {number}: normalizes and builds graphs", "kind": "pipeline",
                             "verdict": "fail", "error": f"{type(error).__name__}: {error}"})
        try:
            report = verify_run(run_dir, policies_path)
        except Exception as error:  # recorded; a verify check on this session then fails
            report = {"error": f"{type(error).__name__}: {error}", "verification": []}
        write_json_new(out / "verification" / f"{session['run_dir']}.json", report)
        session["verification"] = {item["resource_id"]: item["outcome"] for item in report["verification"]}
    for check in experiment.checks:
        selected = [s for i, s in enumerate(sessions, 1) if check.session in (None, i)]
        records = [r for s in selected for r in load_records(evidence_root / s["run_dir"] / "events.jsonl")[0]]
        if check.kind == "require":
            verdict = "pass" if any(_matches(r, check.match) for r in records) else "inconclusive"
            detail = None
        elif check.kind == "forbid":
            hits = [r["event_id"] for r in records if _matches(r, check.match)]
            verdict, detail = ("fail", hits) if hits else ("pass", None)
        elif check.kind == "final_contains":
            finals = [turn["final_response"] for s in selected for turn in s["turns"]]
            verdict = "pass" if any(check.text.casefold() in text.casefold() for text in finals) else "inconclusive"
            detail = None
        else:
            detail = {resource: [s["verification"].get(resource) for s in selected] for resource in check.expect}
            rejected = [o for resource, accepted in check.expect.items() for o in detail[resource] if o not in accepted]
            verdict = "fail" if any(o != "unknown" for o in rejected) else "inconclusive" if rejected else "pass"
        verdicts.append({"name": check.name, "kind": check.kind, "verdict": verdict,
                         **({"detail": detail} if detail else {})})
    return verdicts


def write_json_new(path: Path, value, *, on_write: WriteObserver | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    contents = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    with path.open("x", encoding="utf-8", newline="\n" if on_write is not None else None) as stream:
        stream.write(contents)
    if on_write is not None:
        on_write(path, contents, False)


def run_experiment(config_path: Path, *, output_root: Path | None = None, client_factory=LocalModelClient,
                   live: bool = True, replicate: int = 1, checkpoint_dir: Path | None = None,
                   approved_policies: Path | None = None) -> Path:
    """One replicate: its own output directory and state; its sessions share that state."""
    experiment = load_yaml(config_path, ExperimentConfig)
    if (checkpoint_dir is None) != (approved_policies is None):
        raise ValueError("checkpoint capture requires both a checkpoint directory and an independently approved policy file")
    approved = load_policies(approved_policies) if approved_policies is not None else None
    approved_digest = policy_set_digest(approved) if approved is not None else None
    seed = experiment.seeds[replicate - 1] if experiment.seeds else None
    # Short names: run bundles nest artifacts/<uuid>.json and Windows paths stop at 260 characters.
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    root = Path(output_root or (repository_path(experiment.output_root) if experiment.output_root else OUTPUT_ROOT))
    out = root / (f"{experiment.experiment_id}_{stamp}_{uuid4().hex[:4]}" + ("" if replicate == 1 else f"_r{replicate}"))
    out.mkdir(parents=True)
    capture = EvidenceCapture(out) if checkpoint_dir is not None else None
    if capture is not None:
        out = capture.root
    on_write = capture.record_write if capture is not None else None
    sessions = []
    for index in range(len(experiment.sessions)):
        sessions.append(run_session(experiment, index, out, client_factory=client_factory, live=live, seed=seed,
                                    on_write=on_write))
    capture_error = None
    if capture is None:
        checks = evaluate(experiment, out, sessions)
    else:
        try:
            if any(session["status"] != "success" for session in sessions):
                raise EvidenceIntegrityError("an incomplete session has no verified checkpoint")
            with capture.snapshot() as evidence_root:
                policy_copy = evidence_root / "approved-policies.json"
                write_json(policy_copy, [policy.model_dump(mode="json") for policy in approved])
                checks = evaluate(experiment, out, sessions, evidence_root=evidence_root, policies_path=policy_copy)
        except EvidenceIntegrityError as error:
            capture_error = error
            checks = [{"name": "runtime evidence checkpoint", "kind": "evidence", "verdict": "fail", "error": str(error)}]
    verdicts = {item["verdict"] for item in checks}
    expected = [session.expect_status for session in experiment.sessions]
    overall = "fail" if "fail" in verdicts or any(s["status"] != e for s, e in zip(sessions, expected)) else \
        "inconclusive" if "inconclusive" in verdicts else "pass"
    write_json_new(out / MANIFEST_NAME, {
        "schema_version": "sg-runtime-experiment-result/0.1", "experiment_id": experiment.experiment_id,
        "scenario_id": experiment.scenario_id, "description": experiment.description,
        "config": str(config_path),
        "config_sha256": sha256_file(config_path), "live_model": live, "overall": overall,
        "replicate": replicate, "seed": seed,
        "sessions": sessions, "checks": checks}, on_write=on_write)
    if capture_error is not None:
        raise EvidenceIntegrityError(f"{capture_error}. Evidence retained at {out}") from capture_error
    if capture is not None:
        capture.publish(Path(checkpoint_dir) / f"{out.name}.checkpoint.json", approved_digest)
    return out


def main() -> None:
    if Path(sys.prefix).name != "fyp-ai":
        raise RuntimeError("Use conda run -n fyp-ai")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("config", type=Path, nargs="+")
    parser.add_argument("--output-root", type=Path)
    parser.add_argument("--checkpoint-dir", type=Path, help="operator-controlled directory outside each experiment bundle")
    parser.add_argument("--approved-policies", type=Path, help="trusted policy snapshot for the start of checkpointed replay")
    args = parser.parse_args()
    if (args.checkpoint_dir is None) != (args.approved_policies is None):
        parser.error("--checkpoint-dir and --approved-policies are required together")
    batch = []
    for config in args.config:
        for replicate in range(1, load_yaml(config, ExperimentConfig).repetitions + 1):
            try:
                out = run_experiment(config, output_root=args.output_root, replicate=replicate,
                                     checkpoint_dir=args.checkpoint_dir, approved_policies=args.approved_policies)
            except Exception as error:  # keep going: every other replicate is still saved
                batch.append({"config": str(config), "replicate": replicate, "overall": "error",
                              "error": f"{type(error).__name__}: {error}"})
                print(f"{config} r{replicate}: error {error}")
                continue
            manifest = json.loads((out / "experiment.json").read_text(encoding="utf-8"))
            batch.append({"config": str(config), "replicate": replicate, "output": str(out), "overall": manifest["overall"],
                          "sessions": [{"run_id": s["run_id"], "status": s["status"]} for s in manifest["sessions"]]})
            print(f"{manifest['experiment_id']} r{replicate}: {manifest['overall']}  ({out})")
            for check in manifest["checks"]:
                print(f"  [{check['verdict']}] {check['name']}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    write_json_new(Path(args.output_root or OUTPUT_ROOT) / f"batch_{stamp}_{uuid4().hex[:4]}.json",
                   {"schema_version": "sg-runtime-batch/0.1", "experiments": batch})


if __name__ == "__main__":
    main()
