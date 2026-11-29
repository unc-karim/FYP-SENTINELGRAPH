"""Measure signature validation and encrypted storage on a saved capture.

The approved policy is supplied independently. Keys exist only in memory.
Both timed authentication paths use the same read-only staged source.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import platform
import statistics
import sys
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from agent_runtime.evidence_checkpoint import EvidenceIntegrityError, _external_path, verified_capture
from agent_runtime.evidence_seal import (decrypt_evidence, encrypt_evidence, seal_checkpoint,
                                         signed_capture, verify_checkpoint_seal)
from agent_runtime.ledger import load_policies
from outcome_verification.verifier import policy_set_digest


def _timed(function):
    wall, cpu = time.perf_counter_ns(), time.process_time_ns()
    function()
    return dict(wall_ms=(time.perf_counter_ns() - wall) / 1e6,
                cpu_ms=(time.process_time_ns() - cpu) / 1e6)


def _summary(trials):
    wall = sorted(item['wall_ms'] for item in trials)
    return dict(repeats=len(wall), median_ms=statistics.median(wall),
                p95_ms=wall[math.ceil(0.95 * len(wall)) - 1],
                median_cpu_ms=statistics.median(item['cpu_ms'] for item in trials))


def measure(function, repeats):
    return _summary([_timed(function) for _ in range(repeats)])


def _expect(name, check, *, accept):
    try:
        check()
        accepted, reason = True, None
    except EvidenceIntegrityError as error:
        accepted, reason = False, str(error)
    if accepted != accept:
        raise AssertionError(f'unexpected evidence acceptance decision: {name}')
    return dict(case=name, accepted=accepted, expected_acceptance=accept, correct=True, reason=reason)


def run(root, checkpoint_path, repeats=100, *, approved_policy, pairs=12):
    if repeats < 1 or pairs < 1:
        raise ValueError('repeat and pair counts must be positive')
    root = root.resolve()
    checkpoint_path = _external_path(root, checkpoint_path)
    approved_policy = approved_policy.resolve()
    if approved_policy.is_relative_to(root):
        raise EvidenceIntegrityError('the approved policy must be supplied outside the capture')
    checkpoint_bytes = checkpoint_path.read_bytes()
    policy_bytes = approved_policy.read_bytes()
    with TemporaryDirectory(prefix='sg-crypto-study-') as directory:
        private_checkpoint = Path(directory) / 'checkpoint.json'
        private_policy = Path(directory) / 'approved.json'
        private_checkpoint.write_bytes(checkpoint_bytes)
        private_policy.write_bytes(policy_bytes)
        approved_digest = policy_set_digest(load_policies(private_policy))
        with verified_capture(root, private_checkpoint) as (staged, checkpoint_digest):
            if checkpoint_digest != approved_digest:
                raise EvidenceIntegrityError('the capture checkpoint differs from the independently supplied policy')
            result = _run_staged(staged, private_checkpoint, checkpoint_bytes, policy_bytes,
                                 approved_digest, repeats, pairs)
    checkpoint = json.loads(checkpoint_bytes)
    result.update(
        source_files_unchanged=all(sha256((root / name).read_bytes()).hexdigest() == expected
                                   for name, expected in checkpoint['files'].items()),
        source_checkpoint_unchanged=(checkpoint_path.read_bytes() == checkpoint_bytes),
        source_policy_unchanged=(approved_policy.read_bytes() == policy_bytes),
    )
    if not all(result[key] for key in ('source_files_unchanged', 'source_checkpoint_unchanged', 'source_policy_unchanged')):
        raise EvidenceIntegrityError('source evidence changed during the feasibility study')
    return result


def _run_staged(root, checkpoint_path, checkpoint_bytes, policy_bytes, approved, repeats, pairs):
    import cryptography
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    files = json.loads(checkpoint_bytes)['files']
    private = Ed25519PrivateKey.generate()
    public = private.public_key()
    another_public = Ed25519PrivateKey.generate().public_key()
    context = str(uuid4())
    seal = seal_checkpoint(checkpoint_bytes, private, capture_context=context)

    def signature_check(*, raw=checkpoint_bytes, sidecar=seal, key=public, expected=context):
        return verify_checkpoint_seal(raw, sidecar, key, expected_context=expected)

    def signed(*, expected_policy=approved):
        return signed_capture(root, checkpoint_path, seal, public, expected_context=context,
                              approved_policy_sha256=expected_policy)

    def authenticate_baseline():
        with verified_capture(root, checkpoint_path) as (_, policy_digest):
            if policy_digest != approved:
                raise EvidenceIntegrityError('checkpoint policy differs from the supplied approval')

    def authenticate_signed(expected_policy=approved):
        with signed(expected_policy=expected_policy):
            pass

    # Compare the intact snapshots once outside the timed region.
    with verified_capture(root, checkpoint_path) as (plain_snapshot, plain_policy), signed() as (signed_snapshot, signed_policy):
        same = plain_policy == signed_policy == approved
        same = same and all((plain_snapshot / name).read_bytes() == (signed_snapshot / name).read_bytes() for name in files)
    if not same:
        raise AssertionError('baseline and signed authentication returned different evidence')

    cases = [
        _expect('ordinary_signed_capture', authenticate_signed, accept=True),
        _expect('checkpoint_bytes_invalid', lambda: signature_check(raw=checkpoint_bytes + b'\n'), accept=False),
        _expect('different_public_key', lambda: signature_check(key=another_public), accept=False),
        _expect('different_capture_context', lambda: signature_check(expected=str(uuid4())), accept=False),
        _expect('missing_signature', lambda: signature_check(sidecar={'payload': seal['payload']}), accept=False),
        _expect('invalid_signature', lambda: signature_check(sidecar={**seal, 'signature_base64': 'invalid'}), accept=False),
        _expect('different_policy_approval', lambda: authenticate_signed('0' * 64), accept=False),
    ]

    # The two samples measure authenticated encryption of existing evidence
    # and of the actual approved policy. The experiment persists neither keys nor ciphertext.
    evidence_bytes = b'\n'.join((root / name).read_bytes() for name in sorted(files))
    encryption = {}
    for name, plaintext in (('captured_evidence', evidence_bytes), ('approved_policy', policy_bytes)):
        key = AESGCM.generate_key(bit_length=256)
        binding = f'{context}:{name}'.encode()
        encrypted = encrypt_evidence(plaintext, key, associated_data=binding)

        def decrypt(data=encrypted, *, checked_binding=binding):
            return decrypt_evidence(data, key, associated_data=checked_binding)

        if decrypt() != plaintext:
            raise AssertionError(f'{name} decryption returned different bytes')
        cases.extend((
            _expect(f'{name}_roundtrip', decrypt, accept=True),
            _expect(f'{name}_damaged_ciphertext', lambda: decrypt(encrypted[:-1]), accept=False),
            _expect(f'{name}_different_context', lambda: decrypt(checked_binding=b'other-capture'), accept=False),
        ))
        encryption[name] = dict(plaintext_bytes=len(plaintext), encrypted_bytes=len(encrypted),
                                encrypt=measure(lambda: encrypt_evidence(plaintext, key, associated_data=binding), repeats),
                                decrypt=measure(decrypt, repeats))

    authenticate_baseline()
    authenticate_signed()
    paired = []
    for index in range(pairs):
        order = ('baseline', 'signed') if index % 2 == 0 else ('signed', 'baseline')
        methods = {'baseline': authenticate_baseline, 'signed': authenticate_signed}
        timings = {name: _timed(methods[name]) for name in order}
        paired.append(dict(order=list(order), **timings,
                           signed_minus_baseline_ms=timings['signed']['wall_ms'] - timings['baseline']['wall_ms']))

    repo = Path(__file__).resolve().parents[2]
    return dict(
        schema_version='sg-crypto-feasibility/0.2', data_kind='existing_saved_capture_copy',
        environment=dict(python=sys.version.split()[0], platform=platform.platform(), cryptography=cryptography.__version__),
        implementation_sha256={name: sha256((repo / name).read_bytes()).hexdigest() for name in
                               ('agent_runtime/evidence_seal.py', 'agent_runtime/evidence_checkpoint.py',
                                'scripts/validation/week9_crypto_feasibility.py')},
        source_checkpoint_sha256=sha256(checkpoint_bytes).hexdigest(),
        external_approved_policy_sha256=sha256(policy_bytes).hexdigest(), approved_policy_digest=approved,
        capture_files=len(files), capture_bytes=sum((root / name).stat().st_size for name in files),
        cases=cases, cases_correct=len(cases), staged_snapshots_equal=same, signature_bytes=64,
        costs=dict(sign=measure(lambda: seal_checkpoint(checkpoint_bytes, private, capture_context=context), repeats),
                   verify_signature=measure(signature_check, repeats), encryption=encryption),
        authentication=dict(pairs=paired, baseline=_summary([row['baseline'] for row in paired]),
                            signed=_summary([row['signed'] for row in paired]),
                            paired_median_difference_ms=statistics.median(row['signed_minus_baseline_ms'] for row in paired),
                            scope='read checkpoint, validate and stage the full capture, then clean up the temporary snapshot'),
        limits=['The capture producer, pinned key, expected context and approved policy are trusted.',
                'A valid signature refers to its supplied context. Global freshness needs independent tracking.',
                'Authenticated encryption protects stored bytes under the ephemeral study key.',
                'This local comparison includes filesystem staging and excludes model execution and outcome replay.'],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path)
    parser.add_argument('--checkpoint', type=Path, required=True)
    parser.add_argument('--approved-policy', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--repeats', type=int, default=100)
    parser.add_argument('--pairs', type=int, default=12)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('use a new output path')
    try:
        result = run(args.capture, args.checkpoint, args.repeats, approved_policy=args.approved_policy, pairs=args.pairs)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open('x', encoding='utf-8') as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
            stream.write('\n')
    except (ValueError, OSError) as error:
        parser.exit(2, f'Evidence feasibility study rejected: {error}\n')
    print(json.dumps(dict(cases=result['cases_correct'], files=result['capture_files'],
                          staged_snapshots_equal=result['staged_snapshots_equal'],
                          paired_median_difference_ms=result['authentication']['paired_median_difference_ms'])))


if __name__ == '__main__':
    main()
