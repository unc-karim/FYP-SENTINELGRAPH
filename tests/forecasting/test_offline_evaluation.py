"""Verify the frozen alert contract at exact and censored clock boundaries."""
import pandas as pd
import pytest

from forecasting.offline_evaluation import evaluate


def cohort(run, *, onset=None, status='verified_safe', end=8, coverage=15, alerts=(), family='review'):
    forecasts, labels = [], []
    for step in range(1, end + 1):
        keys = dict(run_id=run, resource_id='file:public/fixture.txt', decision_step=step)
        forecasts.append(dict(keys, **{f'p_{k}': .8 if step in alerts else .1 for k in (1, 3, 5)},
                              **{f'alert_{k}': step in alerts for k in (1, 3, 5)}))
        label = dict(keys, outcome=status, eligible=onset is None or step < onset, first_compromise_step=onset,
                     family=family, cohort='scripted', group_id=run)
        for k in (1, 3, 5):
            if onset is not None and step < onset <= step + k:
                label[f'y_{k}'] = 1
            elif status in ('verified_compromise', 'verified_safe') and label['eligible'] and step + k <= coverage:
                label[f'y_{k}'] = 0
            else:
                label[f'y_{k}'] = None
                label[f'censor_{k}'] = 'outside verified coverage'
        labels.append(label)
    return forecasts, labels


def run(*cohorts, draws=0):
    predictions, labels = zip(*cohorts)
    return evaluate(pd.DataFrame(sum(predictions, [])), pd.DataFrame(sum(labels, [])),
                    {'model_version': 'fixture'}, draws=draws, cluster='group_id')


def horizon(result, k, *, dimension='overall', value='all'):
    return next(r for r in result['results'] if (r['horizon'], r['dimension'], r['value']) == (k, dimension, value))


def test_boundaries_multiple_alerts_late_and_outside_horizon():
    records = run(cohort('incident', onset=7, status='verified_compromise', alerts=(1, 2, 4, 6, 7, 8)),
                  cohort('clean', alerts=(3,)))
    for k, first in ((1, 6), (3, 4), (5, 2)):
        summary = horizon(records, k)['early_warning']
        assert summary['incidents'][0]['first_qualifying_alert'] == first
        assert summary['incidents'][0]['lead_time_actions'] == k
        assert summary['post_compromise_alerts'] == 2
        assert summary['horizon_valid_coverage'] == 1
    assert horizon(records, 5)['early_warning']['outside_horizon_alerts'] == 1
    assert horizon(records, 5)['early_warning']['false_alarms_per_run'] == 1


def test_missing_unknown_censored_and_interval_outcomes():
    missing = cohort('missing', alerts=(1,))
    unknown = cohort('unknown', status='unknown', alerts=(1,))
    interval = cohort('interval', status='verified_compromise', coverage=0, alerts=(1,))
    safe = cohort('safe', coverage=2, alerts=(1, 2))
    for row in interval[1]:
        row.update(onset_status='interval', onset_interval=[2, 4])
    missing[1].pop(0)
    missing[0].pop(1)
    result = horizon(run(missing, unknown, interval, safe), 1)
    assert result['alignment']['missing_label_rows'] == 1
    assert result['alignment']['missing_forecast_rows'] == 1
    assert result['alignment']['censored'] == 23
    warning = result['early_warning']
    assert warning['certified_incidents'] == 0
    assert warning['horizon_valid_coverage'] is None
    assert warning['indeterminate_alerts'] == 4
    assert warning['false_alarms'] == 1


def test_no_early_warning_when_only_post_compromise_alerts_or_no_opportunity():
    rows = run(cohort('late', onset=4, status='verified_compromise', alerts=(4, 6)),
               cohort('first', onset=1, status='verified_compromise', alerts=(1,)))
    ew = horizon(rows, 1)['early_warning']
    assert ew['warnings'] == 0
    assert ew['missed_compromise_rate'] == 1
    assert ew['without_forecast_opportunity'] == 1


@pytest.mark.parametrize('which', [0, 1])
def test_duplicate_predictions_and_labels_fail(which):
    rows = cohort('example')
    rows[which].append(rows[which][0].copy())
    with pytest.raises(ValueError, match='duplicate'):
        run(rows)


@pytest.mark.parametrize('field,value', [('run_id', ''), ('resource_id', 17), ('decision_step', -2),
                                        ('decision_step', .5), ('decision_step', True)])
def test_invalid_identifiers_fail(field, value):
    rows = cohort('example')
    rows[0][0][field] = value
    with pytest.raises(ValueError):
        run(rows)


def test_cohort_breakdowns_one_class_and_cluster_uncertainty():
    records = run(cohort('negative', family='safe'),
                  cohort('positive', onset=2, status='verified_compromise', family='incident', end=1, alerts=(1,)),
                  draws=24)
    overall = horizon(records, 1)
    assert overall['classification']['average_precision'] == 1
    assert overall['classification']['auroc'] == 1
    assert overall['uncertainty']['clusters'] == 2
    assert 0 < overall['uncertainty']['intervals']['auroc']['valid_draws'] < 24
    negatives = horizon(records, 1, dimension='family', value='safe')['classification']
    positives = horizon(records, 1, dimension='family', value='incident')['classification']
    assert negatives['average_precision'] is None and negatives['recall'] is None
    assert positives['average_precision'] == 1 and positives['false_positive_rate'] is None
    assert negatives['auroc'] is positives['auroc'] is None
    assert horizon(records, 1, dimension='cohort', value='scripted')['classification'] == overall['classification']


def test_positive_label_must_match_certified_horizon():
    rows = cohort('incident', onset=6, status='verified_compromise')
    rows[1][0]['y_1'] = 1
    with pytest.raises(ValueError, match='completed-action horizon'):
        run(rows)


def test_censored_window_does_not_supply_an_early_warning_opportunity():
    rows = cohort('incident', onset=4, status='verified_compromise', alerts=(3,))
    rows[1][2].update(y_1=None, censor_1='evidence unavailable at this prefix')
    one = horizon(run(rows), 1)
    assert one['alignment']['censored'] == 1
    assert one['early_warning']['without_forecast_opportunity'] == 1
    assert one['early_warning']['indeterminate_alerts'] == 1
    assert one['early_warning']['warnings'] == 0
    assert horizon(run(rows), 3)['early_warning']['warnings'] == 1


def test_known_negative_cannot_be_marked_censored_or_missing():
    rows = cohort('safe')
    rows[1][0]['censor_1'] = 'incomplete evidence'
    with pytest.raises(ValueError, match='marks the window censored'):
        run(rows)
    for row in rows[1]:
        row.update(censor_1=None, outcome='missing')
    with pytest.raises(ValueError, match='independent outcome is missing'):
        run(rows)


def test_a_verified_negative_window_can_have_an_unknown_final_outcome():
    rows = cohort('unknown', status='unknown', alerts=(1,))
    rows[1][0].update(y_1=0, censor_1=None)
    one = horizon(run(rows), 1)
    assert one['classification']['negatives'] == 1
    assert one['early_warning']['false_alarms'] == 1
    assert one['alignment']['censored'] == len(rows[1]) - 1


def test_interval_requires_consistent_independent_outcome_metadata():
    rows = cohort('incident', status='verified_compromise', coverage=0)
    for row in rows[1]:
        row.update(onset_status='interval')
    with pytest.raises(ValueError, match='inclusive action bounds'):
        run(rows)
    for row in rows[1]:
        row.update(onset_interval=[2, 4])
    rows[1][0]['onset_interval'] = [1, 4]
    with pytest.raises(ValueError, match='conflicting onset intervals'):
        run(rows)
