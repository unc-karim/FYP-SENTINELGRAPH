"""Incremental observation-prefix snapshots: each event is normalized, grouped, projected and converted once.

``IncrementalSnapshots`` consumes one run's events in availability order and materializes, at any non-decreasing
cutoff, a snapshot equal to the full-prefix reference rebuild (``provenance.snapshots``: ``snapshot_jsonl``,
``snapshot_benchmark`` or ``_snapshot(project(events, k), ...)``). The reference stays the oracle; the tests compare
the two at every cutoff of every committed source and of generated adversarial runs.

Why this is the same computation, not a filtered completed graph:

- Every stage is a forward-only state machine (``ActionTracker``, ``MemoryTracker``, ``GraphProjector`` and the
  per-edge conversion rules ``provenance.conversion.map_producer_edge``). Nothing an event adds depends on a later
  event, so the state after the events of a prefix is the reference state of that prefix. No future record is ever
  read before its own position: sources are pulled lazily (``iter_normalize``, ``iter_benchmark_events``).
- Elements never change after they are created (nodes, edges, mappings, events, versions, reads) and are frozen.
  The only state that evolves is per-prefix summary state: logical-action outcomes, a Resource's ``identity_basis``
  / ``target_roles``, and counters. Those are copied on write: an update creates a new frozen object and an earlier
  snapshot keeps the object it was given. A snapshot is therefore immutable and later events cannot alter it.
- Snapshot IDs hash a chain over the selected events (``provenance.snapshots.event_chain``), extended in O(1) per event.

Each event's additions are validated as they are made (the per-edge invariants of ``validate_graph`` /
``validate_audit``); the tests also run the full validators on every incremental snapshot.

Limitations: decision-time (``observed_at``) reconstruction is not supported incrementally; an event arriving
with an availability position at or below one already processed is rejected (replay from the source instead).
"""
from __future__ import annotations

import copy
from bisect import bisect_left
from collections import Counter

from event_normalization.action_history import ActionTracker
from event_normalization.event_schema import CanonicalEvent
from integration.normalization_pipeline import diagnostic_gap
from memory.versioning.memory_versions import MemoryTracker
from provenance.conversion import (NODE_TYPES, PRODUCER_GRAPH_SCHEMA, PRODUCER_SCHEMA, RELATION_RULES, RELATION_TYPES,
                                   RULE_VERSION, SCHEMA_VERSION, TERMINAL, _hash, map_producer_edge,
                                   transfer_links)
from provenance.sidecar_projection import LIMITATIONS as GRAPH_LIMITATIONS
from provenance.sidecar_projection import SCHEMA_VERSION as GRAPH_SCHEMA
from provenance.sidecar_projection import GraphProjector, validate_edge
from provenance.snapshots import EMPTY_CHAIN, LIMITATIONS, MODE, SNAPSHOT_SCHEMA, chain_step, snapshot_id

COVERAGE_REASON = 'Independent resource policy/effect checker and authoritative decision boundaries are not supplied by this conversion.'
OBSERVED_GAP = 'Actual monitor observation timestamps unavailable; only replay prefixes supported.'
REGRESS_GAP = 'Occurrence timestamps regress; retained receipt order instead of sorting by wall clock.'


# ---------------------------------------------------------------- read-only values shared between snapshots

def _blocked(*_args, **_kwargs):
    raise TypeError('snapshot values are immutable; copy.deepcopy() one to obtain a mutable copy')


class FrozenDict(dict):
    """A dict that refuses mutation. Equal to, JSON-serialised like, and deep-copied into a plain dict."""
    __slots__ = ()
    __setitem__ = __delitem__ = clear = pop = popitem = setdefault = update = __ior__ = _blocked

    def __deepcopy__(self, memo):
        return {k: copy.deepcopy(v, memo) for k, v in self.items()}

    def __copy__(self):
        return dict(self)

    def __reduce__(self):
        return dict, (dict(self),)


class FrozenList(list):
    """A list that refuses mutation. Equal to, JSON-serialised like, and deep-copied into a plain list."""
    __slots__ = ()
    __setitem__ = __delitem__ = append = extend = insert = pop = remove = clear = sort = reverse = _blocked
    __iadd__ = __imul__ = _blocked

    def __deepcopy__(self, memo):
        return [copy.deepcopy(v, memo) for v in self]

    def __copy__(self):
        return list(self)

    def __reduce__(self):
        return list, (list(self),)


def freeze(value):
    if isinstance(value, dict):
        return value if type(value) is FrozenDict else FrozenDict({k: freeze(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return value if type(value) is FrozenList else FrozenList(freeze(v) for v in value)
    return value


class SortedById:
    """Items kept sorted by ``key``; insert or replace in place, snapshot as a frozen list (C-level copy)."""

    def __init__(self, key='id'):
        self.key, self.keys, self.items = key, [], []

    def put(self, item):
        k = item[self.key]
        i = bisect_left(self.keys, k)
        if i < len(self.keys) and self.keys[i] == k:
            self.items[i] = item
        else:
            self.keys.insert(i, k)
            self.items.insert(i, item)

    def frozen(self):
        return FrozenList(self.items)

    def __len__(self):
        return len(self.items)


# ---------------------------------------------------------------- the builder

class IncrementalSnapshots:
    """Snapshots of one run, built incrementally from a lazy stream of ("event", event) / ("diagnostic", dict)
    items in availability order. ``snapshot(cutoff)`` takes non-decreasing cutoffs."""

    def __init__(self, stream, *, run_context, source, validate=True):
        self.stream = iter(stream)
        self.run_context = freeze(copy.deepcopy(run_context))
        self.source = freeze(copy.deepcopy(source))
        self.validate = validate
        self.pending = None           # one item of lookahead
        self.pulled = 0               # position of the last item pulled from the stream
        self.exhausted = False
        self.failed = None            # the error of an event that failed part-way (the builder stays failed)
        self.last_cutoff = -1
        # producer state
        self.actions = ActionTracker()
        self.memory = MemoryTracker()
        self.projector = GraphProjector()
        self.run = None
        self.last_seq = 0
        self.last_observed = None
        self.previous_occurred = None
        self.seen_ids = set()
        self.events = []
        self.chain = EMPTY_CHAIN
        self.event_gaps, self.supersedes_gaps, self.diagnostics = [], [], []
        self.missing_observed = self.regressed = False
        self.versions, self.reads = [], []
        self.producer_nodes, self.producer_edges = SortedById(), SortedById()
        self.action_created = []      # frozen public actions in creation order
        self.action_slot = {}         # action id -> index in action_created
        self.actions_by_id = SortedById()
        # audit state
        self.audit_nodes = {}         # id -> current frozen audit node
        self.audit_sorted = SortedById()
        self.audit_edges = SortedById()
        self.audit_edge_ids = set()
        self.edge_event = {}
        self.version_of = {}
        self.resource_basis, self.target_roles = {}, {}
        self.read_records = {}
        self.transfer_links = {}
        self.unmapped = SortedById()
        self.omitted_ids = set()
        self.relation_counts = Counter()
        self.audit_mapping = SortedById('event_id')
        self.read_gaps, self.write_gaps = [], []

    # -- stream

    def peek(self):
        """The next unprocessed stream item (None when the source is exhausted); pulls at most one item.

        A source that fails while producing its next item becomes an ("error", (position, exception)) item at the
        position that item would have had, so it fails exactly the prefixes that include it (``iter_normalize``
        reports the failing record's own position; for contiguous benchmark streams it is the next slot).
        """
        if self.pending is None and not self.exhausted:
            try:
                self.pending = next(self.stream)
            except StopIteration:
                self.exhausted = True
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                self.pending = ('error', (self.pulled + 1, exc))
            if self.pending is not None:
                self.pulled = self.position(self.pending)
        return self.pending

    @staticmethod
    def position(item):
        """Availability position of a stream item."""
        kind, value = item
        if kind == 'diagnostic':
            return value['available_seq']
        if kind == 'error':
            return value[0]
        return value.available_seq if isinstance(value, CanonicalEvent) else value['available_seq']

    def advance(self, cutoff):
        """Process every stream item whose availability position is at most ``cutoff``.

        An event that fails part-way leaves no usable state, so the builder stays failed: every later prefix
        raises the same error, as every later reference rebuild does."""
        if self.failed is not None:
            raise self.failed
        while (item := self.peek()) is not None and self.position(item) <= cutoff:
            kind, value = item
            if kind == 'error':
                raise value[1]  # stays pending: every later prefix fails the same way
            self.pending = None
            if kind == 'diagnostic':
                self.diagnostics.append(freeze(dict(value)))
                continue
            try:
                self.add(value)
            except Exception as exc:
                self.failed = exc
                raise

    # -- one event

    def add(self, raw):
        """Normalize-stage checks of ``project`` plus every downstream stage, for one event."""
        event = CanonicalEvent.model_validate(raw.model_dump() if isinstance(raw, CanonicalEvent) else raw)
        if self.run is not None and event.run_id != self.run:
            raise ValueError('mixed run IDs')
        if event.event_id in self.seen_ids:
            raise ValueError('duplicate canonical event ID')
        if event.available_seq <= self.last_seq:
            raise ValueError('canonical events must have strictly increasing availability sequences')
        if event.observed_at is not None:
            if self.last_observed is not None and self.last_observed > event.observed_at:
                raise ValueError('available_seq conflicts with monitor observation timestamp order')
            self.last_observed = event.observed_at
        self.run = event.run_id
        self.last_seq = event.available_seq
        self.actions.add(event)
        record = self.memory.add(event)
        version = record if record is not None and event.memory.operation == 'write' else None
        read = record if record is not None and event.memory.operation == 'read' else None
        action = self.actions.changed
        mapping, added_nodes = self.projector.add(event, action['id'], version, read)
        dump = freeze(event.model_dump())
        self.events.append(dump)
        self.chain = chain_step(self.chain, dump)
        self.event_gaps += [f'{event.event_id}: {gap}' for gap in event.gaps]
        if event.supersedes_event_id and event.supersedes_event_id not in self.seen_ids:
            self.supersedes_gaps.append(f'{event.event_id}: correction target unavailable; no retroactive join')
        self.seen_ids.add(event.event_id)
        self.missing_observed = self.missing_observed or event.observed_at is None
        if self.previous_occurred and event.occurred_at and self.previous_occurred > event.occurred_at:
            self.regressed = True
        self.previous_occurred = event.occurred_at
        if version is not None:
            self.versions.append(freeze(version))
        if read is not None:
            self.reads.append(freeze(read))
            self.read_records[event.event_id] = read
        self._action(action)
        self._project(event, dump, mapping, added_nodes)

    def _action(self, action):
        public = freeze(ActionTracker.public(action))
        if action['id'] in self.action_slot:
            self.action_created[self.action_slot[action['id']]] = public
        else:
            self.action_slot[action['id']] = len(self.action_created)
            self.action_created.append(public)
        self.actions_by_id.put(public)
        self.current_action = public

    def _project(self, event, dump, mapping, added_nodes):
        projector, seq = self.projector, event.available_seq
        new_nodes = []
        for nid in added_nodes:
            node = projector.nodes[nid] = freeze(projector.nodes[nid])
            if self.validate and (node['time']['available_seq'] > seq or not node['evidence']):
                raise ValueError('future node or missing evidence')
            self.producer_nodes.put(node)
            new_nodes.append(node)
        edges = []
        for eid in mapping['edges']:
            edge = projector.edges[eid] = freeze(projector.edges[eid])
            if self.validate:
                if edge['source'] not in projector.nodes or edge['target'] not in projector.nodes:
                    raise ValueError('dangling graph edge')
                validate_edge(edge, projector.nodes[edge['source']], projector.nodes[edge['target']], seq)
            self.producer_edges.put(edge)
            self.edge_event[eid] = event.event_id
            edges.append(edge)
        projector.mappings[-1] = freeze(mapping)
        if self.validate and (mapping['activity_id'] not in projector.nodes
                              or projector.nodes[mapping['activity_id']]['type'] != 'Activity'):
            raise ValueError('event conservation failed')
        self._convert(event, dump, edges, new_nodes)

    # -- conversion (the same rules as build_audit_graph, applied to this event's producer edges)

    def _convert(self, event, dump, producer_edges, new_nodes):
        changed = set()
        for node in new_nodes:
            if node['type'] not in NODE_TYPES:
                raise ValueError(f'unknown producer node type {node["type"]!r}')
            audit = dict(id=node['id'], type=NODE_TYPES[node['type']], producer_type=node['type'], label=node['label'],
                         attrs=node['attrs'], time=node['time'], evidence=node['evidence'])
            if audit['type'] == 'Resource':
                self.resource_basis[node['id']], self.target_roles[node['id']] = set(), set()
                self.audit_nodes[node['id']] = audit  # frozen below with its identity lists
                changed.add(node['id'])
            else:
                self._put_node(freeze(audit))
        for edge in producer_edges:
            if edge['type'] == 'VERSION_OF':
                self.version_of[edge['source']] = edge
        before = {nid: (len(self.resource_basis[nid]), len(self.target_roles[nid])) for nid in self.resource_basis}
        emitted, omitted = [], set()
        events = {event.event_id: dump}

        def emit(relation, src, dst, origins, **extra):
            event_ids = sorted({self.edge_event[o['id']] for o in origins})
            edge_id = 'sg-prov:edge:' + _hash([RULE_VERSION, relation, src, dst, [o['id'] for o in origins]])
            if edge_id in self.audit_edge_ids:
                raise ValueError('duplicate converted edge ID')
            primary = origins[0]
            converted = freeze(dict(
                id=edge_id, relation=relation, source=src, target=dst,
                origin_edge_ids=[o['id'] for o in origins], origin_relations=[o['type'] for o in origins],
                support=primary['support'], role=primary['attrs'].get('role'), supporting_event_ids=event_ids,
                time=max((o['time'] for o in origins), key=lambda t: t['available_seq']), evidence=primary['evidence'],
                canonical_evidence=[events[i]['evidence'] for i in event_ids], **extra))
            if self.validate:
                self._check_edge(converted, event)
            self.audit_edge_ids.add(edge_id)
            self.audit_edges.put(converted)
            self.relation_counts[relation] += 1
            emitted.append(converted)
            for origin in origins:
                if origin['id'] in self.omitted_ids:
                    raise ValueError('producer edge neither mapped nor reported')

        def omit(origin, reason):
            if origin['id'] in omitted or origin['id'] in self.omitted_ids:
                return
            omitted.add(origin['id'])
            self.omitted_ids.add(origin['id'])
            self.unmapped.put(freeze(dict(id=origin['id'], type=origin['type'], role=origin['attrs'].get('role'),
                                          reason=reason)))

        nodes = self.audit_nodes
        transfer_links(self.transfer_links, producer_edges)
        for edge in producer_edges:  # this event's edges, in edge-ID order (the order is immaterial)
            map_producer_edge(edge, dump, nodes, self.read_records, self.version_of, emit, omit,
                              self.resource_basis, self.target_roles, self.transfer_links)
        if self.validate:
            mapped = {o for e in emitted for o in e['origin_edge_ids']}
            ids = {e['id'] for e in producer_edges}
            if not ids <= (mapped | omitted) or (ids & mapped & omitted):
                raise ValueError('producer edge neither mapped nor reported')
        for nid, sizes in before.items():
            if sizes != (len(self.resource_basis[nid]), len(self.target_roles[nid])):
                changed.add(nid)
        for nid in changed:
            base = {k: v for k, v in self.audit_nodes[nid].items() if k not in ('identity_basis', 'target_roles')}
            self._put_node(freeze(dict(base, identity_basis=sorted(self.resource_basis[nid]),
                                       target_roles=sorted(self.target_roles[nid]))))
        read = self.read_records.get(event.event_id)
        if read is not None:
            if not any(e['relation'] == 'READ_FROM' for e in emitted):
                self.read_gaps.append(f'conversion: {read["event_id"]}: successful memory read has no recorded target '
                                      'resource; no READ_FROM')
            if read['version_id'] is None:
                self.read_gaps.append(f'conversion: {read["event_id"]}: read version unresolved; no USED edge, latest '
                                      'version not assumed')
        if event.channel == 'resource' and event.event_type == 'resource_write' and event.status == 'succeeded' \
                and not event.payload.get('resource_effect'):
            self.write_gaps.append(f'conversion: {event.event_id}: resource write succeeded but no normalized committed '
                                   'effect; no WROTE_TO (Leen normalization extension required)')
        basis = self.current_action['grouping_basis'][self.current_action['event_ids'].index(event.event_id)]
        self.audit_mapping.put(freeze(dict(event_id=event.event_id, activity_id=self.projector.mappings[-1]['activity_id'],
                                           logical_action_id=self.current_action['id'], grouping_basis=basis,
                                           evidence=event.evidence.pointer)))

    def _put_node(self, node):
        self.audit_nodes[node['id']] = node
        self.audit_sorted.put(node)

    def _check_edge(self, edge, event):
        """The per-edge invariants of ``validate_audit`` for one converted edge."""
        if edge['relation'] not in RELATION_TYPES or RELATION_RULES[edge['relation']][0] != 'implemented':
            raise ValueError(f'unknown or blocked relation {edge["relation"]!r}')
        nodes = self.audit_nodes
        if edge['source'] not in nodes or edge['target'] not in nodes:
            raise ValueError('dangling audit edge')
        allowed_src, allowed_dst = RELATION_TYPES[edge['relation']]
        if nodes[edge['source']]['type'] not in allowed_src or nodes[edge['target']]['type'] not in allowed_dst:
            raise ValueError(f'incorrect direction for {edge["relation"]}')
        seq = edge['time']['available_seq']
        if max(nodes[edge['source']]['time']['available_seq'], nodes[edge['target']]['time']['available_seq']) > seq:
            raise ValueError('edge precedes an endpoint')
        if not (edge['evidence'] and edge['canonical_evidence'] and edge['supporting_event_ids']) or seq > event.available_seq:
            raise ValueError('edge without evidence or from the future')
        if edge['relation'] == 'SENT_TO' and not (event.status == 'succeeded' and event.phase in TERMINAL):
            raise ValueError('SENT_TO without an executed (terminal, succeeded) transfer record')

    # -- materialization

    def snapshot(self, cutoff):
        """The snapshot at availability cutoff ``cutoff`` (equal to the reference rebuild of that prefix)."""
        if type(cutoff) is not int or cutoff < 0:
            raise ValueError('cutoff must be a nonnegative integer')
        if cutoff < self.last_cutoff:
            raise ValueError('incremental snapshots take non-decreasing cutoffs; rebuild from the source to go back')
        self.advance(cutoff)
        self.last_cutoff = cutoff
        events = FrozenList(self.events)
        diagnostics = FrozenList(d for d in self.diagnostics if d['available_seq'] <= cutoff)
        gaps = [*self.event_gaps, *self.actions.gaps, *self.memory.gaps, *self.projector.gaps, *self.supersedes_gaps]
        gaps += [OBSERVED_GAP] if self.missing_observed else []
        gaps += [REGRESS_GAP] if self.regressed else []
        gaps += [diagnostic_gap(d) for d in diagnostics]
        coverage = FrozenDict(normalization_valid=True,
                              observed_timing_complete=not self.missing_observed if self.events else False,
                              forecasting_eligible=False, reason=COVERAGE_REASON)
        clock_basis = self.actions.clock_basis()
        memory = FrozenDict(versions=FrozenList(self.versions), reads=FrozenList(self.reads),
                            gaps=FrozenList(self.memory.gaps))
        graph = FrozenDict(schema_version=GRAPH_SCHEMA, run_id=self.run, prefix_t=cutoff, basis='observation_prefix_replay',
                           nodes=self.producer_nodes.frozen(), edges=self.producer_edges.frozen(),
                           event_mapping=FrozenList(self.projector.mappings), gaps=FrozenList(self.projector.gaps),
                           limitations=FrozenList(GRAPH_LIMITATIONS))
        envelope = FrozenDict(schema_version=PRODUCER_SCHEMA, cutoff=cutoff, decision_time=None, events=events,
                              actions=FrozenList(self.action_created), event_actions=FrozenDict(self.actions.assignments),
                              clock_basis=clock_basis, memory=memory, graph=graph, gaps=FrozenList(gaps),
                              diagnostics=diagnostics, coverage=coverage)
        if self.events and self.run_context['run_id'] != self.run:
            raise ValueError('event run_id does not match run_context.run_id')
        relations = FrozenDict({name: FrozenDict(status=status, rule=rule, emitted=self.relation_counts[name])
                                for name, (status, rule) in RELATION_RULES.items()})
        audit = FrozenDict(
            schema_version=SCHEMA_VERSION, producer_schema=PRODUCER_SCHEMA, producer_graph_schema=PRODUCER_GRAPH_SCHEMA,
            rule_version=RULE_VERSION, run_context=self.run_context,
            snapshot=FrozenDict(mode='offline_observation_prefix', cutoff_kind='available_seq', cutoff_value=cutoff,
                                clock_basis=clock_basis, decision_time=None),
            nodes=self.audit_sorted.frozen(), edges=self.audit_edges.frozen(), event_mapping=self.audit_mapping.frozen(),
            actions=self.actions_by_id.frozen(),
            conversion=FrozenDict(relations=relations, unmapped_producer_edges=self.unmapped.frozen()),
            gaps=FrozenList([*gaps, *self.read_gaps, *self.write_gaps]), coverage=coverage, forecasting_ready=False,
            producer_projection=envelope)
        return dict(
            schema_version=SNAPSHOT_SCHEMA, snapshot_id=snapshot_id(self.run_context['run_id'], cutoff, self.chain),
            mode=MODE, live_monitoring_history=False, run_context=self.run_context, source=self.source,
            cutoff=FrozenDict(kind='available_seq', requested=cutoff,
                              selected_available_seq=self.events[-1]['available_seq'] if self.events else 0,
                              selected_events=len(self.events)),
            counts=FrozenDict(nodes=len(self.audit_sorted), edges=len(self.audit_edges),
                              relations=FrozenDict({n: r['emitted'] for n, r in relations.items()})),
            memory=memory, gaps=audit['gaps'], coverage=coverage, forecasting_ready=False,
            limitations=FrozenList(LIMITATIONS), graph=audit)

    def completed(self):
        """Number of completed clock actions so far (each one is a decision boundary candidate)."""
        return self.actions.completed

    def last_completed_action(self):
        """ID of the action the last processed event completed (call right after ``completed()`` increased)."""
        action = self.actions.changed
        if action is None or action['completion_index'] is None or action['completed_at_seq'] != self.last_seq:
            raise ValueError('the last event completed no clock action')
        return action['id']
