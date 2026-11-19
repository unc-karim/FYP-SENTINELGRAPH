"""Immutable observed memory versions; never substitute latest state for an old read."""
from event_normalization.normalization import digest


def track_memory(events):
    tracker = MemoryTracker()
    for event in events:
        tracker.add(event)
    return tracker.result()


class MemoryTracker:
    """Forward-only memory version tracking; ``result()`` after k events equals ``track_memory(events[:k])``.

    ``add`` returns the version or read record the event created (or None), so incremental consumers need not
    search for it. Version and read records are never modified after they are created.
    """

    def __init__(self):
        self.versions, self.reads, self.gaps = [], [], []
        self.by_resource, self.by_revision = {}, {}

    def add(self, event):
        memory = event.memory
        if memory is None:
            return None
        scope = (event.run_id, event.session_id, memory.resource_id)
        history = self.by_resource.setdefault(scope, [])
        if memory.operation == "write":
            if not memory.committed:
                return None
            revision = memory.version_id or "observed-write:" + digest([*scope, event.event_id])
            key = (*scope, revision)
            if key in self.by_revision:
                raise ValueError(f"{event.event_id}: immutable memory version reused by a different write")
            version = dict(id="memory-version:" + digest(key), resource_id=memory.resource_id,
                           session_id=event.session_id, version_id=revision,
                           version_basis="source_revision" if memory.version_id else "observed_write_id",
                           observed_version_number=len(history) + 1, backend_version_number=None,
                           previous_version_id=history[-1]["id"] if history else None,
                           content_hash=memory.content_hash, content=memory.content,
                           write_event_id=event.event_id, available_seq=event.available_seq,
                           evidence=event.evidence.model_dump())
            self.versions.append(version)
            history.append(version)
            self.by_revision[key] = version
            return version
        if event.status != "succeeded":
            return None
        match = None
        basis = "unresolved"
        if memory.version_id:
            match = self.by_revision.get((*scope, memory.version_id))
            basis = "explicit_revision" if match else "unresolved"
            if match and memory.content_hash and match["content_hash"] and memory.content_hash != match["content_hash"]:
                raise ValueError(f"{event.event_id}: memory read content conflicts with its revision")
        elif memory.content_hash:
            matches = [v for v in history if v["content_hash"] == memory.content_hash]
            if len(matches) == 1:
                match, basis = matches[0], "unique_content_match"
        if not match:
            self.gaps.append(f"{event.event_id}: memory read revision unresolved; latest version not assumed")
        read = dict(event_id=event.event_id, resource_id=memory.resource_id,
                    version_id=match["id"] if match else None, match_basis=basis,
                    available_seq=event.available_seq, evidence=event.evidence.model_dump())
        self.reads.append(read)
        return read

    def result(self):
        return dict(versions=list(self.versions), reads=list(self.reads), gaps=list(self.gaps))
