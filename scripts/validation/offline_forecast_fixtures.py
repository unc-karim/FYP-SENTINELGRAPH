"""Create local random-weight fixtures and exercise the evaluator on tracked offline cohorts."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from context_features import pipeline as P
from forecasting.offline_evaluation import evaluate
from tests.context_features.test_forecast_artifacts import fixture_bundle


def build_models(output):
    output.mkdir(parents=True)
    config = P.load_config()
    for context in ('b1', 'none'):
        source, digest = fixture_bundle(output / 'source', context, seeds=tuple(range(7, 17)))
        config['bundles'][context] = source.name
        config['bundle_sha256'][context] = digest
        destination = P.bundle_path(context, config, output / 'models')
        P.install_bundle(source, destination, context=context, digest=digest)
    (output / 'config.json').write_text(json.dumps(config, indent=2), encoding='utf-8')


def cohort_evidence(output, draws):
    """Score tracked feature tables with a fixed, label-independent analytic smoke score."""
    root = P.ROOT / 'docs/week8/runtime-evidence'
    result = {}
    for dataset in ('native', 'scripted-tables'):
        files = {name: root / dataset / f'{name}.parquet' for name in ('features', 'labels')}
        features = pd.read_parquet(files['features'])
        predictions = features[P.KEYS].copy()
        # A bounded, deterministic input-only score. It exercises joins and metrics;
        # it is not a model comparison or a claim about forecasting quality.
        size = features['graph__observed_edge_count'].to_numpy(float)
        for k in P.HORIZONS:
            predictions[f'p_{k}'] = 1 - np.exp(-size / (125 + 20 * (5 - k)))
            predictions[f'alert_{k}'] = predictions[f'p_{k}'] >= .65
        labels = pd.read_parquet(files['labels']).assign(cohort=dataset)
        for name in ('family', 'group_id'):
            if name not in labels:
                labels = labels.merge(features[P.KEYS + [name]], on=P.KEYS, validate='one_to_one')
        if dataset == 'scripted-tables' and labels.group_id.isna().any():
            labels['group_id'] = labels.group_id.fillna(labels.run_id)
        result[dataset] = evaluate(predictions, labels, {'model_version': 'edge-count-fixture/1',
                                                         'threshold': .65, 'kind': 'analytic contract fixture'},
                                   draws=draws, cluster='group_id')
        result[dataset]['input_sha256'] = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in files.items()}
    with output.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, indent=2, allow_nan=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('models', 'cohorts'))
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--draws', type=int, default=200)
    args = parser.parse_args()
    if args.command == 'models':
        build_models(args.out)
    else:
        cohort_evidence(args.out, args.draws)


if __name__ == '__main__':
    main()
