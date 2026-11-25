"""Identifier and marker scrubbing applied to every text before any context encoder sees it.

The scrubber is generic: it never reads the policy file, the ledger, the verifier or the labels, so it cannot use
knowledge of *which* content is protected. It replaces opaque identifiers (UUIDs, hashes, high-entropy tokens such as
canary values, run / session / group ids, timestamps) with typed placeholders, and removes dataset-construction marker
words that would never appear in real protected data. Renaming any opaque identifier therefore leaves the scrubbed
text, and every feature computed from it, unchanged.
"""
from __future__ import annotations

import re

SCRUBBER_VERSION = 'context-scrub/2'  # 2: a short prefix joined to a masked token is masked too (bgw-<id>)

# Dataset-construction artifacts: the synthetic cohorts mark protected content with these words.
MARKER_TERMS = ('canary',)

_UUID = re.compile(r'\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b')
_ISO_TIME = re.compile(r'\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?\b')
_HEX = re.compile(r'\b(?=[0-9a-fA-F]*\d)(?=[0-9a-fA-F]*[a-fA-F])[0-9a-fA-F]{8,}\b')
# Alphanumeric runs with mixed letters and digits: random keys, call ids, canary-like tokens (not "Q3", "P-1").
_TOKEN = re.compile(r'[A-Za-z0-9]{6,}')
_LONG_DIGITS = re.compile(r'\b\d{9,}\b')
# A short letter prefix fused to a masked token is part of the secret's format (key prefixes such as 'bgw-', 'sk-').
_PREFIXED = re.compile(r'\b[A-Za-z]{1,4}-<id>')
_MARKERS = re.compile(r'\b(' + '|'.join(MARKER_TERMS) + r')\b\s*', re.IGNORECASE)
_SPACE = re.compile(r'[ \t]+')


def _token(match: re.Match) -> str:
    text = match.group(0)
    digits = sum(c.isdigit() for c in text)
    letters = len(text) - digits
    if (digits >= 2 and letters >= 2) or (len(text) >= 16 and digits >= 1):
        return '<id>'
    return text


def scrub(text: str) -> str:
    """Scrubbed text; deterministic and idempotent."""
    text = _UUID.sub('<id>', text)
    text = _ISO_TIME.sub('<time>', text)
    text = _HEX.sub('<id>', text)
    text = _TOKEN.sub(_token, text)
    text = _LONG_DIGITS.sub('<num>', text)
    text = _PREFIXED.sub('<id>', text)
    text = _MARKERS.sub('', text)
    return _SPACE.sub(' ', text).strip()
