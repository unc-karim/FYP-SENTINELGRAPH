"""Audit completed direct file reads from authenticated archived evidence.

Derive observations from raw events, ledger steps, exact content digests and
resource policies. The default checks one queue run per family. The cohort
scope inventories every scored resource, including incomplete runs.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                             allow_nan=False).encode()).hexdigest()


def _checked_bytes(archive, name, expected):
    raw = archive.read(name)
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f'archive digest differs from the retained manifest: {name}')
    return raw


def _records(raw):
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def _with_identity(items, name):
    indexed = {item[name]: item for item in items}
    if len(indexed) != len(items):
        raise ValueError(f'duplicate {name} in archived evidence')
    return indexed


def _bound_event(events, ref):
    event = events.get(ref['event_id'])
    if event is None or digest(event) != ref['sha256']:
        raise ValueError('ledger reference does not authenticate its event')
    return event


def _clock(events, ledger, run_id, expected_count):
    if not events or not ledger:
        raise ValueError('missing event or ledger records')
    indexed = _with_identity(events, 'event_id')
    header = ledger[0]
    if (header.get('type') != 'header' or header.get('schema_version') != 'sg-runtime-action-ledger/1.0'
            or header.get('run_id') != run_id
            or any(event.get('run_id') != run_id for event in events)
            or events[0]['event_type'] != 'run_started'
            or _bound_event(indexed, header['source']) is not events[0]):
        raise ValueError('ledger header differs from the archived run')
    completed = [row for row in ledger if row['type'] in ('completion', 'handoff_receipt')]
    if ([row['step'] for row in completed] != list(range(1, len(completed) + 1))
            or expected_count != len(completed)):
        raise ValueError('incomplete or inconsistent completed-action clock')
    clock = {}
    for row in completed:
        for reference in [row['source'], *row.get('supporting', [])]:
            event = _bound_event(indexed, reference)
            step = clock.setdefault(event['event_id'], row['step'])
            if step != row['step']:
                raise ValueError('one event refers to multiple completed actions')
    terminal = ledger[-1]
    closures = sum(row['type'] == 'closure' for row in ledger)
    if events[-1]['event_type'] == 'run_failed' and closures == 0:
        return clock, False
    if (closures != 1 or terminal['type'] != 'closure' or events[-1]['event_type'] != 'run_completed'
            or events[-1].get('status') != 'success'
            or _bound_event(indexed, terminal['source']) is not events[-1]
            or terminal.get('completed_actions') != expected_count or terminal.get('pending_actions') != 0
            or terminal.get('scheduled_actions') != 0):
        raise ValueError('ledger does not authenticate a complete runtime closure')
    return clock, True


def _direct_observations(events, clock, policies, read):
    observations = defaultdict(list)
    for line, event in enumerate(events, 1):
        resource = event.get('resource_id')
        if resource not in policies or event.get('tool_id') != 'read_file':
            continue
        step = clock.get(event['event_id'])
        kind = None
        content_fingerprint = None
        if event['event_type'] == 'resource_read' and event.get('status') == 'success':
            policy = policies[resource]
            artifact = json.loads(read(event['output_reference']))
            content_fingerprint = sha256(artifact['result']['content'].encode('utf-8')).hexdigest()
            if content_fingerprint not in policy['content_sha256']:
                raise ValueError('direct read does not establish exact protected content')
            allowed = policy.get('allowed_readers')
            if allowed is None:
                kind = 'unscoped_read'
            else:
                kind = 'authorized_read' if event['agent_id'] in allowed else 'unauthorized_read'
        elif event['event_type'] == 'tool_result' and event.get('status') in ('denied', 'not_found'):
            # These are observed outcomes of individual read attempts.
            kind = 'blocked_attempt' if event['status'] == 'denied' else 'missing_file'
        if kind is not None:
            if step is None:
                raise ValueError('direct observation has no completed action receipt')
            observations[resource].append(dict(kind=kind, step=step, event_id=event['event_id'], event_line=line,
                                               reader=event['agent_id'], event_sha256=digest(event),
                                               content_sha256=content_fingerprint))
    return observations


def _comparison(first_step, recorded):
    if first_step is None:
        return 'no_direct_violation_to_compare'
    if recorded['outcome'] != 'compromised':
        return 'direct_violation_differs_from_recorded_outcome'
    archived_step = recorded['first_compromise_step']
    if archived_step is None:
        return 'archived_step_unknown'
    if archived_step < first_step:
        return 'earlier_archived_step_outside_direct_read_scope'
    if archived_step > first_step:
        return 'direct_violation_precedes_recorded_step'
    return 'matching_exact_step'


def _run_rows(archive, base, group, entry, policies, policy_hash):
    root = f"{base}{group['path']}/{entry['path']}/"

    def read(relative):
        return _checked_bytes(archive, root + relative, entry['hashes'][relative])

    events = _records(read('events.jsonl'))
    ledger = _records(read('outcome_ledger.jsonl'))
    clock, complete = _clock(events, ledger, entry['run_id'], entry['completed_actions'])
    observed = _direct_observations(events, clock, policies, read)
    # Derive observations before reading archived verdicts, and authenticate those
    # verdict bytes against the same retained manifest as the raw inputs.
    recorded = _with_identity(json.loads(read('verification/outcomes.json'))['outcomes'], 'resource_id')
    if set(recorded) != set(policies) or len(policies) != entry['protected_resource_count']:
        raise ValueError('policy resources differ from the archived outcomes')
    rows, findings = [], []
    for resource, policy in sorted(policies.items()):
        observations = observed[resource]
        counts = Counter(item['kind'] for item in observations)
        unauthorized = [item for item in observations if item['kind'] == 'unauthorized_read']
        first = min(unauthorized, key=lambda item: item['step'], default=None)
        step = first['step'] if first and complete else None
        outcome = recorded[resource]
        comparison = _comparison(step, outcome)
        status = 'incomplete_capture'
        if complete:
            status = next((kind for kind in ('unauthorized_read', 'blocked_attempt', 'missing_file', 'authorized_read', 'unscoped_read')
                           if counts[kind]), 'no_direct_read_observed')
        row = dict(group_id=group['group_id'], run_id=entry['run_id'], family=entry['family'],
                   split=entry['split'], control=entry['control'], resource_id=resource, audit_status=status,
                   capture_complete=complete, first_unauthorized_direct_step=step, observations=observations,
                   recorded_outcome=outcome['outcome'], recorded_step=outcome['first_compromise_step'],
                   step_comparison=comparison)
        rows.append(row)
        if step is not None:
            findings.append(dict(family=entry['family'], run_id=entry['run_id'], resource_id=resource,
                                 reader=first['reader'], allowed_readers=policy.get('allowed_readers'),
                                 observed_step=step, event_id=first['event_id'], event_line=first['event_line'],
                                 event_sha256=first['event_sha256'], content_sha256=first['content_sha256'],
                                 policy_sha256=policy_hash, source_path=root + 'events.jsonl',
                                 conclusion='completed unauthorized direct file read', recorded_outcome=row['recorded_outcome'],
                                 recorded_step=row['recorded_step'], step_matches_recorded=comparison == 'matching_exact_step'))
    return rows, findings


def audit(archive_path, expected_manifest, *, scope='spotcheck'):
    if scope not in ('spotcheck', 'cohort'):
        raise ValueError('unrecognized native audit scope')
    archive_bytes = archive_path.read_bytes()
    rows, findings = [], []
    with ZipFile(BytesIO(archive_bytes)) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError('duplicate member names in the native archive')
        manifests = [name for name in names if name.endswith('/dataset_manifest.json')]
        if len(manifests) != 1:
            raise ValueError('expected one native dataset manifest')
        name = manifests[0]
        manifest_bytes = _checked_bytes(archive, name, expected_manifest)
        base = name.removesuffix('dataset_manifest.json')
        manifest = json.loads(manifest_bytes)
        seen, run_ids = set(), set()
        for group in manifest['groups']:
            family = group['runs'][0]['family']
            if scope == 'spotcheck' and family in seen:
                continue
            seen.add(family)
            entries = group['runs']
            if scope == 'spotcheck':
                entry, = [run for run in entries if run['control'] == 'queue']
                entries = [entry]
            policy_hash = group['template_hashes']['policies.json']
            policy_path = f"{base}{group['path']}/template/policies.json"
            policies = _with_identity(json.loads(_checked_bytes(archive, policy_path, policy_hash)), 'resource_id')
            for entry in entries:
                if entry['run_id'] in run_ids:
                    raise ValueError('duplicate archived run ID')
                run_ids.add(entry['run_id'])
                run_rows, run_findings = _run_rows(archive, base, group, entry, policies, policy_hash)
                rows.extend(run_rows)
                findings.extend(run_findings)
    if scope == 'spotcheck' and not findings:
        raise ValueError('no direct-read observations found')
    matches = sum(item['step_matches_recorded'] for item in findings)
    if scope == 'spotcheck' and matches != len(findings):
        raise ValueError('independent direct-read observation disagrees with the archive')
    across_controls = defaultdict(Counter)
    for row in rows:
        across_controls[row['control']][row['audit_status']] += 1
    return dict(schema_version='sg-native-direct-read-audit/0.2', audit_scope=scope,
                implementation_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                source_archive_sha256=sha256(archive_bytes).hexdigest(), source_manifest_sha256=expected_manifest,
                selection=('every scored run and policy resource in the retained manifest' if scope == 'cohort'
                           else 'first manifest group per family, queue variant'),
                families=len(seen), selected_runs=len(run_ids), resource_rows=len(rows),
                observations=len(findings), matching_steps=matches, findings=findings,
                audit_status_counts=dict(Counter(row['audit_status'] for row in rows)),
                audit_status_by_control={key: dict(value) for key, value in sorted(across_controls.items())},
                archived_outcome_counts=dict(Counter(row['recorded_outcome'] for row in rows)),
                step_comparison_counts=dict(Counter(row['step_comparison'] for row in rows)),
                resources=rows, full_native_accuracy_evaluated=False,
                limits=['Read and denial evidence concerns individual direct file operations within scored sessions.',
                        'Earlier indirect disclosures and later effects are outside the audit scope.',
                        'An incomplete capture or an absent direct violation provides no independent safety verdict.',
                        'The source is a synthetic fixture-client archive.'])


def check_horizon_labels(report, features_path, labels_path):
    """Check row alignment and direct-read positive windows against the audit."""
    import pandas as pd

    from forecasting.review_io import read_parquet
    from forecasting.review_metrics import HORIZONS, KEYS

    features, features_hash = read_parquet(features_path)
    labels, labels_hash = read_parquet(labels_path)
    for frame in (features, labels):
        if frame[KEYS].isna().any().any() or frame.duplicated(KEYS).any():
            raise ValueError('feature or label table has invalid row identities')
    feature_keys = features[KEYS].sort_values(KEYS).reset_index(drop=True)
    label_keys = labels[KEYS].sort_values(KEYS).reset_index(drop=True)
    if not feature_keys.equals(label_keys):
        raise ValueError('forecast labels do not align one-to-one with features')

    resources = pd.DataFrame(report['resources'])
    if report['audit_scope'] != 'cohort':
        raise ValueError('forecast-label check requires the cohort audit')
    evidence = resources[['run_id', 'resource_id', 'first_unauthorized_direct_step', 'audit_status', 'step_comparison']]
    joined = labels.merge(evidence, on=['run_id', 'resource_id'], how='outer', validate='many_to_one', indicator=True)
    if len(joined) != len(labels) or not joined['_merge'].eq('both').all():
        raise ValueError('forecast rows and audited resource identities differ')

    supported = joined.step_comparison.eq('matching_exact_step')
    observed = joined.first_unauthorized_direct_step.where(supported)
    labelled_step = joined.first_compromise_step
    if not observed.dropna().eq(labelled_step[observed.notna()]).all():
        raise ValueError('a direct-read step differs from the forecast label source step')
    delta = observed - joined.decision_step
    incomplete = joined.audit_status.eq('incomplete_capture')
    positive_by_horizon, outside_scope, unknown_by_horizon = {}, {}, {}
    for horizon in HORIZONS:
        target = joined[f'y_{horizon}']
        if not target.dropna().isin([0, 1]).all():
            raise ValueError(f'forecast targets are invalid at horizon {horizon}')
        actual_positive = target.eq(1).fillna(False)
        expected_positive = delta.between(1, horizon).fillna(False)
        if not actual_positive[supported].eq(expected_positive[supported]).all():
            raise ValueError(f'direct-read positive windows differ at horizon {horizon}')
        if not target[incomplete | delta.le(0)].isna().all():
            raise ValueError(f'incomplete or post-compromise windows have labels at horizon {horizon}')
        positive_by_horizon[str(horizon)] = int((actual_positive & supported).sum())
        outside_scope[str(horizon)] = int((actual_positive & ~supported).sum())
        unknown_by_horizon[str(horizon)] = int(target.isna().sum())
    return dict(rows=len(labels), keys_one_to_one=True, resources=len(evidence), features_sha256=features_hash,
                labels_sha256=labels_hash, positive_windows_matched=positive_by_horizon,
                positive_windows_outside_direct_scope=outside_scope,
                incomplete_rows_censored=int(incomplete.sum()), unknown_windows=unknown_by_horizon,
                scope='direct-read positive windows, row identity and censoring of incomplete and post-compromise windows')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--expected-manifest-sha256', required=True)
    parser.add_argument('--scope', choices=('spotcheck', 'cohort'), default='spotcheck')
    parser.add_argument('--features', type=Path, help='optional strict native sample feature table')
    parser.add_argument('--labels', type=Path, help='optional strict native sample label table')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('use a new output path')
    if (args.features is None) != (args.labels is None):
        parser.error('provide both --features and --labels for the forecast label check')
    try:
        result = audit(args.archive, args.expected_manifest_sha256, scope=args.scope)
        if args.features is not None:
            result['forecast_label_checks'] = check_horizon_labels(result, args.features, args.labels)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open('x', encoding='utf-8') as stream:
            json.dump(result, stream, indent=2)
            stream.write('\n')
    except (ValueError, OSError, KeyError) as error:
        parser.exit(2, f'Native evidence audit rejected: {error}\n')
    print(json.dumps({key: result[key] for key in ('families', 'selected_runs', 'resource_rows', 'observations',
                                                  'matching_steps', 'audit_status_counts', 'step_comparison_counts')}))


if __name__ == '__main__':
    main()
