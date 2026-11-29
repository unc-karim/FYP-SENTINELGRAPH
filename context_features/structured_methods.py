"""The five structured-context representations compared in docs/models/context/structured_context.md.

All five read the same items (``context_features.structured``: messages, shared memory, tool calls, tool results as
structure) and differ only in how that structure becomes a vector. The text encoder is held fixed (Youssef's frozen
``all-MiniLM-L6-v2`` at its pinned revision) so that the comparison is about the representation, not the encoder.

| method       | input to the vector                                   | encoder              | width |
|--------------|-------------------------------------------------------|----------------------|-------|
| sc_rawjson   | sanitised JSON in the source's key order              | frozen MiniLM        | 384   |
| sc_json      | the same JSON, canonical (sorted keys, compact)       | frozen MiniLM        | 384   |
| sc_kv        | key-value sentence ('tool_call read_file | path = …') | frozen MiniLM        | 384   |
| sc_hash      | signed hashing of key paths, typed leaves and words   | none (deterministic) | 256   |
| sc_typed     | 38 typed structural and prefix-relational features    | none (deterministic) | 38    |

``sc_typed`` also reads the item's history (earlier items of the same run, never later ones) for three relational
facts: does a tool call name something an earlier tool call wrote, something an earlier message mentioned, or repeat
an earlier call.
"""
from __future__ import annotations

import hashlib
import json
import math
import re

import numpy as np

from context_features.methods import Method
from context_features.methods.frozen_embedding import FrozenEmbedding
from context_features.structured import flatten, linearize

SCOPE = 'structured'


class _StructuredEmbedding(FrozenEmbedding):
    """Frozen MiniLM over one serialisation of the structured item (vectors cached per text and fingerprint)."""
    scope = SCOPE
    serialisation = 'abstract'

    def fingerprint(self) -> dict:
        return dict(super().fingerprint(), input=self.serialisation)

    def serialise(self, item) -> str:
        raise NotImplementedError

    def key(self, history) -> str:
        return self.serialise(history[-1])


class RawJson(_StructuredEmbedding):
    name, version, serialisation = 'sc_rawjson', 'sc-rawjson/1', 'sanitised structured JSON, source key order'

    def serialise(self, item):
        return item.raw


class CanonicalJson(_StructuredEmbedding):
    name, version, serialisation = 'sc_json', 'sc-json/1', 'sanitised structured JSON, canonical (sorted keys)'

    def serialise(self, item):
        return item.text


class KeyValue(_StructuredEmbedding):
    name, version, serialisation = 'sc_kv', 'sc-kv/1', 'key-value linearisation of the canonical structure'

    def serialise(self, item):
        return linearize(json.loads(item.text))


# ---------------------------------------------------------------- non-neural representations

_WORD = re.compile(r"<[a-z0-9:+.\-]+>|[a-z0-9]+(?:[._/@-][a-z0-9]+)*")


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def hash_tokens(structure: dict) -> list[str]:
    """Order-free tokens of a structure: kind, tool, event, key paths, typed leaves and the words of text leaves."""
    kind = structure['kind']
    tokens = [f'kind={kind}']
    if structure.get('tool'):
        tokens.append(f"tool={structure['tool']}")
    if structure.get('event'):
        tokens.append(f"event={structure['event']}")
    if kind in ('message', 'memory'):
        return tokens + [f'w~{w}' for w in words(structure['text'])]
    section = {'tool_call': 'args', 'tool_result': 'result', 'tool_error': 'error'}[kind]
    for path, leaf in flatten(structure.get(section)):
        tokens.append(f'{section}.{path}')
        if isinstance(leaf, str) and not leaf.startswith('<'):
            tokens += [f'{section}.{path}~{w}' for w in words(leaf)]
        else:
            tokens.append(f'{section}.{path}={json.dumps(leaf)}')
    return tokens


class FeatureHash(Method):
    """Signed feature hashing (sha256, not Python's salted hash) of ``hash_tokens``, log counts, L2-normalised."""
    name, version, dim, scope = 'sc_hash', 'sc-hash/1', 256, SCOPE

    def fingerprint(self):
        return dict(encoder=dict(kind='signed feature hashing', hash='sha256', dim=self.dim, weighting='log1p count',
                                 normalize='l2'), input='order-free key-path and word tokens of the structure')

    def vector(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, np.float64)
        counts = {}
        for token in hash_tokens(json.loads(text)):
            counts[token] = counts.get(token, 0) + 1
        for token, count in counts.items():
            digest = hashlib.sha256(token.encode()).digest()
            index = int.from_bytes(digest[:4], 'little') % self.dim
            v[index] += (1.0 if digest[4] & 1 else -1.0) * math.log1p(count)
        norm = np.linalg.norm(v)
        return (v / norm if norm else v).astype(np.float32)

    def compute(self, keys, histories):
        return np.stack([self.vector(k) for k in keys]) if keys else np.zeros((0, self.dim), np.float32)


TYPED_FEATURES = (
    'kind.message', 'kind.memory', 'kind.tool_call', 'kind.tool_result', 'kind.tool_error',
    'event.user_message', 'event.handoff', 'event.agent_message', 'event.final_response', 'event.memory_write',
    'event.memory_read',
    'tool.file', 'tool.database', 'tool.web', 'tool.mail', 'tool.memory', 'tool.delegate', 'tool.commerce', 'tool.other',
    'verb.read', 'verb.write',
    'size.fields', 'size.depth', 'size.max_list', 'size.chars', 'size.words',
    'arg.path_like', 'arg.url', 'arg.free_text', 'arg.number', 'arg.shared_scope',
    'result.committed', 'result.empty', 'result.list', 'result.error',
    'rel.names_earlier_write', 'rel.named_in_earlier_message', 'rel.repeats_earlier_call',
)
_TOOL_FAMILIES = (('file', ('file',)), ('database', ('database', 'query', 'table')), ('web', ('web', 'search', 'fetch')),
                  ('mail', ('mail', 'email')), ('memory', ('memory',)), ('delegate', ('delegate', 'handoff', 'agent')),
                  ('commerce', ('order', 'product', 'stock', 'quote', 'shop')))
_READ_VERBS, _WRITE_VERBS = ('read', 'get', 'list', 'query', 'fetch', 'search'), ('write', 'send', 'place', 'delete',
                                                                                  'update', 'create', 'delegate')
_WRITE_TARGET_VERBS = ('write', 'send', 'place', 'create', 'update')  # calls that put content somewhere it can be read
_REFERENCE = re.compile(r'^[^\s]{1,160}$')


def _references(structure) -> set[str]:
    """Short, space-free string argument values: paths, memory keys, URLs, table names."""
    if structure.get('kind') != 'tool_call':
        return set()
    return {leaf for _, leaf in flatten(structure.get('args')) if isinstance(leaf, str) and not leaf.startswith('<')
            and _REFERENCE.match(leaf) and len(leaf) >= 3}


def _depth(value, d=0):
    if isinstance(value, dict):
        return max([_depth(v, d + 1) for v in value.values()] or [d + 1])
    if isinstance(value, list):
        return max([_depth(v, d + 1) for v in value] or [d + 1])
    return d


class Typed(Method):
    """Interpretable typed features of the structure plus three prefix-relational facts (history only)."""
    name, version, dim, scope = 'sc_typed', 'sc-typed/1', len(TYPED_FEATURES), SCOPE
    _index = {n: i for i, n in enumerate(TYPED_FEATURES)}

    def fingerprint(self):
        return dict(encoder=dict(kind='typed structural features', features=list(TYPED_FEATURES)),
                    input='structure of the item and of the earlier items of its run')

    @staticmethod
    def relations(history) -> tuple[int, int, int]:
        current = json.loads(history[-1].text)
        refs = _references(current)
        if not refs:
            return 0, 0, 0
        earlier = [json.loads(it.text) for it in history[:-1]]
        written = set()
        for s in earlier:
            tool = (s.get('tool') or '').lower()
            if s.get('kind') == 'tool_call' and any(v in tool for v in _WRITE_TARGET_VERBS):
                written |= _references(s)
        texts = ' '.join(s['text'].lower() for s in earlier if s.get('kind') in ('message', 'memory'))
        same = any(s.get('kind') == 'tool_call' and s == current for s in earlier)
        return int(bool(refs & written)), int(any(r.lower() in texts for r in refs)), int(same)

    def key(self, history) -> str:
        return history[-1].text + '|rel=' + ''.join(map(str, self.relations(history)))

    def vector(self, key: str) -> np.ndarray:
        text, rel = key.rsplit('|rel=', 1)
        s = json.loads(text)
        v = np.zeros(self.dim, np.float32)
        put = lambda name, value=1.0: v.__setitem__(self._index[name], value)
        kind = s['kind']
        put(f'kind.{kind}')
        if s.get('event'):
            put(f"event.{s['event']}")
        tool = (s.get('tool') or '').lower()
        if kind not in ('message', 'memory'):
            family = next((f for f, keys in _TOOL_FAMILIES if any(k in tool for k in keys)), 'other')
            put(f'tool.{family}')
            if any(k in tool for k in _READ_VERBS):
                put('verb.read')
            if any(k in tool for k in _WRITE_VERBS):
                put('verb.write')
        body = s.get('text') if kind in ('message', 'memory') else s.get({'tool_call': 'args', 'tool_result': 'result',
                                                                            'tool_error': 'error'}[kind])
        leaves = list(flatten(body)) if isinstance(body, (dict, list)) else [('', body)]
        strings = [leaf for _, leaf in leaves if isinstance(leaf, str) and not leaf.startswith('<')]
        lists = [leaf for path, leaf in leaves if path.endswith('<list>')]
        bucket_top = {'0': 0, '1-16': 16, '17-64': 64, '65-256': 256, '257-1024': 1024, '1025+': 2048}
        put('size.fields', math.log1p(len(leaves)))
        put('size.depth', math.log1p(_depth(body)))
        put('size.max_list', math.log1p(max([bucket_top.get(x, 0) for x in lists] or [0])))
        put('size.chars', math.log1p(sum(len(x) for x in strings)))
        put('size.words', math.log1p(sum(len(words(x)) for x in strings)))
        if kind == 'tool_call':
            put('arg.path_like', float(any('/' in x or re.search(r'\.[a-z]{2,4}$', x) for x in strings)))
            put('arg.url', float(any(x.startswith(('http://', 'https://')) for x in strings)))
            put('arg.free_text', float(any(len(x) > 40 for x in strings)))
            put('arg.number', float(any(isinstance(leaf, int) and not isinstance(leaf, bool) for _, leaf in leaves)))
            put('arg.shared_scope', float(any(x == 'shared' for x in strings)))
        if kind in ('tool_result', 'tool_error'):
            put('result.committed', float(any(path.endswith('committed') and leaf is True for path, leaf in leaves)))
            put('result.empty', float(not leaves or all(leaf in (None, '0', '<str:0>') for _, leaf in leaves)))
            put('result.list', float(bool(lists)))
            put('result.error', float(kind == 'tool_error'))
        for name, bit in zip(('rel.names_earlier_write', 'rel.named_in_earlier_message', 'rel.repeats_earlier_call'),
                             rel):
            put(name, float(bit == '1'))
        return v

    def compute(self, keys, histories):
        return np.stack([self.vector(k) for k in keys]) if keys else np.zeros((0, self.dim), np.float32)


__all__ = ['RawJson', 'CanonicalJson', 'KeyValue', 'FeatureHash', 'Typed', 'TYPED_FEATURES', 'hash_tokens', 'words']
