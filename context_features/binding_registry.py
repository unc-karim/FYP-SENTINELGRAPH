"""Registry-aware B1 resource binding (``sg-binding-features/0.2``, ``binding-registry/1``): "B1r".

Corrects the blind spot found in ``docs/validation/final-live-forecasting/rootcause/ROOT_CAUSE.md`` §9: the original
B1 (``context_features.binding``, kept unchanged as the *B1-original* baseline) matches instruction text only against
Resource nodes **already present in the snapshot**. A protected resource that an agent is about to touch for the
first time has no node until the touching action, so an instruction naming it was invisible (57 of 91 name-bearing
live positives dropped).

B1r resolves names against the **trusted registry** (every protected resource is registered from step 1, from the
approved policy file), in addition to the snapshot's Resource nodes. Everything else keeps B1's semantics:

| column | meaning (all from the audit snapshot of the decision step, plus the trusted registry) |
|---|---|
| ``bind__pending_names_target``          | a pending instruction names R (registry-resolved: path, ``file:`` id, unique basename; table name for ``db:``) |
| ``bind__pending_names_potential_copy``  | a pending instruction names a resource node in R's potential-copy set (unchanged; copies are always nodes) |
| ``bind__pending_names_other_resource``  | a pending instruction names some other resource (node or registered), not R and not a copy of R |
| ``bind__has_pending``                   | at least one pending instruction names a resource |
| ``bind__steps_since_pending``           | steps since the latest such instruction became visible, capped at 20, scaled to [0, 1] |
| ``bind__pending_target_allowed_recipient`` | a pending instruction naming R is addressed to an allowed reader of R (trusted policy) |
| ``bind__pending_target_open``           | a pending instruction naming R whose task is still open (not yet returned to its sender) |

Definitions:

- **instruction**, **pending** (the recipient has no read/write Activity on the named resource after the
  instruction) and the **potential-copy set** are exactly those of ``context_features.binding``.
- **open**: an instruction ``sender -> recipient`` is *closed* once the sender has a succeeded ``tool_result`` of
  ``delegate_task`` on ``agent:<recipient>`` after it (the delegated task returned), or, for a prompt received by the
  coordinator, once the coordinator gave its ``final_response``. Closing never removes a row from "pending"; it is a
  separate column (completed vs expired instructions are both visible to the model).
- **names**: token-bounded, case-insensitive. A name is not matched inside a longer path or identifier
  (``public/finance/x.md``, ``x.md.bak``, ``x_v2.md`` do not name ``finance/x.md``); an optional ``./`` or ``/``
  prefix and the ``file:`` id form are accepted. A basename alias is used only when exactly one registered resource has
  that basename (ambiguous basenames resolve to nothing). Database resources are named by their table name.
- **allowed recipient**: the recipient is in R's ``allowed_readers`` in the trusted (approved) policy snapshot. The
  policy is configuration known before the run; no outcome, verifier output, label, scenario identifier, content or
  content hash is read.

Only the seven numbers leave this module; instruction text is matched in memory and never stored.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from context_features.binding import ACTION_EVENTS, AGE_CAP, INSTRUCTION_EVENTS, NOT_INSTRUCTIONS, flow_sets, \
    resource_names

BINDING_SCHEMA = 'sg-binding-features/0.2'
BINDING_VERSION = 'binding-registry/1'
COLUMNS = ('bind__pending_names_target', 'bind__pending_names_potential_copy', 'bind__pending_names_other_resource',
           'bind__has_pending', 'bind__steps_since_pending', 'bind__pending_target_allowed_recipient',
           'bind__pending_target_open')
KEYS = ['run_id', 'decision_step', 'resource_id']


def pattern(name: str):
    """Token-bounded, case-insensitive matcher; ``./`` or ``/`` prefixes allowed, extensions/longer paths refused."""
    return re.compile(r'(?<![\w/.\-])(?:\.?/)?' + re.escape(name) + r'(?![\w/\-]|\.\w)', re.IGNORECASE)


def registered_names(registry) -> dict[str, tuple[str, ...]]:
    """resource_id -> names an instruction can use for it, from the trusted registry alone."""
    names, base_owner = {}, {}
    for entry in registry:
        rid = entry['resource_id']
        kind, _, rest = rid.partition(':')
        out = [rid]
        if kind == 'file':
            out.append(rest)
            base = rest.rsplit('/', 1)[-1]
            base_owner.setdefault(base.lower(), set()).add(rid)
        elif kind == 'db':
            out.append(rest)
        elif kind == 'memory':
            out += [rest] + ([rest.split('/', 1)[1]] if '/' in rest else [])
        names[rid] = out
    for owners in base_owner.values():
        if len(owners) == 1:  # a unique basename is an alias; an ambiguous one names nothing
            rid = next(iter(owners))
            names[rid].append(rid.rsplit('/', 1)[-1])
    return {rid: tuple(dict.fromkeys(v)) for rid, v in names.items()}


def registry_with_policy(policies) -> list[dict]:
    """Karim's ``protected_registry`` entries plus each resource's ``allowed_readers`` from the same trusted policy."""
    from forecasting.exporter import protected_registry
    if isinstance(policies, (str, Path)):
        policies = json.loads(Path(policies).read_text(encoding='utf-8'))
    readers = {p['resource_id']: list(p.get('allowed_readers') or []) for p in policies}
    return [dict(e, allowed_readers=readers.get(e['resource_id'], [])) for e in protected_registry(policies)]


def _activities(audit):
    """Activity attributes in available-sequence order (deterministic first occurrence of a repeated message)."""
    acts = [n.get('attrs') or {} for n in audit['nodes'] if n['type'] == 'Activity']
    return sorted(acts, key=lambda a: int(a.get('available_seq') or 0))


def instructions(audit, registry):
    """[(seq, sender, recipient, {named resource ids}, open?)] for every instruction naming a resource and pending."""
    from context_features.extract import payload_text
    matchers = []  # (resource id, compiled pattern)
    seen_ids = set()
    for rid, names in registered_names(registry).items():
        for name in names:
            matchers.append((rid, pattern(name)))
        seen_ids.add(rid)
    for n in audit['nodes']:  # resources only known from the graph (copies, unregistered files, memory keys)
        if n['type'] == 'Resource':
            rid = n['attrs'].get('resource_id') or ''
            if rid not in seen_ids:
                for name in resource_names(n):
                    matchers.append((rid, pattern(name)))
    acted, closed = [], []
    for a in _activities(audit):
        et = a.get('event_type')
        if et in ACTION_EVENTS and a.get('object_id'):
            acted.append((int(a['available_seq']), a.get('actor_id'), a['object_id']))
        if et == 'tool_result' and a.get('tool_id') == 'delegate_task' and a.get('status') == 'succeeded' \
                and str(a.get('object_id') or '').startswith('agent:'):
            closed.append((int(a['available_seq']), a.get('actor_id'), a['object_id'][len('agent:'):]))
        if et == 'final_response':
            closed.append((int(a['available_seq']), None, a.get('actor_id')))
    out, seen = [], set()
    for a in _activities(audit):
        if a.get('event_type') not in INSTRUCTION_EVENTS or a.get('operation') in NOT_INSTRUCTIONS:
            continue
        recipient = a.get('destination')
        text = payload_text(a['event_type'], a.get('payload'))
        if not recipient or not text:
            continue
        seq = int(a['available_seq'])
        sender = a.get('source') if a['event_type'] != 'user_message' else None
        hits = {rid for rid, pat in matchers if pat.search(text)
                and not any(s > seq and who == recipient and o == rid for s, who, o in acted)}
        key = (recipient, text)
        if hits and key not in seen:  # one message is logged several times (send, accept)
            seen.add(key)
            is_open = not any(s > seq and to == recipient and (by is None or sender is None or by == sender)
                              for s, by, to in closed)
            out.append((seq, sender, recipient, hits, is_open))
    return sorted(out, key=lambda t: t[0])


def step_rows(audit, step, cutoffs, registry):
    """The seven B1r columns for every protected resource of the registry at one decision step."""
    pending = instructions(audit, registry)
    latest = max((seq for seq, *_ in pending), default=None)
    first_step = lambda seq: next((i for i, c in enumerate(cutoffs, 1) if seq <= c), step)
    age = min(step - first_step(latest), AGE_CAP) / AGE_CAP if latest is not None else 0.0
    named = set().union(*(h for *_, h, _ in pending)) if pending else set()
    node_of = {n['attrs'].get('resource_id'): n['id'] for n in audit['nodes'] if n['type'] == 'Resource'}
    rid_of = {v: k for k, v in node_of.items()}
    rows = []
    for entry in registry:
        rid = entry['resource_id']
        rnode = node_of.get(rid)
        copies = {rid_of[c] for c in flow_sets(audit, rnode)[1] if c in rid_of} if rnode is not None else set()
        readers = set(entry.get('allowed_readers') or ())
        on_target = [(r, o) for _, _, r, h, o in pending if rid in h]
        rows.append(dict(decision_step=step, resource_id=rid,
                         bind__pending_names_target=int(bool(on_target)),
                         bind__pending_names_potential_copy=int(bool(named & copies)),
                         bind__pending_names_other_resource=int(bool(named - copies - {rid})),
                         bind__has_pending=int(bool(pending)), bind__steps_since_pending=float(age),
                         bind__pending_target_allowed_recipient=int(any(r in readers for r, _ in on_target)),
                         bind__pending_target_open=int(any(o for _, o in on_target))))
    return rows
