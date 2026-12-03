# Final report: forecasting model architecture (draft)

> Draft section for the final FYP report (Karim Abdallah, week 10). Section numbers are placeholders.
> - Methodology (task, data, protocol, metrics): [`risk-forecasting-methodology.md`](risk-forecasting-methodology.md).
> - How the graphs are built: [`event-normalization-and-graph-construction.md`](event-normalization-and-graph-construction.md).
> - Code: `forecasting/rgcn.py` (encoding and trainer), `forecasting/rgcn_train.py` (the trainer with the week-10 options), `forecasting/dynamic_rgcn.py` (layer-count, flow and context
>   variants), `forecasting/flow_labels.py` (flow marks), `context_features/binding_registry.py` (B1r, Youssef).

---

## W. Forecasting model architecture

### W.1 Overview

The forecaster is a **relational graph convolutional network (R-GCN)**. At each decision step it reads the
provenance graph of the session prefix, and for one protected resource it outputs three probabilities, one per horizon
*k* = 1, 3, 5. The model has four parts:

```
session prefix ──► provenance graph (typed nodes, 9 relation types + inverses)
                    │
                    ├─► node features (38) [+ 10 target-conditioned flow marks]
                    │        └─► L R-GCN layers (hidden 32, residual) ──► node states
                    │
readout: [ target-resource state ‖ graph mean ‖ target-missing flag ‖ resource type
           ‖ static prefix features (117) ‖ binding context (B1r, 7) ‖ (marked-node mean, log count) ]
                    └─► MLP (→ 32 → 3 logits) ──► Platt per horizon ──► isotonic projection ──► P1 ≤ P3 ≤ P5
```

### W.2 Graph input (`rgcn-encoding/2`)

The prefix at the cutoff of step *t* is turned into a provenance graph (W3C PROV-style; Leen's and Youssef's graph
construction).

**Nodes** are Agents, Activities (tool calls, authorization checks, resource reads and writes, memory reads and
writes, handoffs, messages, ...), Information items (input and output artifacts, memory versions) and Resources.

**Each node has 38 input features:**

- node type;
- activity kind;
- information kind;
- resource namespace (file, db, memory, mailbox, api, web, agent);
- status (succeeded, failed, denied, not found);
- a recency value;
- an *unresolved* flag for actions still pending or unknown at the cutoff.

**Edges** take nine relation types: ACTED_BY, USED, GENERATED, READ_FROM, WROTE_TO, SENT_TO (emitted and accepted),
TARGETED and HAS_VERSION. Each relation also has an inverse, so messages flow both ways (18 relation matrices).

**The target resource** is located in the graph by its identity in the trusted registry. When the resource has no
node yet (nothing has touched it), a *target-missing* flag is set and its embedding is zero.

### W.3 Message passing

Each layer is a standard R-GCN layer (Schlichtkrull et al., 2018):

  *h*ᵥ′ = ReLU( *W*₀ *h*ᵥ + Σ_r Σ_{u ∈ N_r(v)} (1 / |N_r(v)|) *W*_r *h*ᵤ )

It has one weight matrix per relation and direction, and a self-loop.

- **The default (E6-L4-static, Leen)** stacks **4 layers** of width 32, with residual connections after the first.
  Four layers let information travel from a resource, through the reads and messages that touched it, to the agent that
  would disclose it.
- **Week-10 options** (`dynamic_rgcn.build_model_class`): width, dropout on each layer's messages, and 2–5 layers.

### W.4 Readout

For the target resource, the readout concatenates:

- its final node state;
- the mean over all nodes (graph context);
- the target-missing flag;
- the resource type (file or database);
- optionally, three blocks below.

**Static prefix features (117, Karim, weeks 6–8).** Event counts and rates, graph statistics and lineage features of
the prefix, standardized on training rows. They carry aggregate evidence that a 4-layer graph network does not easily
compute, such as how many times the resource was read or how long since its last access.

**Binding context, B1r (7 columns, Youssef).** These columns resolve still-open instructions against the trusted
resource registry. They record:

- whether a pending instruction names the target resource;
- whether that instruction is still open;
- whether its recipient is allowed to read the resource;
- copy and other references, kept separate.

This was the missing precursor that made the 1 Dec model fail on live sessions (see the methodology section).

**Flow marks (Karim, week 9; optional).** Ten per-node marks, conditioned on the target, are appended to the node
inputs. They mark:

- the target;
- current holders of its content, and how long they have held it;
- direct readers;
- copies, their age and their readers;
- flow activity;
- denied accesses;
- copy versions.

The marks are computed from the prefix only. A pooled variant also averages the states of the marked nodes and adds
log(count) to the readout. The marks let the graph itself carry "where has this resource's content gone so far",
instead of leaving it to the static block.

A two-layer MLP (width 32) maps the readout to **three logits**, one per horizon. All horizons share the network, so
evidence learned for one horizon helps the others.

### W.5 From logits to calibrated, consistent probabilities

1. **Platt scaling** per horizon, fitted on the calibration partition, so that a probability means what it says.
2. **Isotonic projection** onto *P*₁ ≤ *P*₃ ≤ *P*₅ (exact closed form, tested against scikit-learn to 1e-12), because
   a compromise within one step is also within three and five.
3. **Ensembling.** The deployed model (F10) averages 10 members trained with different seeds. This reduces
   seed-to-seed variance, which was large on single models.
4. **Alerting.** An alert fires when *P*ₖ exceeds the operating-point threshold fitted on live validation: F1-optimal by
   default, or a fixed 1 %, 5 % or 10 % false-positive rate.

### W.6 Configurations evaluated and the current choice

| configuration | layers | node inputs | readout extras | role |
|---|---|---|---|---|
| 2-layer R-GCN (week 6) | 2 | 38 | — | first model |
| E2-L4 (Leen) | 4, residual | 38 | — | depth |
| **E6-L4-static + B1r = F10** | 4, residual | 38 | 117 static + 7 B1r | **current default** (sealed AP 0.360 / 0.373 / 0.784) |
| flow (Karim, week 9) | 4, residual | 38 + 10 marks | ± static, ± marked-node pooling, ± B1r | best on the native synthetic cohort in week 9; evaluated on live data in week 10 **[lab PC]** |
| week-10 grid | 3 or 5 layers, width 64, dropout 0.2, learning rate, weight decay, positive weighting, focal loss | | | one change at a time around the best live variant **[lab PC]** |

**Why a graph network at all?** Two comparisons address this:

- **Against a sequence model of the same events** (the LSTM baseline from the literature, methodology §Z.6), the
  question is whether the provenance structure (which agent read what, where content went) adds anything over the
  order of events. **[lab PC]**
- **Against XGBoost on the same tabular features** (internal reference), the two are statistically tied on the sealed
  test at *k* = 3 (paired difference +0.010, interval −0.039 to 0.139). The graph model is ahead at *k* = 1 (0.360
  against 0.310).
- **The graph is also what makes the forecast explainable.** It identifies the nodes, and the path through them, that
  carry the risk. This is the basis of the dashboard's explanation.
- **It is the natural place for the flow marks**, which have no tabular equivalent.

The week-10 study settles on live data whether marks or a different size make the graph model strictly better than the
sequence and tabular models **[lab PC]**.

### W.7 Cost

- **Parameters.** The 4-layer model with static and B1r inputs has 87,843 parameters; most of them are the 18
  relation matrices per layer. The pooled flow variant has 94,979. Either runs on a CPU.
- **Inference cost.** Per-step latency, including building the graph, is in Youssef's pipeline cost table
  (`docs/week10/final-context`).
- **Training cost.** On an RTX-class GPU, one live training takes minutes. The week-10 study trains about 150 models.
