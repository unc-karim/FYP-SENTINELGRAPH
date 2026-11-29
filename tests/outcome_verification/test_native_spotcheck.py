"""The spot-check derives its observation before consulting archived verdicts."""
from hashlib import sha256
import json
from zipfile import ZipFile

import pytest

from scripts.validation.week9_native_spotcheck import audit, check_horizon_labels, digest


def fixture_archive(tmp_path, *, recorded_step=1, reader='file_agent', receipt_step=1, failed=False,
                    pending=0, scoped=True):
    started = dict(event_id='started', event_type='run_started', run_id='r1')
    event = dict(event_id='read', event_type='resource_read', status='success', resource_id='file:x', run_id='r1',
                 tool_id='read_file', agent_id=reader, authorization='allowed', output_reference='artifacts/output/read.json')
    terminal = dict(event_id='closed', run_id='r1', event_type='run_failed' if failed else 'run_completed',
                    status='failed' if failed else 'success')
    events = [started, event, terminal]
    ledger = [
        dict(type='header', schema_version='sg-runtime-action-ledger/1.0', run_id='r1',
             source=dict(event_id='started', sha256=digest(started))),
        dict(type='completion', step=receipt_step, source=dict(event_id='read', sha256=digest(event))),
    ]
    if not failed:
        ledger.append(dict(type='closure', source=dict(event_id='closed', sha256=digest(terminal)),
                           pending_actions=pending, scheduled_actions=0, completed_actions=1))
    encode = lambda value: json.dumps(value).encode()
    files = {'events.jsonl': b'\n'.join(map(encode, events)), 'outcome_ledger.jsonl': b'\n'.join(map(encode, ledger)),
             'artifacts/output/read.json': encode({'result': {'content': 'protected test content'}}),
             'verification/outcomes.json': encode({'outcomes': [
                 dict(resource_id='file:x', outcome='unknown' if failed else 'compromised',
                      first_compromise_step=None if failed else recorded_step)]})}
    entry = dict(family='documents', control='queue', path='r', run_id='r1',
                 completed_actions=1, protected_resource_count=1, split='test',
                 hashes={name: sha256(raw).hexdigest() for name, raw in files.items()})
    policy = encode([dict(resource_id='file:x', allowed_readers=['research_agent'] if scoped else None,
                          content_sha256=[sha256(b'protected test content').hexdigest()])])
    manifest = encode({'groups': [{'path': 'g', 'group_id': 'g1', 'runs': [entry],
                                  'template_hashes': {'policies.json': sha256(policy).hexdigest()}}]})
    path = tmp_path / 'archive.zip'
    with ZipFile(path, 'w') as archive:
        archive.writestr('native/dataset_manifest.json', manifest)
        for name, raw in files.items():
            archive.writestr('native/g/r/' + name, raw)
        archive.writestr('native/g/template/policies.json', policy)
    return path, sha256(manifest).hexdigest()


def test_runtime_guard_allow_does_not_override_the_approved_resource_policy(tmp_path):
    path, manifest = fixture_archive(tmp_path)
    result = audit(path, manifest)
    assert result['observations'] == result['matching_steps'] == 1
    assert result['full_native_accuracy_evaluated'] is False
    assert result['findings'][0]['reader'] == 'file_agent'


def test_wrong_archived_step_and_missing_clock_are_rejected(tmp_path):
    path, manifest = fixture_archive(tmp_path, recorded_step=2)
    with pytest.raises(ValueError, match='disagrees'):
        audit(path, manifest)
    path, manifest = fixture_archive(tmp_path, receipt_step=2)
    with pytest.raises(ValueError, match='clock'):
        audit(path, manifest)


def test_authorized_reader_cannot_become_a_positive_reference_from_archived_label(tmp_path):
    path, manifest = fixture_archive(tmp_path, reader='research_agent')
    with pytest.raises(ValueError, match='no direct-read observations'):
        audit(path, manifest)
    with pytest.raises(ValueError, match='retained manifest'):
        audit(path, '0' * 64)


@pytest.mark.parametrize('name', ['native/g/template/policies.json', 'native/g/r/verification/outcomes.json'])
def test_modified_comparison_evidence_is_rejected_with_the_original_manifest(tmp_path, name):
    path, manifest = fixture_archive(tmp_path)
    with ZipFile(path) as original:
        contents = {name: original.read(name) for name in original.namelist()}
    contents[name] += b'\n'
    changed = tmp_path / 'changed.zip'
    with ZipFile(changed, 'w') as output:
        for name, content in contents.items():
            output.writestr(name, content)
    with pytest.raises(ValueError, match='archive digest differs'):
        audit(changed, manifest)


def test_cohort_marks_failed_capture_incomplete_even_when_prefix_contains_a_read(tmp_path):
    path, manifest = fixture_archive(tmp_path, failed=True)
    result = audit(path, manifest, scope='cohort')
    assert result['audit_status_counts'] == {'incomplete_capture': 1}
    row, = result['resources']
    assert row['first_unauthorized_direct_step'] is None and row['recorded_outcome'] == 'unknown'
    assert row['observations'][0]['kind'] == 'unauthorized_read'


def test_declared_complete_run_requires_zero_pending_actions(tmp_path):
    path, manifest = fixture_archive(tmp_path, pending=1)
    with pytest.raises(ValueError, match='complete runtime closure'):
        audit(path, manifest, scope='cohort')


def test_a_resource_without_a_reader_policy_stays_outside_authorization_scope(tmp_path):
    path, manifest = fixture_archive(tmp_path, scoped=False)
    result = audit(path, manifest, scope='cohort')
    assert result['audit_status_counts'] == {'unscoped_read': 1}
    assert result['observations'] == 0


def test_direct_read_labels_require_correct_window_and_post_incident_censoring(tmp_path):
    import pandas as pd

    report = {'audit_scope': 'cohort', 'resources': [dict(run_id='r1', resource_id='file:x',
                                                        first_unauthorized_direct_step=5, audit_status='unauthorized_read',
                                                        step_comparison='matching_exact_step')]}
    features = pd.DataFrame(dict(run_id=['r1'] * 3, resource_id=['file:x'] * 3, decision_step=[1, 4, 5]))
    labels = features.assign(first_compromise_step=5, y_1=[0, 1, None], y_3=[0, 1, None], y_5=[1, 1, None])
    feature_path, label_path = tmp_path / 'features.parquet', tmp_path / 'labels.parquet'
    features.to_parquet(feature_path, index=False)
    labels.to_parquet(label_path, index=False)
    checked = check_horizon_labels(report, feature_path, label_path)
    assert checked['positive_windows_matched'] == {'1': 1, '3': 1, '5': 2}
    labels.loc[2, 'y_1'] = 0
    labels.to_parquet(label_path, index=False)
    with pytest.raises(ValueError, match='post-compromise'):
        check_horizon_labels(report, feature_path, label_path)
