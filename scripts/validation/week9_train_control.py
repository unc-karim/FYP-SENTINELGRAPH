"""Train a local CPU control using the repository's existing B-full baseline."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

import numpy as np

from forecasting.review_io import publish_directory
from forecasting.review_metrics import HORIZONS, KEYS

SEEDS = (7, 8, 9, 10, 11)


def _write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def train(samples, out):
    import sklearn
    import xgboost
    from sklearn.linear_model import LogisticRegression

    from forecasting import experiment
    from forecasting.projection import project
    from forecasting.review import INPUT_SCHEMA

    if out.exists():
        raise ValueError('control output already exists')
    files = {name: (samples / name).read_bytes() for name in ('features.parquet', 'labels.parquet', 'manifest.json')}
    sample_manifest = json.loads(files['manifest.json'])
    if 'strict' not in sample_manifest.get('label_rule', '').lower():
        raise ValueError('the local control protocol requires the archived strict native labels')
    with TemporaryDirectory(prefix='sg-review-control-samples-') as temporary:
        source = Path(temporary)
        for name, contents in files.items():
            (source / name).write_bytes(contents)
        frame = experiment.load(source, transfer=False)
    cohort = frame[frame.eligible].copy()
    if 'split' not in cohort or (cohort.groupby('group_id').partition.nunique() > 1).any():
        raise ValueError('local control requires original group-separated native partitions')
    inputs = experiment.representations(cohort.columns)['B-full']
    if not inputs:
        raise ValueError('B-full baseline features are absent')
    features = cohort[inputs].to_numpy(float)
    partitions = {}
    for horizon in HORIZONS:
        known = experiment.horizon_frame(frame, horizon)
        train_rows = known[known.partition.eq('train')]
        calibration = known[known.partition.eq(experiment.CALIBRATION)]
        if train_rows.y.nunique() != 2 or calibration.y.nunique() != 2:
            raise ValueError(f'training and calibration require both classes at horizon {horizon}')
        partitions[horizon] = (train_rows, calibration)

    model_name = 'B-full XGBoost CPU control'
    config = experiment.make_model('XGBoost').set_params(n_jobs=2, device='cpu').get_params()
    # Keep the repository baseline configuration. Only seeds vary across fits.
    config.pop('random_state', None)
    if isinstance(config['missing'], float) and np.isnan(config['missing']):
        config['missing'] = 'NaN'
    repo = Path(__file__).resolve().parents[2]
    code_hash = sha256((repo / 'forecasting' / 'experiment.py').read_bytes()).hexdigest()
    manifest = dict(schema_version=INPUT_SCHEMA, cohort_id='native-v1.1-strict', model_config_id='local-b-full-xgboost',
                    data_kind='local_trained_control', samples_manifest_sha256=sha256(files['manifest.json']).hexdigest(),
                    features_sha256=sha256(files['features.parquet']).hexdigest(),
                    labels_sha256=sha256(files['labels.parquet']).hexdigest(), members=[])
    with publish_directory(out) as staged:
        for seed in SEEDS:
            probabilities = []
            started = time.perf_counter()
            scoring_seconds = 0.0
            for horizon in HORIZONS:
                train_rows, calibration = partitions[horizon]
                model = experiment.make_model('XGBoost').set_params(random_state=seed, n_jobs=2, device='cpu')
                model.fit(train_rows[inputs].to_numpy(float), train_rows.y.to_numpy(),
                          sample_weight=train_rows.w.to_numpy() * len(train_rows))
                calibration_p = model.predict_proba(calibration[inputs].to_numpy(float))[:, 1]
                platt = LogisticRegression(C=1e6, max_iter=1000)
                platt.fit(experiment._logit(calibration_p), calibration.y.to_numpy(),
                          sample_weight=calibration.w.to_numpy() * len(calibration))
                score_start = time.perf_counter()
                probabilities.append(experiment.Calibrated(model, platt)(features))
                scoring_seconds += time.perf_counter() - score_start
            projected = project(np.column_stack(probabilities))
            predictions = cohort[KEYS].copy()
            for index, horizon in enumerate(HORIZONS):
                predictions[f'p_{horizon}'] = projected[:, index]
            predictions['method'] = 'B'
            predictions['model'] = model_name
            prediction_path = staged / f'predictions_seed{seed}.parquet'
            summary_path = staged / f'summary_seed{seed}.json'
            predictions.to_parquet(prediction_path, index=False)
            _write_json(summary_path, dict(
                seed=seed, model=model_name, cohort=manifest['cohort_id'], device='cpu',
                encoding='B-full static features', epochs=config['n_estimators'], code_sha256=code_hash,
                config=dict(parameters=config, feature_columns=inputs, threads=2), training_partition='train',
                calibration_partition=experiment.CALIBRATION, rows=len(predictions),
                training_and_scoring_seconds=time.perf_counter() - started, scoring_seconds=scoring_seconds,
                xgboost=xgboost.__version__, scikit_learn=sklearn.__version__,
            ))
            manifest['members'].append(dict(seed=seed, predictions=prediction_path.name, summary=summary_path.name,
                                            predictions_sha256=sha256(prediction_path.read_bytes()).hexdigest(),
                                            summary_sha256=sha256(summary_path.read_bytes()).hexdigest()))
            print(f'Saved CPU baseline seed {seed}, {len(predictions)} aligned rows.', flush=True)
        _write_json(staged / 'members.json', manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    try:
        train(args.samples, args.out)
    except (ValueError, OSError, ImportError) as error:
        parser.exit(2, f'Local forecast control rejected: {error}\n')


if __name__ == '__main__':
    main()
