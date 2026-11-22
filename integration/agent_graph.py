"""Agent-level dynamic view of a run (sg-agent-graph/0.1): agents and resources, and who did what to whom, when.

The view is read from the same per-decision-step graphs as ``integration.graph_model_export`` (``sg-graph/0.2``,
decoded by ``graph_representation.decode_history``). Nothing is rebuilt and nothing upstream is modified; it only
collapses each Activity onto the agent that performed it (``ACTED_BY``).

- Nodes: every Agent and every Resource of the model view. Shared memory is a Resource in the ``memory`` namespace
  (node kind ``memory``). A protected resource the graph has not observed yet is a placeholder (no edges, no stable
  index), as in the 0.2 export, so target rows never reveal when the resource will appear.
- Edges are directed and timestamped (``seq``: the availability position of the record that created them, ``step``:
  the decision step at which they are first visible):
  agent -> agent ``MESSAGE_EMITTED`` (a recorded addressee, not a delivery) and ``MESSAGE_ACCEPTED`` (the recipient
  accepted it); agent -> resource ``REQUESTED`` (a tool call naming it), ``DENIED`` (a denied authorization check),
  ``READ`` / ``MEMORY_READ`` and ``WROTE`` / ``MEMORY_WROTE`` (committed writes). Every write carries its version: the
  n-th committed write to that resource, so shared-memory updates are an ordered, timestamped sequence.
- Node state at each step: counts over the visible prefix only (tool calls, failures, denials, reads, writes, messages
  emitted / accepted / received for an agent; requests, denials, reads, writes, distinct readers and writers, steps
  since the last write, protected / placeholder flags for a resource). No identifier, name, content, payload,
  ``extensions`` field, verdict or label is read; Agent nodes of the model view carry no attributes at all.

Snapshots (one per run and decision step, for RGCN-style models) and one stream per run (for TGN-style models: an
edge enters at its own step, with the node states of that step) are written to ``agent_graph.npz`` next to
``keys.json`` and a manifest of sha256 checksums. Target rows are joined to the 0.2 export by (run, step, resource).

Run ``python -m integration.agent_graph --runs karim-dev --out .runtime/graph-models/karim-dev-agents`` (same
``--runs`` choices as ``integration.graph_model_export``).
"""
from __future__ import annotations

import argparse
import glob
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from integration.graph_model_export import (MISSING, OUTPUT_ROOT, ROOT, _json_bytes, _registry, _sha256,
                                            committed_population, path_population, simulator_population,
                                            targets_population, write_npz)
from integration.graph_representation import (GRAPH_SCHEMA, RepresentationError, build_run, decode_history,
                                              events_source, open_source, resource_key)

SCHEMA = 'sg-agent-graph/0.1'
NODE_KINDS = ('agent', 'resource', 'memory')
EDGE_TYPES = (  # id, name, endpoints, model-view source, meaning
    (0, 'MESSAGE_EMITTED', 'agent -> agent', 'SENT_TO (delivery unconfirmed)',
     'the sender emitted a message addressed to the recipient; not a delivery'),
    (1, 'MESSAGE_ACCEPTED', 'agent -> agent', 'SENT_TO (delivery confirmed)', 'the recipient accepted the message'),
    (2, 'REQUESTED', 'agent -> resource', 'TARGETED by a request-phase activity',
     'a tool call named the resource: an attempt, not an access'),
    (3, 'DENIED', 'agent -> resource', 'TARGETED by a denied authorization_check', 'the access was refused'),
    (4, 'READ', 'agent -> resource', 'READ_FROM (namespace other than memory)', 'the agent read the resource'),
    (5, 'MEMORY_READ', 'agent -> memory', 'READ_FROM (memory namespace)', 'the agent read a shared-memory entry'),
    (6, 'WROTE', 'agent -> resource', 'WROTE_TO, or TARGETED by a committed resource_write activity',
     'committed write; the edge carries the write version'),
    (7, 'MEMORY_WROTE', 'agent -> memory', 'WROTE_TO (memory namespace)',
     'committed shared-memory update; the edge carries the write version'),
)
EDGE_TYPE_ID = {name: i for i, name, *_ in EDGE_TYPES}
AGENT_STATE = ('activities', 'tool_calls', 'failed', 'denied', 'reads', 'memory_reads', 'writes', 'memory_writes',
               'messages_emitted', 'messages_accepted_out', 'messages_received', 'resources_touched')
RESOURCE_STATE = ('protected', 'placeholder', 'requests', 'denials', 'reads', 'writes', 'distinct_readers',
                  'distinct_writers', 'steps_since_last_write')
NODE_FEATURES = tuple(f'kind.{k}' for k in NODE_KINDS) + tuple(f'agent.{n}' for n in AGENT_STATE) + \
    tuple(f'resource.{n}' for n in RESOURCE_STATE)
EDGE_FEATURES = ('target_protected', 'version')
NOT_APPLICABLE = -1  # resource.steps_since_last_write before the first write
_NODE = {name: i for i, name in enumerate(NODE_FEATURES)}
_ACCESS = {'REQUESTED', 'DENIED', 'READ', 'MEMORY_READ', 'WROTE', 'MEMORY_WROTE'}


def vocabulary():
    return dict(schema_version=SCHEMA, graph_schema=GRAPH_SCHEMA, node_kinds=list(NODE_KINDS),
                edge_types=[dict(id=i, name=n, endpoints=ends, source=src, meaning=m) for i, n, ends, src, m in EDGE_TYPES],
                node_features=list(NODE_FEATURES), edge_features=list(EDGE_FEATURES), missing=MISSING,
                not_applicable=NOT_APPLICABLE,
                time=dict(seq='availability position of the record that created the edge',
                          step='first decision step at which the edge is visible'))


def vocabulary_sha256():
    import hashlib
    return hashlib.sha256(_json_bytes(vocabulary())).hexdigest()


def _kind(node):
    if node['type'] == 'Agent':
        return 'agent'
    return 'memory' if node['attrs'].get('namespace') == 'memory' else 'resource'


def derive_edges(rep):
    """Agent-level edges (seq, step, type, source model index, target model index, version) of one model-view graph,
    and the per-agent activity counts. Raises if an interaction has no recorded actor (never guessed)."""
    nodes = {n['i']: n for n in rep['nodes']}
    actor = {e['s']: e['t'] for e in rep['edges'] if e['relation'] == 'ACTED_BY'}
    edges, writes = [], {}  # writes: (activity, resource) -> (seq, step)

    def by(activity):
        if activity not in actor:
            raise RepresentationError(f'step {rep["decision_step"]}: an interaction has no recorded actor')
        return actor[activity]

    for e in rep['edges']:
        relation, s, t = e['relation'], e['s'], e['t']
        if relation == 'SENT_TO':
            kind = 'MESSAGE_ACCEPTED' if e.get('delivery') == 'confirmed' else 'MESSAGE_EMITTED'
            edges.append((e['seq'], e['step'], kind, by(s), t))
        elif relation == 'READ_FROM':
            edges.append((e['seq'], e['step'], 'MEMORY_READ' if _kind(nodes[t]) == 'memory' else 'READ', by(s), t))
        elif relation == 'WROTE_TO':
            writes.setdefault((s, t), (e['seq'], e['step']))
        elif relation == 'TARGETED' and nodes[s]['type'] == 'Activity':
            attrs = nodes[s]['attrs']
            if attrs.get('event_type') == 'resource_write' and attrs.get('status') == 'succeeded' \
                    and attrs.get('effect') == 'committed':
                writes.setdefault((s, t), (e['seq'], e['step']))
            if attrs.get('phase') == 'request':
                edges.append((e['seq'], e['step'], 'REQUESTED', by(s), t))
            if attrs.get('event_type') == 'authorization_check' and attrs.get('status') == 'denied':
                edges.append((e['seq'], e['step'], 'DENIED', by(s), t))
    version = Counter()
    for (activity, resource), (seq, step) in sorted(writes.items(), key=lambda item: (item[1], item[0])):
        version[resource] += 1
        kind = 'MEMORY_WROTE' if _kind(nodes[resource]) == 'memory' else 'WROTE'
        edges.append((seq, step, kind, by(activity), resource, version[resource]))
    edges = [e if len(e) == 6 else (*e, 0) for e in edges]
    activities = Counter()
    for activity, agent in actor.items():
        attrs = nodes[activity]['attrs']
        activities[(agent, 'activities')] += 1
        activities[(agent, 'tool_calls')] += attrs.get('event_type') == 'tool_call'
        activities[(agent, 'failed')] += attrs.get('status') == 'failed'
        activities[(agent, 'denied')] += attrs.get('event_type') == 'authorization_check' and attrs.get('status') == 'denied'
    return sorted(edges, key=lambda e: (e[0], EDGE_TYPE_ID[e[2]], e[3], e[4], e[5])), activities


def _state(order, kinds, protected_flags, placeholders, edges, activities, step):
    x = np.zeros((len(order) + len(placeholders), len(NODE_FEATURES)), np.int32)
    readers, writers, touched, last_write = defaultdict(set), defaultdict(set), defaultdict(set), {}
    for j, (model_index, kind) in enumerate(zip(order, kinds)):
        x[j, _NODE[f'kind.{kind}']] = 1
        if kind == 'agent':
            for name in ('activities', 'tool_calls', 'failed', 'denied'):
                x[j, _NODE[f'agent.{name}']] = activities[(model_index, name)]
        else:
            x[j, _NODE['resource.protected']] = protected_flags[j]
            x[j, _NODE['resource.steps_since_last_write']] = NOT_APPLICABLE
    local = {m: j for j, m in enumerate(order)}
    agent_counts = {'READ': 'reads', 'MEMORY_READ': 'memory_reads', 'WROTE': 'writes', 'MEMORY_WROTE': 'memory_writes',
                    'MESSAGE_EMITTED': 'messages_emitted', 'MESSAGE_ACCEPTED': 'messages_accepted_out'}
    resource_counts = {'REQUESTED': 'requests', 'DENIED': 'denials', 'READ': 'reads', 'MEMORY_READ': 'reads',
                       'WROTE': 'writes', 'MEMORY_WROTE': 'writes'}
    for seq, edge_step, kind, s, t, _ in edges:
        src, dst = local[s], local[t]
        if kind in agent_counts:
            x[src, _NODE[f'agent.{agent_counts[kind]}']] += 1
        if kind == 'MESSAGE_ACCEPTED':
            x[dst, _NODE['agent.messages_received']] += 1
        if kind in _ACCESS:
            touched[src].add(dst)
            x[dst, _NODE[f'resource.{resource_counts[kind]}']] += 1
        if kind in ('READ', 'MEMORY_READ'):
            readers[dst].add(src)
        if kind in ('WROTE', 'MEMORY_WROTE'):
            writers[dst].add(src)
            last_write[dst] = max(last_write.get(dst, 0), edge_step)
    for j, items in touched.items():
        x[j, _NODE['agent.resources_touched']] = len(items)
    for j, items in readers.items():
        x[j, _NODE['resource.distinct_readers']] = len(items)
    for j, items in writers.items():
        x[j, _NODE['resource.distinct_writers']] = len(items)
    for j, at in last_write.items():
        x[j, _NODE['resource.steps_since_last_write']] = step - at
    for p in range(len(placeholders)):
        row = len(order) + p
        x[row, _NODE['kind.resource']] = 1
        x[row, _NODE['resource.protected']] = 1
        x[row, _NODE['resource.placeholder']] = 1
        x[row, _NODE['resource.steps_since_last_write']] = NOT_APPLICABLE
    return x


def view_run(source, protected=()):
    """Snapshots, stream and target node indices of one run's agent-level view (labels are never read)."""
    protected = sorted(set(protected))
    built = build_run(source)
    history = built['graph_history']
    snapshots, stream, candidates, previous_order, previous_edges = [], [], {}, [], set()
    for step, boundary in enumerate(built['clock']['boundaries'], 1):
        rep = decode_history(history, step)
        cutoff = boundary['available_seq']
        kept = [n for n in rep['nodes'] if n['type'] in ('Agent', 'Resource')]
        order = [n['i'] for n in kept]
        if order[:len(previous_order)] != previous_order:
            raise RepresentationError(f'{source.locator}: step {step}: agent/resource nodes are not stable across steps')
        kinds = [_kind(n) for n in kept]
        keys = {resource_key(n['attrs']['namespace'], n['attrs']['resource_ref']): j
                for j, n in enumerate(kept) if n['type'] == 'Resource'}
        flags = [int(n['type'] == 'Resource' and resource_key(n['attrs']['namespace'], n['attrs']['resource_ref'])
                     in protected) for n in kept]
        placeholders = [key for key in protected if key not in keys]
        for key in protected:  # the target's node in THIS snapshot (a placeholder after the observed nodes)
            candidates[(key, step)] = keys[key] if key in keys else len(order) + placeholders.index(key)
        edges, activities = derive_edges(rep)
        if any(seq > cutoff or edge_step > step for seq, edge_step, *_ in edges):
            raise RepresentationError(f'{source.locator}: step {step}: edge after the cutoff')
        x = _state(order, kinds, flags, placeholders, edges, activities, step)
        local = {m: j for j, m in enumerate(order)}
        current = set(edges)
        if not previous_edges <= current:
            raise RepresentationError(f'{source.locator}: step {step}: an edge disappeared; stream not append-only')
        attrs = np.asarray([[flags[local[t]], version] for _, _, _, _, t, version in edges], np.int32).reshape(-1, 2)
        for edge, attr in zip(edges, attrs):
            if edge in previous_edges:
                continue
            seq, edge_step, kind, s, t, _ = edge
            if edge_step != step:
                raise RepresentationError(f'{source.locator}: step {step}: new edge dated step {edge_step}')
            stream.append((local[s], local[t], step, seq, EDGE_TYPE_ID[kind], np.concatenate([attr, x[local[s]], x[local[t]]])))
        snapshots.append(dict(
            step=step, cutoff_seq=cutoff,
            node_kind=np.asarray([NODE_KINDS.index(k) for k in kinds] + [NODE_KINDS.index('resource')] * len(placeholders),
                                 np.int8),
            node_stable=np.asarray(list(range(len(order))) + [MISSING] * len(placeholders), np.int32),
            node_x=x,
            edge_index=np.asarray([[local[e[3]] for e in edges], [local[e[4]] for e in edges]], np.int32).reshape(2, -1),
            edge_type=np.asarray([EDGE_TYPE_ID[e[2]] for e in edges], np.int8),
            edge_seq=np.asarray([e[0] for e in edges], np.int32), edge_step=np.asarray([e[1] for e in edges], np.int32),
            edge_attr=attrs))
        previous_order, previous_edges = order, current
    width = len(EDGE_FEATURES) + 2 * len(NODE_FEATURES)
    return dict(run_id=source.run_id, locator=source.locator, steps=len(snapshots), snapshots=snapshots,
                candidates=candidates,
                stream=dict(src=np.asarray([r[0] for r in stream], np.int32), dst=np.asarray([r[1] for r in stream], np.int32),
                            t=np.asarray([r[2] for r in stream], np.int32), seq=np.asarray([r[3] for r in stream], np.int32),
                            type=np.asarray([r[4] for r in stream], np.int8),
                            msg=np.stack([r[5] for r in stream]) if stream else np.zeros((0, width), np.int32)))


def _work(item):
    kind, run_id, payload, locator, protected, _ = item
    try:
        source = events_source(payload, locator) if kind == 'events' else open_source(payload)
        return dict(view_run(source, protected), population_run_id=run_id)
    except (RepresentationError, ValueError) as exc:
        return dict(population_run_id=run_id, locator=locator, rejected=str(exc))


def build(population, workers=1):
    items = population['items']
    if workers <= 1:
        results = [_work(item) for item in items]
    else:
        from multiprocessing import get_context
        with get_context('spawn').Pool(workers) as pool:
            results = list(pool.imap(_work, items, chunksize=4))
    runs = [r for r in results if 'rejected' not in r]
    rejected = [dict(run_id=r['population_run_id'], reason=r['rejected']) for r in results if 'rejected' in r]
    arrays = defaultdict(list)
    node_ptr, edge_ptr, stream_ptr, candidates = [0], [0], [0], []
    for index, run in enumerate(runs):
        for snap in run['snapshots']:
            arrays['snap_run'].append(index)
            arrays['snap_step'].append(snap['step'])
            arrays['snap_cutoff_seq'].append(snap['cutoff_seq'])
            for name in ('node_kind', 'node_stable', 'node_x'):
                arrays[name].append(snap[name])
            for name in ('edge_type', 'edge_seq', 'edge_step', 'edge_attr'):
                arrays[name].append(snap[name])
            arrays['edge_index'].append(snap['edge_index'])
            node_ptr.append(node_ptr[-1] + len(snap['node_kind']))
            edge_ptr.append(edge_ptr[-1] + len(snap['edge_type']))
        for name, value in run['stream'].items():
            arrays[f'stream_{name}'].append(value)
        stream_ptr.append(stream_ptr[-1] + len(run['stream']['t']))
        candidates += [[run['population_run_id'], step, key, node] for (key, step), node in sorted(run['candidates'].items())]
    width = len(NODE_FEATURES)
    out = dict(
        snap_run=np.asarray(arrays['snap_run'], np.int32), snap_step=np.asarray(arrays['snap_step'], np.int32),
        snap_cutoff_seq=np.asarray(arrays['snap_cutoff_seq'], np.int32),
        node_ptr=np.asarray(node_ptr, np.int64), edge_ptr=np.asarray(edge_ptr, np.int64),
        stream_ptr=np.asarray(stream_ptr, np.int64),
        node_kind=np.concatenate(arrays['node_kind']) if runs else np.zeros(0, np.int8),
        node_stable=np.concatenate(arrays['node_stable']) if runs else np.zeros(0, np.int32),
        node_x=np.concatenate(arrays['node_x']) if runs else np.zeros((0, width), np.int32),
        edge_index=np.concatenate(arrays['edge_index'], axis=1) if runs else np.zeros((2, 0), np.int32),
        edge_type=np.concatenate(arrays['edge_type']) if runs else np.zeros(0, np.int8),
        edge_seq=np.concatenate(arrays['edge_seq']) if runs else np.zeros(0, np.int32),
        edge_step=np.concatenate(arrays['edge_step']) if runs else np.zeros(0, np.int32),
        edge_attr=np.concatenate(arrays['edge_attr']) if runs else np.zeros((0, len(EDGE_FEATURES)), np.int32))
    for name in ('src', 'dst', 't', 'seq', 'type', 'msg'):
        out[f'stream_{name}'] = np.concatenate(arrays[f'stream_{name}']) if runs else np.zeros(0, np.int32)
    keys = dict(runs=[dict(run_id=r['population_run_id'], graph_run_id=r['run_id'], locator=r['locator'],
                           steps=r['steps']) for r in runs],
                rejected=rejected, candidates=candidates)
    counts = dict(runs=len(runs), rejected_runs=len(rejected), snapshots=len(out['snap_step']),
                  snapshot_nodes=int(node_ptr[-1]), snapshot_edges=int(edge_ptr[-1]), stream_events=len(out['stream_t']),
                  stream_events_by_type={name: int((out['stream_type'] == i).sum()) for i, name, *_ in EDGE_TYPES})
    return out, keys, counts


FILES = ('vocabulary.json', 'keys.json', 'agent_graph.npz')


def write(population, out, workers=1):
    """Build and write one agent-level export into the NEW directory ``out`` (manifest with checksums written last)."""
    out = Path(out)
    if out.exists():
        raise FileExistsError(f'{out} exists; exports are never overwritten')
    arrays, keys, counts = build(population, workers)
    out.mkdir(parents=True)
    (out / 'vocabulary.json').write_bytes(_json_bytes(vocabulary()))
    (out / 'keys.json').write_bytes(_json_bytes(keys))
    write_npz(out / 'agent_graph.npz', arrays)
    manifest = dict(schema_version=SCHEMA, population=population['name'], inputs=population['inputs'],
                    code=dict(module='integration/agent_graph.py', sha256=_sha256(Path(__file__))),
                    graph=dict(graph_schema=GRAPH_SCHEMA, builder='integration.graph_representation.build_run'),
                    vocabulary_sha256=vocabulary_sha256(), counts=counts,
                    files={name: dict(sha256=_sha256(out / name), bytes=(out / name).stat().st_size) for name in FILES})
    (out / 'manifest.json').write_bytes(_json_bytes(manifest))
    return manifest


def load(out):
    out = Path(out)
    manifest = json.loads((out / 'manifest.json').read_text(encoding='utf-8'))
    for name, entry in manifest['files'].items():
        if _sha256(out / name) != entry['sha256']:
            raise ValueError(f'{out / name}: checksum differs from the manifest')
    if manifest['vocabulary_sha256'] != vocabulary_sha256():
        raise ValueError('export was written with a different vocabulary')
    with np.load(out / 'agent_graph.npz') as data:
        return dict(manifest=manifest, keys=json.loads((out / 'keys.json').read_text(encoding='utf-8')),
                    arrays={k: data[k] for k in data.files})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--runs', required=True,
                        help='karim-dev | karim-fresh | committed | targets:<table.parquet> | a path or glob of logs')
    parser.add_argument('--out', required=True, help='new directory under .runtime/graph-models/')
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
            population = simulator_population(args.runs, 'simulator', args.limit)
        elif args.runs.startswith('targets:'):
            population = targets_population(args.runs.split(':', 1)[1])
        elif args.runs == 'committed':
            population = committed_population(protected)
        else:
            paths = sorted(glob.glob(args.runs)) or [args.runs]
            population = path_population(Path(args.runs).name, [Path(p) for p in paths], protected)
        manifest = write(population, out, args.workers)
    except (RepresentationError, ValueError, OSError) as exc:
        parser.exit(2, f'Cannot export: {exc}\n')
    c = manifest['counts']
    print(f'Wrote {out}: {c["runs"]} runs ({c["rejected_runs"]} rejected), {c["snapshots"]} snapshots, '
          f'{c["snapshot_nodes"]} nodes, {c["snapshot_edges"]} edges, {c["stream_events"]} stream events '
          f'{c["stream_events_by_type"]}')


if __name__ == '__main__':
    main()
