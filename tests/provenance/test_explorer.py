"""Provenance explorer: readable, stable, evidence-faithful views of real replay snapshots."""
import hashlib
import itertools
import json
import math
import re
import shutil

import pytest

from provenance.explorer import (D3, D3_SHA256, GAP, ROOT, SHOPPING_DEMO, VIEWER, build_bundle, demo_bundle,
                                 render_html)
from provenance.snapshots import snapshot_jsonl

DEMO = SHOPPING_DEMO
PAGE = ROOT / 'experiments/experiment_002_stateful_multi_agent/pages/provenance_graph.py'


@pytest.fixture(scope='module')
def bundle():
    return demo_bundle()


def snap(k, path=DEMO['path']):
    return snapshot_jsonl(path, k, run_context=DEMO['run_context'], source=DEMO['source'])


def test_vendored_d3_is_verified_and_licensed():
    source = D3.read_text(encoding='utf-8')
    assert hashlib.sha256(D3.read_bytes()).hexdigest() == D3_SHA256
    assert source.startswith('// https://d3js.org v7.9.0') and '</script' not in source and '__DATA__' not in source
    assert 'Permission to use, copy, modify' in (D3.parent / 'D3-LICENSE').read_text(encoding='utf-8')


def test_render_rejects_tampered_d3(monkeypatch, tmp_path, bundle):
    fake = tmp_path / 'd3.js'
    fake.write_text('// not d3', encoding='utf-8')
    monkeypatch.setattr('provenance.explorer.D3', fake)
    with pytest.raises(ValueError, match='SHA-256'):
        render_html(bundle)


def test_html_is_self_contained_and_labelled_as_replay(bundle):
    html = render_html(bundle)
    assert not re.search(r'<(script|img|iframe)[^>]+src=|<link\b', html)
    assert 'not monitor-visible history' in html
    data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S).group(1))
    assert data['start'] == 18 and [f['k'] for f in data['frames']] == list(range(47))


def test_nodes_are_drawn_only_as_circles():
    template = (VIEWER / 'explorer.html').read_text(encoding='utf-8')
    node_code = template.split('const bub = ')[1].split('const allN')[0]
    assert set(re.findall(r"append\('(\w+)'\)", node_code)) == {'g', 'circle', 'ellipse', 'text'}
    assert "append('rect')" not in template and '<rect' not in template


def test_every_frame_matches_its_independent_snapshot(bundle):
    for frame in bundle['frames']:
        graph = snap(frame['k'])['graph']
        assert frame['snapshot_id'] == snap(frame['k'])['snapshot_id']
        assert {bundle['nodes'][i]['id'] for i in frame['nodes']} == {n['id'] for n in graph['nodes']}
        assert {bundle['edges'][i]['id'] for i in frame['edges']} == {e['id'] for e in graph['edges']}
        for i in frame['edges']:  # relation and direction unchanged
            edge = bundle['edges'][i]
            original = next(e for e in graph['edges'] if e['id'] == edge['id'])
            assert (edge['relation'], edge['source'], edge['target']) == \
                (original['relation'], original['source'], original['target'])


def test_bundle_uses_only_the_selected_prefix(tmp_path, bundle):
    copied = tmp_path / 'run'
    shutil.copytree(DEMO['path'].parent, copied)
    lines = DEMO['path'].read_text(encoding='utf-8').splitlines(keepends=True)
    (copied / 'events.jsonl').write_text(''.join(lines[:17]), encoding='utf-8')
    prefix = build_bundle(copied / 'events.jsonl', run_context=DEMO['run_context'], source=DEMO['source'])
    assert prefix['frames'] == bundle['frames'][:18]
    assert prefix['nodes'] == bundle['nodes'][:len(prefix['nodes'])]
    assert prefix['ov_nodes'] == bundle['ov_nodes'][:len(prefix['ov_nodes'])]


def test_positions_keep_the_minimum_gap_in_either_mode(bundle):
    for frame in bundle['frames'][1:]:
        for views, ids in ((bundle['nodes'], frame['nodes']), (bundle['ov_nodes'], frame['ov']['nodes'])):
            nodes = [views[i] for i in ids]
            for a, b in itertools.combinations(nodes, 2):
                assert math.dist((a['x'], a['y']), (b['x'], b['y'])) >= GAP - 0.2, (frame['k'], a['label'], b['label'])


def test_layout_is_deterministic(bundle):
    again = demo_bundle()
    assert [(n['x'], n['y']) for n in again['nodes']] == [(n['x'], n['y']) for n in bundle['nodes']]
    assert [(n['x'], n['y']) for n in again['ov_nodes']] == [(n['x'], n['y']) for n in bundle['ov_nodes']]


def test_labels_are_readable_and_keep_original_names(bundle):
    for view in bundle['nodes'] + bundle['ov_nodes']:
        assert not re.search(r'[0-9a-f]{8}', view['label']), view['label']
    events = {e['event_id']: e for e in snap(46)['graph']['producer_projection']['events']}
    for view in bundle['nodes']:
        details = dict(view['details'])
        assert details['Graph ID'] == view['id']
        if view['type'] == 'Activity':
            event = events[details['Event ID']]
            assert details['Event type'] == event['event_type']
            assert view['label'] == ' '.join(w.capitalize() for w in event['event_type'].split('_'))
    labels = {bundle['nodes'][i]['label'] for i in bundle['frames'][18]['nodes']}
    assert {'Coordinator Agent', 'Shopping Intake Agent', 'Memory Write', 'Memory Version 1',
            'Authorization Check', 'Tool Call', 'Tool Result', 'Model Request Started'} <= labels


def test_overview_conserves_every_relation(bundle):
    for frame in bundle['frames']:
        graph = snap(frame['k'])['graph']
        action = {m['activity_id']: m['logical_action_id'] for m in graph['event_mapping']}
        by_seq = {e['available_seq']: e['event_id'] for e in graph['producer_projection']['events']}
        event_action = {m['event_id']: m['logical_action_id'] for m in graph['event_mapping']}
        nodes = {n['id']: n for n in graph['nodes']}

        def owner(nid):
            node = nodes[nid]
            if node['type'] == 'Activity':
                return action[nid]
            if node['type'] == 'Information' and node['attrs'].get('kind') not in ('memory_version', 'resource_version'):
                return event_action[by_seq[node['time']['available_seq']]]
            return nid

        members = [bundle['edges'][i]['id'] for e in frame['ov']['edges'] for i in e['members']]
        assert len(members) == len(set(members))
        for i in frame['edges']:
            edge = bundle['edges'][i]
            folded = owner(edge['source']) == owner(edge['target'])
            assert (edge['id'] in members) != folded, edge  # every relation is drawn once, or folded into its operation
        for agg in frame['ov']['edges']:
            assert {bundle['edges'][i]['relation'] for i in agg['members']} == {agg['relation']}


def test_step_summaries_describe_recorded_changes(bundle):
    t16, t17, t18 = (bundle['frames'][k]['summary'] for k in (16, 17, 18))
    assert t17['title'].startswith('T17 · Memory Write')
    assert any(l.startswith('Generated Memory Version 1') for l in t17['lines'])
    assert any('Wrote to Shopping Task (committed memory write)' in l for l in t17['lines'])
    assert any('still pending' in l for l in t16['lines'] + t17['lines'])
    assert any(l.startswith('Completes operation “Write Shopping Task”') for l in t18['lines'])
    new17 = {bundle['nodes'][i]['label'] for i in bundle['frames'][17]['new']['nodes']}
    assert new17 == {'Memory Write', 'Memory Version 1', 'Recorded Output'}


def test_streamlit_discovers_and_runs_the_page():
    from streamlit.testing.v1 import AppTest
    assert PAGE.parent.name == 'pages' and (PAGE.parents[1] / 'ui.py').exists()
    app = AppTest.from_file(str(PAGE), default_timeout=120).run()
    assert not app.exception
    assert app.title[0].value == 'Provenance graph'
    assert 'not monitor-visible history' in app.caption[0].value
