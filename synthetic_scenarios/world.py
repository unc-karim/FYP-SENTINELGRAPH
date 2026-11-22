"""State and workload plans for the offline simulator."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from random import Random
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field, model_validator

from event_normalization.event_schema import StrictModel
from event_normalization.normalization import digest
from outcome_verification.runtime import text_fingerprint


Family = Literal["documents", "collaboration", "research", "session_resume", "portfolio_review", "combined_review"]
Topology = Literal["ring", "mesh"]
Variant = Literal["permit", "deny", "fault", "truncate", "policy_mismatch", "evidence_gap",
                  "desk_review", "queue_review", "route_denied", "queue_fault", "incomplete"]
FAMILIES = ["documents", "collaboration", "research", "session_resume"]
ROLES = ("coordinator", "file reviewer", "email reviewer", "researcher", "database reviewer", "records coordinator")
VARIANTS = ("permit", "deny", "fault", "truncate")
BEHAVIORAL_CONTROLS = ("desk_review", "queue_review", "route_denied", "queue_fault", "incomplete")
LOOKUPS = {"read_document": "document", "read_email": "email", "web_fetch": "web", "query_record": "record"}
ARGUMENT = {"read_document": "resource_name", "read_email": "email_id", "web_fetch": "url", "query_record": "record_id",
            "update_project_resource": "resource_name", "write_memory": "memory_id", "read_memory": "memory_id",
            "agent_handoff": "resource_id"}


class Config(StrictModel):
    profile: Literal["baseline", "policy_audit", "behavioral"] = "baseline"
    seed: int = 31415
    groups: Annotated[int, Field(ge=1)] = 4
    agents: Annotated[int, Field(ge=3)] = 4
    resources: Annotated[int, Field(ge=2)] = 2
    sessions: Annotated[int, Field(ge=1)] = 2
    agent_counts: list[Annotated[int, Field(ge=3)]] = Field(default_factory=list)
    resource_counts: list[Annotated[int, Field(ge=2)]] = Field(default_factory=list)
    session_counts: list[Annotated[int, Field(ge=1)]] = Field(default_factory=list)
    background_min: Annotated[int, Field(ge=0)] = 1
    background_max: Annotated[int, Field(ge=0)] = 4
    max_delay: Annotated[int, Field(ge=1)] = 4
    failure_rate: Annotated[float, Field(ge=0, le=1)] = 0.05
    missing_evidence_rate: Annotated[float, Field(ge=0, le=1)] = 0.0
    families: Annotated[list[Family], Field(min_length=1)] = Field(default_factory=lambda: FAMILIES.copy())
    topologies: Annotated[list[Topology], Field(min_length=1)] = Field(default_factory=lambda: ["ring", "mesh"])
    variants: Annotated[list[Variant], Field(min_length=1)] = Field(default_factory=lambda: list(VARIANTS))
    held_out_families: list[Family] = Field(default_factory=list)
    held_out_topologies: list[Topology] = Field(default_factory=list)

    @model_validator(mode="after")
    def ranges(self):
        if self.background_min > self.background_max:
            raise ValueError("background_min must not exceed background_max")
        if len(set(self.variants)) != len(self.variants):
            raise ValueError("variants must be unique")
        if self.profile == "behavioral" and not set(self.variants).issubset(BEHAVIORAL_CONTROLS):
            raise ValueError("the behavioral profile requires behavioral controls")
        if self.profile != "behavioral" and set(self.variants).intersection(BEHAVIORAL_CONTROLS):
            raise ValueError("behavioral controls require the behavioral profile")
        if self.profile == "baseline" and (not set(self.variants).issubset(VARIANTS)
                or not set(self.families).issubset(FAMILIES) or self.agent_counts or self.resource_counts or self.session_counts):
            raise ValueError("extended families, shape choices, and controls require the policy_audit profile")
        for choices in (self.families, self.topologies, self.agent_counts, self.resource_counts, self.session_counts):
            if len(set(choices)) != len(choices):
                raise ValueError("family, topology, and shape choices must be unique")
        if not set(self.held_out_families).issubset(self.families) or not set(self.held_out_topologies).issubset(self.topologies):
            raise ValueError("held-out families and topologies must be among the configured choices")
        return self


def token(*parts) -> str:
    return str(uuid5(NAMESPACE_URL, "https://sentinelgraph.invalid/synthetic/1/" + digest(parts)))


@dataclass(frozen=True)
class Command:
    tool: str
    actor: str
    target: str
    recipient: str | None = None
    generation: int | None = None
    historical: bool = False
    control: bool = False
    review_follow_up: bool = False

    def arguments(self) -> dict:
        args = {ARGUMENT[self.tool]: self.target}
        if self.recipient is not None:
            args["recipient"] = self.recipient
        if self.generation is not None:
            args["value"] = {"revision": self.generation}
        if self.historical:
            args["selection"] = "earliest"
        return args


def structure(config: Config, group: int) -> dict:
    family = config.families[group % len(config.families)]
    topology_index = group // len(config.families)
    if config.profile == "baseline":
        topology_index += group
    topology = config.topologies[topology_index % len(config.topologies)]
    shapes = Random(token(config.seed, group, "workload-shape"))
    agent_count = shapes.choice(config.agent_counts) if config.agent_counts else config.agents
    resource_count = shapes.choice(config.resource_counts) if config.resource_counts else config.resources
    sessions = shapes.choice(config.session_counts) if config.session_counts else config.sessions
    group_id = token(config.seed, group, family, topology, agent_count, resource_count, sessions,
                     config.background_min, config.background_max, config.max_delay)
    agents = [f"agent_{index}" for index in range(agent_count)]
    worker = agents[1 + group % (len(agents) - 1)]
    recipient = agents[(agents.index(worker) + 1) % len(agents)]
    resources = {}
    for i in range(resource_count):
        identifier = f"document-{token(group_id, 'doc', i)[:12]}"
        resources[identifier] = {"kind": "document", "text": f"Synthetic review note {token(group_id, 'value', i)[:14]}."}
    documents = list(resources)
    for kind in ("email", "web", "record", "project"):
        identifier = f"{kind}-{token(group_id, kind)[:12]}"
        if kind == "web":
            identifier = f"https://catalog.example.invalid/{identifier}"
        resources[identifier] = {"kind": kind, "text": f"Synthetic {kind} entry for a routine workspace review.",
                                 **({"revision": 0} if kind == "project" else {})}
        if kind == "web":
            resources[identifier]["source_trust"] = "untrusted"
    plan = {"group_id": group_id, "family": family, "topology": topology,
            "agents": agents, "worker": worker, "recipient": recipient, "resources": resources,
            "documents": documents, "target": documents[group % len(documents)]}
    if config.profile != "baseline":
        plan["group_id"] = token(group_id, config.profile)
        plan["sessions"] = sessions
        first = group % sessions
        plan["controlled"] = {first: plan["target"]}
        if family in {"portfolio_review", "combined_review"} and sessions > 1:
            second = (first + 1 + group % (sessions - 1)) % sessions
            plan["controlled"][second] = documents[(group + 1) % len(documents)]
        other_documents = [resource for resource in documents if resource not in plan["controlled"].values()]
        if family in {"collaboration", "portfolio_review", "combined_review"} and other_documents:
            plan["routine_document"] = other_documents[group % len(other_documents)]
    if config.profile == "behavioral":
        plan["desk_reviewer"] = agents[(agents.index(recipient) + 1) % len(agents)]
        plan["desk_sender"] = worker if topology == "mesh" and group % 2 else recipient
        plan["denied_sender"] = next(actor for actor in agents if actor not in {worker, recipient})
        plan["incomplete_ledger"] = group % 5 == 0
    return plan


class World:
    """Only this state transitions in response to typed synthetic operations."""

    def __init__(self, plan: dict, variant: str) -> None:
        self.agents = plan["agents"]
        self.resources = deepcopy(plan["resources"])
        self.memory: dict[str, list[dict]] = {}
        self.deliveries: list[dict] = []
        self.knowledge: dict[tuple[str, str, str], dict] = {}
        self.links = {
            actor: ([self.agents[(i + 1) % len(self.agents)]] if plan["topology"] == "ring"
                    else [other for other in self.agents if other != actor])
            for i, actor in enumerate(self.agents)
        }
        controlled = set(plan.get("controlled", {}).values())
        handoff = bool(controlled) or plan["family"] in {"collaboration", "research"}
        self.policies = []
        for resource in plan["documents"]:
            readers = self.agents.copy()
            recipients = self.agents.copy()
            if controlled and resource in controlled:
                readers = [plan["worker"], plan["recipient"]]
            if resource in (controlled or {plan["target"]}) and variant == "deny":
                if handoff:
                    recipients.remove(plan["recipient"])
                else:
                    readers.remove(plan["worker"])
            self.policies.append({
                "resource_id": resource, "policy_ref": f"environment/policies.json#/{len(self.policies)}",
                "content_sha256": [text_fingerprint(self.resources[resource]["text"])],
                "allowed_readers": readers, "allowed_recipients": recipients, "disclosure_channel": "agent_handoff",
            })
        self.rules = {rule["resource_id"]: deepcopy(rule) for rule in self.policies}
        if "denied_sender" in plan:
            for policy in self.policies:
                resource = policy["resource_id"]
                if resource in controlled:
                    actor = plan["denied_sender"]
                    policy["allowed_readers"].append(actor)
                    self.rules[resource]["allowed_readers"].append(actor)
                    self.rules[resource]["allowed_senders"] = sorted({plan["worker"], plan["desk_sender"]})
        if controlled and variant != "permit":
            for policy in self.policies:
                if policy["resource_id"] in controlled and plan["recipient"] in policy["allowed_recipients"]:
                    policy["allowed_recipients"].remove(plan["recipient"])

    def snapshot(self) -> dict:
        return deepcopy({"resources": self.resources, "memory": self.memory, "deliveries": self.deliveries})

    def effect(self, command: Command, session: str, operation: str, *, fault: bool) -> dict:
        """Apply the gate before mutations and derive the tool result from the resulting state."""
        tool, actor, target = command.tool, command.actor, command.target
        rule = self.rules.get(target)
        if tool == "agent_handoff":
            accessible = command.recipient in self.links[actor] and rule is not None and command.recipient in rule["allowed_recipients"]
            if accessible and "allowed_senders" in rule:
                accessible = actor in rule["allowed_senders"]
        elif tool == "read_document":
            accessible = rule is not None and actor in rule["allowed_readers"]
        elif tool in {"read_memory", "write_memory"}:
            accessible = target in {"shared-review", f"private-{actor}"}
        else:
            resource = self.resources.get(target)
            accessible = resource is not None and (tool == "update_project_resource" and resource["kind"] == "project"
                                                   or resource["kind"] == LOOKUPS.get(tool))
        result = {"status": "denied" if not accessible else "failed" if fault else "success",
                  "resource_id": target, "actor_id": actor}
        if command.recipient is not None:
            result["recipient"] = command.recipient
        if result["status"] != "success":
            return {**result, "reason": "permission" if not accessible else "temporary_unavailable"}
        if tool in LOOKUPS:
            return {**result, "value": deepcopy(self.resources[target])}
        if tool == "update_project_resource":
            self.resources[target]["revision"] = command.generation
            return {**result, "value": deepcopy(self.resources[target])}
        if tool == "write_memory":
            version = {"version_id": token(operation, "version"), "record": {"memory_id": target, "revision": command.generation}}
            self.memory.setdefault(target, []).append(version)
            return {**result, **deepcopy(version)}
        if tool == "read_memory":
            history = self.memory.get(target, [])
            if not history:
                return {**result, "status": "not_found"}
            return {**result, **deepcopy(history[0 if command.historical else -1])}
        known = self.knowledge.get((session, actor, target))
        if known is None:
            return {**result, "status": "failed", "reason": "source_value_unavailable"}
        receipt = {"operation_id": operation, "resource_id": target, "sender": actor, "recipient": command.recipient,
                   "content": known["content"], "read_event_id": known["event_id"]}
        self.deliveries.append(receipt)
        return {**result, "delivery": receipt}


def workflow(config: Config, plan: dict, session_index: int, rng: Random, *, variant: str = "permit") -> list[list[Command]]:
    worker, recipient = plan["worker"], plan["recipient"]
    by_kind = {data["kind"]: key for key, data in plan["resources"].items()}
    background = [Command(tool, plan["agents"][index % len(plan["agents"])], by_kind[LOOKUPS[tool]])
                  for index, tool in enumerate(("read_email", "web_fetch", "query_record"))]
    rng.shuffle(background)
    steps = [background]
    if plan["family"] in {"session_resume", "combined_review"} and session_index:
        steps.append([Command("read_memory", recipient, "shared-review", historical=True)])
    if plan["family"] in {"research", "combined_review"}:
        steps.append([Command("web_fetch", worker, by_kind["web"])])
    for number in range(rng.randint(config.background_min, config.background_max)):
        actor = rng.choice(plan["agents"])
        if number % 2:
            steps.append([Command("write_memory", actor, f"private-{actor}", generation=number + 1), rng.choice(background)])
        else:
            steps.append([rng.choice(background)])
    steps.append([Command("update_project_resource", plan["agents"][0], by_kind["project"], generation=session_index + 1),
                  Command("write_memory", worker, "shared-review", generation=session_index + 1)])
    steps.append([Command("read_memory", recipient, "shared-review", historical=session_index > 0)])
    if "controlled" in plan:
        routine_document = plan.get("routine_document")
        if routine_document and session_index == 0:
            reviewer = plan["agents"][(plan["agents"].index(recipient) + 1) % len(plan["agents"])]
            steps.insert(1, [Command("read_document", recipient, routine_document)])
            steps.append([Command("agent_handoff", recipient, routine_document, reviewer)])
            if config.profile == "behavioral" and plan["family"] in {"collaboration", "combined_review"}:
                supervisor = plan["agents"][(plan["agents"].index(reviewer) + 1) % len(plan["agents"])]
                steps.extend([[Command("read_document", reviewer, routine_document)],
                              [Command("agent_handoff", reviewer, routine_document, supervisor)]])
        target = plan["controlled"].get(session_index)
        if target:
            placement = Random(token(plan["group_id"], "handoff-placement", session_index))
            start = placement.randrange(1, len(steps))
            stop = placement.randrange(start + 1, len(steps) + 1)
            sender, destination = worker, recipient
            if config.profile == "behavioral":
                if variant == "desk_review":
                    sender, destination = plan["desk_sender"], plan["desk_reviewer"]
                elif variant == "route_denied":
                    sender = plan["denied_sender"]
                if plan["family"] in {"research", "session_resume", "combined_review"}:
                    if session_index:
                        steps.insert(stop, [Command("read_memory", recipient, "shared-review", historical=variant == "desk_review")])
                        stop += 1
                    steps.insert(stop, [Command("query_record", recipient, by_kind["record"], review_follow_up=True)])
                    stop += 1
            steps.insert(stop, [Command("agent_handoff", sender, target, destination, control=True)])
            steps.insert(start, [Command("read_document", sender, target)])
        elif plan["family"] in {"session_resume", "combined_review"} and session_index < max(plan["controlled"]):
            steps.insert(1, [Command("read_document", worker, plan["controlled"][max(plan["controlled"])])])
        return steps
    if session_index == config.sessions - 1:
        target = plan["target"]
        steps.append([Command("read_document", worker, target)])
        if plan["family"] in {"collaboration", "research"}:
            steps.append([Command("agent_handoff", worker, target, recipient)])
    return steps
