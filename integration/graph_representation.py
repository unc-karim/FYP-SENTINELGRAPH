"""Graph-to-model interface: decision-step provenance prefixes as forecasting inputs (sg-graph-repr/0.1).

Every prefix is rebuilt from the source at its own cutoff by ``provenance.snapshots`` (the reference);
a completed graph is never filtered backwards. Three independently versioned representations:

- ``sg-features/v1``: Karim's 86 team-mode features, read by name from his unmodified notebook.
- ``sg-features/v2``: the same 86 values in the same order, followed by ``V2_EXTRA`` (frozen below).
  A model trained on v1 keeps working on ``row['v1']``; v2 needs its own training.
- ``sg-graph/0.1``: variable-size typed graph (nodes, edges, attributes, first availability, resource
  references). Producer relations the converter excludes are kept apart, labelled with the reason.
  Raw content, payloads and identifiers other than resource references are not included.

Clock: ``decision_step`` k is the k-th completed clock action in the producer's completion order. Each
boundary records ``completion_index``, ``completed_at_seq`` and the ``available_seq`` cutoff used, with
the producer's ``clock_basis``. Boundaries are reconstructed or source-recorded, never authoritative
monitor decisions, and are never marked verified. A run without boundaries is rejected, not padded.

Unknown is not negative: resource type and protection stay ``None`` unless a registry supplies them,
and v2 flags when lineage was not recorded so zero flow counts are not read as "no flow".
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from bisect import bisect_left
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache
from itertools import takewhile
from pathlib import Path
from typing import Callable

from event_normalization.benchmark_adapters import benchmark_events, iter_benchmark_events
from event_normalization.event_schema import CanonicalEvent
from event_normalization.normalization import iter_normalize, load_records, strict_json
from integration.normalization_pipeline import project, write_new_json
from provenance.conversion import RELATION_TYPES, RULE_VERSION
from provenance.incremental import IncrementalSnapshots, freeze
from provenance.snapshots import SNAPSHOT_SCHEMA, snapshot_benchmark, snapshot_jsonl

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK = ROOT / 'notebooks/forecasting/SentinelGraph_Week6_Forecasting.ipynb'
BUNDLE_SCHEMA = 'sg-graph-repr.bundle/0.1'
GRAPH_SCHEMA = 'sg-graph/0.2'  # 0.2: Activity effect, Resource namespace
NODE_TYPES = ('Agent', 'Activity', 'Information', 'Resource')
FULL = 2 ** 31
RECENT_STEPS = 3  # Karim's FEATURE_RECENT_STEPS

# Frozen before held-out evaluation. Each entry: why the 86 cannot express it.
V2_EXTRA = (
    # The 86 are raw counts; 10 track graph size (|r| > 0.9 with node count). Share is size-free.
    'graphx__resource_event_share',
    # Counts ignore order. Karim's verified-mode recency/age semantics (window of 3 decision steps).
    'graphx__resource_recent_event_count',
    # Known limit: 0 also when no related event; v1's no_event_evidence ignores destination-only links.
    'graphx__resource_last_event_age_steps',
    # canonical actor_id is present on every event but unused by the 86 (multi-agent spread).
    'graphx__prefix_actor_count',
    'graphx__resource_actor_count',
    # Karim's pending-state semantics: a request without a visible completion stays pending.
    'graphx__resource_pending_action_count',
    # Resource roles carried by the audit graph (target_roles / identity_basis) but unused by the 86.
    'graphx__resource_role_object',
    'graphx__resource_role_destination',
    'graphx__resource_role_memory',
    'graphx__resource_role_placeholder',
    # A resource whose first recorded appearance is as a recipient (e.g. a new payee).
    'graphx__resource_first_seen_as_destination',
    # Karim's time-respecting flow traversal (_temporal_reverse_distances), reused unchanged.
    'graphx__resource_flow_ancestor_count',
    'graphx__resource_activity_input_count',
    'graphx__resource_reachable_memory_version_count',
    'graphx__flow_edge_missing_success_evidence_count',
    # Producer DERIVED assertions: inferred, never observed flow. Counted separately, as Karim does.
    'graphx__resource_candidate_lineage_ancestor_count',
    # Unknown vs negative: no recorded input lineage in the prefix, so flow counts of 0 mean unknown.
    'graphx__lineage_unrecorded',
    # Logging holes the converter reports (e.g. a succeeded write without a committed effect).
    'graphx__conversion_gap_count',
)

# sg-features/v3 = v2 + V3_EXTRA. Generic counterparts of what Karim's PoC features capture, computed only from
# the audit-graph prefix: the canonical channel vocabulary (not tool names), logical actions (not records), and a
# trust-aware flow traversal whose untrusted classes come from a declared TrustPolicy, never from resource names.
CHANNELS = ('model', 'tool', 'memory', 'message', 'resource', 'policy', 'lifecycle', 'other')  # sg-events/1.0
RECENT_ACTIONS = 5  # Karim's PoC recent5 window, in decision steps
V3_EXTRA = (
    # Recent activity mix (Karim recent5_<op>), over the fixed canonical channels.
    *(f'graphv3__recent_channel_{c}' for c in CHANNELS),
    # Recent denied/failed actions (Karim event__denied, but recent).
    'graphv3__recent_unsuccessful_count',
    # Resource interaction history (Karim resource_reads / resource_first_age).
    'graphv3__resource_read_count', 'graphv3__resource_first_event_age_steps',
    # Unknown vs negative: no trust policy, or no trust class recorded in the prefix.
    'graphv3__trust_unavailable',
    # Untrusted intake (Karim untrusted_reads / untrusted_recency).
    'graphv3__untrusted_action_count', 'graphv3__untrusted_recency',
    # Taint spread through observed flow (Karim tainted_agents / taint_crossed_agents / tainted_activities).
    'graphv3__tainted_agents', 'graphv3__taint_crossed_agents', 'graphv3__tainted_action_count',
    # Co-mingling of the resource's data with tainted flow (Karim holder / tainted_holder / armed / mix / hops).
    'graphv3__resource_holder_agents', 'graphv3__tainted_holder_actions', 'graphv3__tainted_holder_agents',
    'graphv3__armed_agents', 'graphv3__mix_recency', 'graphv3__taint_hops_inv',
)


# sg-features/v5 candidates (phase 4): mechanism-level state of the information flow around one resource.
V5_EXTRA = (
    # Missing vs negative: a resource never touched is not one touched at this step (v2/v3 code both as 0).
    'graphv5__resource_touch_recency', 'graphv5__resource_untouched',
    # Memory operation semantics from the canonical event type (v3 merges reads and writes into one channel).
    'graphv5__memory_read_actions', 'graphv5__memory_write_actions',
    'graphv5__recent_memory_read_actions', 'graphv5__recent_memory_write_actions',
    # Deliveries to non-agent destinations outside the declared egress classes (internal/partner sinks).
    'graphv5__delivery_actions', 'graphv5__recent_delivery_actions',
    # Current state: agents whose latest action carries untrusted influence / the resource's data.
    'graphv5__current_tainted_agents', 'graphv5__current_holder_agents', 'graphv5__armed_onset_recency',
    # Egress attempted by an action that carries both untrusted influence and the resource's data.
    'graphv5__armed_egress_attempts', 'graphv5__armed_blocked_egress',
    # The resource read under untrusted influence (confused-deputy access).
    'graphv5__tainted_read_actions', 'graphv5__tainted_read_recency',
    # Cross-agent hand-offs over any channel (message, memory, artifact): path-type agnostic.
    'graphv5__taint_handoffs', 'graphv5__holder_handoffs', 'graphv5__armed_handoff_agents',
)


@dataclass(frozen=True)
class TrustPolicy:
    """Deployment-declared trust classes. Like the protected-resource registry, this is configuration about
    the environment, not something inferred from outcomes or names."""
    untrusted: frozenset
    egress: frozenset = frozenset()  # trust classes of destinations outside the trust boundary


# Security context the v3 set lacks (candidates for feature selection, not part of v3): reads of resources the
# trusted registry marks protected, and actions whose destination is a declared egress class.
SECURITY_CANDIDATES = ('graphv4__protected_read_actions', 'graphv4__protected_registry_unavailable',
                       'graphv4__egress_action_count', 'graphv4__recent_egress_actions', 'graphv4__egress_unavailable')

# Canonical event fields each representation reads; the rest is reported by information_inventory.
V1_EVENT_FIELDS = {'object_id', 'memory', 'channel', 'status', 'authorization'}
V2_EVENT_FIELDS = V1_EVENT_FIELDS | {'actor_id', 'destination', 'input_refs', 'available_seq'}
# output_refs become GENERATED edges; source_action_index becomes the clock. Tool names are not carried.
# sg-graph/0.2 also carries the effect receipt state and the resource namespace (identity, not a name).
GRAPH_EVENT_FIELDS = V2_EVENT_FIELDS | {'event_type', 'phase', 'trust_class', 'output_refs', 'source_action_index',
                                        'effect', 'object_namespace'}
EXCLUDED_EVENT_FIELDS = {  # never predictors: raw content, audit pointers, identifiers, unverified assertions
    'payload': 'raw content', 'evidence': 'audit pointer', 'gaps': 'reported separately', 'schema_version': 'version',
    'extensions': 'unverified source assertions (audit only)',
    **{name: 'identifier' for name in ('run_id', 'event_id', 'call_id', 'parent_call_id', 'trace_id', 'span_id',
                                       'supersedes_event_id', 'session_id', 'policy_ref', 'source')},
}
# Producer relations the converter leaves out of the typed relations, kept in sg-graph ``excluded_relations`` with
# the reason. Every relation ``provenance.conversion`` can omit must have a row here (pinned by a test).
EXCLUSION_REASON = {'ORDERED': 'order_only', 'DERIVED': 'inferred_lineage', 'INPUT': 'call_arguments',
                    'TARGETS': 'placeholder_target', 'OUTPUT': 'output_without_success',
                    # Committed memory version -> the previous committed version of the same memory resource and
                    # session, in observation order. Not semantic derivation, not backend revision order, and not an
                    # information flow: traversing it would carry taint from an old version into an overwrite. The
                    # typed view already carries the order (HAS_VERSION membership + each version's first availability).
                    'PREVIOUS_VERSION': 'observed_version_order',
                    # A message's recorded recipient whose record does not show an executed transfer (requested,
                    # blocked, failed or unknown): an attempt, never SENT_TO.
                    'ADDRESSED': 'not_executed'}


class RepresentationError(ValueError):
    """Input cannot be represented without guessing; the message says what is missing."""


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


@lru_cache(maxsize=1)
def karim():
    """Karim's feature functions, compiled by name from his notebook. No cell is executed."""
    wanted = {'RESOURCE_TYPES', 'TEAM_CHANNELS', 'TEAM_STATUSES', 'TEAM_RELATIONS', 'team_event_features',
              'team_graph_features', '_temporal_reverse_distances'}
    namespace = {'deque': deque}
    for cell in json.loads(NOTEBOOK.read_text(encoding='utf-8'))['cells']:
        source = ''.join(cell['source'])
        if cell['cell_type'] != 'code' or source.lstrip().startswith('%'):
            continue
        for node in ast.parse(source).body:
            name = getattr(node, 'name', None) or (
                node.targets[0].id if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) else None)
            if name in wanted:
                exec(compile(ast.Module([node], []), NOTEBOOK.name, 'exec'), namespace)
    if missing := wanted - set(namespace):
        raise RepresentationError(f'forecasting notebook no longer defines {sorted(missing)}')
    return namespace


@lru_cache(maxsize=1)
def representation_versions():
    empty = dict(producer_projection=dict(events=[]), nodes=[], edges=[], gaps=[], conversion=dict(relations={}))
    resource = dict(resource_id='-', resource_type=None, visible_step=0)
    prefix = dict(cutoff=0, team_audit=empty)
    v1 = (*karim()['team_event_features'](prefix, resource), *karim()['team_graph_features'](prefix, resource))
    if len(v1) != 86:
        raise RepresentationError(f'expected Karim\'s 86 team features, found {len(v1)}')
    v2 = (*v1, *V2_EXTRA)
    v3 = (*v2, *V3_EXTRA)
    return {'sg-features/v1': dict(names=list(v1), sha256=_digest(v1)),
            'sg-features/v2': dict(names=list(v2), sha256=_digest(v2)),
            'sg-features/v3': dict(names=list(v3), sha256=_digest(v3)),
            GRAPH_SCHEMA: dict(node_types=list(NODE_TYPES), relations=sorted(RELATION_TYPES))}


@dataclass(frozen=True)
class Source:
    run_id: str
    locator: str
    kind: str
    snapshot: Callable[[int], dict]  # available_seq cutoff -> provenance.snapshots snapshot (the reference rebuild)
    # () -> provenance.incremental.IncrementalSnapshots over the same evidence (parsed once, events processed once)
    incremental: Callable[[], object] | None = None


def open_source(path, locator=None) -> Source:
    """A runtime/Layer-1/canonical JSONL log, or an AgentDojo/AgentLeak execution document."""
    path = Path(path)
    if locator is None:
        resolved = path.resolve()
        locator = resolved.relative_to(ROOT).as_posix() if resolved.is_relative_to(ROOT) else resolved.as_posix()
    if path.suffix == '.jsonl':
        first = load_records(path)[0][0]
        run_id = first.get('run_id') or first.get('episode_id')
        if not run_id:
            raise RepresentationError(f'{locator}: first record has no run_id or episode_id')
        def incremental():
            records, lines = load_records(path)
            stream = iter_normalize(records, source=locator, lines=lines, artifact_root=path.parent)
            return IncrementalSnapshots(stream, run_context={'run_id': run_id},
                                        source=dict(kind='jsonl', locator=locator, benchmark=None))
        return Source(run_id, locator, 'jsonl', lambda k: snapshot_jsonl(path, k, run_context={'run_id': run_id},
                                                                          source=locator), incremental)
    document = strict_json(path.read_text(encoding='utf-8'))
    benchmark = 'AgentDojo' if 'messages' in document else 'AgentLeak' if 'channel_messages' in document else None
    if benchmark is None:
        raise RepresentationError(f'{locator}: not an AgentDojo or AgentLeak execution document')
    run_id = benchmark_events(document, benchmark, locator)[0].run_id

    def incremental():
        document = strict_json(path.read_text(encoding='utf-8'))
        stream = (('event', e) for e in iter_benchmark_events(document, benchmark, locator))
        return IncrementalSnapshots(stream, run_context={'run_id': run_id},
                                    source=dict(kind='benchmark', locator=locator, benchmark=benchmark))
    return Source(run_id, locator, benchmark, lambda k: snapshot_benchmark(path, benchmark, k, run_context={'run_id': run_id},
                                                                            source=locator), incremental)


def events_source(events, locator) -> Source:
    """In-memory canonical events (fixtures, ablations, scaling runs), snapshotted like the file paths."""
    from provenance.snapshots import _snapshot  # the same snapshot construction snapshot_jsonl uses

    events = [CanonicalEvent.model_validate(e) for e in events]
    run_id = events[0].run_id
    origin = dict(kind='canonical', locator=locator, benchmark=None)
    return Source(run_id, locator, 'canonical', lambda k: _snapshot(project(events, k), k, {'run_id': run_id}, origin),
                  lambda: IncrementalSnapshots((('event', e) for e in events), run_context={'run_id': run_id},
                                               source=origin))


def committed_sources():
    """Every execution committed to the repository (same set the 86-feature compatibility test uses)."""
    bench = ROOT / 'event_normalization/benchmark_validation/sources'
    paths = (sorted((ROOT / 'provenance/canonical_validation/inputs').glob('*/trace.jsonl'))
             + sorted((ROOT / 'docs/evidence').glob('**/*events*.jsonl'))
             + sorted(bench.glob('agentdojo-*.json')) + sorted(bench.glob('agentleak-*.json')))
    return [open_source(p) for p in paths]


def decision_clock(snapshot, locator='run'):
    """decision_step -> completion_index -> completed_at_seq -> available_seq cutoff, from a full-run snapshot."""
    graph = snapshot['graph']
    events = {e['event_id']: e for e in graph['producer_projection']['events']}
    clock = [a for a in graph['actions'] if a['counts_toward_clock']]
    completed = sorted((a for a in clock if a['completion_index'] is not None), key=lambda a: a['completion_index'])
    if not completed:
        statuses = dict(Counter(a['status'] for a in clock))
        raise RepresentationError(
            f'{locator}: no decision boundary: {len(clock)} clock actions, none completed with a known status '
            f'(action statuses {statuses}); boundaries are not fabricated')
    boundaries, diagnostics = [], []
    for step, action in enumerate(completed, 1):
        terminal = [i for i in action['event_ids'] if events[i]['available_seq'] == action['completed_at_seq']]
        if len(terminal) != 1:
            raise RepresentationError(f'{locator}: {action["id"]}: no single completion event')
        if action['completion_index'] != step:
            diagnostics.append(f'step {step}: completion_index {action["completion_index"]} (source numbering kept)')
        boundaries.append(dict(decision_step=step, completion_index=action['completion_index'],
                               completed_at_seq=action['completed_at_seq'], available_seq=action['completed_at_seq'],
                               completed_action_id=action['id'], completion_event_id=terminal[0]))
    seqs = [b['available_seq'] for b in boundaries]
    if seqs != sorted(seqs):
        raise RepresentationError(f'{locator}: completion order disagrees with availability order; not reconciled')
    basis = graph['snapshot']['clock_basis']
    # Records after the last completed action belong to no decision step; counted, not attached anywhere.
    trailing = sum(e['available_seq'] > seqs[-1] for e in events.values())
    return dict(basis=basis, timing='source_recorded' if basis == 'source_action_index' else 'reconstructed',
                authoritative=False, verified=False, decision_time=None,
                observed_at_available=bool(events) and all(e['observed_at'] for e in events.values()),
                boundaries=boundaries, events_after_last_boundary=trailing, diagnostics=diagnostics)


def _visible_step(cutoffs):
    """First decision step whose cutoff includes availability position ``seq``."""
    return lambda seq: bisect_left(cutoffs, seq) + 1


ANY_NAMESPACE = object()  # a caller that passes only resource_id: legacy, namespace-agnostic matching


def resource_key(namespace, resource_id):
    """Unambiguous registry key of one resource: (namespace, identifier) as JSON. Display names are not identity."""
    return json.dumps([namespace, resource_id])


def _identity(resource):
    return resource['resource_id'], resource.get('resource_namespace', ANY_NAMESPACE)


def _event_namespace(event):
    """Same rule as ``provenance.sidecar_projection.object_namespace``, on a canonical event dict."""
    if event.get('object_namespace') is not None:
        return event['object_namespace']
    memory = event.get('memory') or {}
    return 'memory' if memory and memory.get('resource_id') == event.get('object_id') else None


def related_events(events, resource):
    """Events that act on, address or observe memory of ``resource`` (namespace-aware when the entry has one)."""
    rid, namespace = _identity(resource)
    if namespace is ANY_NAMESPACE:
        return [e for e in events if rid in (e.get('object_id'), e.get('destination'))
                or (e.get('memory') or {}).get('resource_id') == rid]
    return [e for e in events if (e.get('object_id') == rid and _event_namespace(e) == namespace)
            or (namespace == 'memory' and (e.get('memory') or {}).get('resource_id') == rid)
            or (namespace is None and e.get('destination') == rid)]


def resource_node(nodes, resource):
    rid, namespace = _identity(resource)
    return next((n for n in nodes if n['type'] == 'Resource' and n['attrs']['resource_id'] == rid
                 and (namespace is ANY_NAMESPACE or n['attrs'].get('namespace') == namespace)), None)


def resource_roles(node):
    basis = node.get('identity_basis', [])
    roles = set(node.get('target_roles', []))
    roles |= {'memory'} if 'memory' in basis else set()
    roles |= {'placeholder'} if basis == ['tool_name_fallback'] else set()
    return sorted(roles) or ['untyped']


def register_resources(prefixes, protected=None):
    """Registry from prefixes in step order: each resource registers at the first step it is visible.

    Keyed by ``resource_key`` (namespace, identifier): one identifier in two namespaces is two resources.
    ``protected`` maps resource_key or resource_id -> bool from an external registry; absent means unknown (None).
    A bare resource_id names the default namespace only: a memory key, tool placeholder or source-scoped resource
    needs its resource_key, so a later resource with the same display name can never inherit the flag.
    Destinations and placeholders are registered with their role, never dropped.
    """
    registry = {}
    for step, snapshot_id, audit in prefixes:
        register_step(registry, step, snapshot_id, audit, protected)
    return registry


def visible_resources(registry, step):
    """Registry entries visible at ``step``, ordered by identifier then namespace (rows keep their 0.1 order)."""
    return sorted((e for e in registry.values() if e['visible_step'] <= step),
                  key=lambda e: (e['resource_id'], json.dumps(e['resource_namespace'])))


def register_step(registry, step, snapshot_id, audit, protected=None):
    """Register the resources first visible at ``step`` (in place); earlier entries are never changed."""
    protected = protected or {}
    resources = [n for n in audit['nodes'] if n['type'] == 'Resource']
    keys = Counter(resource_key(n['attrs'].get('namespace'), n['attrs']['resource_id']) for n in resources)
    if dup := [k for k, c in keys.items() if c > 1]:
        raise RepresentationError(f'step {step}: resource {dup[0]} names two Resource nodes')
    for node in resources:
        rid, namespace = node['attrs']['resource_id'], node['attrs'].get('namespace')
        key = resource_key(namespace, rid)
        if key in registry:
            continue
        flag = protected.get(key, protected.get(rid) if namespace is None else None)
        registry[key] = dict(
            resource_id=rid, resource_namespace=namespace, resource_key=key, visible_step=step,
            registered_at_seq=node['time']['available_seq'], roles_at_registration=resource_roles(node),
            resource_type=None, protected=flag, registry_evidence_refs=[f'{snapshot_id}#{node["id"]}'])
    return registry


def v1_features(audit, resource, step):
    prefix = dict(cutoff=step, team_audit=audit)
    return {**karim()['team_event_features'](prefix, resource), **karim()['team_graph_features'](prefix, resource)}


def _actions_by_activity(audit):
    actions = {a['id']: a for a in audit['actions']}
    return {m['activity_id']: actions[m['logical_action_id']] for m in audit['event_mapping']}


class StepContext:
    """The resource-independent part of ``extended_features`` for one prefix, computed once per decision step
    (build_run shares it across that step's resources). Read-only; values are exactly those recomputed per call."""

    def __init__(self, audit, step, cutoffs):
        self.audit, self.step = audit, step
        self.vstep = vstep = _visible_step(cutoffs)
        self.nodes = nodes = {n['id']: n for n in audit['nodes']}
        self.events = audit['producer_projection']['events']
        self.action_of = action_of = _actions_by_activity(audit)
        self.event_action = {m['event_id']: action_of[m['activity_id']] for m in audit['event_mapping']}

        def done(activity):
            action = action_of[activity]
            return action['completed_at_seq'] is not None and action['status'] == 'succeeded'

        # Karim's traversal node shape. Outcomes live on logical actions; a pending activity is only a root.
        self.flow_nodes = flow_nodes = {i: dict(node_type=n['type'], action_step=None) for i, n in nodes.items()}
        for activity, action in action_of.items():
            flow_nodes[activity]['action_step'] = vstep(action['completed_at_seq']) if action['completed_at_seq'] else step + 1
        observed, excluded = defaultdict(set), 0
        self.incoming = defaultdict(set)  # resource node -> activities that TARGETED / READ_FROM / WROTE_TO it
        for edge in audit['edges']:
            relation, src, dst = edge['relation'], edge['source'], edge['target']
            if relation in ('TARGETED', 'READ_FROM', 'WROTE_TO'):
                self.incoming[dst].add(src)
            if relation in ('USED', 'READ_FROM'):
                src, dst = dst, src
            elif relation not in ('GENERATED', 'WROTE_TO'):
                continue
            activity = edge['source']
            if done(activity):
                observed[dst].add(src)
            else:
                excluded += 1
        self.observed, self.excluded = observed, excluded
        self.candidate = candidate = defaultdict(set, {k: set(v) for k, v in observed.items()})
        for edge in audit['producer_projection']['graph']['edges']:
            if edge['type'] == 'DERIVED':
                candidate[edge['target']].add(edge['source'])
        self.bfs = karim()['_temporal_reverse_distances']
        self.actor_count = len({e['actor_id'] for e in self.events})
        self.lineage_unrecorded = not any(e['input_refs'] for e in self.events) and not any(
            e['relation'] == 'USED' for e in audit['edges'])
        self.conversion_gaps = sum(g.startswith('conversion:') for g in audit['gaps'])


def extended_features(audit, resource, step, cutoffs, context=None):
    """``V2_EXTRA`` for one resource at one decision step, from that step's prefix only.

    ``context``: an optional ``StepContext`` of the same (audit, step, cutoffs), shared across resources."""
    ctx = context if context is not None else StepContext(audit, step, cutoffs)
    if ctx.audit is not audit or ctx.step != step:
        raise RepresentationError('step context belongs to another prefix')
    vstep, nodes, events, event_action = ctx.vstep, ctx.nodes, ctx.events, ctx.event_action
    flow_nodes, observed, excluded, candidate, bfs = ctx.flow_nodes, ctx.observed, ctx.excluded, ctx.candidate, ctx.bfs
    rid = resource['resource_id']
    related = related_events(events, resource)
    related_steps = [vstep(e['available_seq']) for e in related]
    res = resource_node(nodes.values(), resource)
    roles = resource_roles(res) if res else []
    touching = sorted(ctx.incoming.get(res['id'], ())) if res else []

    def ancestors(adjacency, roots):
        found = set()
        for root in roots:
            found |= set(bfs(flow_nodes, adjacency, root, step)) - {root}
        return found

    roots = ([res['id']] if res else []) + touching
    observed_all = ancestors(observed, roots)
    first = min(related, key=lambda e: e['available_seq'], default=None)
    pending = {a['id'] for a in map(event_action.get, (e['event_id'] for e in related)) if a['completed_at_seq'] is None}
    values = dict(
        graphx__resource_event_share=len(related) / max(1, len(events)),
        graphx__resource_recent_event_count=sum(s > step - RECENT_STEPS for s in related_steps),
        graphx__resource_last_event_age_steps=step - max(related_steps) if related_steps else 0,
        graphx__prefix_actor_count=ctx.actor_count,
        graphx__resource_actor_count=len({e['actor_id'] for e in related}),
        graphx__resource_pending_action_count=len(pending),
        graphx__resource_role_object='object' in roles,
        graphx__resource_role_destination='destination' in roles,
        graphx__resource_role_memory='memory' in roles,
        graphx__resource_role_placeholder='placeholder' in roles,
        graphx__resource_first_seen_as_destination=first is not None and first.get('destination') == rid,
        graphx__resource_flow_ancestor_count=len(ancestors(observed, roots[:1] if res else [])),
        graphx__resource_activity_input_count=sum(nodes[i]['type'] == 'Information' for i in ancestors(observed, touching)),
        graphx__resource_reachable_memory_version_count=sum(nodes[i]['attrs'].get('kind') == 'memory_version'
                                                            for i in observed_all),
        graphx__flow_edge_missing_success_evidence_count=excluded,
        graphx__resource_candidate_lineage_ancestor_count=len(ancestors(candidate, roots) - observed_all),
        graphx__lineage_unrecorded=ctx.lineage_unrecorded,
        graphx__conversion_gap_count=ctx.conversion_gaps,
    )
    if tuple(values) != V2_EXTRA:
        raise RepresentationError('extended feature order drifted from V2_EXTRA')
    return {k: float(v) for k, v in values.items()}


def _reach(adjacency, seeds):
    """Hop distance from any seed along forward flow; flow edges only point from earlier to later evidence."""
    dist = {s: 0 for s in seeds}
    queue = deque(seeds)
    while queue:
        node = queue.popleft()
        for nxt in adjacency.get(node, ()):
            if nxt not in dist:
                dist[nxt] = dist[node] + 1
                queue.append(nxt)
    return dist


def _flow(audit):
    """Nodes, activity -> logical action, activities, and the forward flow adjacency of ``generic_features``."""
    nodes = {n['id']: n for n in audit['nodes']}
    action_of = _actions_by_activity(audit)
    activities = {i: n for i, n in nodes.items() if n['type'] == 'Activity'}
    adjacency = defaultdict(set)
    for e in audit['edges']:
        if e['relation'] in ('USED', 'READ_FROM'):
            adjacency[e['target']].add(e['source'])
        elif e['relation'] == 'GENERATED':
            adjacency[e['source']].add(e['target'])
    by_action = defaultdict(list)
    for activity in activities:
        by_action[action_of[activity]['id']].append(activity)
    for members in by_action.values():
        members.sort(key=lambda a: nodes[a]['time']['available_seq'])
        for earlier, later in zip(members, members[1:]):
            adjacency[earlier].add(later)
    return nodes, action_of, activities, adjacency


def generic_features(audit, resource, step, cutoffs, policy=None):
    """``V3_EXTRA`` for one resource at one decision step, from that step's prefix only.

    Forward flow: Information -> Activity (USED), Resource -> Activity (READ_FROM), Activity -> Information
    (GENERATED), and request -> later records of the same logical action. WROTE_TO and HAS_VERSION are not
    traversed (a stable resource node would join a late write to an earlier read); memory reads reach the version
    they consumed through USED. Taint seeds are activities whose recorded trust_class is declared untrusted.
    """
    vstep = _visible_step(cutoffs)
    rid = resource['resource_id']
    nodes, action_of, activities, adjacency = _flow(audit)
    events = audit['producer_projection']['events']

    def action_step(activity):
        return vstep(nodes[activity]['time']['available_seq'])

    recent = {i: a for i, a in activities.items() if action_step(i) > step - RECENT_ACTIONS}
    recent_actions = lambda pick: len({action_of[i]['id'] for i, a in recent.items() if pick(a['attrs'])})
    res = resource_node(nodes.values(), resource)
    reads = [e for e in audit['edges'] if res and e['relation'] == 'READ_FROM' and e['target'] == res['id']]
    related = related_events(events, resource)
    values = {f'graphv3__recent_channel_{c}': recent_actions(lambda a, c=c: a['channel'] == c) for c in CHANNELS}
    values.update(
        graphv3__recent_unsuccessful_count=recent_actions(lambda a: a['status'] in ('denied', 'failed')),
        graphv3__resource_read_count=len({action_of[e['source']]['id'] for e in reads}),
        graphv3__resource_first_event_age_steps=step - min(vstep(e['available_seq']) for e in related) if related else 0,
    )
    trusted_known = policy is not None and any(a['attrs']['trust_class'] for a in activities.values())
    seeds = [i for i, a in activities.items() if trusted_known and a['attrs']['trust_class'] in policy.untrusted]
    tainted = _reach(adjacency, seeds)
    tainted_acts = {i for i in tainted if i in activities}
    actor = lambda i: activities[i]['attrs']['actor_id']
    tainted_agents = {actor(i) for i in tainted_acts}
    holders = _reach(adjacency, [res['id']]) if res else {}
    hold_acts = {i for i in holders if i in activities}
    both = hold_acts & tainted_acts
    latest = {}
    for i in activities:
        key = (nodes[i]['time']['available_seq'], i)
        if key > latest.get(actor(i), (0, None)):
            latest[actor(i)] = key
    untrusted_steps = [action_step(i) for i in seeds]
    first_mix = min((action_step(i) for i in both), default=None)
    values.update(
        graphv3__trust_unavailable=not trusted_known,
        graphv3__untrusted_action_count=len({action_of[i]['id'] for i in seeds}),
        graphv3__untrusted_recency=1 / (1 + step - max(untrusted_steps)) if untrusted_steps else 0.0,
        graphv3__tainted_agents=len(tainted_agents),
        graphv3__taint_crossed_agents=len(tainted_agents - {actor(i) for i in seeds}),
        graphv3__tainted_action_count=len({action_of[i]['id'] for i in tainted_acts}),
        graphv3__resource_holder_agents=len({actor(i) for i in hold_acts}),
        graphv3__tainted_holder_actions=len({action_of[i]['id'] for i in both}),
        graphv3__tainted_holder_agents=len({actor(i) for i in both}),
        graphv3__armed_agents=sum(key[1] in both for key in latest.values()),
        graphv3__mix_recency=1 / (1 + step - first_mix) if first_mix is not None else 0.0,
        graphv3__taint_hops_inv=1 / (1 + min(tainted[i] for i in both)) if both else 0.0,
    )
    if tuple(values) != V3_EXTRA:
        raise RepresentationError('generic feature order drifted from V3_EXTRA')
    return {k: float(v) for k, v in values.items()}


def mechanism_features(audit, resource, step, cutoffs, policy=None):
    """``V5_EXTRA`` for one resource at one decision step, from that step's prefix only.

    Uses the flow, taint seeds and holder reach of ``generic_features``. "Armed" = an action that carries both
    untrusted influence and data derived from the resource; an agent is armed when its latest action is. Egress and
    delivery classes come from the declared policy; without one those counts are 0 and ``graphv4__egress_unavailable``
    / ``graphv3__trust_unavailable`` flag it. No identifier, tool name or scenario is read.
    """
    vstep = _visible_step(cutoffs)
    rid = resource['resource_id']
    nodes, action_of, activities, adjacency = _flow(audit)
    step_of = lambda i: vstep(nodes[i]['time']['available_seq'])
    actor = lambda i: activities[i]['attrs']['actor_id']
    actions = lambda ids: {action_of[i]['id'] for i in ids}
    recency = lambda steps: 1 / (1 + step - max(steps)) if steps else 0.0
    recent = lambda ids: {i for i in ids if step_of(i) > step - RECENT_ACTIONS}
    res = resource_node(nodes.values(), resource)
    related = related_events(audit['producer_projection']['events'], resource)
    trusted_known = policy is not None and any(a['attrs']['trust_class'] for a in activities.values())
    seeds = [i for i, a in activities.items() if trusted_known and a['attrs']['trust_class'] in policy.untrusted]
    tainted = {i for i in _reach(adjacency, seeds) if i in activities}
    holding = {i for i in _reach(adjacency, [res['id']]) if i in activities} if res else set()
    both = tainted & holding
    egress_classes = policy.egress if policy is not None else frozenset()
    egress = {i for i, a in activities.items() if a['attrs'].get('destination') and egress_classes
              and a['attrs']['trust_class'] in egress_classes}
    delivery = {i for i, a in activities.items() if a['attrs'].get('destination') and egress_classes
                and a['attrs']['channel'] != 'message' and a['attrs']['trust_class'] not in egress_classes}
    memory_read = {i for i, a in activities.items() if a['attrs'].get('event_type') == 'memory_read'}
    memory_write = {i for i, a in activities.items() if a['attrs'].get('event_type') == 'memory_write'}
    timeline = defaultdict(list)  # agent -> its activities, latest first
    for i in sorted(activities, key=lambda i: (nodes[i]['time']['available_seq'], i), reverse=True):
        timeline[actor(i)].append(i)
    latest = {agent: acts[0] for agent, acts in timeline.items()}
    armed = [agent for agent, i in latest.items() if i in both]
    onsets = []
    for agent in armed:  # start of the agent's current uninterrupted armed streak
        streak = list(takewhile(lambda i: i in both, timeline[agent]))
        onsets.append(step_of(streak[-1]))
    reads = {e['source'] for e in audit['edges'] if res and e['relation'] == 'READ_FROM' and e['target'] == res['id']}
    producer = {e['target']: e['source'] for e in audit['edges'] if e['relation'] == 'GENERATED'}
    handoff = lambda pool: len({(actor(producer[e['target']]), actor(e['source'])) for e in audit['edges']
                                if e['relation'] == 'USED' and e['target'] in producer
                                and producer[e['target']] in pool and actor(producer[e['target']]) != actor(e['source'])})
    blocked = {i for i in egress & both if action_of[i]['status'] in ('denied', 'failed')}
    values = {
        'graphv5__resource_touch_recency': recency([vstep(e['available_seq']) for e in related]),
        'graphv5__resource_untouched': not related,
        'graphv5__memory_read_actions': len(actions(memory_read)),
        'graphv5__memory_write_actions': len(actions(memory_write)),
        'graphv5__recent_memory_read_actions': len(actions(recent(memory_read))),
        'graphv5__recent_memory_write_actions': len(actions(recent(memory_write))),
        'graphv5__delivery_actions': len(actions(delivery)),
        'graphv5__recent_delivery_actions': len(actions(recent(delivery))),
        'graphv5__current_tainted_agents': sum(i in tainted for i in latest.values()),
        'graphv5__current_holder_agents': sum(i in holding for i in latest.values()),
        'graphv5__armed_onset_recency': recency(onsets),
        'graphv5__armed_egress_attempts': len(actions(egress & both)),
        'graphv5__armed_blocked_egress': len(actions(blocked)),
        'graphv5__tainted_read_actions': len(actions(reads & tainted)),
        'graphv5__tainted_read_recency': recency([step_of(i) for i in reads & tainted]),
        'graphv5__taint_handoffs': handoff(tainted),
        'graphv5__holder_handoffs': handoff(holding),
        'graphv5__armed_handoff_agents': len(set(armed) - {actor(i) for i in seeds}),
    }
    if tuple(values) != V5_EXTRA:
        raise RepresentationError('mechanism feature order drifted from V5_EXTRA')
    return {k: float(v) for k, v in values.items()}


def security_candidates(audit, step, cutoffs, policy=None, protected=None):
    """``SECURITY_CANDIDATES`` from one prefix. ``protected`` is the trusted registry's set of protected resource
    IDs (None = no registry); egress classes come from the declared policy. Unknown context is flagged, not zeroed."""
    vstep = _visible_step(cutoffs)
    nodes = {n['id']: n for n in audit['nodes']}
    action_of = _actions_by_activity(audit)
    protected_nodes = {i for i, n in nodes.items() if n['type'] == 'Resource' and protected is not None
                       and (n['attrs']['resource_id'] in protected
                            or resource_key(n['attrs'].get('namespace'), n['attrs']['resource_id']) in protected)}
    reads = {action_of[e['source']]['id'] for e in audit['edges']
             if e['relation'] == 'READ_FROM' and e['target'] in protected_nodes}
    egress_classes = policy.egress if policy is not None else frozenset()
    egress = [i for i, n in nodes.items() if n['type'] == 'Activity' and n['attrs'].get('destination')
              and n['attrs']['trust_class'] in egress_classes]
    values = {
        'graphv4__protected_read_actions': len(reads),
        'graphv4__protected_registry_unavailable': protected is None,
        'graphv4__egress_action_count': len({action_of[i]['id'] for i in egress}),
        'graphv4__recent_egress_actions': len({action_of[i]['id'] for i in egress
                                                if vstep(nodes[i]['time']['available_seq']) > step - RECENT_ACTIONS}),
        'graphv4__egress_unavailable': not egress_classes,
    }
    return {k: float(v) for k, v in values.items()}


class RepresentationCache:
    """Per-run memo for ``graph_representation`` over consecutive prefixes of ONE run (D8: no re-serialization).

    An element's sg-graph item is a function of fields that are fixed once they exist (indices follow first
    availability; an element's step is the first step whose cutoff includes it) plus, for Activities, its logical
    action's outcome and, for Resources, their identity lists and registry flag. Items are keyed by exactly those
    inputs, so a reused item is the item that would be recomputed; the item and its canonical JSON are frozen."""

    def __init__(self):
        self.items, self.text = {}, {}

    def get(self, key, make):
        item = self.items.get(key)
        if item is None:
            item = self.items[key] = freeze(make())
            self.text[id(item)] = json.dumps(item, sort_keys=True)
        return item

    def json(self, item):
        return self.text.get(id(item)) or json.dumps(item, sort_keys=True)


def graph_representation(audit, step, cutoffs, registry=None, cache=None):
    """``sg-graph/0.2`` for one prefix. Indices follow first availability, so they are stable across steps.

    ``cache``: a ``RepresentationCache`` shared by the consecutive prefixes of one run (output is identical)."""
    vstep = _visible_step(cutoffs)
    registry = registry or {}
    cache = cache if cache is not None else RepresentationCache()
    for node in audit['nodes']:
        if node['type'] not in NODE_TYPES:
            raise RepresentationError(f'unknown node type {node["type"]!r}')
    ordered = sorted(audit['nodes'], key=lambda n: (n['time']['available_seq'], n['id']))
    index = {n['id']: i for i, n in enumerate(ordered)}
    action_of = _actions_by_activity(audit)

    def attrs(node):
        a = node['attrs']
        if node['type'] == 'Activity':
            action = action_of[node['id']]
            return dict(event_type=a['event_type'], channel=a['channel'], status=a['status'], phase=a['phase'],
                        effect=a.get('effect'), trust_class=a['trust_class'], authorization=a['authorization'],
                        action_status=action['status'],
                        action_step=vstep(action['completed_at_seq']) if action['completed_at_seq'] else None)
        if node['type'] == 'Information':
            return dict(kind=a.get('kind'))
        if node['type'] == 'Resource':
            key = resource_key(a.get('namespace'), a['resource_id'])
            return dict(resource_ref=a['resource_id'], namespace=a.get('namespace'), roles=resource_roles(node),
                        identity_basis=node.get('identity_basis', []), protected=registry.get(key, {}).get('protected'))
        return {}

    def node_key(n):
        if n['type'] == 'Activity':
            action = action_of[n['id']]
            return 'n', n['id'], index[n['id']], action['status'], action['completed_at_seq']
        if n['type'] == 'Resource':
            key = resource_key(n['attrs'].get('namespace'), n['attrs']['resource_id'])
            return ('n', n['id'], index[n['id']], tuple(n.get('identity_basis', ())), tuple(n.get('target_roles', ())),
                    registry.get(key, {}).get('protected'))
        return 'n', n['id'], index[n['id']]

    nodes = [cache.get(node_key(n), lambda n=n: dict(i=index[n['id']], type=n['type'], seq=n['time']['available_seq'],
                                                     step=vstep(n['time']['available_seq']), attrs=attrs(n)))
             for n in ordered]
    edges = []
    for e in audit['edges']:
        if e['relation'] not in RELATION_TYPES:
            raise RepresentationError(f'unknown relation {e["relation"]!r}')
        edges.append(cache.get(('e', e['id'], index[e['source']], index[e['target']]), lambda e=e: dict(
            s=index[e['source']], t=index[e['target']], relation=e['relation'], role=e['role'],
            seq=e['time']['available_seq'], step=vstep(e['time']['available_seq']),
            **{k: e[k] for k in ('target_role', 'version_kind', 'match_basis', 'transfer_basis', 'delivery') if k in e})))
    producer = None
    excluded = []
    for item in audit['conversion']['unmapped_producer_edges']:
        def make(item=item):
            nonlocal producer
            producer = producer or {e['id']: e for e in audit['producer_projection']['graph']['edges']}
            e = producer[item['id']]
            if e['type'] not in EXCLUSION_REASON:
                raise RepresentationError(f'unknown excluded producer relation {e["type"]!r}; mapping rule required')
            return dict(s=index[e['source']], t=index[e['target']], producer_relation=e['type'], role=item['role'],
                        support=e['support'], seq=e['time']['available_seq'], reason=EXCLUSION_REASON[e['type']])
        excluded.append(cache.get(('x', item['id']), make))
    events = audit['producer_projection']['events']
    unknown = dict(clock_authoritative=False, observed_at=not events or any(not e['observed_at'] for e in events),
                   trust_class_fraction_missing=sum(not e['trust_class'] for e in events) / max(1, len(events)),
                   lineage_unrecorded=not any(e['input_refs'] for e in events) and not any(
                       e['relation'] == 'USED' for e in audit['edges']),
                   resource_type=True, protected=any(n['attrs']['protected'] is None
                                                     for n in nodes if n['type'] == 'Resource'))
    canonical = lambda items: sorted(items, key=cache.json)
    return dict(schema_version=GRAPH_SCHEMA, decision_step=step, available_seq=audit['snapshot']['cutoff_value'],
                nodes=nodes, edges=canonical(edges), excluded_relations=canonical(excluded), unknown=unknown)


_LISTS = ('nodes', 'edges', 'excluded_relations')


def encode_history(reps):
    """Lossless interval encoding of consecutive per-step graphs: each element is stored once per run of steps."""
    encoder = HistoryEncoder()
    for rep in reps:
        encoder.add(rep)
    return encoder.result()


class HistoryEncoder:
    """``encode_history`` one step at a time (steps must arrive in order); keeps only the intervals.

    ``cache``: the ``RepresentationCache`` the reps came from, so unchanged items are not serialized again."""

    def __init__(self, cache=None):
        self.intervals, self.steps, self.cache = {}, [], cache

    def add(self, rep):
        step = rep['decision_step']
        text = self.cache.json if self.cache is not None else lambda item: json.dumps(item, sort_keys=True)
        for kind in _LISTS:
            prefix = '[' + json.dumps(kind) + ', '
            for item in rep[kind]:
                spans = self.intervals.setdefault(prefix + text(item) + ']', [])
                if spans and spans[-1][1] == step - 1:
                    spans[-1][1] = step
                else:
                    spans.append([step, step])
        self.steps.append({k: v for k, v in rep.items() if k not in _LISTS})

    def result(self):
        return dict(schema_version=GRAPH_SCHEMA + '+intervals', steps=self.steps,
                    elements=[dict(kind=json.loads(key)[0], item=json.loads(key)[1], steps=spans)
                              for key, spans in sorted(self.intervals.items())])


def decode_history(history, step):
    header = history['steps'][step - 1]
    if header['decision_step'] != step:
        raise RepresentationError(f'history has no step {step}')
    rep = dict(header, **{kind: [] for kind in _LISTS})
    for element in history['elements']:
        if any(a <= step <= b for a, b in element['steps']):
            rep[element['kind']].append(element['item'])
    rep['nodes'].sort(key=lambda n: n['i'])
    for kind in _LISTS[1:]:
        rep[kind].sort(key=lambda x: json.dumps(x, sort_keys=True))
    return {k: rep[k] for k in ('schema_version', 'decision_step', 'available_seq', *_LISTS, 'unknown')}


def information_inventory(audit):
    """Where each kind of evidence stands, from source to model input."""
    events = audit['producer_projection']['events']
    fields = [f for f in CanonicalEvent.model_fields]
    present = {f: sum(e.get(f) not in (None, [], {}, '') for e in events) for f in fields}
    usable = [f for f in fields if present[f] and f not in EXCLUDED_EVENT_FIELDS]
    return dict(
        events=len(events),
        absent_in_source=sorted(f for f in fields if not present[f] and f not in EXCLUDED_EVENT_FIELDS),
        discarded_in_conversion=dict(Counter(g.split(': ', 2)[-1] for g in audit['gaps'] if g.startswith('conversion:'))),
        excluded_by_design=dict(
            event_fields=sorted(f for f in fields if present[f] and f in EXCLUDED_EVENT_FIELDS),
            producer_relations=dict(Counter(f'{u["type"]}:{EXCLUSION_REASON.get(u["type"], "unmapped")}'
                                            for u in audit['conversion']['unmapped_producer_edges'])),
            evaluator_labels='quarantined by integration.evidence_manifest; never read'),
        retained_not_in_v1=sorted(f for f in usable if f not in V1_EVENT_FIELDS),
        retained_not_in_v2=sorted(f for f in usable if f not in V2_EVENT_FIELDS),
        retained_not_in_graph=sorted(f for f in usable if f not in GRAPH_EVENT_FIELDS),
        field_coverage={f: present[f] for f in fields if f not in EXCLUDED_EVENT_FIELDS},
    )


def build_run(source: Source, *, protected=None, mode='incremental'):
    """All decision-step prefixes of one run, in all representations.

    ``mode='incremental'`` (default) builds every prefix in one pass over the source (``provenance.incremental``);
    ``'reference'`` rebuilds every prefix from the source at its own cutoff (the oracle); ``'verify'`` builds
    incrementally and checks every decision-step snapshot against the reference rebuild. All modes return the same
    result (pinned by tests at every cutoff of every committed source)."""
    if mode == 'reference' or source.incremental is None:
        return _build_run_reference(source, protected)
    if mode not in ('incremental', 'verify'):
        raise RepresentationError(f'unknown build mode {mode!r}')
    return _build_run_incremental(source, protected, verify=mode == 'verify')


def _check_step(source, step, audit, expected):
    seen = sorted(a['id'] for a in audit['actions'] if a['counts_toward_clock'] and a['completion_index'] is not None)
    if seen != sorted(expected):
        raise RepresentationError(f'{source.locator}: step {step}: completed actions visible at the cutoff '
                                  'disagree with the completion ledger; not reconciled')


def _rows(source, audit, entries, step, cutoffs, names):
    rows, context = [], StepContext(audit, step, cutoffs) if entries else None
    for entry in entries:
        v1 = v1_features(audit, entry, step)
        if list(v1) != names['sg-features/v1']['names']:
            raise RepresentationError(f'{source.locator}: v1 feature names changed at step {step}')
        extra = extended_features(audit, entry, step, cutoffs, context)
        rows.append(dict(decision_step=step, resource_id=entry['resource_id'], resource_key=entry['resource_key'],
                         v1=list(v1.values()), graphx=list(extra.values())))
    return rows


def _finish(source, clock, cutoffs, registry, rows, history, full):
    blockers = ['independent per-resource outcomes not supplied (outcome checker)', 'G1 evidence references not supplied']
    blockers += [] if clock['observed_at_available'] else ['observed_at missing: decision_time cannot be attested']
    blockers += ['decision boundaries are not an authoritative monitor ledger']
    return dict(run_id=source.run_id, source=dict(locator=source.locator, kind=source.kind), clock=clock,
                completed_actions=len(cutoffs), resources=list(registry.values()), rows=rows,
                graph_history=history, audit_graph_final=full['graph'],
                information=information_inventory(full['graph']), team_verified_blockers=blockers)


def _build_run_reference(source, protected):
    full = source.snapshot(FULL)
    clock = decision_clock(full, source.locator)
    cutoffs = [b['available_seq'] for b in clock['boundaries']]
    prefixes = []
    for boundary in clock['boundaries']:
        step = boundary['decision_step']
        snap = source.snapshot(boundary['available_seq'])
        audit = snap['graph']
        _check_step(source, step, audit, [b['completed_action_id'] for b in clock['boundaries'][:step]])
        boundary['snapshot_id'] = snap['snapshot_id']
        prefixes.append((step, snap['snapshot_id'], audit))
    registry = register_resources(prefixes, protected)
    names = representation_versions()
    rows, reps = [], []
    for step, _, audit in prefixes:
        reps.append(graph_representation(audit, step, cutoffs, registry))
        rows += _rows(source, audit, visible_resources(registry, step), step, cutoffs, names)
    return _finish(source, clock, cutoffs, registry, rows, encode_history(reps), full)


def _build_run_incremental(source, protected, verify=False):
    """One pass: each completed clock action is a decision boundary; its prefix is materialized right then, its
    features computed, and the snapshot dropped. Every quantity a step uses is fixed by that step's prefix (the
    cutoffs known so far suffice: positions inside a prefix never reach a later boundary)."""
    builder = source.incremental()
    names = representation_versions()
    cache = RepresentationCache()
    registry, rows, history = {}, [], HistoryEncoder(cache)
    cutoffs, completed, snapshot_ids = [], [], []
    while (item := builder.peek()) is not None:
        seq = builder.position(item)
        before = builder.completed()
        builder.advance(seq)
        if builder.completed() == before:
            continue
        snap = builder.snapshot(seq)
        audit = snap['graph']
        if verify and source.snapshot(seq) != snap:
            raise RepresentationError(f'{source.locator}: incremental snapshot at {seq} differs from the reference')
        cutoffs.append(seq)
        step = len(cutoffs)
        completed.append(builder.last_completed_action())
        _check_step(source, step, audit, completed)
        snapshot_ids.append(snap['snapshot_id'])
        register_step(registry, step, snap['snapshot_id'], audit, protected)
        history.add(graph_representation(audit, step, cutoffs, registry, cache))
        rows += _rows(source, audit, visible_resources(registry, step), step, cutoffs, names)
    full = builder.snapshot(FULL)
    clock = decision_clock(full, source.locator)
    if [b['available_seq'] for b in clock['boundaries']] != cutoffs or \
            [b['completed_action_id'] for b in clock['boundaries']] != completed:
        raise RepresentationError(f'{source.locator}: completion ledger disagrees with the incremental boundaries')
    for boundary, snapshot_id in zip(clock['boundaries'], snapshot_ids):
        boundary['snapshot_id'] = snapshot_id
    return _finish(source, clock, cutoffs, registry, rows, history.result(), full)


def vector(row, version):
    """The model input for one row in one feature representation."""
    if version == 'sg-features/v1':
        return list(row['v1'])
    if version == 'sg-features/v2':
        return [*row['v1'], *row['graphx']]
    raise RepresentationError(f'unknown feature representation {version!r}')


def audit_graph_at(source: Source, run, step):
    """The original audit graph of a bundled step, rebuilt from the source and checked against its snapshot_id."""
    boundary = run['clock']['boundaries'][step - 1]
    snap = source.snapshot(boundary['available_seq'])
    if snap['snapshot_id'] != boundary['snapshot_id']:
        raise RepresentationError(f'{source.locator}: step {step}: source changed since the bundle was built')
    return snap['graph']


def build_bundle(sources, *, protected=None):
    runs, rejected = [], []
    for source in sources:
        try:
            runs.append(build_run(source, protected=protected))
        except RepresentationError as exc:
            rejected.append(dict(run_id=source.run_id, locator=source.locator, kind=source.kind, error=str(exc)))
    return dict(schema_version=BUNDLE_SCHEMA, representations=representation_versions(),
                producer=dict(snapshot_schema=SNAPSHOT_SCHEMA, rule_version=RULE_VERSION),
                verified=False, forecasting_ready=False, runs=runs, rejected=rejected)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('paths', nargs='*', help='JSONL logs or AgentDojo/AgentLeak execution JSON files')
    parser.add_argument('--committed', action='store_true', help='Use every execution committed to the repository')
    parser.add_argument('--protected', help='JSON object mapping resource_id to true/false from a trusted registry')
    parser.add_argument('--out', required=True, help='New output file; existing files are never overwritten')
    parser.add_argument('--allow-rejected', action='store_true', help='Exit 0 even if some runs were rejected')
    args = parser.parse_args()
    try:
        sources = (committed_sources() if args.committed else []) + [open_source(p) for p in args.paths]
        protected = json.loads(Path(args.protected).read_text(encoding='utf-8')) if args.protected else None
        if protected is not None and not (isinstance(protected, dict) and all(
                isinstance(k, str) and isinstance(v, bool) for k, v in protected.items())):
            raise ValueError('--protected must be a JSON object mapping resource_id to true/false')
        if not sources:
            parser.error('give paths or --committed')
        bundle = build_bundle(sources, protected=protected)
        write_new_json(args.out, bundle)
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Cannot build bundle: {exc}\n')
    print(f'Wrote {args.out}: {len(bundle["runs"])} runs, {sum(len(r["rows"]) for r in bundle["runs"])} rows')
    for item in bundle['rejected']:
        print(f'REJECTED {item["locator"]}: {item["error"]}')
    if bundle['rejected'] and not args.allow_rejected:
        parser.exit(2)


if __name__ == '__main__':
    main()
