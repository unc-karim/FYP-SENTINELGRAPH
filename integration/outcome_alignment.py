"""Join an independent outcome-verifier export to a run's decision clock (sg-outcome-alignment/0.1).

This module verifies nothing and never feeds features. It maps each verified outcome onto the decision steps of
``integration.graph_representation.build_run`` so horizon labels and graph cutoffs use one indexing:

- The join key is the verifier's ``first_compromise_event_id`` (an event of the run), never a step number.
- That event's ``available_seq`` becomes visible in the first decision step whose cutoff includes it
  (``visible_step``). A compromise recorded between two cutoffs is therefore first visible at the later step:
  the monitor at the earlier step has not seen it.
- A verifier step is cross-checked against our clock only under its declared ``step_basis``
  (``source_action_index``, ``available_seq`` or ``completion_index``); an undeclared basis is not guessed.
- Verified coverage is a contiguous range in the same basis. A forecast whose horizon reaches past it, with no
  verified compromise inside it, is censored (``None``), never negative.

Until Hassan's ``feature/outcome-verification`` export is available, ``OUTCOME_FIXTURE_SCHEMA`` is the explicit
interface fixture this module accepts; the remaining integration dependency is recorded in ``integration/CLOCK.md``.
"""
from __future__ import annotations

from bisect import bisect_left

SCHEMA = 'sg-outcome-alignment/0.1'
OUTCOME_FIXTURE_SCHEMA = 'sg-outcomes.fixture/0.1'
STEP_BASES = ('source_action_index', 'available_seq', 'completion_index')
STATUSES = ('compromised', 'not_compromised', 'unknown')


class AlignmentError(ValueError):
    """The outcome cannot be placed on this run's clock without guessing."""


def _seq_of_step(run, events, basis, step):
    """available_seq that a verifier step in ``basis`` denotes (None when the basis cannot express it)."""
    if basis == 'available_seq':
        return step
    if basis == 'source_action_index':
        found = [e['available_seq'] for e in events if e.get('source_action_index') == step]
        return found[0] if len(found) == 1 else None
    if basis == 'completion_index':
        found = [b['available_seq'] for b in run['clock']['boundaries'] if b['completion_index'] == step]
        return found[0] if len(found) == 1 else None
    raise AlignmentError(f'unknown step_basis {basis!r}; declare one of {STEP_BASES}')


def align_outcomes(run, export):
    """Per-resource decision-step alignment of an outcome export for one ``build_run`` result."""
    if export.get('schema_version') != OUTCOME_FIXTURE_SCHEMA:
        raise AlignmentError(f'unsupported outcome export {export.get("schema_version")!r}')
    if export.get('run_id') != run['run_id']:
        raise AlignmentError('outcome export names a different run')
    events = run['audit_graph_final']['producer_projection']['events']
    by_id = {e['event_id']: e for e in events}
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    visible = lambda seq: bisect_left(cutoffs, seq) + 1
    registry = {}
    for entry in run['resources']:
        registry.setdefault(entry['resource_id'], []).append(entry)
    basis = export.get('step_basis')
    aligned = []
    for outcome in export['outcomes']:
        if outcome['status'] not in STATUSES:
            raise AlignmentError(f'unknown outcome status {outcome["status"]!r}')
        candidates = registry.get(outcome['resource_id'], [])
        if 'resource_namespace' in outcome:
            candidates = [e for e in candidates if e['resource_namespace'] == outcome['resource_namespace']]
        if len(candidates) > 1:
            raise AlignmentError(f'{outcome["resource_id"]}: names resources in several namespaces; '
                                 'the export must give resource_namespace')
        entry = candidates[0] if candidates else None
        item = dict(resource_id=outcome['resource_id'], resource_key=entry['resource_key'] if entry else None,
                    status=outcome['status'], first_compromise_event_id=None, first_compromise_seq=None,
                    first_compromise_step=None, coverage_end_step=None, evidence_refs=list(outcome.get('evidence_refs', [])),
                    diagnostics=[])
        if outcome['status'] == 'compromised':
            event = by_id.get(outcome.get('first_compromise_event_id'))
            if event is None:
                raise AlignmentError(f'{outcome["resource_id"]}: first compromise event is not an event of this run')
            item.update(first_compromise_event_id=event['event_id'], first_compromise_seq=event['available_seq'],
                        first_compromise_step=visible(event['available_seq']))
            if basis and outcome.get('first_compromise_step') is not None:
                stated = _seq_of_step(run, events, basis, outcome['first_compromise_step'])
                if stated != event['available_seq']:
                    raise AlignmentError(f'{outcome["resource_id"]}: verifier step {outcome["first_compromise_step"]} '
                                         f'({basis}) is not the position of {event["event_id"]}')
            if item['first_compromise_step'] > len(cutoffs):
                item['diagnostics'].append('compromise after the last decision boundary')
        coverage = outcome.get('verified_coverage')
        if coverage is not None:
            if not basis:
                raise AlignmentError('verified coverage needs a declared step_basis')
            end = _seq_of_step(run, events, basis, coverage[1])
            if end is None:
                raise AlignmentError(f'{outcome["resource_id"]}: coverage end {coverage[1]} has no position on this clock')
            # Steps whose whole prefix lies inside coverage: the last cutoff not after the coverage end.
            item['coverage_end_step'] = bisect_left(cutoffs, end + 1)
        aligned.append(item)
    return dict(schema_version=SCHEMA, run_id=run['run_id'], step_basis=basis, decision_steps=len(cutoffs),
                outcomes=aligned)


def horizon_label(item, step, horizon):
    """Karim's rule on the aligned clock: 1 if the first compromise becomes visible in (step, step + horizon], 0 if
    verified clean through step + horizon, None if censored or unknown. Raises for a step already compromised."""
    first = item['first_compromise_step']
    if first is not None and first <= step:
        raise AlignmentError('the resource is already compromised at this step; such rows are excluded, not labelled')
    if first is not None and first <= step + horizon:
        return 1
    if item['status'] == 'unknown':
        return None
    end = item['coverage_end_step']
    return 0 if end is not None and step + horizon <= end else None
