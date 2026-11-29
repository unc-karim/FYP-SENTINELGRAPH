from hashlib import sha256
import json

import pytest

pytest.importorskip('cryptography')
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from agent_runtime.evidence_checkpoint import EvidenceIntegrityError
from agent_runtime.evidence_seal import (decrypt_evidence, encrypt_evidence, seal_checkpoint,
                                         signed_capture, verify_checkpoint_seal)
from tests.agent_runtime.test_evidence_checkpoint import _run


@pytest.fixture
def sealed(tmp_path):
    manifest, runs, checkpoint, policy, active = _run(tmp_path)
    contents = checkpoint.read_bytes()
    private = Ed25519PrivateKey.generate()
    seal = seal_checkpoint(contents, private, capture_context='operator-request-123')
    approved = json.loads(contents)['approved_policy_sha256']
    return manifest, runs, checkpoint, policy, active, private, seal, approved


def test_signed_capture_preserves_the_existing_checkpoint_interface(sealed):
    manifest, _, checkpoint, _, _, private, seal, approved = sealed
    with signed_capture(manifest.parent, checkpoint, seal, private.public_key(),
                        expected_context='operator-request-123', approved_policy_sha256=approved) as (snapshot, digest):
        assert snapshot != manifest.parent and (snapshot / 'experiment.json').read_bytes() == manifest.read_bytes()
        assert digest == approved
    assert 'public_key' not in seal and 'private_key' not in seal


@pytest.mark.parametrize('mutation', ['checkpoint', 'signature', 'context', 'replacement_key', 'missing_signature',
                                     'policy', 'extra_key', 'signed_wrong_policy'])
def test_signature_layer_rejects_replacement_or_replayed_authority(sealed, mutation):
    manifest, _, checkpoint, _, _, private, seal, approved = sealed
    context = 'operator-request-123'
    if mutation == 'checkpoint':
        checkpoint.write_bytes(checkpoint.read_bytes() + b'\n')
    elif mutation == 'signature':
        seal['signature_base64'] = 'A' * 88
    elif mutation == 'context':
        context = 'new-operator-request'
    elif mutation == 'replacement_key':
        # An attacker can sign their own evidence, but cannot replace the pinned key.
        seal = seal_checkpoint(checkpoint.read_bytes(), Ed25519PrivateKey.generate(), capture_context=context)
    elif mutation == 'missing_signature':
        del seal['signature_base64']
    elif mutation == 'policy':
        approved = '0' * 64
    elif mutation == 'extra_key':
        seal['public_key'] = 'attacker-selected-key'
    else:
        data = json.loads(checkpoint.read_bytes())
        data['approved_policy_sha256'] = '1' * 64
        checkpoint.write_text(json.dumps(data), encoding='utf-8')
        seal = seal_checkpoint(checkpoint.read_bytes(), private, capture_context=context)
    with pytest.raises(EvidenceIntegrityError):
        with signed_capture(manifest.parent, checkpoint, seal, private.public_key(),
                            expected_context=context, approved_policy_sha256=approved):
            pytest.fail('untrusted capture reached the verifier')


@pytest.mark.parametrize('mutation', ['trace', 'missing_artifact', 'rehashed_trace'])
def test_valid_signature_does_not_bypass_capture_validation(sealed, mutation):
    manifest, runs, checkpoint, _, _, private, seal, approved = sealed
    if mutation == 'missing_artifact':
        next((runs[0] / 'artifacts' / 'output').glob('*.json')).unlink()
    else:
        trace = runs[0] / 'events.jsonl'
        trace.write_bytes(trace.read_bytes() + b'\n')
        if mutation == 'rehashed_trace':
            data = json.loads(checkpoint.read_bytes())
            data['files'][trace.relative_to(manifest.parent).as_posix()] = sha256(trace.read_bytes()).hexdigest()
            checkpoint.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(EvidenceIntegrityError):
        with signed_capture(manifest.parent, checkpoint, seal, private.public_key(),
                            expected_context='operator-request-123', approved_policy_sha256=approved):
            pytest.fail('changed evidence reached the verifier')


def test_authenticated_checkpoint_copy_cannot_be_swapped_after_signature_check(sealed, monkeypatch):
    import agent_runtime.evidence_seal as module
    manifest, _, checkpoint, _, _, private, seal, approved = sealed
    check = module.verify_checkpoint_seal

    def swap_after_check(*args, **kwargs):
        result = check(*args, **kwargs)
        checkpoint.write_bytes(b'not the authenticated checkpoint')
        return result

    monkeypatch.setattr(module, 'verify_checkpoint_seal', swap_after_check)
    with signed_capture(manifest.parent, checkpoint, seal, private.public_key(),
                        expected_context='operator-request-123', approved_policy_sha256=approved) as (_, digest):
        assert digest == approved


@pytest.mark.parametrize('mutation', ['none', 'ciphertext', 'wrong_key', 'context', 'truncated'])
def test_authenticated_encryption_roundtrip_and_tampering(mutation):
    key, data, context = AESGCM.generate_key(bit_length=256), b'protected execution history', b'capture-context'
    encrypted = encrypt_evidence(data, key, associated_data=context)
    assert encrypted != encrypt_evidence(data, key, associated_data=context)
    if mutation == 'none':
        assert decrypt_evidence(encrypted, key, associated_data=context) == data
        return
    if mutation == 'ciphertext':
        encrypted = encrypted[:-1] + bytes([encrypted[-1] ^ 1])
    elif mutation == 'wrong_key':
        key = AESGCM.generate_key(bit_length=256)
    elif mutation == 'context':
        context = b'other-capture'
    else:
        encrypted = encrypted[:10]
    with pytest.raises(EvidenceIntegrityError):
        decrypt_evidence(encrypted, key, associated_data=context)


@pytest.mark.parametrize('field', ['schema_version', 'approved_policy_sha256', 'files'])
def test_malformed_checkpoint_has_a_normalized_integrity_error(sealed, field):
    _, _, checkpoint, _, _, private, _, _ = sealed
    data = json.loads(checkpoint.read_bytes())
    del data[field]
    with pytest.raises(EvidenceIntegrityError):
        seal_checkpoint(json.dumps(data).encode(), private, capture_context='operator-context')


def test_feasibility_harness_validates_checkpoint_before_running_study(sealed, monkeypatch):
    import scripts.validation.week9_crypto_feasibility as study
    manifest, _, checkpoint, policy, _, _, _, _ = sealed
    data = json.loads(checkpoint.read_bytes())
    data['files']['../../outside.txt'] = '0' * 64
    checkpoint.write_text(json.dumps(data), encoding='utf-8')

    def unexpected_study(*args, **kwargs):
        pytest.fail('the harness must authenticate the checkpoint before the study')

    monkeypatch.setattr(study, '_run_staged', unexpected_study)
    with pytest.raises(EvidenceIntegrityError, match='invalid runtime evidence checkpoint'):
        study.run(manifest.parent, checkpoint, approved_policy=policy)


def test_feasibility_harness_checks_separately_approved_policy(sealed, tmp_path):
    from scripts.validation.week9_crypto_feasibility import run

    manifest, _, checkpoint, policy, _, _, _, _ = sealed
    data = json.loads(policy.read_bytes())
    data[0]['policy_ref'] = 'other-approved-revision'
    other = tmp_path / 'different-approval.json'
    other.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(EvidenceIntegrityError, match='independently supplied policy'):
        run(manifest.parent, checkpoint, approved_policy=other, repeats=1, pairs=1)


def test_signature_check_requires_a_pinned_ed25519_key(sealed):
    _, _, checkpoint, _, _, _, seal, _ = sealed
    with pytest.raises(EvidenceIntegrityError, match='pinned Ed25519 public key'):
        verify_checkpoint_seal(checkpoint.read_bytes(), seal, object(), expected_context='operator-request-123')
