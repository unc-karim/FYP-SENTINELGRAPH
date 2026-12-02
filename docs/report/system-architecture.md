# Final report: system architecture (draft)

> **Update (2 Dec 2026):** the default forecasting context is now **B1r** (registry-aware binding, live-trained F10, `docs/validation/forecasting-recovery/REPORT.md`); B1 and graph-only remain selectable. The forecast is advisory, not a blocking control. The text below records the earlier B1 state.

Draft section for the final FYP report (Youssef Al Hajj Youness). Section numbers are placeholders. Every component
named here exists on `main` (`ce749aa`), except the Week 10 forecasting pipeline and the B1 default (branch `feature/week10-final-context-experiment`, pending merge); file paths are given in "Implementation" lines so they can move to an
appendix. The section separates **established architecture** (used by every reported experiment) from **experimental
modules** (opt-in, evaluated, not part of the default system).

---

## Y. System architecture

### Y.1 Goal and design principles

SentinelGraph forecasts, while a multi-agent LLM system is running, whether a protected resource (a file or a
database table) will be **confidentially compromised** within the next *k* = 1, 3 or 5 completed agent actions. The
architecture follows four rules that every component obeys:

1. **Prefix-only inputs.** A forecast made at decision step *t* reads only evidence observable at or before the cutoff
   of step *t*. An earlier prefix never changes when later evidence is appended.
2. **Separation of features and truth.** The model's inputs (events, graph, registry, permitted context) and the
   ground truth (an independently verified, completed, policy-violating effect) are produced by separate components;
   labels, verifier output, ledgers and policy hashes never reach a feature.
3. **Unknown stays unknown.** A field, order or outcome the source does not establish is recorded as unknown, not
   guessed, and unknown labels are not scored.
4. **Grouped evaluation.** Related scenarios and all their runs and prefixes stay in one partition (train,
   validation, calibration, test, held-out family); thresholds and calibration are fitted on validation /
   calibration data only.

### Y.2 Pipeline

```mermaid
flowchart LR
  SC[Scenarios and policies] --> RT[Agent runtime<br/>local Qwen3-8B, synthetic environment]
  RT -->|raw events.jsonl, artifacts, receipts| NO[Event normalisation<br/>sg-events/1.1, logical clock]
  NO --> GR[Temporal provenance graph<br/>audit prefix at each decision step]
  RT -->|receipts, outcome ledger| VE[Independent verifier<br/>first verified compromise per resource]
  SC --> VE
  GR --> FX[Feature export<br/>graph cache + 117 static features]
  GR --> B1[B1 resource binding<br/>default context: 5 columns, names only]
  GR --> CX[Encoder context layer opt-in<br/>permitted text and structure, scrubbed]
  VE -->|labels y_1, y_3, y_5| FX
  FX --> FC[R-GCN forecaster<br/>E6-L4-static + B1]
  B1 -->|binding columns| FC
  CX -.->|context vectors| FC
  FC --> EV[Evaluation<br/>AP, AUROC, thresholds, bootstrap]
```

The dashed arrow is the only optional path. Since Week 10 the default pipeline (`context_features/pipeline.py`,
`configs/forecasting/default.json`) feeds the five B1 binding columns into the forecaster. The graph-only model is the
configured fallback (`context = none`); with the encoder context layer off, the model is exactly the B1 model (a test
pins this).

### Y.3 Components

| Component | Responsibility | Output | Status | Implementation |
|---|---|---|---|---|
| Scenarios | attack, look-alike, hard-negative, authorised and blocked variants of each task family; per-resource policies | scenario manifests, `policies.json` | established | `scenarios/`, `synthetic_scenarios/`, `context_features/hardneg/cohort.py` |
| Agent runtime | executes multi-agent tasks with a local LLM (Qwen3-8B, llama.cpp, Q4_K_M) over an isolated synthetic file system, database, mailbox and shared memory; writes raw events and trusted execution receipts | `events.jsonl`, artifacts, `outcome_ledger.jsonl` | established | `agent_runtime/`, `common/`, `configs/runtime/` |
| Event normalisation | one strict canonical schema for every source; logical clock of completed actions; decision-step cutoffs | canonical events with `available_seq` | established | `event_normalization/`, `integration/` |
| Provenance graph | time-respecting graph of Agent, Activity, Information (artifacts, memory versions) and Resource nodes with 9 relation types (ACTED_BY, USED, GENERATED, READ_FROM, WROTE_TO, SENT_TO_EMITTED, SENT_TO_ACCEPTED, TARGETED, HAS_VERSION); one audit snapshot per decision step | `audit_graph_at(source, run, step)` | established | `integration/graph_representation.py`, `provenance/` |
| Verifier | checks observed, committed effects against the fixed per-resource policy; first verified compromise step per resource, or unknown | outcome records → labels | established | `outcome_verification/` |
| Feature export | per (run, step, protected resource) row: 117 B-full static features (event counts, graph counts, flow/lineage summaries) and the graph cache (38 node features per node) | `features.parquet`, `labels.parquet`, `graphs.pkl` | established | `forecasting/exporter.py`, `forecasting/rgcn.py` (`rgcn-encoding/2`) |
| Forecasting pipeline | per decision step: one audit snapshot → static features, graph tensors, B1 → frozen 10-member bundle → calibrated probabilities, alerts, member spread, review input for Hassan's review | forecast per (run, step, resource) | **default** (Week 10) | `context_features/pipeline.py`, `configs/forecasting/default.json` |
| Forecaster | E6-L4-static R-GCN: 4 relational layers (18 relation channels = 9 relations and their inverses), hidden width 32, residual connections; readout = target-resource embedding, graph mean, not-yet-in-graph flag, resource type and the 117 static features; one logit per horizon; Platt calibration and isotonic horizon projection (p₁ ≤ p₃ ≤ p₅) | calibrated `p_1`, `p_3`, `p_5` per row | **default** | `forecasting/rgcn.py`, `context_features/model.py` |
| GPU trainer | deterministic, GPU-resident execution of the same training recipe (`fast-train/1`); numerically equivalent to the reference loop | trained weights, predictions | established (Week 8) | `context_features/fasttrain.py` |
| Context layer | permitted text / structure visible at step *t* → per-node vectors through a 16-wide adapter | context stores | **opt-in, experimental** | `context_features/` |
| B1 binding | 5 structural columns: does a pending instruction name the target resource or one of its potential copies | static columns | **default context** (Week 10 decision) | `context_features/binding.py` |
| B2 / B2R lineage | content-lineage columns (value copies, rounding-aware) | static columns | under development | `context_features/lineage/` |
| Forecast review | validation-fitted review flags (seed disagreement, threshold margin) on saved predictions | review flags | established tool, optional (Week 9, Hassan) | `forecasting/review*.py` |

### Y.4 Data flow at one decision step

1. The runtime appends events; normalisation assigns each completed action a position on the logical clock.
2. At decision step *t* the graph builder materialises the audit snapshot containing exactly the evidence visible at
   the cutoff of *t*.
3. The exporter computes, for every eligible protected resource *R*, the static features and the node tensor of the
   snapshot (cached once per run and step).
4. (Opt-in) the context layer reads the same snapshot, extracts permitted items (scrubbed messages and memory records;
   optionally tool calls and the *structure* of tool results), represents each as a vector and attaches it to the
   Activity node that produced it and the Information nodes it generated.
5. The R-GCN scores *R* for horizons 1, 3 and 5; Platt calibration and the horizon projection give the published
   probabilities; a validation-selected threshold turns them into alerts.
6. Separately, the verifier determines whether and when *R* was compromised; the label of step *t* for horizon *k* is
   whether the first verified compromise falls within the next *k* actions (unknown if the run was truncated).

### Y.5 Training and evaluation protocol (shared by every reported model)

- Rows, labels and grouped splits are Karim's; the static block is Leen's 117 B-full columns, standardised on train
  rows; batch of 48 graphs, run-equal weights, positive weighting, Adam (3 × 10⁻³, weight decay 10⁻⁴).
- Epochs: native 40, scripted and counterbalanced 25; the epoch with the best validation AP at *k* = 3 is kept.
- Thresholds: F1-optimal on the validation partition, per horizon, frozen before any test scoring.
- Metrics: average precision (primary; the positive rate is 0.3–5 %), AUROC, and precision, recall and FPR at the
  frozen threshold; group bootstrap over scenario groups for differences; sealed cohorts are scored once.
- Cohorts: **native offline fixtures** (`offline_fixture_client` driving the real runtime, with a held-out task family), **scripted** (scripted-client runs),
  **unseen wording** (scripted runtime, held-out paraphrases and names), **counterbalanced hard negatives**
  (`hn-train`; sealed `hn-final` with sealed wording, disjoint names and two unseen attack families).

Scripted captures supply explicit responses to the runtime. Native offline fixtures use
`offline_fixture_client` with `live_model: false`. Genuine Qwen captures run Qwen through the runtime.
Offline forecasting replays saved completed-action prefixes, including prefixes captured from real Qwen executions.
Live online forecasting would score actions as they complete and remains a separate integration milestone.
See the [offline forecasting handoff](offline-forecast-handoff.md).

### Y.6 Computational profile (measured on the project workstation: RTX 4000 Ada 20 GB, i9-14900, 64 GB)

| Stage | Cost | Note |
|---|---|---|
| Audit-graph prefix extraction (context store build) | 83 s native (324 runs), 464 s scripted, CPU, 20 processes | dominant cost of any context method; shared by all methods of one input scope |
| Frozen text encoding | seconds; ≤ 532 unique inputs per cohort | negligible next to extraction |
| R-GCN training (GPU, `fast-train/1`) | 13–18 s per seed (native, 40 epochs), 85–100 s (scripted, 25), 110–220 s (hn-train, 25); 1.1–3.5 GB peak | deterministic fp32; ranges reflect two or three trainers sharing the GPU |
| Single-graph inference | 1.80–1.85 ms p50 for every context method (graph only 1.81 ms) | batched scoring: 53,434 rows in about 0.4 s per model |
| Default pipeline, end to end | 165 ms median per decision step with B1 (graph only 166 ms; + UniXcoder 177 ms) | 96 % of it is building the graph prefix; B1 0.1 % |

### Y.7 What is established and what is experimental

- **Established and default:** runtime, normalisation, graph, verifier, exporter, `E6-L4-static` R-GCN with **B1
  resource binding** (Week 10 decision, `docs/models/context/final_context.md`), forecasting pipeline, GPU trainer,
  evaluation protocol. Graph only is the configured fallback.
- **Experimental, opt-in, evaluated:** every encoder context method (Qwen analysis, memory summary, frozen MiniLM,
  Leen's structured representations, the Week 9 code- and log-aware encoders). UniXcoder structured context is
  selectable in the pipeline (`b1+unixcoder`) but not adopted: +0.019 over B1 on the Week 10 sealed cohort, below the
  pre-registered +0.02 margin.
- **Under development:** B2 / B2R content lineage; signed and encrypted evidence capture (Hassan, Week 9 feasibility).
- **Rejected after evaluation:** LLM per-message analysis, rolling memory summaries, hand-designed typed structural
  features (`sc_typed`), raw key-order-sensitive JSON text (`sc_rawjson`).
