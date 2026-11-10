"""Group records without using future completions or wall-clock proximity."""
if __package__:
    from .normalization import digest
else:
    from normalization import digest


def family(event):
    if event.channel == "model":
        return "model"
    if event.channel == "tool":
        return "tool"
    if event.channel == "lifecycle":
        return "run"
    return event.channel


def build_actions(events):
    actions, assignments, gaps = [], {}, []
    active, known = {}, {}
    completed = 0
    for event in events:
        scope = (event.run_id, event.session_id, event.actor_id)
        group = family(event)
        key = (*scope, group, event.call_id) if event.call_id else None
        action = known.get(key) if key else None
        basis = "explicit_call_id" if key else "standalone_record"
        nested = False
        candidates = [a for a in active.values() if a["scope"] == scope and a["family"] == "tool"]
        if event.parent_call_id:
            parent = known.get((*scope, "tool", event.parent_call_id))
            if parent is not None:
                action, nested, basis = parent, True, "explicit_parent_call_id"
            else:
                gaps.append(f"{event.event_id}: parent call unavailable")
        elif event.call_id and (event.channel in {"memory", "resource", "policy"} or event.event_type == "handoff"):
            parent = known.get((*scope, "tool", event.call_id))
            if parent is not None:
                action, nested, basis = parent, True, "explicit_call_id"
        elif not key and (event.channel in {"memory", "resource", "policy"} or event.event_type == "handoff"):
            # Runtime service receipts often omit the outer tool ID. Keep the uncertainty visible.
            matches = [a for a in candidates if (event.operation and a["operation"] == event.operation)
                       or (event.tool_id and a["tool_id"] == event.tool_id)]
            if len(matches) == 1:
                action, nested, basis = matches[0], True, "single_open_operation_inference"
        if action is None and not key and event.phase in {"start", "complete"}:
            matches = [a for a in active.values() if a["scope"] == scope and a["family"] == group
                       and a["operation"] == event.operation]
            if len(matches) == 1 and not (event.phase == "start" and matches[0]["phase"] == "start"):
                action, basis = matches[0], "single_open_operation_inference"
            elif matches:
                gaps.append(f"{event.event_id}: ambiguous concurrent operations; no guessed match")
        if action is not None and action["completed_at_seq"] is not None and not nested:
            raise ValueError(f"{event.event_id}: call ID reused after completion; retries need distinct call IDs")
        if action is not None and not nested and event.operation and action["operation"] and event.operation != action["operation"]:
            raise ValueError(f"{event.event_id}: correlated operation mismatch")
        if action is not None and event.phase == "request":
            raise ValueError(f"{event.event_id}: repeated request for an existing call ID")
        if action is None:
            action = dict(id="action:" + digest([*scope, group, event.call_id or event.event_id]),
                          actor_id=event.actor_id, call_id=event.call_id, operation=event.operation,
                          tool_id=event.tool_id,
                          first_available_seq=event.available_seq, completed_at_seq=None,
                          completion_index=None, status="pending", event_ids=[],
                          grouping_basis=[], scope=scope, family=group, phase=event.phase,
                          counts_toward_clock=event.source_action_index is not None or group in {"tool", "memory", "resource", "message"})
            actions.append(action)
            active[action["id"]] = action
            if key:
                known[key] = action
            if event.phase == "complete" and event.source_action_index is None and group in {"tool", "model"}:
                gaps.append(f"{event.event_id}: completion has no observed request")
        if basis.endswith("inference"):
            gaps.append(f"{event.event_id}: grouped by unique open operation; no explicit correlation ID")
        action["event_ids"].append(event.event_id)
        action["grouping_basis"].append(basis)
        assignments[event.event_id] = action["id"]
        if not nested:
            action["phase"] = event.phase
            if event.phase in {"instant", "complete"}:
                action["completed_at_seq"] = event.available_seq
                action["status"] = event.status
                if action["counts_toward_clock"] and (event.source_action_index is not None or event.status != "unknown"):
                    completed += 1
                    action["completion_index"] = event.source_action_index or completed
                active.pop(action["id"], None)
    public = [{k: v for k, v in a.items() if k not in {"scope", "family", "phase"}} for a in actions]
    return dict(actions=public, event_actions=assignments, gaps=gaps,
                clock_basis="source_action_index" if events and all(e.source_action_index is not None for e in events)
                else "reconstructed_completion_order; not an authoritative distributed action clock")
