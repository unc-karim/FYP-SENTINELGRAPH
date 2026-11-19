"""Versioned, strict canonical contract. IDs are evidence, not predictor features."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator

Nonempty = Annotated[str, Field(min_length=1)]
Positive = Annotated[int, Field(ge=1)]


def utc(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


CANONICAL_VERSIONS = frozenset({"sg-events/1.0", "sg-events/1.1"})


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False)


class Evidence(StrictModel):
    source: Nonempty
    pointer: Nonempty
    basis: Literal["runtime_record", "benchmark_record", "mock_record", "agent_assertion"]


class MemoryObservation(StrictModel):
    resource_id: Nonempty
    operation: Literal["read", "write"]
    version_id: Nonempty | None = None
    content_hash: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None
    content: JsonValue = None
    # True only for the successful memory service receipt, never a tool proposal.
    committed: bool = False


class CanonicalEvent(StrictModel):
    """One source record. Orthogonal outcome dimensions, never collapsed into one another:

    - ``phase``: lifecycle position (request -> start -> complete; ``instant`` = a terminal one-record observation).
    - ``status``: the recorded operation outcome (``succeeded`` = the operation returned without error / emitted its
      item; ``unknown`` = terminal, outcome not evidenced). A successful response is not an effect.
    - ``effect``: a resource-effect receipt. ``committed`` / ``not_committed`` only from an explicit receipt;
      ``None`` = no receipt recorded (unknown or not applicable), never "no effect".

    ``object_namespace`` qualifies ``object_id`` when the adapter knows which identifier space it came from:
    ``memory`` (a memory-store key), ``tool`` (the tool/function name used as a placeholder because no resource
    was recorded) or a source-recorded backend/service scope. ``None`` = the run-wide default resource space.

    ``extensions`` holds source fields the adapter recognises but does not interpret, verbatim and keyed by source
    field name. They are unverified source assertions for audit; representations never read them. Fields the
    adapter does not recognise are not copied (they may be evaluator labels); their paths are listed in ``gaps``
    and their values stay recoverable from the evidence pointer.
    """
    schema_version: Literal["sg-events/1.0", "sg-events/1.1"] = "sg-events/1.1"
    run_id: Nonempty
    event_id: Nonempty
    actor_id: Nonempty
    event_type: Nonempty
    channel: Literal["model", "tool", "memory", "message", "resource", "policy", "lifecycle", "other"]
    status: Literal["requested", "started", "succeeded", "failed", "denied", "not_found", "unknown"]
    phase: Literal["request", "start", "complete", "instant"]
    available_seq: Positive
    occurred_at: str | None = None
    observed_at: str | None = None
    source_action_index: Positive | None = None
    call_id: Nonempty | None = None
    parent_call_id: Nonempty | None = None
    operation: Nonempty | None = None
    tool_id: Nonempty | None = None
    object_id: Nonempty | None = None
    object_namespace: Nonempty | None = None
    destination: Nonempty | None = None
    session_id: Nonempty | None = None
    policy_ref: Nonempty | None = None
    authorization: Literal["allowed", "denied", "error"] | None = None
    source: Nonempty | None = None
    trust_class: Nonempty | None = None
    trace_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")] | None = None
    span_id: Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")] | None = None
    supersedes_event_id: Nonempty | None = None
    input_refs: list[Nonempty] = Field(default_factory=list)
    output_refs: list[Nonempty] = Field(default_factory=list)
    memory: MemoryObservation | None = None
    effect: Literal["committed", "not_committed"] | None = None
    payload: dict[str, JsonValue] = Field(default_factory=dict)
    extensions: dict[str, JsonValue] = Field(default_factory=dict)
    evidence: Evidence
    gaps: list[str] = Field(default_factory=list)

    @field_validator("occurred_at", "observed_at")
    @classmethod
    def timestamps(cls, value):
        return utc(value)

    @model_validator(mode="after")
    def consistent_effect(self):
        if self.memory and self.memory.committed:
            if self.memory.operation != "write" or self.status != "succeeded" or self.phase != "complete":
                raise ValueError("a memory commit requires a successful completed write receipt")
            if self.effect == "not_committed":
                raise ValueError("a committed memory write contradicts a not_committed effect")
        if self.effect == "committed" and (self.status != "succeeded" or self.phase != "complete"):
            raise ValueError("a committed effect requires a successful completed receipt")
        if self.effect is not None and self.schema_version == "sg-events/1.0":
            raise ValueError("effect receipts require sg-events/1.1")
        if (self.object_namespace or self.extensions) and self.schema_version == "sg-events/1.0":
            raise ValueError("object_namespace and extensions require sg-events/1.1")
        if self.object_namespace is not None and self.object_id is None:
            raise ValueError("object_namespace qualifies object_id; no object_id recorded")
        if self.phase in {"request", "start"} and self.status not in {"requested", "started"}:
            raise ValueError("an unfinished operation cannot have a terminal status")
        if self.phase in {"complete", "instant"} and self.status in {"requested", "started"}:
            raise ValueError("a terminal record (completion or instant observation) cannot have an unfinished status")
        if self.source_action_index is not None and self.phase not in {"complete", "instant"}:
            raise ValueError("a pending request must not reveal its future completion index")
        if self.supersedes_event_id == self.event_id:
            raise ValueError("an event cannot correct itself")
        return self
