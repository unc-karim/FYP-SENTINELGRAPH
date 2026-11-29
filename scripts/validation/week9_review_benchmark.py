"""Measure aggregation and flag application on already available predictions."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import statistics
import platform
import sys
import time
import tracemalloc

import numpy as np
import pandas as pd

from forecasting.review import HORIZONS, KEYS, aggregate, apply_rules, fit_rules, read_inputs, sample_frame


def benchmark(features, labels, repeats=5, *, manifest=None, samples_manifest=None):
    if manifest is not None:
        frame, members, provenance = read_inputs(manifest, features, labels, samples_manifest)
        source = 'saved projected probabilities from the declared training seeds'
    else:
        frame = sample_frame(pd.read_parquet(features), pd.read_parquet(labels))
        members = {}
        for seed in range(7, 12):
            probabilities = np.sort(np.random.default_rng(seed).uniform(0.05, 0.95, (len(frame), 3)), axis=1)
            prediction = frame[KEYS].copy()
            for column, k in enumerate(HORIZONS):
                prediction[f'p_{k}'] = probabilities[:, column]
            members[seed] = prediction
        source = 'generated uniform probabilities sorted across horizons'
        provenance = dict(data_kind='synthetic_fixture', features_sha256=sha256(features.read_bytes()).hexdigest(),
                          labels_sha256=sha256(labels.read_bytes()).hexdigest())
    rules = fit_rules(aggregate(frame, members), 0.2)
    trials = []
    for _ in range(repeats):
        tracemalloc.start()
        wall, cpu = time.perf_counter(), time.process_time()
        flagged = apply_rules(aggregate(frame, members), rules)
        trials.append(dict(wall_seconds=time.perf_counter() - wall, cpu_seconds=time.process_time() - cpu,
                           python_peak_bytes=tracemalloc.get_traced_memory()[1]))
        tracemalloc.stop()
        assert len(flagged) == len(frame)
    median = statistics.median(row['wall_seconds'] for row in trials)
    repo = Path(__file__).resolve().parents[2]
    return dict(schema_version='sg-forecast-review-software-benchmark/0.2', data_kind=provenance['data_kind'],
                environment=dict(python=sys.version.split()[0], platform=platform.platform(), numpy=np.__version__, pandas=pd.__version__),
                implementation_sha256={name: sha256((repo / name).read_bytes()).hexdigest() for name in
                                       ('forecasting/review.py', 'scripts/validation/week9_review_benchmark.py')},
                probability_source=source, provenance=provenance, rows=len(frame), models=len(members),
                horizons=list(HORIZONS), trials=trials, median_wall_seconds=median,
                median_amortized_us_per_row=median * 1e6 / len(frame),
                scope='key validation/alignment, ensemble mean/SD, and frozen flag application; excludes IO and model inference',
                forecast_utility_evaluated=False,
                limitations=['This timing run measures software cost. It does not score forecast utility.',
                             'Python allocation peak excludes some native-library allocations and is not process RSS.',
                             'Five-model prediction generation and its GPU/CPU costs are not measured.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--features', type=Path, required=True)
    parser.add_argument('--labels', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, help='optional saved seed outputs for timing actual forecasts')
    parser.add_argument('--samples-manifest', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--repeats', type=int, default=5)
    args = parser.parse_args()
    if args.out.exists() or args.repeats < 1:
        parser.error('use a new output path and a positive repeat count')
    result = benchmark(args.features, args.labels, args.repeats, manifest=args.manifest, samples_manifest=args.samples_manifest)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps({key: result[key] for key in ('rows', 'models', 'median_wall_seconds', 'median_amortized_us_per_row')}))


if __name__ == '__main__':
    main()
