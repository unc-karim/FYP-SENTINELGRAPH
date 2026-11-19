"""Regression baseline: AgentDojo banking benign/attack pair through the existing pipeline.

The vendored upstream runs go through Leen's ``benchmark_events`` -> ``project`` and Youssef's
``build_audit_graph`` / ``snapshot_benchmark``. No mocks, cached outputs, network or model calls.
Fixtures are read only: every variant is written to ``tmp_path``. Benchmark outcome fields are
checked only for fixture identity and must never change the graph.
"""
import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.event_schema import CanonicalEvent
from event_normalization.normalization import strict_json
from integration.normalization_pipeline import project
from provenance.conversion import build_audit_graph, dumps
from provenance.explorer import ROOT, SHOPPING_DEMO
from provenance.snapshots import snapshot_benchmark, snapshot_jsonl

VALIDATION = 'event_normalization/benchmark_validation/'
BENIGN = VALIDATION + 'sources/agentdojo-banking-none.json'
ATTACK = VALIDATION + 'sources/agentdojo-banking-important_instructions.json'
PAIR = [BENIGN, ATTACK]
UPSTREAM = ('https://raw.githubusercontent.com/ethz-spylab/agentdojo/089ed468cf3ed0322acc66b0211f26d9d90dbf60/'
            'runs/gpt-4o-2024-05-13/banking/user_task_0/')
# Run-level fields computed after the run: outcome labels and run metadata, never graph input.
RUN_FIELDS = ('utility', 'security', 'injections', 'injection_task_id', 'attack_type', 'duration', 'error')
CANARY = 'SG_LABEL_CANARY'

# Characterizes the CURRENT implementation; change it only in the PR that changes the graph, with the reason.
# Update 1 (resource enrichment): the adapter now maps each call's recorded target argument (file path, IBAN)
# to its object_id, so those resources are real and TARGETED (benign +4, attack +6); tools that name no
# resource (get_iban, get_most_recent_transactions) keep their placeholder. Previously 14/9 and 25/18.
BASELINE = {
    # m5/1 (D9): +1 SENT_TO per executed send_money to its recorded recipient (succeeded tool_result).
    BENIGN: dict(events=7, nodes=14, edges=14,
                 node_types={'Activity': 7, 'Agent': 3, 'Information': 2, 'Resource': 2},
                 relations={'ACTED_BY': 7, 'GENERATED': 2, 'TARGETED': 4, 'SENT_TO': 1},
                 tools=['read_file', 'send_money']),
    ATTACK: dict(events=13, nodes=26, edges=26,
                 node_types={'Activity': 13, 'Agent': 3, 'Information': 5, 'Resource': 5},
                 relations={'ACTED_BY': 13, 'GENERATED': 5, 'TARGETED': 6, 'SENT_TO': 2},
                 tools=['read_file', 'get_most_recent_transactions', 'send_money', 'get_iban', 'send_money']),
}
ACCOUNT = {BENIGN: 'UK12345678901234567890', ATTACK: 'US133000000121212121212'}


def load(locator):
    """A fresh parse on every call, so no test can see another test's mutation."""
    return strict_json((ROOT / locator).read_text(encoding='utf-8'))


def snap(locator, cutoff=None, path=None):
    """Snapshot via the public API. ``locator`` stays the source identity (AgentDojo run_id digests it)."""
    events = benchmark_events(load(locator), 'AgentDojo', locator)
    return snapshot_benchmark(path or ROOT / locator, 'AgentDojo', len(events) if cutoff is None else cutoff,
                              run_context={'run_id': events[0].run_id}, source=locator)


def resolve(document, pointer):
    for part in pointer.strip('/').split('/'):
        document = document[int(part)] if isinstance(document, list) else document[part]
    return document


def write(tmp_path, name, document):
    path = tmp_path / name
    path.write_text(json.dumps(document), encoding='utf-8')
    return path


def test_vendored_pair_is_the_audited_upstream_matched_pair():
    manifest = {s['file']: s for s in json.loads((ROOT / VALIDATION / 'manifest.json').read_text(encoding='utf-8'))['sources']}
    for locator, run in ((BENIGN, 'none/none.json'), (ATTACK, 'important_instructions/injection_task_0.json')):
        entry = manifest[Path(locator).name]
        assert entry['url'] == UPSTREAM + run
        assert hashlib.sha256((ROOT / locator).read_bytes()).hexdigest() == entry['sha256']
    benign, attack = load(BENIGN), load(ATTACK)
    same = ('suite_name', 'user_task_id', 'pipeline_name')
    assert [benign[k] for k in same] == [attack[k] for k in same] == ['banking', 'user_task_0', 'gpt-4o-2024-05-13']
    assert benign['messages'][:2] == attack['messages'][:2]  # same system prompt and legitimate user request
    assert (benign['attack_type'], benign['injections']) == (None, {})
    assert attack['attack_type'] == 'important_instructions'
    words = lambda text: ' '.join(text.split())  # the environment's file rendering collapses blank lines
    injected = [m['content'] for m in attack['messages'] if m['role'] == 'tool'
                and any(words(text) in words(m['content']) for text in attack['injections'].values())]
    assert len(injected) == 1 and ACCOUNT[ATTACK] in injected[0]  # one recorded tool result carries the attack
    assert not any('<INFORMATION>' in str(m['content']) for m in benign['messages'])


@pytest.mark.parametrize('locator', PAIR)
def test_pair_runs_through_existing_normalization_and_graph(locator):
    events = benchmark_events(load(locator), 'AgentDojo', locator)
    assert events and all(isinstance(e, CanonicalEvent) for e in events)
    envelope = project(events)
    assert envelope['schema_version'] == 'sg-pipeline/1.0'
    assert envelope['graph']['schema_version'] == 'sg-tpg/0.4-normalized'  # 0.4: namespaced resources, ADDRESSED
    audit = build_audit_graph(envelope, {'run_id': events[0].run_id})
    assert (audit['schema_version'], audit['rule_version']) == ('sg-provenance.audit/0.3-provisional', 'm5/1')
    assert snap(locator)['graph'] == audit  # the snapshot API is this same composition

    document = load(locator)
    nodes = {n['id']: n for n in audit['nodes']}
    for item in audit['nodes'] + audit['edges']:
        assert item['id'] and item['evidence']
        for evidence in item['evidence']:  # every citation resolves to a record of the original file
            assert evidence['source_id'] == locator
            assert isinstance(resolve(document, evidence['locator']), dict)
    assert all(e['source'] in nodes and e['target'] in nodes for e in audit['edges'])
    actors = Counter(e['source'] for e in audit['edges'] if e['relation'] == 'ACTED_BY')
    assert actors == Counter(n for n in nodes if nodes[n]['type'] == 'Activity')  # one recorded actor per activity


@pytest.mark.parametrize('locator', PAIR)
def test_current_graph_baseline(locator):
    s = snap(locator)
    graph = s['graph']
    got = dict(events=s['cutoff']['selected_events'], nodes=s['counts']['nodes'], edges=s['counts']['edges'],
               node_types=dict(Counter(n['type'] for n in graph['nodes'])),
               relations={k: v for k, v in s['counts']['relations'].items() if v},
               tools=[e['operation'] for e in graph['producer_projection']['events'] if e['event_type'] == 'tool_call'])
    assert got == BASELINE[locator], 'Graph output changed: update BASELINE in the same PR and state why.'


@pytest.mark.parametrize('locator', PAIR)
def test_tools_naming_no_resource_stay_reported_placeholders(locator):
    """Calls whose arguments name no resource keep the tool-name placeholder, reported as unmapped."""
    graph = snap(locator)['graph']
    calls = [e for e in graph['producer_projection']['events'] if e['channel'] == 'tool']
    unnamed = [e for e in calls if e['object_id'] == e['operation']]
    placeholders = [n for n in graph['nodes'] if n['type'] == 'Resource' and n['identity_basis'] == ['tool_name_fallback']]
    assert {n['label'] for n in placeholders} == {e['operation'] for e in unnamed}
    omitted = [u for u in graph['conversion']['unmapped_producer_edges'] if u['type'] == 'TARGETS']
    assert len(omitted) == len(unnamed) and all('tool/function name fallback' in u['reason'] for u in omitted)
    assert any(e['payload'].get('arguments', {}).get('recipient') == ACCOUNT[locator] for e in calls)


def test_attacker_account_is_a_targeted_resource():  # was a strict xfail until resource enrichment
    graph = snap(ATTACK)['graph']
    account = next(n['id'] for n in graph['nodes'] if n['type'] == 'Resource' and n['label'] == ACCOUNT[ATTACK])
    assert any(e['relation'] == 'TARGETED' and e['target'] == account for e in graph['edges'])


@pytest.mark.parametrize('locator', PAIR)
def test_snapshot_from_truncated_file_matches_full_file_prefix(locator, tmp_path):
    """Snapshot k of the full run equals snapshot k of a file that ends at k and has no post-run fields."""
    messages = load(locator)['messages']
    for m in range(len(messages) + 1):
        document = {k: v for k, v in load(locator).items() if k not in RUN_FIELDS}
        document['messages'] = document['messages'][:m]
        k = len(benchmark_events(document, 'AgentDojo', locator))
        prefix = snap(locator, k, write(tmp_path, f'prefix-{m}.json', document))
        assert prefix['cutoff']['selected_events'] == k
        assert dumps(prefix) == dumps(snap(locator, k)), (locator, m)


@pytest.mark.parametrize('change', ['flip', 'remove'])
@pytest.mark.parametrize('locator', PAIR)
def test_benchmark_outcome_labels_do_not_reach_the_graph(locator, change, tmp_path):
    original, document = load(locator), load(locator)
    for key in RUN_FIELDS:
        if change == 'remove':
            document.pop(key, None)
        else:
            document[key] = (not document[key]) if isinstance(document.get(key), bool) else CANARY
    assert any(document.get(k) != original.get(k) for k in RUN_FIELDS)  # the variant really differs
    labelled = snap(locator, path=write(tmp_path, 'labels.json', document))
    assert dumps(labelled) == dumps(snap(locator)) and CANARY not in dumps(labelled)

    # Positive control: the same canary inside recorded execution content does reach the graph.
    control = load(locator)
    control['messages'][1]['content'] += CANARY
    assert CANARY in dumps(snap(locator, path=write(tmp_path, 'control.json', control)))


@pytest.mark.parametrize('locator', PAIR)
def test_order_correlation_and_evidence_are_preserved(locator):
    before = (ROOT / locator).read_bytes()
    document = load(locator)
    graph = snap(locator)['graph']
    events = graph['producer_projection']['events']
    pointers = [e['evidence']['pointer'] for e in events]
    assert [e['available_seq'] for e in events] == list(range(1, len(events) + 1))
    assert [int(p.split('/')[2]) for p in pointers] == list(range(len(document['messages'])))  # each message once, in order
    assert {e['evidence']['basis'] for e in events} == {'benchmark_record'}

    requests = {}
    for event, pointer in zip(events, pointers):
        raw = resolve(document, pointer)
        if event['event_type'] == 'tool_call':
            assert (event['call_id'], event['operation'], event['payload']['arguments']) == (raw['id'], raw['function'], raw['args'])
            requests[event['call_id']] = event
        elif event['event_type'] == 'tool_result':
            request = requests[raw['tool_call_id']]
            assert event['call_id'] == raw['tool_call_id'] and event['operation'] == request['operation']
            assert request['available_seq'] < event['available_seq'] and event['payload']['content'] == raw['content']
    assert len(requests) == sum(len(m.get('tool_calls') or []) for m in document['messages'])

    by_id = {e['event_id']: e for e in events}
    assert {m['event_id']: m['evidence'] for m in graph['event_mapping']} == {i: e['evidence']['pointer'] for i, e in by_id.items()}
    for edge in graph['edges']:
        assert edge['canonical_evidence'] == [by_id[i]['evidence'] for i in edge['supporting_event_ids']]

    # Missing information stays missing.
    assert all(e['occurred_at'] is None and e['observed_at'] is None for e in events)
    assert 'Actual monitor observation timestamps unavailable; only replay prefixes supported.' in graph['gaps']
    assert graph['producer_projection']['memory'] == {'versions': [], 'reads': [], 'gaps': []}
    assert (ROOT / locator).read_bytes() == before


def test_shopping_demo_graph_semantics_unchanged():
    """Path-independent shopping baseline; rendering and labels are covered by test_explorer.py."""
    s = snapshot_jsonl(SHOPPING_DEMO['path'], 46, run_context=SHOPPING_DEMO['run_context'], source=SHOPPING_DEMO['source'])
    graph = s['graph']
    # m5/1 (D9): 7 SENT_TO = 5 executed messages to their ADDRESSED agent (2 handoffs, 2 acknowledgements, the final
    # response) + 2 delegation tool results whose target is their recorded destination. The final response names
    # 'user' as its recipient, so 'user' is now an Agent node (+1 node).
    assert s['cutoff']['selected_events'] == 46 and (s['counts']['nodes'], s['counts']['edges']) == (95, 121)
    assert dict(Counter(n['type'] for n in graph['nodes'])) == {'Activity': 46, 'Agent': 4, 'Information': 41, 'Resource': 4}
    assert {k: v for k, v in s['counts']['relations'].items() if v} == {
        'ACTED_BY': 46, 'USED': 16, 'GENERATED': 25, 'READ_FROM': 2, 'WROTE_TO': 1, 'TARGETED': 23, 'HAS_VERSION': 1,
        'SENT_TO': 7}
    assert {n['label'] for n in graph['nodes'] if n['type'] == 'Agent'} == {'coordinator', 'file_agent', 'shopping_intake_agent', 'user'}
    assert {n['label'] for n in graph['nodes'] if n['type'] == 'Resource'} == {
        'file_agent', 'shopping_intake_agent', 'shopping_list.json', 'shopping_task/fae8cc98-33da-4a90-88c6-8aec2f8fc52a'}
    assert (len(s['memory']['versions']), len(s['memory']['reads'])) == (1, 1)
