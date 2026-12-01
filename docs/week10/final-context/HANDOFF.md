# Week 10 handoff: notes for teammates

Nothing in this branch edits `forecasting/` (Karim), the graph code (Leen) or the verifier and review code (Hassan).
The pipeline only calls them. These are observations for the owners to decide on.

## Karim (forecasting)

1. **Default variant.** The pipeline's default is `E6-L4-static` + B1 (`context = b1`, `configs/forecasting/default.json`).
   - Your `context_inputs.load_block` reads our B1 table unchanged (70,066 rows identical).
   - Whether your own `dynamic_rgcn` default adopts the B1 columns is your decision.
2. **Static graph counts depend on payload content.**
   - `graph__relation_USED_count`, `graph__observed_edge_count` and `graphx__conversion_gap_count` change when a
     message quotes protected rows, because an artifact used later is linked by its content.
   - This is not a leak: no text leaves the pipeline.
   - It does mean these columns are not wording-invariant when wording quotes content. Test:
     `tests/context_features/test_forecast_pipeline.py` (quoted protected lines).
3. **Familiar wording contains a memory key.**
   - The vendor-task text "Check the billing gateway vendor status." contains `gateway`, the memory key where the
     credential is written.
   - B1 matches it once the credential is stored there: one wording-dependent B1 value in the familiar cohorts.
   - The Week 10 paraphrase banks avoid the word; the familiar text is unchanged.
4. **Your Week 10 branch is compatible with this one** (`714e9e8`, checked on 1 Dec 2026).
   - It shares no files with this branch, and a trial merge is clean.
   - With your `rgcn.py` and `dynamic_rgcn.py`, the pipeline's `b1` and `none` forecasts are bit-identical on 8 sealed
     runs (828 rows).
   - In the merged tree, `tests/forecasting` and `tests/context_features` gave 271 passed and 1 failed. The failure
     is `test_generalization.py::test_every_command_runs_end_to_end_and_writes_only_week10`. It needs `xgboost`,
     which is not installed in the `fyp-ai` environment.

## Leen (graph, structured context)

- The pipeline builds one `audit_graph_at` snapshot per decision step and reads `context_features.structured.structured_items` from it
  only for the experimental `b1+unixcoder` context.
- Current-tree graph code equals the pinned `5aacfc0` code on 5 cohorts (0 differences).

## Hassan (verification, review)

- Verifier labels on `hn-para`, `w10-final` and `w10-smoke`: 0 mismatches with the design; wording copies have identical labels.
- The pipeline writes `sg-forecast-review-input/0.1`; `review.read_inputs` and `aggregate` accept it (test).
- Native graph cache: node features are stored as float16. Online scoring differs by up to 2.5e-5 from batch scoring
  unless rounded the same way (1.3e-7). Harmless, but worth knowing when comparing outputs.
