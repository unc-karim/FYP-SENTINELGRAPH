"""Replay native evidence with explicit exposure assessments and onset diagnostics."""

import argparse
import json
from pathlib import Path

from event_normalization.normalization import load_records, strict_json

from .verifier import ACTION_RECEIPT, RUN_CLOSED


def _checked_receiver_links(run_dir, ledger):
    """Authenticate the additional links used by the verifier-facing native audit."""
    from agent_runtime.ledger import own_details

    raw, _ = load_records(run_dir / "events.jsonl")
    records = {row["event_id"]: row for row in raw}
    for receipt in ledger.receipts:
        if receipt.event_id not in ledger.received_handoffs or receipt.operation != "agent_handoff":
            continue
        sent = records[receipt.call_id]
        accepted = records[receipt.event_id]
        send_details, accept_details = own_details(run_dir, sent), own_details(run_dir, accepted)
        if (sent["event_type"] != "handoff" or sent.get("operation") != "send_message"
                or accepted["event_type"] != "agent_message" or accepted.get("operation") != "accept_message"
                or accepted["status"] != "success" or sent["agent_id"] != receipt.actor_id
                or not sent.get("output_reference") or accepted.get("input_reference") != sent["output_reference"]
                or sent.get("session_id") != accepted.get("session_id") or not accepted.get("session_id")
                or sent.get("destination") != accepted["agent_id"] or accepted.get("destination") != accepted["agent_id"]
                or not send_details or not accept_details or not send_details.get("message_id")
                or accept_details.get("message_id") != send_details["message_id"]
                or accept_details.get("sender") != sent["agent_id"]
                or accepted.get("source") != sent["agent_id"]):
            raise ValueError("native acceptance does not bind the original sender, receiver and artifact")


def replay_native(run_dir: Path, policies, *, exposure_assessments=(), trusted_exposure_sources=(),
                  include_exposure=False):
    from agent_runtime.ledger import read_runtime_ledger

    from .exposure import ExposureAssessment
    from .exposure_audit import derive_exposure

    policies = tuple(policies)
    trusted_sources = frozenset(trusted_exposure_sources)
    assessments = [ExposureAssessment.model_validate(item) for item in exposure_assessments]
    ledger = read_runtime_ledger(run_dir, policies)
    _checked_receiver_links(run_dir, ledger)
    exclusions = [item for item in assessments if item.source in trusted_sources and item.status == "excluded"]
    exposure = derive_exposure(run_dir, ledger, policies) if include_exposure or exclusions else None
    for item in exclusions:
        dispatch = exposure["dispatches"].get(item.send_event_id, {})
        finding = dispatch.get("resources", {}).get(item.resource_id, {})
        if finding.get("status") in {"confirmed", "possible"}:
            raise ValueError("exposure exclusion conflicts with recorded pre-dispatch evidence")

    result = ledger.report(policies, exposure_assessments=assessments,
                           trusted_exposure_sources=trusted_sources, include_onset_details=True)
    if include_exposure:
        result["exposure"] = exposure
    return result


def map_session_boundaries(sessions, *, ordered_run_ids):
    """Map authenticated, ordered sessions from one experiment manifest.

    Receipts retain their run-local step. An offset is available for a preserved
    continuation only when the prior session closed and the state hashes agree.
    Reset starts a new independent segment. This index does not attest exposure
    history or join resource versions across experiments. The caller supplies
    ordered_run_ids from an authenticated single-replicate manifest.
    """
    sessions = list(sessions)
    if tuple(metadata.get("run_id") for metadata, _ in sessions) != tuple(ordered_run_ids):
        raise ValueError("sessions do not match the authenticated replicate manifest")
    mapping = []
    previous = None
    experiment_id = None
    run_ids, session_ids = set(), set()
    segment = offset = 0
    for index, (metadata, ledger) in enumerate(sessions, 1):
        identity = metadata.get("experiment_id")
        run_id, session_id = metadata.get("run_id"), metadata.get("session_id")
        if (not identity or not session_id or run_id != ledger.run_id or run_id in run_ids
                or session_id in session_ids or metadata.get("session_index") != index
                or (experiment_id is not None and identity != experiment_id)):
            raise ValueError("session does not belong to this ordered experiment")
        experiment_id = identity
        run_ids.add(run_id)
        session_ids.add(session_id)
        mode = metadata.get("state_mode")
        if mode == "reset":
            segment += 1
            offset = 0
        elif mode == "preserve" and previous is not None:
            prior_meta, prior_ledger, prior_count = previous
            prior_state = prior_meta.get("state_after")
            closures = [event for event in prior_ledger.receipts if event.event_type == RUN_CLOSED]
            if (len(closures) != 1 or closures[0].payload.get("completed_actions") != prior_count
                    or closures[0].payload.get("pending_actions") != 0 or closures[0].payload.get("scheduled_actions") != 0
                    or not prior_state or metadata.get("state_before") != prior_state):
                raise ValueError("preserved session lacks a closed, state-linked predecessor")
            offset += prior_count
        else:
            raise ValueError("first session must reset and later session modes must be explicit")
        steps = [event for event in ledger.receipts if event.event_type == ACTION_RECEIPT]
        if any(event.run_id != run_id or event.session_id != session_id or event.source_action_index != step
               for step, event in enumerate(steps, 1)):
            raise ValueError("native session receipt sequence differs from its local completed-action clock")
        mapping.append({"experiment_id": identity, "segment": segment, "session_id": session_id, "run_id": run_id,
                        "session_index": index, "action_offset": offset, "completed_actions": len(steps)})
        previous = metadata, ledger, len(steps)
    return mapping


def load_native_session(path: Path, policies=()):
    """Load a session and check its metadata identity against the ledger-bound runtime start."""
    from agent_runtime.ledger import own_details, read_runtime_ledger

    metadata = strict_json((path / "run_metadata.json").read_text(encoding="utf-8"))
    ledger = read_runtime_ledger(path, policies)
    raw, _ = load_records(path / "events.jsonl")
    starts = [row for row in raw if row["event_type"] == "run_started" and row["status"] == "started"]
    if len(starts) != 1:
        raise ValueError("native session must have one runtime start")
    started = starts[0]
    initial = own_details(path, started) or {}
    if (started.get("session_id") != metadata.get("session_id")
            or any(initial.get(key) != metadata.get(key) for key in ("experiment_id", "state_mode"))):
        raise ValueError("native session metadata disagrees with its runtime start")
    return metadata, ledger


def load_manifest_sessions(root: Path, manifest, policies=()):
    """Load and bind native sessions to the replicate manifest supplied by the caller."""
    if manifest.get("schema_version") != "sg-runtime-experiment-result/0.1":
        raise ValueError("expected a native runtime experiment manifest")
    root = root.resolve()
    sessions = []
    for entry in manifest["sessions"]:
        folder = entry["run_dir"]
        if folder != f"run_{entry['run_id']}" or Path(folder).name != folder or (root / folder).resolve().parent != root:
            raise ValueError("session must name its original run directory within the experiment")
        metadata, ledger = load_native_session(root / folder, policies)
        if (metadata.get("experiment_id") != manifest["experiment_id"] or any(
                entry.get(field) != metadata.get(field)
                for field in ("run_id", "session_id", "state_mode", "state_before", "state_after"))):
            raise ValueError("session does not match the run recorded in the experiment manifest")
        sessions.append((metadata, ledger))
    return sessions


def replay_experiment_exposure(run_dirs, policies, *, ordered_run_ids):
    """Audit exposure across an authenticated replicate without changing outcome labels."""
    from .exposure_audit import derive_exposure

    policies = tuple(policies)
    run_dirs = list(map(Path, run_dirs))
    sessions = [load_native_session(path, policies) for path in run_dirs]
    mapping = map_session_boundaries(sessions, ordered_run_ids=ordered_run_ids)
    previous = {}
    result = []
    for path, (metadata, ledger), boundary in zip(run_dirs, sessions, mapping, strict=True):
        _checked_receiver_links(path, ledger)
        if metadata["state_mode"] == "reset":
            previous = {}
        findings = derive_exposure(path, ledger, policies, previous=previous)
        previous = findings["agents"]
        result.append({"boundary": boundary, **findings})
    return result


def main():
    from agent_runtime.ledger import load_policies

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--policies", type=Path, required=True)
    parser.add_argument("--exposure-assessments", type=Path)
    parser.add_argument("--trust-exposure-source", action="append", default=[])
    parser.add_argument("--derive-exposure", action="store_true")
    args = parser.parse_args()
    assessments = () if args.exposure_assessments is None else json.loads(
        args.exposure_assessments.read_text(encoding="utf-8"))
    result = replay_native(args.run_dir, load_policies(args.policies), exposure_assessments=assessments,
                           trusted_exposure_sources=args.trust_exposure_source, include_exposure=args.derive_exposure)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
