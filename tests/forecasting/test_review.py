"""Protocol checks for post-processing existing model predictions."""
import json
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from forecasting.review import (HORIZONS, INPUT_SCHEMA, KEYS, aggregate, apply_rules,
                                evaluate, fit_rules, metrics, read_inputs, sample_frame)
from forecasting.review_comparison import matched_flags, paired_intervals
from forecasting.review_io import discover_prediction_members, publish_directory


@pytest.fixture
def inputs():
    rows = []
    for part in ('validation', 'test', 'held_out'):
        for group in range(4):
            for step in (1, 7, 16):
                rows.append(dict(run_id=f'{part}-{group}', resource_id='file:test', decision_step=step,
                                 group_id=f'{part}-g{group}', partition=part, eligible=True,
                                 family='novel' if part == 'held_out' else 'familiar',
                                 **{f'y_{k}': group % 2 if group < 3 else np.nan for k in HORIZONS}))
    frame = pd.DataFrame(rows)
    members = {}
    for seed, offset in ((7, -0.12), (8, 0.0), (9, 0.12)):
        prediction = frame[KEYS].copy()
        # Deliberately include confidently wrong, disagreeing and unknown cases.
        base = np.tile(np.repeat([0.2, 0.35, 0.8, 0.45], 3), 3)
        p = base + np.tile(np.repeat([0.0, offset, 0.0, offset], 3), 3)
        for k in HORIZONS:
            prediction[f'p_{k}'] = p
        prediction['model'] = 'R-GCN one configuration'
        members[seed] = prediction.sample(frac=1, random_state=seed).reset_index(drop=True)
    return frame, members


def test_seed_alignment_is_keyed_and_population_sd_is_correct(inputs):
    frame, members = inputs
    result = aggregate(frame, members).set_index(KEYS)
    index = ('validation-1', 1, 'file:test')
    assert result.loc[index, 'p_3'] == pytest.approx(0.35)
    assert result.loc[index, 'disagreement_3'] == pytest.approx(np.std([0.23, 0.35, 0.47]))
    assert result.model_count.eq(3).all()


@pytest.mark.parametrize('defect', ['missing', 'extra', 'duplicate', 'nan', 'infinite', 'out_of_range', 'horizons', 'model'])
def test_invalid_predictions_are_rejected(inputs, defect):
    frame, members = inputs
    prediction = members[7].copy()
    if defect == 'missing':
        prediction = prediction.iloc[1:]
    elif defect == 'extra':
        extra = prediction.iloc[:1].assign(run_id='extra')
        prediction = pd.concat([prediction, extra])
    elif defect == 'duplicate':
        prediction = pd.concat([prediction, prediction.iloc[:1]])
    elif defect in ('nan', 'infinite', 'out_of_range'):
        prediction.loc[0, 'p_3'] = {'nan': np.nan, 'infinite': np.inf, 'out_of_range': 1.1}[defect]
    elif defect == 'horizons':
        prediction.loc[0, ['p_1', 'p_3', 'p_5']] = [0.8, 0.2, 0.9]
    else:
        prediction['model'] = 'another configuration'
    members[7] = prediction
    with pytest.raises(ValueError):
        aggregate(frame, members)


def test_one_member_is_not_model_disagreement(inputs):
    frame, members = inputs
    with pytest.raises(ValueError, match='at least two'):
        aggregate(frame, {7: members[7]})


def test_heldout_labels_cannot_change_fitted_rules(inputs):
    frame, members = inputs
    scored = aggregate(frame, members)
    before = fit_rules(scored, 0.4)
    changed = scored.copy()
    for k in HORIZONS:
        chosen = changed.partition != 'validation'
        changed.loc[chosen, f'y_{k}'] = 1 - changed.loc[chosen, f'y_{k}']
        changed.loc[chosen, f'p_{k}'] = 0.99
        changed.loc[chosen, f'disagreement_{k}'] = 0.49
    assert fit_rules(changed, 0.4) == before


def test_unknowns_stay_unscored_and_review_is_not_a_safe_verdict(inputs):
    frame, members = inputs
    scored = aggregate(frame, members)
    flagged, table = evaluate(scored, fit_rules(scored, 0.4))
    assert flagged[flagged.run_id.str.endswith('-3')].y_3.isna().all()
    rows = table.query("partition == 'test' and slice_type == 'all' and horizon == 3")
    assert rows.known_rows.eq(9).all() and rows.unknown_rows.eq(3).all()
    assert set(rows.method) == {'none', 'disagreement', 'margin'}
    assert 'outcome' not in flagged  # review flags are separate from verifier outcomes


def test_tied_disagreement_never_exceeds_validation_budget(inputs):
    frame, members = inputs
    scored = aggregate(frame, members)
    for k in HORIZONS:
        scored[f'disagreement_{k}'] = 0.0
    rules = fit_rules(scored, 0.2)
    assert rules['horizons']['3']['disagreement_cutoff'] is None
    assert not apply_rules(scored, rules).review_disagreement_3.any()


def test_validation_review_budget_counts_unknown_forecasts(inputs):
    frame, members = inputs
    scored = aggregate(frame, members)
    unknown = scored.y_3.isna()
    scored.loc[unknown, 'disagreement_3'] = 0.3
    rules = fit_rules(scored, 0.25)
    flagged = apply_rules(scored, rules)
    result = metrics(flagged[flagged.partition.eq('validation')], 3, 'disagreement')
    assert result['reviewed_unknown_rows'] == result['reviewed_rows'] == 3
    assert result['review_rate'] == 0.0  # no labelled forecast was selected
    assert result['workload_review_rate'] == pytest.approx(0.25)
    assert result['raw_review_rate'] == pytest.approx(0.25)
    assert result['unknown_review_rate'] == 1.0


def test_accuracy_undefined_for_a_slice_with_only_unknowns(inputs):
    frame, members = inputs
    flagged = apply_rules(aggregate(frame, members), fit_rules(aggregate(frame, members), 0.4))
    rows = flagged[flagged.y_3.isna()]
    result = metrics(rows, 3, 'disagreement')
    assert result['known_rows'] == 0 and result['retained_error_rate'] is None
    assert result['retained_false_alarm_rate'] is None and result['error_capture_rate'] is None
    assert result['raw_review_rate'] is not None


def test_weighting_gives_each_run_equal_total_weight(inputs):
    frame, members = inputs
    scored = aggregate(frame, members)
    rules = fit_rules(scored, 0.4)
    first = evaluate(scored, rules)[1]
    # Duplicate observations of one run with distinct steps, preserving its prefix-size slice.
    extra = scored[scored.run_id.str.endswith('-0')].copy()
    extra.decision_step += 100
    bigger = pd.concat([scored, extra], ignore_index=True)
    second = evaluate(bigger, rules)[1]
    cols = ['review_rate', 'error_capture_rate', 'full_error_rate', 'retained_error_rate']
    a = first.query("slice_type == 'all'").reset_index(drop=True)
    b = second.query("slice_type == 'all'").reset_index(drop=True)
    pd.testing.assert_frame_equal(a[cols], b[cols])


def test_group_leakage_and_conflicting_labels_are_rejected(inputs):
    frame, _ = inputs
    bad = frame.copy()
    bad.loc[bad.partition == 'test', 'group_id'] = 'validation-g0'
    with pytest.raises(ValueError, match='spans partitions'):
        sample_frame(bad)
    labels = frame[KEYS + ['y_1', 'y_3', 'y_5']].copy()
    labels.loc[0, 'y_3'] = 1
    with pytest.raises(ValueError, match='conflicting'):
        sample_frame(frame, labels)


def test_native_export_membership_matches_existing_forecasting_loader(inputs):
    frame, members = inputs
    frame['in_hassan_export'] = ~frame.run_id.str.endswith('-3')
    filtered = sample_frame(frame)
    assert len(filtered) == 27 and not filtered.run_id.str.endswith('-3').any()
    selected = {seed: table[~table.run_id.str.endswith('-3')] for seed, table in members.items()}
    assert len(aggregate(filtered, selected)) == 27


def test_conflicting_native_partition_and_split_are_rejected(inputs):
    frame, _ = inputs
    frame['split'] = frame.partition
    frame.loc[0, 'split'] = 'held_out'
    with pytest.raises(ValueError, match='original native split'):
        sample_frame(frame)


def test_one_execution_cannot_span_groups_or_partitions(inputs):
    frame, _ = inputs
    frame.loc[0, ['partition', 'group_id']] = ['test', 'test-extra-group']
    with pytest.raises(ValueError, match='execution spans'):
        sample_frame(frame)


def test_known_targets_cannot_decrease_over_a_larger_horizon(inputs):
    frame, _ = inputs
    frame.loc[0, ['y_1', 'y_3', 'y_5']] = [1, np.nan, 0]
    with pytest.raises(ValueError, match='disagree across'):
        sample_frame(frame)


def test_saved_numeric_keys_normalize_but_duplicates_fail(inputs):
    frame, members = inputs
    members[7]['decision_step'] = members[7].decision_step.astype(float)
    assert len(aggregate(frame, members)) == len(frame)
    row = frame.iloc[:1].assign(decision_step='1')
    with pytest.raises(ValueError, match='duplicate'):
        sample_frame(pd.concat([frame, row], ignore_index=True))


def test_categorical_identifiers_align_by_value_even_with_reversed_categories(inputs):
    frame, members = inputs
    prediction = members[7]
    prediction['run_id'] = pd.Categorical(prediction.run_id, categories=sorted(frame.run_id.unique(), reverse=True),
                                          ordered=True)
    prediction['decision_step'] = prediction.decision_step.astype('Int64')
    assert len(aggregate(frame, members)) == len(frame)


def write_inputs(tmp_path, inputs):
    frame, members = inputs
    frame.drop(columns=[f'y_{k}' for k in HORIZONS]).to_parquet(tmp_path / 'features.parquet', index=False)
    frame[KEYS + [f'y_{k}' for k in HORIZONS]].to_parquet(tmp_path / 'labels.parquet', index=False)
    files = []
    for seed, prediction in members.items():
        prediction.to_parquet(tmp_path / f'predictions_seed{seed}.parquet', index=False)
        (tmp_path / f'summary_seed{seed}.json').write_text(json.dumps(
            dict(seed=seed, epochs=25, device='cpu', encoding='rgcn-encoding/2', model={'layers': 4})), encoding='utf-8')
        files.append(dict(seed=seed, predictions=f'predictions_seed{seed}.parquet', summary=f'summary_seed{seed}.json'))
    manifest = dict(schema_version=INPUT_SCHEMA, cohort_id='fixture', model_config_id='fixture-model',
                    data_kind='synthetic_fixture', members=files)
    path = tmp_path / 'members.json'
    path.write_text(json.dumps(manifest), encoding='utf-8')
    return path


def test_training_configuration_and_seed_validation(tmp_path, inputs):
    path = write_inputs(tmp_path, inputs)
    args = (path, tmp_path / 'features.parquet', tmp_path / 'labels.parquet')
    frame, members, provenance = read_inputs(*args)
    assert len(aggregate(frame, members)) == 36
    assert provenance['data_kind'] == 'synthetic_fixture'
    summary = tmp_path / 'summary_seed8.json'
    changed = json.loads(summary.read_text())
    changed['device'] = 'cuda'
    summary.write_text(json.dumps(changed), encoding='utf-8')
    with pytest.raises(ValueError, match='mix model'):
        read_inputs(*args)
    changed['device'], changed['seed'] = 'cpu', 7
    summary.write_text(json.dumps(changed), encoding='utf-8')
    with pytest.raises(ValueError, match='seed does not match'):
        read_inputs(*args)


def test_context_provenance_must_match_across_training_seeds(tmp_path, inputs):
    path = write_inputs(tmp_path, inputs)
    summary = tmp_path / 'summary_seed8.json'
    changed = json.loads(summary.read_text())
    changed['context'] = {'b1': {'samples_manifest_sha256': 'another-cohort-context'}}
    summary.write_text(json.dumps(changed), encoding='utf-8')
    with pytest.raises(ValueError, match='mix model'):
        read_inputs(path, tmp_path / 'features.parquet', tmp_path / 'labels.parquet')


def test_discovery_pairs_seed_files_and_reports_incomplete_exports(tmp_path, inputs):
    write_inputs(tmp_path, inputs)
    files = discover_prediction_members(tmp_path)
    assert [member['seed'] for member in files] == [7, 8, 9]
    assert Path(files[2]['summary']).name == 'summary_seed9.json'
    (tmp_path / 'summary_seed9.json').rename(tmp_path / 'summary_removed.json')
    with pytest.raises(ValueError, match='seed 9 is missing'):
        discover_prediction_members(tmp_path)


def test_input_hashes_match_parsed_file_snapshots(tmp_path, inputs, monkeypatch):
    input_directory = tmp_path / 'input'
    input_directory.mkdir()
    path = write_inputs(input_directory, inputs)
    original = Path.read_bytes
    snapshots = {file.name: original(file) for file in input_directory.iterdir()}
    observed = set()

    def read_once(file):
        if file.parent == input_directory and file.name in snapshots:
            assert file.name not in observed, f'{file.name} was opened twice'
            observed.add(file.name)
        return original(file)

    monkeypatch.setattr(Path, 'read_bytes', read_once)
    frame, members, provenance = read_inputs(path, input_directory / 'features.parquet', input_directory / 'labels.parquet')
    assert observed == set(snapshots)
    assert len(aggregate(frame, members)) == 36
    assert provenance['features_sha256'] == sha256(snapshots['features.parquet']).hexdigest()
    assert provenance['members']['7']['predictions_sha256'] == sha256(snapshots['predictions_seed7.parquet']).hexdigest()


def test_failed_output_write_leaves_destination_available_for_retry(tmp_path):
    target = tmp_path / 'evaluation'
    with pytest.raises(OSError, match='interrupted'):
        with publish_directory(target) as staged:
            (staged / 'intermediate').write_text('first file', encoding='utf-8')
            raise OSError('interrupted write')
    assert not target.exists()
    with publish_directory(target) as staged:
        (staged / 'complete').write_text('retry finished', encoding='utf-8')
    assert (target / 'complete').read_text(encoding='utf-8') == 'retry finished'


def test_ranked_comparison_reviews_same_number_of_rows_and_handles_ties(inputs):
    frame, _ = inputs
    chosen = frame.iloc[:10].copy()
    mask = matched_flags(chosen, np.zeros(len(chosen)), 0.2)
    assert mask.sum() == 2
    shuffled = chosen.sample(frac=1, random_state=4)
    shuffled_mask = matched_flags(shuffled, np.zeros(len(shuffled)), 0.2)
    assert set(chosen.loc[mask, KEYS].itertuples(index=False, name=None)) == set(
        shuffled.loc[shuffled_mask, KEYS].itertuples(index=False, name=None))


def test_paired_intervals_preserve_group_multiplicity_and_run_weight():
    # Six independently sampled groups. The first three contain errors and only
    # the first two of those are flagged by disagreement. Margin flags none.
    rows = pd.DataFrame(dict(group_id=list('ABCDEF'), run_id=list('abcdef'),
                             y_3=[1, 1, 1, 0, 0, 0], alert_3=[False] * 6,
                             review_disagreement_3=[True, True, False, False, False, False],
                             review_margin_3=[False] * 6))
    first = paired_intervals(rows, 3, draws=600, seed=74)
    expanded = rows.loc[rows.index.repeat(10)].reset_index(drop=True)
    second = paired_intervals(expanded, 3, draws=600, seed=74)
    captured = first['differences']['error_capture_rate']
    assert captured['estimate'] == pytest.approx(2 / 3)
    assert 0 <= captured['lower'] <= captured['estimate'] <= captured['upper'] <= 1
    for key, item in first['differences'].items():
        assert second['differences'][key] == pytest.approx(item)


def test_cli_evaluates_then_flags_without_labels_and_preserves_prior_results(tmp_path, inputs):
    manifest = write_inputs(tmp_path, inputs)
    out = tmp_path / 'evaluation'
    common = [sys.executable, '-m', 'forecasting.review']
    data = ['--manifest', str(manifest), '--features', str(tmp_path / 'features.parquet')]
    command = [*common, 'evaluate', *data, '--labels', str(tmp_path / 'labels.parquet'), '--out', str(out)]
    completed = subprocess.run(command, capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    rules = json.loads((out / 'rules.json').read_text())
    assert len(rules['rules']) == 3
    assert rules['provenance']['data_kind'] == 'synthetic_fixture'
    comparison = json.loads((out / 'comparison.json').read_text())
    assert {row['partition'] for row in comparison['partitions']} == {'test', 'held_out'}
    for row in comparison['partitions']:
        assert row['matched_count']['disagreement']['reviewed_rows'] == row['matched_count']['margin']['reviewed_rows']
        for counts in row['incident_opportunities']['frozen'].values():
            assert counts['incidents_with_positive_window'] == (
                counts['incidents_with_unflagged_alert'] + counts['incidents_with_review_only']
                + counts['incidents_without_alert_or_review'])
    flagged = subprocess.run([*common, 'flag', *data, '--rules', str(out / 'rules.json'),
                              '--out', str(tmp_path / 'flagged')], capture_output=True, text=True)
    assert flagged.returncode == 0, flagged.stderr
    applied_path = tmp_path / 'flagged' / 'rules.json'
    application = json.loads(applied_path.read_text())
    assert application['fit_provenance'] == rules['fit_provenance']
    assert application['application_provenance']['labels_sha256'] is None
    assert (tmp_path / 'flagged' / 'review-workload.csv').is_file()
    assert application['applied_from_rules_sha256'] == sha256((out / 'rules.json').read_bytes()).hexdigest()
    again_applied = subprocess.run([*common, 'flag', *data, '--rules', str(applied_path),
                                    '--out', str(tmp_path / 'flagged-again')], capture_output=True, text=True)
    assert again_applied.returncode == 0, again_applied.stderr
    assert json.loads((tmp_path / 'flagged-again' / 'rules.json').read_text())['fit_provenance'] == rules['fit_provenance']
    legacy = {
        'provenance': rules['fit_provenance'],
        'rules': [{**rule, 'schema_version': 'sg-forecast-review-rules/0.1'} for rule in rules['rules']],
    }
    legacy['provenance']['training_identity'].pop('context')
    legacy_path = tmp_path / 'legacy-rules.json'
    legacy_path.write_text(json.dumps(legacy), encoding='utf-8')
    legacy_applied = subprocess.run([*common, 'flag', *data, '--rules', str(legacy_path),
                                     '--out', str(tmp_path / 'legacy-applied')], capture_output=True, text=True)
    assert legacy_applied.returncode == 0, legacy_applied.stderr
    before = (out / 'metrics.csv').read_bytes()
    again = subprocess.run(command, capture_output=True, text=True)
    assert again.returncode == 2 and (out / 'metrics.csv').read_bytes() == before
