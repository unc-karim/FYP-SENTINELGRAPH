"""Look-alike robustness of the structured representations on Youssef's counterbalanced hard-negative cohorts.

Why: on the native and scripted cohorts a text representation can win by recognising templates that occur only in
attack runs. Youssef's counterbalanced cohorts remove that shortcut: attack, look-alike and hard-negative runs of a
group execute the same episodes and differ only in the final target (``context_features.hardneg.cohort``). The sealed
``hn-final`` set adds sealed wording, disjoint names and two attack families never seen in training.

Everything is Youssef's harness (``context_features.hardneg.experiment``): his trainer (``fast-train/1``, Karim's
protocol, 25 epochs, best epoch on validation AP at k = 3, Platt on the calibration partition, validation-F1
thresholds), his views (all runs, core, attack versus look-alike, unseen families) and his group bootstrap. Only the
arm list is extended:

| arm        | training cohort | context                          | static block        |
|------------|-----------------|----------------------------------|---------------------|
| G-HN       | hn-train        | none                             | 117                 |
| E-HN       | hn-train        | Youssef's frozen embeddings      | 117                 |
| SH-HN      | hn-train        | sc_hash (structured, hashed)     | 117                 |
| SK-HN      | hn-train        | sc_kv (structured, MiniLM)       | 117                 |
| G-HN-B1    | hn-train        | none                             | 117 + 5 B1 binding  |
| SH-HN-B1   | hn-train        | sc_hash                          | 117 + 5 B1 binding  |

The sealed set is scored exactly once, after every arm and seed is trained (a marker refuses a second scoring).
Outputs: ``<data>/context/hn-exp/<arm>/seed<N>/`` (Youssef's layout) and ``.runtime/structured-context/hardneg/``.

    python experiments/structured_context/hardneg.py train --arm SH-HN
    python experiments/structured_context/hardneg.py evaluate
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from context_features import store as stores  # noqa: E402
from context_features.hardneg import experiment as X  # noqa: E402

SEEDS = (7, 8, 9, 10, 11)
X.ARMS.update({
    'SH-HN': dict(train='hn-train', method='sc_hash', binding=False, label='structured hash'),
    'SK-HN': dict(train='hn-train', method='sc_kv', binding=False, label='structured key-value'),
    'SH-HN-B1': dict(train='hn-train', method='sc_hash', binding=True, label='structured hash + B1'),
})
ARMS = ('G-HN', 'E-HN', 'SH-HN', 'SK-HN', 'G-HN-B1', 'SH-HN-B1')
COMPARISONS = [('G-HN', 'E-HN'), ('G-HN', 'SH-HN'), ('G-HN', 'SK-HN'), ('E-HN', 'SH-HN'), ('E-HN', 'SK-HN'),
               ('G-HN', 'G-HN-B1'), ('G-HN-B1', 'SH-HN-B1'), ('SH-HN', 'SH-HN-B1')]
OUT = ROOT / '.runtime/structured-context/hardneg'


def evaluate(karim: Path, data: Path, device: str):
    marker = OUT / 'EVALUATED.json'
    if marker.exists():
        raise SystemExit(f'the sealed set was already scored ({marker}); it is scored once')
    missing = [(a, s) for a in ARMS for s in SEEDS if not (X.exp_dir(data) / a / f'seed{s}' / 'summary.json').exists()]
    if missing:
        raise SystemExit(f'train every arm and seed first; missing {missing[:4]}')
    import hashlib
    sealed = json.loads((data / 'hn-final' / 'cohort' / 'SEALED.json').read_text())
    if hashlib.sha256((data / 'hn-final' / 'cohort' / 'cohort.json').read_bytes()).hexdigest() != sealed['cohort_sha256']:
        raise SystemExit('the sealed cohort manifest changed since it was sealed')
    from context_features.train import leen_modules
    experiment = leen_modules(karim)[0]
    OUT.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    frame, preds = X.score_set('final', ARMS, SEEDS, karim, data, device)
    preds.to_parquet(OUT / 'predictions.parquet', index=False)
    X.metric_rows(frame, preds, 'final', experiment, SEEDS).to_csv(OUT / 'metrics.csv', index=False)
    risk = X.run_risk(frame, preds)
    risk.to_csv(OUT / 'run_risk.csv', index=False)
    X.pairwise(risk).to_csv(OUT / 'pairwise.csv', index=False)
    X.bootstrap(frame, preds, 'final', experiment, COMPARISONS).to_csv(OUT / 'bootstrap.csv', index=False)
    info = dict(set='final', cohort='hn-final', arms=list(ARMS), seeds=list(SEEDS), seconds=time.perf_counter() - started,
                evaluated_at=time.strftime('%Y-%m-%dT%H:%M:%S'), rows=int(frame.eligible.sum()),
                positives={k: int(frame[frame.eligible][f'y_{k}'].sum()) for k in X.HORIZONS})
    marker.write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    t = sub.add_parser('train')
    t.add_argument('--arm', choices=ARMS, required=True)
    t.add_argument('--seeds', type=int, nargs='+', default=list(SEEDS))
    sub.add_parser('evaluate')
    for p in sub.choices.values():
        p.add_argument('--device', default='cpu')
        p.add_argument('--data', type=Path, default=stores.DATA)
    args = parser.parse_args()
    from context_features.train import default_karim
    karim = Path(default_karim())
    sys.path.insert(0, str(karim))
    if args.command == 'train':
        X.train(args.arm, args.seeds, karim, args.data, args.device)
    else:
        evaluate(karim, args.data, args.device)


if __name__ == '__main__':
    main()
