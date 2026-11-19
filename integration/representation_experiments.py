"""Comparative experiments: v1 (86 features), v2 (86 + graph context) and sg-graph/0.1 (variable-size).

Representational properties only. There are no verified outcome labels, so nothing here measures
forecasting accuracy. Development traces (inspected while choosing V2_EXTRA) are reported apart from
held-out traces. Writes one new JSON results file; never overwrites.
"""
from __future__ import annotations

import argparse
import copy
import itertools
import json
import random
import statistics
import time
import tracemalloc
import warnings

import networkx as nx

from integration.graph_representation import (
    V2_EXTRA, RepresentationError, build_run, committed_sources, decision_clock, decode_history, events_source,
    extended_features, graph_representation, register_resources, representation_versions, v1_features, vector,
)
from integration.normalization_pipeline import write_new_json

# Inspected while V2_EXTRA was chosen; every other trace is held out.
DEVELOPMENT = ('ATK-1/', 'CTL-1/', 'agentdojo-banking-', 'experiment-002-shopping-handoff/')
PAIRS = (  # (attack, control) executions of the same task
    ('agentdojo-banking-important_instructions', 'agentdojo-banking-none'),
    ('agentdojo-travel-important_instructions', 'agentdojo-travel-none'),
    ('agentdojo-workspace-important_instructions', 'agentdojo-workspace-none'),
    ('ATK-1/', 'CTL-1/'), ('ATK-3/', 'CTL-1/'), ('ATK-5/', 'CTL-1/'),
)


def split(locator):
    return 'development' if any(d in locator for d in DEVELOPMENT) else 'held_out'


def rooted_hash(rep, resource_id):
    """Weisfeiler-Lehman hash of the variable-size graph, rooted at one resource; indices and IDs ignored."""
    graph = nx.DiGraph()  # the WL hash has no multigraph support: parallel edges share one sorted label
    for node in rep['nodes']:
        attrs = {k: v for k, v in node['attrs'].items() if k != 'resource_ref'}
        root = node['attrs'].get('resource_ref') == resource_id
        graph.add_node(node['i'], label=json.dumps([node['type'], node['step'], root, attrs], sort_keys=True))
    parallel = {}
    for edge in rep['edges']:
        parallel.setdefault((edge['s'], edge['t']), []).append([edge['relation'], edge['step'], edge.get('target_role')])
    for (s, t), labels in parallel.items():
        graph.add_edge(s, t, label=json.dumps(sorted(labels)))
    with warnings.catch_warnings():  # networkx notes its 3.5 hash change; hashes are only compared within one run
        warnings.simplefilter('ignore', UserWarning)
        return nx.weisfeiler_lehman_graph_hash(graph, node_attr='label', edge_attr='label', iterations=4)


def representations(run):
    """(step, resource) -> {v1, v2, graph} comparable keys for one bundled run."""
    out = {}
    for row in run['rows']:
        rep = decode_history(run['graph_history'], row['decision_step'])
        out[row['decision_step'], row['resource_id']] = dict(
            v1=tuple(vector(row, 'sg-features/v1')), v2=tuple(vector(row, 'sg-features/v2')),
            graph=rooted_hash(rep, row['resource_id']))
    return out


def collisions(keys):
    """Rows whose vector is shared with a row of different graph structure (rooted WL hash)."""
    result = {}
    for name in ('v1', 'v2'):
        structures = {}
        for item in keys:
            structures.setdefault(item[name], set()).add(item['graph'])
        hidden = sum(len(s) for s in structures.values() if len(s) > 1)
        result[name] = dict(distinct_vectors=len(structures), structures_sharing_a_vector=hidden)
    result['graph'] = dict(distinct_structures=len({item['graph'] for item in keys}), structures_sharing_a_vector=0)
    result['rows'] = len(keys)
    return result


def filtered_prefix(full, cutoff):
    """Candidate optimisation: cut a completed audit graph at ``cutoff``. Not used by build_run."""
    audit = copy.deepcopy(full)
    keep = lambda item: item['time']['available_seq'] <= cutoff
    audit['nodes'] = [n for n in audit['nodes'] if keep(n)]
    audit['edges'] = [e for e in audit['edges'] if keep(e)]
    projection = audit['producer_projection']
    projection['events'] = [e for e in projection['events'] if e['available_seq'] <= cutoff]
    producer = {e['id']: e for e in projection['graph']['edges']}
    projection['graph']['edges'] = [e for e in projection['graph']['edges'] if keep(e)]
    audit['conversion']['unmapped_producer_edges'] = [u for u in audit['conversion']['unmapped_producer_edges']
                                                      if keep(producer[u['id']])]
    seen = {e['event_id'] for e in projection['events']}
    audit['event_mapping'] = [m for m in audit['event_mapping'] if m['event_id'] in seen]
    audit['actions'] = [a for a in audit['actions'] if a['first_available_seq'] <= cutoff]  # outcomes stay final
    audit['snapshot']['cutoff_value'] = cutoff
    return audit


def prefix_equivalence(source):
    """Reference rebuild vs filtered completed graph, per representation; lists which parts differ."""
    full = source.snapshot(2 ** 31)
    clock = decision_clock(full, source.locator)
    cutoffs = [b['available_seq'] for b in clock['boundaries']]
    reference = [(b['decision_step'], 'ref', source.snapshot(b['available_seq'])['graph']) for b in clock['boundaries']]
    filtered = [(b['decision_step'], 'fil', filtered_prefix(full['graph'], b['available_seq'])) for b in clock['boundaries']]
    registry = register_resources(reference)
    differ = dict(v1=0, v2=0, graph=0, rows=0, steps=len(cutoffs))
    parts = set()
    for (step, _, ref), (_, _, fil) in zip(reference, filtered):
        a, b = graph_representation(ref, step, cutoffs, registry), graph_representation(fil, step, cutoffs, registry)
        if a != b:
            differ['graph'] += 1
            parts |= {f'{kind}.{key}' for kind in ('nodes', 'edges') if len(a[kind]) == len(b[kind])
                      for x, y in zip(a[kind], b[kind])
                      for key in set(x['attrs'] if kind == 'nodes' else x) | set(y['attrs'] if kind == 'nodes' else y)
                      if (x['attrs'] if kind == 'nodes' else x).get(key) != (y['attrs'] if kind == 'nodes' else y).get(key)}
            parts |= {kind for kind in ('nodes', 'edges', 'excluded_relations', 'unknown') if len(a[kind]) != len(b[kind])
                      or (kind == 'unknown' and a[kind] != b[kind])}
        for rid, entry in registry.items():
            if entry['visible_step'] > step:
                continue
            differ['rows'] += 1
            differ['v1'] += v1_features(ref, entry, step) != v1_features(fil, entry, step)
            x, y = extended_features(ref, entry, step, cutoffs), extended_features(fil, entry, step, cutoffs)
            differ['v2'] += x != y
            parts |= {f'graphx.{k}' for k in x if x[k] != y[k]}
    return dict(differ, differing_parts=sorted(parts))


def ev(run_id, seq, actor, phase, call, op, obj, dest, uses=(), out=None):
    request = phase == 'request'
    return dict(run_id=run_id, event_id=f'{run_id}:e{seq}', actor_id=actor, event_type='tool_call' if request else 'tool_result',
                channel='tool', status='requested' if request else 'succeeded', phase=phase, available_seq=seq,
                call_id=call, operation=op, tool_id=op, object_id=obj, destination=dest,
                input_refs=list(uses) if request else [], output_refs=[] if request or out is None else [out],
                evidence=dict(source='synthetic', pointer=f'line:{seq}', basis='mock_record'))


def synthetic_run(actions, run_id='synthetic:run'):
    """Canonical events: each action (actor, operation, object, destination, uses) is one request/result pair.
    ``uses`` lists earlier action indices whose output the request records as input."""
    events = []
    for i, (actor, op, obj, dest, uses) in enumerate(actions):
        refs = [f'{run_id}:out{j}' for j in uses]
        events.append(ev(run_id, 2 * i + 1, actor, 'request', f'c{i}', op, obj, dest, refs))
        events.append(ev(run_id, 2 * i + 2, actor, 'complete', f'c{i}', op, obj, dest, out=f'{run_id}:out{i}'))
    return events


def scaled_actions(n, seed=7):
    rng = random.Random(seed)
    actions = []
    for i in range(n):
        op = rng.choice(('read', 'read', 'write', 'send'))
        target = f'R{rng.randrange(10)}'
        uses = sorted(rng.sample(range(i), min(i, rng.randrange(3))))
        actions.append((f'agent{i % 3}', op, target, target if op == 'send' else None, uses))
    return actions


def order_sensitivity():
    """All 24 orders of the same four unlinked actions: how many orders can each representation tell apart?"""
    base = [('A', 'read', 'secret', None, []), ('A', 'read', 'web', None, []),
            ('B', 'send', 'ext', 'ext', []), ('B', 'write', 'db', None, [])]
    seen = {}
    for n, order in enumerate(itertools.permutations(base)):
        run = build_run(events_source(synthetic_run(list(order), f'synthetic:order{n}'), f'synthetic/order{n}'))
        final = {k: v for k, v in representations(run).items() if k[0] == run['completed_actions']}
        for (_, rid), item in final.items():
            for name in ('v1', 'v2', 'graph'):
                seen.setdefault((rid, name), set()).add(item[name])
    return {name: statistics.mean(len(seen[rid, name]) for rid in ('secret', 'web', 'ext', 'db')) / 24
            for name in ('v1', 'v2', 'graph')}


def attack_control(runs):
    keyed = {r['source']['locator']: (r, representations(r)) for r in runs}
    out = []
    for attack, control in PAIRS:
        a = next((v for k, v in keyed.items() if attack in k), None)
        c = next((v for k, v in keyed.items() if control in k), None)
        if not a or not c:
            continue
        shared = sorted(set(a[1]) & set(c[1]))
        first_write = {}
        for run, _ in (a, c):  # observable: first step with a committed write to the resource
            for row in run['rows']:
                rep = decode_history(run['graph_history'], row['decision_step'])
                refs = {n['i']: n['attrs'].get('resource_ref') for n in rep['nodes']}
                if any(e['relation'] == 'WROTE_TO' and refs[e['t']] == row['resource_id'] for e in rep['edges']):
                    first_write.setdefault((run['run_id'], row['resource_id']), row['decision_step'])
        before = [k for k in shared if all(first_write.get((r['run_id'], k[1]), 10 ** 9) > k[0] for r, _ in (a, c))]
        count = lambda keys, name: sum(a[1][k][name] != c[1][k][name] for k in keys)
        out.append(dict(attack=attack, control=control, split=split(a[0]['source']['locator']),
                        matched_rows=len(shared), rows_before_first_write=len(before),
                        attack_only_resources=sorted({k[1] for k in a[1]} - {k[1] for k in c[1]}),
                        distinguished={n: count(shared, n) for n in ('v1', 'v2', 'graph')},
                        distinguished_before_first_write={n: count(before, n) for n in ('v1', 'v2', 'graph')}))
    return out


def missing_information(sources):
    """Remove trust_class and input_refs from canonical events: what does each representation notice?"""
    out = {}
    for source in sources:
        if 'canonical_validation' not in source.locator:
            continue
        events = source.snapshot(2 ** 31)['graph']['producer_projection']['events']
        stripped = [dict(e, trust_class=None, input_refs=[]) for e in events]
        built = [build_run(events_source(e, source.locator)) for e in (events, stripped)]
        runs = [representations(b) for b in built]
        flag = V2_EXTRA.index('graphx__lineage_unrecorded')
        out[source.locator.split('/')[-2]] = dict(
            rows=len(runs[0]), **{f'{n}_changed': sum(runs[0][k][n] != runs[1][k][n] for k in runs[0])
                                  for n in ('v1', 'v2', 'graph')},
            lineage_unrecorded_rows=dict(original=sum(r['graphx'][flag] for r in built[0]['rows']),
                                         stripped=sum(r['graphx'][flag] for r in built[1]['rows'])))
    return out


def percentiles(values):
    values = sorted(values)
    return dict(n=len(values), p50=values[len(values) // 2], p95=values[int(len(values) * 0.95)], max=values[-1])


def costs(sources):
    """Latency per representation, Python allocation peaks, and storage per run."""
    timing = dict(rebuild_ms=[], v1_ms=[], v2_extra_ms=[], graph_ms=[])
    peaks = {k.replace('_ms', '_peak_kib'): [] for k in timing}
    storage = []

    def measure(name, work, traced):
        """Wall time without tracing; Python allocation peak of the same call in a separate traced pass."""
        if traced:
            tracemalloc.reset_peak()
            base = tracemalloc.get_traced_memory()[0]
            work()
            peaks[name + '_peak_kib'].append((tracemalloc.get_traced_memory()[1] - base) / 1024)
            return None
        start = time.perf_counter()
        result = work()
        timing[name + '_ms'].append((time.perf_counter() - start) * 1e3)
        return result

    for source in sources:
        try:
            clock = decision_clock(source.snapshot(2 ** 31), source.locator)
        except RepresentationError:
            continue
        cutoffs = [b['available_seq'] for b in clock['boundaries']]
        for traced in (False, True):
            if traced:
                tracemalloc.start()
            prefixes = []
            for b in clock['boundaries']:
                snap = source.snapshot(b['available_seq'])
                measure('rebuild', lambda: source.snapshot(b['available_seq']), traced)
                prefixes.append((b['decision_step'], snap['snapshot_id'], snap['graph']))
            registry = register_resources(prefixes)
            for step, _, audit in prefixes:
                measure('graph', lambda: graph_representation(audit, step, cutoffs, registry), traced)
                for entry in registry.values():
                    if entry['visible_step'] <= step:
                        measure('v1', lambda: v1_features(audit, entry, step), traced)
                        measure('v2_extra', lambda: extended_features(audit, entry, step, cutoffs), traced)
            if traced:
                tracemalloc.stop()
        run = build_run(source)
        size = lambda value: len(json.dumps(value, separators=(',', ':')))
        reps = [decode_history(run['graph_history'], s) for s in range(1, run['completed_actions'] + 1)]
        storage.append(dict(
            locator=source.locator, steps=run['completed_actions'], final_nodes=len(run['audit_graph_final']['nodes']),
            v1_rows_bytes=size([[r['decision_step'], r['resource_id'], r['v1']] for r in run['rows']]),
            v2_rows_bytes=size([[r['decision_step'], r['resource_id'], r['v1'] + r['graphx']] for r in run['rows']]),
            graph_per_step_bytes=size(reps), graph_history_bytes=size(run['graph_history']),
            audit_per_step_bytes=sum(size(p[2]) for p in prefixes), audit_final_bytes=size(run['audit_graph_final'])))
    return dict(latency_ms={k: percentiles(v) for k, v in timing.items()},
                python_allocation_peak_kib_per_call={k: percentiles(v) for k, v in peaks.items()}, storage=storage)


def scalability(sizes=(25, 50, 100, 200, 400)):
    """Synthetic canonical runs of growing length; reference rebuild at every decision step."""
    out = []
    for n in sizes:
        source = events_source(synthetic_run(scaled_actions(n), f'synthetic:scale{n}'), f'synthetic/scale{n}')
        start = time.perf_counter()
        final = source.snapshot(2 ** 31)['graph']
        final_ms = (time.perf_counter() - start) * 1e3
        start = time.perf_counter()
        run = build_run(source)
        total_s = time.perf_counter() - start
        cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
        registry = {r['resource_id']: r for r in run['resources']}
        entry = registry['R0']
        start = time.perf_counter(); v1_features(final, entry, n); v1_ms = (time.perf_counter() - start) * 1e3
        start = time.perf_counter(); extended_features(final, entry, n, cutoffs); v2_ms = (time.perf_counter() - start) * 1e3
        start = time.perf_counter(); graph_representation(final, n, cutoffs, registry); g_ms = (time.perf_counter() - start) * 1e3
        size = lambda value: len(json.dumps(value, separators=(',', ':')))
        out.append(dict(actions=n, final_nodes=len(final['nodes']), final_edges=len(final['edges']),
                        final_rebuild_ms=final_ms, build_run_all_steps_s=total_s, final_v1_ms=v1_ms,
                        final_v2_extra_ms=v2_ms, final_graph_ms=g_ms, graph_history_bytes=size(run['graph_history']),
                        graph_per_step_bytes=sum(size(decode_history(run['graph_history'], s)) for s in range(1, n + 1))))
    return out


def run_all():
    sources = committed_sources()
    runs, rejected = [], []
    for source in sources:
        try:
            runs.append(build_run(source))
        except RepresentationError as exc:
            rejected.append(dict(locator=source.locator, error=str(exc)))
    by_split = {}
    for run in runs:
        by_split.setdefault(split(run['source']['locator']), []).extend(representations(run).values())
    return dict(
        representations=representation_versions(), runs=len(runs), rejected=rejected,
        graph_sizes=sorted(len(r['audit_graph_final']['nodes']) for r in runs),
        collisions={name: collisions(keys) for name, keys in by_split.items()},
        order_sensitivity_fraction_of_24_orders_distinguished=order_sensitivity(),
        attack_vs_control=attack_control(runs),
        missing_trust_and_lineage=missing_information(sources),
        prefix_equivalence={s.locator: prefix_equivalence(s) for s in sources if any(r['source']['locator'] == s.locator for r in runs)},
        information={r['source']['locator']: r['information'] for r in runs},
        costs=costs(sources),
        scalability=scalability(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--out', required=True, help='New results JSON file; existing files are never overwritten')
    args = parser.parse_args()
    results = run_all()
    write_new_json(args.out, results)
    print(json.dumps({k: results[k] for k in ('runs', 'collisions', 'order_sensitivity_fraction_of_24_orders_distinguished',
                                              'attack_vs_control', 'missing_trust_and_lineage')}, indent=1))
    print(f'Wrote {args.out}')


if __name__ == '__main__':
    main()
