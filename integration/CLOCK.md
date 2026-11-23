# Execution clocks and the forecasting decision clock

Status: implemented on `feature/graph-pipeline-enhancements` (D3). This is the contract the graph cutoffs, Karim's
horizons (1, 3, 5 decision steps) and Hassan's verifier outcomes share. It does not replace an authoritative
monitor ledger. None of these clocks is one.

## Five different clocks

| Clock | Field | Meaning | Never use it as |
|---|---|---|---|
| Raw event sequence | evidence `pointer` (`line:N`, `/messages/i`) | Where the record sits in the source file | An ordering of execution |
| Availability position | `available_seq` | Observation ordinal: what a prefix (cutoff) contains. For Layer-1 it is the source `action_index`. | A count of completed actions |
| Source action index | `source_action_index` | The source's own action clock (Layer-1 only), present only on terminal records | Present on requests: a request must not reveal its completion index |
| Logical execution time | none | Not recorded authoritatively by any current source. Wall-clock fields are evidence, not order. | — |
| Completion index | `actions[].completion_index` | Position of a logical action among the run's completed clock actions | An authoritative distributed clock |
| Decision cutoff | `clock.boundaries[k-1].available_seq` | The prefix the monitor sees at decision step k: everything with `available_seq` ≤ the k-th completion's position | A wall-clock decision time (`decision_time` is `None`) |

## Which actions advance the decision clock

A logical action counts once, at its own terminal record: a completion or an instant observation, never a nested
receipt. It counts when that record is either

- **source-indexed**: the source asserts a completed action at that index (Layer-1), or
- **outcome-resolved**: `succeeded`, `failed`, `denied` (blocked) or `not_found`.

Consequences:

- **Missing result.** A request or start with no visible completion stays `pending` and never counts. A run with no
  counted completion is rejected ("no decision boundary"), never padded.
- **Delayed result.** The completion counts at its own arrival position. Earlier prefixes keep the action
  `pending`, because snapshots never backdate an outcome.
- **Blocked or failed operation.** The outcome is resolved, so the action counts.
- **Unknown outcome.** An unindexed terminal record with an unknown outcome (a transcript message, a channel
  observation) does not count, because nothing shows that an operation completed. A source-indexed record with an
  unknown outcome counts (Layer-1 `memory_read`), and its boundary records the action's `status`.
- **Concurrent operations.** They complete in arrival order. Without call IDs, an ambiguous match is not guessed:
  the completion becomes its own action and a gap is recorded.
- **Repeated tool calls.** The action tracker rejects a call ID reused after completion. The AgentDojo and runtime
  adapters give a source ID reused after its earlier call (same run, session and actor) completed an occurrence
  suffix (`replay-call#2`), with a gap; reuse while the earlier call is open stays ambiguous and is rejected.
- **Mixed bases.** A run never mixes source-recorded and reconstructed completion indices; this is rejected.
- **Unfinished status on a terminal record.** An `instant` record with status `requested`/`started` is rejected by
  the schema. It used to receive a completion index (D3).
- **Incomplete traces.** Records after the last completion belong to no step; they are counted in
  `events_after_last_boundary`.

For Layer-1 every record is source-indexed, so `decision_step == completion_index == available_seq ==
action_index` (pinned by `test_d3_layer1_decision_steps_are_the_source_action_indices`).

## Aligning verifier outcomes (Hassan) with decision steps

`integration/outcome_alignment.py` joins an outcome export to a built run. It verifies nothing and feeds no
features.

1. **Join key.** The join key is the verifier's `first_compromise_event_id`, an event of this run, never a step
   number.
2. **First visible step.** The event's `available_seq` becomes visible at the first decision step whose cutoff
   includes it (`first_compromise_step`).
3. **Compromise between cutoffs.** A compromise recorded between the cutoffs of steps k and k+1 is first visible at
   step k+1. The monitor at step k has not seen it, so at step k every horizon h ≥ 1 is positive.
4. **Already-compromised rows.** At step k+1 the row is already compromised and is excluded, not labelled
   (Karim's rule `first ≤ t` drops the row).
5. **Labels.** Labels follow Karim's rule on the aligned clock: `y_h(t) = 1` if `t < first ≤ t + h`.
   - A row whose horizon ends beyond the verifier's contiguous verified coverage, with no verified compromise
     inside it, is **censored** (`None`), never negative.
   - An `unknown` outcome is censored.
6. **Cross-check.** A verifier step is checked against our clock only under its declared `step_basis`
   (`source_action_index`, `available_seq` or `completion_index`). If the stated step is not the position of the
   stated event, the outcome is rejected.

### Open ambiguity and proposed resolution

Hassan's `feature/outcome-verification` branch is not on the remote, and its local changes are not assumed. His
reported interface exposes "first verified compromise step" and "contiguous verified coverage" without naming the
step basis. Proposed resolution, to be agreed with Hassan:

- He exports `first_compromise_event_id` (the join key) and declares `step_basis`.
- For Layer-1, `source_action_index` and `available_seq` coincide.
- For runtime and benchmark traces, the basis must be stated, because `available_seq` (record ordinal) and
  `completion_index` (completed-action ordinal) differ.

Until then, `OUTCOME_FIXTURE_SCHEMA = 'sg-outcomes.fixture/0.1'` is the explicit fixture accepted, and the
tests use it.

**Status (22 November 2026): resolved as proposed.** Hassan's branches (`feature/outcome-verification` at `f85e53d`,
`feature/synthetic-scenario-generation` at `fedbebf`) are on the remote. His label export
(`synthetic_scenarios/audit.py::_labels`) builds an `sg-outcomes.fixture/0.1` export with `first_compromise_event_id`
as the join key and `step_basis = completion_index`, after checking that his runtime ledger and the graph clock agree
step by step, and calls `align_outcomes` / `horizon_label` above. On his native cohort these labels match an
independent re-verification on 3,333 of 3,333 rows. The section above is kept as the record of the decision.

Resources are joined by `resource_id`. When an identifier names resources in several namespaces (D4), the export
must give `resource_namespace`; otherwise the outcome is rejected rather than attached to a guess.
