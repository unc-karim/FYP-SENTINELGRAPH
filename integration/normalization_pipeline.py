"""Canonical event -> logical action / memory projection -> historical sidecar graph.

CLI writes a new output atomically. No source logs or runtime databases are modified.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import tempfile

from event_normalization.action_history import build_actions
from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.event_schema import CanonicalEvent, utc
from event_normalization.normalization import load_records, normalize, strict_json
from memory.versioning.memory_versions import track_memory
from provenance.sidecar_projection import PAIRS, build_graph, validate_graph  # noqa: F401  (re-exported)


def diagnostic_gap(item):
    """Envelope gap text of one normalization diagnostic (reported at its own position, never on another event)."""
    return f'{item["pointer"]}: exact duplicate of {item["event_id"]} ({item["retained_pointer"]}) {item["decision"]}'


def project(events, cutoff=None, decision_time=None, diagnostics=None):
    """``diagnostics``: normalization diagnostics (``normalize(..., diagnostics=[])``); kept in the envelope with
    their own sequence and reported as gaps."""
    # Revalidate at the public boundary; do not trust model_construct / mutated nested data.
    if cutoff is not None and (type(cutoff) is not int or cutoff < 0):
        raise ValueError('cutoff must be a nonnegative integer')
    if cutoff is not None:
        events = [e for e in events if (e.available_seq if isinstance(e, CanonicalEvent) else e['available_seq']) <= cutoff]
    events = [CanonicalEvent.model_validate(e.model_dump() if isinstance(e, CanonicalEvent) else e) for e in events]
    if cutoff is None:  # a trailing discarded duplicate is still part of the observed prefix
        cutoff = max([e.available_seq for e in events] + [d['available_seq'] for d in diagnostics or ()], default=0)
    events = [e for e in events if e.available_seq <= cutoff]
    if decision_time is not None:
        boundary = utc(decision_time)
        if any(e.observed_at is None for e in events):
            raise ValueError('decision-time reconstruction requires actual observed_at on every event')
        events = [e for e in events if e.observed_at <= boundary]
    if len({e.run_id for e in events}) > 1:
        raise ValueError('mixed run IDs')
    if len({e.event_id for e in events}) != len(events):
        raise ValueError('duplicate canonical event ID')
    if any(a.available_seq >= b.available_seq for a, b in zip(events, events[1:])):
        raise ValueError('canonical events must have strictly increasing availability sequences')
    observed = [e.observed_at for e in events if e.observed_at is not None]
    if any(a > b for a, b in zip(observed, observed[1:])):
        raise ValueError('available_seq conflicts with monitor observation timestamp order')
    history = build_actions(events)
    memory = track_memory(events)
    graph = build_graph(events, history, memory, cutoff)
    gaps = [f'{e.event_id}: {gap}' for e in events for gap in e.gaps] + history['gaps'] + memory['gaps'] + graph['gaps']
    seen_ids = set()
    for event in events:
        if event.supersedes_event_id and event.supersedes_event_id not in seen_ids:
            gaps.append(f'{event.event_id}: correction target unavailable; no retroactive join')
        seen_ids.add(event.event_id)
    if any(e.observed_at is None for e in events):
        gaps.append('Actual monitor observation timestamps unavailable; only replay prefixes supported.')
    if any(a.occurred_at and b.occurred_at and a.occurred_at > b.occurred_at for a, b in zip(events, events[1:])):
        gaps.append('Occurrence timestamps regress; retained receipt order instead of sorting by wall clock.')
    selected = sorted((d for d in diagnostics or () if d['available_seq'] <= cutoff), key=lambda d: d['available_seq'])
    gaps += [diagnostic_gap(d) for d in selected]
    return dict(schema_version='sg-pipeline/1.0', cutoff=cutoff, decision_time=decision_time,
                events=[e.model_dump() for e in events], **{k: v for k, v in history.items() if k != 'gaps'}, memory=memory, graph=graph,
                gaps=gaps, diagnostics=[dict(d) for d in selected],
                coverage=dict(normalization_valid=True, observed_timing_complete=all(e.observed_at is not None for e in events) if events else False,
                    forecasting_eligible=False, reason='Independent resource policy/effect checker and authoritative decision boundaries are not supplied by this conversion.'))


def run_pipeline(records, *, cutoff=None, source='trace.jsonl', lines=None, artifact_root=None, decision_time=None):
    diagnostics = []
    events = normalize(records, cutoff=cutoff, source=source, lines=lines, artifact_root=artifact_root,
                       diagnostics=diagnostics)
    return project(events, cutoff, decision_time, diagnostics)


def write_new_json(path, value):
    """Publish a complete JSON file exclusively; refuse accidental evidence overwrite."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.sentinelgraph-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
        os.link(temp, path)  # Atomic, fails if the destination already exists.
    finally:
        os.unlink(temp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace', nargs='?')
    parser.add_argument('--cutoff', type=int, help='Observation ordinal; Layer-1 retains action_index')
    parser.add_argument('--decision-time', help='UTC boundary; requires actual observed_at fields')
    parser.add_argument('--out', required=True, help='New output file; existing files are never overwritten')
    parser.add_argument('--schema', action='store_true', help='Export canonical JSON Schema instead')
    parser.add_argument('--benchmark', choices=['AgentDojo', 'AgentLeak'], help='Read a published benchmark execution JSON')
    args = parser.parse_args()
    try:
        if args.schema:
            result = CanonicalEvent.model_json_schema()
        else:
            if not args.trace:
                parser.error('trace is required unless --schema is used')
            path = Path(args.trace)
            if args.benchmark:
                events = benchmark_events(strict_json(path.read_text(encoding='utf-8')), args.benchmark, str(path), args.cutoff)
                result = project(events, args.cutoff, args.decision_time)
            else:
                records, lines = load_records(path)
                result = run_pipeline(records, cutoff=args.cutoff, source=str(path), lines=lines,
                                      artifact_root=path.parent, decision_time=args.decision_time)
        write_new_json(args.out, result)
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Cannot process trace: {exc}\n')
    print(f'Wrote {args.out}')


if __name__ == '__main__':
    main()
