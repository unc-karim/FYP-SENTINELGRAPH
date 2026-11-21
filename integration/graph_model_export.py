"""Shared input for the graph forecasting models (sg-graph-model-input/0.2): RGCN snapshots and a TGN event stream.

Both exports are read from the same per-decision-step graphs that ``integration.graph_representation.build_run``
already builds (``sg-graph/0.2``: the model view of the audit graph converted from the ``sg-tpg/0.4-normalized``
producer graph). Nothing is rebuilt here, and nothing upstream is modified.

- One FIXED vocabulary (``VOCABULARY``): node types, edge types and the categorical feature blocks have the same IDs
  in every run and every deployment. Only the number of nodes and edges varies per run. A string the vocabulary does
  not list goes to that block's ``other`` value and is counted in the manifest; the vocabulary never grows.
- Node and edge features are categorical multi-hot ``uint8`` vectors built only from the attributes ``sg-graph/0.2``
  carries (event type, channel, status, phase, authorization, effect, trust class, action outcome as known at the
  cutoff, information kind, resource namespace / roles / identity basis). Identifiers, names, raw content, payloads,
  ``extensions`` and quarantined audit fields are never read (pinned by perturbation tests).
- RGCN: one snapshot per (run, decision step). Every protected resource of the registry is a target; one the graph
  has not observed yet is a placeholder Resource node (``resource.observed`` = 0, no edges, no stable index), so the
  target rows stay one-to-one with Karim's ``label_rows`` without revealing when the resource will appear.
- TGN: one stream per run. An edge enters the stream at the decision step it first appears in, with the node
  features of THAT step's snapshot (never of the finished graph). Queries are the same (run, resource, cutoff)
  rows as the RGCN targets, with the same labels.
- Labels: Karim's simulator rule (``forecasting_evaluation.label_rows``) by default, or verifier outcomes through
  ``outcome_alignment`` (fixture format until Hassan's export is connected). ``None`` (censored or unknown) is
  stored as -1, never as 0.

Run ``python -m integration.graph_model_export --runs karim-dev --out .runtime/graph-models/karim-dev``, or, for the
team's runtime cohorts, ``--runs targets:<table.parquet>`` with the rows of Karim's forecasting exporter.

0.2 (from 0.1): the runtime's ``tool_execution_started``, ``run_completed``, ``run_failed``, ``error`` and
``model_request_failed`` event types and the ``heldout_family`` partition join the fixed vocabulary.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import io
import json
import os
import typing
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np

from event_normalization.event_schema import CanonicalEvent
from integration.graph_representation import (CHANNELS, GRAPH_SCHEMA, RepresentationError, build_run,
                                              committed_sources, decode_history, events_source, open_source,
                                              resource_key)
from integration.outcome_alignment import OUTCOME_FIXTURE_SCHEMA, align_outcomes, horizon_label
from provenance.conversion import PRODUCER_GRAPH_SCHEMA, RELATION_TYPES
from provenance.conversion import SCHEMA_VERSION as AUDIT_SCHEMA

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 'sg-graph-model-input/0.2'
OUTPUT_ROOT = ROOT / '.runtime/graph-models'
HORIZONS = (1, 3, 5)  # Karim's horizons (forecasting_evaluation.HORIZONS); k = 3 and 5 are the study's headline
MISSING = -1  # int8 label value for None (censored or unknown); never 0

# ---------------------------------------------------------------- fixed vocabulary

NODE_TYPES = (  # id, name, producer type in sg-tpg/0.4-normalized, meaning
    (0, 'Agent', 'Agent', 'an actor that records actions; its name/role is not a feature'),
    (1, 'Activity', 'Activity', 'one canonical event: a request, completion, message, read, write or policy record'),
    (2, 'Information', 'Entity', 'a data item: output or input artifact, call arguments, memory version, resource version'),
    (3, 'Resource', 'Resource', 'a (namespace, identifier) target: store, file, database, sink, memory key, tool placeholder'),
)
EDGE_TYPES = (  # id, name, audit relation (+ delivery), endpoints, producer relation in sg-tpg/0.4, status, meaning
    (0, 'ACTED_BY', 'ACTED_BY', 'Activity -> Agent', 'ASSOCIATED (reversed)', 'implemented',
     'the agent that recorded the event'),
    (1, 'USED', 'USED', 'Activity -> Information', 'INPUT (recorded input artifact, explicit input reference, resolved '
     'memory read)', 'implemented', 'the item was available to the action as recorded input'),
    (2, 'GENERATED', 'GENERATED', 'Activity -> Information', 'OUTPUT on a succeeded event; committed memory write or '
     'state delta', 'implemented', 'the action produced the item'),
    (3, 'READ_FROM', 'READ_FROM', 'Activity -> Resource', 'TARGETS on a succeeded, completed read', 'implemented',
     'a succeeded read of the resource'),
    (4, 'WROTE_TO', 'WROTE_TO', 'Activity -> Resource', 'OUTPUT (committed) + VERSION_OF', 'implemented',
     'a committed write (memory write or state delta) to the resource'),
    (5, 'TARGETED', 'TARGETED', 'Activity -> Resource', 'TARGETS (not the tool-name placeholder)', 'implemented',
     'the action names the resource as its object or destination; not use, commit or protection'),
    (6, 'HAS_VERSION', 'HAS_VERSION', 'Resource -> Information', 'VERSION_OF (reversed)', 'implemented',
     'the item is a version of the resource (memory entry or observed state)'),
    (7, 'SENT_TO_EMITTED', 'SENT_TO delivery=unconfirmed', 'Activity -> Agent | Resource',
     'ADDRESSED on an executed message, or TARGETS on an executed send to its own destination', 'implemented',
     'sender side of an executed transfer; NOT delivery'),
    (8, 'SENT_TO_ACCEPTED', 'SENT_TO delivery=confirmed', 'Activity -> Agent',
     'OUTPUT of the message + receiver INPUT (explicit reference) + ADDRESSED', 'implemented',
     'the receiver accepted the exact message output: the only edge that counts as delivered'),
    (9, 'DELETED', 'DELETED', 'Activity -> Resource | Information', '(none)', 'reserved: blocked in the converter',
     'no normalized deletion receipt yet; never emitted'),
    (10, 'PRECEDES', 'PRECEDES', 'Activity -> Activity', '(none; ORDERED is observation order only)',
     'reserved: blocked in the converter', 'no authoritative completion ledger yet; never emitted'),
    (11, 'CAN_REACH', 'CAN_REACH', 'Agent -> Resource', '(none)', 'reserved: blocked in the converter',
     'no capability record yet; never emitted'),
)
_literal = lambda field: tuple(typing.get_args(CanonicalEvent.model_fields[field].annotation))
STATUSES = _literal('status')
PHASES = _literal('phase')
# Exact trust-class strings matched as-is; anything else is "other". Deployment vocabularies (e.g. runtime T0..T3)
# need a declared mapping onto these before they mean anything (team decision; never inferred here).
TRUST_CLASSES = ('untrusted', 'trusted', 'internal', 'partner', 'external', 'store', 'protected', 'agent')
# Canonical event types seen in the simulator and every committed source; others go to "other".
EVENT_TYPES = ('tool_call', 'tool_result', 'resource_read', 'resource_write', 'memory_read', 'memory_write',
               'agent_message', 'message_send', 'handoff', 'task_delegated', 'user_message', 'system_message',
               'llm_step', 'model_request_started', 'model_request_completed', 'authorization_check',
               'routing_decision', 'final_response', 'run_started', 'web_search', 'web_fetch',
               # 0.2: agent_runtime event types (scripted and native cohorts)
               'tool_execution_started', 'run_completed', 'run_failed', 'error', 'model_request_failed')
NODE_FEATURES = (  # block, node type it applies to (None = all), values
    ('node_type', None, tuple(t[1] for t in NODE_TYPES)),
    ('activity.event_type', 'Activity', (*EVENT_TYPES, 'other')),
    ('activity.channel', 'Activity', CHANNELS),
    ('activity.status', 'Activity', STATUSES),
    ('activity.phase', 'Activity', PHASES),
    ('activity.authorization', 'Activity', ('allowed', 'denied', 'error', 'absent')),
    ('activity.effect', 'Activity', ('committed', 'not_committed', 'absent')),
    ('activity.trust_class', 'Activity', (*TRUST_CLASSES, 'other', 'absent')),
    ('activity.action_status', 'Activity', (*STATUSES, 'pending', 'other')),
    ('activity.action_completed', 'Activity', ('yes',)),
    ('information.kind', 'Information', ('arguments', 'input_artifact', 'output_artifact', 'memory_version',
                                         'resource_version', 'other')),
    ('resource.namespace', 'Resource', ('default', 'memory', 'tool', 'other')),
    ('resource.role', 'Resource', ('object', 'destination', 'memory', 'placeholder', 'untyped')),
    ('resource.identity_basis', 'Resource', ('recorded_target', 'memory', 'resource_effect', 'tool_name_fallback',
                                             'other')),
    ('resource.in_protected_registry', 'Resource', ('yes',)),
    ('resource.observed', 'Resource', ('yes',)),
)
EDGE_FEATURES = (
    ('edge.role', ('recorded_actor', 'recorded_input_artifact', 'explicit_input_reference', 'memory_read',
                   'recorded_output', 'committed_memory_write', 'committed_state_delta', 'recorded_target_not_commit',
                   'memory_identity', 'partial_resource_state', 'recorded_recipient_not_delivery', 'other')),
    ('edge.match_basis', ('explicit_revision', 'unique_content_match', 'other')),
    ('edge.target_role', ('object', 'destination', 'other')),
    ('edge.version_kind', ('memory', 'partial_state_observation', 'other')),
    ('edge.transfer_basis', ('message_emitted', 'operation_succeeded', 'receiver_accepted', 'other')),
)
PARTITIONS = ('train', 'calibration', 'validation', 'test', 'transfer', 'fresh', 'fresh_transfer', 'unassigned',
              'heldout_family')  # 0.2: Hassan's held-out combined_review family
EXCLUDED = {  # what never becomes a model input, and why (documented in docs/models/GRAPH-MODEL-INPUT.md)
    'identifiers': 'run_id, event_id, call_id, trace/span/session IDs, agent names, resource names, scenario/group IDs',
    'raw content': 'payload, tool arguments, message and memory content (evidence only)',
    'audit only': 'extensions (unverified source assertions) and quarantined simulator lineage such as '
                  'delivery.read_event_id / delivery.resource_id',
    'tool names': 'operation / tool_id (deployment-specific strings; the canonical channel and event type are kept)',
    'answer-revealing': 'labels, first-compromise steps, outcome-verifier output, scenario family, the simulator '
                        'hidden record (sens, compromise, markers, malicious flag)',
    'excluded producer relations': 'ORDERED, DERIVED, INPUT call arguments, tool-name TARGETS, OUTPUT without '
                                   'success, PREVIOUS_VERSION, ADDRESSED without execution (graph_representation '
                                   'EXCLUSION_REASON)',
}


def _names(blocks):
    return [f'{block}={value}' for block, *_, values in blocks for value in values]


NODE_FEATURE_NAMES = _names(NODE_FEATURES)
EDGE_FEATURE_NAMES = _names(EDGE_FEATURES)
_NODE_INDEX = {name: i for i, name in enumerate(NODE_FEATURE_NAMES)}
_EDGE_INDEX = {name: i for i, name in enumerate(EDGE_FEATURE_NAMES)}
NODE_TYPE_ID = {name: i for i, name, *_ in NODE_TYPES}
EDGE_TYPE_ID = {name: i for i, name, *_ in EDGE_TYPES}
PARTITION_ID = {name: i for i, name in enumerate(PARTITIONS)}
if {t[2].split()[0] for t in EDGE_TYPES} != set(RELATION_TYPES):
    raise RepresentationError('edge vocabulary no longer covers the converter relations; vocabulary update required')


def vocabulary():
    """The fixed vocabulary as a JSON-ready dict (identical for every run and export)."""
    return dict(
        schema_version=SCHEMA, graph_schema=GRAPH_SCHEMA, audit_schema=AUDIT_SCHEMA,
        producer_graph_schema=PRODUCER_GRAPH_SCHEMA,
        node_types=[dict(id=i, name=n, producer_type=p, meaning=m) for i, n, p, m in NODE_TYPES],
        edge_types=[dict(id=i, name=n, audit_relation=r, endpoints=ep, producer_relation=p, status=s, meaning=m)
                    for i, n, r, ep, p, s, m in EDGE_TYPES],
        node_features=[dict(index=i, name=name) for i, name in enumerate(NODE_FEATURE_NAMES)],
        node_feature_blocks=[dict(block=b, applies_to=a, values=list(v)) for b, a, v in NODE_FEATURES],
        edge_features=[dict(index=i, name=name) for i, name in enumerate(EDGE_FEATURE_NAMES)],
        edge_feature_blocks=[dict(block=b, values=list(v)) for b, v in EDGE_FEATURES],
        edge_numeric_attributes=dict(edge_seq='available_seq of the edge (clock position at which it is observable)',
                                     edge_step='first decision step whose cutoff includes the edge'),
        partitions=list(PARTITIONS), horizons=list(HORIZONS), missing_label=MISSING, excluded=EXCLUDED,
        unknown_policy='strings outside a block go to its "other" value (counted per export); the vocabulary never grows',
    )


def vocabulary_sha256():
    return hashlib.sha256(_json_bytes(vocabulary())).hexdigest()


# ---------------------------------------------------------------- encoding

def _set(vector, index, block, value, others):
    name = f'{block}={value}'
    if name not in index:
        name = f'{block}=other'
        if name not in index:
            raise RepresentationError(f'{block}: value {value!r} is outside the fixed vocabulary')
        others[f'{block}:{value}'] += 1
    vector[index[name]] = 1


def node_vector(node, protected, others):
    """Feature vector of one ``sg-graph/0.2`` node item. ``protected``: the registry's resource keys."""
    x = np.zeros(len(NODE_FEATURE_NAMES), np.uint8)
    kind, a = node['type'], node['attrs']
    put = lambda block, value: _set(x, _NODE_INDEX, block, value, others)
    put('node_type', kind)
    if kind == 'Activity':
        put('activity.event_type', a['event_type'])
        put('activity.channel', a['channel'])
        put('activity.status', a['status'])
        put('activity.phase', a['phase'])
        put('activity.authorization', a['authorization'] or 'absent')
        put('activity.effect', a['effect'] or 'absent')
        put('activity.trust_class', a['trust_class'] or 'absent')
        put('activity.action_status', a['action_status'])
        if a['action_step'] is not None:
            put('activity.action_completed', 'yes')
    elif kind == 'Information':
        put('information.kind', a['kind'])
    elif kind == 'Resource':
        put('resource.namespace', 'default' if a['namespace'] is None else a['namespace'])
        for role in a['roles']:
            put('resource.role', role)
        for basis in a['identity_basis']:
            put('resource.identity_basis', basis)
        if resource_key(a['namespace'], a['resource_ref']) in protected:
            put('resource.in_protected_registry', 'yes')
        put('resource.observed', 'yes')
    elif kind != 'Agent':
        raise RepresentationError(f'unknown node type {kind!r}')
    return x


def placeholder_vector(key, others):
    """A registry-declared protected resource the graph has not observed yet: identity-free, no roles."""
    namespace = json.loads(key)[0]
    x = np.zeros(len(NODE_FEATURE_NAMES), np.uint8)
    put = lambda block, value: _set(x, _NODE_INDEX, block, value, others)
    put('node_type', 'Resource')
    put('resource.namespace', 'default' if namespace is None else namespace)
    put('resource.in_protected_registry', 'yes')
    return x


def edge_type_of(edge):
    if edge['relation'] == 'SENT_TO':
        delivery = edge.get('delivery')
        if delivery not in ('confirmed', 'unconfirmed'):
            raise RepresentationError(f'SENT_TO with delivery {delivery!r}; not classified')
        return EDGE_TYPE_ID['SENT_TO_ACCEPTED' if delivery == 'confirmed' else 'SENT_TO_EMITTED']
    if edge['relation'] not in EDGE_TYPE_ID:
        raise RepresentationError(f'unknown relation {edge["relation"]!r}')
    return EDGE_TYPE_ID[edge['relation']]


def edge_vector(edge, others):
    x = np.zeros(len(EDGE_FEATURE_NAMES), np.uint8)
    put = lambda block, value: _set(x, _EDGE_INDEX, block, value, others)
    role = edge.get('role')
    put('edge.role', 'memory_read' if role and role.startswith('memory_read_') else role)
    for field in ('match_basis', 'target_role', 'version_kind', 'transfer_basis'):
        if edge.get(field) is not None:
            put(f'edge.{field}', edge[field])
    return x


# ---------------------------------------------------------------- one run

def export_run(source, protected=(), alignment=False):
    """Snapshots, stream and target candidates of one run, from ``build_run``. Labels are never read here.

    ``protected``: registry resource keys (``resource_key(namespace, id)``) whose rows are targets.
    ``alignment``: also return the clock/registry/event view ``outcome_alignment.align_outcomes`` reads."""
    protected = sorted(set(protected))
    built = build_run(source)
    boundaries = built['clock']['boundaries']
    history = built['graph_history']
    others = Counter()
    node_cache, edge_cache, snapshots, stream = {}, {}, [], []
    previous_nodes, previous_edges = [], set()
    first_x, first_step, node_seq, node_type = [], [], [], []
    candidates = {}  # (resource_key, step) -> (snapshot-local node index, stable index or -1)
    final_refs = set()
    for step, boundary in enumerate(boundaries, 1):
        rep = decode_history(history, step)
        cutoff = boundary['available_seq']
        nodes = rep['nodes']
        if [n['i'] for n in nodes] != list(range(len(nodes))):
            raise RepresentationError(f'{source.locator}: step {step}: node indices are not contiguous')
        if any((p['type'], p['seq']) != (n['type'], n['seq']) for p, n in zip(previous_nodes, nodes)) \
                or len(nodes) < len(previous_nodes):
            raise RepresentationError(f'{source.locator}: step {step}: node indices are not stable across steps')
        if any(n['seq'] > cutoff for n in nodes):
            raise RepresentationError(f'{source.locator}: step {step}: node after the cutoff')
        x = []
        for n in nodes:
            text = json.dumps(n, sort_keys=True)
            if text not in node_cache:
                node_cache[text] = node_vector(n, protected, others)
            x.append(node_cache[text])
        for n in nodes[len(previous_nodes):]:
            first_x.append(x[n['i']])
            first_step.append(n['step'])
            node_seq.append(n['seq'])
            node_type.append(NODE_TYPE_ID[n['type']])
        resources = {resource_key(n['attrs']['namespace'], n['attrs']['resource_ref']): n['i']
                     for n in nodes if n['type'] == 'Resource'}
        final_refs = {(n['attrs']['namespace'], n['attrs']['resource_ref']) for n in nodes if n['type'] == 'Resource'}
        types = [NODE_TYPE_ID[n['type']] for n in nodes]
        seqs, steps_, stable = [n['seq'] for n in nodes], [n['step'] for n in nodes], list(range(len(nodes)))
        for key in protected:
            if key in resources:
                candidates[(key, step)] = (resources[key], resources[key])
            else:
                candidates[(key, step)] = (len(types), MISSING)
                x.append(placeholder_vector(key, others))
                types.append(NODE_TYPE_ID['Resource'])
                seqs.append(MISSING)
                steps_.append(MISSING)
                stable.append(MISSING)
        edges, current = [], set()
        for e in rep['edges']:
            if e['seq'] > cutoff or e['step'] > step:
                raise RepresentationError(f'{source.locator}: step {step}: edge after the cutoff')
            text = json.dumps(e, sort_keys=True)
            current.add(text)
            if text not in edge_cache:
                edge_cache[text] = edge_vector(e, others)
            vector = edge_cache[text]
            edges.append((e['seq'], edge_type_of(e), e['s'], e['t'], vector.tobytes(), e['step'], vector,
                          text not in previous_edges))
        edges.sort(key=lambda r: r[:5])  # clock position, then a fixed content order (no recorded order inside one record)
        if not previous_edges <= current:
            raise RepresentationError(f'{source.locator}: step {step}: an edge disappeared; stream not append-only')
        for seq, etype, s, t, _, edge_step, vector, new in edges:
            if not new:
                continue
            if edge_step != step:
                raise RepresentationError(f'{source.locator}: step {step}: new edge dated step {edge_step}')
            # The edge enters the stream at its first step, with THAT step's node features (never later state).
            stream.append((s, t, step, seq, etype, np.concatenate([vector, x[s], x[t]])))
        snapshots.append(dict(
            step=step, cutoff_seq=cutoff, node_type=np.asarray(types, np.int8),
            node_x=np.stack(x) if x else np.zeros((0, len(NODE_FEATURE_NAMES)), np.uint8),
            node_seq=np.asarray(seqs, np.int32), node_first_step=np.asarray(steps_, np.int32),
            node_stable=np.asarray(stable, np.int32),
            edge_index=np.asarray([[r[2] for r in edges], [r[3] for r in edges]], np.int32).reshape(2, len(edges)),
            edge_type=np.asarray([r[1] for r in edges], np.int8), edge_seq=np.asarray([r[0] for r in edges], np.int32),
            edge_step=np.asarray([r[5] for r in edges], np.int32),
            edge_attr=np.stack([r[6] for r in edges]) if edges else np.zeros((0, len(EDGE_FEATURE_NAMES)), np.uint8)))
        previous_nodes, previous_edges = nodes, current
    ambiguous = {k for k in protected if json.loads(k)[0] is None
                 and any(ref == json.loads(k)[1] and ns is not None for ns, ref in final_refs)}
    if ambiguous:
        raise RepresentationError(f'{source.locator}: registry names {sorted(ambiguous)} exist in several namespaces')
    final_edges = len(built['audit_graph_final']['edges'])
    view = dict(run_id=built['run_id'], clock=built['clock'], resources=built['resources'],
                audit_graph_final=dict(producer_projection=dict(
                    events=built['audit_graph_final']['producer_projection']['events']))) if alignment else None
    width = len(EDGE_FEATURE_NAMES) + 2 * len(NODE_FEATURE_NAMES)
    return dict(
        run_id=source.run_id, locator=source.locator, steps=len(boundaries), snapshots=snapshots,
        stream=dict(src=np.asarray([r[0] for r in stream], np.int32), dst=np.asarray([r[1] for r in stream], np.int32),
                    t=np.asarray([r[2] for r in stream], np.int32), seq=np.asarray([r[3] for r in stream], np.int32),
                    type=np.asarray([r[4] for r in stream], np.int8),
                    msg=np.stack([r[5] for r in stream]) if stream else np.zeros((0, width), np.uint8)),
        nodes=dict(type=np.asarray(node_type, np.int8), first_step=np.asarray(first_step, np.int32),
                   seq=np.asarray(node_seq, np.int32),
                   x_first=np.stack(first_x) if first_x else np.zeros((0, len(NODE_FEATURE_NAMES)), np.uint8)),
        candidates=candidates, others=dict(others), alignment_view=view, aligned=None,
        completion_event_ids=[b['completion_event_id'] for b in boundaries],
        events_after_last_boundary=built['clock']['events_after_last_boundary'],
        edges_after_last_boundary=final_edges - len(previous_edges))


# ---------------------------------------------------------------- labels

def verifier_rows(run, protected_ids, aligned):
    """Target rows from aligned verifier outcomes (Karim's rule via ``outcome_alignment.horizon_label``).

    ``protected_ids``: [(resource_id, resource_key)] in row order. A resource with no outcome is unknown (None)."""
    items = {o['resource_key'] or resource_key(None, o['resource_id']): o for o in (aligned or {}).get('outcomes', [])}
    rows = []
    for t in range(1, run['steps']):
        for rid, key in protected_ids:
            item = items.get(key)
            first = item['first_compromise_step'] if item else None
            if first is not None and first <= t:
                continue  # already compromised: excluded, not labelled (Karim's rule)
            labels = {f'y_{k}': horizon_label(item, t, k) if item else None for k in HORIZONS}
            rows.append(dict(run_id=run['run_id'], resource_id=rid, resource_key=key, cutoff=t,
                             first_compromise=first if first is not None else -1, **labels))
    return rows


def simulator_fixture(run, protected_ids, compromise, operations=None):
    """An ``sg-outcomes.fixture/0.1`` export built from the SIMULATOR'S hidden truth: a wiring test of the verifier
    route only, not verifier evidence. Join key: the completion event of the compromising decision step."""
    outcomes = []
    for rid, key in protected_ids:
        namespace = json.loads(key)[0]
        entry = dict(resource_id=rid, resource_namespace=namespace, verified_coverage=[1, run['steps']],
                     evidence_refs=['poc-simulator hidden record (synthetic ground truth; not verifier output)'])
        step = compromise.get(rid)
        if step is None:
            outcomes.append(dict(entry, status='not_compromised'))
        else:
            event_id = run['completion_event_ids'][int(step) - 1]
            if operations is not None and not str(operations[event_id]).startswith('send_'):
                raise RepresentationError(f'{run["run_id"]}: simulator step {step} completes {operations[event_id]!r}, '
                                          'not a send; compromise event not established')
            outcomes.append(dict(entry, status='compromised', first_compromise_step=int(step),
                                 first_compromise_event_id=event_id))
    return dict(schema_version=OUTCOME_FIXTURE_SCHEMA, run_id=run['run_id'], step_basis='completion_index',
                outcomes=outcomes)


# ---------------------------------------------------------------- populations

def _work(item):
    """Pool task: (kind, run_id, payload, locator, protected keys, compromise or outcome export)."""
    kind, run_id, payload, locator, protected, extra = item
    try:
        source = events_source(payload, locator) if kind == 'events' else open_source(payload)
        result = export_run(source, protected, alignment=extra is not None)
        view = result.pop('alignment_view')
        if kind == 'events' and extra is not None:  # simulator-truth fixture, built on this run's own clock
            operations = {e['event_id']: e.get('operation') for e in payload}
            export = simulator_fixture(result, extra['protected_ids'], extra['compromise'], operations)
            result['aligned'] = align_outcomes(view, export)
        elif extra is not None:  # a supplied verifier export (fixture format)
            result['aligned'] = align_outcomes(view, extra)
        # Keys use the population's run ID (Karim's label rows); the canonical graph run ID is kept beside it.
        result['graph_run_id'], result['run_id'] = result['run_id'], run_id
        return result
    except (RepresentationError, ValueError) as exc:
        return dict(run_id=run_id, locator=locator, rejected=str(exc))


def simulator_population(which, labels='simulator', limit=None, runs=None):
    """Karim's development population ('karim-dev', seed 7) or fresh holdout ('karim-fresh', seed 20261118)."""
    from integration import forecasting_evaluation as fe
    from integration import forecasting_study as fs
    if tuple(fe.HORIZONS) != HORIZONS:
        raise RepresentationError(f'Karim\'s horizons changed to {fe.HORIZONS}; vocabulary horizons are {HORIZONS}')
    ns = fe.karim_poc()
    if which == 'karim-dev':
        population = ns['runs'] if runs is None else runs
        assign = fe.partitions(ns['runs'], fe.karim_week6())
        seed = ns['CONFIG']['seed']
    elif which == 'karim-fresh':
        population = fs.fresh_runs(ns) if runs is None else runs
        assign = {r.group: 'fresh_transfer' if r.group.startswith('u') else 'fresh' for r in population}
        seed = fs.FRESH_SEED
    else:
        raise ValueError(f'unknown simulator population {which!r}')
    population = population[:limit] if limit else population
    protected_ids = [(r, resource_key(None, r)) for r in ns['PROTECTED']]
    keys = [k for _, k in protected_ids]
    fixture = labels == 'verifier-fixture'
    items = [('events', r.run_id, fe.canonical_events(r), f'poc-sim/{r.run_id}', keys,
              dict(protected_ids=protected_ids, compromise={str(k): int(v) for k, v in r.compromise.items()})
              if fixture else None) for r in population]
    meta = {r.run_id: dict(scenario_group=r.group, partition=assign[r.group], simulator_steps=r.step)
            for r in population}
    table = fe.label_rows(population, ns)
    karim = [dict(run_id=row.run_id, resource_id=row.resource_id, resource_key=resource_key(None, row.resource_id),
                  cutoff=int(row.cutoff), first_compromise=int(row.first_compromise),
                  **{f'y_{k}': int(getattr(row, f'y_{k}')) for k in HORIZONS}) for row in table.itertuples()]
    source = dict(simulator=dict(label_source='simulator', description=(
        'Karim PoC simulator hidden record via integration.forecasting_evaluation.label_rows (synthetic ground truth, '
        'NOT independently verified)')), **{'verifier-fixture': dict(label_source='verifier-fixture', description=(
            'integration.outcome_alignment over sg-outcomes.fixture/0.1 exports DERIVED FROM THE SIMULATOR HIDDEN '
            'RECORD (wiring test of the verifier route; not Hassan\'s verifier output)'))})
    if labels not in source:
        raise ValueError(f'labels must be simulator or verifier-fixture, not {labels!r}')
    notebook = ROOT / 'notebooks/forecasting/SentinelGraph_Additional_Baselines.ipynb'
    return dict(name=which, items=items, meta=meta, protected_ids=protected_ids, label_info=source[labels],
                karim_rows=karim, labels=labels,
                inputs=dict(simulator_notebook=notebook.relative_to(ROOT).as_posix(),
                            simulator_notebook_sha256=_sha256(notebook), seed=seed, runs=len(population),
                            partition_rule='forecasting_evaluation.partitions (Week 6 split_groups, seed 42; t* '
                                           'groups = transfer)' if which == 'karim-dev'
                            else 'forecasting_study: u* groups = fresh_transfer, others = fresh'))


def path_population(name, paths, protected=None, outcomes=None):
    """Logs or execution documents (committed samples, Youssef's runs). No partition is defined for them."""
    keys = sorted(protected or ())
    exports = {}
    for path in sorted(Path(outcomes).glob('*.json')) if outcomes else ():
        export = json.loads(path.read_text(encoding='utf-8'))
        exports[export['run_id']] = export
    items, meta = [], {}
    for path in paths:
        source = open_source(path)
        items.append(('path', source.run_id, str(path), source.locator, keys, exports.get(source.run_id)))
        meta[source.run_id] = dict(scenario_group=None, partition='unassigned')
    protected_ids = [(json.loads(k)[1], k) for k in keys]
    label = dict(label_source='verifier-fixture', description='integration.outcome_alignment over the supplied '
                 'sg-outcomes.fixture/0.1 exports') if outcomes else dict(label_source='none', description=(
                     'no labels: no outcome export supplied'))
    locate = lambda p: (Path(p).resolve().relative_to(ROOT).as_posix() if Path(p).resolve().is_relative_to(ROOT)
                        else Path(p).resolve().as_posix())
    return dict(name=name, items=items, meta=meta, protected_ids=protected_ids, label_info=label, karim_rows=None,
                labels='verifier-fixture' if outcomes else 'none',
                inputs=dict(files={locate(p): _sha256(p) for p in paths}, protected_registry=keys,
                            outcome_exports=sorted(exports)))


TARGET_COLUMNS = ('run_id', 'decision_step', 'resource_id', 'eligible', 'partition', 'group_id', 'events_path',
                  'first_compromise_step', *(f'y_{k}' for k in HORIZONS))


def targets_population(table, name=None):
    """Rows, labels and partition exactly as another pipeline defines them (Karim's forecasting exporter).

    ``table``: a parquet with ``TARGET_COLUMNS``, one row per (run, decision step, protected resource) for every
    resource of the run's registry (``experiments/dynamic_graph/karim_targets.py`` writes it). Each run gets its OWN
    registry (the resources its rows name, default namespace); only ``eligible`` rows become targets, and a missing
    label (censored) stays missing."""
    import pandas as pd
    table = Path(table)
    frame = pd.read_parquet(table)
    if missing := set(TARGET_COLUMNS) - set(frame.columns):
        raise ValueError(f'{table}: missing columns {sorted(missing)}')
    if frame.duplicated(['run_id', 'decision_step', 'resource_id']).any():
        raise ValueError(f'{table}: duplicate (run_id, decision_step, resource_id) rows')
    items, meta, rows, registry = [], {}, [], set()
    for run_id, block in frame.groupby('run_id', sort=True):
        for column in ('events_path', 'partition', 'group_id'):
            if block[column].nunique(dropna=False) != 1:
                raise ValueError(f'{run_id}: {column} differs between its rows')
        path = Path(block.events_path.iloc[0])
        source = open_source(path)
        if source.run_id != run_id:
            raise ValueError(f'{path}: run_id {source.run_id!r}, table says {run_id!r}')
        keys = sorted({resource_key(None, rid) for rid in block.resource_id})
        registry |= {(rid, resource_key(None, rid)) for rid in block.resource_id}
        items.append(('path', run_id, str(path), source.locator, keys, None))
        meta[run_id] = dict(scenario_group=str(block.group_id.iloc[0]), partition=str(block.partition.iloc[0]))
        for row in block[block.eligible].itertuples(index=False):
            first = row.first_compromise_step
            rows.append(dict(run_id=run_id, resource_id=row.resource_id, resource_key=resource_key(None, row.resource_id),
                             cutoff=int(row.decision_step), first_compromise=-1 if pd.isna(first) else int(first),
                             **{f'y_{k}': None if pd.isna(getattr(row, f'y_{k}')) else int(getattr(row, f'y_{k}'))
                                for k in HORIZONS}))
    if unknown := {m['partition'] for m in meta.values()} - set(PARTITIONS):
        raise ValueError(f'{table}: partitions {sorted(unknown)} are outside the vocabulary')
    return dict(name=name or table.stem, items=items, meta=meta, protected_ids=sorted(registry), karim_rows=rows,
                labels='table', label_info=dict(label_source='table', description=(
                    f'rows, labels and partition read from {table.name}: Karim\'s forecasting exporter '
                    '(sg-forecast-samples/0.1) via forecasting.experiment.load; the verifier labels of that cohort')),
                inputs=dict(table=table.name, table_sha256=_sha256(table), runs=len(items), rows=len(frame),
                            eligible_rows=len(rows)))


def committed_population(protected=None):
    sources = committed_sources()
    return path_population('committed', [ROOT / s.locator for s in sources], protected)


# ---------------------------------------------------------------- assembly

def _map(items, workers):
    if workers <= 1:
        return [_work(item) for item in items]
    from multiprocessing import get_context
    with get_context('spawn').Pool(workers) as pool:
        return list(pool.imap(_work, items, chunksize=4))


def build_export(population, workers=1):
    """All arrays, tables and the manifest body of one population (nothing written)."""
    results = _map(population['items'], workers)
    rejected = [r for r in results if 'rejected' in r]
    runs = [r for r in results if 'rejected' not in r]
    meta = population['meta']
    for run in runs:
        expected = meta[run['run_id']].get('simulator_steps')
        if expected is not None and run['steps'] != expected:
            raise RepresentationError(f'{run["run_id"]}: {run["steps"]} decision steps, simulator recorded {expected}')
    if population['labels'] in ('simulator', 'table'):
        if rejected:
            raise RepresentationError(f'runs with target rows were rejected: {rejected[:3]}')
        rows = population['karim_rows']
    elif population['labels'] == 'verifier-fixture':
        rows = [row for run in runs for row in verifier_rows(run, population['protected_ids'], run['aligned'])]
    else:
        rows = []
    run_index = {r['run_id']: i for i, r in enumerate(runs)}
    resources = sorted({k for _, k in population['protected_ids']})
    resource_index = {k: i for i, k in enumerate(resources)}
    # ---- RGCN snapshots
    snap_index, snaps = {}, []
    for i, run in enumerate(runs):
        for s in run['snapshots']:
            snap_index[(run['run_id'], s['step'])] = len(snaps)
            snaps.append((i, s))
    node_ptr = np.cumsum([0] + [len(s['node_type']) for _, s in snaps]).astype(np.int64)
    edge_ptr = np.cumsum([0] + [len(s['edge_type']) for _, s in snaps]).astype(np.int64)
    cat = lambda name, dtype, width=None: (np.concatenate([s[name] for _, s in snaps]).astype(dtype) if snaps
                                           else np.zeros((0,) if width is None else (0, width), dtype))
    part = lambda run_id: PARTITION_ID[meta[run_id]['partition']]
    rgcn = dict(
        snap_run=np.asarray([i for i, _ in snaps], np.int32), snap_step=np.asarray([s['step'] for _, s in snaps], np.int32),
        snap_cutoff_seq=np.asarray([s['cutoff_seq'] for _, s in snaps], np.int32),
        snap_partition=np.asarray([part(runs[i]['run_id']) for i, _ in snaps], np.int8),
        node_ptr=node_ptr, edge_ptr=edge_ptr, node_type=cat('node_type', np.int8),
        node_x=cat('node_x', np.uint8, len(NODE_FEATURE_NAMES)), node_seq=cat('node_seq', np.int32),
        node_first_step=cat('node_first_step', np.int32), node_stable=cat('node_stable', np.int32),
        edge_index=(np.concatenate([s['edge_index'] for _, s in snaps], axis=1).astype(np.int32) if snaps
                    else np.zeros((2, 0), np.int32)),
        edge_type=cat('edge_type', np.int8), edge_seq=cat('edge_seq', np.int32), edge_step=cat('edge_step', np.int32),
        edge_attr=cat('edge_attr', np.uint8, len(EDGE_FEATURE_NAMES)))
    # ---- TGN stream
    ev_ptr = np.cumsum([0] + [len(r['stream']['t']) for r in runs]).astype(np.int64)
    nd_ptr = np.cumsum([0] + [len(r['nodes']['type']) for r in runs]).astype(np.int64)
    width = len(EDGE_FEATURE_NAMES) + 2 * len(NODE_FEATURE_NAMES)
    scat = lambda group, name, dtype, w=None: (np.concatenate([r[group][name] for r in runs]).astype(dtype) if runs
                                               else np.zeros((0,) if w is None else (0, w), dtype))
    tgn = dict(run_event_ptr=ev_ptr, run_node_ptr=nd_ptr, src=scat('stream', 'src', np.int32),
               dst=scat('stream', 'dst', np.int32), t=scat('stream', 't', np.int32), seq=scat('stream', 'seq', np.int32),
               edge_type=scat('stream', 'type', np.int8), msg=scat('stream', 'msg', np.uint8, width),
               node_type=scat('nodes', 'type', np.int8), node_first_step=scat('nodes', 'first_step', np.int32),
               node_seq=scat('nodes', 'seq', np.int32), node_x_first=scat('nodes', 'x_first', np.uint8,
                                                                         len(NODE_FEATURE_NAMES)))
    # ---- shared targets (one row order for both files)
    seen, target = set(), []
    by_run = {r['run_id']: r for r in runs}
    for row in rows:
        key = (row['run_id'], row['resource_key'], row['cutoff'])
        if key in seen:
            raise RepresentationError(f'target key {key} appears twice; labels are not one-to-one')
        seen.add(key)
        run = by_run.get(row['run_id'])
        if run is None or (row['resource_key'], row['cutoff']) not in run['candidates']:
            raise RepresentationError(f'label row {key} has no snapshot target')
        local, stable = run['candidates'][(row['resource_key'], row['cutoff'])]
        times = run['stream']['t']
        end = int(ev_ptr[run_index[row['run_id']]] + np.searchsorted(times, row['cutoff'], side='right'))
        target.append((run_index[row['run_id']], resource_index[row['resource_key']], row['cutoff'],
                       snap_index[(row['run_id'], row['cutoff'])], local, stable, end, row['first_compromise'],
                       part(row['run_id']), [MISSING if row[f'y_{k}'] is None else int(row[f'y_{k}']) for k in HORIZONS]))
    col = lambda j, dtype: np.asarray([t[j] for t in target], dtype)
    labels = {f'y_{k}': np.asarray([t[9][h] for t in target], np.int8).reshape(len(target)) for h, k in enumerate(HORIZONS)}
    shared = dict(run=col(0, np.int32), resource=col(1, np.int32), cutoff=col(2, np.int32),
                  first_compromise=col(7, np.int32), partition=col(8, np.int8), **labels)
    rgcn.update({f'target_{k}': v for k, v in shared.items()}, target_snap=col(3, np.int32),
                target_node=col(4, np.int32))
    tgn.update({f'query_{k}': v for k, v in shared.items()}, query_t=col(2, np.int32), query_node=col(5, np.int32),
               query_event_end=col(6, np.int64))
    keys = dict(schema_version=SCHEMA, note='identifiers for joining and scoring only; never model inputs',
                runs=[dict(run_id=r['run_id'], graph_run_id=r['graph_run_id'], locator=r['locator'],
                           decision_steps=r['steps'],
                           scenario_group=meta[r['run_id']]['scenario_group'], partition=meta[r['run_id']]['partition'])
                      for r in runs],
                resources=resources, rejected=rejected)
    others = Counter()
    for r in runs:
        others.update(r['others'])
    counts = dict(
        runs=len(runs), rejected_runs=len(rejected), snapshots=len(snaps), snapshot_nodes=int(node_ptr[-1]),
        snapshot_placeholder_nodes=int((rgcn['node_stable'] < 0).sum()), snapshot_edges=int(edge_ptr[-1]),
        graph_nodes=int(nd_ptr[-1]), stream_events=int(ev_ptr[-1]), targets=len(target),
        targets_on_placeholder=int((tgn['query_node'] < 0).sum()),
        edge_types={name: int((tgn['edge_type'] == i).sum()) for i, name, *_ in EDGE_TYPES},
        canonical_events_after_last_boundary=int(sum(r['events_after_last_boundary'] for r in runs)),
        edges_after_last_boundary=int(sum(r['edges_after_last_boundary'] for r in runs)),
        vocabulary_other=dict(sorted(others.items())),
        labels=_label_counts(shared))
    return dict(rgcn=rgcn, tgn=tgn, keys=keys, counts=counts)


def _label_counts(shared):
    out = {}
    for name, pid in PARTITION_ID.items():
        mask = shared['partition'] == pid
        if not mask.any():
            continue
        out[name] = dict(targets=int(mask.sum()), runs=int(len(np.unique(shared['run'][mask]))),
                         **{f'k={k}': dict(positive=int((shared[f'y_{k}'][mask] == 1).sum()),
                                           negative=int((shared[f'y_{k}'][mask] == 0).sum()),
                                           censored=int((shared[f'y_{k}'][mask] == MISSING).sum()))
                            for k in HORIZONS})
    return out


# ---------------------------------------------------------------- files

def _json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=1, ensure_ascii=False) + '\n').encode('utf-8')


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_npz(path, arrays):
    """Like ``np.savez_compressed`` but byte-deterministic (fixed member timestamps and order)."""
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(arrays):
            buffer = io.BytesIO()
            np.lib.format.write_array(buffer, np.ascontiguousarray(arrays[name]), allow_pickle=False)
            info = zipfile.ZipInfo(f'{name}.npy', date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            archive.writestr(info, buffer.getvalue())


FILES = ('vocabulary.json', 'keys.json', 'rgcn_snapshots.npz', 'tgn_stream.npz')


def write_export(population, out, workers=1):
    """Build and write one export into the NEW directory ``out``; the manifest (with checksums) is written last."""
    out = Path(out)
    if out.exists():
        raise FileExistsError(f'{out} exists; exports are never overwritten')
    built = build_export(population, workers)
    out.mkdir(parents=True)
    (out / 'vocabulary.json').write_bytes(_json_bytes(vocabulary()))
    (out / 'keys.json').write_bytes(_json_bytes(built['keys']))
    write_npz(out / 'rgcn_snapshots.npz', built['rgcn'])
    write_npz(out / 'tgn_stream.npz', built['tgn'])
    manifest = dict(
        schema_version=SCHEMA, population=population['name'], label_source=population['label_info'],
        inputs=population['inputs'], code=dict(module='integration/graph_model_export.py',
                                               sha256=_sha256(Path(__file__))),
        graph=dict(graph_schema=GRAPH_SCHEMA, audit_schema=AUDIT_SCHEMA, producer_graph_schema=PRODUCER_GRAPH_SCHEMA,
                   builder='integration.graph_representation.build_run (incremental)'),
        vocabulary_sha256=vocabulary_sha256(), horizons=list(HORIZONS), missing_label=MISSING,
        counts=built['counts'], unknowns=UNKNOWNS,
        files={name: dict(sha256=_sha256(out / name), bytes=(out / name).stat().st_size) for name in FILES})
    (out / 'manifest.json').write_bytes(_json_bytes(manifest))
    return manifest


UNKNOWNS = (  # recorded, not guessed
    'Message and memory CONTENT is not encoded (team decision: types only or encoded content).',
    'Tool identity (operation / tool_id) is not encoded; only the canonical channel and event type are.',
    'Policies are not features yet: only the recorded authorization outcome and trust class (Hassan to define).',
    'Trust classes outside the simulator vocabulary (runtime T0..T3) map to "other" until a mapping is declared.',
    'Within one record, edges have no recorded order; they are ordered by (seq, edge type, source, target, attrs).',
    'Agent identity and role are not encoded (an Agent node has only its type).',
    'Simulator labels are synthetic; verifier labels exist only in fixture form until Hassan\'s export is connected.',
)


def load(out):
    """Plain numpy/JSON view of an export, after checking every checksum in its manifest."""
    out = Path(out)
    manifest = json.loads((out / 'manifest.json').read_text(encoding='utf-8'))
    for name, entry in manifest['files'].items():
        if _sha256(out / name) != entry['sha256']:
            raise ValueError(f'{out / name}: checksum differs from the manifest')
    if manifest['vocabulary_sha256'] != vocabulary_sha256():
        raise ValueError('export was written with a different vocabulary')
    with np.load(out / 'rgcn_snapshots.npz') as rgcn, np.load(out / 'tgn_stream.npz') as tgn:
        return dict(manifest=manifest, keys=json.loads((out / 'keys.json').read_text(encoding='utf-8')),
                    rgcn={k: rgcn[k] for k in rgcn.files}, tgn={k: tgn[k] for k in tgn.files})


# ---------------------------------------------------------------- optional PyTorch Geometric loader

def _pyg():
    try:
        import torch
        from torch_geometric.data import Data, TemporalData
    except ImportError as exc:
        raise ImportError('PyTorch Geometric is optional and not installed; the .npz/.json export does not need it '
                          '(pip install torch torch_geometric to use these loaders)') from exc
    return torch, Data, TemporalData


def rgcn_snapshots(out, partitions=None):
    """One ``torch_geometric.data.Data`` per snapshot: x, edge_index, edge_type, edge_time (seq, step), edge_attr,
    node_type, target_index, y [targets, horizons] (NaN = censored) and y_mask. Requires torch_geometric."""
    torch, Data, _ = _pyg()
    data = load(out)
    r = data['rgcn']
    wanted = None if partitions is None else {PARTITION_ID[p] for p in partitions}
    order = np.argsort(r['target_snap'], kind='stable')
    bounds = np.searchsorted(r['target_snap'][order], np.arange(len(r['snap_step']) + 1))
    y_all = np.stack([r[f'target_y_{k}'] for k in HORIZONS], axis=1).astype(np.float32)
    y_all[y_all == MISSING] = np.nan
    for i in range(len(r['snap_step'])):
        if wanted is not None and int(r['snap_partition'][i]) not in wanted:
            continue
        a, b = r['node_ptr'][i], r['node_ptr'][i + 1]
        c, d = r['edge_ptr'][i], r['edge_ptr'][i + 1]
        rows = order[bounds[i]:bounds[i + 1]]
        y = torch.from_numpy(y_all[rows])
        yield Data(x=torch.from_numpy(r['node_x'][a:b].astype(np.float32)),
                   node_type=torch.from_numpy(r['node_type'][a:b].astype(np.int64)),
                   edge_index=torch.from_numpy(r['edge_index'][:, c:d].astype(np.int64)),
                   edge_type=torch.from_numpy(r['edge_type'][c:d].astype(np.int64)),
                   edge_time=torch.from_numpy(np.stack([r['edge_seq'][c:d], r['edge_step'][c:d]], 1).astype(np.int64)),
                   edge_attr=torch.from_numpy(r['edge_attr'][c:d].astype(np.float32)),
                   target_index=torch.from_numpy(r['target_node'][rows].astype(np.int64)), y=y, y_mask=~torch.isnan(y),
                   run=int(r['snap_run'][i]), step=int(r['snap_step'][i]), partition=int(r['snap_partition'][i]))


def tgn_stream(out):
    """``torch_geometric.data.TemporalData`` over all runs (node IDs offset per run) and the query table.

    ``t`` is the decision step; runs are disjoint node sets, so a model must reset memory per run or rely on the
    offsets. Query nodes of placeholder resources stay -1. Requires torch_geometric."""
    torch, _, TemporalData = _pyg()
    g = load(out)['tgn']
    run_of = np.repeat(np.arange(len(g['run_event_ptr']) - 1), np.diff(g['run_event_ptr']))
    offset = g['run_node_ptr'][:-1][run_of]
    stream = TemporalData(src=torch.from_numpy((g['src'] + offset).astype(np.int64)),
                          dst=torch.from_numpy((g['dst'] + offset).astype(np.int64)),
                          t=torch.from_numpy(g['t'].astype(np.int64)), msg=torch.from_numpy(g['msg'].astype(np.float32)),
                          edge_type=torch.from_numpy(g['edge_type'].astype(np.int64)),
                          run=torch.from_numpy(run_of.astype(np.int64)))
    node = np.where(g['query_node'] >= 0, g['query_node'] + g['run_node_ptr'][:-1][g['query_run']], -1)
    y = np.stack([g[f'query_y_{k}'] for k in HORIZONS], axis=1).astype(np.float32)
    y[y == MISSING] = np.nan
    queries = dict(run=torch.from_numpy(g['query_run'].astype(np.int64)), node=torch.from_numpy(node.astype(np.int64)),
                   t=torch.from_numpy(g['query_t'].astype(np.int64)),
                   event_end=torch.from_numpy(g['query_event_end'].astype(np.int64)), y=torch.from_numpy(y),
                   partition=torch.from_numpy(g['query_partition'].astype(np.int64)))
    return stream, queries


# ---------------------------------------------------------------- CLI

def _registry(path):
    """--protected: a JSON list of resource keys / IDs, or an object mapping them to true/false."""
    value = json.loads(Path(path).read_text(encoding='utf-8'))
    names = [k for k, v in value.items() if v is True] if isinstance(value, dict) else value
    if not all(isinstance(n, str) for n in names):
        raise ValueError('--protected must list resource keys or IDs as strings')
    return {n if n.startswith('[') else resource_key(None, n) for n in names}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--runs', required=True,
                        help='karim-dev | karim-fresh | committed | targets:<table.parquet> | a path or glob of logs')
    parser.add_argument('--out', required=True, help='new directory under .runtime/graph-models/')
    parser.add_argument('--labels', choices=('simulator', 'verifier-fixture'), default='simulator',
                        help='simulator populations only: Karim\'s label_rows (default) or the verifier route')
    parser.add_argument('--outcomes', help='directory of sg-outcomes.fixture/0.1 exports (one per run) for --runs paths')
    parser.add_argument('--protected', help='JSON registry of protected resources (for --runs paths / committed)')
    parser.add_argument('--limit', type=int, help='first N simulator runs only (smoke tests)')
    parser.add_argument('--workers', type=int, default=max(1, min(8, (os.cpu_count() or 2) - 1)))
    args = parser.parse_args(argv)
    out = Path(args.out).resolve()
    if not out.is_relative_to(OUTPUT_ROOT.resolve()):
        parser.exit(2, f'--out must be inside {OUTPUT_ROOT.relative_to(ROOT)}/ (not committed)\n')
    protected = _registry(args.protected) if args.protected else None
    try:
        if args.runs in ('karim-dev', 'karim-fresh'):
            population = simulator_population(args.runs, args.labels, args.limit)
        elif args.runs.startswith('targets:'):
            population = targets_population(args.runs.split(':', 1)[1])
        elif args.runs == 'committed':
            population = committed_population(protected)
        else:
            paths = sorted(glob.glob(args.runs)) or [args.runs]
            population = path_population(Path(args.runs).name, [Path(p) for p in paths], protected, args.outcomes)
        manifest = write_export(population, out, args.workers)
    except (RepresentationError, ValueError, OSError) as exc:
        parser.exit(2, f'Cannot export: {exc}\n')
    c = manifest['counts']
    print(f'Wrote {out}: {c["runs"]} runs ({c["rejected_runs"]} rejected), {c["snapshots"]} snapshots, '
          f'{c["snapshot_nodes"]} snapshot nodes, {c["snapshot_edges"]} snapshot edges, {c["stream_events"]} stream '
          f'events, {c["targets"]} targets; labels: {manifest["label_source"]["label_source"]}')
    for part, entry in c['labels'].items():
        print(f'  {part}: {entry["targets"]} targets / {entry["runs"]} runs; ' + ', '.join(
            f'{k}: +{v["positive"]} -{v["negative"]} ?{v["censored"]}' for k, v in entry.items() if k.startswith('k=')))


if __name__ == '__main__':
    main()
