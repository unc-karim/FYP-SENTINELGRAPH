# B2 content lineage: status

Complete as of 2026-11-25. Write-up: [`../content_lineage.md`](../content_lineage.md).

- **Training:** every arm trained on 10 seeds (7–16).
- **Evaluation:** dev, native and the sealed final set evaluated. The sealed set was scored once; its metrics were
  computed from the saved predictions after a metric-step bug was fixed (hash-checked; see the write-up).
- **Benchmarks:** online replay, scaling and table-build costs recorded in `cost_tables.md`.
- **Data:** stored under `.runtime/sg/` (not in git).

Open follow-ups:

1. Numeric-tolerance token matching, so that rounded copies are caught.
2. Team approval for restricted payload access on real logs.
3. A coordinator-style pending rule.
