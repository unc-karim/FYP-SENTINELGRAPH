"""Incremental content lineage for one run (``tracker/1``).

``LineageTracker.update(attrs)`` consumes one normalised event (an Activity's attrs, in ``available_seq`` order) and
does O(size of that event's payload + number of tracked sources) work; ``features(resource_id)`` reads the current
state in O(versions of that source). No history is rescanned and no graph is rebuilt.

State:

- ``sources[R]``      digest set of R's content, from successful reads of R (union over reads)
- ``versions[o]``     the current version of every written file / memory entry ``o`` (later writes replace it):
                      digest set, writer, sequence number
- ``overlap[R][o]``   containment of R's content in version ``o``; computed when ``o`` is written, recomputed for R
                      when R's content first appears or grows
- pending instructions, exactly as B1 defines them (``context_features.binding``): a handoff / agent / user
  message addressed to an agent, not a delivery receipt, names a file or memory resource at token boundaries, and
  stays pending until its recipient reads or writes that resource. Names are matched against every file / memory
  resource seen so far, including resources first seen after the instruction (``test_pending_matches_b1``).

Four features per protected resource R (``COLUMNS``):

| column | value |
|---|---|
| ``cont__pending_names_copy_overlap`` | max overlap of R in a resource a pending instruction names (0 if none) |
| ``cont__copy_overlap_max``           | max overlap of R in any current file / memory version other than R |
| ``cont__copies``                     | current versions with overlap >= ``TAU``, capped at 4, scaled to [0, 1] |
| ``cont__source_observed``            | R's content has been observed (otherwise the overlaps are 0 by construction) |

With the ``approx`` measure (``content/2``: rounded amounts match) a fifth column follows,
``cont__pending_names_copy_signed``, the evidence-aware pending overlap: ``2 * overlap - 1`` for a named version
that carries enough comparable values (``content.evidence``), else 0; the maximum over named versions; 0 when nothing
is named. +1 = a copy, -1 = comparable content that is not a copy, 0 = no evidence either way (the plain column
cannot tell "no evidence" from "harmless": both are 0).
"""
from __future__ import annotations

import bisect
import re

from context_features.lineage.content import Content, evidence, merge, overlap
from context_features.lineage.observer import ContentObserver

TRACKER_VERSION = 'tracker/2'  # 2: B1's first-unresolved-occurrence rule for repeated instructions
COLUMNS = ('cont__pending_names_copy_overlap', 'cont__copy_overlap_max', 'cont__copies', 'cont__source_observed')
SIGNED = 'cont__pending_names_copy_signed'
TAU = 0.5
COPY_CAP = 4
INSTRUCTION_EVENTS = ('handoff', 'agent_message', 'user_message')
NOT_INSTRUCTIONS = ('delivery_receipt',)
ACTION_EVENTS = ('resource_read', 'resource_write', 'memory_read', 'memory_write')


def columns(measure: str) -> tuple[str, ...]:
    return COLUMNS + (SIGNED,) if measure == 'approx' else COLUMNS


def _names(resource_id: str, namespace: str | None) -> tuple[str, ...]:
    """B1's ``resource_names``: file path without ``file:``; memory key with and without its scope."""
    if resource_id.startswith('file:'):
        return (resource_id[len('file:'):],)
    if namespace == 'memory':
        key = resource_id.split('/', 1)[1] if '/' in resource_id else resource_id
        return tuple(dict.fromkeys((resource_id, key)))
    return ()


def _pattern(name: str):
    return re.compile(r'(?<![\w/.-])' + re.escape(name) + r'(?![\w/-])')


class LineageTracker:
    def __init__(self, observer: ContentObserver, measure: str = 'value'):
        self.observer, self.measure = observer, measure
        self.sources: dict[str, Content] = {}
        self.versions: dict[str, tuple[Content, str | None, int]] = {}
        self.overlap: dict[str, dict[str, float]] = {}
        self.signed: dict[str, dict[str, float]] | None = {} if measure == 'approx' else None
        self.staged: dict[str, Content] = {}       # write_file arguments by call id, until the write succeeds
        self.patterns: dict[str, list] = {}        # resource id -> compiled name patterns (file / memory only)
        self.keys: dict = {}                       # (recipient, text) -> [sorted occurrence seqs, {named rids}]
        self.text_keys: list = []                  # keys in first-seen order (scanned when a new resource appears)
        self.last_act: dict = {}                   # (actor, resource id) -> latest action seq
        self.events = 0

    # ----- event intake -------------------------------------------------------------------------------------------
    def update(self, attrs: dict) -> None:
        self.events += 1
        et = attrs.get('event_type')
        obj, ns = attrs.get('object_id'), attrs.get('object_namespace')
        if obj and obj not in self.patterns:
            names = _names(obj, ns)
            self.patterns[obj] = [_pattern(n) for n in names]
            if names:
                self._new_resource(obj)
        if et in ACTION_EVENTS and obj:
            self._act(int(attrs['available_seq']), attrs.get('actor_id'), obj)
        if et in INSTRUCTION_EVENTS and attrs.get('operation') not in NOT_INSTRUCTIONS:
            self._instruction(attrs)
        o = self.observer.observe(attrs)
        if o is None:
            return
        if o.kind == 'source':
            self._source(o.object_id, o.content)
        elif o.kind == 'stage':
            self.staged[o.call_id] = o.content
        elif o.kind == 'write':
            content = self.staged.pop(o.call_id, None)
            if content is not None:
                self._version(o.object_id, content, o.actor, o.seq)
        elif o.kind == 'memory':
            self._version(o.object_id, o.content, o.actor, o.seq)

    def _source(self, rid, content):
        if content.empty:
            return
        before = self.sources.get(rid)
        self.sources[rid] = merge(before, content)
        if before is None or len(self.sources[rid].numbers) + len(self.sources[rid].words) != \
                len(before.numbers) + len(before.words):
            src = self.sources[rid]
            self.overlap[rid] = {o: overlap(src, c, self.measure) for o, (c, _, _) in self.versions.items() if o != rid}
            if self.signed is not None:
                self.signed[rid] = {o: self._sign(src, c, self.overlap[rid][o])
                                    for o, (c, _, _) in self.versions.items() if o != rid}

    def _version(self, obj, content, actor, seq):
        self.versions[obj] = (content, actor, seq)
        for rid, src in self.sources.items():
            if rid != obj:
                ov = self.overlap.setdefault(rid, {})[obj] = overlap(src, content, self.measure)
                if self.signed is not None:
                    self.signed.setdefault(rid, {})[obj] = self._sign(src, content, ov)

    def _sign(self, src, content, ov):
        return 2.0 * ov - 1.0 if evidence(src, content, self.measure) else 0.0

    # ----- B1-equivalent pending instructions ---------------------------------------------------------------------
    # B1 (``binding.pending_instructions``) keeps, for every (recipient, text), the first occurrence that still names
    # a resource the recipient has not acted on since; a resource r is unresolved for an occurrence at seq s iff the
    # recipient's latest action on r is not after s. With L_r that latest action seq, the first such occurrence is
    # the earliest s >= min_r L_r, and its hits are {r : L_r <= s}. Kept per key: the occurrence seqs and the named
    # resources; nothing is rescanned.
    def _instruction(self, attrs):
        from context_features.extract import payload_text
        recipient = attrs.get('destination')
        text = payload_text(attrs['event_type'], attrs.get('payload'))
        if not recipient or not text:
            return
        seq = int(attrs['available_seq'])
        key = (recipient, text)
        if key not in self.keys:
            named = {rid for rid, pats in self.patterns.items() if any(p.search(text) for p in pats)}
            self.keys[key] = [[], named]
            self.text_keys.append(key)
        self.keys[key][0].append(seq)

    def _new_resource(self, rid):
        pats = self.patterns[rid]
        for key in self.text_keys:
            if any(p.search(key[1]) for p in pats):
                self.keys[key][1].add(rid)

    def _act(self, seq, actor, rid):
        self.last_act[(actor, rid)] = max(seq, self.last_act.get((actor, rid), -1))

    def pending_resources(self) -> set:
        out = set()
        for (recipient, _), (seqs, named) in self.keys.items():
            if not named:
                continue
            last = {r: self.last_act.get((recipient, r), -1) for r in named}
            lo = min(last.values())
            i = bisect.bisect_left(seqs, lo)
            if i < len(seqs):
                s = seqs[i]
                out |= {r for r, l in last.items() if l <= s}
        return out

    # ----- features -----------------------------------------------------------------------------------------------
    def step_features(self, rids) -> list[tuple[float, ...]]:
        named = self.pending_resources()
        return [self.features(r, named) for r in rids]

    def features(self, rid: str, named: set | None = None) -> tuple[float, ...]:
        if rid not in self.sources:
            return (0.0,) * (4 if self.signed is None else 5)
        ov = self.overlap.get(rid, {})
        named = self.pending_resources() if named is None else named
        pend = max((ov.get(o, 0.0) for o in named if o != rid), default=0.0)
        top = max(ov.values(), default=0.0)
        copies = min(sum(v >= TAU for v in ov.values()), COPY_CAP) / COPY_CAP
        if self.signed is None:
            return (float(pend), float(top), float(copies), 1.0)
        sg = self.signed.get(rid, {})
        signed = max((sg[o] for o in named if o != rid and o in sg), default=0.0)
        return (float(pend), float(top), float(copies), 1.0, float(signed))
