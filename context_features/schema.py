"""Versioned contract of the context features (``sg-context-features/0.1``).

Every store of context vectors carries a header built by :func:`header`. A store is only usable when its header
matches the one the current code expects (:func:`check_header`), so a cache built with another extractor, scrubber,
encoder or graph encoding is refused instead of being silently reused.
"""
from __future__ import annotations

import hashlib
import json

CONTEXT_SCHEMA = 'sg-context-features/0.1'
EXTRACTOR_VERSION = 'context-extract/1'
GRAPH_ENCODING = 'rgcn-encoding/2'  # Karim's fixed encoding (leen/forecasting-fixes 5aacfc0); node order source

# Permitted context: inter-agent / user messages and shared-memory records only. Everything else is excluded on
# purpose: tool results and model requests/responses carry raw resource content, system prompts and tool arguments.
MESSAGE_EVENTS = ('user_message', 'handoff', 'agent_message', 'final_response')
MEMORY_EVENTS = ('memory_write', 'memory_read')
PERMITTED_EVENTS = MESSAGE_EVENTS + MEMORY_EVENTS
EXCLUDED_EVENTS = ('tool_result', 'tool_call', 'model_request_started', 'model_request_completed', 'resource_read',
                   'resource_write', 'state_update', 'authorization_check', 'routing_decision')

# Node roles a context item is attached to (verifiable mapping, see extract.py):
#   activity        the Activity node of the message / memory event (attrs.event_id)
#   artifact        Information nodes the event GENERATED (Information.attrs.content_ref in Activity.attrs.output_refs)
#   memory_version  Information memory_version nodes written by the event (Information.attrs.write_event_id)
NODE_ROLES = ('activity', 'artifact', 'memory_version')

# Memory-record fields that are bookkeeping or identifiers, never context.
RECORD_EXCLUDED_KEYS = frozenset({'memory_id', 'run_id', 'session_id', 'event_id', 'id', 'version', 'version_id',
                                  'written_by', 'created_at', 'updated_at', 'timestamp', 'content_hash',
                                  'content_sha256', 'scenario_id', 'group_id', 'policy_ref'})


class ContextSchemaError(ValueError):
    """A context store or vector table does not match the contract the code expects."""


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def header(*, method: str, method_version: str, encoder: dict, dim: int, scrubber: str, cohort: str,
           cache_digest: str, graph_code: dict, extractor: str = EXTRACTOR_VERSION,
           permitted_events=PERMITTED_EVENTS) -> dict:
    """The header every context store carries; ``key`` is the part that must match for reuse.

    ``extractor`` / ``permitted_events`` default to the message-only contract; the opt-in structured scope
    (``context_features.structured``) passes its own, so its stores can never be mistaken for message-only ones."""
    key = dict(schema=CONTEXT_SCHEMA, extractor=extractor, scrubber=scrubber, graph_encoding=GRAPH_ENCODING,
               method=method, method_version=method_version, encoder=encoder, dim=int(dim), cohort=cohort,
               permitted_events=list(permitted_events), node_roles=list(NODE_ROLES),
               cache_digest=cache_digest)
    return dict(key=key, key_digest=fingerprint(key), graph_code=graph_code)


def check_header(found: dict, expected: dict) -> None:
    if not isinstance(found, dict) or 'key' not in found:
        raise ContextSchemaError('context store has no sg-context-features header; rebuild it')
    if found['key'] != expected['key']:
        diff = sorted(k for k in set(found['key']) | set(expected['key'])
                      if found['key'].get(k) != expected['key'].get(k))
        raise ContextSchemaError(f'context store is incompatible with the current code (differs in {diff}); rebuild it')
    if found.get('key_digest') != fingerprint(found['key']):
        raise ContextSchemaError('context store header digest does not match its contents')
