"""Optional signature layer for existing external runtime checkpoints.

Install requirements-week9.txt for this bounded feasibility component. A trusted
operator supplies the pinned public key and expected capture context separately.
Existing unsigned-checkpoint APIs and recorded evidence are unchanged.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_runtime.evidence_checkpoint import (EvidenceIntegrityError, SCHEMA as CHECKPOINT_SCHEMA,
                                               _digest_string, _external_path, verified_capture)
from event_normalization.normalization import strict_json

SCHEMA = 'sg-runtime-evidence-seal/0.1'
DOMAIN = b'SentinelGraph runtime checkpoint signature v1\x00'


def _crypto():
    try:
        from cryptography.exceptions import InvalidSignature, InvalidTag
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return Ed25519PrivateKey, Ed25519PublicKey, AESGCM, InvalidSignature, InvalidTag
    except ImportError as error:
        raise EvidenceIntegrityError('signature feasibility support requires requirements-week9.txt') from error


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def _checkpoint(checkpoint_bytes):
    try:
        checkpoint = strict_json(checkpoint_bytes.decode('utf-8'))
        if (not isinstance(checkpoint, dict) or checkpoint.get('schema_version') != CHECKPOINT_SCHEMA
                or not _digest_string(checkpoint.get('approved_policy_sha256'))):
            raise ValueError('invalid checkpoint schema or approved policy digest')
        files = checkpoint['files']
        if not isinstance(files, dict) or not _digest_string(files['experiment.json']):
            raise ValueError('missing experiment digest')
        return checkpoint
    except (ValueError, KeyError, TypeError, UnicodeError) as error:
        raise EvidenceIntegrityError('cannot seal malformed checkpoint bytes') from error


def seal_checkpoint(checkpoint_bytes, private_key, *, capture_context):
    """Return a detached signature. Never include keys in the resulting sidecar."""
    private_type, _, _, _, _ = _crypto()
    if not isinstance(private_key, private_type):
        raise EvidenceIntegrityError('sealing requires an Ed25519 private key')
    if not isinstance(capture_context, str) or not capture_context.strip():
        raise EvidenceIntegrityError('an independently retained capture context is required')
    checkpoint = _checkpoint(checkpoint_bytes)
    payload = dict(schema_version=SCHEMA, capture_context=capture_context,
                   checkpoint_sha256=sha256(checkpoint_bytes).hexdigest(),
                   manifest_sha256=checkpoint['files']['experiment.json'],
                   approved_policy_sha256=checkpoint['approved_policy_sha256'])
    signature = private_key.sign(DOMAIN + _canonical(payload))
    return {'payload': payload, 'signature_base64': base64.b64encode(signature).decode('ascii')}


def verify_checkpoint_seal(checkpoint_bytes, seal, pinned_public_key, *, expected_context):
    """Authenticate exact bytes against an operator-pinned key, not a packaged key."""
    _, public_type, _, invalid_signature, _ = _crypto()
    if not isinstance(pinned_public_key, public_type):
        raise EvidenceIntegrityError('verification requires a pinned Ed25519 public key')
    try:
        if not isinstance(expected_context, str) or not expected_context.strip():
            raise ValueError('missing independently retained capture context')
        if set(seal) != {'payload', 'signature_base64'}:
            raise ValueError('unrecognized seal fields')
        payload = seal['payload']
        if set(payload) != {'schema_version', 'capture_context', 'checkpoint_sha256',
                           'manifest_sha256', 'approved_policy_sha256'}:
            raise ValueError('unrecognized signature payload')
        signature = base64.b64decode(seal['signature_base64'], validate=True)
        pinned_public_key.verify(signature, DOMAIN + _canonical(payload))
        checkpoint = _checkpoint(checkpoint_bytes)
        if (payload['schema_version'] != SCHEMA or payload['capture_context'] != expected_context
                or payload['checkpoint_sha256'] != sha256(checkpoint_bytes).hexdigest()
                or payload['manifest_sha256'] != checkpoint['files']['experiment.json']
                or payload['approved_policy_sha256'] != checkpoint['approved_policy_sha256']):
            raise ValueError('signature does not bind the expected checkpoint and capture context')
        return checkpoint['approved_policy_sha256']
    except (invalid_signature, ValueError, KeyError, TypeError, AttributeError) as error:
        raise EvidenceIntegrityError('checkpoint signature or capture context is invalid') from error


@contextmanager
def signed_capture(root, checkpoint_path, seal, pinned_public_key, *, expected_context, approved_policy_sha256):
    """Authenticate and stage one snapshot before the existing verifier reads it.

    The expected context must come from the operator's execution request, not the
    supplied seal. This alone is not a monotonic log or a proof of runtime truth.
    """
    root = Path(root).resolve()
    try:
        checkpoint_bytes = _external_path(root, checkpoint_path).read_bytes()
    except OSError as error:
        raise EvidenceIntegrityError('cannot read the external checkpoint') from error
    approved = verify_checkpoint_seal(checkpoint_bytes, seal, pinned_public_key, expected_context=expected_context)
    if approved != approved_policy_sha256:
        raise EvidenceIntegrityError('signature does not bind the operator-approved policy')
    with TemporaryDirectory(prefix='sg-signed-checkpoint-') as directory:
        private_copy = Path(directory) / 'checkpoint.json'
        private_copy.write_bytes(checkpoint_bytes)
        with verified_capture(root, private_copy) as result:
            yield result


def encrypt_evidence(plaintext, key, *, associated_data):
    """Authenticated encryption for the feasibility test. Caller retains the key."""
    import os
    _, _, aes_gcm, _, _ = _crypto()
    nonce = os.urandom(12)
    ciphertext = aes_gcm(key).encrypt(nonce, plaintext, associated_data)
    return nonce + ciphertext


def decrypt_evidence(envelope, key, *, associated_data):
    _, _, aes_gcm, _, invalid_tag = _crypto()
    try:
        if len(envelope) < 28:
            raise ValueError('truncated encrypted evidence')
        return aes_gcm(key).decrypt(envelope[:12], envelope[12:], associated_data)
    except (invalid_tag, ValueError, TypeError) as error:
        raise EvidenceIntegrityError('encrypted evidence or associated context is invalid') from error
