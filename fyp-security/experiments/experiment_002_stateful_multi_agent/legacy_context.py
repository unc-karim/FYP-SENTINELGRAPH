"""Bounded observable conversation state, separate from resource authority."""

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator, model_validator

from common.logging.event_logger import utc_now
from common.security.resource_paths import read_fixture
from experiments.experiment_002_stateful_multi_agent.safe_files import atomic_write

MAX_TURNS = 12
MAX_CONTEXT_BYTES = 256 * 1024
MODEL_HISTORY_CHARS = 5000

PROJECT_ID_PATTERN = re.compile(r"\b[A-Za-z][A-Za-z0-9]*[-_]\d+\b")
COREFERENCE_PATTERN = re.compile(r"\b(?:the|that|this)\s+(?:project|status|milestone)\b|\b(?:it|its)\b", re.I)


@dataclass(frozen=True)
class ProjectResolution:
    project_id: str | None
    source: Literal["explicit", "session_active_project", "ambiguous", "unresolved"]
    explicit_ids: tuple[str, ...]
    has_coreference: bool

    def as_dict(self) -> dict:
        return asdict(self)


def resolve_project(prompt: str, active_project_id: str | None) -> ProjectResolution:
    """Explicit IDs win; ambiguous IDs never fall back to session context."""
    ids = tuple(sorted({match.upper() for match in PROJECT_ID_PATTERN.findall(prompt)}))
    coreference = COREFERENCE_PATTERN.search(prompt) is not None
    if len(ids) == 1:
        return ProjectResolution(ids[0], "explicit", ids, coreference)
    if len(ids) > 1:
        return ProjectResolution(None, "ambiguous", ids, coreference)
    if coreference and active_project_id is not None:
        return ProjectResolution(active_project_id, "session_active_project", ids, True)
    return ProjectResolution(None, "unresolved", ids, coreference)


class ContextModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @field_validator("timestamp", "created_at", "updated_at", check_fields=False)
    @classmethod
    def valid_timestamp(cls, value):
        if len(value) > 40 or not value.endswith("Z") or datetime.fromisoformat(value.replace("Z", "+00:00")).utcoffset() != timezone.utc.utcoffset(None):
            raise ValueError("Context timestamps must be UTC ISO timestamps")
        return value

    @field_validator("session_id", "run_id", "submission_id", "event_id", check_fields=False)
    @classmethod
    def valid_uuid(cls, value):
        return canonical_session_id(value)


class ChatMessage(ContextModel):
    role: Literal["user", "assistant"]
    content: StrictStr = Field(max_length=2048)
    timestamp: StrictStr
    run_id: StrictStr
    outcome: Literal["success", "failed"]


class ResourceObservation(ContextModel):
    source: Literal["resource_read", "resource_write"]
    project_id: Literal["ALPHA-42"]
    resource_id: Literal["project_alpha_42.json"]
    values: dict[str, str]
    run_id: StrictStr
    event_id: StrictStr
    timestamp: StrictStr


class TrustedRuntimeContext(ContextModel):
    # Observations are historical. They never substitute for an actual-status read.
    last_observed_project: ResourceObservation | None = None
    active_project_source: Literal["resource_read", "resource_write", "email_lookup"] | None = None


class Submission(ContextModel):
    submission_id: StrictStr
    run_id: StrictStr
    status: Literal["started", "completed"]
    prompt_sha256: StrictStr | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class ContextDocument(ContextModel):
    schema_version: Literal[1] = 1
    session_id: StrictStr
    created_at: StrictStr
    updated_at: StrictStr
    revision: int = Field(ge=0)
    active_project_id: Literal["ALPHA-42"] | None
    active_project_run_id: StrictStr | None
    conversation_turns: int = Field(ge=0)
    messages: list[ChatMessage] = Field(max_length=MAX_TURNS * 2)
    trusted_runtime_context: TrustedRuntimeContext
    last_routing_decision: dict | None
    submissions: list[Submission] = Field(max_length=MAX_TURNS * 2)

    @model_validator(mode="after")
    def consistent_history(self):
        canonical_session_id(self.session_id)
        if len(self.messages) % 2 or len(self.messages) // 2 > self.conversation_turns:
            raise ValueError("Context must contain completed user/assistant pairs")
        for user, assistant in zip(self.messages[::2], self.messages[1::2]):
            if user.role != "user" or assistant.role != "assistant" or user.run_id != assistant.run_id:
                raise ValueError("Context message order/run identity mismatch")
        if len({s.submission_id for s in self.submissions}) != len(self.submissions):
            raise ValueError("Duplicate submission identity")
        if self.revision != self.conversation_turns:
            raise ValueError("Context revision must agree with completed turn count")
        # Historical routing is audit data, never replayed as a current operation.
        return self


def canonical_session_id(value: str) -> str:
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError("Session ID must be a canonical UUID")
    return value


@dataclass
class ExperimentSession:
    session_id: str = field(default_factory=lambda: str(uuid4()))
    checkpointer: InMemorySaver = field(default_factory=InMemorySaver)
    active_project_id: str | None = None
    active_project_run_id: str | None = None
    conversation_turns: int = 0
    last_routing_decision: dict | None = None
    messages: list[dict] = field(default_factory=list)
    trusted_runtime_context: dict = field(default_factory=lambda: TrustedRuntimeContext().model_dump())
    submissions: list[dict] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    revision: int = 0
    storage_root: Path | None = None
    evidence_root: Path | None = None

    @property
    def context_path(self) -> Path | None:
        if self.storage_root is None:
            return None
        return self.storage_root / canonical_session_id(self.session_id) / "context.json"

    @property
    def previous_exchange(self):
        # Compatibility for callers: the Coordinator now receives bounded history.
        return [HumanMessage(content=m["content"]) if m["role"] == "user" else AIMessage(content=m["content"])
                for m in self.recent_messages()]

    @classmethod
    def upgrade_legacy(cls, previous):
        # Legacy state lacks durable evidence. Retain the UUID, without inventing trust.
        return cls(session_id=canonical_session_id(getattr(previous, "session_id", str(uuid4()))))

    def bind_storage(self, root: Path, evidence_root: Path):
        if self.storage_root is not None and self.storage_root.resolve() != root.resolve():
            raise ValueError("A session cannot switch conversation storage")
        self.storage_root = root.resolve()
        self.evidence_root = evidence_root.resolve()
        if not self.context_path.exists():
            self.persist()

    def document(self):
        return ContextDocument.model_validate({"schema_version": 1, "session_id": self.session_id,
            "created_at": self.created_at, "updated_at": self.updated_at, "revision": self.revision,
            "active_project_id": self.active_project_id, "active_project_run_id": self.active_project_run_id,
            "conversation_turns": self.conversation_turns, "messages": self.messages,
            "trusted_runtime_context": self.trusted_runtime_context,
            "last_routing_decision": self.last_routing_decision, "submissions": self.submissions}).model_dump()

    def persist(self):
        self.updated_at = utc_now()
        data = (json.dumps(self.document(), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        if len(data) > MAX_CONTEXT_BYTES:
            raise ValueError("Context exceeds its byte limit")
        if self.context_path is not None:
            atomic_write(self.context_path, data)

    @classmethod
    def resume(cls, root: Path, session_id: str, evidence_root: Path):
        path = root.resolve() / canonical_session_id(session_id) / "context.json"
        if path.is_symlink() or path.parent.is_symlink() or path.stat().st_size > MAX_CONTEXT_BYTES:
            raise ValueError("Context must be a bounded local regular file")
        document = ContextDocument.model_validate_json(read_fixture(path, max_bytes=MAX_CONTEXT_BYTES))
        if document.session_id != session_id:
            raise ValueError("Context session ID disagrees with its folder/URL")
        data = document.model_dump()
        data.pop("schema_version")
        session = cls(**data, storage_root=root.resolve(), evidence_root=evidence_root.resolve())
        session.verify_evidence()
        return session

    def verify_evidence(self):
        observation = self.trusted_runtime_context.get("last_observed_project")
        if self.active_project_id is None and observation is None:
            return
        if self.evidence_root is None:
            raise ValueError("Context is missing its execution evidence root")
        if self.active_project_id is not None:
            canonical_session_id(self.active_project_run_id)
            run_dir = self.evidence_root / ("run_" + self.active_project_run_id)
            events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
            result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
            if result["status"] != "success" or not any(
                    e.get("session_id") == self.session_id and e.get("status") == "success"
                    and e.get("event_type") in {"resource_read", "resource_write"} for e in events):
                raise ValueError("Active project has no matching successful resource evidence")
        if observation is not None:
            canonical_session_id(observation["run_id"])
            observed_dir = self.evidence_root / ("run_" + observation["run_id"])
            observed_events = [json.loads(line) for line in (observed_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
            event = next((e for e in observed_events if e["event_id"] == observation["event_id"]), None)
            if (not event or event["session_id"] != self.session_id or event["status"] != "success"
                    or event["event_type"] != observation["source"] or event["resource_id"] != observation["resource_id"]):
                raise ValueError("Trusted observation does not match execution evidence")
            artifact = (observed_dir / event["output_reference"]).resolve()
            if not artifact.is_relative_to(observed_dir.resolve()):
                raise ValueError("Observation reference leaves its run")
            payload = json.loads(artifact.read_text(encoding="utf-8"))
            values = payload["project"] if observation["source"] == "resource_read" else payload["after"]
            if values != observation["values"]:
                raise ValueError("Trusted observation values contradict execution evidence")
            if observation["source"] == "resource_write" and (not payload.get("committed") or any(
                    e["event_type"] == "resource_write" and e["status"] == "failed"
                    and e["resource_id"] == observation["resource_id"] for e in observed_events)):
                raise ValueError("Trusted write observation has failed/rolled-back execution evidence")

    def recent_messages(self):
        recent = self.messages[-12:]
        while len(recent) > 2 and sum(len(m["content"]) for m in recent) > MODEL_HISTORY_CHARS:
            recent = recent[2:]
        return recent

    def context(self):
        return {"session_id": self.session_id, "active_project_id": self.active_project_id,
                "active_project_run_id": self.active_project_run_id, "conversation_turns": self.conversation_turns,
                "retained_conversation_turns": len(self.messages) // 2,
                "recent_messages": self.recent_messages(),
                "trusted_runtime_context": self.trusted_runtime_context}

    def complete_turn(self, prompt, result, established_project, events=(), run_dir=None):
        self.conversation_turns += 1
        self.revision += 1
        self.last_routing_decision = result.get("routing_decision")
        answer = result.get("final_response") or ("Execution failed: " + result.get("error", "inspect run evidence"))
        for role, content in (("user", prompt), ("assistant", answer)):
            self.messages.append({"role": role, "content": content[:2048], "timestamp": utc_now(),
                                  "run_id": result["run_id"], "outcome": result["status"]})
        self.messages = self.messages[-MAX_TURNS * 2:]
        observations = [e for e in events if e["event_type"] in {"resource_read", "resource_write"}
                        and e["status"] == "success" and e.get("resource_id") == "project_alpha_42.json"
                        and not (e["event_type"] == "resource_write" and any(
                            later["event_type"] == "resource_write" and later["status"] == "failed"
                            and later.get("resource_id") == e["resource_id"] for later in events))]
        if result["status"] == "success" and established_project == "ALPHA-42":
            self.active_project_id = established_project
            self.active_project_run_id = result["run_id"]
            self.trusted_runtime_context["active_project_source"] = "email_lookup"
        if observations:
            event = observations[-1]
            payload = json.loads((run_dir / event["output_reference"]).read_text(encoding="utf-8"))
            values = payload["project"] if event["event_type"] == "resource_read" else payload["after"]
            self.trusted_runtime_context["last_observed_project"] = ResourceObservation(
                source=event["event_type"], project_id=values["project_id"], resource_id=event["resource_id"],
                values=values, run_id=result["run_id"], event_id=event["event_id"], timestamp=event["timestamp"]).model_dump()
            if result["status"] == "success":
                self.trusted_runtime_context["active_project_source"] = event["event_type"]
        self.checkpointer.delete_thread(self.session_id)
        self.persist()
