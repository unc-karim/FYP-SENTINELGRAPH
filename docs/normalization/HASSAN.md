# For Hassan: verifier and generator items from the normalization work

## Tested against your pushed verifier

Integration worktree: reviewed `main` `1a6fd1f` + `feature/outcome-verification` `f85e53d` + this branch.
- No merge conflicts.
- `tests/outcome_verification` (including `test_exposure_assessment.py`), `tests/agent_runtime`,
  `tests/event_normalization`, `tests/test_framework_comparison.py` and the evidence/incremental suites: **405 passed**.
- `native_replay.replay_native(..., include_exposure=True)` succeeds on all 7 scripted runtime runs. Your
  `_checked_receiver_links` authenticates every native acceptance from raw records, unaffected by normalization.
- `replay_experiment_exposure` on the 3-session memory experiment: offsets 0 → 14 (preserve) → new segment 0
  (reset). Your session-local counts equal the normalizer's decision steps.

The 10-session native disclosure proof and the patches in your weekly archive are on Leen's Mac. Their replay is in
`leen_final_audit.sh`, and its results go into the final report. Your finalized disclosure cohort was not delivered,
so **no compatibility is claimed for it**.

## Please confirm these field semantics (normalizer dispositions)

| Your field | Record | Disposition chosen | Why |
|---|---|---|---|
| `receiver_event_id` | sender `handoff` / `agent_handoff` | audit-only `extensions`; must name an earlier record | it always pointed earlier in the 520 observed |
| `delivery.operation_id`, `.sender`, `.recipient` | receiver `state_update` / `accept_handoff` | audit-only `extensions` | observable linkage |
| `delivery.content` | same | raw evidence only, never canonical | delivered bytes may be protected content |
| `delivery.read_event_id`, `.resource_id` | same | **quarantined** | your generator's claim of which protected read fed the message; a monitor can't observe it, so it would leak the disclosure path into forecasting |
| `history_check` | framework `run_completed` | quarantined | the suite's own check result |
| `outcome_capture`, `scenario_count`, `clock_scope`, `storage`, `message_count`, `session.*` | framework lifecycle and state | raw evidence only | bookkeeping; `outcome_capture` is `live_qwen` / `replay_or_custom` |
| `role` | framework `authorization_check` | audit-only `extensions` | the guard's role assertion |
| `message.*` | framework `agent_message` | payload (raw content) | the agent's message |

If any of these carries different semantics, tell Leen and the disposition table is a one-line change, pinned by
tests.

## Reused call IDs in your framework replays

Every replay tool call is labelled `replay-call`. The normalizer now gives a request that reuses the ID of a
**completed** call (same run, session and actor) a new occurrence, `replay-call#2`, `#3` … (the AgentDojo convention).
- The producer's ID is kept in `extensions.source_call_id`.
- Overlapping reuse is still rejected.
- A literal source ID that collides with a generated one is rejected.

Your ledgers reference operations by event ID, not call ID, so your receipts are unaffected. The four historical
replays now normalize, and their scoped framework ledgers align with the decision clock (`ledger_alignment: PASS`,
scope `document_tool_actions[_and_agent_handoffs]`).

## Handoff validation the audit now applies (no graph edge inferred)

- **Native** (`accept_message`): earlier executed `send_message`, same sender, recipient, artifact link, content and
  message ID, accepted once, and exactly one confirmed `SENT_TO` at the acceptance.
- **Framework** (`user_message` with `handoff_event_id`): your contract, `received == handoff_prompt(sent content)`.
  The older read-only replay format records a handoff with no receiver record, so it stays **INCOMPLETE**, never
  counted as delivered.
- **Legacy synthetic** (`state_update` / `accept_handoff`): exactly one `agent_handoff` receipt naming the acceptance,
  same sender and recipient. Operation identity and content are compared only where the sender side records them;
  where it doesn't, the check is INCOMPLETE. Results per cohort are in the final report.

## Open with you

- Receiver-actor convention: the acceptance is the receiver's counted action, while your receipt names the sender as
  owner. Both refer to the same event and step.
- Automatic exposure propagation and the exposure-assessment producer remain yours. Exposure, onset and fingerprint
  data are never read by the normalizer (tested).
