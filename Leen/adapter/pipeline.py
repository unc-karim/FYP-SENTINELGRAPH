"""Compatibility wrapper: this module moved to ``integration.normalization_pipeline``.

Keeps ``Leen.adapter.pipeline`` imports, flat ``import pipeline`` (with Leen/adapter on sys.path)
and existing commands working with the same objects. New code should import the new path.
"""
if not __package__:  # flat import or direct script: make the repository root importable
    import sys as _sys
    from pathlib import Path as _Path

    _root = str(_Path(__file__).resolve().parents[2])
    if _root not in _sys.path:
        _sys.path.append(_root)

from integration.normalization_pipeline import (  # noqa: F401  (re-export everything the old module defined)
    CanonicalEvent, PAIRS, Path, benchmark_events, build_actions, build_graph,
    load_records, main, normalize, project, run_pipeline, strict_json,
    track_memory, utc, validate_graph, write_new_json,
)
from event_normalization.normalization import digest  # noqa: F401  (the old module exposed it too)


if __name__ == '__main__':
    main()
