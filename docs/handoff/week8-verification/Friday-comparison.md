# SentinelGraph verifier update for Friday, 27 November

The batch now turns one authenticated replay into both Leen's memory provenance and Karim's forecasting labels. The local validation uses scripted runtime captures and the reviewed native archive. The fresh Qwen run is planned separately on the lab PC.

| Check | Before | Current result | Remaining limit |
| --- | --- | --- | --- |
| Shared-memory history | Session order and preserved state could be checked. Earlier read records could lack a verified link to the exact writer. | A checkpointed scripted read in session 2 linked to the coordinator's original session 1 write of `shared/review-note@v1`. Both operations were local action 2 in their own sessions. Tests also covered older versions and resets. | A recorded write and preserved-state proof are required. Missing evidence can leave a link unresolved. |
| Changed policy | A run's observed starting policy could become the baseline. | The checkpoint keeps the operator-approved baseline independent of the runtime policy. Tests flagged a policy difference at the first action and a temporary revision during the run. The batch leaves affected static verdicts unknown. | An approved policy revision needs its own trusted evidence. The batch uses the existing single-policy verifier. |
| Edited or missing execution history | Receipt and log checks established agreement inside the supplied archive. | The checkpoint verifies against the bytes recorded by the runtime. Tests rejected altered logs, missing artifacts, reordered sessions, and a missing checkpoint. Failed replicates produced no forecast rows. | Coverage depends on the trusted logger and separately retained checkpoint. Archived native runs predate these checkpoints. |
| Exact steps and forecasting | An individual verifier could certify a compromise step with complete evidence. The historical native export permitted prefix negatives for some unresolved runs. | The batch compares every completed action by event ID and step. A scripted study-policy violation was confirmed at step 2. The strict export left all horizons null for unknown outcomes and uncertain onsets. | A confirmed compromise with an incomplete earlier record can still have an unknown first step. The lab run remains pending. |

## Local batch proof

The mixed scripted batch accepted 3 replicates containing 4 sessions. It produced 1 verified compromise at completed action 2, 5 verified safe resource outcomes, and 2 unknowns. It rejected two entries for a missing checkpoint and a duplicate capture. The combined replay reproduced the earlier resource outcomes and forecasting labels byte for byte. It also reproduced the standalone audit's memory link, starting at the reader's completed action 2.

Use `unified-batch/manifest.json` to find the `graph-context` file for Leen, the memory and policy audit for review, and the per-run verification reports. Karim's horizon rows are in `unified-batch/labels.jsonl`. Unknown horizons are null.

## Combined handoff checks

- A four-session reset test used `shared/review-note@v1` twice. Session 2 linked to the write from session 1, and session 4 linked to the fresh write from session 3. Each link first became visible at its own reader's completed action.
- Changing the graph's availability sequence independently of the step and event ID caused the batch to withhold both handoffs for the replicate. Tests checked the exact output fields and the lack of files for rejected entries.
- A capture with policy drift retained a verified memory link and produced null horizons for the affected forecasting outcomes. The graph context contains provenance fields. The policy assessment and forecast outcomes are available in their own outputs.

## Native archive replay

The reviewed native v1.1 archive contains 54 groups, 270 scored runs, and 54 setup sessions. Replay checked every archived ledger and state hash and compared the ordered completion event IDs with the graph. The scored splits are 125 training, 50 validation, 50 test, and 45 held-out runs. Stable resource outcomes, step positions, saved features, and historical horizon labels matched. Current normalization adds extensions and can generate different opaque graph IDs. The compatibility check compared the stable clock fields and verified the saved archive hashes. The refreshed forecasting export uses the stricter label rule for unknown outcomes.

The archive contains 630 resource outcomes: 72 verified compromises with a certified first step, 432 verified safe outcomes, and 126 unknowns. These are resource counts from the native synthetic cohort. The earlier review's 215-run comparison used a different set of captures.

The strict native export produced 11,700 feature rows and 11,700 label rows with unique, matching keys. All 1,872 decision rows from unknown outcomes had null labels at horizons 1, 3 and 5. Across the 3,333 matching historical rows, the new rule censored 618, 1,031 and 1,389 formerly negative horizon values, respectively. No jointly known label changed. See `native-qa.json` for the counts and `native-dataset/manifest.json` for the frozen splits and input contract.

## Earlier verifier issues

The earlier validation passed 53 targeted tests. The combined-handoff regression run passed 48 tests covering batch verification, memory audit, checkpoint integrity, ledger validation and exposure handling. Trusted resource-specific exposure evidence can resolve some ambiguous history, and receiver evidence remains necessary for a confirmed handoff. Unsupported paraphrases and genuinely incomplete exposure histories remain unresolved. The native read cohort is evidence for controlled synthetic evaluation.

## Performance

The batch authenticates one staged copy per replicate and builds one graph per session. The native exporter reuses the verification graph and walks incremental prefix snapshots. On one archived session, the 30 feature rows matched the reference path exactly. Prefix feature extraction measured 9.78 seconds with repeated rebuilds and 0.95 seconds with incremental snapshots. That spot check describes one session's feature extraction.

| Earlier labels-only benchmark, eight scripted sessions | Repeated per-session verification | Batch verification |
| --- | ---: | ---: |
| Median wall-clock time | 5.10 s | 1.05 s |
| Median processor time | 4.86 CPU s | 1.03 CPU s |
| Median utilization as a share of one core | 94.6% | 98.2% |
| Median peak resident memory | 52.8 MiB | 52.7 MiB |

Five fresh-process trials per method produced an identical report and label digest. Batch verification reduced wall-clock time by about 79% and used a similar amount of memory on this workload. The timing includes checkpoint staging, verification, graph construction and label generation. It excludes process startup and file export. See `performance.json` for the raw trials.

| Combined handoff benchmark, eight scripted sessions | Separate batch and memory audit | One shared replay |
| --- | ---: | ---: |
| Median wall-clock time | 1.73 s | 0.88 s |
| Median processor time | 1.61 CPU s | 0.83 CPU s |
| Median peak resident memory | 52.7 MiB | 51.1 MiB |

The combined handoff staged the checkpoint once per replicate and loaded each session ledger once. Across five fresh-process trials per method, the reports, labels and memory audit had identical digests, including all seven memory links. Median wall time fell by about 49%. This comparison includes both handoffs and excludes startup and file export. The raw trials are in `combined-performance.json`.

## Lab and team handoff

`Lab-run-and-team-handoff.md` has the benign Qwen command, the expected memory link and graph checks, and a message for Leen and Karim. Graph and label compatibility was exercised locally through their code. Their separate review of the fresh lab capture is still pending.

Implementation is in local commits `eb99a72` and `e5ef1e2` on `feature/week8-batch-validation`.
