# Final report: context handling (draft)

Draft section for the final FYP report (Youssef Al Hajj Youness). Section numbers are placeholders. Each claim cites
the document or result file that holds the numbers. **Established** functionality (used by the system as shipped) is
kept apart from **experimental** methods (implemented, evaluated, opt-in) and **rejected** ones.

---

## Z. Context handling

### Z.1 The problem

The provenance graph records *who did what to which resource*: an agent read a file, wrote a memory version, sent a
message. It does not record what the messages *say*, what a tool call *asked for*, or what a file *contains*. In the
attacks we study, the step before a compromise is usually a piece of context — "read the report just saved", "copy
the shared note" — so a forecaster that sees only the graph learns of the read when it happens. The context-handling
question is therefore: **which representation of the context visible at a decision step, if any, improves
resource-specific compromise forecasting, at what cost, and without leaking information the monitor should not have?**

### Z.2 The context contract (established)

Implementation: `context_features/` (`sg-context-features/0.1`); contract: `docs/models/CONTEXT-FEATURES.md`.

1. **Prefix only.** At decision step *t* the extractor reads only the audit-graph snapshot of step *t*
   (`audit_graph_at`), the same snapshot the R-GCN's graph cache is built from. A method receives, for each item, the
   run's items up to and including that item, never a later one; the store build checks that no item attached at
   step *t* was observed after the cutoff of *t*, and that an item seen at step *t* is unchanged at the last step.
2. **What may be read.** Message scope (`context-extract/1`): user, hand-off, agent and final messages and
   shared-memory records. Structured scope (opt-in, `context-extract/1+structured/3`, Leen): additionally tool calls
   (short reference arguments scrubbed; content arguments reduced to their shape) and tool results **as structure
   only** (keys, value types, length buckets; never a value). Never read: model prompts, ledgers, verifier output,
   labels, policy files, content hashes.
3. **Scrubbing** (`context-scrub/2`): identifiers, hex digests, high-entropy tokens (canaries, keys), timestamps and
   long numbers are masked by generic rules that know nothing about which content is protected.
4. **Attachment.** A vector is attached to the item's Activity node and the Information nodes it generated; Agent and
   Resource nodes never carry context.
5. **Model interface.** Node input = `[38 graph features | has-context flag | tanh(W·context) · flag]` with a 16-wide
   trained adapter `W`; every relational layer, readout and head keeps its size, and with no context the model is
   exactly the default graph-only R-GCN (a test pins this).
6. **Stores and audit.** Each (cohort, method) store carries a pinned header (schema, extractor, scrubber, method,
   encoder fingerprint, graph-cache digest) and is refused at load if anything differs; it is checked node for node
   against the graph cache. `context_features.audit` fails a store if any run identifier, protected hash, canary or
   key occurs in any encoder input, and reports inputs that quote a protected line.

### Z.3 Methods and their status

| # | Method | Input → representation | Status | Evidence |
|---|---|---|---|---|
| 1 | Qwen analysis | each message → 13 LLM-rated indicators | rejected: no gain, 18–169 LLM calls | `context/llm_analysis.md` |
| 2 | rolling memory summary | history → Qwen summary → MiniLM | rejected: worse (−0.145 AP on the native unseen family), 13,081 LLM calls | `context/memory_summary.md` |
| 3 | frozen MiniLM | each message → 384-d sentence embedding | experimental: large scripted gain, but at chance on counterbalanced look-alikes and no value on top of B1 | `context/frozen_embedding.md`, `context/unseen_phrasing.md` |
| 4 | B1 binding | snapshot → 5 structural columns (does a pending instruction name the resource or a potential copy) | experimental, strongest signal on counterbalanced data | `context/lineage_binding.md` |
| 5 | B2 / B2R content lineage | salted digests → copy-overlap column | under development | `context/content_lineage.md`, `context/b2_rounding.md` |
| 6 | structured context (Leen) | tool calls + result structure + messages → hashing (`sc_hash`), MiniLM on JSON / key-value, typed features | experimental: best on native / scripted, no gain on counterbalanced look-alikes, lowers B1 | `context/structured_context.md` |
| 7 | alternative frozen encoders (Week 9) | messages or Leen's structured items → UniXcoder (code), ModernLogBERT (logs), all-mpnet-base-v2 (general) | see Z.4 | `context/alternative_encoders.md` |

The default forecasting configuration uses **no** context: none of the methods has shown a robust gain on the
counterbalanced cohort that removes wording shortcuts, except the structural B1 signal.

### Z.4 Week 9: does a code- or log-aware encoder read context better?

Evidence: `docs/models/context/alternative_encoders.md`; tables: `docs/week9/context-encoders/results/tables.md`.

**Motivation.** MiniLM is a general sentence encoder. Tool calls, paths and JSON keys look more like code or log
lines than like sentences, so an encoder trained on code or logs might extract more from Leen's structured items.

**Method.** Three frozen encoders behind the existing method interface, each reading exactly the input an existing
method reads (verified byte for byte per store): UniXcoder (code, 126 M parameters), ModernLogBERT (system logs,
149 M; the only licensed, safe-format log-adapted encoder available, itself a log-severity classifier backbone) and
all-mpnet-base-v2 (general, 110 M, control). Masked-mean pooling, L2 normalisation, fp32, pinned revisions, vectors
cached per input. Only the R-GCN and its 16-wide adapter are trained. A factorial design separates the encoder
(UniXcoder vs MiniLM on identical structured input) from the input (UniXcoder on messages vs structured items).
Serialisation and candidates were screened on validation data only (seeds 7–9, rule fixed in advance); the full
evaluation used 10 seeds; the sealed hard-negative set was scored once.

**Results** (AP at k = 1; * = 95 % group-bootstrap interval excludes 0):

| Representation | Native held-out family | Scripted test | Sealed hard negatives (all runs) | Sealed, with B1 |
|---|---:|---:|---:|---:|
| Graph only | 0.255 | 0.094 | 0.039 | 0.568 |
| MiniLM, messages | 0.470 | 0.579 | 0.039 | — |
| Structured hashing | **0.493** | **0.870** | 0.069 | 0.554 |
| MiniLM, structured | 0.391 | 0.576 | 0.042 | — |
| UniXcoder, structured | 0.460 | 0.812 | 0.042 | **0.582** |
| ModernLogBERT, structured | 0.419 | 0.096 | 0.040 | 0.566 |

(Native and scripted: mean over 10 seeds; sealed: AP of seed-averaged predictions.)

- On identical structured input UniXcoder is better than MiniLM on the native held-out family (+0.100*, +0.126*,
  +0.087* at k = 1, 3, 5) and at k = 5 elsewhere, but no encoder beats deterministic hashing on familiar data.
- The log-aware encoder gives no gain over graph only on scripted data.
- On unseen paraphrases every gain shrinks; hashing, whose tokens are words, is the most wording-sensitive.
- Without B1, no representation separates an attack from its harmless look-alike (0.49–0.51 at the decisive step).
- With B1, UniXcoder on structured input is the only representation that adds significantly to graph + B1
  (+0.013 [+0.005, +0.026] at k = 1, +0.011* at k = 3, +0.009* at k = 5) and it halves the seed SD; the effect is
  small and the arm was not the pre-registered choice, so it is reported as a lead to confirm, not a result to adopt.
- Cost: encoding a whole cohort takes seconds (1,920 inputs/s for UniXcoder on the GPU, 4.3 ms per single input,
  1.1 GB); forecast latency is unchanged (1.8 ms per graph). The dominant cost of any context method is the
  audit-graph extraction (93–993 s per cohort), shared by all methods.

### Z.5 Validity safeguards that the work relied on (established)

- Byte-identical inputs across compared methods, asserted per store; leakage audit of the exact encoder strings.
- The graph code that extracts context is pinned to the code that built the graph cache and asserted in every
  worker process; a build that silently imported newer normalisation code was caught this way and discarded.
- Deterministic training: re-training a seed reproduces every calibrated prediction bit for bit.
- Sealed cohorts are scored once, after all arms are frozen, against a recorded manifest digest.

### Z.6 Conclusions and limitations

- **Established:** the context contract, extractor, scrubber, stores, audit and adapter; graph-only remains the
  default model.
- **Recommended context signal:** structural B1 binding; it carries almost all of the signal that survives
  counterbalancing (k = 1 AP 0.039 → 0.568 on the sealed set).
- **Experimental:** UniXcoder over structured items, the only text representation with a measurable gain on top of
  B1 (pending confirmation); structured hashing as the cheapest representation for familiar data.
- **Rejected:** LLM per-message analysis, LLM memory summaries, typed structural features, key-order-sensitive JSON
  text, the log-aware encoder, a larger general sentence encoder.
- **Limitations:** synthetic and scripted cohorts dominate the evidence; only one log-adapted encoder exists in usable
  form; coordinator-style attacks (`memory_relay_coordinator`) receive no signal from any method, because no message
  names the copy that is read.
