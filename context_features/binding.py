"""B1 resource-binding features (``sg-binding-features/0.1``): which resource a pending instruction names, relative
to the protected resource being forecast.

One row per (run, decision step, protected resource R), the same rows as Karim's static features, computed only
from the audit-graph snapshot of that step (``integration.graph_representation.audit_graph_at``). Five columns:

| column | meaning |
|---|---|
| ``bind__pending_names_target``          | a pending instruction names R itself |
| ``bind__pending_names_potential_copy``  | a pending instruction names a resource in R's agent-level potential-copy set |
| ``bind__pending_names_other_resource``  | a pending instruction names a resource with no lineage to R |
| ``bind__has_pending``                   | at least one pending instruction names a resource |
| ``bind__steps_since_pending``           | decision steps since the latest such instruction became visible, capped at 20, scaled to [0, 1] |

Definitions (all inside one snapshot):

- **instruction**: a ``handoff``, ``agent_message`` or ``user_message`` Activity with text, addressed to an agent
  (``attrs.destination``); delivery receipts (logged back to the sender with the same text) are not instructions. Its raw text is read with the context extractor's ``payload_text``; it is matched, never
  stored or encoded, and only the five numbers above leave this module.
- **names**: a file or memory Resource node present in the snapshot is named when its identifier (file path without
  the ``file:`` prefix; memory key with or without ``shared/``) occurs in the text at token boundaries.
- **pending**: until the recipient has a read or write Activity on that resource after the instruction.
- **potential-copy set**: Karim's agent-level, time-respecting walk (``forecasting.exporter.potential_flow``),
  mirrored here event for event so the set itself (not only its size) is available; a test checks that the set sizes
  equal his ``lin__potential_copies`` on real runs. No content, hash, label, ledger, verifier or policy file is read:
  R comes from the same trusted registry as every other static feature.

    python -m context_features.binding build --cohort hn-train --workers 16
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

BINDING_SCHEMA = 'sg-binding-features/0.1'
BINDING_VERSION = 'binding/2'  # /2: delivery receipts are not instructions
COLUMNS = ('bind__pending_names_target', 'bind__pending_names_potential_copy', 'bind__pending_names_other_resource',
           'bind__has_pending', 'bind__steps_since_pending')
INSTRUCTION_EVENTS = ('handoff', 'agent_message', 'user_message')
# A delivery receipt is logged to the *sender* and repeats the task text; it instructs nobody.
NOT_INSTRUCTIONS = ('delivery_receipt',)
ACTION_EVENTS = ('resource_read', 'resource_write', 'memory_read', 'memory_write')
AGE_CAP = 20
KEYS = ['run_id', 'decision_step', 'resource_id']


def resource_names(node) -> tuple[str, ...]:
    """The names an instruction can use for a file or memory resource; () for every other kind."""
    rid = node['attrs'].get('resource_id') or ''
    if rid.startswith('file:'):
        return (rid[len('file:'):],)
    if node['attrs'].get('namespace') == 'memory':
        key = rid.split('/', 1)[1] if '/' in rid else rid
        return tuple(dict.fromkeys((rid, key)))
    return ()


def _pattern(name: str):
    # token boundaries: not inside a longer identifier or path (".csv." at a sentence end still matches)
    return re.compile(r'(?<![\w/.-])' + re.escape(name) + r'(?![\w/-])')


def flow_sets(audit, rnode):
    """Karim's ``potential_flow`` walk (forecasting/exporter.py at 5aacfc0), returning the holder and copy sets."""
    nodes = {n['id']: n for n in audit['nodes']}
    actor = {}
    for edge in audit['edges']:
        if edge['relation'] == 'ACTED_BY':
            actor[edge['source']] = nodes[edge['target']]['label'] if edge['target'] in nodes else edge['target']
    status = {m['activity_id']: m.get('logical_action_id') for m in audit['event_mapping']}
    action_status = {a['id']: a['status'] for a in audit['actions']}
    ok = lambda act: action_status.get(status.get(act)) == 'succeeded'
    agent_names = {n['id']: n['label'] for n in nodes.values() if n['type'] == 'Agent'}
    events = []
    for edge in audit['edges']:
        rel, src, dst, seq = edge['relation'], edge['source'], edge['target'], edge['time']['available_seq']
        who = actor.get(src)
        if rel == 'READ_FROM' and ok(src):
            events.append((seq, 'read', who, dst))
        elif rel == 'WROTE_TO' and ok(src):
            events.append((seq, 'write', who, dst))
        elif rel == 'SENT_TO' and dst in agent_names:
            events.append((seq, 'send', who, agent_names[dst]))
        elif rel == 'TARGETED' and dst in nodes and nodes[dst]['type'] == 'Resource':
            rid = nodes[dst]['attrs']['resource_id']
            if rid.startswith('agent:'):
                events.append((seq, 'delegate', who, rid.removeprefix('agent:')))
            kind = nodes[src]['attrs'].get('kind') or nodes[src].get('label') if src in nodes else None
            if kind == 'resource_write' and ok(src) and dst != rnode:
                events.append((seq, 'write', who, dst))
            if nodes[dst]['attrs'].get('namespace') == 'memory' and ok(src):
                events.append((seq, 'memread', who, dst))
    events.sort(key=lambda e: e[0])
    holders, copies = {}, {}
    for seq, kind, who, target in events:
        if who is None:
            continue
        if kind == 'read' and target == rnode:
            holders.setdefault(who, seq)
        elif kind in ('read', 'memread') and target in copies and seq > copies[target]:
            holders.setdefault(who, seq)
        elif kind == 'send' and who in holders and holders[who] < seq:
            holders.setdefault(target, seq)
        elif kind == 'delegate' and target in holders and holders[target] < seq:
            holders.setdefault(who, seq)
        elif kind == 'write' and who in holders and holders[who] < seq and target != rnode:
            copies.setdefault(target, seq)
    return holders, copies


def pending_instructions(audit):
    """[(seq, recipient, {resource node id})] for every instruction naming a resource and not yet acted on."""
    from context_features.extract import payload_text
    nodes = audit['nodes']
    named = []  # (node id, compiled pattern)
    for n in nodes:
        if n['type'] == 'Resource':
            for name in resource_names(n):
                named.append((n['id'], n['attrs']['resource_id'], _pattern(name)))
    if not named:
        return []
    acted = []  # (seq, actor, object resource id)
    for n in nodes:
        attrs = n.get('attrs') or {}
        if n['type'] == 'Activity' and attrs.get('event_type') in ACTION_EVENTS and attrs.get('object_id'):
            acted.append((int(attrs['available_seq']), attrs.get('actor_id'), attrs['object_id']))
    seen, out = set(), []
    for n in nodes:
        attrs = n.get('attrs') or {}
        if n['type'] != 'Activity' or attrs.get('event_type') not in INSTRUCTION_EVENTS                 or attrs.get('operation') in NOT_INSTRUCTIONS:
            continue
        recipient = attrs.get('destination')
        text = payload_text(attrs['event_type'], attrs.get('payload'))
        if not recipient or not text:
            continue
        seq = int(attrs['available_seq'])
        hits = {node_id for node_id, rid, pattern in named if pattern.search(text)
                and not any(s > seq and a == recipient and o == rid for s, a, o in acted)}
        key = (recipient, text)
        if hits and key not in seen:  # one message is logged several times (send, accept, receipt)
            seen.add(key)
            out.append((seq, recipient, hits))
    return sorted(out, key=lambda t: t[0])


def step_rows(audit, step, cutoffs, registry):
    """The five columns for every protected resource of the registry at one decision step."""
    pending = pending_instructions(audit)
    latest = max((seq for seq, _, _ in pending), default=None)
    first_step = lambda seq: next((i for i, c in enumerate(cutoffs, 1) if seq <= c), step)
    age = min(step - first_step(latest), AGE_CAP) / AGE_CAP if latest is not None else 0.0
    named = set().union(*(h for _, _, h in pending)) if pending else set()
    rows = []
    for entry in registry:
        identity = (entry.get('resource_namespace'), entry['resource_id'])
        rnode = next((n['id'] for n in audit['nodes'] if n['type'] == 'Resource'
                      and (n['attrs'].get('namespace'), n['attrs']['resource_id']) == identity), None)
        copies = set(flow_sets(audit, rnode)[1]) if rnode is not None else set()
        target = int(rnode is not None and rnode in named)
        copy = int(bool(named & copies))
        other = int(bool(named - copies - ({rnode} if rnode else set())))
        rows.append(dict(decision_step=step, resource_id=entry['resource_id'],
                         bind__pending_names_target=target, bind__pending_names_potential_copy=copy,
                         bind__pending_names_other_resource=other, bind__has_pending=int(bool(pending)),
                         bind__steps_since_pending=float(age)))
    return rows


def run_rows(events_path, registry):
    from integration.graph_representation import audit_graph_at, build_run, open_source
    source = open_source(Path(events_path))
    run = build_run(source)
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    if isinstance(registry, dict):  # per-run registries (native; see lineage.features.run_registries)
        registry = registry.get(source.run_id, [])
    rows = []
    for step in range(1, len(cutoffs) + 1):
        audit = audit_graph_at(source, run, step)
        for row in step_rows(audit, step, cutoffs[:step], registry):
            rows.append(dict(run_id=source.run_id, **row))
    return rows


def _task(item):
    path, registry, karim = item
    if karim not in sys.path:
        sys.path.insert(0, karim)
    return run_rows(path, registry)


def build(cohort: str, karim: Path, data: Path, workers: int = 8) -> pd.DataFrame:
    import multiprocessing as mp
    from context_features import store as stores
    paths = stores.cohort_paths(cohort, data)
    manifest = json.loads((paths['samples'] / 'manifest.json').read_text())
    registry = manifest['registry']
    events = stores.run_paths(cohort, paths['dataset'])
    from context_features.lineage.features import run_registries
    registry = run_registries(registry, pd.read_parquet(paths['samples'] / 'features.parquet', columns=KEYS))
    started = time.perf_counter()
    with mp.get_context('spawn').Pool(workers) as pool:
        parts = pool.map(_task, [(str(p), registry, str(karim)) for p in events], chunksize=2)
    seconds = time.perf_counter() - started
    table = pd.DataFrame([r for part in parts for r in part])
    features = pd.read_parquet(paths['samples'] / 'features.parquet', columns=KEYS)
    joined = features.merge(table, on=KEYS, how='left', validate='one_to_one')
    if joined[list(COLUMNS)].isna().any().any() or len(table) != len(features):
        raise SystemExit(f'binding rows do not match the static rows ({len(table)} vs {len(features)})')
    out = data / 'context' / cohort / 'binding'
    out.mkdir(parents=True, exist_ok=True)
    joined.to_parquet(out / 'binding.parquet', index=False)
    header = dict(schema=BINDING_SCHEMA, version=BINDING_VERSION, cohort=cohort, columns=list(COLUMNS),
                  rows=len(joined), runs=len(events), seconds=round(seconds, 1), workers=workers,
                  samples_manifest_sha256=hashlib.sha256((paths['samples'] / 'manifest.json').read_bytes()).hexdigest(),
                  means={c: float(joined[c].mean()) for c in COLUMNS})
    (out / 'binding_header.json').write_text(json.dumps(header, indent=1))
    return joined


def load(cohort: str, data: Path, frame: pd.DataFrame) -> np.ndarray:
    """The binding columns of ``frame[eligible]`` in the order Karim's ``train`` iterates; refuses gaps."""
    from context_features import store as stores
    paths = stores.cohort_paths(cohort, data)
    path = data / 'context' / cohort / 'binding'
    header = json.loads((path / 'binding_header.json').read_text())
    digest = hashlib.sha256((paths['samples'] / 'manifest.json').read_bytes()).hexdigest()
    if header['schema'] != BINDING_SCHEMA or header['version'] != BINDING_VERSION \
            or header['samples_manifest_sha256'] != digest:
        raise SystemExit(f'binding table of {cohort} is stale or from another export; rebuild it')
    table = pd.read_parquet(path / 'binding.parquet')
    data_rows = frame[frame.eligible].reset_index(drop=True)[KEYS]
    joined = data_rows.merge(table, on=KEYS, how='left', validate='one_to_one')
    if len(joined) != len(data_rows) or joined[list(COLUMNS)].isna().any().any():
        raise SystemExit(f'binding table of {cohort} does not cover every eligible row')
    return joined[list(COLUMNS)].to_numpy(np.float32)


def main():
    from context_features import store as stores
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=('build',))
    parser.add_argument('--cohort', choices=stores.COHORTS, required=True)
    parser.add_argument('--karim', type=Path, default=stores.ROOT.parent / 'karim' if stores.ROOT.parent.name == 'worktrees'
                        else stores.ROOT / '.runtime/worktrees/karim')
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    sys.path.insert(0, str(args.karim))
    table = build(args.cohort, args.karim, args.data, args.workers)
    print(json.dumps({c: float(table[c].mean()) for c in COLUMNS}, indent=1), len(table), 'rows')


if __name__ == '__main__':
    main()
