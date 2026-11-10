"""Compatibility wrapper: this module moved to ``event_normalization.event_schema``.

Keeps ``Leen.adapter.event_schema`` imports, flat ``import event_schema`` (with Leen/adapter on sys.path)
and existing commands working with the same objects. New code should import the new path.
"""
if not __package__:  # flat import or direct script: make the repository root importable
    import sys as _sys
    from pathlib import Path as _Path

    _root = str(_Path(__file__).resolve().parents[2])
    if _root not in _sys.path:
        _sys.path.append(_root)

from event_normalization.event_schema import (  # noqa: F401  (re-export everything the old module defined)
    Annotated, BaseModel, CanonicalEvent, ConfigDict, Evidence, Field,
    JsonValue, Literal, MemoryObservation, Nonempty, Positive, StrictModel,
    datetime, field_validator, model_validator, timezone, utc,
)
