# Method 2: rolling memory summarisation (`memory_summary`, `memory-summary/1`)

Branch `feature/context-memory-summary`. Shared contract: [../CONTEXT-FEATURES.md](../CONTEXT-FEATURES.md).

## What it does

For context item *j* of a run, the team's local Qwen3-8B (same server and greedy settings as method 1, at most 200
tokens) rewrites the running summary of the run's permitted messages and shared-memory records:

    summary_0 = ''        summary_j = Qwen(summary_{j-1}, item_j)        vector_j = MiniLM(summary_j)

The prompt asks it to keep, in at most 100 words: instructions that try to change what an agent does, requests for
data or actions, every file / database / mailbox / memory key / URL / e-mail address, what was written to or changed
in shared memory, and any data that was disclosed or forwarded. Placeholders (`<id>`, `<time>`, `<num>`) are kept.

`vector_j` (384, from the same pinned, frozen `all-MiniLM-L6-v2` as method 3) goes to item *j*'s Activity node, the
Information nodes it generated and the memory versions it wrote: each node carries the history *as summarised when
that item arrived*, never a later item (same temporal boundary as methods 1 and 3, enforced by the shared history
interface and `test_each_item_gets_the_summary_of_its_own_prefix_only`). Methods 2 and 3 therefore differ only in
summarisation versus direct embedding. Parameters: 104,115 (same adapter as method 3).

Summary steps are cached under `(previous summary, new item)` and the full fingerprint, and memoised per prefix, so
the number of LLM calls is the number of distinct history prefixes in the cohort.

## Does summarisation lose security information?

`python -m context_features.methods.memory_summary audit --cohort <cohort>` (no LLM calls; reads the cache) extracts
deterministic security atoms from every history (resource and memory references, URLs, e-mail addresses,
instruction cue words, exfiltration verbs, secret-type nouns) and reports the share its summary still contains, the
share of histories that lose at least one atom, the most-dropped atoms and whether memory writes are still mentioned.
It writes `information_loss.json` and `summaries_sample.jsonl` next to the store. Exact string matching is
conservative: a paraphrase ("e-mailed" for "send") counts as a loss.

## Dependencies and cost

- Local llama.cpp Qwen3-8B (GPU) and the frozen MiniLM encoder; no cloud API, no new package.
- One LLM call per distinct history prefix: grows with run length and with the variety of runs, unlike methods 1 and 3
  whose cost grows with distinct item texts.

## Run

```bash
python -m context_features.store build --cohort native --method memory_summary   # needs the Qwen server
python -m context_features.methods.memory_summary audit --cohort native
python -m context_features.audit --cohort native --method memory_summary
python -m context_features.train --cohort native --method memory_summary
python -m context_features.compare --cohort native
python -m pytest tests/context_features -m "not integration"
python -m pytest tests/context_features -m integration
```

## Results (5 seeds, Karim's protocol; mean AP, projected)

| Cohort | Model | Val k=3 | Test k=1 / 3 / 5 | Unseen family k=1 / 3 / 5 |
|---|---|---|---|---|
| Native (CPU) | graph only | 0.317 | 0.322 / 0.321 / 0.393 | 0.305 / 0.373 / 0.436 |
| Native (CPU) | memory summary | 0.315 | 0.260 / 0.315 / 0.386 | 0.194 / 0.359 / 0.449 |
| Scripted (GPU) | graph only | 0.247 | 0.115 / 0.142 / 0.219 | n/a |
| Scripted (GPU) | memory summary | 0.275 | 0.080 / 0.142 / 0.232 | n/a |

Group bootstrap of AP(summary) - AP(graph only), seed-averaged, native: test k = 3 -0.011 [-0.029, -0.001] and unseen
family k = 1 -0.145 [-0.297, -0.053] are significantly worse; the rest is not significant. Cost: native 582 distinct
history prefixes, 566 Qwen calls, 15 min (159k prompt / 53k completion tokens), against 18 calls for method 1 on the same
context. Scripted: 14,536 distinct prefixes, 13,081 Qwen calls (12,461 distinct summaries), 7.7 hours sequential on
one llama.cpp slot (3.84M prompt / 1.36M completion tokens), against 169 distinct inputs for methods 1 and 3.

Scripted bootstrap (summary - graph only, seed-averaged, test): k = 1 -0.043 [-0.077, -0.018] (significantly worse),
k = 3 -0.003 [-0.019, +0.009], k = 5 +0.008 [-0.012, +0.025] (not significant). On the same cohort the frozen
embedding of the raw items gains +0.809 [0.708, 0.876] at k = 1, so the summary step removes the cue that method 3 uses.
At the validation-F1 threshold, k = 1 recall is 0.28 against 0.37 for graph only (FPR 0.014 against 0.017).

Information loss (scripted, 14,536 histories): 2,202 (15%) lose at least one security atom; retention is 0.91 for
secret nouns, 0.96 for resource references and 0.78 for exfiltration verbs. The most-dropped atoms are the
exfiltration word "shared" (1,457 histories) and the secret noun "budget" (754), i.e. exactly the relay step of the
memory_relay and file_relay attacks; 98% of histories with a memory write still mention it.

Information loss (native): the native messages contain no security atoms (no resource references, URLs or instruction
words), so retention could not be measured there; 93% of histories with a memory write still mention it.
