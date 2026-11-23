"""Permitted textual context of an audit-graph snapshot, attached to its nodes.

Input is one audit graph exactly as ``integration.graph_representation.audit_graph_at`` returns it for a decision
step, i.e. only what is observable at that step's cutoff. Nothing else is read: no ledger, verifier report, label,
policy file or later event. A context item is one permitted event (a message or a shared-memory record) with its
scrubbed text and the graph nodes it is attached to:

- the event's Activity node (``attrs.event_id``),
- Information nodes the event generated (``attrs.content_ref`` listed in the Activity's ``output_refs``),
- memory-version Information nodes the event wrote (``attrs.write_event_id``).

Identifiers are used only to *find* nodes inside one snapshot, never as content.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from context_features.schema import MEMORY_EVENTS, MESSAGE_EVENTS, PERMITTED_EVENTS, RECORD_EXCLUDED_KEYS
from context_features.scrub import scrub

MAX_CHARS = 2000  # per item, after scrubbing; bounds encoder cost and keeps every method on the same input


@dataclass(frozen=True)
class ContextItem:
    event_type: str
    channel: str          # 'message' | 'memory'
    seq: int              # available_seq: when the item became observable
    text: str             # scrubbed, prefixed with its channel and event type
    nodes: tuple = field(default=())  # ((node_id, role), ...) inside the snapshot it came from


def _content(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):  # multi-part chat content
        return ' '.join(p.get('text', '') if isinstance(p, dict) else str(p) for p in value)
    return ''


def _record_text(record) -> str:
    if not isinstance(record, dict):
        return ''
    parts = []
    for key in sorted(record):
        if key in RECORD_EXCLUDED_KEYS or key.endswith('_id') or key.endswith('_at'):
            continue
        value = record[key]
        if value is None or value == '':
            continue
        value = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
        parts.append(f'{key}: {value}')
    return '; '.join(parts)


def payload_text(event_type: str, payload) -> str:
    """Raw (unscrubbed) text of a permitted event's payload; '' when it carries none."""
    if event_type not in PERMITTED_EVENTS or not isinstance(payload, dict):
        return ''
    if event_type in MEMORY_EVENTS:
        return _record_text(payload.get('record'))
    for key in ('content', 'request'):
        text = _content(payload.get(key))
        if text:
            return text
    message = payload.get('message')
    return _content(message.get('content')) if isinstance(message, dict) else ''


def item_text(event_type: str, payload) -> str:
    raw = payload_text(event_type, payload)
    if not raw.strip():
        return ''
    channel = 'memory' if event_type in MEMORY_EVENTS else 'message'
    return f'[{channel}:{event_type}] ' + scrub(raw)[:MAX_CHARS]


def context_items(audit: dict) -> list[ContextItem]:
    """Every permitted context item of the snapshot, in observation order, with the node ids it attaches to."""
    nodes = audit['nodes']
    by_ref, by_write = {}, {}
    for n in nodes:
        if n['type'] != 'Information':
            continue
        attrs = n.get('attrs') or {}
        if attrs.get('content_ref'):
            by_ref.setdefault(attrs['content_ref'], []).append(n['id'])
        if attrs.get('kind') == 'memory_version' and attrs.get('write_event_id'):
            by_write.setdefault(attrs['write_event_id'], []).append(n['id'])
    items = []
    for n in nodes:
        attrs = n.get('attrs') or {}
        if n['type'] != 'Activity' or attrs.get('event_type') not in PERMITTED_EVENTS:
            continue
        text = item_text(attrs['event_type'], attrs.get('payload'))
        if not text:
            continue
        attached = [(n['id'], 'activity')]
        attached += [(i, 'artifact') for ref in attrs.get('output_refs') or () for i in by_ref.get(ref, ())]
        attached += [(i, 'memory_version') for i in by_write.get(attrs.get('event_id'), ())]
        seq = attrs.get('available_seq')
        if seq is None:
            seq = (n.get('time') or {}).get('available_seq')
        items.append(ContextItem(attrs['event_type'], 'memory' if attrs['event_type'] in MEMORY_EVENTS else 'message',
                                 int(seq), text, tuple(attached)))
    # Observation order; ties broken by content, never by identifiers (renaming must not reorder).
    return sorted(items, key=lambda it: (it.seq, it.event_type, it.text))


def node_slots(audit: dict, items: list[ContextItem]) -> tuple[list[int], list[int]]:
    """(node index, item index) pairs for the items whose nodes exist in this snapshot (node order = audit order)."""
    index = {n['id']: i for i, n in enumerate(audit['nodes'])}
    nodes, owners = [], []
    for j, item in enumerate(items):
        for node_id, _ in item.nodes:
            if node_id in index:
                nodes.append(index[node_id])
                owners.append(j)
    return nodes, owners


__all__ = ['ContextItem', 'context_items', 'node_slots', 'item_text', 'payload_text', 'MESSAGE_EVENTS']
