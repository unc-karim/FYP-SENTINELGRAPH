# Context handling for the R-GCN forecaster: what is on `main`

The context-handling investigation asked which information beyond the graph helps the adopted `E6-L4-static`
R-GCN forecast resource-level compromise, and at what cost. All of its completed branches are merged into `main`
through `feature/context-handling-integration`. Karim's forecasting code (`forecasting/`), Leen's graph code and
Hassan's verifier and labelling are used read-only and are unchanged by this work.

| step | branch (tip) | what it adds | report |
|---|---|---|---|
| shared layer | all three method branches | context contract, extractor, scrubber (`context-scrub/2`), store, leakage audit, R-GCN adapter, CUDA training | [CONTEXT-FEATURES.md](../CONTEXT-FEATURES.md) |
| method 1 | `feature/context-llm-analysis` (f757132) | Qwen3-8B structured analysis of each item (13 numbers) | [llm_analysis.md](llm_analysis.md) |
| method 2 | `feature/context-memory-summary` (8e0ec5c) | rolling Qwen3-8B summary, embedded by the frozen encoder | [memory_summary.md](memory_summary.md) |
| method 3 | `feature/context-frozen-embeddings` (cd03013) | frozen MiniLM sentence embeddings of each item | [frozen_embedding.md](frozen_embedding.md) |
| unseen phrasing | `feature/context-unseen-phrasing` (0d1dc0a) | held-out wording and names, frozen-weight evaluation | [unseen_phrasing.md](unseen_phrasing.md) |
| A + B1 | `feature/context-lineage-binding` (3459168) | counterbalanced hard negatives (A), instruction binding (B1), fast deterministic FP32 GPU trainer (`fast-train/1`) | [lineage_binding.md](lineage_binding.md) |
| B2 | `feature/context-content-lineage` (4e67e31) | content-level lineage (exact numeric matching), cost benchmarks, sealed evaluation | [content_lineage.md](content_lineage.md) |
| B2 rounding fix (this branch, under review) | `feature/b2-rounded-matching` | precision-aware numeric matching, evidence-aware column study, sealed generalisation cohort | [b2_rounding.md](b2_rounding.md) |

`feature/context-content-lineage` contains the frozen-embedding, unseen-phrasing and A + B1 branches linearly, so
they arrive through it; the LLM-analysis and memory-summary branches carry cherry-picked copies of the shared layer.
Merging them conflicted only in `context_features/store.py` and `context_features/audit.py` (both add/add). The B2
branch's versions were kept: they are the shared versions plus the later cohort registrations, and nothing that the
two method branches need was removed (both method modules, their tests and their reports are on `main`).

## Findings in one paragraph

Text context (methods 1-3) adds little once the graph is present and does not survive harmless look-alike requests.
Structural instruction binding (B1) gives the large gain: k=1 AP rises from about 0.04-0.06 to 0.57-0.66 on the sealed sets,
with false-positive rates around 0.002. Content lineage (B2) removes look-alike false alarms, but its exact numeric
matching misses copies whose amounts were rounded. That limitation is addressed on a separate feature branch
(`feature/b2-rounded-matching`), which is not part of this integration.

## Reproduction

Commands are in each report's reproduction section. Run them with the `fyp-ai` conda Python from the repository
root. Experiment data stays under the git-ignored `.runtime/sg/`. Karim's code is read from
`.runtime/worktrees/karim` (5aacfc0). Run at most two trainers at once on a 20 GB GPU. Tests:
`python -m pytest tests/context_features -m "not integration"`.
