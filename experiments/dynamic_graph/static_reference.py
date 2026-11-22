"""Like-for-like static reference: Karim's XGBoost on his B-full static features (event, graph, graphx, lin), run here
on exactly the rows, split, calibration, projection and evaluation the graph variants use.

Calls ``forecasting.experiment.score_all`` and ``evaluate`` read-only; XGBoost uses Karim's fixed ``random_state=7``.
Writes ``.runtime/dynamic-graph/<cohort>/static-reference/{predictions,metrics}``. ``compare.py`` reads it as a
reference row and bootstraps the best graph variant against it.

    python experiments/dynamic_graph/static_reference.py --cohort native
    python experiments/dynamic_graph/static_reference.py --cohort native --policy   # + deployment-policy context
"""
from __future__ import annotations

import argparse
import json
import time

import pandas as pd

from diagnostics import COHORTS, KARIM, ROOT, karim_modules, provenance


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--cohort', choices=tuple(COHORTS), required=True)
    parser.add_argument('--policy', action='store_true',
                        help='add the deployment-policy context (policy_features.py) to the B-full features')
    args = parser.parse_args()
    experiment, exporter, rgcn = karim_modules(KARIM)
    frame = experiment.load(KARIM / COHORTS[args.cohort][0], transfer=False)
    cols = exporter.feature_columns(frame.columns, ('event', 'graph', 'graphx', 'lin'))
    if args.policy:
        keys = ['run_id', 'decision_step', 'resource_id']
        table = pd.read_parquet(ROOT / '.runtime/dynamic-graph' / args.cohort / 'policy_context.parquet')
        policy = [c for c in table.columns if c.startswith('pol__')]
        merged = frame.merge(table, on=keys, how='left', validate='one_to_one')
        if len(merged) != len(frame) or merged[policy].isna().any().any():
            raise SystemExit('policy context does not cover every row; run policy_features.py first')
        frame, cols = merged, [*cols, *policy]
    started = time.perf_counter()
    scored, info = experiment.score_all(frame, 'B', 'XGBoost', cols)
    seconds = time.perf_counter() - started
    parts = tuple(p for p in ('validation', 'test', 'heldout_family') if (frame.partition == p).any())
    label = 'XGBoost B-full + policy' if args.policy else 'XGBoost B-full'
    metrics = pd.DataFrame(experiment.evaluate(frame, scored, 'B', label, parts=parts))
    out = ROOT / '.runtime/dynamic-graph' / args.cohort / ('static-reference-policy' if args.policy else 'static-reference')
    out.mkdir(parents=True, exist_ok=True)
    scored[['run_id', 'decision_step', 'resource_id', *(f'{c}_{k}' for c in ('p', 'raw') for k in (1, 3, 5))]].to_parquet(
        out / 'predictions.parquet', index=False)
    metrics.to_csv(out / 'metrics.csv', index=False)
    (out / 'summary.json').write_text(json.dumps(dict(features=len(cols), seconds=seconds, **provenance(KARIM, rgcn),
                                                      raw_inconsistency=info['raw_inconsistency']), indent=1))
    m = metrics[metrics.scores == 'projected']
    for part in parts:
        ap = m[m.partition == part].sort_values('horizon').ap
        print(f'{label} ({len(cols)} features) {part}: AP ' + ' / '.join(f'{a:.3f}' for a in ap))


if __name__ == '__main__':
    main()
