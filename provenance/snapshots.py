"""Offline observation-prefix snapshots of the provenance audit graph.

Each snapshot is rebuilt from scratch: Leen's producer selects the prefix
(``run_pipeline(records, cutoff=k)`` or ``benchmark_events(..., cutoff=k)`` +
``project``), then ``provenance.conversion.build_audit_graph`` converts that
selected envelope. A completed run graph is never filtered backwards.

This is replay of recorded logs, not verified monitor-time history: no
``observed_at``, ``visible_step``, completion index or resource revision is
invented here.

Passing ``evidence`` (an ``integration.evidence_manifest`` manifest) rejects the
snapshot when any record or artifact it was built from no longer matches; later
records are not required. Detection only: rebuild from ``restore_sources`` to
recover the original evidence.
"""
from __future__ import annotations

import copy
import hashlib
from pathlib import Path

from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.normalization import load_records, strict_json
from integration.evidence_manifest import verify_snapshot_evidence
from integration.normalization_pipeline import project, run_pipeline
from provenance.conversion import RULE_VERSION, _hash, build_audit_graph

# 0.2: snapshot_id hashes a chain over the selected events (O(1) per appended event; same events -> same ID).
SNAPSHOT_SCHEMA = 'sg-provenance.snapshot/0.2-provisional'
MODE = 'offline_observation_prefix'

LIMITATIONS = [
    'Offline replay of recorded logs; not verified live monitoring history.',
    'Cutoff counts producer available_seq positions, not completed actions or monitor decision boundaries.',
    'Whole source file is parsed before cutoff selection; corrupt bytes anywhere in the file fail every snapshot.',
    'Artifacts of selected events are read from current files; their historical receipt time is not proven. '
    'Without an evidence manifest a later overwrite goes undetected.',
    'Resource identity_basis reflects evidence within this cutoff and may become better qualified later.',
]


def _check_cutoff(cutoff):
    if type(cutoff) is not int or cutoff < 0:
        raise ValueError('cutoff must be a nonnegative integer')


EMPTY_CHAIN = hashlib.sha256(b'').hexdigest()


def chain_step(chain, event):
    """Next link of the event hash chain: sha256(previous link + digest of the canonical event dump)."""
    return hashlib.sha256((chain + _hash(event)).encode('ascii')).hexdigest()


def event_chain(events):
    chain = EMPTY_CHAIN
    for event in events:
        chain = chain_step(chain, event)
    return chain


def snapshot_id(run_id, cutoff, chain):
    return 'sg-prov:snapshot:' + _hash([SNAPSHOT_SCHEMA, RULE_VERSION, MODE, run_id, cutoff, chain])


def _snapshot(envelope, cutoff, run_context, source):
    graph = build_audit_graph(envelope, run_context)
    events = graph['producer_projection']['events']
    counts = {name: rule['emitted'] for name, rule in graph['conversion']['relations'].items()}
    return dict(
        schema_version=SNAPSHOT_SCHEMA,
        snapshot_id=snapshot_id(graph['run_context']['run_id'], cutoff, event_chain(events)),
        mode=MODE,
        live_monitoring_history=False,
        run_context=copy.deepcopy(graph['run_context']),
        source=copy.deepcopy(source),
        cutoff=dict(kind='available_seq', requested=cutoff,
                    selected_available_seq=max((e['available_seq'] for e in events), default=0),
                    selected_events=len(events)),
        counts=dict(nodes=len(graph['nodes']), edges=len(graph['edges']), relations=counts),
        memory=copy.deepcopy(graph['producer_projection']['memory']),
        gaps=copy.deepcopy(graph['gaps']),
        coverage=copy.deepcopy(graph['coverage']),
        forecasting_ready=False,
        limitations=list(LIMITATIONS),
        graph=graph,
    )


def _verified(snapshot, evidence, path):
    if evidence is not None:
        snapshot['evidence'] = verify_snapshot_evidence(snapshot, evidence, path)
    return snapshot


def snapshot_jsonl(path, cutoff, *, run_context, source, evidence=None):
    """Snapshot of a runtime, Layer-1 or canonical JSONL log at observation cutoff ``cutoff``.

    ``source`` is a stable locator (e.g. repo-relative POSIX path) recorded as evidence;
    it is required so identities do not depend on the caller's OS or working directory.
    """
    _check_cutoff(cutoff)
    path = Path(path)
    records, lines = load_records(path)
    envelope = run_pipeline(records, cutoff=cutoff, source=source, lines=lines, artifact_root=path.parent)
    return _verified(_snapshot(envelope, cutoff, run_context, dict(kind='jsonl', locator=source, benchmark=None)),
                     evidence, path)


def snapshot_benchmark(path, benchmark, cutoff, *, run_context, source, evidence=None):
    """Snapshot of a published AgentDojo/AgentLeak execution at observation cutoff ``cutoff``.

    AgentDojo run IDs are derived from ``source``; keep it stable across machines.
    """
    _check_cutoff(cutoff)
    document = strict_json(Path(path).read_text(encoding='utf-8'))
    envelope = project(benchmark_events(document, benchmark, source, cutoff), cutoff)
    return _verified(_snapshot(envelope, cutoff, run_context, dict(kind='benchmark', locator=source, benchmark=benchmark)),
                     evidence, path)
