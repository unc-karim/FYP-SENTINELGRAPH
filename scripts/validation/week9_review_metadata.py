"""Export the original forecasting loader's row metadata without training a model.

Run in the existing forecasting environment. Scripted raw tables do not carry
partitions, so this explicit preparation step preserves the training protocol.
Use --transfer only if the saved model was trained with that same setting.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from forecasting.review_io import publish_directory


def export(samples, out, *, transfer=False):
    try:
        from forecasting import experiment
    except ModuleNotFoundError as error:
        if error.name == 'sklearn':
            raise ValueError('metadata preparation needs the existing scikit-learn forecasting environment') from error
        raise
    if out.exists():
        raise ValueError('metadata output exists; use a new directory')
    sources = {name: (samples / name).read_bytes() for name in ('features.parquet', 'labels.parquet')}
    with TemporaryDirectory(prefix='sg-review-samples-') as temporary:
        snapshot = Path(temporary)
        for name, raw in sources.items():
            (snapshot / name).write_bytes(raw)
        frame = experiment.load(snapshot, transfer=transfer)
    columns = experiment.KEYS + [name for name in ('eligible', 'in_hassan_export', 'group_id', 'family', 'partition', 'split')
                                  if name in frame]
    metadata = frame[columns].copy()
    if metadata.duplicated(experiment.KEYS).any():
        raise ValueError('training loader produced duplicate row keys')
    with publish_directory(out) as staged:
        metadata.to_parquet(staged / 'row-metadata.parquet', index=False)
        frame[experiment.KEYS + [f'y_{k}' for k in (1, 3, 5)]].to_parquet(staged / 'labels.parquet', index=False)
        result = dict(schema_version='sg-forecast-review-metadata/0.1', transfer=transfer,
                      source_features_sha256=sha256(sources['features.parquet']).hexdigest(),
                      source_labels_sha256=sha256(sources['labels.parquet']).hexdigest(),
                      loader_sha256=sha256(Path(experiment.__file__).read_bytes()).hexdigest(),
                      row_metadata_sha256=sha256((staged / 'row-metadata.parquet').read_bytes()).hexdigest(),
                      prepared_labels_sha256=sha256((staged / 'labels.parquet').read_bytes()).hexdigest(),
                      rows=len(metadata), eligible_rows=int(metadata.eligible.sum()),
                      partitions={str(name): int(count) for name, count in metadata.partition.value_counts().items()},
                      protocol='forecasting.experiment.load with the declared transfer setting; no new split rule')
        (staged / 'metadata.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--transfer', action='store_true')
    args = parser.parse_args()
    try:
        print(json.dumps(export(args.samples, args.out, transfer=args.transfer)))
    except (ValueError, OSError) as error:
        parser.exit(2, f'Forecast metadata rejected: {error}\n')


if __name__ == '__main__':
    main()
