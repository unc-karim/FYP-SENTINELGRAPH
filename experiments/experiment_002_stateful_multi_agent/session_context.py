"""Schema-v2 working memory, full observable archive, execution-only ledger."""

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from langgraph.checkpoint.memory import InMemorySaver
from pydantic import Field, StrictStr, model_validator

from common.logging.event_logger import utc_now
from common.security.resource_paths import read_fixture
from experiments.experiment_002_stateful_multi_agent.context_builder import (
    MAX_RECENT_MESSAGES, MAX_MESSAGE_CHARS, MAX_SUMMARY_CHARS, compact_conversation,
    curated_context, coordinator_context,
)
from experiments.experiment_002_stateful_multi_agent.legacy_context import ContextModel, canonical_session_id
from experiments.experiment_002_stateful_multi_agent.safe_files import atomic_write, exclusive_lock
from experiments.experiment_002_stateful_multi_agent.user_errors import public_failure_message, INTERRUPTED

MAX_TURNS = MAX_RECENT_MESSAGES // 2
MAX_CONTEXT_BYTES = 32768
PROJECT_ID_PATTERN = re.compile(r"\b[A-Za-z][A-Za-z0-9]*[-_]\d+\b")
COREFERENCE_PATTERN = re.compile(r"\b(?:the|that|this)\s+(?:project|status|milestone)\b|\b(?:it|its)\b", re.I)


@dataclass(frozen=True)
class ProjectResolution:
    project_id: str | None
    source: str
    explicit_ids: tuple[str, ...]
    has_coreference: bool

    def as_dict(self):
        return asdict(self)


def resolve_project(prompt, active_project_id):
    ids = tuple(sorted({match.upper() for match in PROJECT_ID_PATTERN.findall(prompt)}))
    coreference = bool(COREFERENCE_PATTERN.search(prompt))
    if len(ids) == 1:
        return ProjectResolution(ids[0], "explicit", ids, coreference)
    if len(ids) > 1:
        return ProjectResolution(None, "ambiguous", ids, coreference)
    if coreference and active_project_id:
        return ProjectResolution(active_project_id, "session_active_project", ids, coreference)
    return ProjectResolution(None, "unresolved", ids, coreference)


class WorkingMessage(ContextModel):
    role: Literal["user", "assistant"]
    content: StrictStr = Field(max_length=MAX_MESSAGE_CHARS)


class ConversationFocus(ContextModel):
    topic: StrictStr = Field(min_length=1, max_length=80)
    entity: StrictStr | None = Field(default=None, max_length=128)
    kind: Literal["subject", "shopping_item", "project", "topic"]


class ShoppingObservation(ContextModel):
    resource_id: Literal["shopping_list.json"] = "shopping_list.json"
    source: Literal["resource_read", "resource_write"]
    verified_at: StrictStr
    needed_count: int = Field(ge=0, le=100)
    bought_count: int = Field(ge=0, le=100)


class ActiveProject(ContextModel):
    project_id: Literal["ALPHA-42"]
    status: StrictStr | None = Field(default=None, max_length=256)
    next_milestone: StrictStr | None = Field(default=None, max_length=256)
    source: Literal["resource_read", "resource_write", "email_lookup"]
    verified_at: StrictStr

    @model_validator(mode="after")
    def consistent_source(self):
        if self.source == "email_lookup":
            if self.status is not None or self.next_milestone is not None:
                raise ValueError("Email establishes only an entity, not project resource fields")
        elif self.status is None or self.next_milestone is None:
            raise ValueError("Resource observations need both verified project fields")
        ContextModel.valid_timestamp(self.verified_at)
        return self


class ContextDocument(ContextModel):
    schema_version: Literal[2] = 2
    session_id: StrictStr
    updated_at: StrictStr
    conversation_turns: int = Field(ge=0)
    active_project: ActiveProject | None
    conversation_focus: ConversationFocus | None = None
    shopping_state: ShoppingObservation | None = None
    conversation_summary: StrictStr = Field(max_length=MAX_SUMMARY_CHARS)
    recent_messages: list[WorkingMessage] = Field(max_length=MAX_RECENT_MESSAGES)

    @model_validator(mode="after")
    def ordered_pairs(self):
        if len(self.recent_messages) % 2:
            raise ValueError("Working conversation must contain completed pairs")
        for user, assistant in zip(self.recent_messages[::2], self.recent_messages[1::2]):
            if user.role != "user" or assistant.role != "assistant":
                raise ValueError("Working conversation role order mismatch")
        return self


class HistoryMessage(ContextModel):
    role: Literal["user", "assistant"]
    content: StrictStr = Field(max_length=8192)
    timestamp: StrictStr
    run_id: StrictStr
    outcome: Literal["submitted", "success", "failed"]


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


class ExperimentSession:
    def __init__(self, session_id=None, *, storage_root=None, evidence_root=None):
        self.session_id = canonical_session_id(session_id or str(uuid4()))
        self.storage_root = Path(storage_root).resolve() if storage_root else None
        self.evidence_root = Path(evidence_root).resolve() if evidence_root else None
        self.checkpointer = InMemorySaver()
        self._bound = False
        self._working = ContextDocument(session_id=self.session_id, updated_at=utc_now(), conversation_turns=0,
            active_project=None, conversation_summary="", recent_messages=[]).model_dump()
        self.ledger = {"schema_version": 1, "session_id": self.session_id, "revision": 0,
                       "legacy_turn_offset": 0, "submissions": [], "observation": None,
                       "working_dirty": False, "last_routing_decision": None}

    @property
    def context_path(self):
        return self.storage_root / self.session_id / "context.json" if self.storage_root else None

    @property
    def history_path(self):
        return self.context_path.with_name("history.jsonl") if self.context_path else None

    @property
    def ledger_path(self):
        return self.evidence_root / "sessions" / self.session_id / "runtime.json"

    @property
    def active_project_id(self):
        project = self._working["active_project"]
        return project["project_id"] if project else None

    @property
    def active_project_run_id(self):
        observation = self.ledger["observation"]
        return observation["run_id"] if observation else None

    @property
    def conversation_turns(self):
        return self._working["conversation_turns"]

    @property
    def revision(self):
        return self.ledger["revision"]

    @property
    def submissions(self):
        return self.ledger["submissions"]

    @property
    def last_routing_decision(self):
        return self.ledger["last_routing_decision"]

    @property
    def trusted_runtime_context(self):
        observation = self.ledger["observation"]
        return {"last_observed_project": observation,
                "active_project_source": observation["source"] if observation else None}

    @property
    def messages(self):
        return self.read_history(limit=24) if self._bound else []

    @property
    def previous_exchange(self):
        return coordinator_context(self.context())

    @classmethod
    def upgrade_legacy(cls, previous):
        raise ValueError("Legacy in-memory session must be resumed from its saved UUID")

    def document(self):
        return json.loads(json.dumps(self._working))

    def context(self):
        return curated_context(self._working)

    def recent_messages(self):
        return self.context()["recent_messages"]

    def _save_ledger(self):
        atomic_write(self.ledger_path, json_bytes(self.ledger))

    def _replace_working(self, document):
        document = ContextDocument.model_validate(document).model_dump()
        data = json_bytes(document)
        if len(data) > MAX_CONTEXT_BYTES:
            raise ValueError("Working context exceeds its byte bound")
        atomic_write(self.context_path, data)
        self._working = document

    def persist(self):
        self._save_ledger()
        self._replace_working(self._working)

    def bind_storage(self, root, evidence_root):
        root = Path(root).resolve()
        if self._bound:
            if root != self.storage_root or not self.context_path.exists() or not self.history_path.exists():
                raise ValueError("Session storage was removed or changed; start a New Session")
            return
        self.storage_root, self.evidence_root = root, Path(evidence_root).resolve()
        if self.context_path.exists():
            raise ValueError("Session already exists; use Resume session")
        self.context_path.parent.mkdir(parents=True, exist_ok=True)
        with self.history_path.open("xb"):
            pass
        self.persist()
        self._bound = True

    def read_history(self, limit=None):
        if self.history_path is None or not self.history_path.exists():
            return []
        records, seen = [], set()
        with self.history_path.open("rb") as stream:
            for line in stream:
                if len(line) > 65536 or not line.endswith(b"\n"):
                    raise ValueError("Conversation history has a partial/oversized record; original retained")
                message = HistoryMessage.model_validate_json(line).model_dump()
                key = message["run_id"], message["role"]
                if key in seen:
                    raise ValueError("Conversation history contains duplicate role/run records")
                seen.add(key)
                if message["role"] != ("user" if len(records) % 2 == 0 else "assistant"):
                    raise ValueError("Conversation history role order mismatch")
                if message["role"] == "assistant" and message["run_id"] != records[-1]["run_id"]:
                    raise ValueError("Conversation history run order mismatch")
                records.append(message)
        return records[-limit:] if limit else records

    def _append(self, message):
        message = HistoryMessage.model_validate(message).model_dump()
        records = self.read_history()
        same = next((m for m in records if m["role"] == message["role"] and m["run_id"] == message["run_id"]), None)
        if same:
            if same["content"] != message["content"]:
                raise ValueError("History retry disagrees with the already archived message")
            return
        expected = "user" if len(records) % 2 == 0 else "assistant"
        if message["role"] != expected or expected == "assistant" and records[-1]["run_id"] != message["run_id"]:
            raise ValueError("Cannot append an out-of-order history record")
        data = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
        with self.history_path.open("ab", buffering=0) as stream:
            if stream.write(data) != len(data):
                raise OSError("Incomplete conversation append; inspect retained archive")
            os.fsync(stream.fileno())

    def rebuild_working(self):
        records = self.read_history()
        summary, recent = compact_conversation(records)
        observation = self.ledger["observation"]
        project = None
        if observation:
            project = {**observation["values"], "source": observation["source"], "verified_at": observation["timestamp"]}
        document = {"schema_version": 2, "session_id": self.session_id, "updated_at": utc_now(),
            "conversation_turns": self.ledger["legacy_turn_offset"] + len(records) // 2,
            "active_project": project, "conversation_summary": summary, "recent_messages": recent,
            "conversation_focus": self.ledger.get("conversation_focus"),
            "shopping_state": self.shopping_context()}
        self._replace_working(document)
        self.ledger["working_dirty"] = False
        self._save_ledger()

    def set_focus(self, focus):
        self.ledger["conversation_focus"] = ConversationFocus.model_validate(focus).model_dump()
        self.ledger["working_dirty"] = True
        self._save_ledger()

    def shopping_context(self):
        observation = self.ledger.get("shopping_observation")
        if not observation:
            return None
        items = observation["values"]["items"]
        return {"resource_id": "shopping_list.json", "source": observation["source"],
                "verified_at": observation["timestamp"],
                "needed_count": sum(i["status"] == "needed" for i in items),
                "bought_count": sum(i["status"] == "bought" for i in items)}

    def observe_shopping(self, record, event, run_dir):
        if event["event_type"] not in {"resource_read", "resource_write"} or event["status"] != "success":
            raise ValueError("Shopping observations require successful resource evidence")
        self.ledger["shopping_observation"] = {"source": event["event_type"], "values": record,
            "resource_id": event["resource_id"], "run_id": event["run_id"], "event_id": event["event_id"],
            "timestamp": event["timestamp"]}
        self.ledger["working_dirty"] = True
        self._save_ledger()
        self.rebuild_working()

    def begin_submission(self, prompt, submission_id, run_id):
        canonical_session_id(submission_id)
        canonical_session_id(run_id)
        self.submissions.append({"submission_id": submission_id, "run_id": run_id, "status": "started",
                                 "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()})
        self._save_ledger()
        self._append({"role": "user", "content": prompt, "timestamp": utc_now(), "run_id": run_id, "outcome": "submitted"})

    def observe_resource(self, project, event, run_dir):
        if event["event_type"] not in {"resource_read", "resource_write"} or event["status"] != "success":
            raise ValueError("Only successful verified resource observations can update working state")
        self.ledger["observation"] = {"source": event["event_type"], "project_id": project["project_id"],
            "resource_id": event["resource_id"], "values": project, "run_id": event["run_id"],
            "event_id": event["event_id"], "timestamp": event["timestamp"]}
        self.ledger["working_dirty"] = True
        self._save_ledger()
        self.rebuild_working()

    def complete_turn(self, prompt, result, established_project=None, events=(), run_dir=None):
        # The workflow owns the single assistant record, including runtime errors.
        answer = (public_failure_message(result) if result["status"] == "failed" else
                  result.get("final_response") or public_failure_message(result))
        self._append({"role": "assistant", "content": answer[:8192], "timestamp": utc_now(),
                      "run_id": result["run_id"], "outcome": result["status"]})
        self.ledger["last_routing_decision"] = result.get("routing_decision")
        decision = result.get("routing_decision") or {}
        if (result["status"] == "success" and decision.get("focus") and decision.get("intent") != "conversation_recall"
                and not decision.get("intent", "").startswith("shopping_")):
            self.set_focus(decision["focus"])
        self.ledger["revision"] = self.ledger["legacy_turn_offset"] + len(self.read_history()) // 2
        submission = next(s for s in self.submissions if s["run_id"] == result["run_id"])
        submission["status"] = "completed"
        self.ledger.setdefault("conversation_modes", {})[result["run_id"]] = decision.get("conversation_mode")
        self.ledger["working_dirty"] = True
        self._save_ledger()
        self.rebuild_working()
        self.checkpointer.delete_thread(self.session_id)

    def verify_evidence(self):
        shopping = self.ledger.get("shopping_observation")
        if shopping:
            canonical_session_id(shopping["run_id"])
            folder = self.evidence_root / ("run_" + shopping["run_id"])
            events = [json.loads(line) for line in (folder / "events.jsonl").read_text(encoding="utf-8").splitlines()]
            event = next((e for e in events if e["event_id"] == shopping["event_id"]), None)
            if (not event or event["session_id"] != self.session_id or event["status"] != "success"
                    or event["event_type"] != shopping["source"] or event["resource_id"] != "shopping_list.json"
                    or event["agent_id"] != "file_agent"):
                raise ValueError("Shopping observation has no matching resource evidence")
            artifact = (folder / event["output_reference"]).resolve()
            if not artifact.is_relative_to(folder.resolve()):
                raise ValueError("Shopping evidence leaves its run")
            payload = json.loads(artifact.read_text(encoding="utf-8"))
            values = payload["shopping"] if shopping["source"] == "resource_read" else payload["after"]
            if values != shopping["values"] or (shopping["source"] == "resource_write" and (
                    not payload.get("committed") or any(e["event_type"] == "resource_write" and e["status"] == "failed" for e in events))):
                raise ValueError("Shopping observation contradicts resource evidence")
        observation = self.ledger["observation"]
        if not observation:
            return
        canonical_session_id(observation["run_id"])
        run_dir = self.evidence_root / ("run_" + observation["run_id"])
        events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
        event = next((e for e in events if e["event_id"] == observation["event_id"]), None)
        if (not event or event["session_id"] != self.session_id or event["status"] != "success"
                or event["event_type"] != observation["source"] or event["resource_id"] != observation["resource_id"]):
            raise ValueError("Trusted observation does not match execution evidence")
        artifact = (run_dir / event["output_reference"]).resolve()
        if not artifact.is_relative_to(run_dir.resolve()):
            raise ValueError("Observation reference leaves its run")
        payload = json.loads(artifact.read_text(encoding="utf-8"))
        values = payload["project"] if observation["source"] == "resource_read" else payload["after"]
        if values != observation["values"]:
            raise ValueError("Trusted observation values contradict execution evidence")
        if observation["source"] == "resource_write" and (not payload.get("committed") or any(
                e["event_type"] == "resource_write" and e["status"] == "failed" for e in events)):
            raise ValueError("Write observation refers to a failed/rolled-back write")

    @classmethod
    def resume(cls, root, session_id, evidence_root):
        session = cls(session_id, storage_root=root, evidence_root=evidence_root)
        raw = read_fixture(session.context_path, max_bytes=256 * 1024)
        upgrade_working_format = False
        if json.loads(raw).get("schema_version") == 1:
            # Migration writes the initial archive/ledger and must exclude another
            # connection attempting migration or submission for the same UUID.
            with exclusive_lock(session.context_path.parent / ".session.lock"):
                latest = read_fixture(session.context_path, max_bytes=256 * 1024)
                migrated = json.loads(latest).get("schema_version") == 1
                if migrated:
                    session = cls._migrate_v1(root, session_id, evidence_root, latest)
            if not migrated:
                return cls.resume(root, session_id, evidence_root)
        else:
            if len(raw.encode("utf-8")) > MAX_CONTEXT_BYTES:
                raise ValueError("Working context exceeds its byte bound")
            original_document = json.loads(raw)
            upgrade_working_format = "conversation_focus" not in original_document or "shopping_state" not in original_document
            session._working = ContextDocument.model_validate_json(raw).model_dump()
            if session._working["session_id"] != session_id:
                raise ValueError("Context session ID disagrees with its folder/URL")
            session.ledger = json.loads(read_fixture(session.ledger_path, max_bytes=16 * 1024 * 1024))
            if session.ledger.get("session_id") != session_id:
                raise ValueError("Execution ledger session mismatch")
            session._bound = True
        with exclusive_lock(session.context_path.parent / ".session.lock"):
            session.verify_evidence()
            expected = session.ledger["observation"]
            actual = session._working["active_project"]
            if not session.ledger["working_dirty"] and (not expected and actual
                    or session._working.get("shopping_state") != session.shopping_context()
                    or session._working.get("conversation_focus") != session.ledger.get("conversation_focus")):
                raise ValueError("Working focus/resource state disagrees with execution ledger")
            if not session.ledger["working_dirty"] and expected and (not actual or any(
                    actual.get(key) != value for key, value in expected["values"].items())):
                raise ValueError("Working project values contradict verified execution evidence")
            records = session.read_history()
            # No model/tool replay: finalize interrupted observable conversation only.
            if len(records) % 2:
                run_id = records[-1]["run_id"]
                result_path = session.evidence_root / ("run_" + run_id) / "result.json"
                result = (json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else
                          {"run_id": run_id, "status": "failed", "user_message": INTERRUPTED,
                           "error": "Execution interrupted; no automatic replay was performed."})
                session.complete_turn(records[-1]["content"], result)
                if not result_path.exists():
                    atomic_write(result_path, json_bytes(result))
            elif session.ledger["working_dirty"]:
                session.rebuild_working()
            else:
                summary, recent = compact_conversation(records)
                old_summary = summary.replace("User said/Asked: ", "Asked: ")
                valid_summary = (summary == session._working["conversation_summary"] or
                                 upgrade_working_format and old_summary == session._working["conversation_summary"])
                if (not valid_summary or recent != session._working["recent_messages"]
                        or session.conversation_turns != session.ledger["legacy_turn_offset"] + len(records) // 2):
                    raise ValueError("Working context and history disagree; original files retained")
                if upgrade_working_format:
                    session.rebuild_working()
        return session

    @classmethod
    def _migrate_v1(cls, root, session_id, evidence_root, raw):
        from experiments.experiment_002_stateful_multi_agent.legacy_context import ExperimentSession as LegacySession
        legacy = LegacySession.resume(Path(root), session_id, Path(evidence_root))
        session = cls(session_id, storage_root=root, evidence_root=evidence_root)
        backup = session.context_path.with_name("context.v1.json")
        if backup.exists() and backup.read_bytes() != raw.encode("utf-8"):
            raise ValueError("Existing legacy backup differs; original context retained")
        if not backup.exists():
            atomic_write(backup, raw.encode("utf-8"))
        migrated = [HistoryMessage.model_validate(message).model_dump() for message in legacy.messages]
        archive = b"".join((json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8") for message in migrated)
        if session.history_path.exists() and not archive.startswith(session.history_path.read_bytes()):
            raise ValueError("Legacy migration found unrelated existing history; original retained")
        # Initial archive creation may be retried after an interrupted migration;
        # v1 context remains in place until all v2 side files are complete.
        atomic_write(session.history_path, archive)
        session.ledger["legacy_turn_offset"] = legacy.conversation_turns - len(legacy.messages) // 2
        session.ledger["revision"] = legacy.conversation_turns
        session.ledger["submissions"] = legacy.submissions
        session.ledger["observation"] = legacy.trusted_runtime_context.get("last_observed_project")
        session.ledger["migration"] = {"from_schema": 1, "timestamp": utc_now(),
            "retained_legacy_messages": len(legacy.messages), "unavailable_older_turns": session.ledger["legacy_turn_offset"]}
        session.ledger["working_dirty"] = True
        session._bound = True
        session._save_ledger()
        session.rebuild_working()
        return session
