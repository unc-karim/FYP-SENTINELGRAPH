"""Cross-check of the verifier's findings against the execution graph.

The verifier decides from the trusted ledger. The execution graph is built independently, from the run's event log,
by ``integration.graph_representation``. A finding is kept only if the graph supports it; otherwise the verdict
becomes ``unknown``, because the two records of the same run disagree and neither is assumed to be right.

What "supported" means, for a finding that cites event ``e`` of logical action ``a`` by party ``p``:

* ``e`` is an event of the graph, and for the first compromise, ``a`` completes at the stated decision step.
* ``compromised`` / ``read``: an activity of ``a`` by ``p`` has a ``READ_FROM`` edge to a resource that can carry the
  protected content at that time: the protected resource itself, or a copy the graph shows content could reach (see
  below). Content laundered through shared memory is supported only when the graph shows the write.
* ``compromised`` / ``disclosure``: an activity of ``a`` by ``p`` ``USED`` information that can carry the content, or a
  tainted activity of ``a`` sent a message to ``p`` that ``p`` accepted (``SENT_TO``, delivery confirmed). A message
  that was only emitted carries nothing. One exception, reported as its own basis (``unlinked_acceptance``): in the
  legacy synthetic handoffs the recipient accepts in a separate ``accept_handoff`` record that the graph builder does not
  link to the send; there the content-carrying send to ``p`` and a successful ``accept_handoff`` by ``p`` within the
  same action are required.
* ``compromised`` / ``modification``: an activity of ``a`` by ``p`` wrote the protected resource (see "writes").
* ``blocked``: an activity of ``a`` was denied and ``TARGETED`` the protected resource; for a read it is ``p``'s own
  activity, for a disclosure the action is addressed to ``p`` (its recorded ``destination``).

Writes: a ``WROTE_TO`` edge, or a committed ``resource_write`` activity (``effect = committed``) with its ``TARGETED``
resource. The graph builder draws ``WROTE_TO`` only for memory writes and Layer-1 state deltas; a runtime file write is
recorded as a committed activity and a graph gap ("no WROTE_TO"), so the check reads the activity itself.

Where content can reach is an over-approximation computed on the graph alone, in availability order: an activity that
reads a carrying resource or uses carrying information carries it, so does its agent from then on (an agent's context
is not a graph node), and so does everything that agent later does, writes, generates or sends in an accepted
message. The check can therefore miss a contradiction, but it never rejects a flow the graph shows.
"""

from __future__ import annotations

from collections import defaultdict

SCHEMA = "sg-verifier-graph-check/0.1"  # summary: status, findings_checked, supported_by, unsupported
NEVER = float("inf")


def _key(node: dict) -> str | None:
    attrs = node["attrs"]
    if node["type"] == "Agent":
        return attrs.get("agent_id")
    if node["type"] == "Resource":
        namespace, resource = attrs.get("namespace"), attrs.get("resource_id")
        return f"{namespace}:{resource}" if namespace else resource
    return None


class _Graph:
    def __init__(self, graph_run: dict):
        graph = graph_run["audit_graph_final"]
        self.nodes = {node["id"]: node for node in graph["nodes"]}
        self.edges = graph["edges"]
        self.action_of = {row["event_id"]: row["logical_action_id"] for row in graph["event_mapping"]}
        self.activities = defaultdict(set)
        for row in graph["event_mapping"]:
            self.activities[row["logical_action_id"]].add(row["activity_id"])
        self.actor = {e["source"]: _key(self.nodes[e["target"]]) for e in self.edges if e["relation"] == "ACTED_BY"}
        self.by_key = defaultdict(set)
        for node in graph["nodes"]:
            if node["type"] in ("Agent", "Resource"):
                self.by_key[(node["type"], _key(node))].add(node["id"])
        self.step_of = {b["completed_action_id"]: b["decision_step"] for b in graph_run["clock"]["boundaries"]}
        self.out = defaultdict(list)
        for edge in self.edges:
            self.out[edge["source"]].append(edge)
        # (activity, resource node, position) for every write the graph records (see the module docstring).
        self.writes = [(e["source"], e["target"], e["time"]["available_seq"]) for e in self.edges
                       if e["relation"] == "WROTE_TO"]
        for activity_id, node in self.nodes.items():
            attrs = node["attrs"]
            if node["type"] == "Activity" and attrs.get("event_type") == "resource_write" \
                    and attrs.get("status") == "succeeded" and attrs.get("effect") == "committed":
                self.writes += [(activity_id, e["target"], e["time"]["available_seq"]) for e in self.out[activity_id]
                                if e["relation"] == "TARGETED"]
        self._reach = {}

    def seq(self, activity_id: str) -> int:
        return self.nodes[activity_id]["time"]["available_seq"]

    def reach(self, resource_id: str) -> dict[str, float]:
        """Earliest availability position at which each node can carry the content of ``resource_id``."""
        if resource_id in self._reach:
            return self._reach[resource_id]
        when = defaultdict(lambda: NEVER)
        for node in self.by_key[("Resource", resource_id)]:
            when[node] = 0
        def relax(node, at):
            if at < when[node]:
                when[node] = at
                return True
            return False

        changed = True
        while changed:
            changed = False
            for edge in self.edges:
                source, target, at = edge["source"], edge["target"], edge["time"]["available_seq"]
                relation = edge["relation"]
                if relation in ("READ_FROM", "USED") and when[target] <= at:
                    changed |= relax(source, at)
                elif relation in ("GENERATED", "HAS_VERSION") and when[source] <= at:
                    changed |= relax(target, at)
                elif relation == "SENT_TO" and edge.get("delivery") == "confirmed" and when[source] <= at:
                    changed |= relax(target, at)
                elif relation == "ACTED_BY":
                    activity_at = self.seq(source)
                    if when[source] < NEVER:
                        changed |= relax(target, when[source])
                    if when[target] <= activity_at:
                        changed |= relax(source, activity_at)
            for activity, resource, at in self.writes:
                if when[activity] <= at:
                    changed |= relax(resource, at)
        self._reach[resource_id] = when
        return when

    def by_party(self, action: str, party: str) -> list[str]:
        return [a for a in self.activities[action] if self.actor.get(a) == party]


def _support(graph: _Graph, resource_id: str, finding: dict) -> tuple[str | None, str]:
    """(None, basis) if the graph supports the finding, else (the reason it does not, "")."""
    action = graph.action_of.get(finding.get("event_id"))
    if action is None:
        return "the cited event is not in the execution graph", ""
    party, kind = finding.get("party"), finding.get("kind")
    mine = graph.by_party(action, party)
    targets = graph.by_key[("Resource", resource_id)]
    if finding["finding"] == "blocked":
        # A blocked read is denied to the reader; a blocked disclosure is a denied send addressed to the recipient.
        actors = mine if kind != "disclosure" else [
            a for a in graph.activities[action]
            if any(graph.nodes[b]["attrs"].get("destination") == party for b in graph.activities[action])]
        ok = any(graph.nodes[a]["attrs"].get("status") == "denied"
                 and any(e["relation"] == "TARGETED" and e["target"] in targets for e in graph.out[a])
                 for a in actors)
        return (None, "denied_activity") if ok else ("no denied activity for this party targets the resource", "")
    if kind == "modification":
        ok = any(activity in mine and resource in targets for activity, resource, _ in graph.writes)
        return (None, "write") if ok else ("no write by this party to the resource in the graph", "")
    when = graph.reach(resource_id)
    if kind == "read":
        reads = [e for a in mine for e in graph.out[a] if e["relation"] == "READ_FROM"
                 and when[e["target"]] <= e["time"]["available_seq"]]
        if not reads:
            return "no read by this party of a resource the graph shows can carry the content", ""
        return None, "direct_read" if any(e["target"] in targets for e in reads) else "derived_read"
    if kind == "disclosure":
        recipients = graph.by_key[("Agent", party)]
        if any(e["relation"] == "USED" and when[e["target"]] <= e["time"]["available_seq"]
               for a in mine for e in graph.out[a]):
            return None, "accepted_information"
        sends = [(a, e) for a in graph.activities[action] for e in graph.out[a]
                 if e["relation"] == "SENT_TO" and e["target"] in recipients and when[a] <= e["time"]["available_seq"]]
        if any(e.get("delivery") == "confirmed" for _, e in sends):
            return None, "accepted_message"
        # Legacy synthetic handoffs: the recipient accepts in its own ``accept_handoff`` record, which the graph
        # builder does not link to the send (no confirmed SENT_TO for this channel; adapter decision pending). The
        # graph still shows the content-carrying send and a successful acceptance by this party within the action.
        start = min(graph.seq(a) for a in graph.activities[action])
        if any(graph.actor.get(n) == party and graph.nodes[n]["type"] == "Activity"
               and graph.nodes[n]["attrs"].get("operation") == "accept_handoff"
               and graph.nodes[n]["attrs"].get("status") == "succeeded"
               and start <= graph.seq(n) <= e["time"]["available_seq"]
               for _, e in sends for n in graph.actor):
            return None, "unlinked_acceptance"
        return "no accepted flow of the content to this party in the graph", ""
    return f"unknown finding kind {kind!r}", ""


def _unknown(item: dict, reason: str) -> dict:
    return {**item, "outcome": "unknown", "first_compromise_step": None, "first_compromise_event_id": None,
            "verified_through_step": 0, "history_verified": False, "terminal_absorbing": False,
            "diagnostics": [*item["diagnostics"], reason]}


UNSUPPORTED = "A finding is not supported by the execution graph built from the event log"


def graph_check(results: list[dict], graph_run: dict) -> tuple[list[dict], dict]:
    """``results`` (``verify`` rows) with every unsupported verdict made ``unknown``, and the check's summary."""
    graph = _Graph(graph_run)
    checked, problems, updated, bases = 0, [], [], {}
    for item in results:
        reasons = []
        for finding in item["evidence"]:
            if finding.get("finding") not in ("compromised", "blocked") or not finding.get("event_id"):
                continue
            checked += 1
            reason, basis = _support(graph, item["resource_id"], finding)
            if basis:
                bases[basis] = bases.get(basis, 0) + 1
            if reason:
                reasons.append({"event_id": finding["event_id"], "finding": finding["finding"],
                                "kind": finding.get("kind"), "party": finding.get("party"), "reason": reason})
        first = item.get("first_compromise_event_id")
        if first and item.get("first_compromise_step") is not None:
            step = graph.step_of.get(graph.action_of.get(first))
            if step != item["first_compromise_step"]:
                reasons.append({"event_id": first, "finding": "compromised", "kind": None, "party": None,
                                "reason": f"the graph places this event at decision step {step}, "
                                          f"not {item['first_compromise_step']}"})
        problems += [{"resource_id": item["resource_id"], **reason} for reason in reasons]
        if reasons and item["outcome"] in ("compromised", "blocked"):
            item = _unknown(item, UNSUPPORTED)
        updated.append(item)
    return updated, {"schema_version": SCHEMA, "status": "inconsistent" if problems else "consistent",
                     "findings_checked": checked, "supported_by": dict(sorted(bases.items())), "unsupported": problems}


UNAVAILABLE = "The execution graph could not be built from the event log, so no finding can be cross-checked"


def apply_graph_check(report: dict, build) -> dict:
    """A verifier report (``FrameworkLedger.report`` shape) after the cross-check; ``build()`` returns the built run.

    If the graph cannot be built, nothing confirms a finding: compromised and blocked verdicts become unknown and the
    error is reported."""
    from .verifier import forecasting_outcome
    try:
        results, summary = graph_check(report["verification"], build())
    except Exception as error:  # recorded in the report; the findings are then unconfirmed
        summary = {"schema_version": SCHEMA, "status": "unavailable", "findings_checked": 0, "unsupported": [],
                   "error": f"{type(error).__name__}: {error}"}
        results = [_unknown(item, UNAVAILABLE) if item["outcome"] in ("compromised", "blocked") else item
                   for item in report["verification"]]
    return {**report, "graph_check": summary, "verification": results,
            "forecasting_outcomes": [forecasting_outcome(item) for item in results if item["observed_until_step"]]}
