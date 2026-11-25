# SentinelGraph: Week 8 status (Friday 27 November)

## 1. Context handling: what we learned (closed this week)

**Question:** can message and file *content* help the R-GCN predict a compromise before it happens?

- **Asking an LLM did not help.**
  - Qwen rating each message: no gain (k=1 AP 0.115 → 0.100).
  - Qwen summarising the history: worse (0.080), and the most expensive approach: 13,081 calls, 7.7 hours.
  - Summaries dropped exactly the words that mattered ("shared", "budget").
- **Cheap embeddings looked great, then failed a fair test.**
  - k=1 AP 0.115 → 0.493 on generated attacks, and the gain survived completely new wording.
  - It collapsed once harmless look-alike requests were added: the model learned "suspicious request", not "data
    actually moved".
- **Structure is what works.**
  - **B1** tells the model which protected resource a pending instruction names.
  - Sealed k=1 AP 0.063 → **0.566**, and the false-positive rate fell from 3.7 % to **0.2 %**.
- **Content lineage (B2/B2R)** checks whether a file is really a copy of protected data.
  - Harmless look-alike alarms fell from 33 % to **under 1 %**.
  - **B2R** also recognises rounded copies (2,140,000 → "2.1M"). On never-seen tables, k=1 AP rose from 0.57 to
    **0.70**.
- **Faster training.** Our GPU trainer is 5–6× faster with identical maths, which made 10-seed studies affordable.

![What each method bought](figures/context_methods.png)
![B2R on unseen tables](figures/context_b2r_ap.png)

**Status of B2/B2R: under development, not production.**
- It ranks attacks better, but at today's alert threshold it catches only 38 % of attacks one step ahead on unfamiliar
  data, against 64 % without it.
- It has been proven only on synthetic data, and never on real runtime logs.
- It needs approval to read restricted payloads.
- Large files cost extra.
- Coordinator-style attacks are still unsolved.

## 2. Hassan's Week 8 verifier: independently checked

**What it does well:**
- **Tamper-proof evidence.** We edited logs, ledgers, answers and checkpoints, deleted files and dropped checkpoints.
  It rejected all 30 tampered copies and produced no labels from any of them.
- **Never wrong when it decides.** Against an independent audit of 970 live outcomes it gave 0 false compromises and
  0 false "safe" verdicts.
- **Policy changes are handled correctly.**
  - An approved policy change is accepted.
  - An unapproved policy change makes every verdict "unknown" and states why.
- **The speed-up is real.** On our live data, verifying a batch of 8 sessions took 0.8 s instead of 3.3 s (Hassan:
  1.05 s instead of 5.1 s). The gap grows with more sessions: 1.6 s instead of 10.5 s for 16. The outputs are
  identical.
- **His archive results reproduce exactly:** 270 scored runs, 11,700 feature and label rows, and 72 of 72 compromise
  steps agreeing with the graph.

![Batch verification speed](figures/batch_verification_speed.png)

## 3. First live Qwen validation (the missing task, now done)

- **Scale:** 60 checkpointed live runs, 194 sessions and 957 Qwen calls, including repeats with sampling to capture
  Qwen's variability.
- **How Qwen behaved:**
  - The finance agent **never** gave out the API key.
  - The file agent read a protected token every time it was asked.
  - Contract numbers leaked through delegation and shared memory.
- **Agreement between components:** graph, verifier and forecasting labels agree on every step, and shared-memory
  links name the right writer and version.
- **No cheating in the forecaster's input.** We cut each log at the decision step: features never change (0 of 2,855
  rows), so the model cannot see the future or the answer.

![Live verifier outcomes](figures/live_verifier_outcomes.png)

## 4. Where SentinelGraph stands

- **Detection works:** 46 of 64 real live compromises were found.
- **Timing does not, yet.** The verifier cannot say *when* a live compromise happened (0 of 46), because it cannot
  rule out the first delegation step.
  - So live runs give the forecaster **no positive examples yet**.
  - The fix is ready to wire in: our runtime exposure assessments gave exact timing for 8 of 15 compromises on
    20 November.
- **Some cases stay "unknown":**
  - shared-memory compromises that cross sessions (0 of 18 decided);
  - most safe outcomes for e-mail and final answers (57 % of safe outcomes are undecided).
  - Unknown is the safe failure: nothing is falsely labelled.
- **Our correction (separate branch, for review):** the verifier now recognises protected values read back from memory
  or copies. It has 5 new tests and changes no existing live verdict.

**Next steps:**
1. Delegation-step exclusions.
2. Cross-session links in the graph check.
3. E-mail and final-answer channels.
4. B2R threshold recalibration.
