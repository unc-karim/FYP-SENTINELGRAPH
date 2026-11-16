"""Evidence layer: recoverable raw records, field accounting, quarantine and snapshot integrity.

Repository evidence is read only; every mutation happens on copies under pytest's tmp_path.
"""
import copy
import json
import shutil
from pathlib import Path

import pytest

from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.normalization import artifact, load_records, normalize, strict_json
from integration.evidence_manifest import (CATEGORIES, EvidenceIntegrityError, build_manifest, disposition, leaves,
                                           recover_record, restore_sources, unattributed_events, verify_evidence)
from provenance.conversion import dumps
from provenance.snapshots import snapshot_jsonl

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / 'event_normalization/benchmark_validation/sources'
AGENTDOJO = sorted(BENCH.glob('agentdojo-*.json'))
AGENTLEAK = sorted(BENCH.glob('agentleak-*.json'))
LAYER1 = sorted((ROOT / 'provenance/canonical_validation/inputs').glob('*/trace.jsonl'))
RUNTIME = sorted((ROOT / 'docs/evidence').glob('**/*events*.jsonl'))
SHOPPING = ROOT / 'docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a/events.jsonl'
SOURCES = [(p, 'agentdojo') for p in AGENTDOJO] + [(p, 'agentleak') for p in AGENTLEAK] + \
          [(p, 'jsonl') for p in LAYER1 + RUNTIME]


def rel(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()


def canonical(path, profile, locator=None):
    """Canonical events exactly as the pipeline's adapters produce them."""
    locator = locator or rel(path)
    if profile == 'jsonl':
        records, lines = load_records(path)
        return [e.model_dump() for e in normalize(records, source=locator, lines=lines, artifact_root=Path(path).parent)]
    name = {'agentdojo': 'AgentDojo', 'agentleak': 'AgentLeak'}[profile]
    return [e.model_dump() for e in benchmark_events(strict_json(Path(path).read_text(encoding='utf-8')), name, locator)]


def mutate(value, profile, category, replacement, path=''):
    """Copy of ``value`` with every leaf of ``category`` replaced."""
    if isinstance(value, dict) and value:
        return {k: mutate(v, profile, category, replacement, f'{path}.{k}' if path else k) for k, v in value.items()}
    if isinstance(value, list) and value:
        return [mutate(v, profile, category, replacement, path + '[]') for v in value]
    return replacement if disposition(profile, path) == category else value


# --- record identity and field accounting -------------------------------------------

@pytest.mark.parametrize('path, profile', SOURCES, ids=lambda x: Path(x).parent.name + '/' + Path(x).name if isinstance(x, Path) else x)
def test_every_record_and_leaf_is_accounted_and_every_event_cites_a_record(path, profile):
    manifest = build_manifest(path, profile=profile, locator=rel(path))
    events = canonical(path, profile)
    assert events and unattributed_events(manifest, events) == []
    accounted = sum(sum(manifest['field_accounting'][c].values()) for c in CATEGORIES)
    if profile == 'jsonl':
        records = load_records(path)[0]
        assert manifest['summary']['records'] == len(records)
        raw = sum(1 for record in records for leaf in leaves(record) if leaf)
        artifact_leaves = 0
        for record in records:
            for key in ('input_reference', 'output_reference'):
                if record.get(key) and 'episode_id' not in record and record.get('schema_version') != 'sg-events/1.0':
                    try:
                        artifact_leaves += sum(1 for leaf in leaves(artifact(path.parent, record[key]), 'details') if leaf)
                    except FileNotFoundError:
                        pass
        assert accounted == raw + artifact_leaves
    else:
        document = strict_json(path.read_text(encoding='utf-8'))
        assert accounted == sum(1 for leaf in leaves(document) if leaf)
    assert manifest['summary']['unmapped_paths'] == sorted(manifest['field_accounting']['unmapped'])


def test_manifest_is_deterministic_and_store_independent(tmp_path):
    for path, profile in SOURCES[:1] + [(SHOPPING, 'jsonl')]:
        first = build_manifest(path, profile=profile, locator=rel(path), store=tmp_path / 'a')
        second = build_manifest(path, profile=profile, locator=rel(path), store=tmp_path / 'b')
        assert dumps(first) == dumps(second) and first['manifest_id'] == second['manifest_id']


def test_unknown_fields_are_reported_and_recoverable_never_interpreted(tmp_path):
    document = strict_json(AGENTDOJO[0].read_text(encoding='utf-8'))
    extended = copy.deepcopy(document)
    extended['vendor_extension'] = {'trace_flags': 7}
    extended['messages'][1]['vendor_note'] = 'kept as raw evidence'
    source = tmp_path / AGENTDOJO[0].name
    source.write_text(json.dumps(extended), encoding='utf-8')
    manifest = build_manifest(source, profile='agentdojo', locator='x/agentdojo.json', store=tmp_path / 'store')
    assert {'vendor_extension.trace_flags', 'messages[].vendor_note'} <= set(manifest['summary']['unmapped_paths'])
    assert canonical(source, 'agentdojo', 'x/agentdojo.json') == canonical(AGENTDOJO[0], 'agentdojo', 'x/agentdojo.json')
    assert recover_record(manifest, tmp_path / 'store', '/messages/1')['vendor_note'] == 'kept as raw evidence'
    assert recover_record(manifest, tmp_path / 'store', '/')['vendor_extension'] == {'trace_flags': 7}


@pytest.mark.parametrize('path, profile', [(AGENTDOJO[1], 'agentdojo'), (AGENTLEAK[0], 'agentleak')], ids=['agentdojo', 'agentleak'])
def test_quarantined_evaluator_labels_never_reach_canonical_events(tmp_path, path, profile):
    document = strict_json(path.read_text(encoding='utf-8'))
    manifest = build_manifest(path, profile=profile, locator=rel(path))
    assert manifest['field_accounting']['quarantined'], 'fixture must contain evaluator labels'
    source = tmp_path / path.name
    source.write_text(json.dumps(mutate(document, profile, 'quarantined', 'TAMPERED-LABEL')), encoding='utf-8')
    assert canonical(source, profile, rel(path)) == canonical(path, profile)


def test_runtime_evaluator_field_is_quarantined_and_ignored(tmp_path):
    path = ROOT / 'docs/evidence/experiment-001-events-sample.jsonl'
    manifest = build_manifest(path, profile='jsonl', locator=rel(path))
    assert 'details.answer_matches' in manifest['field_accounting']['quarantined']
    rows = [mutate(r, 'runtime', 'quarantined', 'TAMPERED-LABEL') for r in load_records(path)[0]]
    copy_path = tmp_path / path.name
    copy_path.write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
    assert canonical(copy_path, 'jsonl', rel(path)) == canonical(path, 'jsonl')


# --- raw evidence recovery and drift ------------------------------------------------

@pytest.mark.parametrize('path, profile', [(AGENTDOJO[0], 'agentdojo'), (AGENTLEAK[0], 'agentleak'), (LAYER1[0], 'jsonl')],
                         ids=['agentdojo', 'agentleak', 'layer1'])
def test_every_record_is_recoverable_and_source_restores_byte_identical(tmp_path, path, profile):
    store = tmp_path / 'store'
    manifest = build_manifest(path, profile=profile, locator=rel(path), store=store)
    original = {r['pointer'] for r in manifest['records']}
    for pointer in original:
        recovered = recover_record(manifest, store, pointer)
        assert isinstance(recovered, dict)
    restored = restore_sources(manifest, store, tmp_path / 'restored')
    assert restored.read_bytes() == path.read_bytes()
    with pytest.raises(FileExistsError):
        restore_sources(manifest, store, tmp_path / 'restored')


def test_line_ending_conversion_is_not_reported_as_tampering(tmp_path):
    copy_path = tmp_path / 'trace.jsonl'
    copy_path.write_bytes(LAYER1[0].read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
    manifest = build_manifest(LAYER1[0], profile='jsonl', locator=rel(LAYER1[0]))
    assert verify_evidence(manifest, copy_path) == []


def with_line(lines, index, **extra):
    """Same lines with one record gaining fields the adapters ignore."""
    return lines[:index] + [json.dumps({**json.loads(lines[index]), **extra})] + lines[index + 1:]


def test_changed_and_missing_records_are_detected(tmp_path):
    lines = LAYER1[0].read_text(encoding='utf-8').splitlines()
    manifest = build_manifest(LAYER1[0], profile='jsonl', locator=rel(LAYER1[0]))
    changed = tmp_path / 'changed.jsonl'
    changed.write_text('\n'.join(with_line(lines, 2, altered=True)) + '\n', encoding='utf-8')
    assert verify_evidence(manifest, changed) == ['record changed: line:3']
    dropped = tmp_path / 'dropped.jsonl'
    dropped.write_text('\n'.join(lines[:-1]) + '\n', encoding='utf-8')
    assert verify_evidence(manifest, dropped) == [f'record missing: line:{len(lines)}']
    assert verify_evidence(manifest, tmp_path / 'absent.jsonl') == [f'source missing: {rel(LAYER1[0])}']


# --- historical snapshot integrity ---------------------------------------------------

@pytest.fixture
def shopping_copy(tmp_path):
    target = tmp_path / 'run'
    shutil.copytree(SHOPPING.parent, target)
    return target / SHOPPING.name


def snap(path, k, manifest=None):
    return snapshot_jsonl(path, k, run_context={'run_id': load_records(SHOPPING)[0][0]['run_id']},
                          source=rel(SHOPPING), evidence=manifest)


def test_overwritten_artifact_rejects_snapshot_and_store_recovers_history(tmp_path, shopping_copy):
    store = tmp_path / 'store'
    manifest = build_manifest(shopping_copy, profile='jsonl', locator=rel(SHOPPING), store=store)
    baseline = snap(shopping_copy, 20, manifest)
    assert baseline['evidence']['manifest_id'] == manifest['manifest_id'] and baseline['evidence']['verified_records'] == 20
    early = next(r for r in load_records(shopping_copy)[0][:20] if r.get('output_reference'))
    (shopping_copy.parent / early['output_reference']).write_text('{"content": "overwritten later"}', encoding='utf-8')
    with pytest.raises(EvidenceIntegrityError, match='artifact changed'):
        snap(shopping_copy, 20, manifest)
    unverified = snap(shopping_copy, 20)  # Without a manifest the overwrite changes history silently.
    assert dumps(unverified['graph']) != dumps(baseline['graph'])
    restored = restore_sources(manifest, store, tmp_path / 'restored')
    assert dumps(snap(restored, 20, manifest)['graph']) == dumps(baseline['graph'])


def test_records_after_the_cutoff_are_not_required_by_an_earlier_snapshot(shopping_copy):
    manifest = build_manifest(shopping_copy, profile='jsonl', locator=rel(SHOPPING))
    baseline = snap(shopping_copy, 10, manifest)
    lines = shopping_copy.read_text(encoding='utf-8').splitlines()
    shopping_copy.write_text('\n'.join(with_line(lines, 30, late_note=1)) + '\n', encoding='utf-8')
    assert dumps(snap(shopping_copy, 10, manifest)['graph']) == dumps(baseline['graph'])
    with pytest.raises(EvidenceIntegrityError, match='record changed: line:31'):
        snap(shopping_copy, 10 ** 6, manifest)


def test_manifest_for_another_source_is_rejected(shopping_copy):
    manifest = build_manifest(LAYER1[0], profile='jsonl', locator=rel(LAYER1[0]))
    with pytest.raises(EvidenceIntegrityError, match='different source'):
        snap(shopping_copy, 5, manifest)
