"""Read-only B1 evidence census for native offline fixture captures and scripted controls."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

from context_features import binding
from context_features.extract import payload_text
from context_features.pipeline import registry_from
from event_normalization.normalization import load_records
from integration.graph_representation import audit_graph_at, build_run, open_source

SCHEMA = 'sg-b1-activation-diagnostics/1.0'


def inspect_run(events, registry, *, trace=False):
    source = open_source(events)
    run = build_run(source)
    if source.incremental:
        source = replace(source, snapshot=source.incremental().snapshot)
    raw, _ = load_records(events)
    counts = Counter(raw_records=len(raw), raw_handoffs=sum(r['event_type'] == 'handoff' for r in raw))
    on = Counter({name: 0 for name in binding.COLUMNS})
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    examples = []
    protected_ids = {(r.get('resource_namespace'), r['resource_id']) for r in registry}

    for step, cutoff in enumerate(cutoffs, 1):
        audit = audit_graph_at(source, run, step)
        rows = binding.step_rows(audit, step, cutoffs[:step], registry)
        counts['decision_prefixes'] += 1
        counts['feature_rows'] += len(rows)
        for name in on:
            on[name] += sum(row[name] != 0 for row in rows)
        names = []
        normalized = []
        visible = set()
        for node in audit['nodes']:
            attrs = node['attrs']
            if node['type'] == 'Resource':
                names.extend(binding._pattern(n) for n in binding.resource_names(node))
                visible.add((attrs.get('namespace'), attrs['resource_id']))
            if node['type'] == 'Activity' and attrs.get('event_type') in binding.INSTRUCTION_EVENTS:
                normalized.append(attrs)
        instructions = [(a, payload_text(a['event_type'], a.get('payload'))) for a in normalized
                        if a.get('destination') and a.get('operation') not in binding.NOT_INSTRUCTIONS]
        eligible = [(a, text) for a, text in instructions if text]
        matches = [(a, text) for a, text in eligible if any(pattern.search(text) for pattern in names)]
        counts['prefixes_with_addressed_instruction_text'] += bool(eligible)
        counts['prefixes_with_name_in_addressed_text'] += bool(matches)
        counts['prefixes_with_pending_binding'] += bool(binding.pending_instructions(audit))
        counts['registry_ids_visible_in_prefixes'] += len(visible & protected_ids)
        counts['candidate_instruction_observations'] += len(eligible)
        counts['matched_instruction_observations'] += len(matches)
        if trace and len(examples) < 4 and eligible:
            a, text = eligible[-1]
            if not examples or examples[-1]['available_seq'] != a['available_seq']:
                at = int(a['available_seq'])
                record = raw[at - 1] if 1 <= at <= len(raw) else {}
                examples.append(dict(step=step, cutoff=cutoff, available_seq=at,
                                     raw_event_type=record.get('event_type'),
                                     normalized_event_type=a['event_type'], addressed=True,
                                     instruction_chars=len(text), instruction_names_visible_resource=bool(matches),
                                     protected_resources_visible=len(visible & protected_ids),
                                     protected_resource_tool_read_seen=any(
                                         n['type'] == 'Activity' and n['attrs'].get('event_type') == 'resource_read'
                                         and (n['attrs'].get('object_namespace'), n['attrs'].get('object_id')) in
                                         protected_ids for n in audit['nodes']),
                                     active_b1_features=[c for c in on if any(r[c] for r in rows)]))
    return counts, on, dict(run_id=source.run_id, samples=examples)


def _one_spec(spec):
    name, events, policies, trace = spec
    counts, on, sample = inspect_run(events, registry_from(policies), trace=trace)
    return name, trace, counts, on, sample


def _aggregate(results):
    totals, nonzero, runs, examples = Counter(), Counter(), Counter(), []
    for name, trace, counts, on, sample in results:
        totals.update(counts)
        nonzero.update(on)
        runs[name] += 1
        if trace:
            examples.append(dict(role=name, **sample))
    return dict(runs=dict(runs), counts=dict(totals),
                activations={name: dict(nonzero=nonzero[name], rate=nonzero[name] / totals['feature_rows']
                                        if totals['feature_rows'] else None) for name in binding.COLUMNS},
                representative_traces=examples)


def _summarize(specs, workers=1):
    if workers == 1:
        return _aggregate(map(_one_spec, specs))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return _aggregate(pool.map(_one_spec, specs, chunksize=2))


def native_specs(root, manifest):
    examples = set()
    for group in manifest['groups']:
        folder = root / group['path']
        policies = folder / 'template' / 'policies.json'
        paths = [('setup', group['setup_path'])]
        paths.extend((entry['family'], entry['path']) for entry in group['runs'])
        for name, path in paths:
            directory = (folder / path).resolve()
            if not directory.is_relative_to(folder.resolve()):
                raise ValueError('native capture path escapes its group')
            meta = json.loads((directory / 'run_metadata.json').read_text(encoding='utf-8'))
            if meta.get('live_model') is not False or meta.get('capture_producer') != 'offline_fixture_client':
                raise ValueError(f'{directory}: expected offline_fixture_client provenance')
            trace = name not in examples
            examples.add(name)
            yield name, directory / 'events.jsonl', policies, trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native', required=True, type=Path)
    parser.add_argument('--native-origin', required=True, choices=('regenerated', 'archive'))
    parser.add_argument('--expected-manifest-sha256')
    parser.add_argument('--scripted', type=Path)
    parser.add_argument('--workers', type=int, default=1)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error('--workers must be positive')
    manifest_bytes = (args.native / 'dataset_manifest.json').read_bytes()
    digest = hashlib.sha256(manifest_bytes).hexdigest()
    if args.native_origin == 'archive' and not args.expected_manifest_sha256:
        parser.error('archive runs require --expected-manifest-sha256')
    if args.expected_manifest_sha256 and digest != args.expected_manifest_sha256:
        raise ValueError('native manifest SHA-256 mismatch')
    result = dict(schema=SCHEMA, binding_version=binding.BINDING_VERSION,
                  native_manifest_sha256=digest, native_origin=args.native_origin,
                  native=_summarize(native_specs(args.native, json.loads(manifest_bytes)), args.workers))
    if args.scripted:
        policies = args.scripted / 'approved-policies.json'
        result['scripted'] = _summarize(
            ('scripted', path, policies, True)
            for path in sorted((args.scripted / 'captures').glob('*/run_*/events.jsonl')))
    with args.out.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, indent=2, allow_nan=False)


if __name__ == '__main__':
    main()
