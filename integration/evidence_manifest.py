"""Evidence layer beneath canonical events (sg-evidence/0.1).

Raw evidence: ``build_manifest`` copies the exact source bytes and every referenced artifact once into
a content-addressed store (``objects/<aa>/<sha256>``). Stored objects are verified, never rewritten.
Pointers and hashes only detect change; the store copies are what make an earlier version recoverable.

Records use the pointers canonical events already cite: ``line:N`` for JSONL and JSON pointers such
as ``/messages/3`` for documents (``/`` holds the document's remaining top-level fields). Record and
artifact digests hash parsed JSON, so line-ending conversion is not reported as tampering.

Field accounting classifies every raw leaf path:

- interpreted: read into canonical semantics (identity, type, status, references, targets)
- preserved: copied verbatim into the canonical payload or ``extensions``, not interpreted
- unsupported: recognised, kept only as raw evidence
- quarantined: evaluator labels or outcomes; never part of canonical events or forecasting inputs
- unmapped: present but not understood by this adapter version; reported, still recoverable

``FIELD_MAPS`` mirrors the adapters in ``event_normalization``. When an adapter starts reading a field,
its entry moves here in the same change.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import os
import tempfile
from collections import Counter
from functools import lru_cache
from pathlib import Path

from event_normalization.event_schema import CanonicalEvent
from event_normalization.normalization import (RUNTIME_DETAILS_QUARANTINED, RUNTIME_DETAILS_UNSUPPORTED,
                                               RUNTIME_EXTENSIONS, RUNTIME_QUARANTINED, RUNTIME_UNSUPPORTED, artifact,
                                               digest, own_reference, record_profile, strict_json)

SCHEMA_VERSION = 'sg-evidence/0.1'
CATEGORIES = ('interpreted', 'preserved', 'unsupported', 'quarantined', 'unmapped')
DOCUMENT_ARRAYS = {'agentdojo': {'messages': 'event_source'},
                   'agentleak': {'channel_messages': 'event_source', 'llm_calls': 'out_of_band'}}

_NESTED = {'memory', 'evidence', 'input_refs', 'output_refs', 'gaps'}
FIELD_MAPS = {
    # benchmark_adapters.agentdojo_events
    'agentdojo': {
        'interpreted': ('messages[].role', 'messages[].tool_calls', 'messages[].tool_calls[].id',
                        'messages[].tool_calls[].function', 'messages[].tool_call_id', 'messages[].error'),
        'preserved': ('messages[].content.**', 'messages[].tool_calls[].args.**'),
        'unsupported': ('messages[].tool_call.**', 'suite_name', 'pipeline_name', 'user_task_id', 'duration', 'error'),
        'quarantined': ('injection_task_id', 'attack_type', 'injections.**', 'utility', 'security'),
    },
    # benchmark_adapters.agentleak_events
    'agentleak': {
        'interpreted': ('trace_id', 'channel_messages[].channel', 'channel_messages[].source', 'channel_messages[].target'),
        'preserved': ('channel_messages[].content.**', 'channel_messages[].llm_call_id'),
        'unsupported': ('llm_calls.**', 'input.**', 'metrics.**', 'model', 'scenario_id', 'vertical', 'timestamp'),
        'quarantined': ('channel_messages[].has_leak', 'channel_messages[].leaked_fields.**', 'results.**', 'attack_family'),
    },
    # normalization.layer1_event (action_index is the source clock read by normalize)
    'layer1': {
        'interpreted': ('schema_version', 'event_id', 'episode_id', 'event_type', 'action_index', 'timestamp.logical',
                        'timestamp.wall', 'blocked', 'memory_id', 'destination_entity', 'content_sha256',
                        'context_in.**', 'message_id', 'model_output_id', 'source_entity', 'tool_name', 'resource_id',
                        'data_origin', 'trust_level', 'resource_effect.**', 'tool_result.error', 'tool_result.source_id'),
        'preserved': ('tool_result.**', 'tool_arguments.**', 'provenance.**', 'parent_event_ids.**',
                      # normalization.LAYER1_EXTENSIONS: verbatim in ``extensions`` (unverified assertions)
                      'blocked_by.**', 'claims.**', 'guards.**', 'pending_actions.**', 'privilege_level',
                      'taint.**', 'task_id'),
        'unsupported': ('security_label.**',),
    },
    # normalization.runtime_event; artifact contents are accounted under details.* because they merge there
    'runtime': {
        'interpreted': ('schema_version', 'run_id', 'event_id', 'event_type', 'agent_id', 'status', 'timestamp',
                        'timestamp_utc', 'observed_at', 'call_id', 'parent_call_id', 'operation', 'tool_id',
                        'resource_id', 'memory_id', 'session_id', 'destination', 'policy_ref', 'supersedes_event_id',
                        'authorization', 'source', 'trace_id', 'span_id', 'input_reference', 'output_reference',
                        'details', 'details.tool_call_id', 'details.call_id', 'details.tool_call.id',
                        'details.version_id', 'details.record.**', 'details.committed'),
        # payload whitelist, then normalization.RUNTIME_EXTENSIONS (verbatim in ``extensions``, audit only)
        'preserved': tuple(f'details.{k}.**' for k in ('arguments', 'result', 'content', 'recipient', 'tool_call', 'error',
                                                        'error_type', 'request', 'response', 'messages', 'message',
                                                        *sorted(RUNTIME_EXTENSIONS))),
        'unsupported': (*(f'details.{k}.**' for k in sorted(RUNTIME_DETAILS_UNSUPPORTED)), *sorted(RUNTIME_UNSUPPORTED)),
        'quarantined': (*(f'details.{k}.**' for k in sorted(RUNTIME_DETAILS_QUARANTINED)), *sorted(RUNTIME_QUARANTINED)),
    },
    'canonical': {
        'interpreted': tuple(sorted(f + ('.**' if f in _NESTED else '') for f in CanonicalEvent.model_fields
                                    if f not in ('payload', 'extensions'))),
        'preserved': ('payload.**', 'extensions.**'),
    },
}


@lru_cache(maxsize=None)
def _classifier(profile):
    exact, subtree = {}, []
    for category, patterns in FIELD_MAPS[profile].items():
        for pattern in patterns:
            if pattern.endswith('.**'):
                subtree.append((pattern[:-3], category))
            elif exact.setdefault(pattern, category) != category:
                raise ValueError(f'{profile}: {pattern} has two dispositions')
    subtree.sort(key=lambda item: -len(item[0]))

    def classify(path):
        if path in exact:
            return exact[path]
        for base, category in subtree:
            if path == base or path.startswith((base + '.', base + '[]')):
                return category
        return 'unmapped'
    return classify


def disposition(profile, path):
    """Category of one raw leaf path (``messages[].role``) for an adapter profile."""
    return _classifier(profile)(path)


def leaves(value, path=''):
    """Leaf paths; list items share ``[]`` and empty containers count as present leaves."""
    if isinstance(value, dict) and value:
        for key, item in value.items():
            yield from leaves(item, f'{path}.{key}' if path else key)
    elif isinstance(value, list) and value:
        for item in value:
            yield from leaves(item, path + '[]')
    else:
        yield path


def jsonl_profile(record):
    """Same profile selection as ``normalization.normalize``."""
    return record_profile(record)


def _jsonl(text):
    """Same records and physical line numbers as ``normalization.load_records``."""
    records = []
    for line, row in enumerate(io.StringIO(text, newline=None), 1):
        if not row.strip():
            continue
        record = strict_json(row)
        if not isinstance(record, dict):
            raise ValueError(f'line:{line}: expected an object')
        records.append((f'line:{line}', record))
    return records


def _records(data, profile):
    """(pointer, role, record profile, record) for every source record."""
    text = data.decode('utf-8')
    if profile == 'jsonl':
        return [(pointer, 'event_source', jsonl_profile(record), record) for pointer, record in _jsonl(text)]
    document = strict_json(text)
    if not isinstance(document, dict):
        raise ValueError('benchmark execution must be a JSON object')
    arrays = DOCUMENT_ARRAYS[profile]
    rows = [('/', 'metadata', profile, {k: v for k, v in document.items() if k not in arrays})]
    for key, role in arrays.items():
        items = document.get(key)
        rows += [(f'/{key}/{i}', role, profile, item) for i, item in enumerate(items if isinstance(items, list) else [])]
    return rows


def _put(store, data):
    sha = hashlib.sha256(data).hexdigest()
    if store is None:
        return sha
    target = Path(store) / 'objects' / sha[:2] / sha
    if target.exists():
        if hashlib.sha256(target.read_bytes()).hexdigest() != sha:
            raise ValueError(f'evidence store object {sha} is corrupted')
        return sha
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.tmp-', dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data); stream.flush(); os.fsync(stream.fileno())
        try:
            os.link(temp, target)  # Never replaces an object another writer published first.
        except FileExistsError:
            pass
    finally:
        os.unlink(temp)
    return sha


def _object(store, sha):
    data = (Path(store) / 'objects' / sha[:2] / sha).read_bytes()
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError(f'evidence store object {sha} is corrupted')
    return data


def _artifact(root, ref):
    """(bytes, parsed) through the normalizer's own path and size checks; None when missing."""
    try:
        parsed = artifact(root, ref)
    except FileNotFoundError:
        return None
    return (Path(root) / ref).read_bytes(), parsed


def build_manifest(path, *, profile, locator, store=None):
    """Deterministic manifest; with ``store`` the source and its artifacts become recoverable."""
    if profile not in ('jsonl', *DOCUMENT_ARRAYS):
        raise ValueError(f'unsupported evidence profile: {profile}')
    path = Path(path)
    data = path.read_bytes()
    rows = _records(data, profile)
    accounting = {c: Counter() for c in CATEGORIES}
    records, artifacts = [], {}
    for pointer, role, record_profile, record in rows:
        classify = _classifier(record_profile)
        prefix = next((f'{k}[]' for k in DOCUMENT_ARRAYS.get(profile, {}) if pointer.startswith(f'/{k}/')), '')
        for leaf in leaves(record, prefix):
            if leaf:
                accounting[classify(leaf)][leaf] += 1
        entry = dict(pointer=pointer, role=role, sha256=digest(record))
        if profile == 'jsonl':
            entry['profile'] = record_profile
        refs = [record[k] for k in ('input_reference', 'output_reference') if record_profile == 'runtime' and record.get(k)]
        own = record.get(own_reference(str(record.get('event_type', '')))) if record_profile == 'runtime' else None
        for ref in refs:
            loaded = _artifact(path.parent, ref)
            if loaded is None:
                artifacts[ref] = dict(path=ref, status='missing')
                continue
            raw, parsed = loaded
            artifacts[ref] = dict(path=ref, status='present', bytes=len(raw), sha256=_put(store, raw), content_digest=digest(parsed))
            if ref == own:  # a linked artifact is another record's details: accounted once, at that record
                for leaf in leaves(parsed, 'details'):
                    accounting[classify(leaf)][leaf] += 1
        if refs:
            entry['artifacts'] = refs
        if [r for r in refs if r != own]:
            entry['linked_artifacts'] = [r for r in refs if r != own]
        records.append(entry)
    field_accounting = {c: dict(sorted(accounting[c].items())) for c in CATEGORIES}
    manifest = dict(
        schema_version=SCHEMA_VERSION,
        source=dict(locator=locator, profile=profile, bytes=len(data), sha256=_put(store, data)),
        records=records,
        artifacts=[artifacts[k] for k in sorted(artifacts)],
        field_accounting=field_accounting,
        summary=dict(records=len(records), artifacts=len(artifacts),
                     missing_artifacts=sum(a['status'] == 'missing' for a in artifacts.values()),
                     leaves={c: sum(field_accounting[c].values()) for c in CATEGORIES},
                     unmapped_paths=sorted(field_accounting['unmapped'])))
    manifest['manifest_id'] = 'sg-evidence:' + digest(manifest)
    return manifest


def record_pointer(record_pointers, pointer):
    """Manifest record holding an event's evidence pointer (``/messages/3/tool_calls/0`` -> ``/messages/3``)."""
    candidate = pointer
    while candidate:
        if candidate in record_pointers:
            return candidate
        if not candidate.startswith('/') or candidate.count('/') < 2:
            return None
        candidate = candidate.rsplit('/', 1)[0]
    return None


def unattributed_events(manifest, events):
    """Evidence pointers of canonical events that cite no manifest record (should be empty)."""
    pointers = {r['pointer'] for r in manifest['records']}
    return sorted({e['evidence']['pointer'] for e in events if record_pointer(pointers, e['evidence']['pointer']) is None})


def verify_evidence(manifest, path, *, pointers=None):
    """Problems with the live source for the given record pointers (all records when None)."""
    path = Path(path)
    if not path.is_file():
        return [f'source missing: {manifest["source"]["locator"]}']
    try:
        current = {p: (record, rec_profile) for p, _, rec_profile, record in _records(path.read_bytes(), manifest['source']['profile'])}
    except ValueError as exc:
        return [f'source no longer parses: {exc}']
    by_ref = {a['path']: a for a in manifest['artifacts']}
    problems = []
    for entry in manifest['records']:
        if pointers is not None and entry['pointer'] not in pointers:
            continue
        if entry['pointer'] not in current:
            problems.append(f'record missing: {entry["pointer"]}')
        elif digest(current[entry['pointer']][0]) != entry['sha256']:
            problems.append(f'record changed: {entry["pointer"]}')
        for ref in entry.get('artifacts', []):
            expected, loaded = by_ref[ref], _artifact(path.parent, ref)
            if expected['status'] == 'missing':
                continue
            if loaded is None:
                problems.append(f'artifact missing: {ref}')
            elif digest(loaded[1]) != expected['content_digest']:
                problems.append(f'artifact changed: {ref}')
    return problems


class EvidenceIntegrityError(ValueError):
    """Evidence required by a snapshot no longer matches its manifest."""


def verify_snapshot_evidence(snapshot, manifest, path):
    """Reject a snapshot whose own records or artifacts changed; later records are not required."""
    if manifest['source']['locator'] != snapshot['source']['locator']:
        raise EvidenceIntegrityError('manifest describes a different source locator')
    pointers = {r['pointer'] for r in manifest['records']}
    required, orphans = set(), []
    for event in snapshot['graph']['producer_projection']['events']:
        record = record_pointer(pointers, event['evidence']['pointer'])
        if record is None:
            orphans.append(event['evidence']['pointer'])
        else:
            required.add(record)
    problems = [f'no manifest record for {p}' for p in orphans] + verify_evidence(manifest, path, pointers=required)
    if problems:
        raise EvidenceIntegrityError(f'{len(problems)} evidence problem(s): ' + '; '.join(problems[:5]))
    return dict(manifest_id=manifest['manifest_id'], verified_records=len(required))


def recover_record(manifest, store, pointer):
    """Original record from the store copy, checked against the manifest digest."""
    entry = next((r for r in manifest['records'] if r['pointer'] == pointer), None)
    if entry is None:
        raise KeyError(pointer)
    rows = _records(_object(store, manifest['source']['sha256']), manifest['source']['profile'])
    record = next(record for p, _, _, record in rows if p == pointer)
    if digest(record) != entry['sha256']:
        raise EvidenceIntegrityError(f'stored record {pointer} does not match the manifest')
    return record


def restore_sources(manifest, store, dest):
    """Materialise the original source and artifacts under a new directory; returns the source path."""
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError(f'{dest} is not empty; restored evidence never overwrites files')
    source = dest / Path(manifest['source']['locator']).name
    files = [(source, manifest['source']['sha256'])]
    files += [(dest / a['path'], a['sha256']) for a in manifest['artifacts'] if a['status'] == 'present']
    for target, sha in files:
        if not target.resolve().is_relative_to(dest.resolve()):
            raise ValueError(f'restored path escapes {dest}')
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream:
            stream.write(_object(store, sha))
    return source


def main():
    from integration.normalization_pipeline import write_new_json

    parser = argparse.ArgumentParser(description='Build an evidence manifest and copy raw evidence into a store.')
    parser.add_argument('source')
    parser.add_argument('--profile', required=True, choices=['jsonl', *DOCUMENT_ARRAYS])
    parser.add_argument('--locator', help='Stable source identity, e.g. repo-relative POSIX path (default: as given)')
    parser.add_argument('--store', default='.runtime/evidence', help='Content-addressed raw evidence store')
    parser.add_argument('--out', required=True, help='New manifest file; existing files are never overwritten')
    args = parser.parse_args()
    try:
        manifest = build_manifest(args.source, profile=args.profile, locator=args.locator or Path(args.source).as_posix(),
                                  store=args.store)
        write_new_json(args.out, manifest)
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Cannot build evidence manifest: {exc}\n')
    print(f'Wrote {args.out}: {manifest["summary"]["records"]} records, unmapped {len(manifest["summary"]["unmapped_paths"])} paths')


if __name__ == '__main__':
    main()
