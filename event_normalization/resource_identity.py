"""Resource identity components (read-only view; changes no identifier).

Identity is the pair ``(object_namespace, object_id)`` exactly as the canonical event carries it; the graph keys a
Resource node on that pair (``provenance.sidecar_projection``, ``sg-tpg/0.4``) and the verifier and resource registry
join on ``object_id`` / ``resource_key``. This module never rewrites, strips or replaces that pair. It only splits a
stable identifier into the components the source encoded in it, so a consumer can see *why* two resources differ:

- agent_runtime keeps its namespace inside the identifier (``file:hr/salaries.csv``, ``db:invoices``,
  ``mailbox:alice@corp.test/m-101``, ``web:<url>``, ``api:shop/orders``, ``agent:<agent_id>``) in the default
  namespace (``None``). Moving the prefix into ``object_namespace`` would change every Resource node ID and break the
  verifier's ``resource_id`` join, so it stays; the prefix is reported here as ``scheme``.
- memory keys live in the ``memory`` namespace and encode their scope: ``shared/<key>``, ``agent/<agent_id>/<key>``,
  ``session/<session_id>/<key>``.
- ``tool`` is the adapter's tool-name placeholder namespace (no resource was recorded).

The display name (last component) is never identity: ``db:a/customer_records`` and ``db:b/customer_records`` share
it and remain two resources.
"""
from __future__ import annotations

SCHEMES = frozenset({'file', 'db', 'mailbox', 'web', 'api', 'agent'})
MEMORY_SCOPES = {'shared': 1, 'agent': 2, 'session': 2}  # scope -> number of qualifier parts before the key


def resource_identity(object_id: str, object_namespace: str | None = None) -> dict:
    """Components of one resource identity. ``key`` is the identity itself, unchanged."""
    if not isinstance(object_id, str) or not object_id:
        raise ValueError('object_id must be a nonempty string')
    identity = dict(key=[object_namespace, object_id], namespace=object_namespace, object_id=object_id,
                    scheme=None, scope=None, owner=None, container=None, name=object_id, placeholder=False)
    if object_namespace == 'tool':
        return {**identity, 'placeholder': True}
    if object_namespace == 'memory':
        parts = object_id.split('/')
        qualifiers = MEMORY_SCOPES.get(parts[0])
        if qualifiers is not None and len(parts) == qualifiers + 1 and all(parts):
            owner = parts[1] if qualifiers == 2 else None
            return {**identity, 'scheme': 'memory', 'scope': parts[0], 'owner': owner,
                    'container': '/'.join(parts[:-1]), 'name': parts[-1]}
        return {**identity, 'scheme': 'memory', 'scope': 'unscoped'}
    if object_namespace is not None:
        return identity  # a source-recorded scope: its identifiers are opaque here
    scheme, sep, locator = object_id.partition(':')
    if not sep or scheme not in SCHEMES or not locator:
        return identity  # unprefixed (older runtime logs, Layer-1, benchmarks): opaque default-namespace identifier
    if scheme in {'web'}:
        return {**identity, 'scheme': scheme, 'container': None, 'name': locator}
    directory = locator.endswith('/')
    trimmed = locator.rstrip('/')
    container, _, name = trimmed.rpartition('/')
    return {**identity, 'scheme': scheme, 'container': container or None, 'name': name + ('/' if directory else '')}
