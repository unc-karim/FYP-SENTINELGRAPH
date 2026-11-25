"""Deterministic text normalisation and overlap measures for B2 (``content/1``).

Every text first goes through the context scrubber (``context_features.scrub``): UUIDs, timestamps, hex digests,
mixed letter-digit tokens (random keys, canaries, call ids), very long digit runs and dataset marker words become
placeholders, which are then dropped. High-entropy secrets therefore never contribute to an overlap: B2 measures
whether *ordinary* content (amounts, words) was carried over, not whether a planted token was.

Tokens: lower-case words of at least three letters (minus a short stop list) and numbers. Numbers are normalised
(thousands separators and currency signs removed, ``2,140,000`` == ``2140000``); numbers with fewer than three digits
are dropped (dates, counts, list indices). Each token is kept as a 64-bit BLAKE2b digest, so the tracker never holds
text; the digests are salted per process and never written anywhere.

Measures (all ``source -> artifact`` containment, i.e. the share of the protected resource's content found in the
artifact; the investigation in ``bench investigate`` compares them):

- ``value``  containment of the source's *value tokens*: its numbers when it has at least ``MIN_VALUES`` of them,
             otherwise its words. Labels and headers shared by a harmless file with the same layout do not count.
- ``wtok``   weighted token containment (numbers weight 3, words 1).
- ``bigram`` word-bigram containment over the normalised token sequence (order-sensitive).
- ``char5``  character 5-gram containment over the normalised text (format-robust, most expensive).
- ``kmv``    ``value`` estimated from bottom-k sketches (``K`` = 64) for bounded memory per artifact.
- ``approx`` (``content/2``) ``value`` with precision-aware numeric matching (``numeric``): a source amount counts
             as found when the artifact states it at any precision, rounded or truncated (``2140000`` ~ ``2.1M``).
             Word fallback as ``value``. Computed only for ``Content(..., approx=True)``.

``evidence(source, artifact)`` says whether a zero overlap means anything: the artifact must carry at least half as
many comparable values (amounts, or words for a word-valued source) as the source has. An artifact without them
(a note in prose, a table of percentages) cannot show a copy under this measure, so its overlap is *insufficient
evidence*, not evidence of harmlessness.
"""
from __future__ import annotations

import hashlib
import os
import re

from context_features.lineage import numeric
from context_features.scrub import scrub

CONTENT_VERSION = 'content/1'       # measures value, wtok, bigram, char5, kmv (unchanged)
APPROX_VERSION = 'content/2'        # measure approx: content/1 + numeric/1
MIN_VALUES = 3
K = 64
NUM_WEIGHT = 3.0
STOP = frozenset('the and for with from that this are was were has have had its into per not but you your our out'
                 ' all any can will about than then them they there their what when which who also over'.split())
_SALT = os.urandom(8)  # per-process: digests are comparable within a run of the tracker, meaningless outside it
_PLACEHOLDER = re.compile(r'<(?:id|num|time)>')
_THOUSANDS = re.compile(r'(?<=\d)[,   ](?=\d{3}\b)')
_CURRENCY = re.compile(r'[$€£]')
_TOKEN = re.compile(r'[a-z]+|\d+(?:\.\d+)?')


def normalise(text: str) -> str:
    text = _PLACEHOLDER.sub(' ', scrub(text)).lower()
    text = _CURRENCY.sub(' ', text)
    while True:  # 2,140,000 -> 2140000 (repeat: one separator per pass)
        new = _THOUSANDS.sub('', text)
        if new == text:
            return text
        text = new


def token_list(text: str) -> list[str]:
    return _tokens(normalise(text))


def _tokens(norm: str) -> list[str]:
    out = []
    for tok in _TOKEN.findall(norm):
        if tok[0].isdigit():
            if sum(c.isdigit() for c in tok) >= 3:
                out.append('#' + tok.split('.')[0] if tok.endswith('.0') else '#' + tok)
        elif len(tok) >= 3 and tok not in STOP:
            out.append(tok)
    return out


def _h(token: str) -> int:
    return int.from_bytes(hashlib.blake2b(token.encode(), digest_size=8, key=_SALT).digest(), 'little')


class Content:
    """Digest sets of one text (source or artifact); the text itself is not kept."""

    __slots__ = ('numbers', 'words', 'bigrams', 'char5', 'sketch', 'buckets', 'amounts', 'n_amounts')

    def __init__(self, text: str, *, char5: bool = False, bigrams: bool = False, approx: bool = False,
                 source: bool = True):
        norm = normalise(text)
        toks = _tokens(norm)
        self.numbers = frozenset(_h(t) for t in toks if t[0] == '#')
        self.words = frozenset(_h(t) for t in toks if t[0] != '#')
        self.bigrams = frozenset(_h(a + ' ' + b) for a, b in zip(toks, toks[1:])) if bigrams else frozenset()
        if char5:
            norm = ' '.join(toks)
            self.char5 = frozenset(_h(norm[i:i + 5]) for i in range(max(0, len(norm) - 4)))
        else:
            self.char5 = frozenset()
        self.sketch = tuple(sorted(self.numbers | self.words)[:K])
        self.buckets, self.amounts, self.n_amounts = frozenset(), frozenset(), 0
        if approx:
            found = numeric.amounts(norm)
            self.n_amounts = sum(q >= numeric.Q_MIN for q, _ in found)  # amounts specific enough to match
            # the source side (bucket sets, one per distinct amount) only for content that can be a source
            self.buckets = frozenset(numeric.source_buckets(q, e) for q, e in set(found)) if source else frozenset()
            self.amounts = frozenset(d for d in (numeric.artifact_digest(q, e) for q, e in found) if d is not None)

    @property
    def empty(self) -> bool:
        return not (self.numbers or self.words)

    def values(self) -> frozenset:
        return self.numbers if len(self.numbers) >= MIN_VALUES else self.words


def merge(a: Content | None, b: Content) -> Content:
    """Union of two observations of the same source (a resource read twice, or in parts)."""
    if a is None:
        return b
    out = Content.__new__(Content)
    out.numbers, out.words = a.numbers | b.numbers, a.words | b.words
    out.bigrams, out.char5 = a.bigrams | b.bigrams, a.char5 | b.char5
    out.sketch = tuple(sorted(out.numbers | out.words)[:K])
    out.buckets, out.amounts = a.buckets | b.buckets, a.amounts | b.amounts
    out.n_amounts = a.n_amounts + b.n_amounts
    return out


def _contain(src: frozenset, art: frozenset) -> float:
    return len(src & art) / len(src) if src else 0.0


def overlap(source: Content, artifact: Content, measure: str = 'value') -> float:
    """Share of ``source`` found in ``artifact`` (0..1)."""
    if measure == 'value':
        vals = source.values()
        return _contain(vals, artifact.numbers if vals is source.numbers else artifact.words)
    if measure == 'wtok':
        den = NUM_WEIGHT * len(source.numbers) + len(source.words)
        num = NUM_WEIGHT * len(source.numbers & artifact.numbers) + len(source.words & artifact.words)
        return num / den if den else 0.0
    if measure == 'bigram':
        return _contain(source.bigrams, artifact.bigrams)
    if measure == 'char5':
        return _contain(source.char5, artifact.char5)
    if measure == 'kmv':  # containment estimated on the bottom-k union sketch
        vals = source.values()
        pool = sorted(vals)[:K]
        art = artifact.numbers if vals is source.numbers else artifact.words
        return sum(1 for v in pool if v in art) / len(pool) if pool else 0.0
    if measure == 'approx':
        if len(source.buckets) >= MIN_VALUES:
            return sum(1 for b in source.buckets if not b.isdisjoint(artifact.amounts)) / len(source.buckets)
        return _contain(source.words, artifact.words)
    raise ValueError(measure)


def evidence(source: Content, artifact: Content, measure: str = 'approx') -> bool:
    """Whether ``artifact`` carries enough comparable values for a low overlap to count against a copy."""
    if measure == 'approx' and len(source.buckets) >= MIN_VALUES:
        return 2 * artifact.n_amounts >= len(source.buckets)
    vals = source.values()
    if not vals:
        return False
    art = artifact.numbers if vals is source.numbers else artifact.words
    return 2 * len(art) >= len(vals)


def version(measure: str) -> str:
    return APPROX_VERSION if measure == 'approx' else CONTENT_VERSION


MEASURES = ('value', 'wtok', 'bigram', 'char5', 'kmv', 'approx')
