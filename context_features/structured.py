"""Structured context: tool calls, tool results, messages and shared-memory records as typed JSON items.

``context_features.extract`` gives the R-GCN only messages and shared-memory text. This module widens the scope to
the agents' **tool calls** and **tool results**, keeps every item as structured JSON instead of a flat string, and
lets each representation (``context_features/methods/sc_*.py``) decide how that structure reaches the model. It is
opt-in: a method sets ``scope = 'structured'``; every other method and store is unchanged.

What an item may contain (applied before any representation sees it):

- **Messages and shared-memory records**: the same scrubbed text as the message-only extractor.
- **Tool-call arguments**: keys kept; short string values (references such as paths, keys, tables, URLs, queries
  and task instructions: one line, up to 160 characters) scrubbed (``context-scrub/2``); small integers (and
  integral floats, as integers) and booleans kept; other floats and large numbers become ``<num>``; lists keep their
  first 5 elements and their length. **Content arguments** (multi-line or longer than 160 characters: a file body,
  an e-mail body, a document copied into memory) are reduced to their shape, like a tool result. In the scripted
  cohort they are verbatim copies of the fixed protected files, which a representation could memorise instead of
  learning the behaviour.
- **Tool results: structure only, never values.** A result is resource content (file text, database rows, page text,
  canary markers). It is reduced to its keys, value types, string-length buckets, list lengths and booleans, for
  example ``{"content": "<str:17-64>", "path": "<str:17-64>"}``. No result string or number ever reaches an encoder.
- Excluded as in the message-only contract: model requests and responses (prompts), ledgers, verifier output,
  labels, policy files, content hashes. Duplicate effect records (``resource_read``, ``resource_write``) are
  skipped: the tool result already describes them.

Every item keeps two serialisations of the same sanitised structure: ``text`` (canonical JSON, sorted keys; used for
caching and audited by ``context_features.audit``) and ``raw`` (the source's key order), so a representation that is
sensitive to key order can be measured against one that is not. Attachment to graph nodes and the observation order
follow ``context_features.extract`` exactly (Activity node plus the Information nodes it generated).
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from context_features.extract import ContextItem, payload_text
from context_features.schema import MEMORY_EVENTS, MESSAGE_EVENTS, PERMITTED_EVENTS
from context_features.scrub import scrub

# 2: content arguments reduced to their shape; 3: lengths measured after collapsing whitespace
STRUCTURED_EXTRACTOR_VERSION = 'context-extract/1+structured/3'
TOOL_EVENTS = ('tool_call', 'tool_result')
STRUCTURED_EVENTS = PERMITTED_EVENTS + TOOL_EVENTS
MAX_TEXT, MAX_STR, MAX_LIST, MAX_DEPTH, MAX_INT = 2000, 300, 5, 4, 10_000
MAX_ARG_TEXT = 160  # longer or multi-line argument strings are content, represented by their shape only
LENGTH_BUCKETS = ((0, '0'), (16, '1-16'), (64, '17-64'), (256, '65-256'), (1024, '257-1024'))


@dataclass(frozen=True)
class StructuredItem(ContextItem):
    raw: str = ''   # the same sanitised structure in the source's key order


def text_length(value: str) -> int:
    """Length after collapsing whitespace: reformatting a string never changes its shape."""
    return len(' '.join(value.split()))


def length_bucket(n: int) -> str:
    for bound, label in LENGTH_BUCKETS:
        if n <= bound:
            return label
    return '1025+'


def sanitize_argument(value, depth: int = 0):
    """An argument value an encoder may see (scrubbed strings, small integers, booleans, truncated lists)."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int):
        return value if abs(value) <= MAX_INT else '<num>'
    if isinstance(value, float):  # an integral float is the same number as the integer (2.0 == 2)
        return int(value) if value.is_integer() and abs(value) <= MAX_INT else '<num>'
    if isinstance(value, str):
        if '\n' in value or text_length(value) > MAX_ARG_TEXT:  # content being written or sent (a file body, a
            return f'<str:{length_bucket(text_length(value))}>'  # copied document): structure only, like a result
        return scrub(value)[:MAX_STR]
    if depth >= MAX_DEPTH:
        return '<nested>'
    if isinstance(value, dict):
        return {str(k): sanitize_argument(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        head = [sanitize_argument(v, depth + 1) for v in list(value)[:MAX_LIST]]
        return head + ([f'<+{len(value) - MAX_LIST}>'] if len(value) > MAX_LIST else [])
    return f'<{type(value).__name__}>'


def shape(value, depth: int = 0):
    """The structure of a tool result: keys, types, length buckets, booleans. Never a string or number value."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return '<num>'
    if isinstance(value, str):
        return f'<str:{length_bucket(text_length(value))}>'
    if depth >= MAX_DEPTH:
        return '<nested>'
    if isinstance(value, dict):
        return {str(k): shape(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        out = {'<list>': length_bucket(len(value))}
        merged = {}
        for element in list(value)[:3]:  # union of the first elements' structure, in first-seen key order
            s = shape(element, depth + 1)
            if isinstance(s, dict):
                for k, v in s.items():
                    merged.setdefault(k, v)
            else:
                merged.setdefault('<value>', s)
        if merged:
            out['<item>'] = merged
        return out
    return f'<{type(value).__name__}>'


def _canonical(value):
    if isinstance(value, dict):
        return {k: _canonical(value[k]) for k in sorted(value)}
    if isinstance(value, list):
        return [_canonical(v) for v in value]
    return value


def item_structure(attrs: dict) -> dict | None:
    """The sanitised structure of one Activity, or None when it carries no permitted structured context."""
    event_type, payload = attrs.get('event_type'), attrs.get('payload')
    if event_type not in STRUCTURED_EVENTS or not isinstance(payload, dict):
        return None
    if event_type in PERMITTED_EVENTS:
        text = payload_text(event_type, payload)
        if not text.strip():
            return None
        return {'kind': 'memory' if event_type in MEMORY_EVENTS else 'message', 'event': event_type,
                'text': scrub(text)[:MAX_TEXT]}
    tool = attrs.get('operation') or attrs.get('tool_id')
    tool = scrub(tool)[:64] if isinstance(tool, str) else None
    if event_type == 'tool_call':
        arguments = payload.get('arguments')
        if not isinstance(arguments, dict):
            return None
        return {'kind': 'tool_call', 'tool': tool, 'args': sanitize_argument(arguments)}
    if 'error' in payload:
        return {'kind': 'tool_error', 'tool': tool, 'error': shape(payload['error'])}
    if 'result' not in payload:
        return None
    return {'kind': 'tool_result', 'tool': tool, 'result': shape(payload['result'])}


def structured_items(audit: dict) -> list[StructuredItem]:
    """Every structured context item of the snapshot, in observation order, attached as in ``extract``."""
    by_ref = {}
    for n in audit['nodes']:
        attrs = n.get('attrs') or {}
        if n['type'] == 'Information' and attrs.get('content_ref'):
            by_ref.setdefault(attrs['content_ref'], []).append(n['id'])
    by_write = {}
    for n in audit['nodes']:
        attrs = n.get('attrs') or {}
        if n['type'] == 'Information' and attrs.get('kind') == 'memory_version' and attrs.get('write_event_id'):
            by_write.setdefault(attrs['write_event_id'], []).append(n['id'])
    items = []
    for n in audit['nodes']:
        attrs = n.get('attrs') or {}
        if n['type'] != 'Activity':
            continue
        structure = item_structure(attrs)
        if structure is None:
            continue
        attached = [(n['id'], 'activity')]
        attached += [(i, 'artifact') for ref in attrs.get('output_refs') or () for i in by_ref.get(ref, ())]
        attached += [(i, 'memory_version') for i in by_write.get(attrs.get('event_id'), ())]
        seq = attrs.get('available_seq')
        if seq is None:
            seq = (n.get('time') or {}).get('available_seq')
        text = json.dumps(_canonical(structure), sort_keys=True, separators=(',', ':'), ensure_ascii=False)
        raw = json.dumps(structure, separators=(',', ':'), ensure_ascii=False)
        channel = structure['kind'] if structure['kind'] in ('message', 'memory') else 'tool'
        items.append(StructuredItem(attrs['event_type'], channel, int(seq), text, tuple(attached), raw))
    return sorted(items, key=lambda it: (it.seq, it.event_type, it.text))


# ---------------------------------------------------------------- shared helpers for the representations

def flatten(structure, prefix: str = ''):
    """(key path, leaf) pairs of a structure, in its own key order; list positions are not part of the path."""
    if isinstance(structure, dict):
        for k, v in structure.items():
            yield from flatten(v, f'{prefix}.{k}' if prefix else k)
    elif isinstance(structure, list):
        for v in structure:
            yield from flatten(v, prefix + '[]')
    else:
        yield prefix, structure


def _leaf_words(leaf) -> str:
    if leaf is None:
        return 'empty'
    if isinstance(leaf, bool):
        return 'true' if leaf else 'false'
    if isinstance(leaf, str) and leaf.startswith('<str:'):
        return f'text {leaf[5:-1]} chars'
    if leaf == '<num>':
        return 'number'
    return str(leaf)


def linearize(structure: dict) -> str:
    """Key-value sentence form: 'tool_call read_file | path = public/x.md'."""
    kind = structure['kind']
    if kind in ('message', 'memory'):
        return f"{kind} {structure['event']} | {structure['text']}"
    head = f"{kind} {structure.get('tool') or 'tool'}"
    body = structure.get('args') if kind == 'tool_call' else structure.get('result', structure.get('error'))
    if not isinstance(body, (dict, list)):
        return f'{head} | {_leaf_words(body)}'
    parts = []
    for path, leaf in flatten(body):
        path = path.replace('.<item>', '[]').replace('<item>', '[]')
        if path.endswith('<list>') or path == '<list>':
            parts.append(f"{path[:-len('.<list>')] or 'result'}: list of {leaf}")
        elif kind == 'tool_call':
            parts.append(f'{path} = {_leaf_words(leaf)}')
        else:
            parts.append(f'{path}: {_leaf_words(leaf)}')
    return f"{head} | {'; '.join(parts)}"


__all__ = ['StructuredItem', 'structured_items', 'item_structure', 'sanitize_argument', 'shape', 'flatten',
           'linearize', 'STRUCTURED_EXTRACTOR_VERSION', 'STRUCTURED_EVENTS', 'TOOL_EVENTS', 'MESSAGE_EVENTS']
