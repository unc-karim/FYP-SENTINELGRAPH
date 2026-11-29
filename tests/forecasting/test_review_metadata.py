import pandas as pd
import pytest

pytest.importorskip('sklearn')

from forecasting.experiment import KEYS, load
from forecasting.review import sample_frame
from scripts.validation.week9_review_metadata import export


@pytest.mark.parametrize('native', [False, True])
def test_prepared_metadata_keeps_the_training_loaders_partitions_and_membership(tmp_path, native):
    samples = tmp_path / 'samples'
    samples.mkdir()
    rows = []
    for group in range(20):
        for step in (1, 2):
            row = dict(run_id=f'r{group}', decision_step=step, resource_id='file:x', group_id=f'g{group}',
                       family='documents', eligible=True, y_1=group % 2, y_3=group % 2, y_5=group % 2)
            if native:
                row['split'] = ('train', 'validation', 'test', 'heldout_family')[group % 4]
                row['in_hassan_export'] = group % 5 != 0
            rows.append(row)
    frame = pd.DataFrame(rows)
    frame.drop(columns=['y_1', 'y_3', 'y_5', 'eligible']).to_parquet(samples / 'features.parquet', index=False)
    frame[KEYS + ['eligible', 'y_1', 'y_3', 'y_5']].to_parquet(samples / 'labels.parquet', index=False)
    # The review API gives row keys a common dtype across pandas and Parquet versions.
    expected = load(samples, transfer=False).astype({
        'run_id': 'string', 'decision_step': 'int64', 'resource_id': 'string',
    })
    out = tmp_path / 'prepared'
    manifest = export(samples, out)
    prepared = sample_frame(pd.read_parquet(out / 'row-metadata.parquet'), pd.read_parquet(out / 'labels.parquet'))
    before = expected[expected.eligible].set_index(KEYS).sort_index()
    after = prepared.set_index(KEYS).sort_index()
    pd.testing.assert_frame_equal(before[['partition', 'y_1', 'y_3', 'y_5']], after[['partition', 'y_1', 'y_3', 'y_5']])
    assert manifest['eligible_rows'] == len(prepared)
    assert not any(name.startswith('y_') for name in pd.read_parquet(out / 'row-metadata.parquet'))
    with pytest.raises(ValueError, match='output exists'):
        export(samples, out)
