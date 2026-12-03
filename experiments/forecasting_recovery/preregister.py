"""Freeze the final experiment before the sealed test is captured (PROTOCOL.md; no change after the test is opened).

    python experiments/forecasting_recovery/preregister.py --sg <sg>

Writes ``docs/validation/forecasting-recovery/PREREGISTRATION.json``: the selected candidate and the selection evidence
(``results/dev_final/summary.json``), every system scored on the test with the SHA-256 of its bundle / model files and
operating points, the feature, registry, normalisation (inside the bundles), calibration (inside the bundles; XGBoost
Platt file) and threshold files, the evaluation and labelling code, the development dataset manifests, the Git commit
and both environments, and the sealed-test composition (configs, sample counts, acceptance rule, protocol). Refuses
to run if the working tree has uncommitted changes in the code it hashes, or if any sealed-test artefact exists.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DOC = ROOT / 'docs/validation/forecasting-recovery'
CODE = ['experiments/forecasting_recovery/featurize.py', 'experiments/forecasting_recovery/train.py',
        'experiments/forecasting_recovery/evaluate.py', 'experiments/forecasting_recovery/run_eval.py',
        'experiments/forecasting_recovery/analysis.py', 'experiments/forecasting_recovery/baselines.py',
        'experiments/forecasting_recovery/xgb_isolated.py', 'experiments/forecasting_recovery/live/label.py',
        'experiments/forecasting_recovery/live/run_cohort.sh', 'experiments/forecasting_recovery/live/scenarios.py',
        'experiments/forecasting_recovery/live/policies.json', 'experiments/forecasting_recovery/live/agents.yaml',
        'context_features/binding_registry.py', 'context_features/binding.py', 'context_features/pipeline.py',
        'context_features/fasttrain.py', 'forecasting/exporter.py', 'forecasting/rgcn.py', 'forecasting/projection.py',
        'integration/graph_representation.py', 'docs/validation/forecasting-recovery/PROTOCOL.md']


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def tree_sha(d: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(x for x in Path(d).rglob('*') if x.is_file()):
        h.update(p.relative_to(d).as_posix().encode() + b'\0' + sha(p).encode())
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--sg', type=Path, required=True)
    args = ap.parse_args()
    sg = args.sg.resolve()
    rel = lambda p: Path(p).resolve().relative_to(sg).as_posix()
    for c in ('test', 'testx'):
        for sub in ('L', 'data', 'scores'):
            p = sg / 'fr' / sub / c
            if p.exists() and any(p.iterdir()):
                raise SystemExit(f'{p} exists: the sealed test has been touched')
    dirty = subprocess.run(['git', 'status', '--porcelain', '--', *CODE], cwd=ROOT, capture_output=True, text=True).stdout
    if dirty.strip():
        raise SystemExit(f'uncommitted changes in frozen code:\n{dirty}')
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dev = json.loads((DOC / 'results/dev_final/summary.json').read_text())
    selected = dev['selection']['selected']
    b = sg / 'fr/bundles'
    systems = {}
    for name, bundle in (('A', ROOT / '.runtime/forecasting/models/sg-fallback-graph-only.pt'),
                         ('B', ROOT / '.runtime/forecasting/models/sg-default-b1.pt'),
                         ('E', b / 'recovery-E-3s.pt'), ('F0', b / 'recovery-F0-3s.pt'),
                         ('F10', b / 'recovery-F-10s.pt'), ('H10', b / 'recovery-H-10s.pt'), ('Hm10', b / 'recovery-Hm-10s.pt')):
        side = b / f'frozen-{name}.operating_points.json' if name in ('A', 'B') else bundle.with_name(bundle.stem + '.operating_points.json')
        systems[name] = dict(bundle=str(bundle), bundle_sha256=sha(bundle), operating_points=rel(side),
                             operating_points_sha256=sha(side))
    systems['rule'] = dict(bundle='rule (no fitted parameters)', operating_points=rel(b / 'rule.operating_points.json'),
                           operating_points_sha256=sha(b / 'rule.operating_points.json'))
    x = sg / 'fr/models/XGB'
    systems['XGB'] = dict(bundle={p.name: sha(p) for p in sorted(x.glob('xgb_k*.json'))} | {'platt.json': sha(x / 'platt.json')},
                          operating_points=rel(x / 'operating_points.json'),
                          operating_points_sha256=sha(x / 'operating_points.json'),
                          environment=dict(python=str(sg / 'envs/xgb/Scripts/python.exe'),
                                           freeze=(sg / 'envs/xgb-freeze.txt').read_text().split()))
    roles = {'F10': 'candidate (live + B1r)', 'H10': 'candidate (scripted + live + B1r)',
             'Hm10': 'candidate (scripted + live + B1r, matched size)', 'A': 'baseline: frozen 1 Dec graph-only',
             'B': 'baseline: frozen 1 Dec default (B1)', 'E': 'control: live graph-only (3 seeds)',
             'F0': 'control: live + original B1 (3 seeds)', 'rule': 'baseline: registry rule', 'XGB': 'baseline: XGBoost'}
    for n in systems:
        systems[n]['role'] = roles[n] + (' — SELECTED' if n == selected else '')
    env = subprocess.run([sys.executable, '-c', 'import sys,torch,numpy,pandas,sklearn;print(sys.version.split()[0],'
                          'torch.__version__,numpy.__version__,pandas.__version__,sklearn.__version__)'],
                         capture_output=True, text=True).stdout.split()
    configs = ROOT / 'experiments/forecasting_recovery/live/configs'
    comp = {}
    for c in ('test', 'testx'):
        plan = json.loads((configs / c / 'plan.json').read_text())
        exps = plan['experiments'] if isinstance(plan, dict) else plan
        comp[c] = dict(configs=len(list((configs / c).glob('*.yaml'))), configs_sha256=tree_sha(configs / c),
                       sessions=sum(e.get('replicates', 1) * e.get('sessions', 1) for e in exps),
                       replicates=sum(e.get('replicates', 1) for e in exps),
                       families=sorted({e['family'] for e in exps}),
                       held_out_families=sorted({e['family'] for e in exps if e.get('held_out')}))
    manifests = {c: {f: sha(sg / 'fr/data' / c / f) for f in ('rows.parquet', 'resources.parquet', 'summary.json')}
                 for c in ('pilot', 'dev', 'dev2', 'scripted')}
    pre = dict(schema='sg-recovery-preregistration/1', git_commit=head, selected=selected,
               selection=dev['selection'], selection_source='results/dev_final (live validation, development only)',
               systems=systems, code={c: sha(ROOT / c) for c in CODE},
               registry=dict(policies=sha(ROOT / 'experiments/forecasting_recovery/live/policies.json'),
                             note='run_cohort.sh copies it to trusted/approved-<cohort>.json and refuses a different one'),
               environments=dict(fyp_ai=dict(python=env[0], torch=env[1], numpy=env[2], pandas=env[3], sklearn=env[4]),
                                 xgb=systems['XGB']['environment']['freeze']),
               development_manifests=manifests, sealed_test=dict(
                   composition=comp, sampling='test: per config temperature 0 (1 replicate) + 0.7 seeds 2401-2404; '
                                              'testx: 0.7 seeds 2405-2412 (scenarios.py COHORTS)',
                   acceptance='every planned replicate is run once; a replicate enters the evaluation iff the runtime '
                              'completes it and the verifier accepts it; runtime errors and verifier rejections are '
                              'recorded and reported, never re-run or replaced; no execution is removed for its outcome',
                   labels='verifier only (label.py, k = 1 / 3 / 5); interval and unknown onsets censored',
                   evaluation='run_eval.py test once into results/test (refuses a second run), then analysis.py test; '
                              'thresholds = the operating-point files above (live validation); no tuning'),
               unsupported_coverage=['coordinator-targeted attacks (the runtime has no coordinator-compromise scenario)',
                                     'resources outside the approved registry (every test resource is registered; '
                                     'settlement_draft is registered but never targeted in development)'],
               concern_e=('epoch selection by unweighted row AP (trainer default) kept; run-weighted selection is a '
                          'sensitivity analysis that leads to the same arm (JOURNAL, results/dev_final/metric_selection.csv)'),
               primary_metric='run-weighted AP at k = 3 of the selected system on the sealed test; k = 1 / 5, AUROC, '
                              'precision / recall / FPR at the recorded operating points and anticipation are secondary',
               protocol_sha256=sha(DOC / 'PROTOCOL.md'))
    (DOC / 'PREREGISTRATION.json').write_text(json.dumps(pre, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(dict(commit=head, selected=selected, systems=list(systems), composition=comp), indent=1))


if __name__ == '__main__':
    main()
