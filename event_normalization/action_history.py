"""Group records without using future completions or wall-clock proximity.

Clock semantics (the forecasting decision clock is built on these; see ``integration/CLOCK.md``):

- ``available_seq``: observation ordinal; selects what a prefix contains. Never a completion count.
- ``source_action_index``: the source's own action clock (Layer-1 ``action_index``); only on terminal records.
- ``completion_index``: position of a logical action among the *completed clock actions* of its run. It is
  the source action index when the source records one, otherwise the ordinal of the completion in
  availability order. A run never mixes the two bases.
- A clock action counts once, at its own terminal record (completion or instant observation, never a nested
  receipt), when that record is either source-indexed (the source asserts a completed action at that index)
  or carries a resolved outcome (succeeded, failed, denied, not_found). A request or start without a visible
  completion is pending and never counts; a blocked operation is resolved (denied) and counts; an unindexed
  terminal record with an unknown outcome (a transcript message, an observation) carries no evidence that an
  operation completed and does not count.
"""
from event_normalization.normalization import digest

RESOLVED = frozenset({'succeeded', 'failed', 'denied', 'not_found'})


def family(event):
    if event.channel == "model":
        return "model"
    if event.channel == "tool":
        return "tool"
    if event.channel == "lifecycle":
        return "run"
    return event.channel


def build_actions(events):
    tracker = ActionTracker()
    for event in events:
        tracker.add(event)
    return tracker.result()


class ActionTracker:
    """Forward-only action grouping: ``add`` one event at a time, in availability order.

    ``result()`` after k events equals ``build_actions(events[:k])``; nothing an event adds depends on a later one.
    ``changed`` names the action the last ``add`` created or updated (incremental consumers copy only that one).
    """

    def __init__(self):
        self.actions, self.assignments, self.gaps = [], {}, []
        self.active, self.known = {}, {}
        self.completed = 0
        self.bases = set()  # completion-index bases seen: 'source' / 'reconstructed'
        self.all_indexed = True
        self.events = 0
        self.changed = None

    def add(self, event):
        actions, assignments, gaps, active, known = self.actions, self.assignments, self.gaps, self.active, self.known
        self.events += 1
        self.all_indexed = self.all_indexed and event.source_action_index is not None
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
                          completion_index=None, status="pending", effect=None, event_ids=[],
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
        # Effect receipts of the action's records (nested receipts included): committed wins over not_committed.
        if event.effect == "committed" or (event.effect == "not_committed" and action["effect"] is None):
            action["effect"] = event.effect
        if not nested:
            action["phase"] = event.phase
            if event.phase in {"instant", "complete"}:
                action["completed_at_seq"] = event.available_seq
                action["status"] = event.status
                if action["counts_toward_clock"] and (event.source_action_index is not None or event.status in RESOLVED):
                    basis_kind = "source" if event.source_action_index is not None else "reconstructed"
                    self.bases.add(basis_kind)
                    if len(self.bases) > 1:
                        raise ValueError(f"{event.event_id}: mixed source-recorded and reconstructed completion "
                                         "indices in one run; normalize the clocks separately")
                    self.completed += 1
                    action["completion_index"] = event.source_action_index or self.completed
                active.pop(action["id"], None)
        self.changed = action

    @staticmethod
    def public(action):
        return {k: v for k, v in action.items() if k not in {"scope", "family", "phase"}}

    def result(self):
        public = [self.public(a) for a in self.actions]
        return dict(actions=public, event_actions=dict(self.assignments), gaps=list(self.gaps),
                    clock_basis=self.clock_basis())

    def clock_basis(self):
        return ("source_action_index" if self.events and self.all_indexed
                else "reconstructed_completion_order; not an authoritative distributed action clock")
