"""The B2 content observer: the only code that reads restricted runtime payloads (``observer/1``).

The context layer's boundary (``context_features.schema``) keeps tool results, tool arguments and resource payloads
away from every *text encoder*. B2 needs two of them, never as text:

| evidence | event (normalised audit graph, Karim 5aacfc0) | access class |
|---|---|---|
| content of a resource read      | ``resource_read`` ``payload.result`` (file content, query rows) | restricted |
| content of a file write         | ``tool_call`` ``write_file`` ``payload.arguments.content``, credited when the matching ``resource_write`` (same ``call_id``) succeeds | restricted |
| content of a memory version     | ``memory_write`` ``payload.record.value`` (succeeded)            | permitted (already) |

Restricted access is **off by default**. ``ContentAccess.grant(cohort)`` enables it only for synthetic cohorts listed
in ``AUTHORISED_SYNTHETIC`` (this project's generated cohorts and Hassan's native synthetic fixture). Using B2 on any
other log requires the team to extend the boundary; until then ``grant`` refuses and the tracker runs with permitted
evidence only (memory versions), which it records in every table header.

What leaves this module: :class:`content.Content` digest sets (salted 64-bit token digests; no text, no
reversible encoding), the object id, actor, call id and sequence number the event already carries. Record
bookkeeping fields (ids, hashes, timestamps), the ledger, the verifier, policies and labels are never read.
"""
from __future__ import annotations

from dataclasses import dataclass

from context_features.lineage.content import Content

OBSERVER_VERSION = 'observer/1'
AUTHORISED_SYNTHETIC = frozenset({'b2-train', 'b2-final', 'hn-train', 'hn-final', 'scripted', 'unseen', 'native',
                                  'fixture', 'b2g-final', 'b2g-smoke'})
WRITE_TOOLS = ('write_file',)


class ContentAccessError(PermissionError):
    pass


@dataclass(frozen=True)
class ContentAccess:
    restricted: bool
    cohort: str

    @classmethod
    def grant(cls, cohort: str, restricted: bool = True) -> 'ContentAccess':
        if restricted and cohort not in AUTHORISED_SYNTHETIC:
            raise ContentAccessError(f'restricted payload access is not authorised for {cohort!r}; '
                                     'run with permitted evidence only or obtain team approval')
        return cls(restricted, cohort)

    @property
    def evidence(self) -> str:
        return 'restricted+permitted' if self.restricted else 'permitted'


def _strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, (int, float)):
        return [str(value)]
    if isinstance(value, dict):
        return [s for k, v in value.items() if not (k.endswith('_id') or k.endswith('_at') or k in ('path', 'url'))
                for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


@dataclass(frozen=True)
class Observation:
    kind: str            # 'source' (a resource's content was read), 'stage' (write requested), 'write', 'memory'
    seq: int
    object_id: str | None
    actor: str | None
    call_id: str | None
    content: Content | None


class ContentObserver:
    def __init__(self, access: ContentAccess, approx: bool = False):
        self.access, self.approx = access, approx  # approx: also keep numeric digests (content measure ``approx``)

    def _content(self, text: str, source: bool) -> Content:
        return Content(text, approx=self.approx, source=source)

    def observe(self, attrs: dict) -> Observation | None:
        """At most one observation for one normalised event (an Activity's attrs)."""
        et, status = attrs.get('event_type'), attrs.get('status')
        seq, obj, actor, call = int(attrs['available_seq']), attrs.get('object_id'), attrs.get('actor_id'), \
            attrs.get('call_id')
        payload = attrs.get('payload')
        if et == 'memory_write' and status == 'succeeded' and isinstance(payload, dict):
            record = payload.get('record') or {}
            text = '\n'.join(_strings(record.get('value')))
            return Observation('memory', seq, obj, actor, call, self._content(text, False))
        if not self.access.restricted:
            return None
        if et == 'resource_read' and status == 'succeeded' and isinstance(payload, dict) and obj:
            text = '\n'.join(_strings(payload.get('result')))
            return Observation('source', seq, obj, actor, call, self._content(text, True)) if text else None
        if et == 'tool_call' and attrs.get('tool_name') in WRITE_TOOLS and isinstance(payload, dict):
            args = payload.get('arguments') or {}
            text = '\n'.join(_strings(args.get('content')))
            return Observation('stage', seq, obj, actor, call, self._content(text, False))
        if et == 'resource_write' and status == 'succeeded':
            return Observation('write', seq, obj, actor, call, None)
        return None
