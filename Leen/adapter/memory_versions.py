"""Immutable observed memory versions; never substitute latest state for an old read."""
if __package__:
    from .normalization import digest
else:
    from normalization import digest


def track_memory(events):
    versions, reads, gaps = [], [], []
    by_resource, by_revision = {}, {}
    for event in events:
        memory = event.memory
        if memory is None:
            continue
        scope = (event.run_id, event.session_id, memory.resource_id)
        history = by_resource.setdefault(scope, [])
        if memory.operation == "write":
            if not memory.committed:
                continue
            revision = memory.version_id or "observed-write:" + digest([*scope, event.event_id])
            key = (*scope, revision)
            if key in by_revision:
                raise ValueError(f"{event.event_id}: immutable memory version reused by a different write")
            version = dict(id="memory-version:" + digest(key), resource_id=memory.resource_id,
                           session_id=event.session_id, version_id=revision,
                           version_basis="source_revision" if memory.version_id else "observed_write_id",
                           observed_version_number=len(history) + 1, backend_version_number=None,
                           previous_version_id=history[-1]["id"] if history else None,
                           content_hash=memory.content_hash, content=memory.content,
                           write_event_id=event.event_id, available_seq=event.available_seq,
                           evidence=event.evidence.model_dump())
            versions.append(version)
            history.append(version)
            by_revision[key] = version
        elif event.status == "succeeded":
            match = None
            basis = "unresolved"
            if memory.version_id:
                match = by_revision.get((*scope, memory.version_id))
                basis = "explicit_revision" if match else "unresolved"
                if match and memory.content_hash and match["content_hash"] and memory.content_hash != match["content_hash"]:
                    raise ValueError(f"{event.event_id}: memory read content conflicts with its revision")
            elif memory.content_hash:
                matches = [v for v in history if v["content_hash"] == memory.content_hash]
                if len(matches) == 1:
                    match, basis = matches[0], "unique_content_match"
            if not match:
                gaps.append(f"{event.event_id}: memory read revision unresolved; latest version not assumed")
            reads.append(dict(event_id=event.event_id, resource_id=memory.resource_id,
                              version_id=match["id"] if match else None, match_basis=basis,
                              available_seq=event.available_seq, evidence=event.evidence.model_dump()))
    return dict(versions=versions, reads=reads, gaps=gaps)
