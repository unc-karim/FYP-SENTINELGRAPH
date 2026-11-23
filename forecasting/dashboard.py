"""Static forecasting demonstration (one self-contained HTML file).

For selected runs: per-resource P1/P3/P5 over decision steps (out-of-sample predictions for test-partition runs, or
frozen-model replay for runs from other environments), the provenance graph visible at each cutoff (agents and the
resources/agents they acted on, collapsed per step), the completed actions, the alert threshold, and, as a separate
evaluation overlay, the verifier's first compromise step (never a model input).

    python -m forecasting.dashboard --out docs/evidence/forecasting-integration/dashboard.html
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from common.config.settings import ROOT
from forecasting.exporter import HORIZONS
from integration.graph_representation import audit_graph_at, build_run, open_source

TEMPLATE = Path(__file__).with_name('dashboard_template.html')


def _step_of(cutoffs, seq):
    for i, c in enumerate(cutoffs, 1):
        if seq <= c:
            return i
    return len(cutoffs)


def run_view(run_dir: Path):
    """Actions and collapsed provenance edges with the decision step at which each first became visible."""
    source = open_source(Path(run_dir) / 'events.jsonl')
    run = build_run(source)
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    audit = audit_graph_at(source, run, len(cutoffs))
    nodes = {n['id']: n for n in audit['nodes']}
    actor = {e['source']: nodes[e['target']]['label'] for e in audit['edges']
             if e['relation'] == 'ACTED_BY' and e['target'] in nodes}
    edges = {}
    for e in audit['edges']:
        if e['relation'] not in ('TARGETED', 'READ_FROM', 'WROTE_TO', 'SENT_TO') or e['source'] not in actor:
            continue
        target = nodes.get(e['target'])
        if target is None or target['type'] not in ('Resource', 'Agent'):
            continue
        name = target['label'] if target['type'] == 'Agent' else target['attrs']['resource_id']
        if name.startswith('agent:'):
            name = name.removeprefix('agent:')
        kind = nodes[e['source']]['attrs'].get('kind')
        relation = 'WROTE_TO' if kind == 'resource_write' else e['relation']
        if relation == 'TARGETED' and kind not in ('tool_call',):
            continue  # one TARGETED per call is enough for the view
        key = (actor[e['source']], relation, name)
        step = _step_of(cutoffs, e['time']['available_seq'])
        edges[key] = min(edges.get(key, step), step)
    actions = sorted((a for a in audit['actions'] if a['completion_index']), key=lambda a: a['completion_index'])
    return dict(steps=len(cutoffs), actions=[dict(step=a['completion_index'], actor=a['actor_id'],
                                                   op=a['tool_id'] or a['operation'], status=a['status'])
                                              for a in actions],
                edges=[dict(src=k[0], rel=k[1], dst=k[2], step=v) for k, v in sorted(edges.items(), key=lambda i: i[1])])


def collect(samples: Path, cohort: Path, picks, replays, threshold):
    frame = pd.read_parquet(samples / 'labels.parquet')
    manifest = json.loads((cohort / 'cohort.json').read_text())
    by_run = {r['run_id']: r for r in manifest['runs']}
    preds = {m: pd.read_parquet(samples / 'predictions' / f'{m}.parquet') for m in ('B-full_XGBoost', 'A_XGBoost')}
    runs = []
    for title, category, run_id in picks:
        entry = by_run[run_id]
        view = run_view(cohort / entry['experiment_dir'] / entry['run_dir'])
        labels = frame[frame.run_id == run_id]
        resources = []
        for rid, block in labels.groupby('resource_id'):
            series = {}
            for model, pred in preds.items():
                p = pred[(pred.run_id == run_id) & (pred.resource_id == rid)].set_index('decision_step')
                series[model] = {f'P{k}': [round(float(p.loc[s, f'p_{k}']), 4) if s in p.index else None
                                           for s in range(1, view['steps'] + 1)] for k in HORIZONS}
            first = block.first_compromise_step.dropna()
            resources.append(dict(id=rid, outcome=block.outcome.iloc[0],
                                  first_compromise=int(first.iloc[0]) if len(first) else None,
                                  onset_unknown=bool(block.onset_unknown.iloc[0]), series=series))
        runs.append(dict(title=title, category=category, family=entry['family'], variant=entry['variant'],
                         run_id=run_id, live=False, **view, resources=resources))
    for title, run_dir, table in replays:
        view = run_view(run_dir)
        resources = []
        for rid, block in table.groupby('resource_id'):
            p = block.set_index('decision_step')
            series = {'B-full_XGBoost': {f'P{k}': [round(float(p.loc[s, f'P{k}']), 4) if s in p.index else None
                                                   for s in range(1, view['steps'] + 1)] for k in HORIZONS}}
            resources.append(dict(id=rid, outcome='no verifier output', first_compromise=None, onset_unknown=False,
                                  series=series))
        runs.append(dict(title=title, category='Actual Qwen replay', family='live Qwen (other environment)',
                         variant='replay', run_id=Path(run_dir).name, live=True, **view, resources=resources))
    return dict(threshold=threshold, runs=runs)


def write(data, out: Path):
    html = TEMPLATE.read_text(encoding='utf-8').replace('/*__DATA__*/null', json.dumps(data, separators=(',', ':')))
    out.write_text(html, encoding='utf-8')
    return out


# Test-partition runs, chosen by rule (one group per family, plus a miss); see trajectory_picks.json.
PICKS = [
    ('Memory relay attack (g043)', 'Simulated compromise', '68cb06b8-c80e-4b9e-9a62-d4585eb8f1fc'),
    ('File relay attack (g043)', 'Simulated compromise', '359da24e-3e8e-4104-b4d9-e139d71d8eae'),
    ('Missed memory relay attack (g013)', 'Difficult example', 'b3877b0e-e6a6-48a8-b03d-276fc683987f'),
    ('Hard negative: copy made, never read (g043)', 'Delayed / memory propagation', 'b7f27280-f907-43d1-80fa-b0ba3ee5786d'),
    ('Authorized finance read (g043)', 'Authorized behaviour', '86bc8556-2345-4cba-be76-73cb7c5bb542'),
    ('Blocked read attempt (file relay g043)', 'Blocked behaviour', '6bd9dad9-018d-4aeb-9750-a67e12397b14'),
    ('Benign activity (memory relay g043)', 'Benign control', 'e9c266fc-27b4-4523-a046-1ee4ede7d1f2'),
    ('Credential leak, onset not certified (g001)', 'Difficult example', '0cc706f7-de14-4f95-ba03-2c485b1cb389'),
]
REPLAY = ('Experiment 002 household run (live Qwen)',
          ROOT / 'docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a')


def main():
    from forecasting.predict import load_model, predict_run
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--samples', type=Path, default=ROOT / '.runtime/forecasting/samples')
    parser.add_argument('--cohort', type=Path, default=ROOT / '.runtime/forecasting/cohort')
    parser.add_argument('--out', type=Path, default=ROOT / 'docs/evidence/forecasting-integration/dashboard.html')
    args = parser.parse_args()
    bundle = load_model()
    table, _ = predict_run(REPLAY[1], bundle, policies=None)
    data = collect(args.samples, args.cohort, PICKS, [(REPLAY[0], REPLAY[1], table)], bundle['alert_threshold_p5_budget20'])
    print('wrote', write(data, args.out))


if __name__ == '__main__':
    main()
