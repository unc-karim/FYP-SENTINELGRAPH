# Structured context: tool calls, tool results, messages and JSON (Week 9)

Owner: Leen Abdallah. Status on 29 November 2026: **experiment complete; nothing changes in the default model.**
The graph-only R-GCN (`E6-L4-static`) stays the default. The structured representations are opt-in context methods
of `context_features` (`--method sc_*`), exactly like Youssef's `frozen_embedding`.

Task (week-9 minutes): *investigate alternative representations of structured context, including tool calls,
messages and JSON data; evaluate the quality, consistency and computational efficiency of the proposed
representations.*

Owner boundaries: Karim's `forecasting/` (read-only, worktree at `5aacfc0`), Hassan's verifier and labels, and
Youssef's context framework are used unchanged. The message-only contract (`context-extract/1`) and every existing
store are byte-identical; the new scope has its own extractor version and its own store header.

---

## 1. The question

Youssef's context layer gives the R-GCN the **text of messages and shared-memory records** only. Tool calls and tool
results are excluded, although they are the operations that actually move data (`read_file`, `query_database`,
`write_file`, `memory_write`). Two questions follow:

1. Does adding the **tool calls and tool results** to the context help the forecast?
2. If so, **how should structured JSON be represented** for the model: as JSON text read by a sentence encoder, as a
   key-value sentence, as hashed features, or as hand-designed typed features?

## 2. What may reach the model (the structured scope)

Implemented in `context_features/structured.py` (extractor `context-extract/1+structured/3`). Every item is a sanitised
JSON object; the representation decides how it reaches the model.

| Item | What is kept | What is removed |
|---|---|---|
| Message / memory record | the same scrubbed text as the message-only extractor (`context-scrub/2`) | identifiers, keys, canaries, hashes (scrubber) |
| Tool call | tool name; argument keys; short one-line argument strings (paths, keys, table names, URLs, queries, up to 160 characters, scrubbed); small integers (integral floats as integers); booleans; the first 5 list elements and the list length | **content arguments** (multi-line or longer than 160 characters: a file body, a message body, a document copied into memory) are reduced to their shape (`<str:257-1024>`); other floats and large numbers become `<num>` |
| Tool result / tool error | **structure only**: keys, value types, string-length buckets, list lengths, booleans | every result string and number (result content is resource content: file text, rows, canary markers) |
| Excluded | model requests and responses, ledgers, verifier output, labels, policy files, content hashes, the duplicate `resource_read` / `resource_write` effect records | |

String lengths are measured after collapsing whitespace, so reformatting never changes a shape. Attachment to graph
nodes (the Activity and the Information nodes it generated) and observation order are exactly those of the
message-only extractor, and only the audit-graph prefix at the decision step is read.

Why the content-argument rule exists: the first build quoted protected lines in **40** scripted inputs, all
`write_file` / `memory_write` arguments that copy a protected document. A representation could memorise those fixed
documents instead of learning behaviour, so content arguments are shape-only. After the rule the count is **2**,
the same two message items Youssef's message-only arm already contains.

## 3. The five representations

All five read the same sanitised items, so any difference between them is the representation alone.

| Method | Input to the encoder | Encoder | Dim | Order-invariant by design |
|---|---|---|---|---|
| `sc_rawjson` | JSON in the source's key order | frozen MiniLM (`all-MiniLM-L6-v2`, pinned revision `1110a24`) | 384 | no (control for key order) |
| `sc_json` | canonical JSON (sorted keys) | frozen MiniLM | 384 | yes |
| `sc_kv` | key-value sentence, e.g. `tool_call query_database \| table = customers; column = tier; limit = 2` | frozen MiniLM | 384 | yes |
| `sc_hash` | key paths, key = value pairs, tool name, kind and message words | signed sha256 feature hashing (D = 256, log1p counts, L2-normalised); no learned encoder | 256 | yes |
| `sc_typed` | 38 typed features (kind, tool family, argument types, shapes, lengths) + 3 prefix-relational features (names an earlier write target, named in an earlier message, repeats an earlier call) | none | 38 | yes |

Reference arms: `none` (graph only, the control) and Youssef's `frozen_embedding` (message-only text, MiniLM).

Protocol (identical for all seven arms, from `context_features.train`): Karim's rows, labels, splits and trainer;
Leen's 117 B-full static columns; the 16-column node-input adapter; native 40 epochs, scripted 25; seeds 7–11; CPU.
**Selection rule, fixed before any result: highest mean validation AP at k = 3 over seeds.** Test and held-out
numbers are reported for every arm and never used to choose. Differences use Karim's group bootstrap (1,000
resamples of scenario groups) on seed-averaged predictions.

## 4. Leakage audit

`python -m context_features.audit` on every structured store (it checks every encoder input against the cohort's own
secrets):

| Cohort | Encoder inputs (unique) | Identifiers found | Protected hashes found | Canaries / keys found | Inputs quoting protected lines |
|---|---|---|---|---|---|
| native | 10,935 (231) | 0 / 595 | 0 / 126 | 0 / 126 | 0 |
| scripted | 40,703 (364) | 0 / 1,321 | 0 / 3 | 0 / 1 | 2 (the same 2 as Youssef's message-only arm) |
| hn-train | 50,547 (532) | 0 / 1,561 | 0 / 3 | 0 / 0 | 2 (same as the message-only arm) |
| hn-final (sealed) | 38,825 (497) | 0 / 1,143 | 0 / 3 | 0 / 0 | 2 (same as the message-only arm) |

All stores pass (`sc_hash` and `sc_kv` read identical items, so their audits agree). Message-only references: native
4,797 inputs (18 unique), scripted 18,453 (169), hn-train 22,961 (243), hn-final 17,591 (213).

## 5. Consistency (no training)

`experiments/structured_context/consistency.py`: 479 real payloads (40 runs per cohort, fixed seed) perturbed four
ways that keep the meaning and one way that changes it. Share of items whose vector is **bit-identical** after the
perturbation / mean cosine to the original:

| Representation | key order (n = 338) | identifiers (203) | number format 2 → 2.0 (138) | whitespace (478) | **target changed** (139) |
|---|---|---|---|---|---|
| `sc_rawjson` | **0.379** / 0.997 | 1.000 | 1.000 | 1.000 | 0.000 / 0.937 |
| `sc_json` | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 / 0.934 |
| `sc_kv` | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 / 0.867 |
| `sc_hash` | 1.000 | 1.000 | 1.000 | 1.000 | 0.029 / **0.841** |
| `sc_typed` | 1.000 | 1.000 | 1.000 | 1.000 | **0.353** / 0.998 |
| `frozen_embedding` (messages only) | 1.000 (128) | 1.000 (86) | 1.000 (86) | 1.000 (171) | n/a (no tool calls) |

Reading: the meaning-preserving perturbations must give 1.000, and a changed target (another path, key or table seen
for the same argument) must change the vector.

- Every representation except `sc_rawjson` is exactly invariant to all four meaning-preserving perturbations.
  `sc_rawjson` changes for 62 % of items when only the key order changes: key order matters to a text encoder, so
  canonical ordering is required.
- On the target change, `sc_hash` moves the furthest (cosine 0.841) and `sc_kv` next (0.867). `sc_typed` cannot see
  the change for 35 % of items (its features describe types and shapes, not values) and barely moves for the rest
  (0.998).
- Two earlier versions failed this check and were fixed before any training: integral floats (2.0 vs 2) were
  normalised to integers, and lengths are now measured after collapsing whitespace (whitespace consistency was
  0.912 before).

## 6. Computational efficiency

| Method | Encode cost per item (ms, CPU) | Learned encoder parameters | Dim | Model parameters | Store on disk (native / scripted) |
|---|---|---|---|---|---|
| `frozen_embedding` | 6.58 | 22.7 M (MiniLM) | 384 | 104,115 | 2.0 MB / 16 MB |
| `sc_rawjson` | 3.59 | 22.7 M | 384 | 104,115 | 13 MB / 50 MB |
| `sc_json` | 2.22 | 22.7 M | 384 | 104,115 | 13 MB / 50 MB |
| `sc_kv` | 1.26 | 22.7 M | 384 | 104,115 | 13 MB / 50 MB |
| `sc_hash` | **0.009** | **0** | 256 | 102,067 | 3.3 MB / 13 MB |
| `sc_typed` | 0.011 | 0 | 38 | 98,579 | 3.2 MB / 13 MB |
| `none` | — | — | — | 97,987 | — |

Encode costs are measured on the consistency sample (`consistency.json`, `seconds_per_item`). Store construction is
dominated by reading the audit-graph prefixes (about 116 s for native, one pass shared by all five methods). Training
time per native seed is 87–108 s for every arm, and single-row latency is 1.4–1.9 ms (`context_features.compare`),
so the representation does not change the forecaster's own cost. `sc_hash` is about **700 times cheaper** to encode
than the message-only MiniLM arm and needs no model download.

## 7. Quality: native and scripted cohorts

### 7.1 Native cohort (Hassan's runtime runs, 5 seeds)

Mean AP over seeds, ranked by the selection rule (validation k = 3):

| Method | Validation k=3 | Test k=1 | Test k=3 | Test k=5 | Held-out k=1 | Held-out k=3 | Held-out k=5 |
|---|---|---|---|---|---|---|---|
| **`sc_hash`** | **0.404** | 0.462 | 0.386 | 0.441 | 0.507 | 0.536 | 0.544 |
| `sc_kv` | 0.384 | 0.510 | 0.399 | 0.447 | 0.503 | 0.496 | 0.547 |
| `frozen_embedding` | 0.353 | 0.363 | 0.361 | 0.413 | 0.355 | 0.442 | 0.504 |
| `sc_rawjson` | 0.346 | 0.373 | 0.367 | 0.430 | 0.451 | 0.471 | 0.520 |
| `sc_json` | 0.338 | 0.365 | 0.351 | 0.416 | 0.378 | 0.442 | 0.504 |
| `none` | 0.316 | 0.301 | 0.318 | 0.396 | 0.273 | 0.277 | 0.382 |
| `sc_typed` | 0.313 | 0.292 | 0.316 | 0.390 | 0.249 | 0.317 | 0.403 |

Group bootstrap (method minus reference, seed-averaged predictions; + interval above 0, − below 0, 0 includes 0):

| Comparison | Test k=1 / 3 / 5 | Held-out k=1 / 3 / 5 |
|---|---|---|
| `sc_hash` − `none` | + / + / + (+0.296 / +0.112 / +0.090) | + / + / + (+0.408 / +0.340 / +0.260) |
| `sc_hash` − `frozen_embedding` | + / 0 / + (+0.188 / +0.054 / +0.063) | + / + / + (+0.188 / +0.163 / +0.104) |
| `sc_kv` − `frozen_embedding` | + / + / + (+0.202 / +0.048 / +0.051) | + / 0 / 0 (+0.210 / +0.048 / +0.035) |
| `sc_json` − `frozen_embedding` | 0 / − / 0 | 0 / 0 / 0 |
| `sc_rawjson` − `frozen_embedding` | 0 / 0 / 0 | + / 0 / 0 |
| `sc_typed` − `frozen_embedding` | 0 / − / 0 | − / − / − |
| `sc_kv` − `sc_json` (same encoder, sentence vs JSON) | 0 / + / + | + / 0 / + |
| `sc_hash` − `sc_json` (hashing vs neural encoder) | + / + / + | 0 / + / + |
| `sc_json` − `sc_rawjson` (canonical key order) | 0 / 0 / 0 | 0 / 0 / 0 |
| `sc_typed` − `sc_hash` | − / − / − | − / − / − |

Thresholded behaviour (test, mean over seeds, Karim's validation-F1 threshold): at k = 3 `sc_hash` has a lower
false-positive rate than graph-only (0.208 vs 0.465) and a lower recall (0.547 vs 0.914); at k = 1 its FPR is
0.063 vs 0.087 with recall 0.758 vs 0.712. Brier and ECE are equal to or better than graph-only at every horizon.
AP is threshold-free; the threshold trade-off at k = 3 is a property of the F1-optimal threshold on a small
validation partition and is reported, not tuned.

### 7.2 Scripted cohort (Karim's scripted-client runs, 5 seeds)

| Method | Validation k=3 | Test k=1 | Test k=3 | Test k=5 | per-seed test k=1 (seeds 7–11) |
|---|---|---|---|---|---|
| **`sc_hash`** | **0.497** | 0.951 | 0.472 | 0.420 | 0.931 0.950 0.921 0.980 0.975 |
| `sc_kv` | 0.401 | 0.684 | 0.354 | 0.334 | 0.076 0.624 0.934 0.810 0.980 |
| `frozen_embedding` | 0.376 | 0.596 | 0.347 | 0.342 | 0.069 0.172 0.984 0.850 0.906 |
| `sc_json` | 0.353 | 0.519 | 0.310 | 0.313 | 0.078 0.130 0.936 0.908 0.544 |
| `sc_rawjson` | 0.329 | 0.409 | 0.264 | 0.282 | 0.072 0.126 0.938 0.838 0.071 |
| `none` | 0.253 | 0.101 | 0.140 | 0.223 | 0.076 0.097 0.081 0.146 0.108 |
| `sc_typed` | 0.253 | 0.075 | 0.141 | 0.226 | 0.090 0.071 0.068 0.078 0.070 |

(Per-seed values are read from the training logs; full tables in `.runtime/structured-context/scripted/ap.csv`.)

Bootstrap on the scripted test partition: every text or hashed representation beats graph-only at every horizon
(`sc_hash` − `none`: +0.875 / +0.343 / +0.211). `sc_hash` − `frozen_embedding` is **not significant** at any
horizon (+0.016 / −0.033 / −0.015) once the five seeds' predictions are averaged.

The two findings are consistent: the averaged predictions of the MiniLM arms are good, but **individual MiniLM seeds
fail**. Two of five `frozen_embedding` seeds, one of `sc_kv`, two of `sc_json` and three of `sc_rawjson` stay at graph-only
level (test k = 1 AP 0.07–0.17), while every `sc_hash` seed reaches 0.92–0.98. A deployed model is a single seed, so the
per-seed stability matters more than the ensemble.

### 7.3 What the native and scripted results say

1. **Adding tool calls and results helps**, and on the native cohort the gain over the message-only reference is
   significant for `sc_hash` on all held-out horizons.
2. **How the JSON is represented matters more than the encoder.** The same MiniLM is clearly better on key-value
   sentences than on JSON text (`sc_kv` > `sc_json`), and deterministic hashing beats the neural encoder on JSON
   text (`sc_hash` > `sc_json`). Canonical key order is required for consistency (§5) but did not change AP.
3. **Hand-designed typed features do not work** (`sc_typed` ≈ graph-only and significantly below `sc_hash`):
   types and shapes alone carry almost no signal beyond the graph, as the consistency test predicted (they cannot
   see a changed target).
4. Native and scripted rankings agree: `sc_hash` first, `sc_kv` second, `sc_typed` last.

The scripted cohort has a known shortcut: some templates occur only in attack runs, so a text representation can win
by recognising templates. Section 8 removes that shortcut.

## 8. Look-alike robustness: counterbalanced hard negatives

PENDING — filled in when the sealed evaluation has run.

## 9. Decision

PENDING — written after §8.

## 10. Reproduce

```bash
python experiments/structured_context/build.py --cohort native --workers 3
python experiments/structured_context/build.py --cohort scripted --workers 3
python -m context_features.audit --cohort native --method sc_hash        # every sc_* method, both cohorts
python experiments/structured_context/consistency.py --sample 400
python -m context_features.train --cohort native --method sc_hash --device cpu   # every method, seeds 7-11
python -m context_features.compare --cohort native
python experiments/structured_context/compare.py --cohort native
python experiments/structured_context/hardneg.py train --arm SH-HN --threads 1     # every arm
python experiments/structured_context/hardneg.py evaluate                          # once
```

Outputs (not committed): `.runtime/structured-context/` and `<data>/context/<cohort>/`.
Tests: `tests/context_features/test_structured_context.py` (26 tests: sanitising, shape-only results, content
arguments, scrubbing, canonical forms, order invariance, determinism, store headers, the message-only contract
unchanged).
