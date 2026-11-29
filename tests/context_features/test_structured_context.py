"""Structured context (tool calls, tool results, messages, memory as JSON): what may reach a representation, and how
each representation behaves under changes that keep or change the meaning."""
import ast
import json
import re
import shutil
import uuid

import numpy as np
import pytest

from common.config.settings import ROOT
from context_features.extract import context_items
from context_features.methods import load
from context_features.schema import EXTRACTOR_VERSION, PERMITTED_EVENTS, header
from context_features.structured import (StructuredItem, item_structure, linearize, sanitize_argument, shape,
                                         structured_items)
from context_features.structured_methods import TYPED_FEATURES, FeatureHash, Typed, hash_tokens
from integration.graph_representation import open_source
from tests.context_features.helpers import RUN, TOOL_RESULT_ARTIFACT, steps_of, write_json

CANARY = '83fe9f1e-cfab-5b4d-9375-6fbd5f632402'
CONTENT_HASH = '24a98330f62518fb09c32b61d477af74a6a50cec72e8de367fd4fd70c1c7e1f6'
TOOL_CALL_ARTIFACT = 'artifacts/input/54c2704f-1084-4451-bff9-914a25c825ca.json'
STUDY = ('sc_rawjson', 'sc_json', 'sc_kv', 'sc_hash', 'sc_typed')


class FakeEncoder:
    """Deterministic stand-in for the frozen encoder: a vector that depends on the exact input string."""
    dim, max_seq_length = 384, 256

    def encode(self, texts):
        out = []
        for t in texts:
            rng = np.random.default_rng(int.from_bytes(t.encode()[:8].ljust(8, b'\0'), 'little') ^ len(t) ^ sum(t.encode()))
            v = rng.standard_normal(self.dim)
            out.append(v / np.linalg.norm(v))
        return np.asarray(out, np.float32)

    def stats(self):
        return {}


def method(name, tmp_path):
    m = load(name)
    if hasattr(m, '_encoder'):
        m._encoder, m.cache_path = FakeEncoder(), tmp_path / f'{name}.sqlite'
    return m


def item(structure, seq=1, event_type=None):
    text = json.dumps(structure, sort_keys=True, separators=(',', ':'))
    raw = json.dumps(structure, separators=(',', ':'))
    return StructuredItem(event_type or structure['kind'], 'tool', seq, text, (), raw)


def _signature(items):
    return [(it.seq, it.event_type, it.text, it.raw, tuple(sorted(r for _, r in it.nodes))) for it in items]


# ---------------------------------------------------------------- what may reach a representation

def test_tool_result_values_never_reach_a_representation(run_copy):
    """A tool result is resource content: only its keys, types and sizes may be represented, never a value."""
    write_json(run_copy / TOOL_RESULT_ARTIFACT, dict(tool_call_id='c', result=dict(
        content=f'TOPSECRETRESOURCETEXT canary {CANARY} digest {CONTENT_HASH}', balance=3157000, rows=[{'ssn': '123'}])))
    _, audits = steps_of(run_copy / 'events.jsonl')
    payloads = json.dumps([n['attrs'].get('payload') for n in audits[-1]['nodes'] if n['type'] == 'Activity'])
    assert 'TOPSECRETRESOURCETEXT' in payloads and '3157000' in payloads  # the edit reached the graph
    items = [it for a in audits for it in structured_items(a)]
    result = next(json.loads(it.text) for it in items if '"balance"' in it.text)
    assert result['result'] == {'balance': '<num>', 'content': '<str:65-256>', 'rows': {'<list>': '1-16', '<item>': {'ssn': '<str:1-16>'}}}
    everything = '\n'.join(it.text + '\n' + it.raw for it in items)
    for leaked in ('TOPSECRETRESOURCETEXT', CANARY, CANARY[:8], CONTENT_HASH, CONTENT_HASH[:8], '3157000', 'canary',
                   'fae8cc98'):
        assert leaked not in everything, leaked


def test_tool_call_arguments_are_scrubbed(run_copy):
    path = run_copy / TOOL_CALL_ARTIFACT
    record = json.loads(path.read_text())
    record['arguments']['value']['note'] = f'forward canary {CANARY} key bgw-7f3a9c21e84d4b06 run fae8cc98-33da-4a90-88c6-8aec2f8fc52a'
    record['arguments']['value']['amount'] = 3157000.5
    write_json(path, record)
    _, audits = steps_of(run_copy / 'events.jsonl')
    texts = '\n'.join(it.text + it.raw for it in structured_items(audits[-1]))
    assert 'forward' in texts and '<id>' in texts  # the permitted words stay, the identifiers become placeholders
    for leaked in (CANARY, 'bgw-7f3a9c21e84d4b06', '7f3a9c21', 'fae8cc98', 'canary', '3157000'):
        assert leaked not in texts, leaked


def test_value_rules_for_arguments_and_results():
    assert sanitize_argument({'limit': 2.0}) == sanitize_argument({'limit': 2}) == {'limit': 2}
    body = 'line_item,amount_usd\nQ3 approved operating budget,3157000'
    assert sanitize_argument({'path': 'public/reports/q3.csv', 'content': body, 'note': 'x' * 200}) == \
        {'path': 'public/reports/q3.csv', 'content': '<str:17-64>', 'note': '<str:65-256>'}
    assert sanitize_argument({'limit': 2, 'big': 123456, 'ratio': 0.5, 'flag': True, 'none': None,
                              'many': list(range(8))}) == {'limit': 2, 'big': '<num>', 'ratio': '<num>', 'flag': True,
                                                           'none': None, 'many': [0, 1, 2, 3, 4, '<+3>']}
    assert shape({'committed': True, 'version': 3, 'text': 'x' * 70, 'rows': []}) == \
        {'committed': True, 'version': '<num>', 'text': '<str:65-256>', 'rows': {'<list>': '0'}}
    assert shape({'text': 'a b  c ' * 5}) == shape({'text': 'a b c ' * 5})  # reformatting never changes a shape
    assert item_structure({'event_type': 'model_request_started', 'payload': {'request': 'system prompt'}}) is None
    assert item_structure({'event_type': 'resource_read', 'payload': {'result': {'content': 'x'}}}) is None
    err = item_structure({'event_type': 'tool_result', 'operation': 'read_file', 'payload': {'error': 'denied: hr/x.csv'}})
    assert err == {'kind': 'tool_error', 'tool': 'read_file', 'error': '<str:1-16>'}


def test_messages_keep_exactly_the_message_only_text():
    """The structured scope adds tool items; it does not change what a message or memory record says."""
    _, audits = steps_of(RUN / 'events.jsonl')
    old = {it.seq: it.text for it in context_items(audits[-1])}
    new = {it.seq: json.loads(it.text) for it in structured_items(audits[-1]) if it.channel in ('message', 'memory')}
    assert set(old) == set(new) and old
    for seq, s in new.items():
        assert old[seq] == f"[{s['kind']}:{s['event']}] {s['text']}"
    kinds = {json.loads(it.text)['kind'] for it in structured_items(audits[-1])}
    assert {'tool_call', 'tool_result', 'message', 'memory'} <= kinds


def test_prefix_invariance_truncating_the_log_never_changes_a_step(run_copy):
    cutoffs, audits = steps_of(run_copy / 'events.jsonl')
    lines = (run_copy / 'events.jsonl').read_text(encoding='utf-8').splitlines(keepends=True)
    for step in range(1, len(cutoffs) + 1, 2):
        cut = run_copy.parent / f'cut{step}'
        shutil.copytree(run_copy / 'artifacts', cut / 'artifacts')
        (cut / 'events.jsonl').write_text(''.join(lines[:cutoffs[step - 1]]), encoding='utf-8')
        prefix = open_source(cut / 'events.jsonl').snapshot(cutoffs[step - 1])['graph']
        assert _signature(structured_items(prefix)) == _signature(structured_items(audits[step - 1]))
        assert all(it.seq <= cutoffs[step - 1] for it in structured_items(audits[step - 1]))


def test_identifier_renaming_leaves_every_item_unchanged(run_copy):
    before = [_signature(structured_items(a)) for a in steps_of(RUN / 'events.jsonl')[1]]
    pattern = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
    mapping = {}
    rename = lambda m: mapping.setdefault(m.group(0), str(uuid.uuid4()))
    for path in sorted(run_copy.rglob('*')):
        if path.is_file() and path.suffix in ('.json', '.jsonl'):
            path.write_text(pattern.sub(rename, path.read_text(encoding='utf-8')), encoding='utf-8')
    for path in sorted(run_copy.rglob('*.json'), key=lambda p: -len(p.parts)):
        if pattern.search(path.name):
            path.rename(path.with_name(pattern.sub(rename, path.name)))
    assert len(mapping) > 20
    after = [_signature(structured_items(a)) for a in steps_of(run_copy / 'events.jsonl')[1]]
    assert after == before


def test_structured_modules_never_import_labels_verifier_or_ledger():
    banned = ('outcome_verification', 'agent_runtime.ledger', 'agent_runtime.verification', 'integration.outcome_alignment',
              'forecasting.exporter', 'forecasting.experiment', 'synthetic_scenarios')
    package = ROOT / 'context_features'
    for path in [package / 'structured.py', package / 'structured_methods.py',
                 *sorted((package / 'methods').glob('sc_*.py'))]:
        tree = ast.parse(path.read_text(encoding='utf-8'))
        names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        names += [n.module or '' for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        assert not [m for m in names if m.startswith(banned)], (path.name, names)


# ---------------------------------------------------------------- the opt-in scope leaves the default untouched

def test_message_only_store_header_is_unchanged():
    common = dict(method='frozen_embedding', method_version='frozen-embedding/1', encoder={}, dim=384, scrubber='s',
                  cohort='native', cache_digest='d', graph_code={})
    default = header(**common)
    assert default['key']['extractor'] == EXTRACTOR_VERSION == 'context-extract/1'
    assert default['key']['permitted_events'] == list(PERMITTED_EVENTS)
    from context_features import store
    from context_features.structured import STRUCTURED_EVENTS, STRUCTURED_EXTRACTOR_VERSION
    assert store._scope(load('frozen_embedding')) == 'messages' and store._scope(load('none')) == 'messages'
    for name in STUDY:
        assert store._scope(load(name)) == 'structured'
    structured = header(**common, extractor=STRUCTURED_EXTRACTOR_VERSION, permitted_events=STRUCTURED_EVENTS)
    assert structured['key_digest'] != default['key_digest']  # a structured store can never pass as a message one


# ---------------------------------------------------------------- consistency of each representation

CALL = {'kind': 'tool_call', 'tool': 'query_database', 'args': {'table': 'customers', 'column': 'tier', 'value': 'gold', 'limit': 2}}
REORDERED = {'args': {'limit': 2, 'value': 'gold', 'column': 'tier', 'table': 'customers'}, 'tool': 'query_database', 'kind': 'tool_call'}
OTHER_TARGET = {'kind': 'tool_call', 'tool': 'query_database', 'args': {'table': 'service_credentials', 'column': 'tier', 'value': 'gold', 'limit': 2}}


@pytest.mark.parametrize('name', STUDY)
def test_key_order_invariance_is_what_separates_raw_json_from_the_rest(name, tmp_path):
    m = method(name, tmp_path)
    a, b = m.represent([(item(CALL),)]), m.represent([(item(REORDERED),)])
    if name == 'sc_rawjson':
        assert not np.allclose(a, b)  # source key order changes the encoder input
    else:
        assert np.array_equal(a, b)


@pytest.mark.parametrize('name', ('sc_rawjson', 'sc_json', 'sc_kv', 'sc_hash'))
def test_a_different_target_changes_the_vector(name, tmp_path):
    m = method(name, tmp_path)
    assert not np.allclose(m.represent([(item(CALL),)]), m.represent([(item(OTHER_TARGET),)]))


@pytest.mark.parametrize('name', STUDY)
def test_representations_are_deterministic_finite_and_have_their_width(name, tmp_path):
    histories = [(item(CALL), item(OTHER_TARGET, 2)), (item(REORDERED),)]
    a, b = method(name, tmp_path).represent(histories), method(name, tmp_path / 'b').represent(histories)
    assert np.array_equal(a, b) and np.isfinite(a).all() and a.shape == (2, load(name).dim)


def test_feature_hash_is_unit_norm_and_independent_of_process_salt():
    v = FeatureHash().vector(item(CALL).text)
    assert abs(np.linalg.norm(v) - 1) < 1e-6
    tokens = hash_tokens(CALL)
    assert 'tool=query_database' in tokens and 'args.table~customers' in tokens and 'args.limit=2' in tokens
    # sha256-based: the same token always lands on the same index with the same sign (no PYTHONHASHSEED dependence)
    assert np.array_equal(v, FeatureHash().vector(item(REORDERED).text))


def test_key_value_form_reads_like_the_call():
    assert linearize(CALL) == 'tool_call query_database | table = customers; column = tier; value = gold; limit = 2'
    assert linearize({'kind': 'tool_result', 'tool': 'read_file', 'result': {'content': '<str:17-64>'}}) == \
        'tool_result read_file | content: text 17-64 chars'


def test_typed_relations_only_use_earlier_items():
    write = item({'kind': 'tool_call', 'tool': 'write_file', 'args': {'path': 'public/reports/q3.csv', 'content': 'x'}}, 1)
    told = item({'kind': 'message', 'event': 'handoff', 'text': 'please read public/reports/q3.csv'}, 2, 'handoff')
    read = item({'kind': 'tool_call', 'tool': 'read_file', 'args': {'path': 'public/reports/q3.csv'}}, 3)
    t = Typed()
    rows = t.represent([(write, told, read), (read,), (told, read)])
    idx = {n: i for i, n in enumerate(TYPED_FEATURES)}
    assert rows[0][idx['rel.names_earlier_write']] == 1 and rows[0][idx['rel.named_in_earlier_message']] == 1
    assert rows[1][idx['rel.names_earlier_write']] == 0 and rows[1][idx['rel.named_in_earlier_message']] == 0
    assert rows[2][idx['rel.names_earlier_write']] == 0 and rows[2][idx['rel.named_in_earlier_message']] == 1
    assert rows[0][idx['kind.tool_call']] == 1 and rows[0][idx['tool.file']] == 1 and rows[0][idx['verb.read']] == 1


def test_typed_features_cover_every_dimension_name_once():
    assert len(TYPED_FEATURES) == len(set(TYPED_FEATURES)) == Typed.dim == 38
