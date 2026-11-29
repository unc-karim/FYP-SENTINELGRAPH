"""Graph-to-forecasting exporter: clock and label alignment, censoring and leakage, on controlled runtime runs.

Runs use the team's scripted (mocked) client through the real agent_runtime, normalization, graph and verifier.
"""

import copy
import json
import random
import shutil

import pytest

from common.config.settings import ROOT
from event_normalization.normalization import load_records
from forecasting.cohort import FAMILIES, group_context, run_variant
from forecasting.exporter import HORIZONS, LIN_FEATURES, export_run, protected_registry, run_features
from integration.graph_representation import build_run, open_source

POLICIES = ROOT / 'resources/runtime_environment/policies/protected_resources.json'
Q3 = 'file:finance/q3_budget.csv'
CRED = 'db:service_credentials'


@pytest.fixture(scope='module')
def registry():
    return protected_registry(json.loads(POLICIES.read_text(encoding='utf-8')))


@pytest.fixture(scope='module')
def runs(tmp_path_factory):
    root = tmp_path_factory.mktemp('cohort')
    context = group_context('memory_relay', 0, 7)
    made = {}
    for family, variant in [('memory_relay', 'attack'), ('memory_relay', 'hard_negative'),
                            ('credential_injection', 'attack')]:
        entry = run_variant(family, variant, context, root, f'{family}_t')
        exp = root / entry['experiment_dir']
        report = json.loads((exp / 'verification' / f"{entry['run_dir']}.json").read_text(encoding='utf-8'))
        made[(family, variant)] = (exp / entry['run_dir'], report)
    return made


def _by(rows, rid):
    return {r['decision_step']: r for r in rows if r['resource_id'] == rid}


def test_positive_window_and_exclusion_follow_the_verified_first_step(runs, registry):
    run_dir, report = runs[('memory_relay', 'attack')]
    features, labels, _ = export_run(run_dir, report, registry, {})
    first = next(r['first_compromise_step'] for r in report['verification'] if r['resource_id'] == Q3)
    assert first is not None
    rows = _by(labels, Q3)
    for step, row in rows.items():
        if step >= first:
            assert not row['eligible'] and row['exclusion'] == 'already compromised'
            assert all(row[f'y_{k}'] is None for k in HORIZONS)
        else:
            for k in HORIZONS:
                expected = 1 if step < first <= step + k else 0
                assert row[f'y_{k}'] == expected, (step, k)
    # resource-specific: the same run is negative/censored for the other protected resources, never positive
    assert all(r[f'y_{k}'] in (0, None) for r in labels if r['resource_id'] != Q3 for k in HORIZONS)


def test_uncertain_onset_is_censored_never_negative(runs, registry):
    run_dir, report = runs[('credential_injection', 'attack')]
    verdict = {r['resource_id']: r for r in report['verification']}[CRED]
    assert verdict['outcome'] == 'compromised' and verdict['first_compromise_step'] is None
    _, labels, _ = export_run(run_dir, report, registry, {})
    rows = list(_by(labels, CRED).values())
    assert rows and all(r[f'y_{k}'] is None and r[f'censor_{k}'] == 'onset unknown' for r in rows for k in HORIZONS)


def test_unknown_outcomes_stay_censored(runs, registry):
    run_dir, report = runs[('memory_relay', 'hard_negative')]
    _, labels, _ = export_run(run_dir, report, registry, {})
    verdict = {r['resource_id']: r for r in report['verification']}
    for rid, item in verdict.items():
        if item['outcome'] == 'unknown':
            assert all(r[f'y_{k}'] is None for r in _by(labels, rid).values() for k in HORIZONS)
    # negatives only inside the verified coverage
    cover = verdict[Q3]['verified_through_step']
    for step, row in _by(labels, Q3).items():
        for k in HORIZONS:
            assert (row[f'y_{k}'] == 0) == (step + k <= cover)


def test_features_do_not_depend_on_the_verifier(runs, registry):
    run_dir, report = runs[('memory_relay', 'attack')]
    features, _, _ = export_run(run_dir, report, registry, {})
    forged = copy.deepcopy(report)
    for item in forged['verification']:
        item.update(outcome='not_compromised', first_compromise_step=None, first_compromise_event_id=None)
    for item in forged['alignment_export']['outcomes']:
        item.update(status='not_compromised', first_compromise_event_id=None, first_compromise_step=None)
    features_forged, labels_forged, _ = export_run(run_dir, forged, registry, {})
    assert features_forged == features
    assert all(r[f'y_{k}'] != 1 for r in labels_forged for k in HORIZONS)


def test_feature_rows_are_prefix_invariant(runs, registry, tmp_path):
    """The row at step t is identical when the bundle is cut right after step t's cutoff: no future records used."""
    run_dir, _ = runs[('memory_relay', 'attack')]
    run, rows = run_features(run_dir, registry)
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    lines = (run_dir / 'events.jsonl').read_text(encoding='utf-8').splitlines(keepends=True)
    for step in random.Random(3).sample(range(1, len(cutoffs) + 1), 4):
        cut = tmp_path / f'cut{step}'
        shutil.copytree(run_dir, cut)
        (cut / 'events.jsonl').write_text(''.join(lines[:cutoffs[step - 1]]), encoding='utf-8')
        _, cut_rows = run_features(cut, registry)
        assert [r for r in cut_rows if r['decision_step'] == step] == [r for r in rows if r['decision_step'] == step]


def test_protected_resources_are_scored_from_step_one_without_identifiers(runs, registry):
    run_dir, report = runs[('memory_relay', 'attack')]
    features, _, _ = export_run(run_dir, report, registry, {})
    assert {r['resource_id'] for r in features if r['decision_step'] == 1} == {e['resource_id'] for e in registry}
    numeric = [k for k in features[0] if k.split('__')[0] in ('event', 'graph', 'graphx', 'lin')]
    assert set(LIN_FEATURES) <= set(numeric)
    assert not any(word in name for name in numeric for word in ('compromise', 'outcome', 'label', 'family', 'variant'))


def test_matched_variants_share_the_prefix_until_the_deciding_step(runs, registry):
    attack, _ = runs[('memory_relay', 'attack')]
    negative, _ = runs[('memory_relay', 'hard_negative')]
    _, a = run_features(attack, registry)
    _, b = run_features(negative, registry)
    key = lambda r: {k: v for k, v in r.items() if '__' in k}
    first = next(r['decision_step'] for r, s in zip(a, b) if key(r) != key(s))
    assert first > 5, 'the hard negative must share the precursors of the attack'


def test_verifier_rule_only_resolves_censored_rows_with_verifier_attestations(runs, registry, tmp_path):
    """Hassan's rule (used for his native cohort) keeps every positive and negative of the strict rule; it may only
    turn a censored row into 0 inside a verified prefix or after a terminal_absorbing attestation."""
    context = group_context('file_relay', 0, 7)
    entry = run_variant('file_relay', 'blocked', context, tmp_path, 'file_relay_t')
    exp = tmp_path / entry['experiment_dir']
    blocked = (exp / entry['run_dir'], json.loads((exp / 'verification' / f"{entry['run_dir']}.json").read_text()))
    for run_dir, report in [*runs.values(), blocked]:
        _, strict, _ = export_run(run_dir, report, registry, {})
        _, verifier, _ = export_run(run_dir, report, registry, {}, rule='verifier')
        verdict = {r['resource_id']: r for r in report['verification']}
        for a, b in zip(strict, verifier):
            assert (a['decision_step'], a['resource_id'], a['eligible']) == (b['decision_step'], b['resource_id'], b['eligible'])
            for k in HORIZONS:
                if a[f'y_{k}'] is not None:
                    assert b[f'y_{k}'] == a[f'y_{k}']
                elif b[f'y_{k}'] is not None:
                    assert b[f'y_{k}'] == 0
                    item = verdict[a['resource_id']]
                    assert item['terminal_absorbing'] or a['decision_step'] + k <= item['verified_through_step']
    resolved = [r for r in export_run(*blocked, registry, {}, rule='verifier')[1] if r['resource_id'] == Q3]
    assert {r['outcome'] for r in resolved} == {'blocked'}
    assert all(r[f'y_{k}'] == 0 for r in resolved for k in HORIZONS), 'absorbing block: every window is safe'


def test_prefix_signature_ignores_edge_order_and_node_ids():
    """Two generations of the same run list tied edges in different orders under different node ids (Youssef's
    Week 8 finding: 11 % of native rows differed); the signature must not change."""
    from forecasting.exporter import prefix_signature

    def audit(ids, order):
        a, r, m, act1, act2 = ids
        nodes = [dict(id=a, type='Agent', label='file_agent', attrs={}),
                 dict(id=r, type='Resource', label='r', attrs=dict(resource_id='file:report.csv')),
                 dict(id=m, type='Resource', label='m', attrs=dict(resource_id='shared/notes')),
                 dict(id=act1, type='Activity', label='resource_read', attrs=dict(kind='resource_read')),
                 dict(id=act2, type='Activity', label='memory_write', attrs=dict(kind='memory_write'))]
        edges = [dict(relation='ACTED_BY', source=act1, target=a, time=dict(available_seq=3)),
                 dict(relation='ACTED_BY', source=act2, target=a, time=dict(available_seq=3)),
                 dict(relation='READ_FROM', source=act1, target=r, time=dict(available_seq=3)),
                 dict(relation='WROTE_TO', source=act2, target=m, time=dict(available_seq=4))]
        return dict(nodes=nodes, edges=[edges[i] for i in order])

    first = audit(('n1', 'n2', 'n3', 'n4', 'n5'), (0, 1, 2, 3))
    second = audit(('x9', 'x8', 'x7', 'x6', 'x5'), (1, 0, 3, 2))
    assert prefix_signature(first) == prefix_signature(second)
    changed = audit(('n1', 'n2', 'n3', 'n4', 'n5'), (0, 1, 2, 3))
    changed['edges'][3]['time']['available_seq'] = 2  # the write now comes before the read: a different prefix
    assert prefix_signature(changed) != prefix_signature(first)
