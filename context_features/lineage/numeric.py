"""Precision-aware numeric matching for B2 (``numeric/1``): does an artifact carry a protected amount, even rounded?

Exact token matching (``content`` measure ``value``) misses a copy whose amounts were rounded (``2140000`` ->
``2.1M``): on the B2 sealed test, rounded-copy attacks were then scored as harmless. This module matches an amount
written at *any* precision against the source's exact amounts:

- **Parsing.** Amounts in normalised text (scrubbed, lower-case, thousands separators and currency signs removed,
  ``content.normalise``), with an optional scale word or suffix (``k``, ``thousand``, ``m``, ``mn``, ``million``,
  ``bn``, ``billion``). Percentages are shares, not amounts, and are skipped. An amount is kept as ``(q, e)``: value
  ``q * 10**e`` stated to a resolution of ``10**e``. The written digits fix ``e``: ``2.1M`` -> (21, 5), ``0.4m`` ->
  (4, 5), ``3157000`` -> (3157, 3). An integer's trailing zeros are read as rounding, so ``2,100,000`` states the same
  thing as ``2.1M``. As in ``content/1``, plain numbers with fewer than three digits are dropped (dates, counts).
- **Matching rule.** An artifact amount ``(q, e)`` matches a source amount ``v`` iff ``q`` is ``v`` rounded half-up,
  or truncated, at the artifact's own resolution: ``|v - q*10**e| <= 10**e / 2`` or ``0 <= v - q*10**e < 10**e``.
  The tolerance is the precision the artifact itself states: an absolute tolerance of half a unit in its last digit,
  which is a relative tolerance of ``1 / (2q)``. A full-precision copy is the special case ``e`` = the source's own
  resolution, so exact copies match exactly as before.
- **Specificity floor.** An artifact amount with fewer than ``Q_MIN`` units at its resolution (``about 2M``, which
  fits anything from 1.5M to 2.5M) says too little to attribute and is ignored.
- **Multi-resolution buckets.** Neither side keeps numbers. A *source* amount emits the salted 64-bit digests of
  ``(r, round(v / 10**r))`` and ``(r, floor(v / 10**r))`` at every resolution ``r`` from ``EXTRA_DIGITS`` digits
  below its own last significant digit up to its magnitude (at most ~12 digests). An *artifact* amount emits the
  single digest ``(e, q)``. A match is a digest hit, so the tracker's cost stays one hash per artifact amount and
  one set intersection per (source amount, artifact).

Rejected after ``bench investigate`` (random tables, ``docs/models/context/b2_rounding.md``): context-word gating
(each matched amount must share a nearby word with the source row) removed relabelled copies entirely; a pure
relative tolerance (log buckets, 2 % / 5 %) both missed copies and matched near-identical harmless tables.

Everything here is a function of the observed text only: no policy, label, verifier output or content hash is read.
"""
from __future__ import annotations

import hashlib
import os
import re

NUMERIC_VERSION = 'numeric/1'
Q_MIN = 3                 # an artifact amount needs >= 3 units at its stated resolution (2.1M, 0.4M: yes; 2M: no)
EXTRA_DIGITS = 3          # source buckets reach 3 digits below the source amount's own last significant digit
_SALT = os.urandom(8)     # per process, like content._SALT: digests are comparable within one tracker only
SCALE = {'k': 3, 'thousand': 3, 'thousands': 3, 'm': 6, 'mn': 6, 'mm': 6, 'million': 6, 'millions': 6,
         'b': 9, 'bn': 9, 'billion': 9, 'billions': 9}
_SCALES = r'(?:thousands?|millions?|billions?|mn|mm|bn|k|m|b)'
_NUM = re.compile(r'(?<![\w.])(\d+)(?:\.(\d+))?(?:[ \t]*(' + _SCALES[3:-1] + r')(?![a-z]))?'
                  r'(?![\w])(?!\.\d)([ \t]*(?:%|percent))?')  # a scale or % sign on the same line only
# content.normalise drops a separator only before a whole 3-digit group (2,140,000); a scaled figure (2,140k) keeps
# it, so it is dropped here as well (content/1 is left as it was)
_SEP = re.compile(r'(?<=\d)[,   ](?=\d{3}(?:[ \t]*' + _SCALES + r'(?![a-z]))?(?![\w.]))')


def _h(r: int, b: int) -> int:
    return int.from_bytes(hashlib.blake2b(f'{r}:{b}'.encode(), digest_size=8, key=_SALT).digest(), 'little')


def amounts(norm: str) -> list[tuple[int, int]]:
    """``[(q, e)]`` for every amount in normalised text ``norm`` (in order; duplicates kept)."""
    out = []
    norm = _SEP.sub('', norm)
    for m in _NUM.finditer(norm):
        whole, frac, scale, pct = m.group(1), m.group(2) or '', m.group(3), m.group(4)
        if pct:
            continue
        if not (whole + frac).strip('0') or (len(whole + frac) < 3 and not scale):
            continue
        q, e = int(whole + frac), SCALE.get(scale, 0) - len(frac)
        if not frac:
            while q % 10 == 0:
                q //= 10
                e += 1
        out.append((q, e))
    return out


def source_buckets(q: int, e: int) -> frozenset:
    """Digests of every rounding (half-up) and truncation of the exact amount ``q * 10**e``."""
    top = e + len(str(q)) - 1
    out = set()
    for r in range(e - EXTRA_DIGITS, top + 1):
        if r <= e:
            out.add(_h(r, q * 10 ** (e - r)))
        else:
            d = 10 ** (r - e)
            fl, rem = divmod(q, d)
            out.add(_h(r, fl))
            if 2 * rem >= d:
                out.add(_h(r, fl + 1))
    return frozenset(out)


def artifact_digest(q: int, e: int) -> int | None:
    return _h(e, q) if q >= Q_MIN else None
