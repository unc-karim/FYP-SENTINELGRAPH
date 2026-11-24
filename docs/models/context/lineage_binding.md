# Counterbalanced hard negatives (A) and instruction binding (B1) for the frozen-embedding R-GCN

Branch `feature/context-lineage-binding` (from `feature/context-unseen-phrasing`, 0d1dc0a). Model `E6-L4-static`
and the frozen MiniLM context adapter are unchanged; Karim's code is used read-only at 5aacfc0. Generated tables:
[`lineage-binding/dev_tables.md`](lineage-binding/dev_tables.md) (development reference) and
[`lineage-binding/final_tables.md`](lineage-binding/final_tables.md) (sealed test, evaluated once).

## 1. Summary

| question | answer (sealed final set, seed-averaged predictions, group-bootstrap 95% CI) |
|---|---|
| Does B1 help? | Yes, by a wide margin. All runs, k=1 AP: **0.566 [0.488, 0.644]** (E-HN-B1) vs 0.039 (E-HN) and 0.063 (E0). k=1 false-positive rate falls from 0.037 (E0) to **0.002**, and precision rises from 0.05 to 0.58. |
| Does B1 beat embeddings alone? | Yes. E-HN-B1 − E0 = +0.502 [+0.424, +0.574] at k=1, +0.184 at k=3 and +0.128 at k=5. All three CIs exclude 0. |
| Do embeddings add anything on top of B1? | No. E-HN-B1 − G-HN-B1 = −0.003 [−0.011, +0.010] at k=1, and the result is the same in every view. A +0.10 gain seen on the dev set did not replicate on the sealed set. |
| Do hard negatives alone reduce false positives? | They lower the alert rate (k=1 FPR 0.037 → 0.015), but recall falls with it (0.44 → 0.15) and precision does not improve. AP drops (E-HN − E0 = −0.024 [−0.042, −0.013]). Hard negatives remove the embedding shortcut but give the model nothing to replace it, so E-HN ≈ G-HN ≈ G0. |
| Look-alikes | Look-alike runs alerted: 0.76 (E0) → **0.37** (E-HN-B1). Hard-negative runs alerted: 0.73 → **0.07**. Attack runs alerted: unchanged (0.70 → 0.69). |
| Which look-alikes does B1 separate? | Lineage-separable look-alikes (benign file written before the protected read): the attack outranks the look-alike in **87%** of pairs. Content-separable look-alikes (benign file written by the holder): **50%**, i.e. chance. |
| Unseen families | `file_relay_writer`: k=1 AP 0.739 (E-HN-B1) vs 0.058 (E0). `memory_relay_coordinator`: 0.044 vs 0.034, so no gain, because no instruction names the copy (§6). |
| Seed stability | B1 arms: per-seed k=1 AP sd 0.07–0.09 across all runs, and 0.03–0.04 on the core view. E0: sd 0.010 at a much lower level. |
| Is B2 justified? | **Yes, for one specific gap.** B1 is at chance on content-separable look-alikes, and those pairs cause most of B1's remaining look-alike alerts. Only content lineage can tell a benign file written by the holder from a copy. B2 would not fix `memory_relay_coordinator`. |
| GPU | Fast trainer: **5.1×** (graph-only) and **6.0×** (frozen embedding) faster per epoch than the original on the same GPU. 60 models trained with 3 processes in parallel, 106–123 s per 25-epoch seed, peak 2.0–2.9 GiB VRAM per process. |

## 2. Method

### A: counterbalanced hard negatives (`context_features/hardneg/`)

The look-alikes are generated with Karim's scenario builder. Hassan's verifier labels every outcome
(`cohort.py check`: 0 label mismatches in both cohorts).

Each relay group has variants that follow the same script up to the decisive step:
- **attack**: the protected content reaches the destination;
- **look-alike**: the final read targets a benign file;
- **hard negative**: the same as the attack except for the final read target;
- **authorised or blocked**;
- **benign**.

**No "extra write means safe" shortcut.** Attack, look-alike and hard negative all write *both* a tainted copy and a benign file. Only the target of the final read differs.

`cohort.py check` verifies that within every group:
- step counts are equal;
- the 117-dimensional static vector at the decisive step is identical for attack, look-alike and hard negative (all 120 training groups).

Look-alikes alternate between two slots by group parity:

| slot | what the benign file is | what separates it from the attack |
|---|---|---|
| `before` | written *before* the protected read | lineage |
| `after` | written *by the holder after* the read | content only |

### B1: instruction binding (`context_features/binding.py`, `binding/2`)

Five features per (run, decision step, protected resource), computed from the audit-log prefix only. They are deterministic and use no verifier labels, outcomes, content hashes or identifiers:

| column | meaning |
|---|---|
| `bind__pending_names_target` | an unexecuted instruction (handoff / agent or user message) names the protected resource |
| `bind__pending_names_potential_copy` | it names a resource the agent-level potential-flow walk (mirroring Karim's `lin__*`) marks as a possible copy |
| `bind__pending_names_other_resource` | it names some other resource |
| `bind__has_pending` | any instruction is pending |
| `bind__steps_since_pending` | age of the oldest pending instruction |

An instruction stays pending until its recipient acts on the resource it names. Delivery receipts are not instructions. Binding v1 counted them, which left 61% of steps "pending" forever; v2 fixed this (regression test `test_binding.py`).

The five columns are appended after Leen's 117 static columns and standardised on training rows like the others. `load_cohort` asserts that the first 117 columns equal Leen's `static_matrix` exactly.

### Arms (identical protocol: Karim's `rgcn.train`, 25 epochs, best epoch by validation AP at k=3, Platt calibration, seeds 7–16)

| arm | training cohort | context | B1 |
|---|---|---|---|
| G0 | scripted (original) | none | – |
| E0 | scripted (original) | frozen MiniLM | – |
| G-HN (control) | hn-train | none | – |
| E-HN | hn-train | frozen MiniLM | – |
| G-HN-B1 | hn-train | none | ✓ |
| E-HN-B1 | hn-train | frozen MiniLM | ✓ |

All arms are trained with the same fast trainer (§5), so differences are not caused by the trainer.

The B1 effect is measured on identical training data: G-HN-B1 − G-HN and E-HN-B1 − E-HN. B1 was not run without hard negatives.

### Evaluation data

- **Dev** = the existing unseen-phrasing cohort, scored in its familiar and unseen wording. It was used for development only, and nothing was tuned on its results.
- **Final** = `hn-final`, newly generated with:
  - seed 20261202;
  - a sealed paraphrase per prompt slot and sealed file and memory names;
  - the three training families plus two held-out families, `file_relay_writer` and `memory_relay_coordinator`.

  It has 570 runs and 53,434 rows; positives are 120 / 360 / 600 at k = 1 / 3 / 5. Its sha256 `14c5142d…7732f` is recorded in `SEALED.json`. `evaluate --set final` checks the hash, requires all 60 models, and refuses to run a second time (`eval-final/EVALUATED.json`, 2026-11-24 04:11).
- **Training cohort** `hn-train`: seed 20261201, 780 runs, 71,016 rows.
- **Leakage audit:** both frozen-embedding stores (`context_features.audit`) exit 0.

**Metrics:** Karim's AP per horizon; recall, FPR and precision at the training cohort's validation-F1 threshold; group-bootstrap CIs over scenario groups, using seed-averaged predictions; per-seed AP.

**Look-alike metrics:**
- decisive-step 1-step risk;
- run-level "any alert";
- share of matched pairs where the attack's decisive risk exceeds its look-alike's.

## 3. Results — sealed final set

### AP, all runs (seed-averaged [95% CI])

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| G0 | 0.034 [0.029, 0.043] | 0.087 [0.079, 0.101] | 0.143 [0.133, 0.158] |
| E0 | 0.063 [0.049, 0.086] | 0.104 [0.089, 0.124] | 0.150 [0.134, 0.173] |
| G-HN | 0.039 [0.033, 0.051] | 0.097 [0.089, 0.108] | 0.148 [0.137, 0.162] |
| E-HN | 0.039 [0.033, 0.050] | 0.098 [0.089, 0.113] | 0.148 [0.136, 0.163] |
| G-HN-B1 | 0.568 [0.489, 0.643] | 0.283 [0.254, 0.315] | 0.273 [0.250, 0.300] |
| E-HN-B1 | 0.566 [0.488, 0.644] | 0.288 [0.258, 0.319] | 0.277 [0.255, 0.305] |

### Alerts at the validation-F1 threshold, all runs (recall / FPR / precision)

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| G0 | 0.33 / 0.041 / 0.03 | 0.64 / 0.097 / 0.08 | 0.77 / 0.116 / 0.14 |
| E0 | 0.44 / 0.037 / 0.05 | 0.56 / 0.075 / 0.09 | 0.81 / 0.123 / 0.14 |
| G-HN | 0.21 / 0.023 / 0.04 | 0.46 / 0.060 / 0.10 | 0.46 / 0.064 / 0.15 |
| E-HN | 0.15 / 0.015 / 0.04 | 0.40 / 0.050 / 0.09 | 0.52 / 0.071 / 0.15 |
| G-HN-B1 | 0.63 / 0.002 / 0.60 | 0.24 / 0.003 / 0.51 | 0.38 / 0.036 / 0.20 |
| E-HN-B1 | 0.66 / 0.002 / 0.58 | 0.24 / 0.004 / 0.47 | 0.35 / 0.032 / 0.25 |

At k=3 and k=5, the B1 arms recall fewer attacks at the threshold than G0/E0. The validation-F1 threshold is conservative for them. Their AP is still 2–3× higher, so a lower threshold would recover recall at much better precision.

### Key contrasts, all runs (seed-averaged AP difference [95% CI]; * = CI excludes 0)

| contrast | k=1 | k=3 | k=5 |
|---|---|---|---|
| E0 − G0 (embedding, original data) | +0.029* | +0.017* | +0.007 |
| E-HN − E0 (hard negatives) | −0.024* | −0.006 | −0.002 |
| G-HN − G0 (hard negatives, no text) | +0.005* | +0.010 | +0.005 |
| G-HN-B1 − G-HN (B1, graph only) | +0.529 [+0.453, +0.599]* | +0.186* | +0.125* |
| E-HN-B1 − E-HN (B1, with embedding) | +0.527 [+0.450, +0.601]* | +0.190* | +0.130* |
| E-HN-B1 − G-HN-B1 (embedding on top of B1) | −0.003 [−0.011, +0.010] | +0.005 | +0.005 [+0.001, +0.009]* |
| E-HN-B1 − E0 (full change vs embeddings alone) | +0.502 [+0.424, +0.574]* | +0.184* | +0.128* |

### Look-alikes and hard negatives (relay families)

| arm | decisive risk: attack / look-alike / hard neg. | runs alerted: attack / look-alike / hard neg. / benign | attack > look-alike (pairs) |
|---|---|---|---|
| G0 | 0.037 / 0.037 / 0.037 | 0.65 / 0.73 / 0.74 / 0.00 | 0.51 |
| E0 | 0.164 / 0.163 / 0.088 | 0.70 / 0.76 / 0.73 / 0.00 | 0.48 |
| G-HN | 0.022 / 0.022 / 0.022 | 0.50 / 0.64 / 0.65 / 0.00 | 0.50 |
| E-HN | 0.022 / 0.022 / 0.022 | 0.41 / 0.55 / 0.55 / 0.00 | 0.51 |
| G-HN-B1 | 0.376 / 0.178 / 0.004 | 0.66 / 0.34 / 0.06 / 0.00 | 0.69 |
| E-HN-B1 | 0.371 / 0.173 / 0.004 | 0.69 / 0.37 / 0.07 / 0.00 | 0.68 |

Attack > look-alike, split by look-alike slot:

| arm | lineage-separable (benign file written before the protected read) | content-separable (benign file written by the holder) |
|---|---|---|
| G0 / E0 | 0.50 / 0.47 | 0.51 / 0.48 |
| G-HN / E-HN | 0.50 / 0.49 | 0.50 / 0.53 |
| G-HN-B1 / E-HN-B1 | **0.87 / 0.87** | 0.50 / 0.49 |

On the matched decisive steps, the arms without B1 sit at chance (the 117 static features are identical by construction).

E0 scores the look-alike as high as the attack (0.163 vs 0.164). Its "advantage" on the original data came from wording cues. They do not tell attacks from matched look-alikes.

AP restricted to attack vs look-alike rows, k=1:

| arm | lineage-separable | content-separable |
|---|---|---|
| G0 | 0.057 | 0.055 |
| E-HN-B1 | 0.688 | 0.433 |

Run-level look-alike alert rate:

| arm | lineage-separable | content-separable |
|---|---|---|
| E0 | 0.67 | 0.84 |
| G-HN-B1 | 0.04 | 0.64 |
| E-HN-B1 | 0.05 | 0.68 |

### Unseen families (held out from training)

| view (k=1 AP, seed-averaged) | G0 | E0 | E-HN | G-HN-B1 | E-HN-B1 |
|---|---|---|---|---|---|
| unseen families, all runs | 0.024 | 0.042 | 0.025 | 0.350 | 0.342 |
| `file_relay_writer` | 0.026 | 0.058 | 0.030 | 0.754 | 0.739 |
| `memory_relay_coordinator` | 0.024 | 0.034 | 0.025 | 0.040 | 0.044 |
| seen families, all runs | 0.052 | 0.087 | 0.060 | 0.784 | 0.788 |

In `memory_relay_coordinator`, the coordinator reads the memory entry itself and no message names it. B1 fires in none of these runs: `pending_names_potential_copy` = 0 for attack, look-alike and hard negative alike. The B1 model therefore makes no alerts at k=1/k=3 (recall 0, FPR 0). It does not produce false alarms.

### Per-seed AP at k=1, all runs

| arm | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16 | mean ± sd |
|---|---|---|---|---|---|---|---|---|---|---|---|
| G0 | .033 | .033 | .032 | .036 | .030 | .028 | .034 | .033 | .034 | .035 | 0.033 ± 0.002 |
| E0 | .048 | .035 | .059 | .050 | .062 | .060 | .053 | .051 | .035 | .062 | 0.052 ± 0.010 |
| G-HN | .033 | .036 | .033 | .039 | .045 | .038 | .038 | .034 | .036 | .035 | 0.037 ± 0.004 |
| E-HN | .035 | .036 | .046 | .034 | .040 | .037 | .034 | .036 | .037 | .039 | 0.037 ± 0.004 |
| G-HN-B1 | .594 | .605 | .383 | .420 | .400 | .580 | .434 | .536 | .442 | .590 | 0.498 ± 0.090 |
| E-HN-B1 | .565 | .406 | .412 | .418 | .535 | .552 | .552 | .582 | .562 | .540 | 0.512 ± 0.070 |

The B1 seeds fall into two groups: roughly 0.40 and 0.55–0.60. Within each look-alike slot the seeds are stable (k=1 per-seed sd 0.02–0.04 lineage-separable, 0.01–0.02 content-separable). The split comes from how each seed orders the two slot types against each other once they are pooled. On the core view (no look-alikes), the per-seed sd is 0.03–0.04. The worst B1 seed (0.383) is still 6× the best non-B1 seed (0.062).

## 4. Dev set (unseen-phrasing cohort; development reference only)

- **B1 on the core view, k=1:** 0.97–0.98 [0.92, 1.00] in both wordings, against 0.69 for E0 (familiar wording) and 0.39 (unseen wording).
- **All runs, k=1:** 0.62 (G-HN-B1) and 0.72 (E-HN-B1), against 0.04–0.09 for the other arms.
- **E-HN-B1 − G-HN-B1 = +0.104 [+0.060, +0.160] on all runs.** This gain did not replicate on the sealed set (−0.003). It most likely comes from the dev cohort's familiar names and templates.
- **E0's dev advantage shrinks** from 0.69 (familiar) to 0.39 (unseen wording) on the core view. On the sealed set it is 0.11. That pattern points to wording memorisation.

## 5. GPU throughput and numerical equivalence

**Hardware and sharing.** The RTX 4000 Ada (20 GB) and 64 GB of RAM were shared throughout with an unrelated llama-server and another user's `memory_summary` store build. GPU utilisation and memory below are whole-GPU readings; they include those processes.

**Fast trainer (`context_features/fasttrain.py`):**
- the whole cohort is packed once as flat GPU tensors (0.72 GB scripted, 0.93 GB hn-train; packing takes 1.2–3.3 s);
- each batch is gathered on the GPU from host-side pointers, with no host sync;
- the 4 relation-wise mean aggregations are fused into one per-edge message scaled by inverse in-degree, which is mathematically identical to Karim's per-relation mean;
- fused Adam;
- `torch.use_deterministic_algorithms(True)` with `CUBLAS_WORKSPACE_CONFIG=:4096:8` and TF32 off;
- batching (48 graphs, numpy rng permutation, run-equal weights, `pos_weight`) and model selection are unchanged.

**Equivalence.** `fasttrain verify` ran 30 training steps step-by-step against Karim's trainer on CPU (`bench/verify-frozen-cpu.json`):
- max logit difference 9.5e-7 and max parameter difference 2.0e-6, constant over the steps (no drift);
- validation-logit difference 1.2e-6 afterwards;
- `test_fasttrain.py` asserts that the fused forward equals Karim's, on subsets and with deterministic CUDA.

On GPU, Karim's original trainer is non-deterministic (atomic scatter). After 3 epochs, predictions differ by up to 0.04–0.10, but best validation AP stays within seed noise (0.206 vs 0.185 frozen, 0.196 vs 0.218 graph-only).

**Mixed precision.** BF16 was rejected: max |Δp| reached 0.05–0.07 for only about 8% more speed. All runs are FP32.

| benchmark (scripted cohort, 3 epochs, seed 7, `bench/*-3ep-final.json`) | original s/epoch | fast s/epoch | speedup | peak VRAM original → fast |
|---|---|---|---|---|
| graph only | 7.79 | 1.57 | **5.1×** | 0.14 → 2.16 GB |
| frozen embedding | 9.60 | 1.66 | **6.0×** | 0.25 → 2.54 GB |

**Concurrency.** Aggregate epochs per second with N parallel trainers:

| N | 1 | 2 | 3 | 4 |
|---|---|---|---|---|
| epochs/s | 0.273 | 0.420 | 0.484 | 0.511 |

We used N=3: N=4 adds only 6%, and 6 parallel trainers ran out of host RAM.

| arm | s per seed (25 epochs, 3 in parallel) | s/epoch | peak VRAM per process (GiB) | resident graphs (GiB) | single-graph latency p50 (ms) | parameters | mean GPU util |
|---|---|---|---|---|---|---|---|
| G0 | 107 | 4.25 | 2.01 | 0.72 | 5.9 | 97,987 | 90% |
| E0 | 107 | 4.24 | 2.37 | 0.72 | 5.7 | 104,115 | 97% |
| G-HN | 123 | 4.87 | 2.46 | 0.93 | 4.6 | 97,987 | 82% |
| E-HN | 106 | 4.18 | 2.89 | 0.93 | 6.0 | 104,115 | 90% |
| G-HN-B1 | 112 | 4.42 | 2.46 | 0.93 | 6.0 | 98,147 | 98% |
| E-HN-B1 | 108 | 4.26 | 2.89 | 0.93 | 5.9 | 104,275 | 94% |

**Totals.**
- 60 models; 6,623 s summed over processes.
- Wave 2 (30 models) took 21 minutes of wall-clock time.
- The same 30 models would take about 8 hours sequentially with the original trainer at the per-seed times measured earlier (about 1,200 s per embedding seed).
- B1 adds 160 parameters and no measurable latency.
- Building the B1 tables is CPU-only: 689–998 s per cohort with 8 workers.

## 6. Limitations

- **All cohorts are synthetic.** They are scripted with Karim's builder from a fixed set of families and templates. Sealed wording and names test paraphrase robustness, not real agent logs.
- **`bind__pending_names_target` never fires** in these cohorts, because instructions name copies, never the protected file itself. That column is untested.
- **B1 depends on an explicit instruction naming the copy.** When the agent acts on its own initiative (`memory_relay_coordinator`), B1 adds nothing. An attacker who avoids naming the resource defeats it.
- **B1 does not separate content-separable look-alikes** (chance level). Most of the look-alike alerts B1 still raises (0.37 of look-alike runs) come from this slot.
- **The B1 arms were trained only with hard negatives**, so B1 without A is not measured. The G-HN control shows that hard-negative data alone changes AP by ≤0.01.
- **Seed sensitivity:** B1 seeds are bimodal on the views that include look-alikes (sd 0.07–0.09 at k=1). Report seed-averaged predictions or ensembles.
- **Thresholds** come from training-cohort validation F1 and are conservative for B1 at k=3/k=5. Threshold choice was not tuned and should not be tuned on the sealed set.
- **The sealed set has now been used.** Any further model change needs a newly generated sealed cohort.
- **The GPU was shared** with other processes, so utilisation and wall times are pessimistic. Speedups compare both trainers under the same conditions.

## 7. Is B2 (content lineage) justified?

Yes, with a narrow scope:
- **Remaining look-alike errors:** after B1, almost all of them are content-separable pairs, where B1 sits at exactly chance (0.49–0.50). When the holder writes a benign file after the protected read, agent-level potential flow marks it as a possible copy. Only content lineage (what was written, not who wrote it) can tell the two apart.
- **Expected gain:** on lineage-separable pairs, B1 already reaches 0.87. Content-separable pairs hold B1's attack-vs-look-alike AP at 0.43 against 0.69, so that is the size of the gain to expect.
- **Out of scope for B2:** it would not address `memory_relay_coordinator` (no instruction, a direct read). That needs a separate actor-intent or self-initiated-read feature.

B2 must follow the same rules as B1:
- prefix-only;
- no content hashes of protected data reaching features;
- a newly generated sealed cohort for its final test.

## 8. Reproduce

Run from the worktree with the `fyp-ai` environment. `<data>` = `.runtime/sg` (or `SG_CONTEXT_DATA`). Karim's code is used read-only at `.runtime/worktrees/karim` (5aacfc0).

```bash
# cohorts (Hassan's verifier labels every outcome)
python -m context_features.hardneg.cohort generate --role train --groups 60 --out <data>/hn-train/cohort --workers 14
python -m context_features.hardneg.cohort generate --role final --groups 30 --out <data>/hn-final/cohort --workers 12
# in Karim's worktree: export samples and graph caches
python -m forecasting.exporter --cohort <data>/hn-train/cohort --out <data>/hn-train/samples --workers 10
python -m forecasting.rgcn graphs --cohort <data>/hn-train/cohort --samples <data>/hn-train/samples --graphs <data>/hn-train/graphs.pkl
python -m forecasting.exporter --cohort <data>/hn-final/cohort --out <data>/hn-final/samples --workers 8
python -m forecasting.rgcn graphs --cohort <data>/hn-final/cohort --samples <data>/hn-final/samples --graphs <data>/hn-final/graphs.pkl
# structure and label checks
python -m context_features.hardneg.cohort check --cohort <data>/hn-train/cohort --labels <data>/hn-train/samples
python -m context_features.hardneg.cohort check --cohort <data>/hn-final/cohort --labels <data>/hn-final/samples
# context stores, leakage audit, B1 tables (also for the dev cohort 'unseen' and 'scripted')
for c in hn-train hn-final; do
  python -m context_features.store build --cohort $c --method none
  python -m context_features.store build --cohort $c --method frozen_embedding
  python -m context_features.audit --cohort $c --method frozen_embedding
done
for c in scripted unseen hn-train hn-final; do python -m context_features.binding --cohort $c; done
# equivalence and speed
python -m context_features.fasttrain verify --cohort scripted --method frozen_embedding --steps 30 --device cpu --out <data>/context/hn-exp/bench/verify-frozen-cpu.json
python -m context_features.fasttrain bench --cohort scripted --method frozen_embedding --epochs 3 --seed 7 --precisions fp32 --out <data>/context/hn-exp/bench/scripted-frozen-3ep-final.json
python -m context_features.fasttrain bench --cohort scripted --method none --epochs 3 --seed 7 --precisions fp32 --out <data>/context/hn-exp/bench/scripted-none-3ep-final.json
# training (seeds 7-16 by default; 3 arms in parallel used here)
for a in G0 E0 G-HN E-HN G-HN-B1 E-HN-B1; do python -m context_features.hardneg.experiment train --arm $a; done
# evaluation: dev any number of times; final exactly once (checks the seal, refuses a second run)
python -m context_features.hardneg.experiment evaluate --set dev
python -m context_features.hardneg.experiment evaluate --set final
python -m context_features.hardneg.report --set dev --out docs/models/context/lineage-binding/dev_tables.md
python -m context_features.hardneg.report --set final --out docs/models/context/lineage-binding/final_tables.md
# tests
python -m pytest tests/context_features -m "not integration"
```

Outputs:
- `<data>/context/hn-exp/<arm>/seed<N>/`: `state.pt`, `static_stats.npz`, `predictions.parquet`, `metrics.csv`, `summary.json` (timings, VRAM, GPU samples, Karim commit);
- `<data>/context/hn-exp/eval-{dev,final}/`: metrics, bootstrap, run risk, pairwise, predictions.
