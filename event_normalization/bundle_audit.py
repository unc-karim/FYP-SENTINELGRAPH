"""Audit runtime bundles against the normalization and graph contract (read only; writes one new JSON report).

``python -m event_normalization.bundle_audit <root> --out audit.json`` finds every ``events.jsonl`` under ``root`` (an
extracted handoff ZIP, an outputs folder) and reports, per run:

- field accounting (``integration.evidence_manifest``): unmapped paths must be empty for agent_runtime bundles;
- normalization of the full stream (first failing record, if any);
- the clock: ledger step k = normalized completion k = ``build_run`` decision boundary k (agent_runtime ledgers);
- ``build_run(mode='verify')``: the incremental graph equals the reference rebuild at every decision step;
- confirmed delivery: one receiver-confirmed ``SENT_TO`` per receiver acceptance, at the acceptance record.

Source bundles are never modified. No verdicts, fingerprints or outcome labels are read into the report.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from event_normalization.action_history import build_actions
from event_normalization.normalization import load_records, normalize


def audit_run(run_dir: Path, locator: str) -> dict:
    from integration.evidence_manifest import build_manifest
    from integration.graph_representation import build_run, open_source

    run_dir = Path(run_dir)
    trace = run_dir / 'events.jsonl'
    report = dict(run=locator, checks={}, problems=[])
    try:
        manifest = build_manifest(trace, profile='jsonl', locator=locator)
        report['records'] = manifest['summary']['records']
        report['unmapped_paths'] = manifest['summary']['unmapped_paths']
        report['missing_artifacts'] = manifest['summary']['missing_artifacts']
        report['checks']['fields_accounted'] = not manifest['summary']['unmapped_paths']
        raw, lines = load_records(trace)
        events = normalize(raw, source=locator, lines=lines, artifact_root=run_dir)
        report['event_types'] = dict(Counter(f'{r["event_type"]}:{r["status"]}' for r in raw))
        completed = sorted((a for a in build_actions(events)['actions'] if a['completion_index'] is not None),
                           key=lambda a: a['completion_index'])
        report['checks']['normalized'] = True
        run = build_run(open_source(trace, locator=locator), mode='verify')
        boundaries = run['clock']['boundaries']
        report['decision_steps'] = len(boundaries)
        report['checks']['incremental_equals_reference'] = True
        report['checks']['boundaries_equal_completions'] = \
            [b['available_seq'] for b in boundaries] == [a['completed_at_seq'] for a in completed]
        ledger_path = run_dir / 'outcome_ledger.jsonl'
        ledger = load_records(ledger_path)[0] if ledger_path.exists() else []
        if ledger_path.exists() and not ledger:
            report['ledger_steps'] = 0
            report['problems'].append('outcome_ledger.jsonl is empty: no header, no clock to compare')
        elif ledger and ledger[0].get('schema_version') == 'sg-runtime-action-ledger/1.0':
            from agent_runtime.ledger import read_runtime_ledger
            steps = [r.event_id for r in read_runtime_ledger(run_dir).receipts if r.source_action_index is not None]
            report['ledger_steps'] = len(steps)
            # Every decision step must be a ledger step and vice versa; a truncated ledger never passes.
            report['checks']['ledger_equals_clock'] = steps == [b['completion_event_id'] for b in boundaries]
        else:
            report['ledger_steps'] = None  # another ledger format (e.g. a framework pilot): checked by its own reader
        final = run['audit_graph_final']
        accepted = sorted(r['event_id'] for r in raw if r.get('operation') == 'accept_message')
        confirmed = [e for e in final['edges'] if e['relation'] == 'SENT_TO' and e.get('delivery') == 'confirmed']
        position = {e.event_id: e.available_seq for e in events}
        report['accepted_handoffs'], report['confirmed_sent_to'] = len(accepted), len(confirmed)
        report['checks']['confirmed_once_at_acceptance'] = (
            sorted(e['receiver_event_id'] for e in confirmed) == accepted
            and all(e['time']['available_seq'] == position[e['receiver_event_id']] for e in confirmed))
        report['link_gaps'] = [g for e in events for g in e.gaps if 'link unverified' in g]
    except Exception as exc:  # reported, never hidden: the first failing stage names the problem
        report['problems'].append(f'{type(exc).__name__}: {exc}')
    report['ok'] = not report['problems'] and all(report['checks'].values())
    return report


def audit(root: Path) -> dict:
    root = Path(root)
    runs = [audit_run(p.parent, p.relative_to(root).as_posix()) for p in sorted(root.glob('**/events.jsonl'))]
    return dict(schema_version='sg-bundle-audit/0.1', root=root.name, runs=runs,
                summary=dict(runs=len(runs), ok=sum(r['ok'] for r in runs),
                             unmapped_paths=sorted({p for r in runs for p in r.get('unmapped_paths', [])})))


def main():
    from integration.normalization_pipeline import write_new_json

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('root', help='Directory containing run bundles (searched recursively for events.jsonl)')
    parser.add_argument('--out', required=True, help='New report file; existing files are never overwritten')
    args = parser.parse_args()
    report = audit(Path(args.root))
    write_new_json(args.out, report)
    summary = report['summary']
    print(f'Wrote {args.out}: {summary["ok"]}/{summary["runs"]} runs pass; unmapped {summary["unmapped_paths"]}')


if __name__ == '__main__':
    main()
