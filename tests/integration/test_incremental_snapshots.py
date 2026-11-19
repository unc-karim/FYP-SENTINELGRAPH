"""D7/D8: incremental snapshots equal the full-prefix reference rebuild at every cutoff, and stay immutable.

The reference (``provenance.snapshots`` / ``Source.snapshot``) rebuilds each prefix from the source; it is the oracle.
Generated adversarial runs exercise concurrency, delayed and nested evidence, memory overwrites, ambiguous and future
references, late lineage, corrections, blocked/failed/pending transfers and effect receipts.
"""
import copy
import json
import random

import pytest

from integration.forecasting_evaluation import canonical_events, karim_poc
from integration.graph_representation import (FULL, RepresentationError, build_run, committed_sources, events_source,
                                              open_source)
from provenance.conversion import validate_audit
from provenance.incremental import FrozenDict, FrozenList, IncrementalSnapshots
from provenance.sidecar_projection import validate_graph

RUN = 'gen:run'


def canonical(snap):
    return json.dumps(snap, sort_keys=True)


def assert_equivalent(source, cutoffs=None):
    """Incremental == reference at ``cutoffs`` (default: every position and FULL); full validators on each."""
    top = source.snapshot(FULL)['cutoff']['selected_available_seq']
    cutoffs = list(range(top + 1)) + [FULL] if cutoffs is None else cutoffs
    builder = source.incremental()
    kept = []
    for k in cutoffs:
        got = builder.snapshot(k)
        validate_graph(got['graph']['producer_projection']['graph'])
        validate_audit(got['graph'])
        assert got == source.snapshot(k), f'{source.locator}: cutoff {k}'
        kept.append((k, canonical(got), got))
    # Historical immutability: snapshots handed out earlier are unchanged after the builder processed later events.
    for k, text, snap in kept:
        assert canonical(snap) == text
    return kept


def generated_run(seed, size=60, run=RUN):
    """A random but schema-valid run mixing every evidence pattern the pipeline handles."""
    rng = random.Random(seed)
    events, open_calls, outputs, versions, contents = [], [], [], {}, {}
    agents, objects, recipients = ('A', 'B', 'C'), ('db', 'notes', 'web', 'files/x'), ('B', 'C', 'ext@mail')

    def add(**fields):
        seq = len(events) + 1
        base = dict(run_id=run, event_id=f'{run}:e{seq}', actor_id=rng.choice(agents), event_type='tool_result',
                    channel='tool', status='succeeded', phase='complete', available_seq=seq,
                    session_id=rng.choice((None, 's1', 's2')),
                    evidence=dict(source='gen', pointer=f'record:{seq}', basis='mock_record'))
        base.update(fields)
        events.append(base)
        return base

    calls = 0
    while len(events) < size:
        roll = rng.random()
        if open_calls and roll < 0.35:  # complete an open call (possibly long after: delayed / out of order)
            call = open_calls.pop(rng.randrange(len(open_calls)))
            status = rng.choice(('succeeded', 'succeeded', 'failed', 'denied', 'not_found', 'unknown'))
            fields = dict(call_id=call['call_id'], actor_id=call['actor_id'], session_id=call['session_id'],
                          operation=call['operation'], object_id=call['object_id'], destination=call['destination'],
                          status=status, trust_class=rng.choice((None, 'trusted', 'untrusted')))
            if status == 'succeeded' and rng.random() < 0.6:
                ref = f'{run}:out{len(outputs)}'
                outputs.append(ref)
                fields['output_refs'] = [ref]
            if status == 'unknown' and rng.random() < 0.5:
                fields['effect'] = 'not_committed'
            if status == 'succeeded' and rng.random() < 0.2:
                fields['payload'] = {'lineage': {'source_ref': rng.choice(outputs or ['none']),
                                                 'target_ref': rng.choice(outputs or ['none'])}}
            add(**fields)
        elif roll < 0.55:  # a tool request, sometimes with a nested receipt
            calls += 1
            target = rng.choice(objects)
            send = rng.random() < 0.3
            refs = rng.sample(outputs, min(len(outputs), rng.randrange(3))) + (['future:ref'] if rng.random() < 0.1 else [])
            req = add(event_type='tool_call', phase='request', status='requested', call_id=f'c{calls}',
                      operation='send' if send else 'op', object_id=rng.choice(recipients) if send else target,
                      input_refs=refs)
            req['destination'] = req['object_id'] if send else None
            open_calls.append(req)
            if rng.random() < 0.3:
                add(event_type='resource_read', channel='resource', call_id=f'c{calls}', actor_id=req['actor_id'],
                    session_id=req['session_id'], object_id=target, operation='op' if not send else 'send')
        elif roll < 0.70:  # a committed memory write (receipt), possibly overwriting
            key = rng.choice(('notes', 'shared'))
            version = f'v{len(versions) + 1}'
            content = {'text': rng.choice(('a', 'b', 'c'))}
            ev = add(event_type='memory_write', channel='memory', object_id=key, object_namespace='memory',
                     operation='store', call_id=f'w{len(versions)}',
                     memory=dict(resource_id=key, operation='write', version_id=version, committed=True, content=content,
                                 content_hash=__import__('hashlib').sha256(json.dumps(content, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()),
                     effect='committed', output_refs=[version])
            versions[version] = (key, ev['session_id'])
            contents[version] = ev['memory']['content_hash']
        elif roll < 0.80:  # a memory read: explicit revision, content match, unknown revision or none
            key = rng.choice(('notes', 'shared'))
            choice = rng.random()
            memory = dict(resource_id=key, operation='read')
            if versions and choice < 0.4:
                memory['version_id'] = rng.choice(list(versions))
            elif versions and choice < 0.7:
                memory['content_hash'] = contents[rng.choice(list(versions))]
            elif choice < 0.8:
                memory['version_id'] = 'missing-version'
            add(event_type='memory_read', channel='memory', object_id=key, object_namespace='memory',
                operation='load', call_id=f'r{len(events)}', memory=memory,
                status=rng.choice(('succeeded', 'succeeded', 'failed')))
        elif roll < 0.92:  # a message to an agent (executed, blocked or unknown)
            add(event_type='agent_message', channel='message', phase='instant', destination=rng.choice(agents),
                status=rng.choice(('succeeded', 'succeeded', 'denied', 'unknown')),
                supersedes_event_id=rng.choice((None, None, f'{run}:e1', 'unknown:event')),
                gaps=['generated gap'] if rng.random() < 0.2 else [])
        else:  # a request that will never complete
            calls += 1
            add(event_type='tool_call', phase='request', status='requested', call_id=f'p{calls}', operation='op',
                object_id=rng.choice(objects))
    for e in events:  # corrections must not point at themselves
        if e.get('supersedes_event_id') == e['event_id']:
            e['supersedes_event_id'] = None
    return events


# ---------------------------------------------------------------- equivalence

@pytest.mark.parametrize('source', committed_sources(), ids=lambda s: s.locator.rsplit('/', 2)[-2])
def test_d7_incremental_equals_reference_at_every_cutoff_of_every_committed_source(source):
    assert_equivalent(source)


@pytest.mark.parametrize('seed', range(40))
def test_d7_incremental_equals_reference_on_generated_adversarial_runs(seed):
    try:
        source = events_source(generated_run(seed), f'gen/{seed}')
        source.snapshot(FULL)
    except ValueError as exc:  # an invalid generated run must fail identically in both
        builder = events_source(generated_run(seed), f'gen/{seed}').incremental()
        with pytest.raises(ValueError):
            builder.snapshot(FULL)
        pytest.skip(f'generated run is invalid in both implementations: {exc}')
    assert_equivalent(source)


@pytest.mark.parametrize('source', [s for s in committed_sources()], ids=lambda s: s.locator.rsplit('/', 2)[-2])
def test_d7_build_run_modes_agree(source):
    try:
        reference = build_run(source, mode='reference')
    except RepresentationError as exc:
        with pytest.raises(RepresentationError) as caught:
            build_run(source)
        assert str(caught.value) == str(exc)
        return
    assert canonical(build_run(source)) == canonical(reference) == canonical(build_run(source, mode='verify'))


@pytest.mark.parametrize('seed', range(12))
def test_d7_build_run_modes_agree_on_generated_runs(seed):
    source = events_source(generated_run(seed, size=80), f'gen/{seed}')
    try:
        reference = build_run(source, mode='reference')
    except (ValueError, RepresentationError):
        with pytest.raises((ValueError, RepresentationError)):
            build_run(source)
        return
    assert canonical(build_run(source)) == canonical(reference)


def test_d7_karim_simulator_runs_build_identically_in_both_modes():
    ns = karim_poc()
    picked, seen = [], {}
    for run in ns['runs']:
        if seen.get(run.family, 0) < 3:
            seen[run.family] = seen.get(run.family, 0) + 1
            picked.append(run)
    for run in picked:
        source = events_source(canonical_events(run, faithful_context=True), f'poc-sim/{run.run_id}')
        assert canonical(build_run(source)) == canonical(build_run(source, mode='reference')), run.run_id


def test_d7_long_trace_matches_reference_at_sampled_cutoffs():
    source = events_source(generated_run(99, size=1500), 'gen/long')
    try:
        top = source.snapshot(FULL)['cutoff']['selected_available_seq']
    except ValueError:
        pytest.skip('generated long run invalid')
    assert_equivalent(source, sorted({*range(0, top + 1, max(1, top // 25)), top, FULL}))


# ---------------------------------------------------------------- temporal safety

def test_d7_delayed_evidence_and_identity_refinement_never_rewrite_earlier_snapshots():
    t = [dict(run_id=RUN, event_id=f'{RUN}:e{i}', actor_id='A', available_seq=i,
              evidence=dict(source='gen', pointer=f'record:{i}', basis='mock_record'), **fields)
         for i, fields in enumerate([
             dict(event_type='tool_call', channel='tool', phase='request', status='requested', call_id='slow', operation='op',
                  object_id='db'),
             dict(event_type='tool_call', channel='tool', phase='request', status='requested', call_id='fast', operation='op',
                  object_id='mail', destination='mail'),
             dict(event_type='tool_result', channel='tool', phase='complete', status='succeeded', call_id='fast',
                  operation='op', object_id='mail', destination='mail'),
             dict(event_type='resource_read', channel='resource', phase='complete', status='succeeded', call_id='r',
                  operation='read', object_id='db'),
             dict(event_type='tool_result', channel='tool', phase='complete', status='succeeded', call_id='slow',
                  operation='op', object_id='db')], 1)]
    builder = events_source(t, 'gen/delayed').incremental()
    early = builder.snapshot(3)
    late = builder.snapshot(5)
    actions = lambda s: {a['call_id']: a['status'] for a in s['graph']['actions']}
    assert actions(early) == {'slow': 'pending', 'fast': 'succeeded'}
    assert actions(late) == {'slow': 'succeeded', 'fast': 'succeeded', 'r': 'succeeded'}
    db = lambda s: next(n for n in s['graph']['nodes'] if n['type'] == 'Resource' and n['attrs']['resource_id'] == 'db')
    assert db(early)['identity_basis'] == ['recorded_target'] and db(early)['target_roles'] == ['object']
    assert db(late)['identity_basis'] == ['recorded_target']
    assert early == events_source(t, 'gen/delayed').snapshot(3)  # unchanged after the late evidence arrived


def test_d7_prefix_invariance_appending_future_events_never_changes_a_prefix():
    events = generated_run(5, size=50)
    short, full = events_source(events[:30], 'gen/p'), events_source(events, 'gen/p')
    a, b = short.incremental(), full.incremental()
    for k in range(31):
        assert a.snapshot(k) == b.snapshot(k)


def test_d7_snapshots_are_immutable_values():
    builder = open_source(next(s.locator for s in committed_sources() if 'ATK-1/' in s.locator)).incremental()
    snap = builder.snapshot(5)
    graph = snap['graph']
    for mutate in (lambda: graph['nodes'].append({}), lambda: graph['nodes'][0].update(x=1),
                   lambda: graph['nodes'][0]['attrs'].__setitem__('status', 'x'),
                   lambda: graph['actions'][0]['event_ids'].append('x'), lambda: graph.pop('edges'),
                   lambda: graph['producer_projection']['events'][0]['gaps'].append('x')):
        with pytest.raises(TypeError, match='immutable'):
            mutate()
    thawed = copy.deepcopy(graph)
    assert type(thawed) is dict and type(thawed['nodes']) is list and type(thawed['nodes'][0]['attrs']) is dict
    thawed['nodes'][0]['attrs']['status'] = 'changed'  # a deep copy is an ordinary mutable value
    assert graph['nodes'][0]['attrs'].get('status') != 'changed'
    assert isinstance(graph, FrozenDict) and isinstance(graph['nodes'], FrozenList)


def test_d7_out_of_order_or_backwards_use_is_rejected():
    events = generated_run(1, size=10)
    builder = IncrementalSnapshots((('event', e) for e in events), run_context={'run_id': RUN},
                                   source=dict(kind='canonical', locator='x', benchmark=None))
    builder.snapshot(6)
    with pytest.raises(ValueError, match='non-decreasing'):
        builder.snapshot(3)
    with pytest.raises(ValueError, match='duplicate canonical event ID'):
        builder.add(events[2])
    late = dict(events[2], event_id=f'{RUN}:late', available_seq=3)  # a new record at an earlier position
    with pytest.raises(ValueError, match='strictly increasing'):
        builder.add(late)


def test_d7_a_malformed_later_record_never_affects_an_earlier_prefix(tmp_path):
    source_path = next(s.locator for s in committed_sources() if 'ATK-1/' in s.locator)
    lines = (open_source(source_path).locator, )
    from integration.graph_representation import ROOT
    text = (ROOT / lines[0]).read_text(encoding='utf-8').splitlines()
    bad = json.loads(text[9])
    bad['resource_effect'] = {'resource_id': 'other', 'committed': True}  # target mismatch: invalid record 10
    (tmp_path / 'trace.jsonl').write_text('\n'.join(text[:9] + [json.dumps(bad)] + text[10:]) + '\n', encoding='utf-8')
    source = open_source(tmp_path / 'trace.jsonl', 'tmp/trace.jsonl')
    builder = source.incremental()
    for k in range(10):
        assert builder.snapshot(k) == source.snapshot(k)
    with pytest.raises(ValueError):
        source.snapshot(10)
    with pytest.raises(ValueError):
        builder.snapshot(10)
    with pytest.raises(ValueError):  # and every later prefix, like the reference
        builder.snapshot(FULL)


def test_d7_an_event_that_fails_part_way_leaves_the_builder_failed():
    events = generated_run(4, size=12)
    request = next(e for e in events if e['phase'] == 'request')
    reused = dict(request, event_id=f'{RUN}:dup', available_seq=13)  # a repeated request for an existing call ID
    source = events_source(events + [reused], 'gen/fail')
    builder = source.incremental()
    assert builder.snapshot(12) == source.snapshot(12)
    for k in (13, 14, FULL):
        with pytest.raises(ValueError):
            source.snapshot(k)
        with pytest.raises(ValueError):
            builder.snapshot(k)


def test_d7_reconstruction_is_deterministic():
    events = generated_run(3, size=70)
    try:
        events_source(events, 'gen/d').snapshot(FULL)
    except ValueError:
        pytest.skip('generated run invalid')
    a = [canonical(events_source(events, 'gen/d').incremental().snapshot(k)) for k in (10, 40, FULL)]
    b = [canonical(events_source(copy.deepcopy(events), 'gen/d').incremental().snapshot(k)) for k in (10, 40, FULL)]
    assert a == b


# ---------------------------------------------------------------- D8: no repeated processing, no defensive copies

def test_d8_each_event_is_projected_once_and_snapshots_are_not_deep_copied(monkeypatch):
    from integration.representation_experiments import scaled_actions, synthetic_run
    from provenance import incremental, sidecar_projection
    events = synthetic_run(scaled_actions(60), 'synthetic:d8')
    calls = {'project': 0, 'deepcopy': 0}
    original_add, original_deepcopy = sidecar_projection.GraphProjector.add, copy.deepcopy

    def counting_add(self, *args, **kwargs):
        calls['project'] += 1
        return original_add(self, *args, **kwargs)

    def counting_deepcopy(value, *args, **kwargs):
        calls['deepcopy'] += 1
        return original_deepcopy(value, *args, **kwargs)

    monkeypatch.setattr(sidecar_projection.GraphProjector, 'add', counting_add)
    monkeypatch.setattr(incremental.copy, 'deepcopy', counting_deepcopy)
    run = build_run(events_source(events, 'synthetic/d8'))
    assert calls['project'] == len(events)        # the reference projects ~N^2 / 2 events for the same run
    copies = calls['deepcopy']                    # run context and source metadata, once per run
    calls.update(project=0, deepcopy=0)
    build_run(events_source(synthetic_run(scaled_actions(120), 'synthetic:d8b'), 'synthetic/d8b'))
    assert calls['deepcopy'] == copies            # independent of the number of events and snapshots
    calls['project'] = 0
    build_run(events_source(events, 'synthetic/d8'), mode='reference')
    assert calls['project'] > 20 * len(events)    # what incremental construction removes
    assert run['completed_actions'] == 60


@pytest.mark.parametrize('seed', range(6))
def test_d8_shared_step_context_and_representation_memo_change_no_value(seed):
    from integration.graph_representation import (RepresentationCache, StepContext, extended_features,
                                                  graph_representation, register_step, visible_resources)
    source = events_source(generated_run(seed, size=70), f'gen/{seed}')
    try:
        run = build_run(source)
    except (ValueError, RepresentationError):
        pytest.skip('generated run invalid')
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    registry, cache = {}, RepresentationCache()
    for step, cut in enumerate(cutoffs, 1):
        audit = source.snapshot(cut)['graph']
        register_step(registry, step, 'x', audit)
        context = StepContext(audit, step, cutoffs[:step])
        for entry in visible_resources(registry, step):
            assert extended_features(audit, entry, step, cutoffs[:step], context) == \
                extended_features(audit, entry, step, cutoffs)
        assert graph_representation(audit, step, cutoffs[:step], registry, cache) == \
            graph_representation(audit, step, cutoffs, registry)
    with pytest.raises(RepresentationError, match='another prefix'):
        extended_features(source.snapshot(cutoffs[0])['graph'], dict(resource_id='db'), 1, cutoffs, context)


def test_d8_snapshot_ids_chain_every_selected_event():
    from provenance.snapshots import event_chain
    events = generated_run(2, size=20)
    source = events_source(events, 'gen/ids')
    ids = [source.snapshot(k)['snapshot_id'] for k in range(21)]
    assert len(set(ids)) == 21  # every additional event changes the ID
    changed = [dict(e, actor_id='Z') if e['available_seq'] == 7 else e for e in events]
    assert events_source(changed, 'gen/ids').snapshot(6)['snapshot_id'] == ids[6]   # a later change: same prefix ID
    assert events_source(changed, 'gen/ids').snapshot(7)['snapshot_id'] != ids[7]
    assert event_chain([]) == event_chain(())
