"""Saved-forecast overlay of the replay explorer: read-only, aligned to completed-action cutoffs."""
import csv
import json

import pytest

from provenance import forecast_replay as fr
from provenance.explorer import SHOPPING_DEMO, VIEWER, render_html


def test_saved_pages_merge_into_one_replay():
    data = fr.replay()
    assert set(data['models']) == {'F10', 'B'}
    assert len(data['runs']) == 18
    for run in data['runs']:
        for res in run['resources']:
            for series in res['series'].values():
                assert all(len(series[k]) == run['steps'] for k in ('P1', 'P3', 'P5'))


def test_overlay_refuses_a_log_with_a_different_number_of_completed_actions():
    run = fr.replay()['runs'][0]
    with pytest.raises(ValueError):
        fr.overlay(run['run_id'], 'F10', list(range(run['steps'] + 1)))
    with pytest.raises(KeyError):
        fr.overlay(run['run_id'], 'nope', list(range(run['steps'])))


def test_overlay_carries_scores_and_cutoffs_only():
    run = fr.replay()['runs'][0]
    block = fr.overlay(run['run_id'], 'F10', list(range(10, 10 + run['steps'])))
    assert block['cutoffs'] == list(range(10, 10 + run['steps']))
    assert {'P1', 'P3', 'P5', 'outcome'} <= set(block['resources'][0])
    json.dumps(block)


def test_explorer_draws_the_panel_only_for_a_forecast_bundle():
    template = (VIEWER / 'explorer.html').read_text(encoding='utf-8')
    assert 'const F = D.forecast || null;' in template and "if (F) {" in template


def test_every_operating_point_and_score_agree_with_frozen_files():
    data = fr.replay()
    for model, settings in data['models'].items():
        with (fr.RESULTS / f'{model}_operating.csv').open(encoding='utf-8', newline='') as source:
            for row in csv.DictReader(source):
                assert settings['operating'][int(row['k'])][row['op']] == float(row['threshold'])
        archive = fr._page_data(fr.REPLAY / f'{model}.html')
        for run in archive['runs']:
            resources = {r['id']: r for r in fr._saved_run(run['run_id'])['resources']}
            for resource in run['resources']:
                assert resources[resource['id']]['series'][model] == resource['series'][model]


def test_archive_works_without_lab_logs_and_keeps_exact_prefixes(monkeypatch, tmp_path):
    monkeypatch.setenv('SENTINELGRAPH_SG', str(tmp_path))
    catalog = fr.catalog()
    assert len(catalog['runs']) == 18 and len(catalog['examples']) == 4
    assert not any(r['log'] for r in catalog['runs'])
    for recording in catalog['runs']:
        run = fr._saved_run(recording['run_id'])
        bundle = fr.bundle(recording['run_id'])
        assert bundle['forecast']['cutoffs'] == list(range(1, run['steps'] + 1))
        assert not bundle['forecast']['canonical']
        assert not bundle['nodes'] and not bundle['edges']
        for frame in bundle['frames']:
            visible_nodes = [bundle['ov_nodes'][i] for i in frame['ov']['nodes']]
            used = {n['id'] for n in visible_nodes}
            assert all(n['first_k'] <= frame['k'] for n in visible_nodes)
            expected = [(e['src'], e['rel'], e['dst'], e['step']) for e in run['edges'] if e['step'] <= frame['k']]
            edges = frame['ov']['edges']
            assert expected == [(e['source'].removeprefix('agent:'), e['relation'],
                                 e['target'].removeprefix('agent:'), e['first_k']) for e in edges]
            assert all({e['source'], e['target']} <= used for e in edges)


def test_unavailable_model_keeps_recording_without_substituting_scores(monkeypatch):
    monkeypatch.setattr(fr, 'run_dirs', lambda: {})
    run_id = fr.replay()['runs'][0]['run_id']
    block = fr.bundle(run_id, 'A', embedded=True)['forecast']
    assert block['model'] == 'A' and block['threshold_5'] is None
    assert all('P3' not in r and 'A' not in r['series'] for r in block['resources'])
    with pytest.raises(KeyError):
        fr.bundle(run_id, 'A')


def test_unmatched_log_falls_back_without_joining_scores(monkeypatch, tmp_path):
    run = fr.replay()['runs'][0]
    (tmp_path / 'events.jsonl').write_text('{}\n', encoding='utf-8')
    monkeypatch.setattr(fr, 'run_dirs', lambda: {run['run_id']: tmp_path})
    bundle = fr.bundle(run['run_id'])
    assert not bundle['forecast']['canonical']
    assert 'could not be matched' in bundle['forecast']['graph_limit']
    assert bundle['forecast']['cutoffs'] == list(range(1, run['steps'] + 1))


def test_dashboard_embeds_the_saved_replay_in_one_inspector(monkeypatch):
    monkeypatch.setattr(fr, 'run_dirs', lambda: {})
    run = fr.replay()['runs'][0]
    html = render_html(fr.bundle(run['run_id'], embedded=True))
    for marker in ('id="inspector-tabs"', 'id="scrubber"', 'id="outcome-column"', 'id="playback-dock"', '"cutoffs":['):
        assert html.count(marker) == 1


def test_canonical_join_checks_actions_and_keeps_intermediate_frames():
    from forecasting.dashboard import run_view

    path = SHOPPING_DEMO['path']
    run = run_view(path.parent) | SHOPPING_DEMO['run_context']
    trace = fr.catalog()['full_trace']
    assert trace['trace_only'] and trace['available'] == {} and trace['run_id'] == run['run_id']
    graph = fr.bundle(trace['run_id'], embedded=True)
    forecast = graph['forecast']
    assert forecast['canonical'] and forecast['trace_only'] and forecast['resources'] == []
    frames = {frame['k'] for frame in graph['frames']}
    cutoffs = forecast['cutoffs']
    assert len(cutoffs) == run['steps'] and set(cutoffs) < frames
    wrong_action = dict(run['actions'][0], actor='different_actor')
    with pytest.raises(ValueError, match='differs from the archived actions'):
        fr._canonical(run | dict(actions=[wrong_action, *run['actions'][1:]]), path)


@pytest.mark.skipif(not fr.runs_with_logs(), reason='sealed run logs are not on this machine')
def test_every_cutoff_is_an_explorer_frame():
    run_id = fr.runs_with_logs()[0][0]
    bundle = fr.bundle(run_id, 'F10')
    frames = {f['k'] for f in bundle['frames']}
    assert set(bundle['forecast']['cutoffs']) <= frames
