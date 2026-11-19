"""M5: offline observation-prefix snapshots.

Evidence is read only; tamper tests work on copies under pytest's ignored tmp_path.
"""
import copy
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.normalization import load_records, strict_json
from integration.normalization_pipeline import run_pipeline
from provenance.conversion import build_audit_graph, dumps
from provenance.snapshots import MODE, SNAPSHOT_SCHEMA, snapshot_benchmark, snapshot_jsonl
from test_conversion import ROOT, RUNTIME_STREAMS, SHOPPING

LAYER1 = sorted((ROOT / 'provenance/canonical_validation/inputs').glob('*/trace.jsonl'))
BENCHMARKS = sorted((ROOT / 'event_normalization/benchmark_validation/sources').glob('agent*.json'))
# SENT_TO implemented since m5/1 (D9).
IMPLEMENTED = {'ACTED_BY', 'USED', 'GENERATED', 'READ_FROM', 'WROTE_TO', 'TARGETED', 'HAS_VERSION', 'SENT_TO'}


def rel(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()


def context(path):
    first = load_records(path)[0][0]
    return {'run_id': first.get('run_id') or first.get('episode_id')}


def snap(path, k, source=None):
    return snapshot_jsonl(path, k, run_context=context(path), source=source or rel(path))


def bench(path, k):
    name = 'AgentDojo' if 'agentdojo' in path.name else 'AgentLeak'
    run_id = benchmark_events(strict_json(path.read_text(encoding='utf-8')), name, rel(path), 1)[0].run_id
    return snapshot_benchmark(path, name, k, run_context={'run_id': run_id}, source=rel(path))


def size(path):
    return len(load_records(path)[0])


def event_at(snapshot, seq):
    return next(e for e in snapshot['graph']['producer_projection']['events'] if e['available_seq'] == seq)


def edges(snapshot, relation, **match):
    return [e for e in snapshot['graph']['edges'] if e['relation'] == relation and all(e[k] == v for k, v in match.items())]


def activity(snapshot, event_id):
    return next(m['activity_id'] for m in snapshot['graph']['event_mapping'] if m['event_id'] == event_id)


def action_of(snapshot, event_id):
    return next(a for a in snapshot['graph']['actions'] if event_id in a['event_ids'])


def copy_run(path, tmp_path):
    target = tmp_path / 'run'
    shutil.copytree(path.parent, target)
    return target / path.name


# --- 1-5: cutoff boundaries and validation ----------------------------------------

def test_empty_snapshot_keeps_explicit_run_context():
    s = snap(SHOPPING, 0)
    assert s['schema_version'] == SNAPSHOT_SCHEMA and s['mode'] == MODE
    assert s['live_monitoring_history'] is False and s['forecasting_ready'] is False
    assert s['run_context'] == context(SHOPPING) == s['graph']['run_context']
    assert s['cutoff'] == dict(kind='available_seq', requested=0, selected_available_seq=0, selected_events=0)
    assert s['graph']['nodes'] == [] and s['graph']['edges'] == [] and s['memory']['versions'] == []
    assert s['coverage']['observed_timing_complete'] is False


def test_first_observation_only():
    s = snap(SHOPPING, 1)
    assert s['cutoff']['selected_events'] == 1 and s['cutoff']['selected_available_seq'] == 1
    assert [m['event_id'] for m in s['graph']['event_mapping']] == [event_at(s, 1)['event_id']]


@pytest.mark.parametrize('k', [15, 16, 17, 18, 30, 36, 37])
def test_intermediate_cutoff_selects_exact_prefix(k):
    s = snap(SHOPPING, k)
    seqs = sorted(e['available_seq'] for e in s['graph']['producer_projection']['events'])
    assert seqs == list(range(1, k + 1))
    assert s['counts']['nodes'] == len(s['graph']['nodes']) and s['counts']['edges'] == len(s['graph']['edges'])


def test_complete_run_and_beyond_end_cutoffs():
    n = size(SHOPPING)
    full, beyond = snap(SHOPPING, n), snap(SHOPPING, n + 50)
    assert full['cutoff']['selected_events'] == n == beyond['cutoff']['selected_available_seq']
    assert full['graph']['nodes'] == beyond['graph']['nodes'] and full['graph']['edges'] == beyond['graph']['edges']


@pytest.mark.parametrize('cutoff', [None, -1, 1.0, True, '3'])
def test_invalid_cutoffs_rejected(cutoff):
    with pytest.raises(ValueError, match='cutoff'):
        snap(SHOPPING, cutoff)
    with pytest.raises(ValueError, match='cutoff'):
        bench(BENCHMARKS[0], cutoff)


def test_run_context_must_match_selected_events():
    with pytest.raises(ValueError, match='run_id'):
        snapshot_jsonl(SHOPPING, 5, run_context={'run_id': 'other'}, source=rel(SHOPPING))
    with pytest.raises(ValueError, match='run_context'):
        snapshot_jsonl(SHOPPING, 0, run_context={}, source=rel(SHOPPING))


# --- shopping execution: 15, 16, 17, 18, 30, 36, 37 --------------------------------

def test_shopping_pending_request_then_nested_commit_then_completion():
    s15, s16, s17, s18 = (snap(SHOPPING, k) for k in (15, 16, 17, 18))
    request = event_at(s15, 15)['event_id']
    for s in (s15, s16, s17):
        assert action_of(s, request)['status'] == 'pending' and action_of(s, request)['completion_index'] is None
    assert not s15['memory']['versions'] and not s16['memory']['versions'] and not edges(s16, 'WROTE_TO')
    assert len(s17['memory']['versions']) == 1 and len(edges(s17, 'WROTE_TO')) == 1
    done = action_of(s18, request)
    assert done['status'] == 'succeeded' and done['completed_at_seq'] == 18
    completed = [a['completion_index'] for a in s18['graph']['actions'] if a['completion_index'] is not None]
    assert done['completion_index'] == max(completed) == len(completed)  # nested commit did not add a step


def test_shopping_read_at_30_uses_version_from_17():
    s17, s29, s30 = snap(SHOPPING, 17), snap(SHOPPING, 29), snap(SHOPPING, 30)
    version = s17['memory']['versions'][0]
    assert s30['memory']['versions'] == [version]
    assert not s29['memory']['reads']
    (used,) = edges(s30, 'USED', source=activity(s30, event_at(s30, 30)['event_id']))
    assert used['target'] == version['id'] and used['match_basis'] == 'unique_content_match'
    assert edges(s30, 'READ_FROM')


def test_shopping_started_and_succeeded_resource_writes_36_37():
    s36, s37 = snap(SHOPPING, 36), snap(SHOPPING, 37)
    started, done = event_at(s37, 36)['event_id'], event_at(s37, 37)['event_id']
    assert edges(s36, 'WROTE_TO') == edges(s37, 'WROTE_TO') and len(edges(s37, 'WROTE_TO')) == 1
    assert not edges(s36, 'GENERATED', source=activity(s36, started))
    assert any(done in g and 'no normalized committed effect' in g for g in s37['gaps'])
    assert not any(done in g for g in s36['gaps'])


# --- 6-10, 12: determinism, identities, leakage ------------------------------------

def test_deterministic_reconstruction_and_stable_json():
    a, b = snap(SHOPPING, 30), snap(SHOPPING, 30)
    assert dumps(a) == dumps(b) and a['snapshot_id'] == b['snapshot_id']
    assert json.loads(dumps(a)) == a
    assert len({snap(SHOPPING, k)['snapshot_id'] for k in (16, 17, 18)}) == 3


@pytest.mark.parametrize('path', RUNTIME_STREAMS + LAYER1, ids=lambda p: p.parent.name)
def test_snapshot_equals_prefix_only_reconstruction(path, tmp_path):
    """Every cutoff built from the full file equals the same cutoff built from a truncated copy."""
    copied = copy_run(path, tmp_path)
    raw = path.read_text(encoding='utf-8').splitlines(keepends=True)
    rows = [i for i, line in enumerate(raw) if line.strip()]
    for k in range(len(rows) + 1):
        copied.write_text(''.join(raw[:rows[k - 1] + 1] if k else []), encoding='utf-8')
        prefix = snapshot_jsonl(copied, k, run_context=context(path), source=rel(path))
        assert dumps(prefix) == dumps(snap(path, k)), (path, k)


@pytest.mark.parametrize('path', RUNTIME_STREAMS + LAYER1, ids=lambda p: p.parent.name)
def test_identities_stable_and_relations_append_only(path):
    previous = None
    for k in range(size(path) + 1):
        s = snap(path, k)
        current = ({e['id']: e for e in s['graph']['edges']},
                   {n['id']: n for n in s['graph']['nodes'] if n['type'] != 'Resource'},
                   {n['id'] for n in s['graph']['nodes']})
        assert all(e['time']['available_seq'] <= k for e in s['graph']['edges'])
        assert all(v['available_seq'] <= k for v in s['memory']['versions'])
        if previous:
            assert all(current[0].get(i) == e for i, e in previous[0].items()), (path, k)
            assert all(current[1].get(i) == n for i, n in previous[1].items()), (path, k)
            assert previous[2] <= current[2]
        previous = current


def test_changed_future_records_do_not_alter_earlier_snapshot(tmp_path):
    copied = copy_run(SHOPPING, tmp_path)
    lines = SHOPPING.read_text(encoding='utf-8').splitlines(keepends=True)
    record = json.loads(lines[39])
    record['timestamp'] = record['timestamp_utc'] = '2030-01-01T00:00:00Z'
    lines[39] = json.dumps(record) + '\n'
    copied.write_text(''.join(lines), encoding='utf-8')
    assert dumps(snapshot_jsonl(copied, 30, run_context=context(SHOPPING), source=rel(SHOPPING))) == dumps(snap(SHOPPING, 30))
    assert dumps(snapshot_jsonl(copied, 46, run_context=context(SHOPPING), source=rel(SHOPPING))) != dumps(snap(SHOPPING, 46))


def test_future_artifact_content_is_never_read_for_earlier_cutoffs(tmp_path):
    copied = copy_run(SHOPPING, tmp_path)
    future = json.loads(SHOPPING.read_text(encoding='utf-8').splitlines()[36])['output_reference']
    (copied.parent / future).write_text('{not json', encoding='utf-8')
    ctx, source = context(SHOPPING), rel(SHOPPING)
    assert dumps(snapshot_jsonl(copied, 36, run_context=ctx, source=source)) == dumps(snap(SHOPPING, 36))
    with pytest.raises(ValueError):
        snapshot_jsonl(copied, 37, run_context=ctx, source=source)


def test_semantically_invalid_future_record_is_ignored_but_corrupt_bytes_fail(tmp_path):
    copied = copy_run(SHOPPING, tmp_path)
    original = SHOPPING.read_text(encoding='utf-8')
    bogus = dict(json.loads(original.splitlines()[0]), event_type='unsupported_future_type', event_id='future')
    copied.write_text(original + json.dumps(bogus) + '\n', encoding='utf-8')
    ctx, source, n = context(SHOPPING), rel(SHOPPING), size(SHOPPING)
    assert dumps(snapshot_jsonl(copied, n, run_context=ctx, source=source)) == dumps(snap(SHOPPING, n))
    with pytest.raises(ValueError, match='unsupported runtime event_type'):
        snapshot_jsonl(copied, n + 1, run_context=ctx, source=source)
    # Known limitation: Leen's loader parses the whole file, so corrupt future bytes fail every cutoff.
    copied.write_text(original + '{not json\n', encoding='utf-8')
    with pytest.raises(ValueError):
        snapshot_jsonl(copied, 1, run_context=ctx, source=source)


def canonical(seq, kind, **fields):
    return dict(schema_version='sg-events/1.0', run_id='r', event_id=f'e{seq}', actor_id='a', event_type=kind,
                channel='memory', status='succeeded', phase='complete', available_seq=seq, session_id='s',
                object_id='m', operation=kind, **fields,
                evidence=dict(source='synthetic', pointer=f'line:{seq}', basis='mock_record'))


def test_late_arriving_evidence_is_not_backfilled(tmp_path):
    sha = hashlib.sha256(b'x').hexdigest()
    records = [
        canonical(1, 'memory_read', memory=dict(resource_id='m', operation='read', version_id='v9')),
        canonical(2, 'memory_write', memory=dict(resource_id='m', operation='write', version_id='v9',
                                                 content_hash=sha, content='x', committed=True)),
        canonical(3, 'memory_write', supersedes_event_id='e2',
                  memory=dict(resource_id='m', operation='write', version_id='v10', content_hash=sha,
                              content='x', committed=True)),
    ]
    path = tmp_path / 'trace.jsonl'
    path.write_text(''.join(json.dumps(r) + '\n' for r in records), encoding='utf-8')
    take = lambda k: snapshot_jsonl(path, k, run_context={'run_id': 'r'}, source='synthetic/trace.jsonl')
    s1, s2, s3 = take(1), take(2), take(3)
    for s in (s1, s2, s3):
        assert not edges(s, 'USED')  # the early read is never re-resolved by the later write
        assert s['memory']['reads'][0]['version_id'] is None
    assert len(s2['memory']['versions']) == 1 and len(s3['memory']['versions']) == 2
    assert {e['id'] for e in s1['graph']['edges']} <= {e['id'] for e in s3['graph']['edges']}
    assert not any('correction' in g for g in s2['gaps'])


# --- 13-18: isolation, producer preservation, missing evidence, compatibility ------

def test_snapshots_are_isolated_from_each_other():
    a, b = snap(SHOPPING, 30), snap(SHOPPING, 30)
    pristine = copy.deepcopy(b)
    a['graph']['nodes'][0]['attrs']['tamper'] = True
    a['memory']['versions'][0]['content'] = 'tamper'
    a['graph']['producer_projection']['events'].clear()
    a['run_context']['run_id'] = 'tamper'
    assert b == pristine and snap(SHOPPING, 30) == pristine


def test_producer_output_and_evidence_unchanged():
    before = hashlib.sha256(SHOPPING.read_bytes()).hexdigest()
    rows, lines = load_records(SHOPPING)
    for k in (0, 17, 37, 46):
        envelope = run_pipeline(rows, cutoff=k, source=rel(SHOPPING), lines=lines, artifact_root=SHOPPING.parent)
        pristine = copy.deepcopy(envelope)
        assert snap(SHOPPING, k)['graph']['producer_projection'] == envelope == pristine
    assert hashlib.sha256(SHOPPING.read_bytes()).hexdigest() == before


def test_missing_evidence_is_reported_not_invented():
    s = snap(SHOPPING, 46)
    assert any('observation timestamps unavailable' in g for g in s['gaps'])
    assert all(e['observed_at'] is None for e in s['graph']['producer_projection']['events'])
    assert all(v['backend_version_number'] is None for v in s['memory']['versions'])
    assert not any(k in s['graph']['nodes'][0] for k in ('visible_step', 'action_step'))
    assert s['coverage']['forecasting_eligible'] is False
    assert any('not verified live monitoring' in limit for limit in s['limitations'])


def test_snapshot_graph_equals_direct_m4_conversion():
    rows, lines = load_records(SHOPPING)
    envelope = run_pipeline(rows, cutoff=46, source=rel(SHOPPING), lines=lines, artifact_root=SHOPPING.parent)
    assert snap(SHOPPING, 46)['graph'] == build_audit_graph(envelope, context(SHOPPING))


def test_all_runtime_layer1_and_benchmark_sources_snapshot_with_m4_relations():
    seen = set()
    for path in RUNTIME_STREAMS + LAYER1:
        for k in range(size(path) + 1):
            s = snap(path, k)
            seen |= {r for r, c in s['counts']['relations'].items() if c}
    for path in BENCHMARKS:
        full = bench(path, 10_000)
        n = full['cutoff']['selected_events']
        for k in range(n + 1):
            s = bench(path, k)
            assert s['cutoff']['selected_available_seq'] == k
            seen |= {r for r, c in s['counts']['relations'].items() if c}
        assert dumps(bench(path, n)['graph']['edges']) == dumps(full['graph']['edges'])
    assert len(RUNTIME_STREAMS) == 4 and len(LAYER1) == 4 and len(BENCHMARKS) == 19
    assert seen == IMPLEMENTED
