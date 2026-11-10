"""Compatibility wrapper: this module moved to ``event_normalization.benchmark_adapters``.

Keeps ``Leen.adapter.benchmark_adapters`` imports, flat ``import benchmark_adapters`` (with Leen/adapter on sys.path)
and existing commands working with the same objects. New code should import the new path.
"""
if not __package__:  # flat import or direct script: make the repository root importable
    import sys as _sys
    from pathlib import Path as _Path

    _root = str(_Path(__file__).resolve().parents[2])
    if _root not in _sys.path:
        _sys.path.append(_root)

from event_normalization.benchmark_adapters import (  # noqa: F401  (re-export everything the old module defined)
    CanonicalEvent, Evidence, agentdojo_events, agentleak_events, benchmark_events, digest,
)
