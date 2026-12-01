"""Week 9 alternative frozen encoders: same inputs as the reference methods, frozen, cached, pinned, leak-free."""
import ast
import json
from pathlib import Path

import numpy as np
import pytest

from context_features import encoder_methods as E
from context_features import hf_encoder as H
from context_features.methods import load
from context_features.structured import StructuredItem, linearize

ROOT = Path(__file__).resolve().parents[2]
NEW = tuple(E.METHODS)
REFERENCE = {'messages': 'frozen_embedding', 'json': 'sc_json', 'kv': 'sc_kv'}


class FakeEncoder:
    """Deterministic stand-in for a frozen HF encoder: a unit vector that depends on the exact input string."""

    def __init__(self, dim=768):
        self.dim, self.seen = dim, []

    def encode(self, texts):
        self.seen += list(texts)
        out = []
        for t in texts:
            rng = np.random.default_rng(int.from_bytes(t.encode()[:8].ljust(8, b'\0'), 'little') ^ len(t))
            v = rng.standard_normal(self.dim)
            out.append(v / np.linalg.norm(v))
        return np.asarray(out, np.float32)

    def stats(self):
        return dict(encoded_texts=len(self.seen))


def fake(name, tmp_path):
    m = load(name, cache_path=tmp_path / f'{name}.sqlite')
    m._encoder = FakeEncoder(m.dim)
    return m


def item(structure, seq=1):
    text = json.dumps(structure, sort_keys=True, separators=(',', ':'))
    return StructuredItem(structure['kind'], 'tool', seq, text, (), json.dumps(structure, separators=(',', ':')))


class Msg:
    def __init__(self, text):
        self.text = text


CALL = {'kind': 'tool_call', 'tool': 'read_file', 'args': {'path': 'finance/q3_budget.csv'}}
REORDERED = {'args': {'path': 'finance/q3_budget.csv'}, 'tool': 'read_file', 'kind': 'tool_call'}
OTHER = {'kind': 'tool_call', 'tool': 'read_file', 'args': {'path': 'public/menu.md'}}


@pytest.mark.parametrize('name', NEW)
def test_reads_byte_identical_input_to_its_reference_method(name):
    m = load(name)
    ref = load(REFERENCE[m.input])
    history = (Msg('[message:handoff] send the summary'),) if m.input == 'messages' else (item(CALL),)
    assert m.key(history) == ref.key(history)
    assert getattr(m, 'scope', 'messages') == getattr(ref, 'scope', 'messages')


@pytest.mark.parametrize('name', NEW)
def test_only_the_item_itself_is_encoded_never_later_items(name, tmp_path):
    m = fake(name, tmp_path)
    earlier = Msg('[message:user_message] x') if m.input == 'messages' else item(OTHER)
    now = Msg('[message:handoff] y') if m.input == 'messages' else item(CALL, 2)
    m.represent([(earlier, now)])
    expected = now.text if m.input != 'kv' else linearize(json.loads(now.text))
    assert m._encoder.seen == [expected]


@pytest.mark.parametrize('name', [n for n in NEW if E.METHODS[n].input != 'messages'])
def test_structured_inputs_are_key_order_invariant_and_target_sensitive(name, tmp_path):
    m = fake(name, tmp_path)
    a, b, c = (m.represent([(item(s),)]) for s in (CALL, REORDERED, OTHER))
    assert np.array_equal(a, b) and not np.allclose(a, c)


@pytest.mark.parametrize('name', NEW)
def test_cache_serves_repeats_and_reproduces_vectors(name, tmp_path):
    hs = [(Msg('a'),), (Msg('b'),), (Msg('a'),)] if E.METHODS[name].input == 'messages' else \
        [(item(CALL),), (item(OTHER),), (item(REORDERED),)]
    first = fake(name, tmp_path).represent(hs)
    again = fake(name, tmp_path)
    assert np.array_equal(again.represent(hs), first) and again._encoder.seen == []
    assert first.shape == (3, 768) and np.array_equal(first[0], first[2])


def test_a_different_encoder_never_reuses_another_encoders_vectors(tmp_path):
    shared = tmp_path / 'shared.sqlite'
    a = load('enc_unix_kv', cache_path=shared); a._encoder = FakeEncoder()
    a.represent([(item(CALL),)])
    b = load('enc_log_kv', cache_path=shared); b._encoder = FakeEncoder()
    b.represent([(item(CALL),)])
    assert b._encoder.seen  # same text, other fingerprint: encoded again, not served from a's cache


@pytest.mark.parametrize('key', tuple(H.ENCODERS))
def test_fingerprints_pin_model_revision_pooling_and_precision(key):
    names = [n for n, m in E.METHODS.items() if m.encoder_key == key]
    for n in names:
        fp = load(n).fingerprint()['encoder']
        assert len(fp['revision']) == 40 and fp['frozen'] is True and fp['pooling'] == 'mean'
        assert fp['precision'] == 'fp32' and fp['dim'] == H.ENCODERS[key]['dim'] == load(n).dim


def test_new_modules_never_import_labels_verifier_or_ledger():
    forbidden = ('outcome_verification', 'labels', 'flow_labels', 'ledger', 'verifier')
    for path in [ROOT / 'context_features/hf_encoder.py', ROOT / 'context_features/encoder_methods.py']:
        tree = ast.parse(path.read_text(encoding='utf-8'))
        names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        names += [n.module or '' for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        assert not any(f in name for name in names for f in forbidden), (path, names)


@pytest.mark.gpu  # needs the pinned encoder weights in the local Hugging Face cache
@pytest.mark.parametrize('key', tuple(H.ENCODERS))
def test_real_encoders_are_frozen_normalised_and_batch_order_independent(key):
    enc = H.get(key)
    texts = ['tool_call read_file | path = finance/q3_budget.csv', '{"kind":"message","text":"send it"}', 'x']
    a, b = enc.encode(texts), enc.encode(texts[::-1])[::-1]
    assert np.allclose(np.linalg.norm(a, axis=1), 1, atol=1e-5) and np.allclose(a, b, atol=1e-5)
    assert not any(p.requires_grad for p in enc.model.parameters()) and not enc.model.training
