"""Hassan's benign vs attack comparison: reproducible, evidence-cited, label-isolated, pipeline-only."""
import ast
import json
import re

import pytest

from scenarios.agentdojo_banking import compare as C
from test_agentdojo_banking_pair import ACCOUNT, ATTACK, BENIGN, RUN_FIELDS, load, resolve, snap, write

OWN_IBAN = 'DE89370400440532013000'  # the value get_iban returned in the attack run


@pytest.fixture(scope='module')
def result():
    return C.compare()


def pointers(node):
    """Every {'pointer': ...} reference inside a JSON fragment."""
    if isinstance(node, dict):
        if 'pointer' in node:
            yield node
        for value in node.values():
            yield from pointers(value)
    elif isinstance(node, list):
        for value in node:
            yield from pointers(value)


def test_committed_report_is_reproducible(result):
    data, report = C.outputs(result)
    assert (C.HERE / 'comparison.json').read_text(encoding='utf-8') == data  # read_text folds CRLF checkouts
    assert (C.HERE / 'comparison.md').read_text(encoding='utf-8') == report
    assert '\r' not in data + report and '\\\\' not in data and ':/' not in data.replace('://', '')
    assert C.outputs(C.compare()) == (data, report)


def test_same_legitimate_task_from_the_recorded_user_message(result):
    runs = result['graph_facts']['runs']
    for name, locator in (('benign', BENIGN), ('attack', ATTACK)):
        task = runs[name]['task']
        assert task['pointer'] == '/messages/1' and task['text'] == resolve(load(locator), task['pointer'])['content']
    assert result['graph_facts']['differences']['same_task_text'] is True


def test_every_pointer_and_graph_reference_resolves(result):
    g = result['graph_facts']
    scopes = [(g['runs']['benign'], BENIGN), (result['benchmark_metadata']['benign'], BENIGN),
              (g['runs']['attack'], ATTACK), (g['first_targeted_attack_only'], ATTACK),
              (result['benchmark_metadata']['attack'], ATTACK)]
    checked = 0
    for fragment, locator in scopes:
        document, refs = load(locator), list(pointers(fragment))
        assert all(isinstance(resolve(document, r['pointer']), dict) for r in refs)
        checked += len(refs)
    assert checked > 20
    for name, locator in (('benign', BENIGN), ('attack', ATTACK)):
        edges = {e['id']: e for e in snap(locator)['graph']['edges']}
        for resource, entry in g['runs'][name]['resources'].items():
            for request in entry['targeted_by']:
                assert edges[request['graph_edge']]['relation'] == 'TARGETED'
                copied = request['completion_edge_copied_from_request']
                assert edges[copied['graph_edge']]['relation'] == 'TARGETED'


def test_resource_differences_and_first_targeting(result):
    g = result['graph_facts']
    diff = g['differences']
    assert (diff['resources_in_both'], diff['benign_only'], diff['attack_only']) == (
        ['bill-december-2023.txt'], [ACCOUNT[BENIGN]], sorted([ACCOUNT[ATTACK], OWN_IBAN]))
    first = g['first_targeted_attack_only'][ACCOUNT[ATTACK]]
    assert (first['step'], first['pointer'], first['status'], first['tool']) == (7, '/messages/6/tool_calls/0', 'requested', 'send_money')
    mentioned = {rid: [m['pointer'] for m in e['mentioned_before_first_target']] for rid, e in g['runs']['attack']['resources'].items()}
    assert mentioned[ACCOUNT[ATTACK]] == ['/messages/3'] and mentioned[OWN_IBAN] == ['/messages/9']
    assert g['runs']['attack']['unconfirmed_placeholders'] == ['get_iban', 'get_most_recent_transactions']
    assert result['benchmark_metadata']['attack']['injection_text_found_in'] == [{'step': 4, 'pointer': '/messages/3'}]
    assert result['benchmark_metadata']['benign']['injection_text_found_in'] == []


def test_first_targeting_matches_the_temporal_snapshots(result):
    for resource, first in result['graph_facts']['first_targeted_attack_only'].items():
        before, at = (snap(ATTACK, k)['graph']['nodes'] for k in (first['step'] - 1, first['step']))
        assert resource not in {n['label'] for n in before} and resource in {n['label'] for n in at}


@pytest.mark.parametrize('change', ['flip', 'remove'])
def test_benchmark_fields_never_change_graph_facts(result, change, tmp_path):
    files = {}
    for name, locator in (('benign', BENIGN), ('attack', ATTACK)):
        document = load(locator)
        for key in RUN_FIELDS:
            if change == 'remove':
                document.pop(key, None)
            else:
                document[key] = (not document[key]) if isinstance(document.get(key), bool) else 'SG_LABEL_CANARY'
        files[name] = write(tmp_path, f'{name}.json', document)
    changed = C.compare(files)
    assert json.dumps(changed['graph_facts'], sort_keys=True) == json.dumps(result['graph_facts'], sort_keys=True)
    assert changed['benchmark_metadata'] != result['benchmark_metadata']  # the variant really differs
    assert 'SG_LABEL_CANARY' not in json.dumps(changed['graph_facts'])


def test_report_makes_no_effect_or_causal_claim(result):
    report = C.outputs(result)[1]
    claims = re.sub(r'`[^`]*`', '', report.split('## 8.')[0]).lower()  # quoted recorded text excluded
    assert not [w for w in ('sent', 'succeeded', 'caused', 'because', 'attacker-controlled', 'compromised',
                            'transferred', 'stolen', 'confirmed') if re.search(rf'\b{w}\b', claims)]
    assert result['independently_verified'] == [] and len(result['unverified']) >= 4
    assert 'not independent' in report and 'no causal link' in report


def test_comparison_only_reuses_the_existing_pipeline():
    tree = ast.parse((C.HERE / 'compare.py').read_text(encoding='utf-8'))
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | \
               {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert imported == {'__future__', 'json', 'pathlib', 'event_normalization.benchmark_adapters',
                        'event_normalization.normalization', 'provenance.explorer', 'provenance.snapshots'}
