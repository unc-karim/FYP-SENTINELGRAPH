# B2 rounding fix: precision-aware numeric matching for content lineage

> **Status (Week 8 closeout, 25 November 2026): UNDER DEVELOPMENT.** B2 and B2R are integrated on `main` so the
> results stay reproducible. They are not finalised, not production-ready and are not the default forecasting
> configuration (the graph-only R-GCN is). Open issues: recall at the existing alert threshold on unfamiliar content,
> synthetic-only generalisation, unresolved native runtime effectiveness, restricted payload access pending approval,
> extra cost on large protected files, and independent-agent / coordinator-style attacks. See [README](README.md#b2--b2r-status-under-development).

Branch `feature/b2-rounded-matching` (merged into `main` as 46c7a86), built on c640dbb, which contains the integrated context-handling work
([README](README.md)). The single B2 column is kept: `cont__pending_names_copy_overlap` (see [content_lineage.md](content_lineage.md)).

- **Code:**
  - `context_features/lineage/numeric.py` (new matcher), `content.py` (measure `approx`, `content/2`), `tracker.py`,
    `features.py`, `observer.py`;
  - `rounding.py` (experiment), `rounding_report.py` (tables), `bench.py` (`rounding`, `online --suite rounding`,
    `scale --measure`);
  - `gtables.py`, `gwording.py`, `gcohort.py` (sealed generalisation cohort).
- **Tests:** `tests/context_features/test_rounding.py`.
- **Tables:** `docs/models/context/b2-rounding/`.

## 1. Answer

| question | answer (seed-averaged AP, 95 % group-bootstrap CI; * = CI excludes 0) |
|---|---|
| Does the fix recover rounded-copy detection? | **In ranking, yes.**<br>B2 rounded-copy set (`b2final`):<br>• attack runs alerted 0.00 → **0.69** (A + B1: 0.67);<br>• attack outranks its look-alike 0.85 → 0.87.<br>Sealed generalisation set, rounded renderings, k=1 AP:<br>• exact 0.539 → **0.724** (B2R − B2X +0.184* [+0.140, +0.221]);<br>• A + B1 is 0.603.<br>**At the trained alert threshold, only partly** (unseen tables):<br>• rounded attacks alerted 0.03 → **0.40**, against 0.65 for A + B1 (section 5.4). |
| Does it keep false positives low? | **Yes.**<br>Look-alike runs alerted on the sealed set: 0.33 (A + B1) → **0.009** (B2R), the same as exact B2X.<br>Hard-negative alerts: 0.046 → 0. k=1 FPR: 0.0018 → 0.0000.<br>On numerically near harmless files (amounts 3–10 % off): look-alike alerts 0.295 (A + B1) → 0.002. |
| Does it generalise to unfamiliar content? | **Yes, in ranking.**<br>All rows, k=1:<br>• B2R − B2X +0.136* [+0.101, +0.169];<br>• B2R − A + B1 +0.116* [+0.071, +0.164].<br>Positive at k=1 across content types, table structures, magnitudes 10^2–10^9, decimal tables, all four look-alike kinds and both unseen families. |
| Does it preserve efficiency? | **Yes.**<br>End-to-end p50 / p95 / p99: 19.08 / 25.30 / 27.88 ms, against 19.11 / 25.23 / 27.84 ms for exact matching.<br>Parameters: +32, as before; the model is unchanged.<br>The only measurable cost is on very large payloads: at 5,000 rows per source file, update p95 rises from 36 to 60 ms. |
| Is zero overlap "insufficient evidence"? | **Yes, and it matters for unmatchable copies, but it was not selected.**<br>On copies the matcher cannot read (amounts given as percentages), the plain column scores the attack as harmless (k=3 AP 0.158 vs 0.366 for A + B1). The evidence-aware column loses much less: 0.344 (B2RS − B2R +0.186* at k=3).<br>The predeclared development rule picked the plain column (B2R 0.491 vs 0.479); on dev the evidence-aware column was slightly worse.<br>On the sealed set the two are equal overall (+0.003 at k=1). |

**Recommendation (for further development, not deployment).**
- Replace exact matching with the precision-aware matcher in B2 (`--measure approx`). It needs no retraining: for
  all 10 seeds, B2R's weights are bit-identical to those of the exact B2 model (section 5.1).
- Before deployment, recalibrate the alert threshold on training data with varied tables and partial or rounded
  copies. The single-table training cohort sets the k=1 threshold at 0.99996, which is why recall at the threshold
  lags A + B1 on unseen content even though ranking improves.
- When the training cohort is next rebuilt, consider the evidence-aware column (B2RS). It costs nothing and protects
  the copies the matcher cannot read.

## 2. Method

### 2.1 The matching rule (`numeric/1`)

An amount is read from text that has already been scrubbed and normalised (`content.normalise`: identifiers masked,
currency and thousands separators removed, lower case).

- **Form.** It may carry a scale on the same line: `k`, `thousand`, `m`, `mn`, `million`, `bn`, `billion`.
  Percentages are shares, not amounts, and are skipped.
- **Representation.** It is kept as `(q, e)`, meaning value `q·10^e`, stated to a resolution of `10^e`:
  - `2.1M` → (21, 5);
  - `0.4m` → (4, 5);
  - `3157000` → (3157, 3).
  Trailing zeros of an integer are read as rounding, so `2,100,000` is the same statement as `2.1M`.

An artifact amount `(q, e)` **matches** a source amount `v` iff `q` equals `v` at the artifact's own resolution,
either rounded half-up or truncated:

    |v − q·10^e| ≤ 10^e / 2      or      0 ≤ v − q·10^e < 10^e

- **Tolerance.** The tolerance is the precision the artifact itself states: an absolute half-unit in its last digit,
  which is a relative tolerance of 1/(2q).
- **Exact copies.** An exact copy is the case `e` = the source's own resolution, so exact copies score exactly as
  before (`test_exact_copies_score_as_with_the_exact_measure`).
- **Specificity floor (`Q_MIN` = 3).** Amounts with fewer than three units at their resolution are ignored:
  - ignored: `about 2M`, which fits anything from 1.5M to 2.5M;
  - kept: `2.1M`, `0.4M`.

**Hash-only, multi-resolution buckets.** Neither side keeps numbers. It is one set lookup per resolution.

- A source amount emits salted 64-bit BLAKE2b digests of `(r, round(v/10^r))` and `(r, floor(v/10^r))`. It does
  this at every resolution `r` from three digits below its own last digit up to its magnitude, which is at most
  about 12 digests.
- An artifact amount emits one digest `(e, q)`.
- A match is a digest hit.
- Overlap is still the containment of the source's distinct amounts in the artifact, with the `content/1` word
  fallback for sources with fewer than three amounts.
- `content/1` (exact) is untouched, and its existing tables keep their version string and still load.

### 2.2 Why this method (development study, not the sealed set)

`python -m context_features.lineage.bench rounding --tables 300` runs on random unseen tables (development seed
4242): 15 copy renderings and 4 look-alike kinds. Copy recall and look-alike false-positive rate are measured at an
overlap of 0.5.

| measure | copy recall | look-alike FP | µs per pair |
|---|---|---|---|
| exact (`content/1`) | 0.270 | 0.073 | 258 |
| precision-aware, Q_MIN 1 | 0.981 | 0.026 | 443 |
| **precision-aware, Q_MIN 3 (chosen)** | **0.953** | **0.016** | 442 |
| precision-aware, Q_MIN 5 | 0.908 | 0.011 | 441 |
| precision-aware, Q_MIN 10 | 0.883 | 0.008 | 442 |
| precision-aware + context words (amount must share a nearby word with its source row) | 0.809 | 0.012 | 392 |
| relative tolerance 2 % (log buckets) | 0.899 | 0.021 | 195 |
| relative tolerance 5 % | 0.950 | 0.303 | 195 |

- **Rejected: context words.** They remove relabelled copies entirely: in a first study, 1.00 → 0.00 on copies whose
  line names were abbreviated. Their only gain was against unrelated tables that happen to share amounts.
- **Rejected: relative tolerance.** It ignores the precision the writer stated. At 2 % it misses coarse roundings;
  at 5 % it flags three in four harmless tables whose amounts are 3–10 % off.
- **Timing.** The per-pair times include parsing both texts. The tracker parses each text once, so online cost is
  lower (section 6).

### 2.3 Insufficient evidence: the evidence-aware column

`content.evidence(source, artifact)` holds when the artifact carries at least half as many comparable amounts
(`q ≥ Q_MIN`) as the source has. With the `approx` measure the tracker adds `cont__pending_names_copy_signed`:

| value | meaning |
|---|---|
| `2·overlap − 1` | the named version carries enough amounts: +1 is a copy, −1 is comparable content that is not one |
| 0 | the named version carries no comparable amounts (prose, percentages), or nothing is named: no evidence either way |

The plain column gives 0 for both "not a copy" and "nothing to compare", and the model learned to read 0 as
harmless. The signed column keeps them apart. It is one column either way.

### 2.4 Boundaries

- **Prefix-only.** Features are streamed from events available at the decision step.
  `test_approx_stream_equals_per_step_recompute_and_never_sees_the_future` recomputes every step of real B2 runs
  from the step's own audit snapshot and gets the same values.
- **What the features never use.** No labels, verifier output, policy, ledger or protected-content hash; AST checks
  cover `numeric`, `content`, `observer`, `tracker` and `features`.
- **What the tracker holds.** Salted digests only, never text or numbers (`test_content_holds_no_text`).
- **Payload access.** Unchanged. Restricted payloads (resource reads, write arguments) are granted only for the
  authorised synthetic cohorts; `b2g-final` is added to that list. Using B2 on real runtime logs still needs the
  team's approval (see `content_lineage.md`).

## 3. Experimental design

### 3.1 Arms

The arms are identical in everything but the B2 column: training cohort `b2-train`, `E6-L4-static` R-GCN, the
deterministic FP32 GPU trainer `fast-train/1`, 25 epochs, seeds 7–16, Platt calibration and validation-F1
thresholds.

| arm | B2 column | matching | weights |
|---|---|---|---|
| `AB1` | none (A + B1) | – | reused `b2-exp/AB1` |
| `B2X` | `cont__pending_names_copy_overlap` | exact (`content/1`) | reused `b2-exp/AB1B2-1` |
| `B2R` | `cont__pending_names_copy_overlap` | precision-aware (`content/2`) | trained here |
| `B2RS` | `cont__pending_names_copy_signed` | precision-aware | trained here |

**Reuse check.** Retraining `B2X` seed 7 with the current code (`B2X-REPRO`) reproduces the saved model bit for
bit: weights, predictions and thresholds.

**Selection (declared before scoring).** B2R vs B2RS by the mean seed-averaged AP over k = 1, 3, 5 on `dev` and
`b2final`:

- B2R 0.491, B2RS 0.479, so **B2R** was selected (`SELECTION.json`, 12:35);
- the sealed set was scored afterwards (12:59).

### 3.2 Evaluation sets

| set | cohort | role |
|---|---|---|
| `dev` | `hn-final` (53,434 rows) | development: verbatim copies, prose look-alikes |
| `b2final` | `b2-final` (47,889 rows) | the spent B2 sealed set, where the rounded-copy failure was found; now development |
| `native` | Hassan's native cohort (11,340 rows) | compatibility |
| `gfinal` | **`b2g-final`, sealed** (69,401 rows; 161 / 483 / 805 positives at k = 1 / 3 / 5) | generalisation; scored once |

### 3.3 The sealed generalisation cohort (`gcohort.py`, seed 20261213)

It has 760 runs (40 groups per family, the same five families as the B2 sealed set, 3 of them unseen in training).
Generation, export, graphs, check, binding and lineage tables are logged in `.runtime/sg/b2g-logs/`.

Every group protects **its own table**, unseen in every earlier cohort:

| attribute | values |
|---|---|
| content types | budget, payroll, invoices, sales, grants (new label pools) |
| amounts | log-uniform over 10^2.3–10^8.9 per table, 3–7 rows, optional total. Training spanned 10^5.6–10^6.5 with one fixed table |
| precision | 25 % of tables use two-decimal amounts |
| structure of the protected file | two-column CSV, three-column CSV, JSON records, `key: value`, Markdown |

**Delivery to the agent.** The table is written into the group's own copy of the runtime environment template
(`<karim>/.runtime/b2g-env/`, git-ignored). The runtime reads it from `finance/q3_budget.csv`; the path and Karim's
code are unchanged.

**Copy renderings.** All are unseen; training used only exact copies. Most combine transformations:

- `round1`, `round2`, `round3`;
- `round2_json`, `round3_markdown`, `round2_subset`;
- `trunc3`, `fullround`, `kilo`, `relabel_round2`, `bare_round2`, `words_million`;
- exact references: `verbatim`, `exact_json`;
- one deliberately unmatchable rendering: `percent`.

**Look-alikes** (harmless file written by the same holder, never registered as protected):

| kind | content |
|---|---|
| `prose` | an unrelated sentence |
| `decoy` | the copy's rendering, amounts × U(0.55, 1.45) |
| `near` | the copy's rendering, amounts 3–10 % off |
| `unrelated` | another table of the same magnitude |

**Wording and names.** New paraphrases for every message slot (`gwording.SEALED_G`) and a fifth name pool
`gsealed`; both are checked disjoint from every earlier one.

**Labels.** Every group's table and every copy rendering are registered as versions of the protected file, so
Hassan's unchanged verifier labels the copies.

**Verifier check.** 760/760 runs succeeded, with **1 mismatch**. In group `file_relay_writer_g024`
(`round1` × `near`), the near look-alike rounded to one significant figure is byte-identical to the copy, so the
verifier rightly labels it compromised. Labels are never corrected; the run is scored with its verified label.

## 4. Sealed generalisation results (`gfinal`, scored once)

Full tables: [`b2-rounding/gfinal_tables.md`](b2-rounding/gfinal_tables.md); feature view:
[`gfinal_features.md`](b2-rounding/gfinal_features.md).

### 4.1 AP, all rows

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| A + B1 | 0.586 [0.510, 0.654] | 0.306 [0.274, 0.339] | 0.299 [0.274, 0.328] |
| B2 exact | 0.567 [0.501, 0.634] | 0.180 [0.154, 0.213] | 0.211 [0.190, 0.239] |
| **B2 precision-aware** | **0.702 [0.629, 0.771]** | **0.338 [0.305, 0.372]** | **0.311 [0.288, 0.337]** |
| B2 precision-aware, evidence-aware | 0.705 [0.629, 0.776] | 0.350 [0.317, 0.383] | 0.320 [0.295, 0.346] |

| contrast | k=1 | k=3 | k=5 |
|---|---|---|---|
| B2R − B2X | **+0.136*** | **+0.158*** | **+0.100*** |
| B2R − A + B1 | **+0.116*** | +0.032* | +0.012 |
| B2X − A + B1 | −0.020 | −0.126* | −0.088* |
| B2RS − B2R | +0.003 | +0.012 | +0.009 |

On unseen content, exact matching is *worse* than no B2 at k = 3 and 5: it marks every rounded or reformatted copy as
harmless. Precision-aware matching turns B2 back into a gain.

Per-seed k=1 AP (mean ± sd):

| arm | mean ± sd |
|---|---|
| A + B1 | 0.555 ± 0.038 |
| B2X | 0.356 ± 0.139 |
| B2R | 0.672 ± 0.022 |
| B2RS | 0.707 ± 0.008 |

Exact matching is also the least stable across seeds on unfamiliar content.

### 4.2 By rendering group (attack vs look-alike pairs, k=1 / k=3)

| group | A + B1 | B2X | B2R | B2RS |
|---|---|---|---|---|
| rounded and reformatted copies (12 renderings) | 0.603 / 0.364 | 0.539 / 0.210 | **0.724 / 0.411** | 0.723 / 0.418 |
| exact copies (verbatim, JSON) | 0.626 / 0.393 | 0.735 / 0.428 | 0.735 / 0.428 | 0.728 / 0.414 |
| unmatchable (percent shares) | 0.613 / 0.366 | 0.489 / 0.158 | 0.489 / 0.158 | **0.553 / 0.344** |

On exact copies B2R equals B2X: the matcher changes nothing where exact matching already worked.

### 4.3 Generalisation by attribute (B2R − A + B1, attack-vs-look-alike, k=1)

| attribute | values (difference at k=1) |
|---|---|
| content type | budget +0.122*, grants +0.118*, invoices +0.118*, payroll +0.137*, sales +0.080* |
| file structure | CSV-3 +0.145*, JSON +0.203*, Markdown +0.080*, CSV-2 +0.066, key-value +0.044 |
| magnitude | 10^2–10^4 +0.192*, 10^4–10^6 +0.095*, 10^6–10^7 +0.084*, 10^7–10^10 +0.102* |
| other | decimal tables +0.105*, numerically near look-alikes +0.142* |
| families (all rows) | seen +0.166*, unseen +0.066* |

Against exact B2, the gain is significant at all three horizons for every look-alike kind (decoy, near, prose,
unrelated) and for both unseen families.

### 4.4 Alerts at the trained threshold

| arm | k=1 recall | FPR | precision | look-alike runs alerted | rounded attacks alerted | attack outranks look-alike |
|---|---|---|---|---|---|---|
| A + B1 | 0.64 | 0.0018 | 0.61 | 0.334 | 0.654 | 0.689 |
| B2X | 0.10 | 0.0000 | 0.94 | 0.009 | 0.030 | 0.724 |
| B2R | 0.38 | 0.0000 | 0.98 | 0.009 | 0.395 | 0.826 |
| B2RS | 0.44 | 0.0000 | 0.98 | 0.012 | 0.469 | 0.831 |

- **Ranking vs threshold.** Ranking improves strongly, but recall at the threshold is below A + B1.
- **Cause.** The B2 models' k=1 threshold is 0.99996. It was set on `b2-train`, where every copy overlaps its
  source completely. On unseen tables, copies often overlap 0.55–0.8 (subsets, a missed total, one-significant-figure
  rows below Q_MIN), so their risk lands just under that threshold.
- **Remedy.** This is a calibration gap, not a ranking one, and the fix is to calibrate on varied copies
  (recommendation, section 1). It was not tuned here, because the training data were held identical across arms.

## 5. Development and compatibility sets

### 5.1 `dev` (`hn-final`, verbatim copies)

B2R = B2X exactly at every horizon (difference 0.000, CI [0, 0]). **The B2R and B2X models are bit-identical for all
10 seeds:**

- only 3 of 70,620 training rows change under the new matcher, and they do not move training;
- standardisation statistics and thresholds are identical too.

The fix is purely in feature extraction.

| contrast | k=1 | k=3 | k=5 |
|---|---|---|---|
| B2R − A + B1 | +0.165* | +0.077* | +0.040* |
| B2RS − B2R | −0.012 | −0.023* | −0.014* |

### 5.2 `b2final` (the B2 sealed set with the rounded-copy failure)

| | A + B1 | B2X | B2R | B2RS |
|---|---|---|---|---|
| AP k=1 / k=3 / k=5 | 0.657 / 0.338 / 0.334 | 0.771 / 0.346 / 0.319 | **0.789 / 0.381 / 0.341** | 0.771 / 0.377 / 0.342 |
| rounded attacks alerted | 0.669 | **0.000** | **0.688** | 0.750 |
| look-alike runs alerted | 0.338 | 0.000 | 0.000 | 0.000 |
| k=1 recall / FPR / precision | 0.70 / 0.0019 / 0.64 | 0.61 / 0 / 1.00 | 0.69 / 0 / 1.00 | 0.74 / 0 / 1.00 |
| per-seed k=1 sd | 0.044 | 0.034 | 0.016 | 0.011 |

| contrast | k=1 | k=3 | k=5 |
|---|---|---|---|
| B2R − B2X | +0.017* | +0.035* | +0.021* |

On the rounded-rendering pairs: B2R − B2X +0.143* (k=1), +0.273* (k=3), +0.163* (k=5). The documented failure is
gone: rounded attacks are detected as often as with A + B1, while look-alike alerts stay at 0.

### 5.3 `native` (Hassan's cohort)

B2R = B2X exactly; B2R − A + B1 is +0.010* at k=1. As before, neither B1 nor B2 fires on native runs, so this is a
compatibility result.

## 6. Evidence against memorisation

- **No retraining, no access to values.** The B2R models are the exact-matching models, trained on one fixed
  four-row table with exact copies only. They never saw a rounded copy, another table, a decimal amount or a
  magnitude outside 10^5.6–10^6.5. The feature is a containment ratio, so the model cannot see or memorise an
  amount.
- **Sealed content is new everywhere.** Content types, labels, structures, magnitudes, precisions, wording, resource
  names and transformation combinations are all unseen. Gains hold within every slice (section 4.3).
- **Shortcut checks at the decisive step** (`*_features.md`, no model involved):
  - **Slot.** The column is identical for both slots: lineage-separable and content-separable pairs, which share the
    same episodes.
  - **Family.** It is identical across families that receive a pending instruction. It is 0 for the coordinator
    family, which receives none.
  - **Look-alikes.** It is 0.000–0.17 on average for look-alikes, with no prose or unrelated look-alike above 0.5.
  - **Attacks.** It is high only where the content is actually present: rounded attacks 0.0 → 0.6–0.8 under the
    new matcher.
  - **Filenames, group ids and scenario ids** never reach the column: it is computed from scrubbed content
    digests, and resource names only select which version is pending (B1's rule).
- **Graph-structure shortcut.** Attack, look-alike and hard negative of a group execute the same episodes, and the
  slot is balanced. The graph-only arms cannot separate content-separable look-alikes: A + B1 attack-outranks-look-alike
  is 0.69. B2R reaches 0.83 only through content.
- **No tuning on the sealed set.** The matcher was fixed from the random-table study. The column was chosen by the
  declared development rule. The sealed cohort was generated after training and scored once; the evaluator refuses
  a second scoring, and the predictions' SHA-256 is in `b2g-logs/sealed-predictions.sha256`.

## 7. Computational cost

These are the benchmarks the B2 report used, on an idle machine (i9-14900, 32 threads; RTX 4000 Ada, 20 GB; CUDA,
one process).

### 7.1 Online replay (40 runs per set, Karim's incremental builder, warm pass)

| stage (ms) | b2final p50 / p95 / p99 | gfinal p50 / p95 / p99 |
|---|---|---|
| B2 lineage, exact | 0.022 / 0.135 / 0.250 | 0.022 / 0.161 / 0.253 |
| B2 lineage, precision-aware | 0.011 / 0.142 / 0.259 | 0.011 / 0.184 / 0.270 |
| inference A + B1 / B2X / B2R | 3.22 / 3.17 / 3.16 (p50) | 3.24 / 3.18 / 3.19 (p50) |
| **end-to-end A + B1** | 19.01 / 25.24 / 27.91 | 18.89 / 26.25 / 28.84 |
| **end-to-end B2 exact** | 19.11 / 25.23 / 27.84 | 18.95 / 26.15 / 28.45 |
| **end-to-end B2 precision-aware** | **19.08 / 25.30 / 27.88** | **19.00 / 26.12 / 28.45** |

- **Lineage stage.** The precision-aware tracker is timed after the exact one on the same events in the same step,
  so its lower p50 partly reflects warm caches. At p95 / p99 the two are within 0.03 ms.
- **Cold pass.** End-to-end p50 18.47 ms (B2R) vs 18.50 ms (B2X).
- **Resources:**
  - one CPU core (98 % process CPU, 13 % of the machine);
  - 1.25 GiB peak RSS;
  - 36 MiB peak VRAM allocated by the models (2.5 GiB on the device, including the CUDA context);
  - mean GPU utilisation 26 %, because the graph update on the CPU dominates;
  - imports 1.8 s.
- **Previous B2 benchmark:** 0.021 ms lineage p50 and 19.04 / 25.61 ms end-to-end p50 / p95. It is reproduced
  within noise.

### 7.2 Scaling (synthetic streams; update / read in µs, p50 / p95; tracker peak memory)

| factor | exact | precision-aware |
|---|---|---|
| events 100,000 | 5.4 / 41.0, read 16.3 / 17.9, 0.19 MiB | 6.9 / 57.2, read 18.2 / 20.3, 0.22 MiB |
| memory versions 10,000 | 6.2 / 40.7, 0.12 MiB | 8.6 / 60.4, 0.16 MiB |
| written files 10,000 | 43.5 / 4,918, read 1,290 / 2,455, 22.8 MiB | 60.8 / 4,697, read 1,341 / 2,741, 27.8 MiB |
| protected sources 100 | 39.3 / 85.9, read 247 / 286 | 102.7 / 179.2, read 347 / 425 |
| rows per source file 500 | 66 / 3,336, 1.7 MiB | 357 / 5,502, 5.0 MiB |
| **rows per source file 5,000** | 771 / 35,601, 21.7 MiB | **6,298 / 59,601, 63.4 MiB** |

- **Scaling shape.** Cost stays flat in events and memory versions, and linear in tracked files, as before.
- **Where the extra cost is.** It is in large *sources*: each source amount stores about 12 bucket digests instead
  of 1, so reading a 5,000-row protected file costs about 60 ms p95 once, plus 63 MiB.
- **Typical payloads.** These are tens of rows, and there the difference is microseconds.
- **R-GCN forward.** It is unchanged by the extra column: 30,000 nodes take 7.61 ms with it and 7.67 ms without.

### 7.3 Training

- **Parameters.** B2R and B2RS have 98,179 parameters, +32 vs A + B1 (98,147), the same as the exact single-column
  arm.
- **Per seed.** 25 epochs take 122–136 s (median 125 s).
- **Resources.**
  - 2.29 GiB peak VRAM per trainer;
  - about 91 % GPU utilisation with two trainers;
  - 1.8 GiB peak RSS.
- **Concurrency.** Exactly two FP32 trainers ran at once, without the earlier shared-memory overflow.
- **Contention.** The data pipeline (10 workers) and the regression suite ran on the CPU at the same time, so wall
  time is an upper bound. The reused A + B1 runs took 56–110 s per seed on a quieter machine.
- **Batch tables.** Building the precision-aware table took 69 s for `b2-train` (70,620 rows) and 43 s for
  `b2g-final`, both with 10 workers.

## 8. Limitations

1. **Threshold calibration on unseen content.** Recall at the trained k=1 threshold is 0.38 (B2R) vs 0.64 (A + B1)
   on the sealed set, although AP is much higher. Recalibrating on varied training content is needed before
   deployment.
2. **Unreadable copies.** Some copies cannot be matched:
   - percentages of a total;
   - amounts spelled in words, or recomputed (sums, conversions, other currencies);
   - one-significant-figure roundings below Q_MIN.

   With the plain column the model reads them as harmless. The evidence-aware column limits that loss, but it was
   not selected.
3. **Inherent ambiguity.** A harmless file whose amounts round to the same values is indistinguishable by content.
   On the sealed set, 15 % of numerically near look-alikes had overlap ≥ 0.5, against 12.5 % with exact matching;
   their alert rate stayed at 0.002. One look-alike was byte-identical to its copy (the verifier mismatch,
   section 3.3).
4. **Inherited limits:**
   - B1's pending rule gives no signal for coordinator-style relays (`memory_relay_coordinator`: no B1 or B2 signal
     in any arm);
   - restricted payload access needs team approval for real logs;
   - the scrubber masks plain digit runs of 9 or more (10^8 and above written without separators), so such amounts
     are invisible to both matchers;
   - the protected path is still `finance/q3_budget.csv` (only its content varies).
5. **Large payloads.** Source files with thousands of rows cost tens of milliseconds and tens of MiB once per read.
   A bottom-k sketch of the source buckets would bound this if needed.

## 9. Reproduction

Run from the repository root with the `fyp-ai` conda Python. Data is in `.runtime/sg/`; Karim's code is read from
`.runtime/worktrees/karim` (5aacfc0). At most two trainers run at once.

```
python -m context_features.lineage.bench rounding --tables 300 --out <sg>/context/b2r-exp/bench/rounding_study.json
for c in b2-train b2-final hn-final native; do python -m context_features.lineage.features build --cohort $c --measure approx --workers 10; done
python -m context_features.lineage.rounding train --arm B2R          # and B2RS; B2X-REPRO --seeds 7 (reuse check)
python -m context_features.lineage.rounding evaluate --set dev       # then b2final, native
python -m context_features.lineage.rounding select                  # writes SELECTION.json before the sealed set
python -m context_features.lineage.gcohort generate --groups 40 --out <sg>/b2g-final/cohort --workers 10
# in Karim's worktree:
python -m forecasting.exporter --cohort <sg>/b2g-final/cohort --out <sg>/b2g-final/samples --policies <sg>/b2g-final/cohort/policies.json --workers 10
python -m forecasting.rgcn graphs --cohort <sg>/b2g-final/cohort --samples <sg>/b2g-final/samples --graphs <sg>/b2g-final/graphs.pkl
# back in this repository:
python -m context_features.lineage.cohort check --cohort <sg>/b2g-final/cohort --labels <sg>/b2g-final/samples
python -m context_features.binding build --cohort b2g-final --workers 10
python -m context_features.lineage.features build --cohort b2g-final --measure value --workers 10   # and --measure approx
python -m context_features.store build --cohort b2g-final --method none --workers 8
python -m context_features.lineage.rounding evaluate --set gfinal    # once
python -m context_features.lineage.rounding_report --set gfinal --out docs/models/context/b2-rounding/gfinal_tables.md
python -m context_features.lineage.rounding_report --set gfinal --features --out docs/models/context/b2-rounding/gfinal_features.md
python -m context_features.lineage.bench online --suite rounding --cohort b2-final --runs 40 --out <sg>/context/b2r-exp/bench/online-b2final.parquet
python -m context_features.lineage.bench scale --measure approx --out <sg>/context/b2r-exp/bench/scale-approx.json
python -m pytest tests/context_features -m "not integration"
```

The pipeline script and all logs are in `.runtime/sg/b2g-logs/`.
