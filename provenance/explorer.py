"""Provenance graph explorer: replay-order frames with readable labels and a stable organic layout.

Every frame is an independent M5 snapshot (``snapshot_jsonl(k)``, or ``snapshot_benchmark(k)`` for a
published benchmark run); nothing is filtered back
from a later graph. Display labels are derived from recorded event metadata only; original
event types and IDs stay in each element's details.

Layout (presentation only, never a graph relation): free-form, force-relaxed placement.
Nodes already placed at earlier cutoffs are pinned; each new node starts beside its most
recent related neighbour and only new nodes are relaxed (springs along the snapshot's edges,
repulsion and a minimum gap). So a position uses only snapshots <= k, never changes later,
and is deterministic. Overview mode folds event-local records into Leen's logical actions and
aggregates edges; it has its own layout from the same rule.
The HTML is self-contained: D3 is inlined from the vendored, checksum-verified file.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np

from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.normalization import load_records, strict_json
from provenance.snapshots import snapshot_benchmark, snapshot_jsonl

ROOT = Path(__file__).resolve().parents[1]
VIEWER = Path(__file__).with_name('viewer')
D3 = VIEWER / 'vendor' / 'd3.v7.9.0.min.js'
D3_SHA256 = 'f2094bbf6141b359722c4fe454eb6c4b0f0e42cc10cc7af921fc158fceb86539'

GAP = 150      # px; minimum centre distance, leaves room for a circle and its two-line label
SPRING = 175   # px; preferred edge length
GOLDEN = math.pi * (3 - math.sqrt(5))
RADIUS = {'Agent': 24, 'Activity': 16, 'Information': 12, 'Resource': 20}
TYPE_ORDER = {'Activity': 0, 'Agent': 1, 'Resource': 2, 'Information': 3}
MODEL_LIKE = {'model'}

SHOPPING_DEMO = dict(
    path=ROOT / 'docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a/events.jsonl',
    source='docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a/events.jsonl',
    run_context={'run_id': 'fae8cc98-33da-4a90-88c6-8aec2f8fc52a'},
    start=18,
)


def humanize(text):
    """'model_request_started' -> 'Model Request Started'; display only."""
    return ' '.join(w.capitalize() for w in re.split(r'[_\-\s]+', str(text)) if w)


WORDS = re.compile(r'[a-z]+(?:[_-][a-z]+)*(?:\.[a-z0-9]+)?')  # e.g. 'shopping_list.json', 'send_money'


def resource_name(resource_id, run_id=None):
    """Display label from the recorded ID and this run's ID only (never from other or later records).

    Plain lowercase words are humanized ('shopping_list.json' -> 'Shopping List'); anything else (account
    numbers, addresses, digits, capitals, versioned names) stays verbatim. A path segment equal to the
    run ID is dropped ('shopping_task/<run_id>' -> 'Shopping Task'). The exact ID stays in the details.
    """
    if '://' in str(resource_id):  # a URL is its own readable name
        return str(resource_id)
    parts = [p for p in str(resource_id).split('/') if p and p != run_id] or [str(resource_id)]
    return ' / '.join(humanize(Path(p).stem) if WORDS.fullmatch(p) else p for p in parts)


def agent_name(actor):
    name = humanize(actor)
    return name if 'agent' in actor.lower() or actor in {'user', 'system', 'assistant'} else name + ' Agent'


class _Builder:
    def __init__(self):
        self.nodes, self.edges, self.ov_nodes = [], [], []
        self.node_index, self.edge_index, self.ov_index = {}, {}, {}
        self.pos = {'detailed': {}, 'overview': {}}

    # --- labels ---------------------------------------------------------------------
    @staticmethod
    def activity_text(event):
        sub = event['tool_id'] or event['operation']
        sub = humanize(sub) if sub and sub != event['event_type'] else None
        return humanize(event['event_type']), sub

    def op_text(self, action, events):
        tool = next((e['tool_id'] for e in events if e['tool_id']), None)
        if tool:
            return humanize(tool), 'Tool operation'
        first = events[0]
        if first['channel'] in MODEL_LIKE:
            dest = f" · {first['destination']}" if first['destination'] else ''
            return 'Model Request', humanize(first['operation'] or 'model') + dest
        target = first['destination'] if first['destination'] and first['destination'] != first['actor_id'] else None
        sub = f"to {target}" if target else (humanize(first['operation']) if first['operation'] else None)
        return humanize(first['event_type']), sub

def _place(pos, views, links, iterations=240):
    """Give new views a position; views placed earlier stay pinned. Deterministic."""
    order = sorted(views, key=lambda v: (v['first_k'], TYPE_ORDER[v['type']], v['id']))
    new = [v for v in order if v['id'] not in pos]
    if not new:
        return
    rank = {v['id']: i for i, v in enumerate(order)}
    adj = {}
    for a, c in links:
        adj.setdefault(a, []).append(c)
        adj.setdefault(c, []).append(a)
    start, slots = dict(pos), {}
    centre = tuple(np.mean(list(pos.values()), axis=0)) if pos else (0.0, 0.0)
    for view in new:  # beside the most recent related neighbour, on a golden-angle spiral
        anchors = [m for m in adj.get(view['id'], []) if m in start]
        anchor = max(anchors, key=lambda m: rank.get(m, -1)) if anchors else None
        cx, cy = start[anchor] if anchor else centre
        slot = slots[anchor] = slots.get(anchor, 0) + 1
        angle, radius = slot * GOLDEN + rank[view['id']], SPRING * (1 + 0.15 * (slot - 1))
        start[view['id']] = (cx + radius * math.cos(angle), cy + radius * math.sin(angle))
    ids = [v['id'] for v in order]
    index = {n: i for i, n in enumerate(ids)}
    points = np.array([start[n] for n in ids], dtype=float)
    movable = np.array([n not in pos for n in ids])
    pairs = np.array(sorted({tuple(sorted((index[a], index[c]))) for a, c in links
                             if a in index and c in index and a != c}), dtype=int).reshape(-1, 2)
    reach = 2.4 * GAP
    for step in range(iterations):
        delta = points[:, None, :] - points[None, :, :]
        dist = np.hypot(delta[..., 0], delta[..., 1])
        np.fill_diagonal(dist, np.inf)
        push = np.clip((reach - dist) / reach, 0, None) * 5 + np.clip(GAP - dist, 0, None) * 0.5
        force = (delta / np.maximum(dist, 1e-6)[..., None] * push[..., None]).sum(axis=1)
        if len(pairs):
            d = points[pairs[:, 1]] - points[pairs[:, 0]]
            length = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-6)
            pull = ((length - SPRING) * 0.06 / length)[:, None] * d
            np.add.at(force, pairs[:, 0], pull)
            np.add.at(force, pairs[:, 1], -pull)
        force[~movable] = 0
        limit = 2 + 28 * (1 - step / iterations)  # cooling
        size = np.maximum(np.hypot(force[:, 0], force[:, 1]), 1e-9)
        points += force * np.minimum(1, limit / size)[:, None]
    placed = [np.array(p) for p in pos.values()]
    for view in new:  # hard minimum gap: walk a spiral out to the nearest free spot
        x, y = here = points[index[view['id']]]
        for attempt in range(2000):
            if all(math.hypot(here[0] - p[0], here[1] - p[1]) >= GAP for p in placed):
                break
            radius = GAP * 0.25 * math.sqrt(attempt + 1)
            here = (x + radius * math.cos(attempt * GOLDEN), y + radius * math.sin(attempt * GOLDEN))
        placed.append(np.array(here))
        pos[view['id']] = (float(here[0]), float(here[1]))
        view['x'], view['y'] = round(float(here[0]), 1), round(float(here[1]), 1)


def _details(pairs):
    return [[k, v] for k, v in pairs if v not in (None, '', [])]


def build_bundle(path, *, run_context, source, start=None, benchmark=None):
    """All cutoffs 0..n of one execution, each from an independent snapshot.

    ``benchmark`` names a published benchmark format (e.g. 'AgentDojo') read by Leen's adapter;
    otherwise ``path`` is a runtime, Layer-1 or canonical JSONL log.
    """
    if benchmark:
        last = len(benchmark_events(strict_json(Path(path).read_text(encoding='utf-8')), benchmark, source))
        snapshot = lambda k: snapshot_benchmark(path, benchmark, k, run_context=run_context, source=source)  # noqa: E731
    else:
        records, _ = load_records(path)
        last = max((r.get('action_index', i + 1) for i, r in enumerate(records)), default=0)
        snapshot = lambda k: snapshot_jsonl(path, k, run_context=run_context, source=source)  # noqa: E731
    b, frames = _Builder(), []
    prev_nodes, prev_edges, prev_gaps, prev_ov = set(), set(), [], (set(), set())
    for k in range(last + 1):
        snap = snapshot(k)
        frames.append(_frame(b, snap, k, prev_nodes, prev_edges, prev_gaps, prev_ov))
        f = frames[-1]
        prev_nodes = {b.nodes[i]['id'] for i in f['nodes']}
        prev_edges = {b.edges[i]['id'] for i in f['edges']}
        prev_gaps = snap['gaps']
        prev_ov = ({b.ov_nodes[i]['id'] for i in f['ov']['nodes']}, {e['id'] for e in f['ov']['edges']})
    return dict(source=source, run_id=run_context['run_id'], start=min(start if start is not None else last, last),
                nodes=b.nodes, edges=b.edges, ov_nodes=b.ov_nodes, frames=frames)


JSONL_KINDS = {'runtime', 'layer1'}  # every other catalog kind is a benchmark format name for Leen's adapter


def _catalog():
    # Shared with the lab UI; imported lazily so the Shopping demo never depends on it.
    from provenance.lab import pipeline_sources
    return pipeline_sources


def catalog():
    """Every execution the shared source catalog discovers, as {source id: item}. Nothing is listed here."""
    return _catalog().sources()


def source_locator(item):
    """Repo-relative POSIX path: the machine-independent source identity (AgentDojo run IDs digest it)."""
    return Path(item['path']).resolve().relative_to(Path(_catalog().REPO).resolve()).as_posix()


def bundle_for(item, start=None):
    """Bundle for one catalog entry; the run ID comes from the run's own first record."""
    path, source = Path(item['path']), source_locator(item)
    benchmark = None if item['kind'] in JSONL_KINDS else item['kind']
    if benchmark:
        events = benchmark_events(strict_json(path.read_text(encoding='utf-8')), benchmark, source, 1)
        if not events:
            raise ValueError(f'{source}: execution has no events')
        run_id = events[0].run_id
    else:
        first = load_records(path)[0][0]
        run_id = first.get('run_id') or first.get('episode_id')
    return build_bundle(path, run_context={'run_id': run_id}, source=source, start=start, benchmark=benchmark)


def _frame(b, snap, k, prev_nodes, prev_edges, prev_gaps, prev_ov):
    graph = snap['graph']
    run_id = snap['run_context']['run_id']
    events = sorted(graph['producer_projection']['events'], key=lambda e: e['available_seq'])
    by_seq = {e['available_seq']: e for e in events}
    by_id = {e['event_id']: e for e in events}
    activity_event = {m['activity_id']: by_id[m['event_id']] for m in graph['event_mapping']}
    event_activity = {m['event_id']: m['activity_id'] for m in graph['event_mapping']}
    actions = {a['id']: a for a in graph['actions']}
    event_action = {m['event_id']: m['logical_action_id'] for m in graph['event_mapping']}
    producer_edges = graph['producer_projection']['graph']['edges']
    nodes = {n['id']: n for n in graph['nodes']}

    def label_of(nid):
        view = b.nodes[b.node_index[nid]]
        return view['label'] + (f" ({view['sub']})" if view.get('sub') else '')

    # --- detailed nodes: created once, at first appearance ---------------------------
    for node in sorted(graph['nodes'], key=lambda n: (n['time']['available_seq'], n['type'] != 'Activity', n['id'])):
        if node['id'] in b.node_index:
            continue
        attrs, seq, ntype = node['attrs'], node['time']['available_seq'], node['type']
        creator = by_seq.get(seq)
        pointer = f"{node['evidence'][0]['source_id']} {node['evidence'][0]['locator']}"
        view = dict(id=node['id'], type=ntype, kind=attrs.get('kind'), first_k=k, r=RADIUS[ntype])
        if ntype == 'Agent':
            view.update(label=agent_name(attrs['agent_id']), sub='Agent', actor=attrs['agent_id'],
                        details=_details([('Agent ID', attrs['agent_id']), ('First seen', f'T{seq}'),
                                          ('Evidence', pointer), ('Graph ID', node['id'])]))
        elif ntype == 'Activity':
            event = activity_event[node['id']]
            label, sub = b.activity_text(event)
            view.update(label=label, sub=sub, status=event['status'], actor=event['actor_id'], seq=seq,
                        details=_details([('Event type', event['event_type']), ('Agent', f"{agent_name(event['actor_id'])} ({event['actor_id']})"),
                                          ('Recorded status', event['status']), ('Phase', event['phase']),
                                          ('Execution step', f'T{seq} (observation position in the log)'),
                                          ('Tool', event['tool_id']), ('Operation', event['operation']),
                                          ('Recorded target', event['object_id']), ('Destination', event['destination']),
                                          ('Logical action', event_action[event['event_id']]),
                                          ('Evidence', f"{event['evidence']['source']} {event['evidence']['pointer']}"),
                                          ('Event ID', event['event_id']), ('Graph ID', node['id'])]))
        elif ntype == 'Resource':
            view.update(label=resource_name(attrs['resource_id'], run_id),
                        details=_details([('Resource ID', attrs['resource_id']), ('First seen', f'T{seq}'),
                                          ('Evidence', pointer), ('Graph ID', node['id'])]))
        else:  # Information
            kind = attrs.get('kind')
            act = event_activity[creator['event_id']]
            act_label = label_of(act)
            if kind == 'memory_version':
                basis = {'observed_write_id': 'observed write', 'source_revision': 'source revision'}[attrs['version_basis']]
                view.update(label=f"Memory Version {attrs['observed_version_number']}",
                            sub=f"{resource_name(attrs['resource_id'], run_id)} · {basis}",
                            details=_details([('Kind', 'memory version'), ('Memory resource', attrs['resource_id']),
                                              ('Version ID', attrs['version_id']), ('Version basis', attrs['version_basis']),
                                              ('Observed version number', attrs['observed_version_number']),
                                              ('Backend revision', 'not recorded' if attrs['backend_version_number'] is None else attrs['backend_version_number']),
                                              ('Content hash', attrs['content_hash']), ('Written by', f'{act_label}, T{seq}'),
                                              ('Evidence', pointer), ('Graph ID', node['id'])]))
            elif kind == 'resource_version':
                view.update(label=f"{humanize(attrs['state_role'])} State", sub=resource_name(attrs['resource_id'], run_id),
                            details=_details([('Kind', 'partial state observation (changed columns only)'),
                                              ('Resource', attrs['resource_id']), ('Observed by', f'{act_label}, T{seq}'),
                                              ('Evidence', pointer), ('Graph ID', node['id'])]))
            else:
                side = 'in' if any(e['type'] == 'INPUT' and e['source'] == node['id'] and e['target'] == act
                                   for e in producer_edges) else 'out'
                name = {'arguments': 'Call Arguments', 'input_artifact': 'Recorded Input',
                        'output_artifact': 'Recorded Output'}.get(kind, humanize(kind or 'information'))
                view.update(label=name, sub=('for ' if side == 'in' else 'of ') + b.nodes[b.node_index[act]]['label'],
                            details=_details([('Kind', kind), ('Recorded reference', attrs.get('content_ref')),
                                              ('Recorded by', f'{act_label}, T{seq}'), ('Evidence', pointer),
                                              ('Graph ID', node['id'])]))
        view['tip'] = f"{view['type']} · {view['label']}" + (f" — {view['sub']}" if view.get('sub') else '')
        b.node_index[node['id']] = len(b.nodes)
        b.nodes.append(view)

    # --- detailed edges --------------------------------------------------------------
    for edge in graph['edges']:
        if edge['id'] in b.edge_index:
            continue
        basis = edge.get('match_basis') or edge.get('write_basis') or edge.get('version_basis')
        steps = ', '.join(f"T{by_id[i]['available_seq']} ({by_id[i]['evidence']['pointer']})" for i in edge['supporting_event_ids'])
        view = dict(id=edge['id'], relation=edge['relation'], source=edge['source'], target=edge['target'], first_k=k,
                    short=edge['relation'].replace('_', ' ').lower(),
                    tip=f"{label_of(edge['source'])} —{edge['relation']}→ {label_of(edge['target'])}",
                    details=_details([('Relation', edge['relation']), ('From', label_of(edge['source'])),
                                      ('To', label_of(edge['target'])), ('Role', edge['role']), ('Support', edge['support']),
                                      ('Basis', basis), ('Supporting events', steps),
                                      ('Producer edges', ', '.join(edge['origin_relations'])), ('Graph edge ID', edge['id'])]))
        b.edge_index[edge['id']] = len(b.edges)
        b.edges.append(view)

    # --- overview: operations from Leen's logical actions -----------------------------
    op_of_event = {}
    for action in sorted(actions.values(), key=lambda a: (a['first_available_seq'], a['id'])):
        members = [by_id[i] for i in action['event_ids']]
        for event in members:
            op_of_event[event['event_id']] = action['id']
        if action['id'] in b.ov_index:
            continue
        label, sub = b.op_text(action, members)
        view = dict(id=action['id'], type='Activity', kind='operation', label=label, sub=sub, first_k=k, r=19,
                    actor=action['actor_id'], tip=f"Operation · {label}" + (f" — {sub}" if sub else ''))
        b.ov_index[action['id']] = len(b.ov_nodes)
        b.ov_nodes.append(view)

    def ov_id(nid):
        node = nodes[nid]
        if node['type'] == 'Activity':
            return op_of_event[activity_event[nid]['event_id']]
        if node['type'] == 'Information' and node['attrs'].get('kind') not in ('memory_version', 'resource_version'):
            return op_of_event[by_seq[node['time']['available_seq']]['event_id']]  # folded into its operation
        return nid

    for nid in sorted(nodes, key=lambda i: (nodes[i]['time']['available_seq'], i)):
        target = ov_id(nid)
        if target != nid or nid in b.ov_index:
            continue
        base = {key: value for key, value in b.nodes[b.node_index[nid]].items() if key not in ('x', 'y')}
        base['ref'] = b.node_index[nid]
        b.ov_index[nid] = len(b.ov_nodes)
        b.ov_nodes.append(base)

    aggregated = {}
    for edge in graph['edges']:
        s, t = ov_id(edge['source']), ov_id(edge['target'])
        if s == t:
            continue  # folded inside the operation; kept in the detailed view
        key = f"ov:{edge['relation']}:{s}>{t}"
        agg = aggregated.setdefault(key, dict(id=key, relation=edge['relation'], source=s, target=t, members=[]))
        agg['members'].append(b.edge_index[edge['id']])
    ov_edges = sorted(aggregated.values(), key=lambda e: e['id'])
    for e in ov_edges:
        e['count'] = len(e['members'])
        e['short'] = e['relation'].replace('_', ' ').lower() + (f" ×{e['count']}" if e['count'] > 1 else '')

    ops_state = {}
    for action in actions.values():
        members = [by_id[i] for i in action['event_ids']]
        folded = [n for n in nodes if nodes[n]['type'] == 'Information' and ov_id(n) == action['id']]
        seqs = [e['available_seq'] for e in members]
        steps = f"T{min(seqs)}" + (f"–T{max(seqs)}" if max(seqs) > min(seqs) else '')
        ops_state[action['id']] = dict(status=action['status'], steps=steps, details=_details([
            ('Operation', b.ov_nodes[b.ov_index[action['id']]]['label']),
            ('Agent', f"{agent_name(action['actor_id'])} ({action['actor_id']})"),
            ('Status at this cutoff', action['status']),
            ('Completion index', 'none yet' if action['completion_index'] is None else
             f"{action['completion_index']} (reconstructed order, not authoritative)"),
            ('Events', ', '.join(f"T{e['available_seq']} {humanize(e['event_type'])}" for e in members)),
            ('Grouping basis', ', '.join(sorted(set(action['grouping_basis'])))),
            ('Folded records', f"{len(folded)} event-local inputs/outputs (see detailed view)" if folded else None),
            ('Logical action ID', action['id'])]),
            members=[b.node_index[event_activity[e['event_id']]] for e in members])

    resources = {nid: dict(sub=_resource_sub(n), fallback=n.get('identity_basis') == ['tool_name_fallback'])
                 for nid, n in nodes.items() if n['type'] == 'Resource'}
    ov_nodes = sorted({b.ov_index[ov_id(n)] for n in nodes} | {b.ov_index[a] for a in actions})
    # Layout links: this snapshot's relations, plus producer edges that tie otherwise unlinked
    # nodes (e.g. tool-name targets). ORDERED is observation order, not a relation: excluded.
    links = {(e['source'], e['target']) for e in graph['edges']} | \
            {(e['source'], e['target']) for e in producer_edges if e['type'] != 'ORDERED'}
    _place(b.pos['detailed'], [b.nodes[b.node_index[n]] for n in nodes], links)
    _place(b.pos['overview'], [b.ov_nodes[i] for i in ov_nodes], {(e['source'], e['target']) for e in ov_edges})
    frame = dict(k=k, snapshot_id=snap['snapshot_id'],
                 nodes=sorted(b.node_index[n] for n in nodes), edges=sorted(b.edge_index[e['id']] for e in graph['edges']),
                 resources={str(b.node_index[nid]): v for nid, v in resources.items()},
                 ov=dict(nodes=ov_nodes, edges=ov_edges, ops={a: s for a, s in ops_state.items()}),
                 counts=dict(nodes=len(graph['nodes']), edges=len(graph['edges'])))
    frame['summary'] = _summary(b, k, by_seq, actions, event_action, graph, prev_edges, prev_gaps, snap['gaps'], label_of)
    frame['new'] = dict(nodes=sorted(b.node_index[n] for n in nodes if n not in prev_nodes),
                        edges=sorted(b.edge_index[e['id']] for e in graph['edges'] if e['id'] not in prev_edges),
                        ov_nodes=sorted(b.ov_index[b.ov_nodes[i]['id']] for i in frame['ov']['nodes']
                                        if b.ov_nodes[i]['id'] not in prev_ov[0]),
                        ov_edges=[e['id'] for e in ov_edges if e['id'] not in prev_ov[1]])
    return frame


def _resource_sub(node):
    basis = node.get('identity_basis', [])
    if 'memory' in basis:
        return 'Shared memory'
    if 'resource_effect' in basis:
        return 'Resource with state change'
    if 'recorded_target' in basis:
        return 'Recorded target'
    return 'Tool name only (unconfirmed resource)'


PHRASES = {
    'GENERATED': 'generated {t}', 'USED': 'used {t}', 'READ_FROM': 'read from {t}', 'WROTE_TO': 'wrote to {t}',
    'TARGETED': 'targeted {t}', 'HAS_VERSION': '{s} now has {t}',
    'SENT_TO': 'sent to {t} (executed; delivery unconfirmed)',
}
BASIS = {'unique_content_match': 'matched by identical recorded content, not a backend revision',
         'explicit_revision': 'explicit revision', 'committed_memory_write': 'committed memory write',
         'committed_state_delta': 'committed state change'}


def _summary(b, k, by_seq, actions, event_action, graph, prev_edges, prev_gaps, gaps, label_of):
    event = by_seq.get(k)
    if event is None:
        return dict(title=f'T{k} · no observation at this position', lines=[])
    label, sub = b.activity_text(event)
    lines = [f"{agent_name(event['actor_id'])} · recorded status: {event['status']}."]
    for edge in graph['edges']:
        if edge['id'] in prev_edges or edge['relation'] == 'ACTED_BY':
            continue
        text = PHRASES[edge['relation']].format(s=label_of(edge['source']), t=label_of(edge['target']))
        basis = BASIS.get(edge.get('match_basis') or edge.get('write_basis'))
        lines.append(text[0].upper() + text[1:] + (f' ({basis})' if basis else '') + '.')
    action = actions[event_action[event['event_id']]]
    op = b.ov_nodes[b.ov_index[action['id']]]['label']
    if action['completed_at_seq'] == k:
        lines.append(f"Completes operation “{op}” ({action['status']}).")
    elif action['status'] == 'pending':
        lines.append(f"Part of operation “{op}”, still pending (started at T{action['first_available_seq']}).")
    for gap in gaps:
        if gap not in prev_gaps and event['event_id'] in gap:
            lines.append('Evidence note: ' + gap.split(': ', 1)[-1].replace(f"{event['event_id']}: ", '') + '.')
    return dict(title=f"T{k} · {label}" + (f" — {sub}" if sub else ''), lines=lines)


def render_html(bundle):
    d3 = D3.read_bytes()
    if hashlib.sha256(d3).hexdigest() != D3_SHA256:
        raise ValueError('vendored D3 does not match its recorded SHA-256')
    data = json.dumps(bundle, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    template = (VIEWER / 'explorer.html').read_text(encoding='utf-8')
    if bundle.get('forecast'):
        template = template.replace('/*FORECAST_CSS*/', (VIEWER / 'forecast.css').read_text(encoding='utf-8'))
        template = template.replace('/*FORECAST_JS*/', (VIEWER / 'forecast.js').read_text(encoding='utf-8'))
    head, tail = template.split('/*D3*/')
    return head + d3.decode('utf-8') + tail.replace('__DATA__', data.replace('<', '\\u003c'))


def demo_bundle():
    demo = SHOPPING_DEMO
    return build_bundle(demo['path'], run_context=demo['run_context'], source=demo['source'], start=demo['start'])


def demo_html():
    return render_html(demo_bundle())
