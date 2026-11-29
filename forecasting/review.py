"""Review flags from saved training seeds, without changing a forecasting model.

    python -m forecasting.review evaluate --manifest members.json --features features.parquet \
        --labels labels.parquet --out .runtime/week9-review

Rules are selected on validation only. Unknown horizon labels remain unscored.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tracemalloc

import numpy as np
import pandas as pd
from pandas.api.types import is_bool_dtype, is_complex_dtype

from forecasting.review_io import discover_prediction_members, publish_directory, read_json, read_parquet
from forecasting.review_metrics import (
    HORIZONS, KEYS, PRIMARY_BUDGET, PRIMARY_HORIZON, REVIEW_METHODS, metrics, run_weights, workload_summary,
)

INPUT_SCHEMA = 'sg-forecast-review-input/0.1'
RULE_SCHEMA = 'sg-forecast-review-rules/0.2'
LEGACY_RULE_SCHEMA = 'sg-forecast-review-rules/0.1'
IDENTITY_FIELDS = ('model', 'variant', 'config', 'cohort', 'epochs', 'device', 'encoding',
                   'flow_encoding', 'code_sha', 'code_sha256', 'forecasting_sha256', 'context')


def _keys(frame):
    if not set(KEYS) <= set(frame):
        raise ValueError(f'missing prediction identity columns: {KEYS}')
    if frame[KEYS].isna().any().any():
        raise ValueError('null prediction keys')
    step = pd.to_numeric(frame['decision_step'], errors='raise')
    if (is_bool_dtype(step) or is_complex_dtype(step) or not np.isfinite(step).all()
            or (step < 0).any() or (step % 1 != 0).any() or (step >= 2 ** 63).any()):
        raise ValueError('decision steps must be nonnegative integers')
    frame = frame.assign(decision_step=step.astype('int64'))
    if frame.duplicated(KEYS).any():
        raise ValueError('duplicate prediction keys')
    for name in ('run_id', 'resource_id'):
        if not frame[name].map(lambda value: isinstance(value, str) and bool(value.strip())).all():
            raise ValueError(f'{name} must be a nonempty string')
    frame = frame.assign(run_id=frame['run_id'].astype('string'), resource_id=frame['resource_id'].astype('string'))
    return frame.set_index(KEYS).sort_index()


def _same_keys(left, right):
    if not left.index.equals(right.index):
        raise ValueError('prediction/sample key sets differ; rows must never be silently dropped')


def sample_frame(features, labels=None):
    """Preserve existing partitions and group membership. Never infer new splits."""
    result = _keys(features)
    if labels is not None:
        target = _keys(labels)
        _same_keys(result, target)
        for name in target:
            if name in result and not result[name].equals(target[name]):
                # Nullable and plain numeric dtypes can represent the same values.
                equal = result[name].eq(target[name]) | (result[name].isna() & target[name].isna())
                if not equal.fillna(False).all():
                    raise ValueError(f'conflicting sample metadata: {name}')
            elif name not in result:
                result[name] = target[name]
    if 'split' in result:
        if 'partition' in result and not result.partition.eq(result['split']).fillna(False).all():
            raise ValueError('partition conflicts with the original native split')
        result['partition'] = result['split']
    if not {'eligible', 'group_id', 'partition'} <= set(result):
        raise ValueError('samples need eligible, group_id and partition (or split) columns')
    if result[['group_id', 'partition']].isna().any().any():
        raise ValueError('null group or partition')
    if not result.eligible.isin([True, False]).all():
        raise ValueError('eligible must be a boolean flag')
    if 'in_hassan_export' in result:
        if not result.in_hassan_export.isin([True, False]).all():
            raise ValueError('in_hassan_export must be a boolean flag')
        result['eligible'] = result.eligible.astype(bool) & result.in_hassan_export.astype(bool)
    if result.groupby('group_id').partition.nunique().gt(1).any():
        raise ValueError('a scenario group spans partitions')
    if result.groupby(level='run_id')[['group_id', 'partition']].nunique().gt(1).any().any():
        raise ValueError('an execution spans groups or partitions')
    for k in HORIZONS:
        name = f'y_{k}'
        if name not in result:
            result[name] = np.nan
        if not result[name].dropna().isin([0, 1]).all():
            raise ValueError(f'{name} must be 0, 1 or unknown')
    for index, earlier in enumerate(HORIZONS):
        for later in HORIZONS[index + 1:]:
            if result[f'y_{earlier}'].gt(result[f'y_{later}']).fillna(False).any():
                raise ValueError('known labels disagree across forecast horizons')
    eligible = result[result.eligible.astype(bool)].reset_index()
    if eligible.empty:
        raise ValueError('no eligible prediction rows in the samples')
    return eligible


def aggregate(frame, members):
    """Align identical eligible rows, then compute mean and population SD per horizon."""
    if len(members) < 2:
        raise ValueError('at least two distinct training seeds are required')
    base = _keys(frame)
    values, identities = [], []
    for seed, predictions in sorted(members.items()):
        scored = _keys(predictions)
        _same_keys(base, scored)
        names = [f'p_{k}' for k in HORIZONS]
        if not set(names) <= set(scored):
            raise ValueError('use projected p_1/p_3/p_5 probabilities')
        probabilities = scored[names].to_numpy(dtype=float)
        if not np.isfinite(probabilities).all() or ((probabilities < 0) | (probabilities > 1)).any():
            raise ValueError('probabilities must be finite and between zero and one')
        if (np.diff(probabilities, axis=1) < -1e-7).any():
            raise ValueError('projected probabilities must satisfy p_1 <= p_3 <= p_5')
        for field in set(scored).intersection(base).difference(names + ['method', 'model']):
            equal = scored[field].eq(base[field]) | (scored[field].isna() & base[field].isna())
            if not equal.fillna(False).all():
                raise ValueError(f'prediction metadata conflicts with samples: {field}')
        identity = []
        for field in ('method', 'model'):
            if field in scored:
                unique = scored[field].drop_duplicates()
                if len(unique) != 1 or unique.isna().any():
                    raise ValueError('a seed file mixes model identities')
                identity.append((field, str(unique.iloc[0])))
        identities.append(identity)
        values.append(probabilities)
    if any(identity != identities[0] for identity in identities[1:]):
        raise ValueError('different model configurations cannot form one seed ensemble')
    cube = np.stack(values)
    metadata = ['eligible', 'partition', 'group_id', 'family', *[f'y_{k}' for k in HORIZONS]]
    result = base[[name for name in metadata if name in base]].copy()
    for index, k in enumerate(HORIZONS):
        result[f'p_{k}'] = cube[:, :, index].mean(axis=0)
        result[f'disagreement_{k}'] = cube[:, :, index].std(axis=0, ddof=0)
    result['model_count'] = len(members)
    # This uses the current prefix only, never the final execution length.
    steps = result.index.get_level_values('decision_step')
    result['prefix_size'] = np.where(steps <= 5, 'steps_0_5', np.where(steps <= 15, 'steps_6_15', 'steps_16_plus'))
    return result.reset_index()


def _alert_threshold(y, p, w):
    """Run-equal F1 on validation. Largest threshold wins an exact tie."""
    # One sorted cumulative pass avoids rescanning every row at every candidate.
    order = np.argsort(-p, kind='stable')
    values, labels, weights = p[order], y[order], w[order]
    tp = np.cumsum(weights * labels)
    fp = np.cumsum(weights * (1 - labels))
    ends = np.r_[np.flatnonzero(values[:-1] != values[1:]), len(values) - 1]
    denominator = tp[ends] + fp[ends] + tp[-1]
    scores = np.divide(2 * tp[ends], denominator, out=np.zeros(len(ends)), where=denominator > 0)
    return float(values[ends[int(np.argmax(scores))]])


def _review_cutoff(scores, weights, budget):
    """Keep tied scores together and stay within the validation review budget."""
    grouped = pd.DataFrame({'score': scores, 'w': weights}).groupby('score').w.sum().sort_index(ascending=False)
    eligible = grouped[grouped.cumsum() / grouped.sum() <= budget + 1e-12]
    return float(eligible.index[-1]) if len(eligible) else None


def fit_rules(scored, budget=0.2):
    if not 0 <= budget < 1:
        raise ValueError('review budget must be in [0, 1)')
    validation = scored[scored.partition == 'validation']
    all_weights = run_weights(validation)
    rules = {'schema_version': RULE_SCHEMA, 'fit_partition': 'validation', 'review_budget': budget,
             'budget_population': 'all eligible validation predictions',
             'weighting': 'run-equal within each measured population', 'review_comparison': '>= cutoff; ties stay together',
             'validation_eligible_rows': len(validation),
             'validation_eligible_runs': int(validation.run_id.nunique()),
             'model_count': int(scored.model_count.iloc[0]), 'horizons': {}}
    for k in HORIZONS:
        rows = validation[validation[f'y_{k}'].notna()]
        if rows[f'y_{k}'].nunique() != 2:
            raise ValueError(f'validation needs both known classes at horizon {k}')
        w = run_weights(rows)
        threshold = _alert_threshold(rows[f'y_{k}'].to_numpy(float), rows[f'p_{k}'].to_numpy(float), w)
        margin = -abs(validation[f'p_{k}'].to_numpy(float) - threshold)
        disagreement = validation[f'disagreement_{k}'].to_numpy(float)
        disagreement_cutoff = _review_cutoff(disagreement, all_weights, budget)
        margin_cutoff = _review_cutoff(margin, all_weights, budget)
        rules['horizons'][str(k)] = {
            'alert_threshold': threshold,
            'disagreement_cutoff': disagreement_cutoff, 'margin_cutoff': margin_cutoff,
            'validation_review_rates': {
                'disagreement': (float(np.average(disagreement >= disagreement_cutoff, weights=all_weights))
                                 if disagreement_cutoff is not None else 0.0),
                'margin': float(np.average(margin >= margin_cutoff, weights=all_weights)) if margin_cutoff is not None else 0.0,
            },
            'validation_known_rows': len(rows), 'validation_runs': int(rows.run_id.nunique()),
            'validation_keys_sha256': sha256(rows[KEYS].sort_values(KEYS).to_json(orient='records').encode()).hexdigest(),
        }
    return rules


def apply_rules(scored, rules):
    if rules.get('schema_version') not in (RULE_SCHEMA, LEGACY_RULE_SCHEMA) or rules.get('fit_partition') != 'validation':
        raise ValueError('unrecognized or non-validation review rule')
    count = rules['model_count']
    if type(count) is not int or count < 2 or not scored.model_count.eq(count).all():
        raise ValueError('review rule was fitted with a different number of models')
    budget = rules['review_budget']
    if type(budget) not in (int, float) or not 0 <= budget < 1:
        raise ValueError('invalid frozen review budget')
    result = scored.copy()
    for k in HORIZONS:
        rule = rules['horizons'][str(k)]
        threshold = rule['alert_threshold']
        if type(threshold) not in (int, float) or not 0 <= threshold <= 1:
            raise ValueError(f'invalid frozen alert threshold at horizon {k}')
        result[f'alert_{k}'] = result[f'p_{k}'] >= threshold
        for method, score in [('disagreement', result[f'disagreement_{k}']),
                              ('margin', -abs(result[f'p_{k}'] - threshold))]:
            cutoff = rule[f'{method}_cutoff']
            bounds = (0, 0.5 + 1e-12) if method == 'disagreement' else (-1, 0)
            if cutoff is not None and (type(cutoff) not in (int, float) or not bounds[0] <= cutoff <= bounds[1]):
                raise ValueError(f'invalid frozen {method} cutoff at horizon {k}')
            result[f'review_{method}_{k}'] = False if cutoff is None else score >= cutoff
    return result


def evaluate(scored, rules):
    """Frozen rules on every existing partition, family and prefix-size slice."""
    flagged = apply_rules(scored, rules)
    records = []
    for part, block in flagged.groupby('partition', sort=True):
        slices = [('all', 'all', block)]
        for field in ('family', 'prefix_size'):
            if field in block:
                slices.extend((field, str(name), rows) for name, rows in block.groupby(field, sort=True))
        for dimension, name, rows in slices:
            for k in HORIZONS:
                for method in ('none', *REVIEW_METHODS):
                    records.append(dict(partition=str(part), slice_type=dimension, slice=name, horizon=k,
                                        method=method, budget=rules['review_budget'], **metrics(rows, k, method)))
    return flagged, pd.DataFrame(records)


def read_inputs(path, features, labels=None, samples_manifest=None):
    manifest, manifest_digest = read_json(path)
    if (manifest.get('schema_version') != INPUT_SCHEMA or not manifest.get('cohort_id')
            or not manifest.get('model_config_id') or manifest.get('data_kind') not in
            ('saved_model_predictions', 'local_trained_control', 'synthetic_fixture')):
        raise ValueError('declare input schema, cohort_id, model_config_id and data_kind')
    entries = manifest.get('members')
    if not isinstance(entries, list) or len(entries) < 2:
        raise ValueError('at least two training members are required')
    members, identities, hashes, prediction_paths = {}, [], {}, set()
    samples_digest = None if samples_manifest is None else sha256(samples_manifest.read_bytes()).hexdigest()
    if 'samples_manifest_sha256' in manifest and samples_digest is None:
        raise ValueError('use --samples-manifest for the export bound by this input manifest')
    context_digests_checked = 0
    for member in entries:
        if not isinstance(member, dict):
            raise ValueError('each member must be a JSON object')
        seed = member['seed']
        if not isinstance(seed, int) or isinstance(seed, bool) or seed in members:
            raise ValueError('members need distinct integer training seeds')
        prediction_path = (path.parent / member['predictions']).resolve()
        if prediction_path in prediction_paths:
            raise ValueError('each seed must reference a separate prediction file')
        prediction_paths.add(prediction_path)
        summary_path = path.parent / member['summary']
        summary, summary_digest = read_json(summary_path)
        if summary.get('seed') != seed:
            raise ValueError('seed does not match its training summary')
        if not {'epochs', 'device', 'encoding'} <= set(summary):
            raise ValueError('training summary needs epochs, device and encoding')
        context = summary.get('context') or {}
        if not isinstance(context, dict) or any(not isinstance(block, dict) for block in context.values()):
            raise ValueError('training summary has invalid context provenance')
        if samples_digest is not None:
            for block in context.values():
                expected = block.get('samples_manifest_sha256')
                if expected is not None and expected != samples_digest:
                    raise ValueError('context provenance differs from the supplied samples manifest')
                context_digests_checked += expected is not None
        identities.append({name: summary.get(name) for name in IDENTITY_FIELDS})
        members[seed], prediction_digest = read_parquet(prediction_path)
        hashes[str(seed)] = {'predictions_sha256': prediction_digest, 'summary_sha256': summary_digest}
        _check_input_digests(member, hashes[str(seed)])
    if any(identity != identities[0] for identity in identities[1:]):
        raise ValueError('training summaries mix model configurations or execution environments')
    feature_table, feature_digest = read_parquet(features)
    label_table, label_digest = read_parquet(labels) if labels is not None else (None, None)
    _check_input_digests(manifest, {'features_sha256': feature_digest, 'labels_sha256': label_digest,
                                    'samples_manifest_sha256': samples_digest})
    frame = sample_frame(feature_table, label_table)
    provenance = {key: manifest[key] for key in ('cohort_id', 'model_config_id', 'data_kind')}
    provenance.update(members=hashes, training_identity=identities[0], features_sha256=feature_digest,
                      labels_sha256=label_digest, manifest_sha256=manifest_digest, samples_manifest_sha256=samples_digest,
                      context_digests_checked=context_digests_checked)
    return frame, members, provenance


def _check_input_digests(expected, observed):
    for name, digest in observed.items():
        if digest is not None and name in expected and expected[name] != digest:
            raise ValueError(f'input digest differs from the declared {name}')


def _check_reused_rules(fit, current):
    for name in ('cohort_id', 'model_config_id', 'data_kind'):
        if fit[name] != current[name]:
            raise ValueError(f'frozen rules refer to a different {name}')
    left, right = fit['training_identity'], current['training_identity']
    if any(left.get(field) != right.get(field) for field in IDENTITY_FIELDS):
        raise ValueError('frozen rules refer to a different training identity')
    if set(fit['members']) != set(current['members']):
        raise ValueError('frozen rules refer to a different set of seeds')
    for seed in fit['members']:
        if fit['members'][seed]['summary_sha256'] != current['members'][seed]['summary_sha256']:
            raise ValueError('frozen rules refer to a different training summary')


def _cli_inputs(args):
    if args.manifest is not None:
        return read_inputs(args.manifest, args.features, args.labels, args.samples_manifest)
    if not args.cohort_id or not args.model_config_id:
        raise ValueError('a prediction directory needs --cohort-id and --model-config-id')
    config = dict(schema_version=INPUT_SCHEMA, cohort_id=args.cohort_id, model_config_id=args.model_config_id,
                  data_kind='saved_model_predictions', members=discover_prediction_members(args.prediction_dir))
    with TemporaryDirectory(prefix='sg-review-members-') as temporary:
        manifest = Path(temporary) / 'members.json'
        manifest.write_text(json.dumps(config, sort_keys=True), encoding='utf-8')
        return read_inputs(manifest, args.features, args.labels, args.samples_manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('evaluate', 'flag'))
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--manifest', type=Path)
    inputs.add_argument('--prediction-dir', type=Path, help='one directory with paired predictions_seed and summary_seed files')
    parser.add_argument('--cohort-id', help='training cohort identity for --prediction-dir')
    parser.add_argument('--model-config-id', help='model configuration identity for --prediction-dir')
    parser.add_argument('--features', type=Path, required=True)
    parser.add_argument('--labels', type=Path)
    parser.add_argument('--samples-manifest', type=Path, help='original export manifest for checking context provenance')
    parser.add_argument('--rules', type=Path, help='frozen rules from a previous evaluation, required for flag')
    parser.add_argument('--budgets', type=float, nargs='+', default=[0.1, 0.2, 0.4])
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == 'evaluate' and args.labels is None:
            raise ValueError('evaluation requires the matching label table')
        if args.command == 'flag' and args.rules is None:
            raise ValueError('flag requires a frozen rules artifact')
        if args.out.exists():
            raise ValueError('output already exists; use a new directory to preserve earlier results')
        if not args.budgets or len(set(args.budgets)) != len(args.budgets):
            raise ValueError('review budgets must be unique')
        frame, members, provenance = _cli_inputs(args)
        tracemalloc.start()
        started, cpu_started = time.perf_counter(), time.process_time()
        scored = aggregate(frame, members)
        fit_provenance, applied_from = provenance, None
        primary_comparison = []
        if args.command == 'evaluate':
            from forecasting.review_comparison import comparisons
            rules = [fit_rules(scored, budget) for budget in args.budgets]
            tables, outputs = [], []
            for rule in rules:
                flagged, table = evaluate(scored, rule)
                tables.append(table)
                outputs.append(flagged.assign(review_budget=rule['review_budget']))
                if rule['review_budget'] == PRIMARY_BUDGET:
                    primary_comparison = comparisons(flagged, rule)
            table, flagged = pd.concat(tables, ignore_index=True), pd.concat(outputs, ignore_index=True)
        else:
            payload, applied_from = read_json(args.rules)
            fit_provenance = payload.get('fit_provenance', payload.get('provenance'))
            if fit_provenance is None or fit_provenance.get('labels_sha256') is None:
                raise ValueError('frozen rules require original fitting provenance from an evaluation')
            _check_reused_rules(fit_provenance, provenance)
            rules = payload['rules']
            flagged = pd.concat([apply_rules(scored, rule).assign(review_budget=rule['review_budget']) for rule in rules],
                                ignore_index=True)
            table = None
        workload = workload_summary(flagged)
        costs = dict(wall_seconds=time.perf_counter() - started, cpu_seconds=time.process_time() - cpu_started,
                     python_peak_bytes=tracemalloc.get_traced_memory()[1], rows=len(scored), models=len(members),
                     scope='aggregation, rule selection/application and evaluation; excludes input IO and model inference')
        tracemalloc.stop()
        result = dict(provenance=fit_provenance, fit_provenance=fit_provenance,
                      application_provenance=provenance if applied_from is not None else None,
                      applied_from_rules_sha256=applied_from, rules=rules,
                      implementation_sha256={name: sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                                             for name in ('review.py', 'review_metrics.py', 'review_io.py', 'review_comparison.py')},
                      primary=dict(horizon=PRIMARY_HORIZON, budget=PRIMARY_BUDGET))
        with publish_directory(args.out) as staged:
            flagged.to_parquet(staged / 'review-flags.parquet', index=False)
            workload.to_csv(staged / 'review-workload.csv', index=False)
            if table is not None:
                table.to_csv(staged / 'metrics.csv', index=False)
                comparison = dict(schema_version='sg-forecast-review-comparison/0.1',
                                  horizon=PRIMARY_HORIZON, budget=PRIMARY_BUDGET,
                                  data_kind=provenance['data_kind'], partitions=primary_comparison,
                                  status='available' if primary_comparison else 'primary_budget_or_evaluation_partition_absent',
                                  interval_scope='paired scenario-group bootstrap with frozen rules and model predictions',
                                  diagnostic_scope='equal reviewed row counts within each saved partition')
                (staged / 'comparison.json').write_text(json.dumps(comparison, indent=2, allow_nan=False) + '\n',
                                                       encoding='utf-8')
            (staged / 'rules.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8')
            (staged / 'performance.json').write_text(json.dumps(costs, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'output': str(args.out), **costs}))
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.exit(2, f'Forecast review rejected: {error}\n')


if __name__ == '__main__':
    main()
