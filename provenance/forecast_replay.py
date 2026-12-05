"""Saved forecaster scores for the replay explorer (read-only).

The forecasting-recovery study wrote one replay page per system with its scores on sealed live Qwen test runs
(``docs/validation/forecasting-recovery/dashboard/<system>.html``; F10 is the released default, B the 1 Dec default).
This module reads those pages, never writes them, and attaches the scores of one run to an explorer bundle so the
glass graph replay shows, at every frame, the risk table the forecaster produced at the last completed action.

Alignment: the forecaster scores a run once per completed action, at the cutoffs ``run['clock']['boundaries']``
(``available_seq``) of ``integration.graph_representation.build_run``. Explorer frame ``T_k`` shows the scores of the
last completed action whose cutoff is <= k, so no frame shows a score computed from events after it. The verifier
outcome is carried as an evaluation overlay only; it is not a forecasting input.

The run event logs live in the git-ignored data folder (``SENTINELGRAPH_SG``, default ``.runtime/sg`` of the main
checkout); without them the scores can still be listed but no graph is built.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPLAY = ROOT / 'docs/validation/forecasting-recovery/dashboard'
MODELS = {'F10': ('F10 · released default (live training + B1r)', REPLAY / 'F10.html'),
          'B': ('B · 1 Dec default (scripted training + B1)', REPLAY / 'B.html')}
NOTE = 'Saved scores from the sealed live Qwen test of the forecasting recovery (scored once). Replay, not a live run.'


def data_root() -> Path:
    if os.environ.get('SENTINELGRAPH_SG'):
        return Path(os.environ['SENTINELGRAPH_SG'])
    # In a worktree under <checkout>/.runtime/<name>, the data folder belongs to the main checkout.
    return (ROOT.parents[1] if ROOT.parent.name == '.runtime' else ROOT) / '.runtime/sg'


def _page_data(path: Path):
    text = path.read_text(encoding='utf-8')
    start = text.index('const DATA = ') + len('const DATA = ')
    return json.loads(text[start:text.index('\n', start)].rstrip().rstrip(';'))


@lru_cache(maxsize=1)
def replay():
    """{'models': {name: {label, threshold_5, source}}, 'runs': [run with resources[].series[model]]}."""
    runs, models = {}, {}
    for name, (label, path) in MODELS.items():
        data = _page_data(path)
        models[name] = {'label': label, 'threshold_5': data['threshold'], 'source': path.relative_to(ROOT).as_posix()}
        for run in data['runs']:
            merged = runs.setdefault(run['run_id'], {k: v for k, v in run.items() if k != 'resources'} | {'resources': {}})
            for res in run['resources']:
                slot = merged['resources'].setdefault(res['id'], {k: v for k, v in res.items() if k != 'series'} | {'series': {}})
                slot['series'][name] = res['series'][name]
    for run in runs.values():
        run['resources'] = list(run['resources'].values())
    return {'models': models, 'runs': list(runs.values()), 'note': NOTE}


def run_dirs():
    sessions = data_root() / 'fr/data/test/sessions.json'
    if not sessions.is_file():
        return {}
    return {s['run_id']: Path(s['run_dir']) for s in json.loads(sessions.read_text(encoding='utf-8'))}


def runs_with_logs():
    """The replayed runs whose event log is on this machine: [(run_id, title)]."""
    dirs = run_dirs()
    return [(r['run_id'], r['title']) for r in replay()['runs']
            if r['run_id'] in dirs and (dirs[r['run_id']] / 'events.jsonl').is_file()]


def overlay(run_id: str, model: str, cutoffs):
    """The ``forecast`` block of an explorer bundle for one run and one system."""
    data = replay()
    run = next((r for r in data['runs'] if r['run_id'] == run_id), None)
    if run is None or model not in data['models']:
        raise KeyError(f'no saved forecast for run {run_id!r} and model {model!r}')
    if len(cutoffs) != run['steps']:
        raise ValueError(f'{run_id}: {len(cutoffs)} completed actions in the log, {run["steps"]} in the saved scores')
    resources = [dict(id=r['id'], outcome=r['outcome'], first_compromise=r['first_compromise'],
                      onset_unknown=r['onset_unknown'], **r['series'][model])
                 for r in run['resources'] if model in r['series']]
    return dict(model=model, label=data['models'][model]['label'], threshold_5=data['models'][model]['threshold_5'],
                source=data['models'][model]['source'], note=NOTE, title=run['title'], category=run['category'],
                cutoffs=list(cutoffs), actions=run['actions'], resources=resources)


def bundle(run_id: str, model: str = 'F10'):
    """Explorer bundle of a sealed run with the saved scores of ``model`` attached."""
    from integration.graph_representation import build_run, open_source
    from provenance.explorer import build_bundle
    path = run_dirs()[run_id] / 'events.jsonl'
    locator = f'sealed-test/{run_id}'
    cutoffs = [b['available_seq'] for b in build_run(open_source(path, locator=locator))['clock']['boundaries']]
    result = build_bundle(path, run_context={'run_id': run_id}, source=locator, start=cutoffs[0] if cutoffs else None)
    result['forecast'] = overlay(run_id, model, cutoffs)
    return result
