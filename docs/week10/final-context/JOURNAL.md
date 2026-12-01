# Week 10 journal: the final context-handling experiment

Chronological record, failures included. Branch `feature/week10-final-context-experiment` (from the Week 9 branch
`9b3d9da`, worktree `.runtime/w10`). Data under the git-ignored `.runtime/sg/`.

## Entry 1: recovery and premortem (30 Nov)

- Recovered what the earlier work established about unfamiliar wording:
  - evaluation-only: the Week 8 unseen-phrasing test (MiniLM gain survives rewording; collapses with look-alikes);
  - training-data change: counterbalanced hard negatives (A) remove the wording shortcut, add nothing alone;
  - feature change at train and inference: B1 binding (name matching, wording-invariant by construction) and B2/B2R;
  - encoder change: Week 9 UniXcoder on Leen's structured key-value items; the only arm that added to B1 on
    `hn-final` (+0.013), but not pre-selected and on a set scored twice.
- Premortem written in the session before any code (failure modes, ownership, persistence, rollback).
- Found 9 orphaned `fyp-ai` spawn workers from 22 Nov (parents dead, about 17 GB of commit). Not touched; worked
  inside the remaining headroom.

## Entry 2: paraphrase banks (30 Nov)

- `context_features/paraphrase/bank.py`: per slot 4 training paraphrases (sub-bank A, train partition only), 2 (sub-bank
  B, every other partition) and 2 sealed (`SEALED10`), 41 slots, 328 new texts. A fresh name pool `w10sealed`.
- First check failed on 9 texts: one dropped the `Q3` code, two exact repeats of B2 sealed texts ("Sure thing.",
  "On it."), and six near duplicates (character 3-gram Jaccard 0.60–0.67), including one *across* sub-banks A and B
  ("The file has been created." / "The file has been read."), which would have leaked validation wording into
  training. All rewritten; recheck: 0 problems, nearest neighbour max 0.587, mean 0.336.
- Rule added after the check: a paraphrase may not contain the bare memory key `gateway`. Karim's own text "Check the
  billing gateway vendor status." contains it, so B1 matches it once the credential is written to memory
  `gateway`: a wording-dependent B1 value. The new banks avoid it; the familiar copy keeps Karim's text.

## Entry 3: cohorts (30 Nov)

- `context_features/paraphrase/cohort.py` reuses `hardneg.cohort.compose` unchanged; only the wording (and, for the
  sealed set, names) change. `hn-para`: hn-train's 300 groups × 3 copies (familiar + 2 paraphrases) = 2,340 runs.
  `w10-final`: seed 20261230, 5 families, 30 groups, sealed wording + familiar twin = 1,140 runs, sealed by digest.
- Smoke cohort (4 groups/family, 156 runs): 0 verifier mismatches, 0 groups spanning partitions, and across 9,750
  compared rows 0 differences in the 117 static features and 0 in labels between wording copies.
- The first invariance check reported 9,410 label differences: an artefact. pandas 3 keeps missing values as NaN in
  string columns, and NaN != NaN. Fixed by canonicalising missing values before comparing.

## Entry 4: code version (30 Nov)

- The trained models use Karim's pinned 5aacfc0 graph code; the current tree has newer normalisation, exporter and
  encoder code. On 14 smoke runs both give identical static features (1,092 rows), graph tensors (364 steps) and B1
  rows. So members trained on the pinned code can be served by the current tree's pipeline; the integration check
  repeats this on every cohort.

## Entry 5: pre-registration and training (30 Nov)

- `experiments/final_context/PREREGISTRATION.json` committed (`5439a0d`) before any model of this experiment was
  trained: arms, protocol, sealed-set rule and the decision rules R1 (B1 default) and R2 (UniXcoder alongside B1).
- First training launch failed after seed 7: the summary dictionary received `cohort` twice. Fixed (the arm's default
  cohort is now `default_cohort`); seed 7 re-ran.
- Determinism: the new branch reproduces Week 9's `G` and `CSK-B1` members bit for bit (seeds 7 and 8, all 70,066
  predictions).
- Online pipeline against batch scoring (Week 9 G-B1 members, 6 hn-train runs, 2 seeds): max |Δp| 5.8e-8.
- Pipeline unit tests: the first version of the quoted-line test asserted that adding the protected Q3 rows to a
  message changes no forecast. It does change one: Karim's static `graph__relation_USED_count` and two related counts
  depend on payloads (an artifact used later is linked by its content). B1 itself is unchanged and no text leaves the
  pipeline; the test now asserts exactly that.

## Entry 6: cohort processing and integration checks (30 Nov, evening)

- Generation: `hn-para` 2,340 runs in 3,694 s (14 workers), `w10-final` 1,140 runs in 3,260 s (8 workers), the
  end-to-end cohort `w10-smoke` 152 runs (seed 20261231). Every run succeeded.
- Hassan's verifier labels, checked against the design: 0 mismatches in all three cohorts; on `w10-final` every
  attack is compromised and every other variant safe, in both wordings. Wording invariance across copies: 0 static
  and 0 label differences (142,032 rows `hn-para`, 53,523 `w10-final`, 6,777 `w10-smoke`); 0 groups span partitions.
- Stores: one extraction pass per cohort for both scopes (1,595 s `w10-final`, 2,354 s `hn-para`); unique structured
  inputs: 637 sealed, 1,800 augmented (hn-train had 532). B1 tables: 1,436 s and 2,156 s.
- Leakage audit of the sealed encoder stores: 0 of 2,283 identifiers, 0 protected hashes; 2 unique inputs quote
  protected lines. They are the memory relay's copy of the Q3 rows: the `memory_write` record (360 inputs) and the
  `memory_read` returning it (120). The B1 path never emits text.
- Integration (all on the current tree's code):
  - code equivalence with the pinned graph code on 5 cohorts: 0 differences in 3,035 feature rows, 1,050 graph steps,
    3,035 B1 rows;
  - online pipeline = batch predictions: max |Δp| 1.2e-7 (B1), 8.7e-8 (graph only) over 11,910 member rows;
  - Karim's `context_inputs.load_block` reads our hn-train B1 table and equals ours on all 70,066 rows;
  - native: B1 is zero on every row. First failure: |Δp| 2.5e-5 against batch predictions. Cause: Hassan's native
    graph cache stores node features in float16; rounding ours the same way gives 1.3e-7.
  - determinism: retraining G-B1 seed 7 in a scratch folder is bit-identical, and identical to Week 9's member. A
    first attempt failed with a missing output folder and passed unchanged on rerun (not reproduced).
  - end-to-end: the first version counted credential-injection attacks (compromised, onset not certified) as safe;
    fixed. On 152 fresh runs, k = 1: 24 of 32 compromises with a certified onset alerted in time; 20 of 112 safe
    runs alerted (look-alikes 0.44, hard negatives 0.15, benign / authorised / blocked 0).
- Resources: commit charge reached 92 of 98 GB during the parallel builds (9 orphaned workers from 22 Nov hold about
  17 GB). One augmented trainer needs about 14 GB of commit, so the augmented arms trained one at a time.

## Entry 7: sealed scoring, decision, integration (1 Dec)

- Training: 110 models, all completed. `hn-train` arms about 150 s per seed (two at a time); `hn-para` arms 145–160 s
  (one at a time, about 14 GB of commit each); native about 20 s.
- Internal view (`hn-para` test partition, development only): every B1 arm 0.78–0.81 at k = 1; familiar and
  paraphrase-B wording within 0.002 of each other.
- Sealed `w10-final` scored once (4,210 s), with the pre-registration clean at `5439a0d`.
  - k = 1: G 0.036, G-B1 0.616, CSK-B1-P 0.636.
  - G-B1 − G +0.580*. CSK-B1-P − G-B1 +0.019 [+0.003, +0.035]*.
  - SK-B1-P − G-B1 is the same (+0.019*). Augmentation adds +0.012 with or without an encoder.
- Latency on an idle machine: graph only 166 ms, B1 165 ms, B1 + UniXcoder 177 ms median per decision step
  (p95 +17 ms, 580 MiB GPU).
- Pre-registered decision (`results/decision.json`):
  - R1 passed. Augmented B1 training is not significant, so B1 stays trained on `hn-train`.
  - R2 failed for CSK-B1-P on criterion (a) only: +0.019 < +0.02. CSK-B1 failed (a) and (c).
  - **Default = B1**, which is already the configured default. Graph only is the fallback; `b1+unixcoder` is
    experimental.
- Surprise worth recording: on the native cohort, where B1 never fires, CSK-B1 is far ahead of G-B1 (+0.286* test,
  +0.186* held-out family). On the same cohort G-B1 − G is +0.128* on the held-out family although B1 is zero on every
  row, which is initialisation variance the group bootstrap does not see. Recorded as the main open lead, not acted on.
- Regression: the full suite failed to collect at first. The new `tests/context_features/test_pipeline.py` had the
  same basename as `tests/event_normalization/test_pipeline.py` (rootdir import mode). Renamed to
  `test_forecast_pipeline.py`. Rerun: 1,487 passed, 10 failed, all `FileNotFoundError` on paths over 260 characters
  under the long `--basetemp`. Those modules are untouched by this branch. With a short in-repository `--basetemp`
  the 10 pass, so the suite totals 1,497 passed and 3 skipped.
- `integration_check.py` overwrote `summary.json` when one check ran alone (the latency run left only
  `{latency: true}`). It now merges; the summary was rebuilt from the eight check files, all passed.
- Contrast figure: the graph-only row (−0.58) compressed the k = 1 axis so the +0.02 margin was unreadable; it was
  removed from that figure (it remains in the AP figure and the tables).

## Entry 8: pre-merge checks (1 Dec)

- `origin/main` (`ce749aa`) has not moved since this branch was cut, so the merge is a fast-forward.
- Karim's newer branch (`714e9e8`, Week 10 generalization) was checked against this branch. It is not merged here.
  - It shares no files with this branch, and a trial merge is clean.
  - With its `rgcn.py`, the pipeline's forecasts are bit-identical on 8 sealed runs.
  - Its own end-to-end test needs `xgboost`, which is not installed in the `fyp-ai` environment (noted in `HANDOFF.md`).
- Full suite: 1,497 passed, 3 skipped (short `--basetemp`).
- Integration checks rerun: code, online-b1, online-none, karim, e2e and native passed with unchanged numbers.
  - Determinism crashed inside `all`, because earlier checks had already imported this tree's `forecasting`. Its
    guard refuses to retrain against anything but Karim's pinned copy.
  - `all` now runs determinism in a fresh process, which passes: bit-identical, and identical to the Week 9 member.
  - Previous check files are kept in `context/w10/integration-2026-11-30/`.
- Bundle transfer: copied bundles load with the SHA-256 check passing. On CPU and CUDA the probabilities differ by
  ≤ 1.6e-8 and the alerts are identical. A zip with `SHA256SUMS` was made, and the steps are in
  `final_context.md` §8.1.
