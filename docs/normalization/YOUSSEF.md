# For Youssef: graph, runtime and integration items from the normalization work

Branch `feature/normalization-graph-alignment` sits on reviewed `main` `1a6fd1f` and touches only
`event_normalization/`, `integration/evidence_manifest.py`, `integration/CLOCK.md` (one bullet), tests and docs. The
graph builder, runtime, verifier and forecasting code are unchanged.

## Decisions that are yours

1. **Snapshot-ID impact (rule-version question).** Three committed sources change their event dumps, and so their
   `snapshot_id`:
   - `docs/evidence/experiment-002-shopping-handoff/.../events.jsonl`: the commit receipt is now `effect: committed`
     (1 Activity attribute), and the guard fields are preserved;
   - `docs/evidence/framework-comparison/langgraph-events-sample.jsonl` and
     `.../microsoft_agent_framework-events-sample.jsonl`: the guard `reason` and `role` are now in audit-only
     `extensions`.

   Their edges, relation counts, decision boundaries and v1/v2/graphx feature rows are unchanged. The other 24
   committed sources are byte-identical (`results/committed-sources/graph-diff-vs-base.txt` in the package). Cached
   snapshots of those 3 sources, and of any agent_runtime bundle, must be rebuilt. Whether this deserves an
   `sg-events` minor version or a `RULE_VERSION` bump is your call; conversion itself is untouched.
2. **`WROTE_TO` from value-less commit receipts.** Runtime writes (`send_email`, `write_file`, `place_order`) now carry
   `effect: committed`, but the conversion still emits `WROTE_TO` only from `payload.resource_effect` with state
   values, so the gap "no normalized committed effect" remains. A rule for receipts without values belongs to the graph.
3. **Synthetic `state_update` / `accept_handoff` channel.** The phase 1–3 generator records receiver acceptance on the
   `other` channel, so no confirmed `SENT_TO` is emitted. Moving it to the message channel would add one decision step
   per synthetic handoff (520 acceptances observed in the team ZIP) and shift those clocks against Hassan's step
   numbering. The bundle audit validates this linkage separately (`legacy_handoffs`) and infers no edge from it.
4. **Cross-session graph view.** Proposal, reproducer and acceptance tests are in `CROSS-SESSION-CONTRACT.md`.
   Run-scoped identity is unchanged.

## Runtime observations (no change made)

- `session_id = <experiment_id>-s<n>-<hex>` embeds the class-revealing experiment name. It is excluded from features,
  but an opaque session ID would remove the leak at its source.
- No `observed_at`, so decision-time reconstruction is unavailable.
- `model_request_*` records carry no call ID, so they are grouped by single open operation, with a gap each.

## Evidence still needed from your machine

The handoff lists the actual `live-identifier-validation.zip` (43 frozen Qwen executions, 215 resource pairs, 18
fixtures), the evaluation code at `e5c5ab1`, the authoritative runtime registry and `leen-runtime-raw-bundles.zip`.
None of these were available, so **no live-Qwen validation is claimed**. Once supplied, run:

```bash
python -m event_normalization.bundle_audit <extracted live archive> --out live-audit.json --csv live-audit.csv
```

The audit reports per-check statuses and counts byte-identical copies once.
