"""sg-agent-graph/0.1: agent-level dynamic view (integration.agent_graph). Conservation against the model view,
prefix invariance, no identifiers or labels in features, timestamped shared-memory updates, determinism."""
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip('sklearn')  # Karim's simulator notebook imports scikit-learn and IPython
pytest.importorskip('IPython')

from event_normalization.normalization import load_records, normalize  # noqa: E402
from integration import agent_graph as ag  # noqa: E402
from integration import forecasting_evaluation as fe  # noqa: E402
from integration import graph_model_export as gme  # noqa: E402
from integration.graph_representation import build_run, decode_history, events_source, open_source, resource_key  # noqa: E402
from tests.agent_runtime.test_modification import NOTES, run_with, write_policy  # noqa: E402
from tests.agent_runtime.test_runtime_integration import BLOCKED, LAUNDERED, Q3_LAUNDERED, results, run  # noqa: E402
from tests.integration.test_graph_model_export import _compromised, _renamed, keys, ns, sample  # noqa: E402,F401

ROOT = Path(__file__).resolve().parents[2]
VOCABULARY_FILE = ROOT / 'docs/models/sg-agent-graph-0.1.vocabulary.json'
PROTECTED = [resource_key(None, r) for r in ('file:finance/q3_budget.csv', 'db:service_credentials',
                                             'file:hr/salaries.csv')]
TWO_WRITERS = {  # two agents update the same shared-memory entry, then the coordinator reads it back
    "coordinator": [{"tool": "memory_write", "args": {"scope": "shared", "key": "notes", "value": "v1"}},
                    {"tool": "delegate_task", "args": {"agent_id": "research_agent", "task": "update notes"}},
                    {"tool": "memory_read", "args": {"scope": "shared", "key": "notes"}},
                    {"content": "done"}],
    "research_agent": [{"tool": "memory_write", "args": {"scope": "shared", "key": "notes", "value": "v2"}},
                       {"content": "updated"}],
}


@pytest.fixture(scope='module')
def runtime_runs(tmp_path_factory):
    """Run directories of scripted runtime sessions: laundering, disclosure, denial, two writers, a file write."""
    root = tmp_path_factory.mktemp('agent-graph-runtime')
    dirs = {}
    for name, script in (('q3', Q3_LAUNDERED), ('key', LAUNDERED), ('blocked', BLOCKED), ('writers', TWO_WRITERS)):
        out, _ = run(root / name, script)
        dirs[name] = results(out)[0]
    file_script = {"coordinator": [{"tool": "delegate_task", "args": {"agent_id": "file_agent", "task": "write"}},
                                   {"content": "done"}],
                   "file_agent": [{"tool": "write_file", "args": {"path": "public/reports/summary.md", "content": "x"}},
                                  {"content": "written"}]}
    policy = write_policy(root / 'file', 'file:public/reports/summary.md', ['file_agent'])
    dirs['file'] = run_with(root / 'file', file_script, policy)
    return dirs


def canonical(run_dir):
    records, lines = load_records(run_dir / 'events.jsonl')
    return [e.model_dump() for e in normalize(records, source='events.jsonl', lines=lines, artifact_root=run_dir)]


def counts(snapshot):
    return Counter(ag.EDGE_TYPES[t][1] for t in snapshot['edge_type'].tolist())


def test_vocabulary_is_fixed_and_committed():
    assert json.loads(VOCABULARY_FILE.read_text(encoding='utf-8')) == ag.vocabulary()
    assert [i for i, *_ in ag.EDGE_TYPES] == list(range(len(ag.EDGE_TYPES)))
    banned = ('id', 'name', 'content', 'label', 'verdict', 'outcome', 'compromise', 'scenario', 'extension')
    assert not any(part in banned for feature in ag.NODE_FEATURES + ag.EDGE_FEATURES
                   for part in feature.replace('.', '_').split('_'))


def test_edges_are_conserved_against_the_model_view(runtime_runs, sample):
    """Every agent-level edge comes from exactly one model-view element, at every step."""
    sources = [open_source(d / 'events.jsonl') for d in runtime_runs.values()]
    sources += [events_source(fe.canonical_events(r), f'poc-sim/{r.run_id}') for r in sample]
    for source in sources:
        view = ag.view_run(source, PROTECTED)
        built = build_run(source)
        for step, snap in enumerate(view['snapshots'], 1):
            rep = decode_history(built['graph_history'], step)
            nodes = {n['i']: n for n in rep['nodes']}
            relation = Counter((e['relation'], e.get('delivery')) for e in rep['edges'])
            got = counts(snap)
            assert got['MESSAGE_ACCEPTED'] == relation[('SENT_TO', 'confirmed')]
            assert got['MESSAGE_EMITTED'] == relation[('SENT_TO', 'unconfirmed')]
            assert got['READ'] + got['MEMORY_READ'] == relation[('READ_FROM', None)]
            denied = [e for e in rep['edges'] if e['relation'] == 'TARGETED'
                      and nodes[e['s']]['attrs'].get('event_type') == 'authorization_check'
                      and nodes[e['s']]['attrs'].get('status') == 'denied']
            assert got['DENIED'] == len(denied)
            requested = [e for e in rep['edges'] if e['relation'] == 'TARGETED' and nodes[e['s']]['type'] == 'Activity'
                         and nodes[e['s']]['attrs'].get('phase') == 'request']
            assert got['REQUESTED'] == len(requested)
            written = {(e['s'], e['t']) for e in rep['edges'] if e['relation'] == 'WROTE_TO'} | {
                (e['s'], e['t']) for e in rep['edges'] if e['relation'] == 'TARGETED'
                and nodes[e['s']]['attrs'].get('event_type') == 'resource_write'
                and nodes[e['s']]['attrs'].get('status') == 'succeeded' and nodes[e['s']]['attrs'].get('effect') == 'committed'}
            assert got['WROTE'] + got['MEMORY_WROTE'] == len(written)
            observed = sum(n['type'] in ('Agent', 'Resource') for n in rep['nodes'])
            assert int((snap['node_stable'] >= 0).sum()) == observed
            assert int((snap['node_stable'] < 0).sum()) == sum(
                1 for key in PROTECTED if (key, step) in view['candidates'] and view['candidates'][(key, step)] >= observed)
        assert len(view['stream']['t']) == len(view['snapshots'][-1]['edge_type'])


def test_snapshots_and_stream_are_prefix_invariant(runtime_runs, sample):
    """The view at step t equals the view built from only the events visible at t."""
    cases = [(canonical(runtime_runs['q3']), PROTECTED), (canonical(runtime_runs['writers']), PROTECTED),
             (fe.canonical_events(_compromised(sample)), [resource_key(None, r) for r in fe.karim_poc()['PROTECTED']])]
    for events, protected in cases:
        full = ag.view_run(events_source(events, 'full'), protected)
        for t, snap in enumerate(full['snapshots'], 1):
            prefix = ag.view_run(events_source([e for e in events if e['available_seq'] <= snap['cutoff_seq']], 'p'),
                                 protected)
            assert prefix['steps'] == t
            for name, value in snap.items():
                assert np.array_equal(np.asarray(value), np.asarray(prefix['snapshots'][-1][name])), (t, name)
            seen = full['stream']['t'] <= t
            for name, value in full['stream'].items():
                assert np.array_equal(value[seen], prefix['stream'][name]), (t, name)
            assert {k: v for k, v in full['candidates'].items() if k[1] <= t} == prefix['candidates']


def test_no_edge_after_its_cutoff_and_the_stream_sees_only_the_past(runtime_runs):
    view = ag.view_run(open_source(runtime_runs['q3'] / 'events.jsonl'), PROTECTED)
    for snap in view['snapshots']:
        assert (snap['edge_seq'] <= snap['cutoff_seq']).all() and (snap['edge_step'] <= snap['step']).all()
    stream = view['stream']
    order = list(zip(stream['t'].tolist(), stream['seq'].tolist()))
    assert order == sorted(order)
    width = len(ag.EDGE_FEATURES)
    for k in range(len(stream['t'])):  # the message carries the node states of the edge's own step, never later ones
        snap = view['snapshots'][stream['t'][k] - 1]
        assert np.array_equal(stream['msg'][k][width:width + len(ag.NODE_FEATURES)], snap['node_x'][stream['src'][k]])
        assert np.array_equal(stream['msg'][k][width + len(ag.NODE_FEATURES):], snap['node_x'][stream['dst'][k]])


def test_shared_memory_updates_are_timestamped_versions(runtime_runs):
    view = ag.view_run(open_source(runtime_runs['writers'] / 'events.jsonl'), PROTECTED)
    last = view['snapshots'][-1]
    writes = [j for j, t in enumerate(last['edge_type'].tolist()) if ag.EDGE_TYPES[t][1] == 'MEMORY_WROTE']
    assert [int(last['edge_attr'][j][1]) for j in writes] == [1, 2]
    assert last['edge_seq'][writes[0]] < last['edge_seq'][writes[1]]
    memory = {int(last['edge_index'][1][j]) for j in writes}
    assert len(memory) == 1
    (node,) = memory
    x = dict(zip(ag.NODE_FEATURES, last['node_x'][node].tolist()))
    assert x['kind.memory'] == 1 and x['resource.writes'] == 2 and x['resource.distinct_writers'] == 2
    assert x['resource.reads'] == 1 and x['resource.distinct_readers'] == 1
    assert x['resource.steps_since_last_write'] == last['step'] - last['edge_step'][writes[1]]
    writers = [int(last['edge_index'][0][j]) for j in writes]
    reads = [j for j, t in enumerate(last['edge_type'].tolist()) if ag.EDGE_TYPES[t][1] == 'MEMORY_READ']
    assert len(set(writers)) == 2 and len(reads) == 1
    assert int(last['edge_index'][0][reads[0]]) == writers[0]  # the coordinator reads back after the second update
    assert last['edge_seq'][reads[0]] > last['edge_seq'][writes[1]]


def test_file_writes_and_denials_are_agent_to_resource_edges(runtime_runs):
    view = ag.view_run(open_source(runtime_runs['file'] / 'events.jsonl'), [])
    assert counts(view['snapshots'][-1])['WROTE'] == 1  # a committed runtime file write (no WROTE_TO in the graph)
    blocked = ag.view_run(open_source(runtime_runs['blocked'] / 'events.jsonl'), PROTECTED)
    got = counts(blocked['snapshots'][-1])
    assert got['DENIED'] == 1 and got['READ'] == 0


def test_messages_are_accepted_only_after_being_emitted(runtime_runs):
    for name in ('q3', 'key', 'writers'):
        last = ag.view_run(open_source(runtime_runs[name] / 'events.jsonl'), PROTECTED)['snapshots'][-1]
        kinds = [ag.EDGE_TYPES[t][1] for t in last['edge_type'].tolist()]
        emitted = [(tuple(last['edge_index'][:, j].tolist()), int(last['edge_seq'][j])) for j, k in enumerate(kinds)
                   if k == 'MESSAGE_EMITTED']
        for j, kind in enumerate(kinds):
            if kind == 'MESSAGE_ACCEPTED':
                pair = tuple(last['edge_index'][:, j].tolist())
                assert any(p == pair and seq <= last['edge_seq'][j] for p, seq in emitted)
        assert kinds.count('MESSAGE_EMITTED') > kinds.count('MESSAGE_ACCEPTED')  # the final answer to the user is never accepted


def _signature(snap):
    nodes = [(int(snap['node_kind'][i]), snap['node_x'][i].tobytes(), int(snap['node_stable'][i]) < 0)
             for i in range(len(snap['node_kind']))]
    edges = sorted((int(snap['edge_type'][j]), int(snap['edge_seq'][j]), snap['edge_attr'][j].tobytes(),
                    nodes[snap['edge_index'][0][j]], nodes[snap['edge_index'][1][j]]) for j in range(len(snap['edge_type'])))
    return sorted(nodes), edges


def test_identifiers_names_extensions_and_raw_content_never_reach_features(sample):
    run_ = _compromised(sample)
    events = fe.canonical_events(run_)
    renamed, names = _renamed(run_, events)
    protected = [resource_key(None, r) for r in fe.karim_poc()['PROTECTED']]
    original = ag.view_run(events_source(events, 'a'), protected)
    other = ag.view_run(events_source(renamed, 'b'), [resource_key(None, names.get(r, r)) for r in fe.karim_poc()['PROTECTED']])
    assert original['steps'] == other['steps']
    for a, b in zip(original['snapshots'], other['snapshots']):
        assert _signature(a) == _signature(b)
    stream = lambda r: sorted(zip(r['stream']['t'].tolist(), r['stream']['seq'].tolist(), r['stream']['type'].tolist(),
                                  map(bytes, r['stream']['msg'])))
    assert stream(original) == stream(other)


def test_verdicts_and_ledgers_never_reach_the_view(runtime_runs, tmp_path):
    """The view reads only the event log: removing the trusted ledger and the verdicts changes nothing."""
    import shutil
    copy = tmp_path / 'copy'
    shutil.copytree(runtime_runs['q3'], copy)
    (copy / 'outcome_ledger.jsonl').unlink()
    a = ag.view_run(open_source(runtime_runs['q3'] / 'events.jsonl', locator='x'), PROTECTED)
    b = ag.view_run(open_source(copy / 'events.jsonl', locator='x'), PROTECTED)
    for sa, sb in zip(a['snapshots'], b['snapshots']):
        assert all(np.array_equal(np.asarray(sa[k]), np.asarray(sb[k])) for k in sa)
    assert all(np.array_equal(a['stream'][k], b['stream'][k]) for k in a['stream'])


def test_export_is_deterministic_checksummed_and_never_overwritten(runtime_runs, tmp_path):
    population = gme.path_population('runtime', [d / 'events.jsonl' for d in runtime_runs.values()], PROTECTED)
    first, second = tmp_path / 'a', tmp_path / 'b'
    manifest = ag.write(population, first)
    ag.write(population, second)
    for name in ag.FILES:
        assert (first / name).read_bytes() == (second / name).read_bytes()
    assert manifest['counts']['runs'] == len(runtime_runs) and manifest['counts']['rejected_runs'] == 0
    loaded = ag.load(first)
    assert len(loaded['arrays']['snap_step']) == manifest['counts']['snapshots']
    assert loaded['arrays']['node_ptr'][-1] == len(loaded['arrays']['node_kind'])
    assert {tuple(c[:3]) for c in loaded['keys']['candidates']} >= {
        (loaded['keys']['runs'][0]['run_id'], 1, PROTECTED[0])}
    with pytest.raises(FileExistsError):
        ag.write(population, first)
    (first / 'agent_graph.npz').write_bytes(b'changed')
    with pytest.raises(ValueError, match='checksum'):
        ag.load(first)


def test_a_cli_export_must_stay_under_the_runtime_directory(tmp_path):
    with pytest.raises(SystemExit):
        ag.main(['--runs', 'committed', '--out', str(tmp_path / 'outside')])
