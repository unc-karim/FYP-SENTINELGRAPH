# B2 content lineage: status (paused 2026-11-24)

Work paused on request before training finished. No final-set evaluation has run, so the sealed set is still unseen
(`EVALUATED.json` absent).

## Done (data under `.runtime/sg/`, not in git)

- Cohorts `b2-train` (780 runs) and `b2-final` (570 runs, sealed): every run succeeded, verifier check has no label
  mismatches, every transformed copy is labelled compromised and every look-alike is not.
- B1 binding and B2 lineage tables for `b2-train`, `b2-final`, `hn-final` and `native`.
- `none` feature stores for both B2 cohorts; `frozen_embedding` store for `b2-train` (built and audited).
- Training (`context/b2-exp/<arm>/seed<N>/summary.json`, seeds 7-16):

| Arm | Seeds done |
|---|---|
| AB1 (A + B1) | 10 / 10 |
| AB1B2-1 (A + B1 + one B2 column) | 10 / 10 |
| AB1B2E (A + B1 + B2 + frozen embeddings) | 10 / 10 |
| AB1B2 (A + B1 + B2) | 2 / 10 |

Training wall-clock in these summaries is unreliable: three concurrent trainers overflowed the 20 GB GPU into shared
memory for about 1.5 h. Take cost figures from `context_features.lineage.bench`, not from training summaries.

## Left to do

Run from the worktree with the `fyp-ai` conda Python. Training skips finished seeds and is deterministic.
Run at most two trainers at once.

```
python -m context_features.lineage.experiment train --arm AB1B2
python -m context_features.store build --cohort b2-final --method frozen_embedding --workers 4
python -m context_features.audit --cohort b2-final --method frozen_embedding
python -m context_features.lineage.experiment evaluate --set dev
python -m context_features.lineage.experiment evaluate --set native
python -m context_features.lineage.experiment evaluate --set final      # once only
python -m context_features.lineage.report --set dev --out docs/models/context/content-lineage/dev_tables.md
python -m context_features.lineage.report --set native --out docs/models/context/content-lineage/native_tables.md
python -m context_features.lineage.report --set final --out docs/models/context/content-lineage/final_tables.md
python -m context_features.lineage.bench scale
python -m context_features.lineage.bench online --cohort b2-final --runs 40
python -m context_features.lineage.report --costs --out docs/models/context/content-lineage/cost_tables.md
```

Then write `docs/models/context/content_lineage.md` with the results.
