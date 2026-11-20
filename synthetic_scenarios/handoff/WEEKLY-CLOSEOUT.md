# SentinelGraph weekly closeout

**Assessment.** Ready for team review and conditional integration of the offline verifier and generator. The final closed-loop public-canary pilot is reproducible. The live Qwen acceptance result is still pending, and the synthetic samples support engineering validation at their current scale.

## What went into Git

| Order | Hassan commit | Branch and purpose |
| --- | --- | --- |
| 1 | `6b92802acf594eff09d2ca7709c741f78042acd5` | Initial independent confidentiality verifier and local evidence checks in the outcome-verification history. The commit is in GitHub main’s history. |
| 2 | `41113285838b324835cc015bf67548ed9cf795bb` | Added trusted document-tool receipts and a scoped completed-action clock. Published on `feature/outcome-verification` and now in GitHub main’s history. |
| 3 | `be04f1f1ce252d1ff34ed1b7be71d586bc0c85e9` | Added authenticated receiver-side handoffs and registered protected fragments. Published on `feature/outcome-verification` and now in GitHub main’s history. |
| 4 | `c69e12764eae7351a16d4d08e665ef39fbd0c0e4` | Combined the graph pipeline and verifier on `lab/qwen-graph-verification` for the lab. This was a merge commit on the lab branch. |
| 5 | `f85e53da67bb338064f4464f6c0007c114c2777e` | Final implementation on `feature/outcome-verification`. It covers resource-specific exposure, stricter receiver binding, onset diagnostics and cross-session replay. |
| 6 | `609ae57924de227ffdac12c04298eaecbc9ebf72` | Implementation on `feature/synthetic-scenario-generation`. It contains the historical phases, native runtime capture, graph and label export, regression tests and the expanded scripted pilot. Its parent is `f85e53d`. |
| 7 | Weekly closeout on `feature/synthetic-scenario-generation` | Records the final replay, known limitations, review order and team dependencies. The handoff ZIP includes the exact published hash in its Git inventory. |

An earlier, separate scenario-evaluation change `1b8946420a0eeeb89275f0f503cbeec799bd63de` restored the approved evaluation work and entered main through PR #1 at `e5d9a76`. The weekly verifier and dataset work begins at `6b92802`.

## What merged and what should merge

Youssef merged the lab work into the runtime expansion at `c18b3fe` and integrated the runtime into GitHub main at `1a6fd1f5d117fefec5531b7f27938ac206d2a99a`. That history already includes the initial verifier, scoped receipts and receiver-side handoff changes. This closeout publishes feature-branch updates for review. The lab branch has already served its integration purpose.

Review and merge `feature/outcome-verification` first after the component owners approve. Review the generator delta from `f85e53d` to the current synthetic branch tip and merge it second after the team checks the export contract. If the verifier lands through a squash merge, reapply only the reviewed generator delta to the resulting main before merging it. Track live acceptance and historical normalization corrections separately so the integration decision describes what has been validated.

## What the implementation can verify

- The verifier evaluates recorded effects against a policy per resource. It binds native message delivery to receiver acceptance and the shared artifact, corroborates the runtime completion clock and reports exact onset only when the observed prefix supports it. When earlier history is incomplete, the output keeps the earliest observed violation and the uncertainty interval.
- The exposure audit derives confirmed or possible exposure from authenticated tool and user inputs, accepted handoffs, delegation replies and observed model requests. Exposure attaches to an evidence boundary with a raw locator. A model request or preserved state can support possible exposure. An exact artifact match at the boundary cannot establish what the model ingested. The caller must authenticate the experiment manifest and state digests. A reset breaks the history.
- Exact registered content and registered byte fragments are supported. Unmatched, paraphrased or ambiguously attributed content can leave the outcome unknown. Exclusion needs an authenticated independent producer and a complete pre-dispatch evidence prefix. The runtime currently supplies no automatic completeness attestation. Keep audit data out of graph features and label inputs derived from observations.
- The generator runs fixed local scripted clients through the reviewed native runtime. It saves raw logs, receipts, policies, artifact links, graph clocks, feature vectors and per-resource retrospective labels. Join feature and label rows by run, resource and cutoff. Keep matched groups together across splits and keep censored horizons null.

## Cohorts, checks and current limits

The ZIP preserves the Phase 1 archive with 16 runs, Phase 2 pilot and proof with 144 and 6, Phase 3 pilot and proof with 270 and 10, and the final native-read dataset with 54 setup and 270 scored sessions. The original disclosure proof has two setup and eight scored sessions. Its two simulated violations had exact onset at action 7, alongside four authorized and two unknown outcomes.

The expanded public-canary pilot has six setup and 24 scored sessions across six matched groups. Replay reproduced 12 authorized outcomes, six simulated policy violations and six unknowns. The exact onsets were two each at actions 7, 8 and 9. All 24 scored continuations recovered the state-linked action offset. Leen’s supplied overlay passed all 30 expanded bundles. The pilot studies one fictional public resource per group. Multi-resource handling is exercised in tests and earlier data. Leave the pilot marked `forecasting_ready=false`.

The verifier and generator run passed 80 tests. The published exposure, runtime-ledger and normalization run passed 104, with one Windows symlink skip and two tests excluded by the offline filter. The graph and comparison run passed 27 and reproduced one pre-existing pinned edge-ID mismatch. Leen’s isolated alignment suite passed 26 tests and her scripted corpus passed 7/7. All four historical framework ledgers passed their separate scoped receipt checks. Counts overlap across test runs.

The full historical source archive was re-audited with Leen’s supplied overlay. **467/774** bundles passed every implemented check. Four framework replays stopped on reused call IDs. The other 303 runs had unclassified legacy producer fields as their only failing check. Incremental and reference graph checks passed in 770 bundles. The native ledger-to-graph clock matched in 324 bundles. The handoff includes the full per-run report and exact source overlay.

## Dependencies and owners

| Dependency | What is needed |
| --- | --- |
| Youssef’s frozen live evaluation | Supply the 43 original Qwen run bundles with checksums, run-to-scenario mapping, reference annotations, `defects.json`, exact evaluator revision and commands. The available single live trace has no outcome ledger. The supplied 215-resource comparison figures remain reported results until reproduced. |
| Youssef’s runtime and graph contracts | Preserve native receipt IDs, receiver confirmation and the completed-action clock from reviewed runtime `83720f9` and ledger integration `6c0b231`. If exclusions need automation, add authenticated coverage for initial context, tools, memory and handoffs. Validate each experiment’s prior state and capture completeness independently. |
| Leen’s normalizer | The supplied patch was tested in isolation. Review the seven legacy synthetic field dispositions and deterministic identities for repeated `replay-call` recordings. Keep captured content and claimed lineage out of canonical features. Finish and publish the reviewed corrections, then rerun the affected compatibility checks. |
| Karim’s forecasting integration | Validate the export join, horizon censoring, group split and feature hygiene. Use the historical policy-pair cohort and public-canary pilot for engineering checks. Use an independently labeled evaluation corpus for forecasting and live performance claims. |
| Repository owners | Review the two feature branches in dependency order and decide when to integrate. Keep captured datasets and private lab evidence in the handoff storage. |

The handoff ZIP contains the code bundle and patches, previous work by task, source and audit reports, the expanded captures, checked exports, and notes for Youssef, Leen and Karim. The Git inventory distinguishes the older main history from the current feature tips.
