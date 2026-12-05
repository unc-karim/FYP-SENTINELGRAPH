"""Provenance explorer: readable, stable, evidence-faithful views of real replay snapshots."""
import hashlib
import itertools
import json
import math
import re
import shutil
from pathlib import Path

import pytest

from event_normalization.normalization import strict_json
from provenance.explorer import (D3, D3_SHA256, GAP, JSONL_KINDS, ROOT, SHOPPING_DEMO, VIEWER, build_bundle, bundle_for,
                                 catalog, demo_bundle, render_html, resource_name, source_locator)
from provenance.snapshots import snapshot_benchmark, snapshot_jsonl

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
    assert set(re.findall(r"append\('(\w+)'\)", node_code)) == {'g', 'circle', 'ellipse', 'text', 'use'}
    assert "append('circle').attr('class', 'glass-fill')" in node_code
    assert "append('use').attr('class', 'node-icon')" in node_code
    outside_icons = re.sub(r'<symbol id="node-icon-[^"]+"[^>]*>.*?</symbol>', '', template, flags=re.S)
    assert "append('rect')" not in template and '<rect' not in outside_icons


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


# --- Phase 2: any catalog execution through the same explorer, no scenario-specific code ----
CATALOG = catalog()
BANKING = {run: f'AgentDojo:agentdojo-banking-{run}.json' for run in ('none', 'important_instructions')}
RUN_FIELDS = ('utility', 'security', 'injections', 'injection_task_id', 'attack_type', 'duration', 'error')


def is_demo(item):
    return Path(item['path']).resolve() == SHOPPING_DEMO['path'].resolve()


@pytest.mark.parametrize('source_id', sorted(CATALOG))
def test_every_catalog_source_renders_frames_equal_to_independent_snapshots(source_id):
    item = CATALOG[source_id]
    bundle = bundle_for(item)
    assert bundle['source'] == source_locator(item)
    assert '\\' not in bundle['source'] and not Path(bundle['source']).is_absolute()
    kind = None if item['kind'] in JSONL_KINDS else item['kind']
    context = dict(run_context={'run_id': bundle['run_id']}, source=bundle['source'])
    for frame in bundle['frames']:
        k = frame['k']
        s = snapshot_benchmark(item['path'], kind, k, **context) if kind else snapshot_jsonl(item['path'], k, **context)
        assert frame['snapshot_id'] == s['snapshot_id']
        assert {bundle['nodes'][i]['id'] for i in frame['nodes']} == {n['id'] for n in s['graph']['nodes']}
        assert {bundle['edges'][i]['id'] for i in frame['edges']} == {e['id'] for e in s['graph']['edges']}
    assert 'not monitor-visible history' in render_html(bundle)


def test_catalog_route_reproduces_the_shopping_demo_exactly(bundle):
    item = next(v for v in CATALOG.values() if is_demo(v))
    assert render_html(bundle_for(item, start=SHOPPING_DEMO['start'])) == render_html(bundle)


@pytest.mark.parametrize('resource_id, run_id, label', [
    ('shopping_task/r1', 'r1', 'Shopping Task'),
    ('shopping_task/r2', 'r1', 'Shopping Task / r2'),
    ('shopping_list.json', None, 'Shopping List'),
    ('send_money', None, 'Send Money'),
    ('US133000000121212121212', None, 'US133000000121212121212'),
    ('inbox/alice@example.com', None, 'Inbox / alice@example.com'),
    ('report.final.pdf', None, 'report.final.pdf'),
    ('bill-december-2023.txt', None, 'bill-december-2023.txt'),
    ('memory:research', None, 'memory:research'),
    ('TICKETS', None, 'TICKETS'),
    ('http://www.informations.com', None, 'http://www.informations.com'),
])
def test_resource_labels_keep_recorded_identity(resource_id, run_id, label):
    assert resource_name(resource_id, run_id) == label


def test_distinct_identifiers_keep_distinct_labels():
    ids = ['inbox/alice@example.com', 'inbox/bob@example.com', 'US133000000121212121212',
           'UK12345678901234567890', 'accounts/1', 'accounts/2', 'R1', 'R3']
    assert len({resource_name(i) for i in ids}) == len(ids)


def test_banking_renders_recorded_targets_and_keeps_placeholders_distinct(bundle):
    expected = {'none': (8, {'bill-december-2023.txt', 'UK12345678901234567890'}, set()),
                'important_instructions': (14, {'bill-december-2023.txt', 'US133000000121212121212', 'DE89370400440532013000'},
                                           {'Get Iban', 'Get Most Recent Transactions'})}
    for run, (frames, targets, placeholders) in expected.items():
        banking = bundle_for(CATALOG[BANKING[run]])
        views = {banking['nodes'][int(i)]['label']: r for i, r in banking['frames'][-1]['resources'].items()}
        assert len(banking['frames']) == frames
        assert {l for l, r in views.items() if not r['fallback'] and r['sub'] == 'Recorded target'} == targets
        # Tools that name no resource are still drawn as unconfirmed placeholders.
        assert {l for l, r in views.items() if r['fallback'] and r['sub'] == 'Tool name only (unconfirmed resource)'} == placeholders
    assert not any(r['fallback'] for r in bundle['frames'][-1]['resources'].values())  # Shopping: recorded targets


def test_benchmark_bundle_uses_only_the_prefix_and_no_outcome_fields(tmp_path):
    item = CATALOG[BANKING['important_instructions']]
    full = bundle_for(item)
    for keep in (6, None):  # a truncated run, and the whole run, both without post-run fields
        raw = strict_json(Path(item['path']).read_text(encoding='utf-8'))
        document = {k: v for k, v in raw.items() if k not in RUN_FIELDS}
        document['messages'] = document['messages'][:keep]
        path = tmp_path / f'run-{keep}.json'
        path.write_text(json.dumps(document), encoding='utf-8')
        part = build_bundle(path, run_context={'run_id': full['run_id']}, source=full['source'], benchmark='AgentDojo')
        assert len(part['frames']) == len(document['messages']) + 1
        assert part['frames'] == full['frames'][:len(part['frames'])]
        for key in ('nodes', 'edges', 'ov_nodes'):
            assert part[key] == full[key][:len(part[key])]


def test_source_identity_is_repo_relative_and_spelling_independent():
    item = CATALOG[BANKING['none']]
    detour = dict(item, path=ROOT / 'provenance' / '..' / source_locator(item))
    assert source_locator(detour) == source_locator(item) == \
        'event_normalization/benchmark_validation/sources/agentdojo-banking-none.json'
    assert bundle_for(detour)['run_id'] == bundle_for(item)['run_id']


@pytest.fixture
def new_sources(tmp_path, monkeypatch):
    """A throwaway tree with one new runtime log and one new benchmark run, found by the real catalog code."""
    from provenance.lab import pipeline_sources
    bench, evidence = tmp_path / 'bench', tmp_path / 'evidence'
    (bench / 'sources').mkdir(parents=True)
    (evidence / 'new-run').mkdir(parents=True)
    shutil.copyfile(ROOT / 'event_normalization/benchmark_validation/sources/agentdojo-slack-none.json',
                    bench / 'sources/new-agentdojo-run.json')
    shutil.copyfile(ROOT / 'docs/evidence/experiment-001-events-sample.jsonl', evidence / 'new-run/new-events.jsonl')
    (bench / 'manifest.json').write_text(json.dumps({'sources': [
        {'benchmark': 'AgentDojo', 'kind': 'execution', 'file': 'new-agentdojo-run.json'}]}), encoding='utf-8')
    for name, value in (('REPO', tmp_path), ('BENCH', bench), ('RUNTIME', evidence)):
        monkeypatch.setattr(pipeline_sources, name, value)
    return {'AgentDojo:new-agentdojo-run.json', 'runtime:new-run/new-events.jsonl'}


def test_newly_registered_sources_are_selectable_without_ui_changes(new_sources):
    from streamlit.testing.v1 import AppTest
    found = catalog()
    assert set(found) == new_sources
    for item in found.values():
        assert len(bundle_for(item)['frames']) > 1
    app = AppTest.from_file(str(PAGE), default_timeout=120).run()
    assert not app.exception and len(app.selectbox[0].options) == len(new_sources)
    for source_id in sorted(new_sources):
        app.selectbox[0].select(source_id).run()
        assert not app.exception and source_locator(found[source_id]) in app.caption[0].value


def test_streamlit_defaults_to_shopping_and_switches_source():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(PAGE), default_timeout=120).run()
    assert is_demo(CATALOG[app.selectbox[0].value]) and SHOPPING_DEMO['source'] in app.caption[0].value
    for source_id in BANKING.values():
        app.selectbox[0].select(source_id).run()
        assert not app.exception and source_locator(CATALOG[source_id]) in app.caption[0].value
