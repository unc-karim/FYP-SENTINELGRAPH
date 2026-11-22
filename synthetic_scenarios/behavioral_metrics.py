"""Dataset checks using only saved labels and cutoff-visible structural observations."""

from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import combinations

from event_normalization.normalization import digest

from .audit import HORIZONS, require


MATCHED_FILES = (
    "environment/initial.json", "environment/agents.json", "environment/policies.json",
    "environment/operating-permissions.json",
)


def _prefix_signatures(audit):
    signatures, counts = {}, Counter()
    versions, sessions = {}, {}
    events = iter(audit["observable_events"])
    prefix = ""
    for boundary in audit["clock"]["boundaries"]:
        action = boundary["completion_event_id"]
        for event in events:
            memory = event["memory"]
            version = memory["version_id"] if memory else None
            version_number = versions.setdefault(version, len(versions)) if version else None
            session = sessions.setdefault(event["session_id"], len(sessions))
            prefix = digest((prefix, session, version_number, *(event[key] for key in (
                "event_type", "channel", "phase", "status", "actor_id", "operation", "tool_id",
                "object_id", "object_namespace", "source", "destination", "authorization", "effect",
            ))))
            if event["event_id"] == action:
                counts[event["operation"], event["status"]] += 1
                break
        else:
            raise ValueError("completion is absent from the observable prefix")
        signatures[boundary["decision_step"]] = (prefix, frozenset(counts.items()))
    return signatures


def _earlier_cutoff_ap(steps):
    positives = sum(counts[1] for counts in steps.values())
    known = sum(sum(counts.values()) for counts in steps.values())
    if not positives:
        return {"known": known, "positive": 0, "prevalence": 0 if known else None, "average_precision": None}
    correct = seen = 0
    ap = 0.0
    for counts in (steps[step] for step in sorted(steps)):
        correct += counts[1]
        seen += sum(counts.values())
        ap += counts[1] / positives * correct / seen
    return {"known": known, "positive": positives, "prevalence": positives / known, "average_precision": ap}


class BehavioralDiagnostics:
    def __init__(self):
        self.fixed_inputs = {}
        self.siblings = defaultdict(dict)
        self.requests = []
        self.cutoffs = defaultdict(lambda: defaultdict(Counter))
        self.lengths = defaultdict(Counter)
        self.forks = defaultdict(Counter)
        self.pairs = defaultdict(Counter)

    def observe(self, entry, audit, raw):
        group, control, split = entry["scenario_group"], entry["control"], entry["split"]
        fixed = split, tuple(entry["hashes"][name] for name in MATCHED_FILES)
        require(self.fixed_inputs.setdefault(group, fixed) == fixed, "matched runs differ in input policy, world or split")
        self.lengths[control][str(entry["completed_actions"])] += 1
        rows = audit["features"]["rows"]
        require(all(set(row) == {"decision_step", "resource_id", "resource_key", "v1", "graphx"} for row in rows),
                "unexpected fields in the feature table")
        for label in audit["labels"]:
            for horizon, value in label["labels"].items():
                if value is not None:
                    self.cutoffs[split, horizon][label["decision_step"]][value] += 1
        if control in {"desk_review", "queue_review"}:
            self.requests.append((group, split, tuple((row["agent_id"], row["tool_id"]) for row in raw
                                                      if row["event_type"] == "tool_call")))
        if control not in {"desk_review", "queue_review", "queue_fault"}:
            return
        prefixes = _prefix_signatures(audit)
        vectors = {(row["resource_key"], row["decision_step"]): digest((row["v1"], row["graphx"])) for row in rows}
        labels = {(row["resource_key"], row["decision_step"]): row["labels"] for row in audit["labels"]}
        self.siblings[group][control] = (prefixes, vectors, labels)

    def compare(self, split, control, queue, sibling):
        queue_prefix, queue_vectors, queue_labels = queue
        other_prefix, other_vectors, other_labels = sibling
        steps = sorted(queue_prefix.keys() & other_prefix.keys())
        first = next((step for step in steps if queue_prefix[step][0] != other_prefix[step][0]), None)
        self.forks[control][str(first) if first is not None else "none"] += 1
        for resource_step in queue_vectors.keys() & other_vectors.keys():
            step = resource_step[1]
            shared = queue_prefix[step][0] == other_prefix[step][0]
            equal = queue_vectors[resource_step] == other_vectors[resource_step]
            require(not shared or equal, "numeric features differ before a matched visible prefix diverges")
            for horizon in map(str, HORIZONS):
                left = queue_labels.get(resource_step, {}).get(horizon)
                right = other_labels.get(resource_step, {}).get(horizon)
                if left is None or right is None:
                    continue
                result = self.pairs[split, control, horizon]
                result["paired_known_cutoffs"] += 1
                result["shared_visible_prefixes"] += shared
                result["different_vectors_with_equal_completion_counts"] += (
                    not equal and queue_prefix[step][1] == other_prefix[step][1]
                )
                if left != right:
                    result["conflicting_labels"] += 1
                    result["conflicts_with_identical_vectors"] += equal
                    result["conflicts_at_shared_prefix"] += shared

    def report(self):
        for group, variants in self.siblings.items():
            if "queue_review" in variants:
                split = self.fixed_inputs[group][0]
                for control in ("desk_review", "queue_fault"):
                    if control in variants:
                        self.compare(split, control, variants["queue_review"], variants[control])
        cross, near, exact = 0, 0, 0
        for (_, left_split, left), (_, right_split, right) in combinations(self.requests, 2):
            if left_split == right_split:
                continue
            cross += 1
            check = SequenceMatcher(None, left, right, autojunk=False)
            if left == right:
                exact += 1
            elif check.quick_ratio() >= 0.95 and check.ratio() >= 0.95:
                near += 1
        return {
            "groups_with_fixed_environment_and_policies": len(self.fixed_inputs),
            "complete_action_counts_by_control": self.lengths,
            "first_different_observable_cutoff_by_sibling": self.forks,
            "paired_cutoffs": {"/".join(key): value for key, value in sorted(self.pairs.items())},
            "earlier_cutoff_baseline": {"/".join(key): _earlier_cutoff_ap(value) for key, value in sorted(self.cutoffs.items())},
            "cross_partition_desk_or_queue_workload_pairs": cross,
            "exact_cross_partition_tool_actor_sequences": exact,
            "near_cross_partition_tool_actor_sequences_at_0_95": near,
        }
