"""Saved-forecast overlay of the replay explorer: read-only, aligned to completed-action cutoffs."""
import json

import pytest

from provenance import forecast_replay as fr
from provenance.explorer import VIEWER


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


@pytest.mark.skipif(not fr.runs_with_logs(), reason='sealed run logs are not on this machine')
def test_every_cutoff_is_an_explorer_frame():
    run_id = fr.runs_with_logs()[0][0]
    bundle = fr.bundle(run_id, 'F10')
    frames = {f['k'] for f in bundle['frames']}
    assert set(bundle['forecast']['cutoffs']) <= frames
