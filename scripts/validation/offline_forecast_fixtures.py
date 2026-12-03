"""Create local random-weight fixtures and exercise the evaluator on tracked offline cohorts."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from context_features import pipeline as P
from forecasting.offline_evaluation import _read_table, _with_outcome_metadata, evaluate
from tests.context_features.test_forecast_artifacts import fixture_bundle


def build_models(output):
    output.mkdir(parents=True)
    config = P.load_config()
    for context in ('b1r', 'b1', 'none'):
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


def replay_scripted(dataset, config_path, output, draws):
    """Score every scripted capture before reading labels or resource outcomes."""
    config = P.load_config(config_path)
    bundle = P.load_configured_bundle('b1', config, config_path.parent / 'models')
    forecaster = P.Forecaster(bundle, 'cpu')
    registry = P.registry_from(dataset / 'approved-policies.json')
    forecasts = pd.concat([
        P.forecast_run(trace.parent, forecaster=forecaster, registry=registry)['forecast']
        for trace in sorted((dataset / 'captures').glob('*/run_*/events.jsonl'))
    ], ignore_index=True)
    label_path = dataset / 'verified/labels.jsonl'
    outcome_path = dataset / 'verified/outcomes.jsonl'
    labels = _with_outcome_metadata(_read_table(label_path), _read_table(outcome_path)).assign(
        cohort='regenerated-scripted')
    result = evaluate(forecasts, labels, P.model_provenance(bundle), draws=draws)
    result['input_sha256'] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (label_path, outcome_path)}
    with output.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, indent=2, allow_nan=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('models', 'cohorts', 'scripted-replay'))
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--dataset', type=Path)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--draws', type=int, default=200)
    args = parser.parse_args()
    if args.command == 'models':
        build_models(args.out)
    elif args.command == 'cohorts':
        cohort_evidence(args.out, args.draws)
    else:
        if not (args.dataset and args.config):
            parser.error('scripted-replay requires --dataset and --config')
        replay_scripted(args.dataset, args.config, args.out, args.draws)


if __name__ == '__main__':
    main()
