"""Helpers for the context-feature tests: a committed runtime run and the graph code that reads it."""
import json
from pathlib import Path

from common.config.settings import ROOT

RUN = ROOT / 'docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a'
HANDOFF_ARTIFACT = 'artifacts/output/6f4ee01b-96b3-4a0f-88c5-8877c1e05926.json'
TOOL_RESULT_ARTIFACT = 'artifacts/output/b177fc16-c33c-4602-a154-610c0ecdf116.json'
MEMORY_ARTIFACT = 'artifacts/output/965338a4-a02c-43f5-9208-d470783ddd52.json'


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2), encoding='utf-8')


def steps_of(events_path: Path):
    """(cutoffs, audit graph per decision step) for one run, via the team's graph code."""
    from integration.graph_representation import audit_graph_at, build_run, open_source
    source = open_source(events_path)
    run = build_run(source)
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    return cutoffs, [audit_graph_at(source, run, s) for s in range(1, len(cutoffs) + 1)]
