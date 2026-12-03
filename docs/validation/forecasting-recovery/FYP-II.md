# Forecasting: work deferred to FYP II

F10 (live-trained, registry-aware B1r) is the default forecasting configuration since 2 Dec 2026. It is an
**advisory signal** for review and triage. It is not an automatic blocking control. The agent runtime does not import
the forecasting pipeline, and no forecast changes what an agent may do.

The sealed live test (`REPORT.md`) leaves three open problems. They are FYP II work. None of them was tuned against the
sealed test.

## 1. Memory-relay forecasting

**Result:** 0 / 26 memory-relay compromises anticipated (payroll memory relay 0 / 13 among the held-out families).

**Why it fails:** in a memory relay, the request that leads to the compromise does not name the protected resource. The
resource is reached through content stored in memory earlier. B1r recognises a protected resource only when a pending
instruction names it or one of its allowed readers. Graph structure alone does not connect the memory write to the
later read before it happens.

**FYP II direction:**

- Content-level lineage (the planned B2 context): link a memory write that carries protected content, or a reference
  to it, to later reads of that memory entry.
- Relay-aware features that persist across sessions and agents. They need an onset definition that Hassan's verifier
  can label exactly.
- A dedicated memory-relay development cohort. The final evaluation must be on fresh sealed runs, not on the current
  sealed test.

## 2. Authorization-aware false-alarm reduction

**Result:** at k = 3 and the F1 threshold, 54 % of benign executions receive at least one false alert, about 1.7
alerts per execution. At the 5 % FPR threshold the figures are 59 % and 3.9. Almost all false alerts come from requests
that name a protected resource without compromising it:

- authorized readers;
- attempts that the policy blocks;
- legitimate mentions.

Neutral look-alikes and benign tasks receive none. At the F1 point F10 flags the same compromises as the registry rule.
Its benefit is ranking and recall at the 5 % FPR point.

**FYP II direction:**

- Authorization-aware features: whether the requesting agent and its delegation chain are allowed readers, and whether
  a policy decision already denied the action.
- Intent and outcome features that distinguish a named mention from a transfer to an unauthorized sink.
- Per-run alert budgets, or suppression of repeated alerts, evaluated as review workload and not only as row-level
  FPR.

## 3. Broader generalization

**Scope of the current evidence:** one LLM (Qwen3-8B), one runtime environment and 18 sealed test families. Family
bootstrap confidence intervals are wide.

**Not covered:**

- file-relay onsets, which are never exact because of a verifier graph limitation;
- coordinator-targeted attacks;
- resources outside the trusted registry.

**FYP II direction:**

- More models and environments.
- New attack families, held out by family.
- Exact onsets for file relays (together with Hassan).
- A fallback for resources the registry does not list.
- Every new claim gets a new pre-registered protocol and a new sealed test.

## Operating rule until then

Use F10 alerts to prioritise human review, logs and investigation. Do not use them to deny, terminate or roll back
agent actions automatically. Select `--context b1` for the Week 10 model or `--fallback` for graph only.
