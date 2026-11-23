"""Target-conditioned flow marks: the static ``lin__*`` potential-flow block turned into per-node graph inputs.

Why: the R-GCN's per-step graph is shared by every protected resource at that step, so its node inputs cannot say
*which* agents hold resource R or *which* resources are potential copies of R. The static features answer exactly
that, as per-resource counts computed outside the model (``forecasting.exporter.potential_flow``). Here the same
time-respecting walk marks the nodes themselves, once per (decision step, protected resource), so propagation over
the graph can use them (the labeling trick: condition node inputs on the target instead of aggregating them away).

Marks (``MARKS``), computed only from the audit-graph prefix at the cutoff, never the final graph:
- ``target``          the protected resource's node (matched as in ``rgcn.encode``: namespace and identifier)
- ``holder``          an Agent that may hold content of R at the cutoff (read R, read a copy, received it, delegated)
- ``holder_age``      decision steps since the agent became a holder, capped at 20 and scaled to [0, 1]
- ``direct_reader``   an Agent with a succeeded READ_FROM on R
- ``copy``            a Resource written by a holder after it held R (potential copy)
- ``copy_age``        decision steps since the copy first became one, capped and scaled like ``holder_age``
- ``copy_reader``     an Agent that read a potential copy after it was written
- ``flow_activity``   an Activity that moved R: protected read, copy read, holder send, delegate, holder write
- ``denied``          an Activity whose action targeting R was denied
- ``copy_version``    an Information node (memory version) of a potential copy

The walk mirrors ``potential_flow`` event for event (same evidence rule: only succeeded actions count), and
``aggregates`` rebuilds the ``lin__*`` counts from the marked sets; the tests check that they agree, so the marks
carry the same information as the static block, placed on nodes.

    python -m forecasting.flow_labels native   # .runtime/forecasting/dynamic/native/graphs_flow.pkl.gz
    python -m forecasting.flow_labels scripted # .runtime/forecasting/dynamic/scripted/graphs_flow.pkl.gz

The cache holds the unchanged ``rgcn-encoding/2`` graphs plus a ``flow`` entry per graph; it is written to its own
folder and never replaces the encoding/2 caches other experiments read.
"""
from __future__ import annotations

import argparse
import gzip
import json
import pickle
import time
from pathlib import Path

import numpy as np

from common.config.settings import ROOT

FLOW_ENCODING = 'flow-marks/1'
MARKS = ('target', 'holder', 'holder_age', 'direct_reader', 'copy', 'copy_age', 'copy_reader', 'flow_activity',
         'denied', 'copy_version')
FLOW_DIM = len(MARKS)
COL = {name: i for i, name in enumerate(MARKS)}
AGE_CAP = 20


def _step_of(cutoffs, seq):
    for index, cutoff in enumerate(cutoffs, 1):
        if seq <= cutoff:
            return index
    return len(cutoffs) + 1


def flow_state(audit, resource):
    """The time-respecting walk of ``exporter.potential_flow``, returning the sets instead of their counts."""
    nodes = {n['id']: n for n in audit['nodes']}
    actor = {}
    for edge in audit['edges']:
        if edge['relation'] == 'ACTED_BY':
            actor[edge['source']] = nodes[edge['target']]['label'] if edge['target'] in nodes else edge['target']
    status = {m['activity_id']: m.get('logical_action_id') for m in audit['event_mapping']}
    action_status = {a['id']: a['status'] for a in audit['actions']}
    ok = lambda act: action_status.get(status.get(act)) == 'succeeded'
    rnode = next((n['id'] for n in nodes.values() if n['type'] == 'Resource'
                  and n['attrs']['resource_id'] == resource['resource_id']), None)
    agent_names = {n['id']: n['label'] for n in nodes.values() if n['type'] == 'Agent'}
    events, denied = [], []  # events: (seq, kind, agent, target-node-id, activity-id)
    for edge in audit['edges']:
        rel, src, dst, seq = edge['relation'], edge['source'], edge['target'], edge['time']['available_seq']
        who = actor.get(src)
        if rel == 'READ_FROM' and ok(src):
            events.append((seq, 'read', who, dst, src))
        elif rel == 'WROTE_TO' and ok(src):
            events.append((seq, 'write', who, dst, src))
        elif rel == 'SENT_TO' and dst in agent_names:
            events.append((seq, 'send', who, agent_names[dst], src))
        elif rel == 'TARGETED' and dst in nodes and nodes[dst]['type'] == 'Resource':
            rid = nodes[dst]['attrs']['resource_id']
            if rid.startswith('agent:'):
                events.append((seq, 'delegate', who, rid.removeprefix('agent:'), src))
            kind = nodes[src]['attrs'].get('kind') or nodes[src].get('label') if src in nodes else None
            if kind == 'resource_write' and ok(src) and dst != rnode:
                events.append((seq, 'write', who, dst, src))
            if rnode == dst and action_status.get(status.get(src)) == 'denied':
                denied.append(src)
            if nodes[dst]['attrs'].get('namespace') == 'memory' and ok(src):
                events.append((seq, 'memread', who, dst, src))
    events.sort(key=lambda e: e[0])
    readers, holders, copies, copy_readers, moved = set(), {}, {}, set(), {}
    protected_reads, last_growth = 0, None
    for seq, kind, who, target, act in events:
        if who is None:
            continue
        grew, flowed = False, True
        if kind == 'read' and target == rnode:
            protected_reads += 1
            readers.add(who)
            grew = who not in holders
            holders.setdefault(who, seq)
        elif kind in ('read', 'memread') and target in copies and seq > copies[target]:
            copy_readers.add(who)
            grew = who not in holders
            holders.setdefault(who, seq)
        elif kind == 'send' and who in holders and holders[who] < seq:
            grew = target not in holders
            holders.setdefault(target, seq)
        elif kind == 'delegate' and target in holders and holders[target] < seq:
            grew = who not in holders
            holders.setdefault(who, seq)
        elif kind == 'write' and who in holders and holders[who] < seq and target != rnode:
            grew = target not in copies
            copies.setdefault(target, seq)
        else:
            flowed = False
        if flowed:
            moved.setdefault(act, seq)
        if grew:
            last_growth = seq
    return dict(nodes=nodes, rnode=rnode, agent_names=agent_names, holders=holders, readers=readers, copies=copies,
                copy_readers=copy_readers, moved=moved, denied=denied, protected_reads=protected_reads,
                last_growth=last_growth)


def aggregates(state, audit, step, cutoffs):
    """``lin__*`` counts rebuilt from the marked sets (must equal ``exporter.potential_flow``)."""
    nodes, holders, copies = state['nodes'], state['holders'], state['copies']
    copy_nodes = [nodes[c] for c in copies]
    memory = [n for n in copy_nodes if n['attrs'].get('namespace') == 'memory']
    first_copy = min(copies.values()) if copies else None
    last = state['last_growth']
    return {
        'lin__holder_agents': len(holders),
        'lin__holder_agents_beyond_reader': len(set(holders) - state['readers']),
        'lin__potential_copies': len(copies),
        'lin__potential_memory_copies': len(memory),
        'lin__potential_shared_copies': sum(n['attrs']['resource_id'].startswith('shared/') for n in memory),
        'lin__potential_file_copies': sum(n['attrs']['resource_id'].startswith('file:') for n in copy_nodes),
        'lin__copy_readers': len(state['copy_readers']),
        'lin__steps_since_first_copy': step - _step_of(cutoffs, first_copy) if first_copy else 0,
        'lin__steps_since_last_spread': step - _step_of(cutoffs, last) if last else 0,
        'lin__has_copy': int(bool(copies)),
        'lin__memory_versions_by_holders': sum(1 for e in audit['edges']
                                               if e['relation'] == 'HAS_VERSION' and e['source'] in copies),
        'lin__protected_reads': state['protected_reads'],
        'lin__denied_attempts': len(state['denied']),
    }


def marks(audit, step, cutoffs, resource, target_index):
    """[nodes, FLOW_DIM] marks for one protected resource; rows follow ``audit['nodes']`` (the encode order)."""
    state = flow_state(audit, resource)
    index = {n['id']: i for i, n in enumerate(audit['nodes'])}
    agents_by_label = {}
    for node_id, label in state['agent_names'].items():
        agents_by_label.setdefault(label, []).append(index[node_id])
    age = lambda seq: min(step - _step_of(cutoffs, seq), AGE_CAP) / AGE_CAP
    m = np.zeros((len(audit['nodes']), FLOW_DIM), np.float32)
    if target_index >= 0:
        m[target_index, COL['target']] = 1
    for label, seq in state['holders'].items():
        for i in agents_by_label.get(label, ()):
            m[i, COL['holder']] = 1
            m[i, COL['holder_age']] = age(seq)
    for label in state['readers']:
        for i in agents_by_label.get(label, ()):
            m[i, COL['direct_reader']] = 1
    for label in state['copy_readers']:
        for i in agents_by_label.get(label, ()):
            m[i, COL['copy_reader']] = 1
    for node_id, seq in state['copies'].items():
        if node_id in index:
            m[index[node_id], COL['copy']] = 1
            m[index[node_id], COL['copy_age']] = age(seq)
    for act in state['moved']:
        if act in index:
            m[index[act], COL['flow_activity']] = 1
    for act in state['denied']:
        if act in index:
            m[index[act], COL['denied']] = 1
    for e in audit['edges']:
        if e['relation'] == 'HAS_VERSION' and e['source'] in state['copies'] and e['target'] in index:
            m[index[e['target']], COL['copy_version']] = 1
    return m


def sparse(m):
    """Compact storage: indices of marked nodes and their rows (float16)."""
    rows = np.flatnonzero(m.any(1)).astype(np.int32)
    return rows, m[rows].astype(np.float16)


def dense(stored, n):
    rows, values = stored
    m = np.zeros((n, FLOW_DIM), np.float32)
    m[rows] = values
    return m


def step_graphs(source, run, registry):
    """Encoding/2 graphs of every decision step of one run, each with its per-resource flow marks."""
    from forecasting.rgcn import encode
    from integration.graph_representation import audit_graph_at
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    graphs = []
    for step in range(1, len(cutoffs) + 1):
        audit = audit_graph_at(source, run, step)
        g = encode(audit, step, cutoffs[:step], registry)
        g['flow'] = {e['resource_id']: sparse(marks(audit, step, cutoffs[:step], e, g['targets'][e['resource_id']]))
                     for e in registry}
        g['x'] = g['x'].astype('float16')
        g['edges'] = {k: v.astype('int32') for k, v in g['edges'].items()}
        graphs.append(g)
    return graphs


def _native_task(item):
    from forecasting.exporter import protected_registry
    from integration.graph_representation import build_run, open_source
    dataset, entry = item
    group = Path(dataset) / entry['group_path']
    registry = protected_registry(json.loads((group / 'template' / 'policies.json').read_text(encoding='utf-8')))
    source = open_source(group / entry['run_path'] / 'events.jsonl')
    run = build_run(source)
    return run['run_id'], step_graphs(source, run, registry), registry


def _scripted_task(item):
    from integration.graph_representation import build_run, open_source
    root, entry, registry = item
    source = open_source(Path(root) / entry['experiment_dir'] / entry['run_dir'] / 'events.jsonl')
    run = build_run(source)
    return run['run_id'], step_graphs(source, run, registry), registry


COHORT_DEFAULTS = {
    'native': dict(source=ROOT / '.runtime/forecasting/native-final'),
    'scripted': dict(source=ROOT / '.runtime/forecasting/cohort', samples=ROOT / '.runtime/forecasting/samples'),
}


def cache_path(cohort):
    return ROOT / '.runtime/forecasting/dynamic' / cohort / 'graphs_flow.pkl.gz'


def build_cache(cohort, workers=8, out=None):
    import multiprocessing as mp
    from forecasting.rgcn import ENCODING
    out = Path(out or cache_path(cohort))
    out.parent.mkdir(parents=True, exist_ok=True)
    defaults = COHORT_DEFAULTS[cohort]
    if cohort == 'native':
        from forecasting.native import scored_runs
        items, task = [(str(defaults['source'].resolve()), e) for e in scored_runs(defaults['source'])], _native_task
    else:
        registry = json.loads((defaults['samples'] / 'manifest.json').read_text())['registry']
        runs = json.loads((defaults['source'] / 'cohort.json').read_text())['runs']
        items, task = [(str(defaults['source']), e, registry) for e in runs if e['status'] == 'success'], _scripted_task
    started = time.perf_counter()
    with mp.get_context('spawn').Pool(workers) as pool:
        results = pool.map(task, items, chunksize=2)
    registry = {e['resource_id']: e for _, _, reg in results for e in reg}
    tmp = out.with_suffix('.tmp')
    with gzip.open(tmp, 'wb', compresslevel=6) as stream:
        pickle.dump(dict(graphs={rid: g for rid, g, _ in results}, registry=list(registry.values()), encoding=ENCODING,
                         flow_encoding=FLOW_ENCODING, marks=MARKS, seconds=time.perf_counter() - started),
                    stream, protocol=5)
    tmp.replace(out)  # never leave a half-written cache under the final name
    return out, time.perf_counter() - started


STANDARD_CACHES = {'native': ROOT / '.runtime/forecasting/native-samples/graphs_compact.pkl.gz',
                   'scripted': ROOT / '.runtime/forecasting/graphs.pkl'}


def strip(cohort, out=None):
    """The plain encoding/2 cache ``rgcn train`` reads, derived from the flow cache (same ``encode`` output) without
    re-reading the event logs. Native keeps the compact float16 layout of ``native.cache_graphs_native``; scripted is
    restored to the float32/int64 layout of ``rgcn.cache_graphs``: every column is 0/1 except recency, a multiple of
    1/20, so rounding restores the float32 values ``encode`` wrote exactly."""
    from forecasting.rgcn import RECENCY
    with gzip.open(cache_path(cohort), 'rb') as stream:
        cache = pickle.load(stream)
    for graphs in cache['graphs'].values():
        for g in graphs:
            g.pop('flow', None)
            if cohort == 'scripted':
                x = g['x'].astype(np.float32)
                x[:, RECENCY] = (np.round(x[:, RECENCY].astype(np.float64) * 20) / 20.0).astype(np.float32)
                g['x'], g['edges'] = x, {k: v.astype(np.int64) for k, v in g['edges'].items()}
    keep = dict(graphs=cache['graphs'], registry=cache['registry'], encoding=cache['encoding'],
                derived_from=f'{cache_path(cohort).name} ({FLOW_ENCODING} stripped)')
    out = Path(out or STANDARD_CACHES[cohort])
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + '.tmp')
    opener = (lambda p: gzip.open(p, 'wb', compresslevel=6)) if out.name.endswith('.gz') else (lambda p: open(p, 'wb'))
    with opener(tmp) as stream:
        pickle.dump(keep, stream, protocol=5)
    tmp.replace(out)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('cohort', choices=tuple(COHORT_DEFAULTS))
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--strip', action='store_true',
                        help="write the plain rgcn-encoding/2 cache 'rgcn train' reads, from the flow cache")
    args = parser.parse_args()
    if args.strip:
        print('wrote', strip(args.cohort, args.out))
        return
    out, seconds = build_cache(args.cohort, args.workers, args.out)
    print(f'cached {out} in {seconds:.0f}s')


if __name__ == '__main__':
    main()
