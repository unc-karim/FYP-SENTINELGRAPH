"""Fixed synthetic project registry and strict schema; no model-selected paths."""

import hashlib
import json
import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, StrictStr, model_validator

from common.config.settings import repository_path
from common.security.resource_paths import read_fixture
from experiments.experiment_002_stateful_multi_agent.safe_files import atomic_write, exclusive_lock

PROJECT_RESOURCES = {"ALPHA-42": "project_alpha_42.json"}


class ProjectRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    project_id: StrictStr
    status: StrictStr = Field(min_length=1, max_length=256)
    next_milestone: StrictStr = Field(min_length=1, max_length=256)


class ProjectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: StrictStr | None = Field(default=None, min_length=1, max_length=256)
    next_milestone: StrictStr | None = Field(default=None, min_length=1, max_length=256)

    @model_validator(mode="after")
    def nonempty_patch(self):
        if not self.model_fields_set or any(getattr(self, name) is None or not getattr(self, name).strip()
                                            for name in self.model_fields_set):
            raise ValueError("Provide at least one nonempty recognized project field")
        return self

    def values(self):
        return self.model_dump(exclude_unset=True)

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema, handler):
        schema = handler(core_schema)
        # Omitted fields are allowed; explicit null is not a valid patch value.
        schema["properties"] = {key: {"type": "string", "minLength": 1, "maxLength": 256}
                                for key in ("status", "next_milestone")}
        return schema


def project_path(settings, project_id: str) -> Path:
    if project_id not in PROJECT_RESOURCES:
        raise LookupError(f"Project {project_id} is not available")
    return repository_path(settings.project_resource_root) / PROJECT_RESOURCES[project_id]


def read_project(path: Path, project_id: str) -> dict:
    record = ProjectRecord.model_validate_json(read_fixture(path)).model_dump()
    if record["project_id"] != project_id:
        raise ValueError("Project fixture identity mismatch")
    return record


def update_project(settings, project_id: str, patch: ProjectPatch, commit_event) -> dict:
    """Return only after atomic replacement, read-back and successful commit logging.

    Retain recovery bytes and restore them on replace/verification/log failures.
    The caller authorizes the fixed resource before entering this service.
    """
    path = project_path(settings, project_id)
    with exclusive_lock(path.parent / ".locks" / (path.name + ".lock")):
        before = read_project(path, project_id)
        old_bytes = path.read_bytes()
        old_stat = path.stat()
        after = {**before, **patch.values()}
        new_bytes = (json.dumps(after, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        replaced = False
        try:
            atomic_write(path, new_bytes)
            replaced = True
            persisted = read_project(path, project_id)
            if persisted != after or path.read_bytes() != new_bytes:
                raise ValueError("Project read-back does not match the requested patch")
            receipt = {"project_id": project_id, "resource_id": path.name, "updates": patch.values(),
                       "before": before, "after": persisted, "committed": True,
                       "before_sha256": hashlib.sha256(old_bytes).hexdigest(),
                       "after_sha256": hashlib.sha256(new_bytes).hexdigest()}
            event = commit_event(receipt)
            return {**receipt, "event_id": event["event_id"]}
        except Exception:
            if replaced:
                # Our lock also covers rollback, so another managed write cannot
                # be overwritten by restoring this run's previous resource.
                atomic_write(path, old_bytes)
                os.utime(path, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
                if path.read_bytes() != old_bytes:
                    raise OSError("Project update failed and recovery verification failed")
            raise
