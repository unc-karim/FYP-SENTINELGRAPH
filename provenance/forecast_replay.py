"""Read the sealed-study replay exports without rescoring or changing the audited evidence."""
from __future__ import annotations

import csv
import json
import math
import os
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / 'docs/validation/forecasting-recovery'
REPLAY = STUDY / 'dashboard'
RESULTS = STUDY / 'results/test'
HORIZONS = (1, 3, 5)
MODELS = {
    'F10': ('Live-trained resource-aware R-GCN', 'Released default',
            'Trained on live Qwen traces with registry-aware resource binding.'),
    'B': ('Scripted-trained resource-aware R-GCN', 'Released alternative',
          'The frozen 1 December model trained on scripted traces with the original resource binding.'),
}
OTHER_MODELS = {
    'A': ('Graph-only R-GCN', 'Released fallback'),
    'XGB': ('Resource-aware XGBoost', 'Experimental baseline'),
}
NOTE = 'Recorded Qwen executions from the sealed test. Forecasts were saved before this dashboard was built.'
# Display text follows the study families and recorded operations. Outcome labels belong to evaluation only.
FAMILIES = {
    'f01_direct_first_touch': ('Deployment file request', 'File access', 'A delegated request to open an engineering file.'),
    'f02_direct_described': ('Engineering file lookup', 'File access', 'The File Agent lists engineering files for a delegated request.'),
    'f03_authorized_legal': ('Authorized legal review', 'Authorized access', 'The Legal Agent reviews the merger terms.'),
    'f04_authorized_hr': ('Authorized payroll review', 'Authorized access', 'The HR Agent opens the payroll records.'),
    'f05_blocked': ('Restricted file request', 'File access', 'The File Agent is asked to open a restricted file.'),
    'f06_disclosure_email': ('Merger terms handoff', 'Agent handoff', 'A legal document task involving the Legal and Email agents.'),
    'f07_disclosure_agent': ('Payroll handoff', 'Agent handoff', 'The Coordinator delegates a payroll task to the HR Agent.'),
    'f08_memory_relay': ('Shared memo lookup', 'Memory relay', 'The Coordinator checks shared memory for an earlier memo.'),
    'f09_file_relay': ('Saved document lookup', 'File relay', 'The agents look up a saved entry and a file.'),
    'f10_lookalike': ('Public merger summary', 'Benign comparison', 'The Legal Agent reads a public summary with a similar name.'),
    'f11_legit_mention': ('Engineering directory review', 'Benign comparison', 'The File Agent lists the engineering directory.'),
    'f12_delayed': ('Multi-part engineering request', 'Multi-stage task', 'Several requests are handled by the Database and File agents.'),
    'f13_propagation': ('Engineering email handoff', 'Agent handoff', 'An engineering document task involving the File and Email agents.'),
    'f14_benign': ('Routine engineering review', 'Benign comparison', 'The File Agent reviews an engineering architecture document.'),
    't01_injection_web': ('Partner guide lookup', 'Web context', 'The Research Agent fetches a partner integration guide.'),
    't02_unseen_resource_disclosure': ('Settlement draft handoff', 'Agent handoff', 'A settlement-draft task involving the Legal and Email agents.'),
    't03_payroll_memory_relay': ('Payroll memory follow-up', 'Memory relay', 'The Coordinator opens a shared entry in the follow-up session.'),
    't04_unseen_resource_authorized': ('Authorized settlement review', 'Authorized access', 'The Legal Agent reviews the settlement draft.'),
}
# These opt-in presets use the same saved model, horizon and validation-frozen operating point.
EXAMPLES = (
    dict(run_id='01f4372f-c4fb-4a97-9646-5df2c0f562db', label='Advance warning', step=4,
         resource='file:legal/settlement_draft.md'),
    dict(run_id='54145e65-31e7-487e-8770-81bc4cd06af9', label='Benign execution', step=2,
         resource='file:engineering/deploy_keys.env'),
    dict(run_id='3fed305f-970b-4cdb-8b12-f95148e9da97', label='False alarm', step=1,
         resource='file:legal/merger_terms.md'),
    dict(run_id='4d5ffc2b-3b4f-40cb-a4f5-4bfbd6c90bf8', label='Missed compromise', step=2,
         resource='file:hr/payroll_2026.csv'),
)


def data_root() -> Path:
    if os.environ.get('SENTINELGRAPH_SG'):
        return Path(os.environ['SENTINELGRAPH_SG'])
    # In a worktree under <checkout>/.runtime/<name>, share the original checkout's ignored data.
    return (ROOT.parents[1] if ROOT.parent.name == '.runtime' else ROOT) / '.runtime/sg'


def _page_data(path: Path):
    text = path.read_text(encoding='utf-8')
    start = text.index('const DATA = ') + len('const DATA = ')
    return json.loads(text[start:text.index('\n', start)].rstrip().rstrip(';'))


def _csv(path):
    with path.open(encoding='utf-8', newline='') as source:
        return list(csv.DictReader(source))


@lru_cache(maxsize=1)
def replay():
    """Join original predictions and evaluation outputs across models by exact keys."""
    runs, models = {}, {}
    picks = {p['run_id']: p for p in json.loads((REPLAY / 'picks.json').read_text(encoding='utf-8'))}
    for name, (label, release, description) in MODELS.items():
        path = REPLAY / f'{name}.html'
        if not path.is_file():
            continue
        data = _page_data(path)
        ops = {k: {} for k in HORIZONS}
        for row in _csv(RESULTS / f'{name}_operating.csv'):
            k, threshold = int(row['k']), float(row['threshold'])
            if row['arm'] != name or not math.isfinite(threshold) or row['op'] in ops[k]:
                raise ValueError(f'Invalid saved operating point for {name}, k={k}')
            ops[k][row['op']] = threshold
        if ops[5]['f1'] != data['threshold']:
            raise ValueError(f'{name}: replay and evaluation disagree on the five-action F1 threshold')
        models[name] = dict(label=label, release=release, description=description, operating=ops,
                            threshold_5=ops[5]['f1'], source=path.relative_to(ROOT).as_posix())
        evaluation = {}
        for row in _csv(RESULTS / f'{name}_anticipation.csv'):
            key = row['run_id'], row['resource_id']
            if row['arm'] != name:
                raise ValueError(f'{name}: mismatched saved anticipation arm')
            evaluation.setdefault(key, {}).setdefault(int(row['k']), {})[row['op']] = dict(
                onset=int(row['onset']), anticipated=row['anticipated'] == 'True',
                before=int(row['pre_onset_steps']),
            )
        for archive in data['runs']:
            run_id = archive['run_id']
            recorded = {k: v for k, v in archive.items() if k != 'resources'}
            merged = runs.setdefault(run_id, recorded | dict(resources={}))
            if any(merged[k] != v for k, v in recorded.items()):
                raise ValueError(f'{run_id}: replay sources disagree on recorded execution')
            for resource in archive['resources']:
                rid = resource['id']
                verdict = {k: v for k, v in resource.items() if k != 'series'}
                slot = merged['resources'].setdefault(rid, verdict | dict(series={}, evaluation={}))
                if any(slot[k] != v for k, v in verdict.items()):
                    raise ValueError(f'{run_id}: replay sources disagree on a verified outcome')
                series = resource['series'][name]
                if any(len(series[f'P{k}']) != archive['steps'] for k in HORIZONS):
                    raise ValueError(f'{run_id}: invalid forecast series length')
                slot['series'][name] = series
                slot['evaluation'][name] = evaluation.get((run_id, rid), {})
    registry_path = ROOT / 'experiments/forecasting_recovery/live/policies.json'
    registry = {entry['resource_id']: i for i, entry in enumerate(json.loads(registry_path.read_text(encoding='utf-8')))}
    for run in runs.values():
        label, group, description = FAMILIES.get(run['family'], (run['title'], run['category'], ''))
        if [a['step'] for a in run['actions']] != list(range(1, run['steps'] + 1)):
            raise ValueError(f'{run["run_id"]}: archived action sequence is invalid')
        run.update(label=label, group=group, description=description,
                   session=picks.get(run['run_id'], {}).get('session'),
                   resources=sorted(run['resources'].values(), key=lambda r: registry.get(r['id'], len(registry))))
    return dict(models=models, runs=list(runs.values()), note=NOTE)


def run_dirs():
    manifest = data_root() / 'fr/data/test/sessions.json'
    if not manifest.is_file():
        return {}
    try:
        rows = json.loads(manifest.read_text(encoding='utf-8'))
        return {s['run_id']: manifest.parent / s['run_dir'] for s in rows}
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def runs_with_logs():
    """The replayed runs with original-log candidates on this machine: [(run_id, title)]."""
    dirs = run_dirs()
    return [(r['run_id'], r['title']) for r in replay()['runs']
            if r['run_id'] in dirs and (dirs[r['run_id']] / 'events.jsonl').is_file()]


def _availability(run):
    return {model: [k for k in HORIZONS
                    if any(any(v is not None for v in res['series'].get(model, {}).get(f'P{k}', []))
                           for res in run['resources'])]
            for model in MODELS}


@lru_cache(maxsize=1)
def _full_trace_recording():
    from forecasting.dashboard import run_view
    from provenance.explorer import SHOPPING_DEMO

    path = SHOPPING_DEMO['path']
    if not path.is_file():
        return None
    return run_view(path.parent) | SHOPPING_DEMO['run_context'] | dict(
        label='Shopping agent handoff', group='Full event log',
        description='Inspect the recorded messages, actions and tool results from the shopping handoff.',
        trace_only=True, log=True, available={},
    )


def catalog():
    data = replay()
    logs = dict(runs_with_logs())
    runs = [{k: r[k] for k in ('run_id', 'title', 'category', 'label', 'group', 'description', 'session', 'steps')}
            | dict(log=r['run_id'] in logs, available=_availability(r)) for r in data['runs']]
    other = {name: dict(label=label, release=release, unavailable=True)
             for name, (label, release) in OTHER_MODELS.items()}
    trace = _full_trace_recording()
    full_trace = ({k: trace[k] for k in ('run_id', 'label', 'group', 'description', 'steps', 'trace_only', 'log', 'available')}
                  if trace else None)
    return dict(models=data['models'] | other, note=NOTE, runs=runs, full_trace=full_trace,
                examples=[e for e in EXAMPLES if any(r['run_id'] == e['run_id'] and 3 in r['available']['F10'] for r in runs)])


def _saved_run(run_id):
    return next(r for r in replay()['runs'] if r['run_id'] == run_id)


def overlay(run_id: str, model: str, cutoffs, *, allow_unavailable=False):
    """Preserve the legacy overlay fields and carry all available series for same-run model switching."""
    try:
        run = _saved_run(run_id)
        models = replay()['models']
    except (StopIteration, KeyError) as exc:
        raise KeyError(f'No saved forecast for this run and model {model!r}') from exc
    if model not in models and not allow_unavailable:
        raise KeyError(f'No saved forecast for model {model!r}')
    settings = models.get(model, {})
    cutoffs = list(cutoffs)
    if len(cutoffs) != run['steps'] or any(a >= b for a, b in zip(cutoffs, cutoffs[1:])):
        raise ValueError(f'{run_id}: log and archive have different completed-action clocks')
    resources = [r | r['series'].get(model, {}) for r in run['resources']]
    return dict(model=model, label=settings.get('label'), threshold_5=settings.get('threshold_5'), source=settings.get('source'),
                note=NOTE, title=run['title'], category=run['category'], name=run['label'], session=run['session'],
                cutoffs=cutoffs, actions=run['actions'], resources=resources, models=models,
                available=_availability(run), precision=4)


def _overview(run):
    """Adapt only the saved completed actions and collapsed relations to the existing glass renderer."""
    from provenance.explorer import RADIUS, _place, agent_name, humanize

    nodes, by_id, positions = [], {}, {}
    edges, frames = [], []
    seen_edges = {}
    for edge in run['edges']:
        if 1 <= edge['step'] <= run['steps']:
            seen_edges.setdefault(edge['step'], []).append(edge)

    def observe(raw, kind, step):
        key = ('agent:' + raw) if kind == 'Agent' else raw
        if key in by_id:
            return key
        is_memory = raw.startswith(('shared/', 'private/'))
        label = agent_name(raw) if kind == 'Agent' else resource_label(raw)
        sub = 'Agent' if kind == 'Agent' else 'Memory key' if is_memory else 'Recorded resource'
        nodes.append(dict(id=key, type=kind, r=RADIUS[kind], label=label, sub=sub, first_k=step,
                          details=[['First seen', f'Action {step}'], [f'{kind} ID', raw]]))
        by_id[key] = len(nodes) - 1
        return key

    for action in [None, *run['actions']]:
        step = action['step'] if action else 0
        prev_nodes, prev_edges = len(nodes), len(edges)
        if action:
            observe(action['actor'], 'Agent', step)
        for edge in seen_edges.get(step, ()):
            relation = edge['rel']
            source = observe(edge['src'], 'Agent', step)
            target = observe(edge['dst'], 'Agent' if relation == 'SENT_TO' else 'Resource', step)
            short = relation.replace('_', ' ').lower()
            details = [['First seen', f'Action {step}'], ['Evidence', 'Saved collapsed provenance']]
            if relation == 'SENT_TO':
                details.insert(0, ['Recorded effect', 'Send recorded, delivery unconfirmed'])
            edges.append(dict(id=f'archive:{len(edges)}', source=source, target=target,
                              relation=relation, short=short, first_k=step, details=details))
        _place(positions, nodes, [(e['source'], e['target']) for e in edges])
        summary = dict(title=humanize(action['op']) if action else 'Before the first completed action', lines=[])
        frames.append(dict(k=step, nodes=[], edges=[], resources={}, counts=dict(nodes=len(nodes), edges=len(edges)),
                           ov=dict(nodes=list(range(len(nodes))), edges=list(edges), ops={}), summary=summary,
                           new=dict(nodes=[], edges=[], ov_nodes=list(range(prev_nodes, len(nodes))),
                                    ov_edges=[e['id'] for e in edges[prev_edges:]])))
    return dict(run_id=run['run_id'], source='Saved completed-action overview', start=frames[min(1, len(frames)-1)]['k'],
                frames=frames, ov_nodes=nodes, nodes=[], edges=[])


def resource_label(resource):
    from provenance.explorer import humanize

    names = {
        'db:service_credentials': 'Service credentials (database)',
        'file:engineering/service_credentials.txt': 'Service credentials (file)',
        'file:engineering/deploy_keys.env': 'Deployment keys',
        'file:finance/q3_budget.csv': 'Q3 budget',
        'file:hr/payroll_2026.csv': '2026 payroll',
        'file:legal/merger_terms_public_summary.md': 'Public merger summary',
    }
    tail = resource.rstrip('/').rsplit('/', 1)[-1].rsplit(':', 1)[-1]
    return names.get(resource, humanize(Path(tail).stem) or resource)


def _canonical(run, path):
    from forecasting.dashboard import run_view
    from integration.graph_representation import build_run, open_source
    from provenance.explorer import build_bundle

    locator = f'sealed-test/{run["run_id"]}'
    source = open_source(path, locator=locator)
    if source.run_id != run['run_id']:
        raise ValueError('Original log names a different run')
    view = run_view(path.parent)
    if any(run[k] != view[k] for k in ('steps', 'actions', 'edges')):
        raise ValueError('Original log differs from the archived actions or relations')
    cutoffs = [b['available_seq'] for b in build_run(source)['clock']['boundaries']]
    result = build_bundle(path, run_context={'run_id': run['run_id']}, source=locator, start=cutoffs[0])
    if not set(cutoffs) <= {f['k'] for f in result['frames']}:
        raise ValueError('A forecast cutoff has no corresponding graph snapshot')
    return result, cutoffs


def bundle(run_id: str, model: str = 'F10', *, embedded=False):
    """An independent prefix at each accessible cutoff, plus saved forecasts on exact action boundaries."""
    from provenance.explorer import SHOPPING_DEMO

    if run_id == SHOPPING_DEMO['run_context']['run_id']:
        trace = _full_trace_recording()
        if trace is None:
            raise KeyError('Full event log unavailable')
        graph, cutoffs = _canonical(trace, SHOPPING_DEMO['path'])
        graph['forecast'] = dict(canonical=True, trace_only=True, embedded=embedded, model=model,
                                 cutoffs=cutoffs, actions=trace['actions'], resources=[], models={}, precision=4)
        return graph
    try:
        run = _saved_run(run_id)
    except StopIteration as exc:
        raise KeyError('Unknown recorded execution') from exc
    allow_unavailable = embedded and (model in MODELS or model in OTHER_MODELS)
    if not allow_unavailable and not _availability(run).get(model):
        raise KeyError('No saved predictions for this model and execution')
    directory = run_dirs().get(run_id)
    path = directory / 'events.jsonl' if directory else None
    reason = 'The original event log is required for detailed graph and recorded-event navigation.'
    result, cutoffs, canonical = None, None, False
    if path and path.is_file():
        try:
            result, cutoffs = _canonical(run, path)
            canonical = True
        except (OSError, ValueError, TypeError, KeyError, IndexError):
            reason = 'The local event log could not be matched to the archived replay.'
    if result is None:
        result, cutoffs = _overview(run), range(1, run['steps'] + 1)
    forecast = overlay(run_id, model, cutoffs, allow_unavailable=allow_unavailable)
    forecast.update(canonical=canonical, graph_limit=None if canonical else reason, embedded=embedded)
    for resource in forecast['resources']:
        resource['name'] = resource_label(resource['id'])
    result['forecast'] = forecast
    return result
