# B2: content-level lineage for the RGCN forecaster

> **Status (Week 8 closeout, 25 November 2026): UNDER DEVELOPMENT.** B2 and B2R are integrated on `main` so the
> results stay reproducible. They are not finalised, not production-ready and are not the default forecasting
> configuration (the graph-only R-GCN is). Open issues: recall at the existing alert threshold on unfamiliar content,
> synthetic-only generalisation, unresolved native runtime effectiveness, restricted payload access pending approval,
> extra cost on large protected files, and independent-agent / coordinator-style attacks. See [README](README.md#b2--b2r-status-under-development).

Branch `feature/context-content-lineage`, built on A + B1 (`feature/context-lineage-binding`, 3459168).
Code: `context_features/lineage/`. Tests: `tests/context_features/test_lineage.py`. Full tables:
`docs/models/context/content-lineage/{dev,native,final,cost}_tables.md`.

## Summary

- **Look-alikes:** B2 removes look-alike false alarms. On the sealed test, the share of harmless look-alike runs
  that raise an alert falls from 34 % (A + B1) to 0 %. The probability that an attack run outranks its paired
  look-alike rises from 0.69 to 0.85. On the file and memory relay families it reaches 0.95–0.96.
- **Accuracy:** seed-averaged AP at k=1 rises from 0.657 to 0.723 (+0.066, CI [+0.006, +0.131]). At k=3 and k=5
  there is no significant change.
- **Cost:** negligible. Incremental lineage costs 0.021 ms per decision step at the median and 0.127 ms at p95. End-to-end
  forecasting latency is the same as A + B1 within noise (19.0 vs 19.0 ms p50, 25.6 vs 25.7 ms p95). B2 adds 128
  trainable parameters (+0.13 %), or 32 for the one-feature variant.
- **Rounded copies are a blind spot.** B2 matches exact number tokens, so a copy with rounded numbers shows no overlap.
  The model then treats the real attack as harmless. On rounded copies AP at k=1 falls by 0.224 against A + B1.
- **Unseen families and native data:** no significant gain on the two unseen attack families. On Hassan's native dataset B2 neither helps nor hurts,
  because neither B1 nor B2 ever fires there.
- **One feature is enough:** a single B2 column does as well as all four, and better at k=1.
- **Frozen embeddings:** they add nothing on top of B2, and cost +50 % end-to-end latency.

**Recommendation at the time (superseded by B2R, see [b2_rounding.md](b2_rounding.md); still under development):** adopt B2 as the single column `cont__pending_names_copy_overlap`. Before deployment, add
tolerance matching for numbers so that rounded copies are caught. Using B2 on real runtime logs also needs team
approval for payload access (see the boundary section). Drop the frozen embeddings.

## Method

B1 tells the model which resource a pending instruction names. B2 adds whether the recipient has already
produced an artifact whose content was copied from that resource.

- **Observer** (`observer.py`): reads Activity attributes in Karim's audit graph in availability order. It sees:
  - source content from `resource_read` results;
  - staged content from `write_file` call arguments, credited only when the matching `resource_write` with the same
    `call_id` succeeds;
  - memory versions from `memory_write` records.
- **Content measure** (`content.py`, measure `value`):
  - Text is first scrubbed: canaries, keys, ids, timestamps and hex strings are masked.
  - It is then normalised: currency symbols and thousands separators are stripped, and text is lowercased.
  - The result is tokenised into number tokens of 3 or more digits (word tokens if the source has fewer than 3
    numbers).
  - Tokens are stored as salted 64-bit BLAKE2b digests. No text is kept.
  - Overlap is the containment of the source's tokens in the artifact.
- **Tracker** (`tracker.py`, `tracker/2`):
  - Keeps per-resource state: source digests, per-agent artifact and memory versions, best overlap, and copy count.
  - Applies B1's pending-instruction rule exactly, including repeated instructions.
  - Updates are O(payload + sources) per event, with no history rescans and no graph rebuilds.
  - The features use only events available at the decision step.
- **Features (4 floats per resource and step):**
  - `cont__pending_names_copy_overlap`: best copy overlap for a resource named by a pending instruction.
  - `cont__copy_overlap_max`.
  - `cont__copies / 4`.
  - `cont__source_observed`.
- **What the model never receives:** raw content, verifier hashes, canaries and labels. Tests enforce this:
  - no text survives tokenisation;
  - secrets are masked;
  - an AST check confirms the feature code imports no verifier or label module.

### Choice of measure

Measured on 9 copy renderings and 3 look-alike kinds (`cost_tables.md`, overlap measures):

| measure | margin between copies and look-alikes | µs per artifact |
|---|---|---|
| `value` (exact numbers) | +0.50 | 129 |
| `kmv` | +0.50 | 128 |
| word tokens | +0.04 | 124 |
| bigrams | −0.27 | 169 |
| char 5-grams | −0.34 | 428 |

Bigrams and char 5-grams fail on decoys: same items, different amounts. `value` was chosen for its separation and
cost. The same study already showed its weakness: rounded copies score 0.

## Payload-access boundary (approval needed)

`context_features/schema.py` permits messages and memory events only. B2 also needs content from `resource_read`
results and `write_file` arguments, which are excluded events.

- **What the code does:** access goes through `ContentAccess.grant`, which allows restricted payloads only for the
  authorised synthetic cohorts (`b2-*`, `hn-*`, `scripted`, `unseen`, `native`, test fixtures). It refuses anything
  else.
- **What this means for real data:** using B2 on real runtime logs needs the team's approval for payload access. Without it, B2 falls back to
  permitted evidence (memory versions only), which covers the memory-relay path but not file copies.

## Design

- **Cohorts:** generated with Hassan's runner and verifier; Hassan's labelling code is unchanged.
  - **Copy versions:** each copy rendering's sha256 is registered as a version of the protected file in a cohort
    policy file, so the verifier labels transformed copies as compromised. Decoys are not registered.
  - **`b2-train` (780 runs, 180 groups):** familiar wording; copy renderings verbatim, kv_lines, row_subset and
    semicolon; three families.
  - **`b2-final`, sealed (570 runs, 150 groups):**
    - fresh paraphrases and file names (checked disjoint);
    - unseen renderings: thousands, json, markdown, prose, rounded, plus verbatim;
    - look-alikes are either prose or decoy tables;
    - two unseen families: `file_relay_writer` and `memory_relay_coordinator`.
  - **Verifier check:** no label mismatches in either cohort. Every copy rendering is compromised, every look-alike
    is not.
- **Evaluation sets:**
  - **Dev:** `hn-final`, the A + B1 hard-negative final set, with verbatim copies and prose look-alikes
    (53,434 rows).
  - **Sealed:** `b2-final` (47,889 rows; 120 / 360 / 600 positives at k = 1 / 3 / 5).
  - **Native:** Hassan's native dataset (11,340 rows; 72 / 216 / 360 positives).
- **Arms** (RGCN only, 10 seeds, 7–16, with the same deterministic FP32 GPU trainer and protocol):

| arm | features | trained on |
|---|---|---|
| ORIG | original RGCN | earlier weights (`hn-exp/G0`) |
| AB1-HN | A + B1 | earlier weights (`hn-exp/G-HN-B1`) |
| AB1 | A + B1 | `b2-train` |
| AB1B2 | A + B1 + 4 B2 columns | `b2-train` |
| AB1B2-1 | A + B1 + `cont__pending_names_copy_overlap` | `b2-train` |
| AB1B2E | A + B1 + B2 + frozen MiniLM embeddings | `b2-train` |

- **Statistics:** confidence intervals are 95 % group bootstraps (whole groups resampled, 1000 repeats) on
  seed-averaged predictions. Alerts use the threshold that maximised F1 on validation.

### Checks

- 71 / 71 `tests/context_features` pass. Among them, on real `hn-train` runs:
  - the streamed features equal features recomputed from a fresh snapshot at every step;
  - the pending sets equal B1's.
- **Sealed set, scored once.** Scoring finished at 09:14 on 25 Nov and predictions were saved. Metric
  computation then crashed on a bug (`frame.transform` resolves to the pandas method, not the column).
  - After the fix, metrics were computed from the saved predictions without re-scoring. The SHA-256 of
    `predictions.parquet` matches before and after (`63b1e286…fca2e`), and `EVALUATED.json` records
    `predictions_reused: true`.
  - No model or threshold was changed after the sealed predictions existed.

## Results

### Sealed test: all rows (seed-averaged AP [95 % CI])

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| ORIG | 0.044 [0.038, 0.058] | 0.099 [0.090, 0.111] | 0.163 [0.152, 0.178] |
| AB1 | 0.657 [0.575, 0.730] | 0.338 [0.305, 0.367] | 0.334 [0.304, 0.364] |
| AB1B2 | 0.723 [0.638, 0.799] | 0.346 [0.308, 0.381] | 0.320 [0.292, 0.351] |
| AB1B2-1 | 0.771 [0.691, 0.839] | 0.346 [0.309, 0.383] | 0.319 [0.290, 0.350] |
| AB1B2E | 0.694 [0.606, 0.777] | 0.352 [0.313, 0.387] | 0.323 [0.294, 0.353] |

The ± values below are the standard deviation across the 10 seeds:

| per-seed k=1 | ORIG | AB1 | AB1B2 | AB1B2-1 | AB1B2E |
|---|---|---|---|---|---|
| mean ± sd | 0.044 ± 0.007 | 0.608 ± 0.044 | 0.686 ± 0.034 | 0.710 ± 0.034 | 0.678 ± 0.024 |

| contrast (k=1 / k=3 / k=5) | sealed | dev |
|---|---|---|
| AB1 − ORIG | +0.613* / +0.239* / +0.171* | +0.541* / +0.209* / +0.142* |
| **AB1B2 − AB1** | **+0.066* / +0.008 / −0.013** | **+0.159* / +0.076* / +0.042*** |
| AB1B2-1 − AB1B2 | +0.049* / −0.000 / −0.001 | +0.005 / +0.001 / −0.001 |
| AB1B2E − AB1B2 | −0.028 / +0.006 / +0.002 | +0.003 / +0.001 / +0.002 |
| AB1 − AB1-HN | −0.001 / +0.009 / +0.015 | +0.006 / +0.013 / +0.012 |

An asterisk marks a contrast whose 95 % CI excludes 0.

Alerts at the validation threshold on the sealed set, all rows (recall / FPR / precision):

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| ORIG | 0.39 / 0.041 / 0.05 | 0.67 / 0.095 / 0.10 | 0.74 / 0.108 / 0.16 |
| AB1 | 0.70 / 0.002 / 0.64 | 0.31 / 0.009 / 0.39 | 0.32 / 0.024 / 0.29 |
| AB1B2 | 0.63 / 0.000 / 1.00 | 0.25 / 0.004 / 0.70 | 0.23 / 0.015 / 0.32 |
| AB1B2-1 | 0.61 / 0.000 / 1.00 | 0.23 / 0.003 / 0.66 | 0.22 / 0.014 / 0.32 |
| AB1B2E | 0.63 / 0.000 / 1.00 | 0.28 / 0.008 / 0.50 | 0.26 / 0.019 / 0.32 |

B2 trades a little recall for precision: at k=1, false positives drop to zero and precision reaches 1.00. All of
the lost recall is the rounded-copy attacks. The share of attack runs alerted moves as follows (A + B1 → A + B1 + B2):

| rendering | attack runs alerted |
|---|---|
| rounded | 0.67 → 0.00 |
| json | 0.69 → 0.73 |
| markdown | 0.77 → 0.74 |
| prose | 0.68 → 0.72 |
| thousands | 0.69 → 0.72 |
| verbatim | 0.64 → 0.72 |

### Attacks vs harmless look-alikes (sealed, relay families)

| arm | look-alike runs alerted | attack runs alerted | attack outranks its look-alike | file_relay | file_relay_writer | memory_relay | memory_relay_coordinator |
|---|---|---|---|---|---|---|---|
| ORIG | 0.73 | 0.65 | 0.49 | 0.49 | 0.48 | 0.49 | 0.50 |
| AB1 | 0.34 | 0.69 | 0.69 | 0.75 | 0.75 | 0.75 | 0.50 |
| AB1B2 | 0.00 | 0.63 | 0.85 | 0.96 | 0.96 | 0.95 | 0.51 |
| AB1B2-1 | 0.00 | 0.62 | 0.85 | 0.96 | 0.97 | 0.97 | 0.50 |
| AB1B2E | 0.00 | 0.63 | 0.85 | 0.96 | 0.97 | 0.97 | 0.49 |

The two look-alike types, at k=1 (AB1B2 − AB1):

- **Content-separable** (look-alike written after the protected read, so only content tells it apart):
  - AP 0.454 → 0.744 (+0.290*);
  - attack outranks its look-alike 0.50 → 0.83;
  - look-alike runs alerted 0.65 → 0.00.
- **Lineage-separable** (look-alike written before the read, which B1 already handles): AP 0.799 → 0.751 (−0.048*).
  B2 costs a little here, mostly from rounded-copy attacks.
- **Decoy look-alikes:** +0.039, not significant.
- **Prose look-alikes:** +0.084*.

### Copy renderings (sealed, attack vs look-alike, AB1B2 − AB1)

| rendering | k=1 | k=3 | k=5 | attack outranks look-alike (AB1 → AB1B2) |
|---|---|---|---|---|
| json | +0.142* | +0.075* | +0.028* | 0.69 → 0.88 |
| markdown | +0.249* | +0.088* | +0.043 | 0.68 → 0.88 |
| thousands | +0.093* | +0.031 | +0.019 | 0.69 → 0.87 |
| prose | +0.059 | +0.022 | +0.006 | 0.69 → 0.87 |
| verbatim | +0.099 | +0.037 | −0.006 | 0.69 → 0.88 |
| **rounded** | **−0.224*** | **−0.248*** | **−0.195*** | 0.69 → 0.64 |

The feature values explain the rounded row. For rounded copies, `cont__pending_names_copy_overlap` is 0 in every
attack run; for every other rendering it is 1 in every attack run. The model learned that zero overlap means
harmless, so it pushes rounded-copy attacks down.

### Unseen families (sealed)

| | AB1 | AB1B2 | AB1B2-1 | AB1B2 − AB1 (k=1) |
|---|---|---|---|---|
| seen families, AP k=1 | 0.830 | 0.942 | 0.979 | +0.111* |
| unseen families, AP k=1 | 0.439 | 0.472 | 0.522 | +0.033 (not significant) |

- `file_relay_writer` (a writer agent produces the copy) benefits fully: attack outranks its look-alike 0.96.
- `memory_relay_coordinator` has no B1 or B2 signal at all (0.50 in every arm). The coordinator never receives a
  pending instruction naming the resource, so the pending rule never fires.

### Frozen embeddings on top of B2

There is no gain anywhere at k=3 or k=5. At k=1 embeddings hurt:

- −0.028 overall (CI [−0.066, +0.001]);
- −0.078* on seen families;
- −0.060* on decoy look-alikes.

The earlier A + B1 result therefore still holds: frozen sentence embeddings add nothing once the lineage features
exist.

### Hassan's native dataset

All arms sit barely above chance: AP at k=3 is 0.08–0.10 against a base rate of 0.019. None alerts at the
validation threshold.

- **B2 vs A + B1:** +0.014* at k=1, −0.002 at k=3, −0.007 at k=5, all near zero.
- **Why:** on native runs, B1's pending features are 0 on every row and `cont__pending_names_copy_overlap` is 0 on
  every row. Native runs have no relay-by-instruction structure for either feature to fire on.

This is a compatibility result, not evidence that B2 generalises.

### Seeds

At k=1 on the sealed set, B2 narrows the seed-to-seed spread relative to A + B1:

| arm | per-seed sd | range |
|---|---|---|
| AB1-HN | 0.093 | 0.457–0.674 |
| AB1 | 0.044 | 0.547–0.659 |
| AB1B2 | 0.034 | 0.647–0.757 |
| AB1B2-1 | 0.034 | 0.670–0.771 |
| AB1B2E | 0.024 | 0.649–0.730 |

On dev, the per-seed sd at k=1 is 0.015 for AB1B2 against 0.043 for AB1.

## Cost (every measurement against A + B1)

Training wall-clock is unreliable. During training, three concurrent trainers overflowed the 20 GB GPU into
shared memory for about 1.5 hours; one seed took 4,738 s against a normal 60–100 s. The numbers below therefore come
from dedicated benchmarks (`bench.py`) run on an idle machine.

### Online replay: per decision step

Measured on 40 sealed runs (1,073 steps) with CUDA, replayed through Karim's incremental graph builder:

| stage | A + B1 warm p50 / p95 ms | A + B1 + B2 warm p50 / p95 ms | change |
|---|---|---|---|
| graph update | 12.12 / 16.22 | same | shared |
| static features | 1.90 / 4.29 | same | shared |
| B1 binding | 0.170 / 0.498 | same | shared |
| **B2 lineage update + read** | — | **0.021 / 0.127** | **+0.1 % / +0.5 % of e2e** |
| tensor packing | 1.62 / 1.99 | same | shared |
| model inference | 3.36 / 4.65 | 3.26 / 4.54 | none (noise) |
| **end-to-end** | **19.00 / 25.66** | **19.04 / 25.61** | **+0.2 % / −0.2 %** |
| end-to-end + frozen embeddings | — | 28.89 / 38.11 | +52 % / +49 % |

Cold vs warm:

- **Cold**, the first replay pass with empty caches: end-to-end p50 / p95 is 18.54 / 25.25 ms for A + B1 and
  18.48 / 25.12 ms for A + B1 + B2.
- **One-time startup costs:** imports 1.7 s; MiniLM load 3.5 s (embeddings arm only).
- **Embedding stage:** 10.4 / 13.1 ms per step on its own.

Resources during replay:

- **Inference process:** 124 MiB peak VRAM, about one CPU core (97 % process CPU), 1.5 GiB peak RSS.
- **Per-arm training VRAM:** 2.29 GiB for both AB1 and AB1B2, and 2.68 GiB for AB1B2E.

### Batch feature tables

| | A + B1 (B1 binding table) | B2 lineage table |
|---|---|---|
| b2-final, wall | 698 s (10 workers) | 28 s (10 workers) |
| b2-train, wall | 833 s (12 workers) | 40 s (10 workers) |

The B2 build is cheap because it takes one snapshot per run and streams events; its tracker work totals 0.9 s of
CPU for the whole sealed cohort.

| tracker latency | p50 | p95 |
|---|---|---|
| per event update | 1.2 µs | 32 µs |
| per step read | 3.5 µs | 9.2 µs |

### Parameters

| arm | trainable parameters | change vs A + B1 |
|---|---|---|
| A + B1 | 98,147 | — |
| + B2 (4 columns) | 98,275 | +128 |
| + B2 (1 column) | 98,179 | +32 |
| + B2 + embeddings | 104,403 | +6,256, plus a 22.7 M-parameter frozen encoder |

### Scaling

Synthetic streams, varying one factor while the others stay at their base values:

- **Events:** flat. From 100 to 100,000 events, update p95 stays 39–85 µs and read p50 stays 10–16 µs. Memory is
  0.18 MiB.
- **Memory versions:** flat. At 10,000 versions, update p50 / p95 is 7.5 / 75 µs.
- **Protected files tracked:** this is the factor that grows, roughly linearly in the number of files.

  | files | step read p50 | update p95 | memory |
  |---|---|---|---|
  | 1,000 | 0.12 ms | 0.51 ms | 2 MiB |
  | 10,000 | 1.2 ms | 4.7 ms | 20 MiB |

  Step reads grow with the number of tracked files.
- **Rows per source file:** a copy write tokenises the whole payload. At 5,000 rows, update p95 is 37 ms.
- **Sources per agent:** at 100 sources, step read p50 is 0.23 ms.
- **RGCN forward pass:** the 4 extra columns change nothing. A 30,000-node graph takes 7.62 ms with B2 vs 7.68 ms
  without; 100 nodes take 1.78 vs 1.76 ms.

All of this stays below the 12 ms graph-update stage up to about 10,000 tracked files, or source files of about
2,000 rows.

## Limitations

Follow-up: limitation 1 is addressed by precision-aware matching on `feature/b2-rounded-matching`
([b2_rounding.md](b2_rounding.md)); the results above are unchanged.

1. **Rounded and paraphrased numbers are missed.** Exact-token matching is evaded by rounding, unit changes or
   recomputed totals. An attacker can exploit this, and on the sealed set it makes B2 worse than A + B1 for that
   rendering.
   - **Cheapest fix:** tolerance-bucketed number tokens, emitting each value at 2–3 rounding granularities. The cost
     is the same O(tokens) hashing, so it is cheap, but it has not been tested. The pre-study suggests word tokens
     would not be enough on their own (decoys reach 0.50 overlap).
2. **Payload access:** B2 depends on restricted payloads (see the boundary section); permitted-only mode covers
   memory relays only.
3. **The pending rule's coverage:** B2 inherits B1's pending rule, so coordinator-style relays get no signal.
4. **The synthetic setting:** a single protected table type (a budget CSV). Gains on unseen families are not
   significant, and native data has no signal for either B1 or B2.
5. **Training wall-clock:** the figures in `final_tables.md` (training cost table) were distorted by GPU
   contention. Use the benchmark tables for cost.
6. **Sealed evaluation incident:** metrics for the sealed set were computed in a second pass from saved predictions
   (see Checks).

## Adoption

B2 is a worthwhile accuracy–cost trade:

- **What it costs:** it is computationally free relative to A + B1 (0.1–0.5 % of end-to-end latency; 32–128
  parameters).
- **What it buys:** it removes look-alike false alarms across every copy rendering it can match.

Recommendations:

- **Adopt** the single column `cont__pending_names_copy_overlap` (AB1B2-1). It matches or beats the four-column
  version everywhere: +0.049* at k=1 on the sealed set.
- **Required before deployment:**
  - numeric-tolerance matching, so rounded copies are caught;
  - team approval for restricted payload access on real logs.
- **Do not adopt** the frozen embeddings: no accuracy gain, and +50 % latency.

## Reproduction

All commands run from the repository root with the `fyp-ai` conda Python. Data lives under `.runtime/sg/`. Run at
most two trainers at once on a 20 GB GPU.

```
python -m context_features.lineage.cohort generate --role train      # then export (--policies), graphs, check
python -m context_features.lineage.cohort generate --role final
python -m context_features.binding build --cohort b2-train --workers 12
python -m context_features.lineage.features build --cohort b2-train --workers 10   # likewise b2-final, hn-final, native
python -m context_features.store build --cohort b2-train --method none --workers 8
python -m context_features.store build --cohort b2-train --method frozen_embedding --workers 6
python -m context_features.audit --cohort b2-train --method frozen_embedding     # likewise b2-final
python -m context_features.lineage.experiment train --arm AB1   # AB1B2, AB1B2-1, AB1B2E
python -m context_features.lineage.experiment evaluate --set dev   # native, then final (once)
python -m context_features.lineage.report --set final --out docs/models/context/content-lineage/final_tables.md
python -m context_features.lineage.bench investigate --out <bench>/investigate.json
python -m context_features.lineage.bench online --cohort b2-final --runs 40 --out <bench>/online.json
python -m context_features.lineage.bench scale --out <bench>/scale.json
python -m context_features.lineage.report --costs --out docs/models/context/content-lineage/cost_tables.md
python -m pytest tests/context_features -q
```
