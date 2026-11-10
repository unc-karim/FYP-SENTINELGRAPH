"""Compatibility wrapper: this module moved to ``memory.versioning.memory_versions``.

Keeps ``Leen.adapter.memory_versions`` imports, flat ``import memory_versions`` (with Leen/adapter on sys.path)
and existing commands working with the same objects. New code should import the new path.
"""
if not __package__:  # flat import or direct script: make the repository root importable
    import sys as _sys
    from pathlib import Path as _Path

    _root = str(_Path(__file__).resolve().parents[2])
    if _root not in _sys.path:
        _sys.path.append(_root)

from memory.versioning.memory_versions import (  # noqa: F401  (re-export everything the old module defined)
    digest, track_memory,
)
