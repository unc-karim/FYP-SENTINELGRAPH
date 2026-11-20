"""Audit run bundles against the normalization and graph contract (read only; writes new JSON/CSV reports).

``python -m event_normalization.bundle_audit <root> --out audit.json [--csv audit.csv] [--workers N]`` finds every
``events.jsonl`` under ``root``, audits each distinct run once (byte-identical copies are reported as duplicates, not
re-counted) and prints a per-folder summary.

Every check reports a status with a reason and its denominators; no check can pass vacuously:

==============================  ==============================================================================
``artifact_integrity``          every record's own artifact exists and parses; linked artifacts name an output of
                                an earlier record (missing/corrupt own artifact: FAIL; orphan link: INCOMPLETE)
``field_accounting``            every raw leaf has a disposition (``integration.evidence_manifest``)
``normalization``               the whole stream normalizes
``clock``                       decision boundaries = completed actions, one per completion event; a source without
                                any completed action is UNSUPPORTED (boundaries are never fabricated)
``incremental_equals_reference`` ``build_run(mode='verify')``: incremental graph = reference rebuild at every decision
                                step (``--all-cutoffs``: at every availability position)
``ledger_alignment``            agent_runtime ledger: the full ordered step -> event mapping equals the decision clock
                                (a strict prefix without closure is INCOMPLETE); framework ledgers: their declared
                                scope is an ordered, complete subsequence of the clock; other formats UNSUPPORTED
``native_handoffs``             each ``accept_message`` names an earlier executed ``send_message`` by the stated
                                sender, addressed to the acceptor, links its artifact, carries the same content and
                                message ID, is accepted once, and has exactly one confirmed ``SENT_TO`` at itself
``framework_handoffs``          each framework receiver record carrying ``handoff_event_id`` names an earlier
                                successful ``handoff`` by another agent addressed to it, whose content is exactly
                                ``handoff_prompt(sent content)`` (Hassan's framework contract),
                                accepted once (LangGraph / Agent Framework replays; no artifact link is recorded,
                                so no confirmed ``SENT_TO`` is expected)
``legacy_handoffs``             each synthetic ``state_update`` / ``accept_handoff`` has exactly one sender receipt
                                (``agent_handoff`` with ``receiver_event_id``) by the stated sender for the stated
                                recipient; operation identity and content are checked where both sides record them
                                (unverifiable: INCOMPLETE). Linkage evidence only: no graph edge is inferred from it
==============================  ==============================================================================

Statuses: PASS, FAIL, INCOMPLETE, UNSUPPORTED, NOT_APPLICABLE. A run is PASS only when every required check passes
(NOT_APPLICABLE with a stated reason counts for artifact integrity only) and no other check fails or is incomplete; any FAIL makes it FAIL; otherwise it is INCOMPLETE. Source bundles are
never modified, and no verdict, fingerprint or label value is copied into the report.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from event_normalization.action_history import build_actions
from event_normalization.normalization import artifact, load_records, normalize, own_reference, record_profile

SCHEMA = 'sg-bundle-audit/0.2'
PASS, FAIL, INCOMPLETE, UNSUPPORTED, NA = 'PASS', 'FAIL', 'INCOMPLETE', 'UNSUPPORTED', 'NOT_APPLICABLE'
REQUIRED = ('artifact_integrity', 'field_accounting', 'normalization', 'clock', 'incremental_equals_reference')
CHECKS = (*REQUIRED, 'ledger_alignment', 'native_handoffs', 'legacy_handoffs', 'framework_handoffs')
RUNTIME_LEDGER = 'sg-runtime-action-ledger/1.0'
FRAMEWORK_LEDGERS = {'sg-framework-read-ledger/1.0', 'sg-framework-handoff-ledger/1.0'}


def result(status, reason, **counts):
    return dict(status=status, reason=reason, **counts)


def own_details(run_dir, record):
    """(details, problem) of a runtime record's own details: inline merged with its own artifact."""
    details = dict(record.get('details') or {})
    ref = record.get(own_reference(str(record.get('event_type', ''))))
    if not ref:
        return details, None
    try:
        return {**details, **artifact(run_dir, ref)}, None
    except FileNotFoundError:
        return details, 'missing'
    except ValueError:
        return details, 'corrupt'


def check_artifacts(run_dir, raw, details):
    own_refs, missing, corrupt, linked, orphan = 0, [], [], 0, []
    produced = set()
    for record in raw:
        if record_profile(record) != 'runtime':
            continue
        own_key = own_reference(str(record.get('event_type', '')))
        if record.get(own_key):
            own_refs += 1
            problem = details[record['event_id']][1]
            (missing if problem == 'missing' else corrupt if problem == 'corrupt' else []).append(record[own_key])
        for key in ('input_reference', 'output_reference'):
            if key != own_key and record.get(key):
                linked += 1
                if record[key] not in produced:
                    orphan.append(record[key])
        if record.get(own_key):
            produced.add(record[own_key])
    counts = dict(own_artifacts=own_refs, missing=len(missing), corrupt=len(corrupt), linked=linked, orphan_links=len(orphan))
    if missing or corrupt:
        return result(FAIL, f'{len(missing)} missing and {len(corrupt)} corrupt own artifacts (first: {(missing + corrupt)[0]})', **counts)
    if orphan:
        return result(INCOMPLETE, f'{len(orphan)} linked artifacts are not the output of an earlier record (first: {orphan[0]})', **counts)
    if not own_refs and not linked:
        return result(NA, 'no artifact references (non-runtime profile or inline details only)', **counts)
    return result(PASS, 'every own artifact present and parsed; every link names an earlier output', **counts)


def check_ledger(run_dir, boundaries, raw):
    path = Path(run_dir) / 'outcome_ledger.jsonl'
    if not path.exists():
        return result(NA, 'no outcome_ledger.jsonl')
    rows = load_records(path)[0]
    if not rows:
        return result(FAIL, 'outcome_ledger.jsonl is empty: no header, no clock to compare')
    schema = rows[0].get('schema_version')
    clock = [b['completion_event_id'] for b in boundaries]
    try:
        if schema == RUNTIME_LEDGER:
            from agent_runtime.ledger import read_runtime_ledger
            receipts = read_runtime_ledger(Path(run_dir)).receipts
            steps = [r.event_id for r in receipts if r.source_action_index is not None]
            closed = any(r.channel == 'lifecycle' for r in receipts)
            counts = dict(schema=schema, ledger_steps=len(steps), decision_steps=len(clock), closed=closed)
            if steps == clock:
                return result(PASS, 'ledger step k = decision step k for every k', **counts)
            if not closed and steps == clock[:len(steps)]:
                return result(INCOMPLETE, 'run not closed: ledger is a strict prefix of the decision clock', **counts)
            first = next((k for k, (a, b) in enumerate(zip(steps, clock), 1) if a != b), min(len(steps), len(clock)) + 1)
            return result(FAIL, f'ledger and decision clock disagree at step {first}', **counts)
        if schema in FRAMEWORK_LEDGERS:
            from outcome_verification.runtime import TOOL, read_framework_ledger
            ledger = read_framework_ledger(Path(run_dir))
            steps = [r.event_id for r in ledger.receipts if r.source_action_index is not None]
            by_id = {r['event_id']: r for r in raw}
            position = {e: k for k, e in enumerate(clock)}
            in_scope = [e for e in clock if by_id[e]['event_type'] == 'tool_result' and by_id[e].get('tool_id') == TOOL]
            counts = dict(schema=schema, scope=rows[0].get('clock_scope'), ledger_steps=len(steps),
                          decision_steps=len(clock), in_scope_tool_completions=len(in_scope))
            if any(e not in position for e in steps) or [position[e] for e in steps] != sorted(position[e] for e in steps):
                return result(FAIL, 'a scoped ledger step is not a decision step, or the order differs', **counts)
            if not set(in_scope) <= set(steps):
                return result(FAIL, f'{len(set(in_scope) - set(steps))} in-scope {TOOL} completions missing from the ledger', **counts)
            return result(PASS, 'scoped ledger: an ordered, complete subsequence of the decision clock', **counts)
        return result(UNSUPPORTED, f'ledger format {schema!r} has no reader in this repository', schema=schema)
    except ValueError as exc:
        return result(FAIL, f'ledger reader rejected the run: {exc}', schema=schema)


def check_native_handoffs(run_dir, raw, details, final_edges, position):
    by_id = {r['event_id']: r for r in raw}
    sends = [r for r in raw if r['event_type'] == 'handoff' and r.get('operation') == 'send_message' and r['status'] == 'success']
    accepts = [r for r in raw if r['event_type'] == 'agent_message' and r.get('operation') == 'accept_message']
    if not sends and not accepts:
        return result(NA, 'no native send_message / accept_message records')
    confirmed = Counter(e['receiver_event_id'] for e in final_edges
                        if e['relation'] == 'SENT_TO' and e.get('delivery') == 'confirmed')
    edges = {e['receiver_event_id']: e for e in final_edges if e['relation'] == 'SENT_TO' and e.get('delivery') == 'confirmed'}
    problems, accepted = [], Counter()
    for acceptance in accepts:
        own = details[acceptance['event_id']][0]
        sent_id = own.get('handoff_event_id')
        sender = by_id.get(sent_id)
        accepted[sent_id] += 1
        label = acceptance['event_id']
        if sender is None or position[sent_id] >= position[label]:
            problems.append(f'{label}: handoff_event_id names no earlier record')
            continue
        sent = details[sent_id][0]
        if (sender['event_type'], sender.get('operation'), sender['status']) != ('handoff', 'send_message', 'success'):
            problems.append(f'{label}: handoff_event_id is not an executed send_message')
        if sender['agent_id'] != own.get('sender'):
            problems.append(f'{label}: sender mismatch')
        if acceptance['agent_id'] not in {sent.get('recipient'), sender.get('destination')} or \
                sent.get('recipient') != sender.get('destination'):
            problems.append(f'{label}: recipient mismatch')
        if acceptance.get('input_reference') != sender.get('output_reference'):
            problems.append(f'{label}: input_reference is not the sent artifact')
        if own.get('content') != sent.get('content') or own.get('message_id') != sent.get('message_id'):
            problems.append(f'{label}: content or message_id differs from the sent message')
        edge = edges.get(label)
        if confirmed[label] != 1 or edge['sender_event_id'] != sent_id or edge['time']['available_seq'] != position[label]:
            problems.append(f'{label}: not exactly one confirmed SENT_TO at the acceptance')
    problems += [f'{sent}: accepted {n} times' for sent, n in accepted.items() if n > 1]
    unaccepted = [s['event_id'] for s in sends if s['event_id'] not in accepted]
    counts = dict(sends=len(sends), acceptances=len(accepts), confirmed_edges=sum(confirmed.values()),
                  unaccepted_sends=len(unaccepted), problems=len(problems))
    if problems:
        return result(FAIL, problems[0], **counts)
    if unaccepted:
        closed = any(r['event_type'] == 'run_completed' for r in raw)
        return result(FAIL if closed else INCOMPLETE,
                      f'{len(unaccepted)} executed sends without a receiver acceptance' + ('' if closed else ' (run not closed)'),
                      **counts)
    return result(PASS, 'every acceptance validated against its sent message; one confirmed SENT_TO each', **counts)


def check_legacy_handoffs(raw, details, position):
    accepts = [r for r in raw if r['event_type'] == 'state_update' and r.get('operation') == 'accept_handoff']
    receipts = [r for r in raw if r['event_type'] == 'handoff' and r.get('operation') == 'agent_handoff']
    if not accepts and not receipts:
        return result(NA, 'no legacy accept_handoff / agent_handoff records')
    by_receiver = defaultdict(list)
    for receipt in receipts:
        by_receiver[details[receipt['event_id']][0].get('receiver_event_id')].append(receipt)
    problems, unverified = [], Counter()
    accepted_ids = {a['event_id'] for a in accepts}
    for acceptance in accepts:
        label = acceptance['event_id']
        delivery = details[label][0].get('delivery')
        if not isinstance(delivery, dict):
            problems.append(f'{label}: accept_handoff without a delivery record')
            continue
        if acceptance['agent_id'] != delivery.get('recipient'):
            problems.append(f'{label}: acceptor is not the delivery recipient')
        matches = by_receiver.get(label, [])
        if len(matches) != 1:
            problems.append(f'{label}: {len(matches)} sender receipts name this acceptance (expected 1)')
            continue
        receipt = matches[0]
        sent = details[receipt['event_id']][0]
        if receipt['status'] != 'success':
            problems.append(f'{label}: the sender receipt is not successful')
        if receipt['agent_id'] != delivery.get('sender'):
            problems.append(f'{label}: sender receipt actor is not the delivery sender')
        if receipt.get('destination') not in (None, delivery.get('recipient')):
            problems.append(f'{label}: sender receipt addresses another recipient')
        if position[receipt['event_id']] <= position[label]:
            problems.append(f'{label}: sender receipt precedes the acceptance it names')
        identities = {receipt.get('call_id'), sent.get('tool_call_id'), sent.get('call_id'), sent.get('operation_id')} - {None}
        if not identities:
            unverified['operation_identity'] += 1
        elif delivery.get('operation_id') not in identities:
            problems.append(f'{label}: delivery operation_id differs from the sender receipt')
        if 'content' in sent and sent['content'] != delivery.get('content'):
            problems.append(f'{label}: delivered content differs from the sender receipt')
        elif 'content' not in sent:
            unverified['content'] += 1
    problems += [f'{r["event_id"]}: receiver_event_id names no accept_handoff record' for r in receipts
                 if details[r['event_id']][0].get('receiver_event_id') not in accepted_ids]
    counts = dict(acceptances=len(accepts), sender_receipts=len(receipts), problems=len(problems),
                  unverified=dict(unverified), confirmed_edges='not emitted for this channel (adapter decision pending)')
    if problems:
        return result(FAIL, problems[0], **counts)
    if unverified:
        return result(INCOMPLETE, 'parties and linkage verified; ' + ', '.join(
            f'{k} not recorded on the sender side for {n}' for k, n in sorted(unverified.items())), **counts)
    return result(PASS, 'every acceptance has exactly one matching sender receipt', **counts)


def check_framework_handoffs(raw, details, position):
    native = {'send_message', 'delivery_receipt', 'agent_handoff'}
    sends = {r['event_id']: r for r in raw if r['event_type'] == 'handoff' and r.get('operation') not in native}
    accepts = [r for r in raw if r['event_type'] != 'agent_message' and r.get('operation') not in {'accept_message', 'accept_handoff'}
               and 'handoff_event_id' in details[r['event_id']][0]]
    if not sends and not accepts:
        return result(NA, 'no framework handoff records')
    problems, accepted = [], Counter()
    for acceptance in accepts:
        label, own = acceptance['event_id'], details[acceptance['event_id']][0]
        sender = sends.get(own['handoff_event_id'])
        accepted[own['handoff_event_id']] += 1
        if sender is None or position[sender['event_id']] >= position[label]:
            problems.append(f'{label}: handoff_event_id names no earlier framework handoff')
            continue
        sent = details[sender['event_id']][0]
        if sender['status'] != 'success' or sender['agent_id'] == acceptance['agent_id']:
            problems.append(f'{label}: the named handoff is not a successful transfer from another agent')
        if sent.get('recipient') != acceptance['agent_id']:
            problems.append(f'{label}: acceptor is not the recorded recipient')
        # Hassan's framework contract: the receiver gets exactly handoff_prompt(sent content) (outcome_verification).
        from experiments.framework_comparison.contract import handoff_prompt
        if not isinstance(sent.get('content'), str) or own.get('content') != handoff_prompt(sent['content']):
            problems.append(f'{label}: accepted content is not handoff_prompt(sent content)')
    problems += [f'{h}: accepted {n} times' for h, n in accepted.items() if n > 1]
    unaccepted = [h for h, r in sends.items() if r['status'] == 'success' and h not in accepted]
    counts = dict(sends=len(sends), acceptances=len(accepts), unaccepted_sends=len(unaccepted), problems=len(problems))
    if problems:
        return result(FAIL, problems[0], **counts)
    if unaccepted:
        return result(INCOMPLETE, f'{len(unaccepted)} successful handoffs without a receiver record', **counts)
    return result(PASS, 'every receiver record binds to an earlier sent handoff (sender, recipient, content)', **counts)


def overall(checks):
    statuses = {name: c['status'] for name, c in checks.items()}
    if FAIL in statuses.values():
        return FAIL
    def required_ok(name):
        return statuses.get(name) == PASS or (name == 'artifact_integrity' and statuses.get(name) == NA)
    if not all(required_ok(name) for name in REQUIRED) or INCOMPLETE in statuses.values():
        return INCOMPLETE
    return PASS


def audit_run(run_dir, locator, all_cutoffs=False):
    from integration.evidence_manifest import build_manifest
    from integration.graph_representation import RepresentationError, build_run, open_source

    run_dir = Path(run_dir)
    trace = run_dir / 'events.jsonl'
    report = dict(run=locator, checks={}, problems=[])
    checks = report['checks']
    try:
        raw, lines = load_records(trace)
    except ValueError as exc:
        checks['normalization'] = result(FAIL, f'unreadable events.jsonl: {exc}')
        raw = None
    if raw is not None:
        report['records'] = len(raw)
        report['event_types'] = dict(Counter(f'{r.get("event_type")}:{r.get("status")}' for r in raw))
        details = {r['event_id']: own_details(run_dir, r) for r in raw if r.get('event_id')}
        checks['artifact_integrity'] = check_artifacts(run_dir, raw, details)
        manifest = build_manifest(trace, profile='jsonl', locator=locator)
        unmapped = manifest['summary']['unmapped_paths']
        report['unmapped_paths'] = unmapped
        leaves = sum(sum(v.values()) for v in manifest['field_accounting'].values())
        checks['field_accounting'] = result(FAIL if unmapped else PASS,
                                            f'{len(unmapped)} unmapped field paths' if unmapped else 'every leaf has a disposition',
                                            leaves=leaves, unmapped_paths=len(unmapped))
        try:
            events = normalize(raw, source=locator, lines=lines, artifact_root=run_dir)
            checks['normalization'] = result(PASS, f'{len(events)} canonical events', events=len(events))
        except ValueError as exc:
            events = None
            checks['normalization'] = result(FAIL, str(exc))
        if events is not None:
            position = {e.event_id: e.available_seq for e in events}
            completed = sorted((a for a in build_actions(events)['actions'] if a['completion_index'] is not None),
                               key=lambda a: a['completion_index'])
            try:
                source = open_source(trace, locator=locator)
                run = build_run(source, mode='verify')
                boundaries = run['clock']['boundaries']
                report['decision_steps'] = len(boundaries)
                same = [b['available_seq'] for b in boundaries] == [a['completed_at_seq'] for a in completed]
                checks['clock'] = result(PASS if same else FAIL, 'one boundary per completed action' if same else
                                         'boundaries differ from completed actions', decision_steps=len(boundaries))
                cutoffs = [b['available_seq'] for b in boundaries]
                if all_cutoffs:
                    incremental = source.incremental()
                    for k in range(len(raw) + 1):
                        if incremental.snapshot(k) != source.snapshot(k):
                            raise AssertionError(f'incremental snapshot differs from the reference at cutoff {k}')
                    cutoffs = list(range(len(raw) + 1))
                checks['incremental_equals_reference'] = result(PASS, 'equal at every checked cutoff', cutoffs=len(cutoffs))
                checks['ledger_alignment'] = check_ledger(run_dir, boundaries, raw)
                checks['native_handoffs'] = check_native_handoffs(run_dir, raw, details, run['audit_graph_final']['edges'], position)
            except RepresentationError as exc:
                checks['clock'] = result(UNSUPPORTED, str(exc))
                checks['incremental_equals_reference'] = result(UNSUPPORTED, 'no decision step to compare at')
            except AssertionError as exc:
                checks['incremental_equals_reference'] = result(FAIL, str(exc))
            except ValueError as exc:
                checks['incremental_equals_reference'] = result(FAIL, f'{type(exc).__name__}: {exc}')
            checks['legacy_handoffs'] = check_legacy_handoffs(raw, details, position)
            checks['framework_handoffs'] = check_framework_handoffs(raw, details, position)
            report['link_gaps'] = sum('link unverified' in g for e in events for g in e.gaps)
    for name in CHECKS:
        checks.setdefault(name, result(INCOMPLETE, 'not reached: an earlier stage failed'))
    report['status'] = overall(checks)
    report['ok'] = report['status'] == PASS
    return report


def _audit_one(args):
    path, locator, all_cutoffs = args
    try:
        return audit_run(path.parent, locator, all_cutoffs)
    except Exception as exc:  # reported, never hidden
        return dict(run=locator, status=FAIL, ok=False, checks={}, problems=[f'{type(exc).__name__}: {exc}'])


def audit(root, *, workers=1, all_cutoffs=False, progress=False):
    root = Path(root)
    paths = sorted(Path(d) / 'events.jsonl' for d, _, files in os.walk(root, followlinks=True) if 'events.jsonl' in files)
    unique, duplicates, seen = [], [], {}
    for path in paths:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        locator = path.relative_to(root).as_posix()
        if digest in seen:
            duplicates.append(dict(run=locator, duplicate_of=seen[digest], sha256=digest))
        else:
            seen[digest] = locator
            unique.append((path, locator, all_cutoffs))
    runs = []
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for i, report in enumerate(pool.map(_audit_one, unique, chunksize=4), 1):
                runs.append(report)
                if progress:
                    print(f'[{i}/{len(unique)}] {report["status"]:<10} {report["run"]}', file=sys.stderr, flush=True)
    else:
        for i, item in enumerate(unique, 1):
            runs.append(_audit_one(item))
            if progress:
                print(f'[{i}/{len(unique)}] {runs[-1]["status"]:<10} {runs[-1]["run"]}', file=sys.stderr, flush=True)
    per_check = {name: dict(Counter(r['checks'].get(name, {}).get('status', 'MISSING') for r in runs)) for name in CHECKS}
    return dict(schema_version=SCHEMA, root=root.name, runs=runs, duplicates=duplicates,
                summary=dict(runs=len(runs), duplicates=len(duplicates), ok=sum(r['ok'] for r in runs),
                             status=dict(Counter(r['status'] for r in runs)), checks=per_check,
                             unmapped_paths=sorted({p for r in runs for p in r.get('unmapped_paths', [])})))


def group_summary(report, depth=3):
    groups = defaultdict(lambda: dict(runs=0, status=Counter(), failing=Counter()))
    for run in report['runs']:
        parts = run['run'].split('/')
        group = groups['/'.join(parts[:depth]) if len(parts) > depth else parts[0]]
        group['runs'] += 1
        group['status'][run['status']] += 1
        for name, check in run['checks'].items():
            if check['status'] in (FAIL, INCOMPLETE, UNSUPPORTED):
                group['failing'][f'{name}:{check["status"]}: {check["reason"][:90]}'] += 1
        for problem in run['problems']:
            group['failing'][f'error: {problem[:110]}'] += 1
    lines = []
    for name, group in sorted(groups.items()):
        lines.append(f'{name}: {group["runs"]} runs {dict(group["status"])}')
        lines += [f'    {n:>4} x {reason}' for reason, n in group['failing'].most_common(6)]
    return '\n'.join(lines)


def write_csv(path, report):
    with open(path, 'x', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(['run', 'status', 'records', 'decision_steps', *CHECKS, 'problems'])
        for run in report['runs']:
            writer.writerow([run['run'], run['status'], run.get('records'), run.get('decision_steps'),
                             *(run['checks'].get(name, {}).get('status') for name in CHECKS), ' | '.join(run['problems'])])


def main():
    from integration.normalization_pipeline import write_new_json

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('root', help='Directory containing run bundles (searched recursively for events.jsonl)')
    parser.add_argument('--out', required=True, help='New JSON report; existing files are never overwritten')
    parser.add_argument('--csv', help='Optional new per-run CSV report')
    parser.add_argument('--workers', type=int, default=max(1, (os.cpu_count() or 2) - 1), help='Parallel processes')
    parser.add_argument('--all-cutoffs', action='store_true', help='Compare incremental and reference at every position')
    parser.add_argument('--quiet', action='store_true', help='No per-run progress lines')
    args = parser.parse_args()
    report = audit(Path(args.root), workers=args.workers, all_cutoffs=args.all_cutoffs, progress=not args.quiet)
    write_new_json(args.out, report)
    if args.csv:
        write_csv(args.csv, report)
    summary = report['summary']
    print(group_summary(report))
    print(f'\nWrote {args.out}: {summary["runs"]} distinct runs ({summary["duplicates"]} duplicate copies skipped); '
          f'status {summary["status"]}; unmapped {summary["unmapped_paths"]}')


if __name__ == '__main__':
    main()
