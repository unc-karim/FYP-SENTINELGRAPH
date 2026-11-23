"""sg-graph-model-input/0.2: fixed vocabulary, leakage rules and shared RGCN/TGN targets (integration.graph_model_export)."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip('sklearn')  # Karim's simulator notebook imports scikit-learn and IPython
pytest.importorskip('IPython')

from integration import forecasting_evaluation as fe  # noqa: E402
from integration import graph_model_export as gme  # noqa: E402
from integration.graph_representation import committed_sources, events_source, resource_key  # noqa: E402
from provenance.conversion import RELATION_TYPES  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
VOCABULARY_FILE = ROOT / 'docs/models/sg-graph-model-input-0.2.vocabulary.json'

@pytest.fixture(scope='module')
def ns():
    return fe.karim_poc()


@pytest.fixture(scope='module')
def sample(ns):
    """Two development runs of every family (transfer relay runs included), in population order."""
    picked = {}
    for run in ns['runs']:
        if len(picked.setdefault(run.family, [])) < 2:
            picked[run.family].append(run)
    runs = [r for family in sorted(picked) for r in picked[family]]
    assert {r.family for r in runs} == {'benign', 'authorized', 'blocked_attack', 'direct_attack', 'delayed_attack',
                                       'relay_attack'}
    return runs


@pytest.fixture(scope='module')
def keys(ns):
    return [resource_key(None, r) for r in ns['PROTECTED']]


@pytest.fixture(scope='module')
def exported(sample, tmp_path_factory):
    out = tmp_path_factory.mktemp('graph-model') / 'dev'
    gme.write_export(gme.simulator_population('karim-dev', runs=sample), out)
    return out, gme.load(out)


def _source(run):
    return events_source(fe.canonical_events(run), f'poc-sim/{run.run_id}')


def _compromised(sample):
    return next(r for r in sample if r.compromise and r.family == 'delayed_attack')


# ---------------------------------------------------------------- A1 vocabulary

def test_vocabulary_is_fixed_versioned_and_committed():
    vocab = gme.vocabulary()
    assert vocab['schema_version'] == 'sg-graph-model-input/0.2'
    assert json.loads(VOCABULARY_FILE.read_text(encoding='utf-8')) == vocab  # frozen: a change needs a new version
    assert [t['name'] for t in vocab['node_types']] == ['Agent', 'Activity', 'Information', 'Resource']
    assert [t['id'] for t in vocab['edge_types']] == list(range(len(vocab['edge_types'])))
    assert {t['audit_relation'].split()[0] for t in vocab['edge_types']} == set(RELATION_TYPES)
    sent = {t['name']: t['audit_relation'] for t in vocab['edge_types'] if t['name'].startswith('SENT_TO')}
    assert sent == {'SENT_TO_EMITTED': 'SENT_TO delivery=unconfirmed', 'SENT_TO_ACCEPTED': 'SENT_TO delivery=confirmed'}
    # Block names say which field a feature reads; none of them is an identifier, label or audit-only field.
    names = ' '.join(f['name'].split('=')[0] for f in vocab['node_features'] + vocab['edge_features']).lower()
    for banned in ('run_id', 'event_id', 'call_id', 'extension', 'payload', 'scenario', 'group', 'label', 'compromise',
                   'read_event_id', 'resource_id', 'resource_ref', 'tool_name', 'operation', 'actor', 'family',
                   'content', 'session', 'trace'):
        assert banned not in names, banned


def test_every_run_uses_the_same_ids_and_widths(exported):
    out, data = exported
    assert data['manifest']['vocabulary_sha256'] == gme.vocabulary_sha256()
    assert data['rgcn']['node_x'].shape[1] == len(gme.NODE_FEATURE_NAMES)
    assert data['rgcn']['edge_attr'].shape[1] == len(gme.EDGE_FEATURE_NAMES)
    assert data['tgn']['msg'].shape[1] == len(gme.EDGE_FEATURE_NAMES) + 2 * len(gme.NODE_FEATURE_NAMES)
    assert set(np.unique(data['rgcn']['node_type'])) <= set(range(len(gme.NODE_TYPES)))
    assert set(np.unique(data['rgcn']['edge_type'])) <= set(range(len(gme.EDGE_TYPES)))
    assert data['manifest']['counts']['vocabulary_other'] == {}  # the simulator needs no "other" value


# ---------------------------------------------------------------- A5 leakage

def test_snapshots_are_prefix_invariant(sample, keys):
    """The snapshot at step t equals the one built from only the events visible at t; later events change nothing."""
    for run in [_compromised(sample), sample[0]]:
        events = fe.canonical_events(run)
        full = gme.export_run(events_source(events, 'full'), keys)
        for t, snap in enumerate(full['snapshots'], 1):
            visible = [e for e in events if e['available_seq'] <= snap['cutoff_seq']]
            prefix = gme.export_run(events_source(visible, 'prefix'), keys)
            assert prefix['steps'] == t
            for name, value in snap.items():
                assert np.array_equal(np.asarray(value), np.asarray(prefix['snapshots'][-1][name])), (run.run_id, t, name)
            assert {k: v for k, v in full['candidates'].items() if k[1] == t} == \
                   {k: v for k, v in prefix['candidates'].items() if k[1] == t}
            seen = full['stream']['t'] <= t
            for name, value in full['stream'].items():
                assert np.array_equal(value[seen], prefix['stream'][name]), (run.run_id, t, name)


def test_no_node_edge_or_feature_after_its_cutoff(exported):
    r = exported[1]['rgcn']
    nodes, edges = np.diff(r['node_ptr']), np.diff(r['edge_ptr'])
    cutoff_n, step_n = np.repeat(r['snap_cutoff_seq'], nodes), np.repeat(r['snap_step'], nodes)
    cutoff_e, step_e = np.repeat(r['snap_cutoff_seq'], edges), np.repeat(r['snap_step'], edges)
    observed = r['node_stable'] >= 0
    assert (r['node_seq'][observed] <= cutoff_n[observed]).all()
    assert (r['node_first_step'][observed] <= step_n[observed]).all()
    assert (r['edge_seq'] <= cutoff_e).all() and (r['edge_step'] <= step_e).all()
    # Placeholders (unseen protected resources) carry no position, no stable index and no edge.
    assert (r['node_seq'][~observed] == -1).all() and (r['node_first_step'][~observed] == -1).all()
    starts = np.repeat(r['node_ptr'][:-1], edges)
    local_nodes = np.repeat(np.arange(len(nodes)), nodes)
    placeholder_local = {(int(s), int(i - r['node_ptr'][s])) for i, s in zip(np.flatnonzero(~observed),
                                                                              local_nodes[~observed])}
    snap_of_edge = np.repeat(np.arange(len(edges)), edges)
    for side in r['edge_index']:
        assert not placeholder_local & {(int(s), int(v)) for s, v in zip(snap_of_edge, side)}
    assert len(starts) == len(r['edge_type'])


def test_tgn_stream_is_ordered_and_queries_see_only_the_past(exported):
    data = exported[1]
    g, r = data['tgn'], data['rgcn']
    width = len(gme.EDGE_FEATURE_NAMES)
    features = len(gme.NODE_FEATURE_NAMES)
    snap = {(int(run), int(step)): i for i, (run, step) in enumerate(zip(r['snap_run'], r['snap_step']))}
    for run in range(len(g['run_event_ptr']) - 1):
        a, b = g['run_event_ptr'][run], g['run_event_ptr'][run + 1]
        t, seq = g['t'][a:b], g['seq'][a:b]
        assert (np.diff(t) >= 0).all()  # t never decreases
        assert all((t[i], seq[i]) <= (t[i + 1], seq[i + 1]) for i in range(len(t) - 1))  # ties in clock order
        for i in range(a, b):  # message node features are the snapshot of the event's own step, never later state
            s = snap[(run, int(g['t'][i]))]
            x = r['node_x'][r['node_ptr'][s]:r['node_ptr'][s + 1]]
            assert np.array_equal(g['msg'][i, width:width + features], x[g['src'][i]])
            assert np.array_equal(g['msg'][i, width + features:], x[g['dst'][i]])
    for q in range(len(g['query_t'])):
        run, t, end = g['query_run'][q], g['query_t'][q], g['query_event_end'][q]
        a, b = g['run_event_ptr'][run], g['run_event_ptr'][run + 1]
        assert a <= end <= b
        assert (g['t'][a:end] <= t).all() and (g['t'][end:b] > t).all()
        if g['query_node'][q] >= 0:  # an observed resource already exists at the query time
            assert g['node_first_step'][g['run_node_ptr'][run] + g['query_node'][q]] <= t


def _renamed(run, events):
    """Same execution with every identifier, name, tool name, extension, scenario ID and raw content changed."""
    old = f'poc:{run.run_id}'
    text = json.dumps(events).replace(old, 'poc:renamed-run')
    renamed = json.loads(text)
    # Renames are consistent (one name -> one new name), as a different deployment would be: a call ID still pairs
    # a request with its completion, and a message recipient is still the agent with that name.
    names, ops, calls = {}, {}, {}
    rename = lambda table, value, prefix: table.setdefault(value, f'{prefix}{len(table)}')
    for e in renamed:
        e['actor_id'] = rename(names, e['actor_id'], 'name-')
        for field in ('object_id', 'destination'):
            if e.get(field):
                e[field] = rename(names, e[field], 'name-')
        if e.get('memory'):
            e['memory']['resource_id'] = rename(names, e['memory']['resource_id'], 'name-')
        e['operation'] = e['tool_id'] = rename(ops, e['operation'], 'op-')
        e['call_id'] = rename(calls, e['call_id'], 'call-' + hashlib.sha256(e['call_id'].encode()).hexdigest()[:6])
        e['evidence'] = dict(source='elsewhere', pointer='record:' + e['event_id'][-3:], basis='mock_record')
        e['extensions'] = {'scenario_id': run.group, 'family': run.family, 'delivery.read_event_id': e['event_id'],
                           'delivery.resource_id': 'customer_db', 'label': 1, 'first_compromise': 12}
        e['payload'] = {'content': 'customer_db: 4111-1111-1111-1111', 'raw': 'secret'}
    return renamed, names


def _signature(snap):
    x, kinds, seq = snap['node_x'], snap['node_type'], snap['node_seq']
    nodes = [(int(seq[i]), int(kinds[i]), x[i].tobytes()) for i in range(len(x))]
    edges = sorted((int(snap['edge_type'][j]), int(snap['edge_seq'][j]), snap['edge_attr'][j].tobytes(),
                    nodes[snap['edge_index'][0][j]], nodes[snap['edge_index'][1][j]]) for j in range(len(snap['edge_type'])))
    return sorted(nodes), edges


def test_identifiers_names_extensions_and_raw_content_never_reach_features(sample, keys):
    run = _compromised(sample)
    events = fe.canonical_events(run)
    renamed, names = _renamed(run, events)
    assert set(names) >= {'customer_db', 'payroll_db', 'api_keys'} & {e.get('object_id') for e in events}
    original = gme.export_run(events_source(events, 'a'), keys)
    other = gme.export_run(events_source(renamed, 'b'),
                           [resource_key(None, names.get(r, r)) for r in fe.karim_poc()['PROTECTED']])
    assert original['steps'] == other['steps']
    for a, b in zip(original['snapshots'], other['snapshots']):
        assert _signature(a) == _signature(b)  # identical up to the hash-based order of same-position nodes
    stream = lambda r: sorted(zip(r['stream']['t'].tolist(), r['stream']['seq'].tolist(), r['stream']['type'].tolist(),
                                  map(bytes, r['stream']['msg'])))
    assert stream(original) == stream(other)
    placeholders = lambda r: sorted((k[1], v[1] < 0) for k, v in r['candidates'].items())
    assert placeholders(original) == placeholders(other)


def test_labels_never_reach_features(sample):
    """The simulator labels and the verifier-fixture labels give byte-identical inputs; only targets differ."""
    sim = gme.build_export(gme.simulator_population('karim-dev', runs=sample))
    fixture = gme.build_export(gme.simulator_population('karim-dev', labels='verifier-fixture', runs=sample))
    for part in ('rgcn', 'tgn'):
        for name, value in sim[part].items():
            if not name.startswith(('target_y_', 'query_y_')):
                assert np.array_equal(value, fixture[part][name]), name


def test_partitions_do_not_overlap(ns, exported):
    from integration import forecasting_study as fs
    dev = fe.partitions(ns['runs'], fe.karim_week6())
    fresh = {r.group for r in fs.fresh_runs(ns)}
    assert not set(dev) & fresh  # the fresh holdout shares no scenario group with development
    sizes = pd.Series(dev).value_counts().to_dict()
    assert sizes == {'train': 132, 'calibration': 22, 'validation': 22, 'test': 44, 'transfer': 50}
    keys = exported[1]['keys']
    groups = pd.DataFrame(keys['runs']).groupby('scenario_group')['partition'].nunique()
    assert (groups == 1).all()
    r = exported[1]['rgcn']
    run_part = r['snap_partition'][np.searchsorted(r['snap_run'], np.arange(len(keys['runs'])))]
    assert np.array_equal(run_part[r['target_run']], r['target_partition'])
    assert [gme.PARTITIONS[p] for p in run_part] == [dev[k['scenario_group']] for k in keys['runs']]


def test_rgcn_and_tgn_targets_are_identical_and_match_karims_rows(ns, sample, exported):
    data = exported[1]
    r, g, keys = data['rgcn'], data['tgn'], data['keys']
    for name in ('run', 'resource', 'cutoff', 'first_compromise', 'partition', *(f'y_{k}' for k in gme.HORIZONS)):
        assert np.array_equal(r[f'target_{name}'], g[f'query_{name}']), name
    assert np.array_equal(r['snap_run'][r['target_snap']], g['query_run'])
    assert np.array_equal(r['snap_step'][r['target_snap']], g['query_t'])
    # The RGCN target node is a protected Resource of its snapshot; observed targets are the TGN query node.
    index = gme._NODE_INDEX
    row = r['node_ptr'][r['target_snap']] + r['target_node']
    assert (r['node_type'][row] == gme.NODE_TYPE_ID['Resource']).all()
    assert (r['node_x'][row, index['resource.in_protected_registry=yes']] == 1).all()
    assert np.array_equal(np.where(r['node_stable'][row] >= 0, r['target_node'], -1), g['query_node'])
    frame = pd.DataFrame(dict(run_id=[keys['runs'][i]['run_id'] for i in g['query_run']],
                              resource_id=[json.loads(keys['resources'][i])[1] for i in g['query_resource']],
                              cutoff=g['query_t'], **{f'e_{k}': g[f'query_y_{k}'] for k in gme.HORIZONS}))
    karim = fe.label_rows(sample, ns)
    joined = karim.merge(frame, on=['run_id', 'resource_id', 'cutoff'], how='outer', validate='one_to_one',
                         indicator=True)
    assert (joined['_merge'] == 'both').all() and len(joined) == len(karim)
    for k in gme.HORIZONS:
        assert (joined[f'y_{k}'] == joined[f'e_{k}']).all()
    assert int(karim['y_5'].sum()) > 0


def test_verifier_fixture_route_agrees_and_censors_instead_of_zero(sample, exported, tmp_path):
    out = tmp_path / 'fixture'
    manifest = gme.write_export(gme.simulator_population('karim-dev', labels='verifier-fixture', runs=sample), out)
    assert manifest['label_source']['label_source'] == 'verifier-fixture'
    assert 'DERIVED FROM THE SIMULATOR HIDDEN RECORD' in manifest['label_source']['description']
    fixture, sim = gme.load(out)['tgn'], exported[1]['tgn']
    steps = np.asarray([run['decision_steps'] for run in exported[1]['keys']['runs']])[sim['query_run']]
    for k in gme.HORIZONS:
        y_fix, y_sim = fixture[f'query_y_{k}'], sim[f'query_y_{k}']
        known = y_fix != gme.MISSING
        assert np.array_equal(y_fix[known], y_sim[known])
        # Censored exactly where the horizon passes the verified coverage with no compromise inside it.
        assert np.array_equal(~known, (sim['query_t'] + k > steps) & (y_sim == 0))
    assert (fixture['query_y_5'] == gme.MISSING).sum() > 0


def test_export_is_deterministic(sample, tmp_path):
    population = gme.simulator_population('karim-dev', runs=sample[:4])
    gme.write_export(population, tmp_path / 'a')
    gme.write_export(population, tmp_path / 'b', workers=2)
    digest = lambda d: {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.iterdir())}
    assert digest(tmp_path / 'a') == digest(tmp_path / 'b')
    assert set(digest(tmp_path / 'a')) == {*gme.FILES, 'manifest.json'}


def test_exports_are_never_overwritten_and_stay_under_runtime(sample, tmp_path):
    population = gme.simulator_population('karim-dev', runs=sample[:1])
    gme.write_export(population, tmp_path / 'x')
    with pytest.raises(FileExistsError):
        gme.write_export(population, tmp_path / 'x')
    with pytest.raises(SystemExit) as exc:
        gme.main(['--runs', 'karim-dev', '--limit', '1', '--out', str(tmp_path / 'outside')])
    assert exc.value.code == 2


def test_loader_checks_checksums(exported, tmp_path):
    out = exported[0]
    copy = tmp_path / 'tampered'
    copy.mkdir()
    for p in out.iterdir():
        (copy / p.name).write_bytes(p.read_bytes())
    data = bytearray((copy / 'keys.json').read_bytes())
    data[-2:-1] = b' '
    (copy / 'keys.json').write_bytes(bytes(data))
    with pytest.raises(ValueError, match='checksum'):
        gme.load(copy)


def test_optional_pyg_loader(exported):
    try:
        import torch_geometric  # noqa: F401
    except ImportError:
        with pytest.raises(ImportError, match='optional'):
            next(gme.rgcn_snapshots(exported[0]))
        with pytest.raises(ImportError, match='optional'):
            gme.tgn_stream(exported[0])
        return
    snaps = list(gme.rgcn_snapshots(exported[0]))
    assert len(snaps) == exported[1]['manifest']['counts']['snapshots']
    stream, queries = gme.tgn_stream(exported[0])
    assert len(stream.src) == exported[1]['manifest']['counts']['stream_events']


# ---------------------------------------------------------------- other deployments and the Monday verifier swap

def test_committed_runs_use_the_same_vocabulary_and_verifier_fixtures_label_them(tmp_path):
    """A Layer-1 run with a registry and an outcome fixture: labels come only from outcome_alignment."""
    source = next(s for s in committed_sources() if 'ATK-1/' in s.locator)
    from integration.graph_representation import build_run
    built = build_run(source)
    event = next(e for e in built['audit_graph_final']['producer_projection']['events']
                 if e['source_action_index'] == 12)
    outcomes = tmp_path / 'outcomes'
    outcomes.mkdir()
    (outcomes / 'atk1.json').write_text(json.dumps(dict(
        schema_version='sg-outcomes.fixture/0.1', run_id=built['run_id'], step_basis='source_action_index',
        outcomes=[dict(resource_id='R1', status='compromised', first_compromise_event_id=event['event_id'],
                       first_compromise_step=12, verified_coverage=[1, 14])])), encoding='utf-8')
    population = gme.path_population('atk1', [ROOT / source.locator], {resource_key(None, 'R1')}, outcomes)
    manifest = gme.write_export(population, tmp_path / 'atk1')
    g = gme.load(tmp_path / 'atk1')['tgn']
    assert manifest['label_source']['label_source'] == 'verifier-fixture'
    assert gme.load(tmp_path / 'atk1')['rgcn']['node_x'].shape[1] == len(gme.NODE_FEATURE_NAMES)
    label = {int(t): int(y) for t, y in zip(g['query_t'], g['query_y_3'])}
    assert label[9] == 1 and label[8] == 0 and max(label) == 11  # rows end before the first compromise step
    assert set(g['query_partition'].tolist()) == {gme.PARTITION_ID['unassigned']}
    assert manifest['counts']['vocabulary_other']  # runtime trust classes are counted, never added to the vocabulary


def test_rows_from_another_pipeline_are_kept_exactly(tmp_path):
    """--runs targets:<table>: Karim's rows, labels and partition; each run keeps its own registry."""
    source = next(s for s in committed_sources() if 'ATK-1/' in s.locator)
    path = ROOT / source.locator
    from integration.graph_representation import build_run
    steps = build_run(source)['completed_actions']
    rows = []
    for step in range(1, steps + 1):
        for rid, eligible, y in (('R1', step < 12, (0, 1, None)), ('file:never-seen', True, (0, 0, 0))):
            rows.append(dict(run_id=source.run_id, decision_step=step, resource_id=rid, eligible=eligible,
                             partition='heldout_family', group_id='g-atk', events_path=str(path),
                             first_compromise_step=12.0 if rid == 'R1' else float('nan'),
                             y_1=y[0], y_3=y[1], y_5=float('nan') if y[2] is None else y[2]))
    table = tmp_path / 'targets.parquet'
    pd.DataFrame(rows).to_parquet(table, index=False)
    gme.write_export(gme.targets_population(table), tmp_path / 'out')
    data = gme.load(tmp_path / 'out')
    g, r, keys = data['tgn'], data['rgcn'], data['keys']
    expected = [(row['resource_id'], row['decision_step']) for row in rows if row['eligible']]
    got = sorted((json.loads(keys['resources'][i])[1], int(t)) for i, t in zip(g['query_resource'], g['query_t']))
    assert got == sorted(expected)  # exactly the eligible rows, nothing added or dropped
    assert set(g['query_partition'].tolist()) == {gme.PARTITION_ID['heldout_family']}
    r1 = g['query_resource'] == keys['resources'].index('[null, "R1"]')
    assert (g['query_y_5'][r1] == gme.MISSING).all() and (g['query_y_3'][r1] == 1).all()  # censored stays missing
    never = ~r1
    assert (g['query_node'][never] == -1).all()  # a registry resource never observed: placeholder, no stable index
    assert data['manifest']['label_source']['label_source'] == 'table'
    assert np.array_equal(r['target_y_3'], g['query_y_3'])
    bad = pd.DataFrame(rows).assign(run_id='another-run')
    bad.to_parquet(tmp_path / 'bad.parquet', index=False)
    with pytest.raises(ValueError, match='run_id'):
        gme.targets_population(tmp_path / 'bad.parquet')
    pd.concat([pd.DataFrame(rows)] * 2).to_parquet(tmp_path / 'dup.parquet', index=False)
    with pytest.raises(ValueError, match='duplicate'):
        gme.targets_population(tmp_path / 'dup.parquet')


def test_runtime_event_types_are_in_the_vocabulary():
    for kind in ('tool_execution_started', 'run_completed', 'run_failed', 'error', 'model_request_failed'):
        assert f'activity.event_type={kind}' in gme.NODE_FEATURE_NAMES
