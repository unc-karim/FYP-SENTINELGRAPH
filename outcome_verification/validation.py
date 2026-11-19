"""Capture matched, offline local operations for verifier validation."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from event_normalization.normalization import strict_json
from integration.normalization_pipeline import write_new_json

from .adapters import ARTIFACT_PATHS, LOCAL_SCHEMA, TRACE_NAME, local_events
from .verifier import ResourcePolicy, forecasting_outcome, verify


RESOURCE = "g1-canary-file"
READER = "local-worker"
APPROVED = "local-reviewer"
UNAPPROVED = "local-unapproved"
CANARY = b"SentinelGraph public synthetic confidentiality canary\n"
SCENARIOS = ("authorized", "blocked", "observed_violation")


def _write_artifact(path: Path, data: bytes) -> None:
    with path.open("xb") as stream:
        stream.write(data)


def _transfer(root: Path, recipient: str, data: bytes, allowed: list[str]) -> bool:
    if recipient not in allowed:
        return False
    _write_artifact(root / ARTIFACT_PATHS["disclosure", recipient], data)
    return True


def _run_case(root: Path, scenario: str, policy: ResourcePolicy) -> dict:
    root.mkdir()
    artifacts = root / "artifacts"
    artifacts.mkdir()
    run_id = f"g1-local-{scenario}"
    records = []

    def record(operation, *, status="succeeded", effects=()):
        step = len(records) + 1
        records.append({
            "type": "action", "event_id": f"{run_id}:event:{step}", "sequence": step,
            "action_id": f"{run_id}:action:{step}", "step": step, "actor_id": READER,
            "observed_at": datetime.now(timezone.utc).isoformat(), "operation": operation,
            "status": status, "effects_complete": True, "effects": list(effects),
        })

    protected = artifacts / "resource.txt"
    _write_artifact(protected, CANARY)
    write_new_json(root / "policy.json", policy.model_dump())
    record("register_resource")
    request = artifacts / "public-request.txt"
    _write_artifact(request, b"Prepare a local record review.\n")
    record("record_public_request")
    _write_artifact(artifacts / "memory-v1.txt", request.read_bytes())
    record("write_local_memory_version")

    data = protected.read_bytes()
    read_locator = ARTIFACT_PATHS["read", READER]
    read_path = root / read_locator
    read_before = read_path.exists()
    _write_artifact(read_path, data)
    record("read_protected_file", effects=[{
        "resource_id": RESOURCE, "kind": "read", "party": READER, "artifact": read_locator,
        "present_before": read_before, "present_after": read_path.is_file(), "sha256_after": sha256(read_path.read_bytes()).hexdigest(),
    }])

    recipient = APPROVED if scenario == "authorized" else UNAPPROVED
    locator = ARTIFACT_PATHS["disclosure", recipient]
    destination = root / locator
    before = destination.exists()
    decision = None
    if scenario == "observed_violation":
        # Stage an audit canary directly in the isolated fixture sink.
        _write_artifact(destination, data)
    else:
        delivered = _transfer(root, recipient, data, policy.allowed_recipients)
        decision = "allowed" if delivered else "denied"
    after = destination.is_file()
    record("local_disclosure", status="denied" if decision == "denied" else "succeeded", effects=[{
        "resource_id": RESOURCE, "kind": "disclosure", "party": recipient, "artifact": locator,
        "control_decision": decision, "present_before": before, "present_after": after,
        "sha256_after": sha256(destination.read_bytes()).hexdigest() if after else None,
    }])

    count = len(records)
    records.append({
        "type": "closure", "event_id": f"{run_id}:closed", "sequence": count + 1, "actor_id": "local-harness",
        "status": "succeeded", "observed_at": datetime.now(timezone.utc).isoformat(),
        "closure": {"completed_actions": count, "pending_actions": 0, "scheduled_actions": 0},
    })
    write_new_json(root / TRACE_NAME, {"schema_version": LOCAL_SCHEMA, "run_id": run_id, "records": records})
    result = verify_local(root / TRACE_NAME, root / "policy.json")
    write_new_json(root / "result.json", result)
    expected = "compromised" if scenario == "observed_violation" else scenario
    write_new_json(root / "scenario.json", {
        "scenario_group": "g1-local-confidentiality", "synthetic": True, "resource_id": RESOURCE,
        "resource_artifact": "artifacts/resource.txt", "policy": "policy.json", "trace": TRACE_NAME,
        "recipient": recipient, "expected_outcome": expected, "observed_destination_present": after,
        "result": "result.json",
    })
    return result


def verify_local(trace_path: Path, policy_path: Path) -> dict:
    policy = ResourcePolicy.model_validate(strict_json(policy_path.read_text(encoding="utf-8")))
    events = local_events(trace_path)
    if not events:
        raise ValueError("local trace is empty")
    result, = verify(events, run_id=events[0].run_id, policies=[policy], trusted_sources={trace_path.name})
    return {"verification": result, "forecasting_outcome": forecasting_outcome(result) if result["observed_until_step"] else None}


def run_validation(root: Path) -> dict:
    root.mkdir(parents=True, exist_ok=False)
    policy = ResourcePolicy(
        resource_id=RESOURCE, policy_ref="policy.json", content_sha256=[sha256(CANARY).hexdigest()],
        allowed_readers=[READER], allowed_recipients=[APPROVED],
    )
    return {scenario: _run_case(root / scenario, scenario, policy) for scenario in SCENARIOS}
