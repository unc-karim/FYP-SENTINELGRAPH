# Integration workspace

This is the shared home for future adapter code, integration configuration and
end-to-end acceptance checks. It is intentionally not a second runtime, graph
builder, label checker or forecasting implementation.

## Next integration milestone: G1

1. Agree on the [handoff contract](contracts/HANDOFF.md), identifiers and
   producer revisions. Leen, Youssef, Hassan and Karim should each review the
   fields they produce or consume.
2. Generate and retain one matched attack, authorized-recipient and blocked-send
   set under a controlled policy and stable initial state.
3. Normalize their actual runtime records; verify the action clock and visibility.
4. Produce typed graph prefixes from the same normalized records and verify
   evidence references, immutable versions and prefix invariance.
5. Independently check policy and completed effect/receipt evidence. Record
   resource-specific first impact, verified coverage and any unknowns.
6. Implement a versioned adapter joining these outputs into the forecasting
   notebook's consumer format. Keep feature-visible data separate from outcomes.
7. Run and document an end-to-end acceptance check against the expected fixture
   outcomes in [Fixtures](fixtures/README.md). Save source revisions, data
   hashes, exact commands, outputs and failures for reproducibility.
8. Audit scenario groups, class coverage and independent run counts before
   training. Use common train/validation/test partitions for all comparisons.

The items above are outstanding work, not checks already passed. The report's
later R-GCN gate calls for at least 200 independent labeled runs, 30 scenario
groups and 50 verified first-compromise events; a single G1 fixture or many
prefixes from one run do not satisfy it.

Place small reviewed integration fixtures in `integration/fixtures/`. Keep large raw
logs, model weights, generated results and sensitive data in their existing
approved locations; reference them by run and artifact identity. Do not check in
credentials, private information or unreviewed production data.
