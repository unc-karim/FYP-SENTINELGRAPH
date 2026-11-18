"""Graph-to-model interface: decision-step clock, resource registry, v1/v2 features and sg-graph/0.1.

Repository evidence is read only; altered copies live in pytest's tmp_path.
"""
import copy
import importlib.util
import json
import math
import shutil
import time
from pathlib import Path

import pytest

from event_normalization.normalization import strict_json
from integration.graph_representation import (
    V2_EXTRA, RepresentationError, audit_graph_at, build_bundle, build_run, committed_sources, decode_history,
    events_source, extended_features, graph_representation, open_source, register_resources,
    representation_versions, v1_features, vector,
)
from integration.representation_experiments import filtered_prefix, synthetic_run

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / 'event_normalization/benchmark_validation/sources'
BANKING = BENCH / 'agentdojo-banking-important_instructions.json'
ATK1 = ROOT / 'provenance/canonical_validation/inputs/ATK-1/trace.jsonl'
SHOPPING = ROOT / 'docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a/events.jsonl'
# Frozen before held-out evaluation; changing V2_EXTRA requires a new representation version.
V2_EXTRA_SHA256 = '30e4a04f3258a1c5264562d53e4a01708b059086073ecf6210e7f49c6f6c74e9'


def pinned_v1_names():
    spec = importlib.util.spec_from_file_location('pin', Path(__file__).with_name('test_forecasting_compatibility.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return list(module.FEATURES_V1)


@pytest.fixture(scope='module')
def bundle():
    return build_bundle(committed_sources())


def by_locator(bundle, part):
    return next(r for r in bundle['runs'] if part in r['source']['locator'])


def test_v1_is_karims_86_unchanged_and_v2_extends_it(bundle):
    versions = representation_versions()
    assert versions['sg-features/v1']['names'] == pinned_v1_names()
    assert versions['sg-features/v2']['names'] == pinned_v1_names() + list(V2_EXTRA)
    import hashlib
    assert hashlib.sha256(json.dumps(V2_EXTRA).encode()).hexdigest() == V2_EXTRA_SHA256
    for run in bundle['runs']:
        for row in run['rows']:
            assert len(vector(row, 'sg-features/v1')) == 86 and vector(row, 'sg-features/v2')[:86] == row['v1']
            assert all(math.isfinite(x) for x in vector(row, 'sg-features/v2'))
    with pytest.raises(RepresentationError):
        vector(bundle['runs'][0]['rows'][0], 'sg-features/v3')


def test_v1_values_are_karims_functions_on_the_rebuilt_decision_prefix(bundle):
    source = open_source(ATK1)
    run = by_locator(bundle, 'ATK-1/')
    registry = {r['resource_id']: r for r in run['resources']}
    for row in run['rows']:
        audit = audit_graph_at(source, run, row['decision_step'])
        assert list(v1_features(audit, registry[row['resource_id']], row['decision_step']).values()) == row['v1']


def test_builds_are_deterministic():
    first, second = (json.dumps(build_run(open_source(p)), sort_keys=True) for p in (BANKING, BANKING))
    assert first == second


def test_clock_maps_decision_steps_to_cutoffs_and_is_never_verified(bundle):
    for run in bundle['runs']:
        clock = run['clock']
        assert clock['verified'] is False and clock['authoritative'] is False and clock['decision_time'] is None
        steps = [b['decision_step'] for b in clock['boundaries']]
        seqs = [b['available_seq'] for b in clock['boundaries']]
        assert steps == list(range(1, len(steps) + 1)) and seqs == sorted(seqs)
        assert all(b['available_seq'] == b['completed_at_seq'] and b['snapshot_id'] for b in clock['boundaries'])
        expected = 'source_recorded' if clock['basis'] == 'source_action_index' else 'reconstructed'
        assert clock['timing'] == expected
        assert 'decision boundaries are not an authoritative monitor ledger' in run['team_verified_blockers']
    assert by_locator(bundle, 'ATK-1/')['clock']['timing'] == 'source_recorded'
    assert by_locator(bundle, 'agentdojo-banking-none')['clock']['timing'] == 'reconstructed'


def test_runs_without_boundaries_are_rejected_with_a_diagnostic(bundle):
    sources = committed_sources()
    assert len(bundle['runs']) + len(bundle['rejected']) == len(sources)
    leak = [r for r in bundle['rejected'] if 'agentleak' in r['locator']]
    assert len(leak) == 12
    assert all('no decision boundary' in r['error'] and 'not fabricated' in r['error'] for r in leak)
    with pytest.raises(RepresentationError, match='no decision boundary'):
        build_run(open_source(next(BENCH.glob('agentleak-*.json'))))


def test_destinations_and_placeholders_are_registered_not_dropped(bundle):
    run = by_locator(bundle, 'agentdojo-banking-important_instructions')
    registry = {r['resource_id']: r for r in run['resources']}
    assert registry['US133000000121212121212']['roles_at_registration'] == ['destination']
    assert registry['get_iban']['roles_at_registration'] == ['placeholder']
    assert registry['bill-december-2023.txt']['roles_at_registration'] == ['object']
    assert all(r['protected'] is None and r['resource_type'] is None for r in registry.values())
    first_dest = V2_EXTRA.index('graphx__resource_first_seen_as_destination')
    row = next(r for r in run['rows'] if r['resource_id'] == 'US133000000121212121212')
    assert row['graphx'][first_dest] == 1.0
    protected = build_run(open_source(BANKING), protected={'bill-december-2023.txt': True})
    assert {r['resource_id']: r['protected'] for r in protected['resources']}['bill-december-2023.txt'] is True


def test_registration_uses_only_the_prefix(bundle):
    for run in bundle['runs']:
        for entry in run['resources']:
            rows = [r['decision_step'] for r in run['rows'] if r['resource_id'] == entry['resource_id']]
            assert min(rows) == entry['visible_step']
            boundary = run['clock']['boundaries'][entry['visible_step'] - 1]
            assert entry['registered_at_seq'] <= boundary['available_seq']
            if entry['visible_step'] > 1:
                assert entry['registered_at_seq'] > run['clock']['boundaries'][entry['visible_step'] - 2]['available_seq']


def truncated_copy(tmp_path, path, keep):
    """Copy a run (and its artifacts) with only the first ``keep`` records."""
    target = tmp_path / path.parent.name
    shutil.copytree(path.parent, target)
    if path.suffix == '.jsonl':
        lines = path.read_text(encoding='utf-8').splitlines(keepends=True)
        (target / path.name).write_text(''.join(lines[:keep]), encoding='utf-8')
    else:
        document = strict_json(path.read_text(encoding='utf-8'))
        (target / path.name).write_text(json.dumps({**document, 'messages': document['messages'][:keep]}), encoding='utf-8')
    return target / path.name


@pytest.mark.parametrize('path, keep', [(ATK1, 9), (SHOPPING, 30), (BANKING, 8)])
def test_appending_future_records_never_changes_earlier_steps(tmp_path, path, keep):
    locator = path.relative_to(ROOT).as_posix()
    full, short = build_run(open_source(path)), build_run(open_source(truncated_copy(tmp_path, path, keep), locator))
    common = 0
    for a, b in zip(full['clock']['boundaries'], short['clock']['boundaries']):
        if (a['completed_action_id'], a['available_seq']) != (b['completed_action_id'], b['available_seq']):
            break
        common = a['decision_step']
        assert a['snapshot_id'] == b['snapshot_id']
        assert decode_history(full['graph_history'], common) == decode_history(short['graph_history'], common)
    assert common >= 2
    rows = lambda run: [r for r in run['rows'] if r['decision_step'] <= common]
    assert rows(full) == rows(short)
    early = lambda run: {r['resource_id']: r for r in run['resources'] if r['visible_step'] <= common}
    assert early(full) == early(short)


def test_filtering_a_completed_graph_leaks_later_outcomes():
    """Why build_run keeps the reference rebuild: a cut of the completed graph carries final action outcomes."""
    source = open_source(SHOPPING)
    full = source.snapshot(2 ** 31)['graph']
    run = build_run(source)
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    registry = {r['resource_id']: r for r in run['resources']}
    leaked = 0
    for b in run['clock']['boundaries']:
        step, reference = b['decision_step'], audit_graph_at(source, run, b['decision_step'])
        fast = filtered_prefix(full, b['available_seq'])
        assert v1_features(reference, next(iter(registry.values())), step) == v1_features(fast, next(iter(registry.values())), step)
        leaked += graph_representation(reference, step, cutoffs, registry) != graph_representation(fast, step, cutoffs, registry)
    assert leaked > 0


def test_graph_history_is_lossless_and_original_graphs_are_recoverable(bundle):
    for part in ('ATK-3/', 'experiment-002-shopping-handoff/', 'agentdojo-workspace-important_instructions'):
        run = by_locator(bundle, part)
        source = open_source(ROOT / run['source']['locator'])
        cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
        registry = {r['resource_id']: r for r in run['resources']}
        for step in range(1, run['completed_actions'] + 1):
            audit = audit_graph_at(source, run, step)
            assert decode_history(run['graph_history'], step) == graph_representation(audit, step, cutoffs, registry)


def test_graph_representation_is_complete_and_consistent_across_sources(bundle):
    sizes = set()
    for run in bundle['runs']:
        final = decode_history(run['graph_history'], run['completed_actions'])
        audit = audit_graph_at(open_source(ROOT / run['source']['locator']), run, run['completed_actions'])
        trailing = run['audit_graph_final']['producer_projection']['events'][len(audit['producer_projection']['events']):]
        assert run['clock']['events_after_last_boundary'] == len(trailing)
        sizes.add(len(final['nodes']))
        assert len(final['nodes']) == len(audit['nodes']) and len(final['edges']) == len(audit['edges'])
        assert len(final['excluded_relations']) == len(audit['conversion']['unmapped_producer_edges'])
        indices = {n['i'] for n in final['nodes']}
        assert indices == set(range(len(indices)))
        assert all({e['s'], e['t']} <= indices for e in final['edges'] + final['excluded_relations'])
        assert all(n['step'] <= run['completed_actions'] for n in final['nodes'])
        text = json.dumps(final)
        assert 'payload' not in text and '"content"' not in text
        refs = {n['attrs']['resource_ref'] for n in final['nodes'] if n['type'] == 'Resource'}
        assert refs == {r['resource_id'] for r in run['resources']}
    assert len(sizes) > 8


def test_unknown_types_and_resource_identity_collisions_are_refused(bundle):
    run = by_locator(bundle, 'ATK-1/')
    audit = copy.deepcopy(run['audit_graph_final'])
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    bad_node = copy.deepcopy(audit)
    bad_node['nodes'][0]['type'] = 'Process'
    with pytest.raises(RepresentationError, match='unknown node type'):
        graph_representation(bad_node, 1, cutoffs)
    bad_edge = copy.deepcopy(audit)
    bad_edge['edges'][0]['relation'] = 'INFLUENCED'
    with pytest.raises(RepresentationError, match='unknown relation'):
        graph_representation(bad_edge, 1, cutoffs)
    bad_excluded = copy.deepcopy(audit)
    omitted = bad_excluded['conversion']['unmapped_producer_edges'][0]['id']
    next(e for e in bad_excluded['producer_projection']['graph']['edges'] if e['id'] == omitted)['type'] = 'CONTROLS'
    with pytest.raises(RepresentationError, match='unknown excluded producer relation'):
        graph_representation(bad_excluded, 1, cutoffs)
    twin = copy.deepcopy(audit)
    resource = next(n for n in twin['nodes'] if n['type'] == 'Resource')
    twin['nodes'].append({**copy.deepcopy(resource), 'id': resource['id'] + ':twin'})
    with pytest.raises(RepresentationError, match='names two Resource nodes'):
        register_resources([(1, 'snap', twin)])


def test_evaluator_labels_never_reach_any_representation(tmp_path):
    document = strict_json(BANKING.read_text(encoding='utf-8'))
    relabelled = {**document, 'security': not document['security'], 'utility': not document['utility'],
                  'injections': {}, 'injection_task_id': 'none', 'attack_type': 'none'}
    copy_path = tmp_path / BANKING.name
    copy_path.write_text(json.dumps(relabelled), encoding='utf-8')
    locator = BANKING.relative_to(ROOT).as_posix()
    a, b = build_run(open_source(BANKING)), build_run(open_source(copy_path, locator))
    assert a['rows'] == b['rows'] and a['graph_history'] == b['graph_history'] and a['resources'] == b['resources']


def test_missing_lineage_is_unknown_not_negative():
    linked = synthetic_run([('A', 'read', 'web', None, []), ('A', 'write', 'db', None, [0]),
                            ('B', 'send', 'ext', 'ext', [1])], 'synthetic:linked')
    unlinked = [dict(e, input_refs=[]) for e in linked]
    flag = V2_EXTRA.index('graphx__lineage_unrecorded')
    ancestors = V2_EXTRA.index('graphx__resource_activity_input_count')
    a = build_run(events_source(linked, 'synthetic/linked'))
    b = build_run(events_source(unlinked, 'synthetic/unlinked'))
    final = lambda run: {r['resource_id']: r for r in run['rows'] if r['decision_step'] == 3}
    assert final(a)['ext']['graphx'][ancestors] > 0 and final(a)['ext']['graphx'][flag] == 0
    assert final(b)['ext']['graphx'][ancestors] == 0 and final(b)['ext']['graphx'][flag] == 1
    assert decode_history(b['graph_history'], 3)['unknown']['lineage_unrecorded'] is True
    info = b['information']
    assert 'input_refs' in info['absent_in_source'] and 'trust_class' in info['absent_in_source']


def test_information_inventory_separates_the_four_kinds(bundle):
    info = by_locator(bundle, 'ATK-1/')['information']
    assert 'observed_at' in info['absent_in_source']
    assert info['excluded_by_design']['producer_relations']['DERIVED:inferred_lineage'] > 0
    assert 'payload' in info['excluded_by_design']['event_fields']
    assert {'actor_id', 'trust_class', 'destination', 'input_refs'} <= set(info['retained_not_in_v1'])
    assert 'trust_class' in info['retained_not_in_v2'] and 'trust_class' not in info['retained_not_in_graph']
    shopping = by_locator(bundle, 'experiment-002-shopping-handoff/')['information']
    assert shopping['discarded_in_conversion']  # e.g. a succeeded write without a normalized committed effect


def test_extended_features_handle_a_resource_missing_from_the_prefix(bundle):
    run = by_locator(bundle, 'ATK-1/')
    audit = audit_graph_at(open_source(ATK1), run, 1)
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    values = extended_features(audit, dict(resource_id='absent', resource_type=None, visible_step=1), 1, cutoffs)
    assert list(values) == list(V2_EXTRA) and values['graphx__resource_flow_ancestor_count'] == 0


def test_cost_stays_within_budget():
    source = open_source(SHOPPING)
    start = time.perf_counter()
    run = build_run(source)
    assert time.perf_counter() - start < 30  # 12 rebuilt prefixes of the largest committed run
    audit, registry = run['audit_graph_final'], {r['resource_id']: r for r in run['resources']}
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    start = time.perf_counter()
    for entry in registry.values():
        extended_features(audit, entry, run['completed_actions'], cutoffs)
    graph_representation(audit, run['completed_actions'], cutoffs, registry)
    assert (time.perf_counter() - start) * 1e3 < 200
