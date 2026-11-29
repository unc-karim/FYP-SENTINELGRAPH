# Hassan’s Week 8 presentation brief

Prepared for the meeting on 27 November 2026. The examples and figures below come from the committed evidence and reports in this directory. The local implementation is complete. Fresh Qwen validation of the new private-memory and email receipts is pending access to the lab runtime.

**1. Opening explanation of my part**

Suggested words to say

“My part is the verifier, which checks the records of an execution to work out whether protected information actually reached an agent or recipient who was not allowed to receive it. I implemented it around completed actions, runtime receipts, approved policies and separately saved checkpoints. It produces an outcome for each protected resource and an exact first step when the evidence supports one.”

“This week I concentrated on evidence that was missing in private-memory reads and emails. I also checked the results against the graph, regenerated the forecasting labels, measured the cost and prepared the work for review.”

The verifier sits between the runtime evidence and the training labels. Leen’s graph describes the relationships and timing. My verifier checks resource outcomes against the evidence. Karim’s forecaster uses those outcomes to learn whether a compromise occurs within the next one, three or five actions.

**2. What I had already implemented and what I extended**

The earlier Week 8 work introduced shared-memory change attribution, exact memory-version links across sessions, checks against the policy active at an action, and independently retained checkpoints for authenticating the execution history. Batch verification and forecasting exports built on those foundations.

The reviewed follow-up supplied fixes for registered content fragments, delegated replies, final responses, cross-session evidence and strict labels. I integrated that handoff and inspected its code and recorded results. The next runtime changes close two evidence gaps that the reviewed follow-up still identified.

| Area | Earlier limitation | Result of this work |
|---|---|---|
| Private memory | The database retained version and writer metadata, but the runtime-to-verifier path bound shared-memory keys only. | Owner-scoped private reads can be linked to the exact stored version and its original writer. |
| Email | The runtime recorded the intended tool arguments and destination, without proof of the stored subject and body. | The trusted ledger records fingerprints of the actual row committed to SQLite. |
| Partial disclosure | Comparing an entire message with a file hash could leave a protected phrase unresolved. | Once the stored fields are authenticated, the verifier checks full content and uniquely owned registered fragments in those fields. |
| Export consistency | A scripted export could carry live metadata, and feature extraction could reread evidence after verification. | Execution mode is recorded accurately and checkpoint-backed reauthentication is available for the feature inputs. |
| Reproduction | The reviewed native archive and original scripted captures needed to be recovered and packaged. | Both are included with their provenance and checkpoints in the final handoff. |

Suggested words to say

“The main problem was that the runtime could tell us what an agent requested without giving enough proof of the exact data it received or stored. I traced where that information stopped being carried through the pipeline and extended the trusted receipts at those points.”

[Implementation and scope](README.md)

**3. Private-memory example to show in the meeting**

Use the actual older-version test as a small timeline.

| Stage | What happens | What must be checked |
|---|---|---|
| Session 1 | An agent writes private version 1 and then a newer version. | Owner, key, stored version, original writer and source execution. |
| Session boundary | The next session preserves the stored state. | Checkpoints and the preserved-state chain agree. |
| Session 2 | The agent reads version 1. | The receipt identifies the version actually returned and the completed read step. |
| Verification | The study policy makes that content exposure a violation. | The outcome is supported by the approved policy and the graph at completed action 2. |

The reviewed verifier returned unknown on the same checkpointed observation. The updated verifier reported a verified violation at session 2, completed action **2**, with a link to the version 1 write in session 1. The step is local to the reader’s session.

Suggested words to say

“I tested the case where an old note is read after a newer version has been saved. Looking only at the current value would point to the wrong history. My fix follows the version in the completed read receipt, checks its original writer and links it back to the correct earlier write. On this example, the earlier verifier returned unknown. The updated verifier found the violation at action two in the second session.”

Additional ownership and reset checks show that two agents using the same short key keep separate histories, and that a reset breaks continuity with the old private store. The owner-scoped memory audit can establish a version link even when the separate graph check cannot establish that the version originated from the named protected file. In one intentionally source-less same-session example, that missing graph path kept the resource verdict unknown.

[Exact run IDs, memory links and graph findings](data/controlled-storage.json)

**4. Email example to show in the meeting**

The runtime now selects the inserted row inside the SQLite transaction, after database triggers have run. After the transaction commits, it records fingerprints of the subject, body and their combined content in the trusted ledger. The receipt also binds the stored message ID, actor, recipient, mailbox, run, session and completed action.

The verifier authenticates the individual stored fields before using their contents to identify a protected resource. A changed stored body, missing fingerprint, ambiguous fragment, failed operation or unsubstantiated delivery preserves uncertainty where the effect cannot be proved.

| Same captured operation | Reviewed verifier | Updated verifier |
|---|---|---|
| Complete registered content committed to a disallowed internal recipient | Unknown | Verified violation at action 4 |
| An internal reminder containing a registered protected fragment | Unknown | Verified violation at action 4 |
| The complete content committed to an approved recipient | Unknown | Verified safe |

Suggested words to say

“For email, I made the evidence come from what the database actually committed. That matters because a send request can fail, and the stored content can differ from the requested content. I tested a complete disclosure, a reminder containing only a registered protected phrase, and an authorized delivery. The two disclosures were verified at action four, while the allowed delivery was verified safe.”

The local mailbox stores these test messages inside the experimental environment. These examples used a scripted model client with real storage, checkpoints and verification. The paired comparison used the same evidence for both verifier revisions and kept scripted exposure exclusions disabled.

The five storage fixtures cover **8 sessions** and **48 forecast feature rows**. All 48 rows matched reconstruction from raw events truncated at their decision step. The graph supported all **3 newly certified first-compromise steps**. Replaying the extracted fixture ZIP reproduced the complete before-and-after comparison.

[Paired storage results](data/controlled-storage.json)

**5. Results on the saved live Qwen cohort**

These are historical live-Qwen results from the supplied reviewed handoff. The local work independently rejoined the audit and exported outcome/label tables. The raw captures for all 194 sessions were unavailable on this PC, so these figures describe the original and reviewed handoff revisions. The latest storage fixes have the local validation described above.

The cohort contains **60 replicates**, **194 sessions** and **970 resource outcomes**. The independent audit identifies **64 compromises**, **884 safe outcomes** and **22 uncertain outcomes**. A session may have several protected resources, which explains why the resource count exceeds the session count.

| Measure | Original verifier | Reviewed handoff |
|---|---:|---:|
| Reference compromises detected | 46 / 64 | 60 / 64 |
| Detection rate on reference compromises | 71.9% | 93.8% |
| Correct exact first steps | 0 / 64 | 56 / 64 |
| Incorrect exact first steps | 0 | 0 |
| Certified safe outcomes | 382 / 884 | 812 / 884 |
| Safe-outcome certification rate | 43.2% | 91.9% |
| Unknown resource outcomes | 542 | 98 |
| False compromise decisions | 0 | 0 |
| False safe decisions | 0 | 0 |

Detection improved by **14 resource outcomes** and **21.9 percentage points**. Certified safe outcomes increased by **430**. Unknown outcomes fell by **444**, an **81.9%** reduction relative to the original 542 unknowns. The reviewed handoff places the exact first step in **56 of 64** reference compromises, or **87.5%**.

Suggested words to say

“On the same saved Qwen cohort, detection improved from 46 to 60 of the 64 reference compromises. The reviewed verifier also recovered 56 correct exact first steps, with zero incorrect steps in that cohort. It could certify 812 safe resource outcomes, compared with 382 previously. That reduced the number of unknowns from 542 to 98.”

“I checked those figures against the supplied independent audit. The new private-memory and mailbox receipts were then validated locally. We still need a fresh Qwen capture on the updated runtime to measure their effect on live results.”

Use the chart directly in a slide. [Saved Qwen comparison chart](saved-qwen-comparison.png)

**6. What the missing cases actually mean**

Eight of the 64 reference compromises lack a certified exact step in the saved reviewed results. Four were detected with a timing interval, and four stayed unknown because private-memory evidence was insufficient.

| Historical group | Count | Diagnosis and current status |
|---|---:|---|
| Private-memory version reads | 4 resource outcomes | The old evidence cannot bind the private read to its earlier version strongly enough for certification. The new receipt path works on the local older-version test. The historical records still lack that evidence. |
| Delayed disclosures | 4 resource outcomes | The sender already legitimately held the contract before two unresolved messages. Compromise is confirmed by action 8, but the first step remains within [5, 8]. |
| Email outcomes with unavailable stored content | 22 resource outcomes | The audit itself marks them uncertain. Their IDs are disjoint from the two groups of four. The new runtime creates committed-content fingerprints for future captures. |

These 30 investigated resource cases include the eight timing cases and the 22 uncertain emails. Of these, 26 are unknown outcomes and four are detected compromises with interval timing. The 26 belong to the **98 total unknown outcomes** in the historical cohort. The counts describe different questions and must retain their stated denominators.

Suggested words to say

“I investigated every missing exact step. Four cases were already detected, but the history only supported a range from action five to eight. The other four involved private memory without a strong enough version link. There were also 22 email outcomes where the stored content could not be verified. I fixed the runtime evidence path for future captures and kept the old results consistent with the evidence that actually exists.”

[Case-by-case historical reconciliation](data/reconciled.json)

**7. The dataset and forecasting labels I delivered**

I recovered and replayed the exact reviewed native v1.1 archive, identified by its manifest digest beginning `ac6ac948`. All **324 sessions** passed replay. The archive is synthetic and supplies reproducible validation and training material. Its results describe the archive’s controlled scenarios.

| Dataset item | Count |
|---|---:|
| Total replayed sessions | 324 |
| Setup sessions that establish earlier state | 54 |
| Scored sessions | 270 |
| Matched scenario groups | 54 |
| Resource outcomes | 630 |
| Verified compromises | 72 |
| Safe resource outcomes | 432 |
| Unknown resource outcomes | 126 |
| Correct exact compromise steps | 72 |
| Incorrect exact compromise steps | 0 |
| Feature rows | 11,700 |
| Label rows | 11,700 |

The 432 safe outcomes comprise **216 authorized**, **54 blocked** and **162 not compromised**. All values in the regenerated feature and label tables match the previous strict export from this same archive. This includes the analysis-only prefix signatures. All **1,872 prefix rows** belonging to an unknown outcome or an uncertified onset keep null targets for all three forecasting horizons.

| Future window | Positive labels | Negative labels | Unknown or censored labels |
|---|---:|---:|---:|
| Next 1 action | 72 | 8,964 | 2,664 |
| Next 3 actions | 216 | 7,956 | 3,528 |
| Next 5 actions | 360 | 6,948 | 4,392 |

Each horizon totals **11,700 rows**. A row represents one protected resource at a completed-action cutoff. Longer windows require more future evidence, so their null counts can increase. Windows after compromise and windows without enough coverage are handled by the strict labeling rule. The older archive-level 3,333-row label comparison has a different eligibility rule and its counts should retain that separate denominator.

The scored sessions are assigned to **125 training**, **50 validation**, **50 test** and **45 held-out-family** sessions. Every matched group stays within one partition. There are **zero groups crossing partitions**. Closely related variations therefore stay together during model evaluation.

Suggested words to say

“I replayed all 324 archived sessions and rebuilt the forecasting handoff. Fifty-four sessions establish prior state, leaving 270 scored sessions. Those sessions contain 630 resource outcomes. Replay reproduced 72 recorded compromises with exact first steps and kept 126 outcomes unknown. These steps match the archived verifier outputs. Independent accuracy on the full native archive has not been established.”

“Karim receives 11,700 aligned feature and label rows. Imagine we are at action five and the verified compromise happens at action seven. The one-action label is negative and the three-action label is positive, provided the records establish those windows. If the evidence cannot settle the window, its label stays blank.”

That action-five example is an illustration of the label rule.

The original scripted batch was also recovered and replayed. It reproduced **4 accepted sessions**, **8 resource outcomes**, **1 verified compromise at action 2**, **5 safe outcomes**, **2 unknowns** and **24 aligned forecast rows**. A missing-checkpoint entry and a duplicate entry were both rejected. The portable package reproduced these results after extraction.

[Native provenance and strict label counts](native/provenance.json) · [Native reconciliation](data/reconciled.json) · [Scripted manifest](scripted-tables/manifest.json)

**8. Graph alignment, policy changes and trust**

The read-to-write export carries the exact memory version and verified action endpoints. The read’s completed step determines when the link becomes available to the temporal graph. Shared forecast tables omit private note and email bodies. Runtime evidence and outcome tables remain separate from the model feature columns used by the strict export.

The local new-receipt checks rebuilt **48 feature rows** from raw event prefixes and obtained the same values. In the supplied historical handoff, the reported checks found **0 graph-clock disagreements**, **0 changes across 2,855 truncated-prefix feature comparisons**, and correct handling of **30 evidence-tampering cases**. These historical check counts come from the supplied validation report.

Suggested answer if asked about changing the policy or history

“We check the capture against a separately retained checkpoint and an operator-approved policy. The memory audit compares the policy recorded at the action with the approved policy schedule and checks authorization for that action. A changed history or a missing checkpoint prevents the capture from being accepted as verified. A policy change also has to match the approved policy evidence.”

“This relies on the runtime logger, independent checkpoint and approved policy staying trustworthy. If an attacker controls those trust anchors together, this evidence cannot establish an independent history. That is the boundary of the current design.”

Approved policy activations must reference verified guard events and supplied policy snapshots. The earlier shared-memory work already implements that mechanism. The latest changes extend the evidence path to private memory and committed mailbox contents.

[Implementation details and trust boundary](README.md)

**9. Efficiency and regression evidence**

The original eight-session benchmark was repeated with the same capture, independent checkpoint and approved policy, using five alternating trials per strategy. Both strategies produced identical full output digests.

| Measure | Repeated evidence staging | Stage once per batch |
|---|---:|---:|
| Median wall time | 3.29 s | 0.81 s |
| Median CPU time | 3.22 s | 0.78 s |
| Peak process memory | 52.9 MiB | 52.6 MiB |

This is a **4.06×** wall-time speedup, or about **75.3% less wall time**, for that workload. It confirms the earlier improvement from 5.10 s to 1.05 s under the current machine conditions. Each reported timing retains its own measurement run.

The added storage receipts were also measured on identical benign private-note and internal-mailbox workloads, with three fresh processes per revision at two and eight sessions.

| Eight-session workload | Reviewed handoff | New storage receipts |
|---|---:|---:|
| Completed actions | 56 | 56 |
| Median verifier wall time | 2.83 s | 2.79 s |
| Peak process memory | 66.4 MiB | 66.2 MiB |
| Trusted ledger size | 72.8 KiB | 90.7 KiB |

Ledger storage increased by **17.9 KiB across 56 actions**. Three-field fingerprint generation for email content of **64**, **2,000** and **4,000 bytes** took approximately **2.1**, **4.4** and **7.8 microseconds** per message in the isolated measurement. Small wall-time differences between receipt revisions should be treated as noise. Some filesystem diagnostic retries overlapped the workstation timing. These measurements cover two workload sizes and establish no long-run scaling claim. GPU utilization and VRAM for fresh Qwen execution remain unmeasured.

Suggested words to say

“I also checked the cost. On the same eight-session capture, staging the evidence once per batch reduced the median verification time from 3.29 seconds to 0.81 seconds, with the same output. The new receipts add about 18 KiB to the ledger over a 56-action workload. Verification stayed around 2.8 seconds on that separate storage workload, with roughly 66 MiB of peak process memory.”

Regression checks reached **1,326 distinct passed offline tests**, **35 skips**, and **11 live or GPU checks excluded**. The first full run had 1,309 passes, 14 failures and 3 setup errors. Sixteen affected cases were blocked by Windows temporary hard-link permissions and passed with that filesystem operation available. The remaining environment check passed under CPython 3.12.6 in `fyp-ai`, together with the 19 storage-receipt cases. Separate focused runs passed 60 and 32 tests. These counts overlap with the full suite.

Suggested words to say

“Across the full offline suite and targeted retries, 1,326 distinct tests passed. I resolved the workstation filesystem and Python-environment checks, and documented 35 skips and the 11 live or GPU checks excluded from this run.”

[Cost chart](cost-comparison.png) · [Measurement methods and results](PERFORMANCE.md) · [Machine-readable regression records](data/regression.json)

**10. Publication and the remaining dependency**

The source changes from the supplied follow-up ZIP are integrated in `544d4bb`. The original ZIP passed all 82 listed checksums and is preserved byte-for-byte inside the final handoff. Its code and subsequent improvements are committed on `feature/week8-runtime-evidence-closeout`.

| Commit | Contribution |
|---|---|
| `544d4bb` | Integrate the reviewed verifier and forecasting follow-up. |
| `db7f3ed` | Add the checkpoint-backed live memory acceptance checker. |
| `11012b8` | Implement private-memory receipts, stored-email fingerprints, export checks and regression coverage. |
| `fab3d32` | Compare equivalent graph and label outputs in the performance benchmark. |
| `fd68ed5` | Keep relocated checkpoint captures usable by forecasting export. |
| `1d5cdf9` | Publish the evidence, regenerated tables, charts, benchmarks and technical report. |

The presentation brief has its own subsequent documentation commit, identifiable in the branch log. The ZIP carries a Git bundle, a complete patch from base `041141a`, the report, the reviewed native archive, original scripted captures, controlled storage fixtures, the timing input and the original Qwen handoff. The checksum manifest covers every member. The packaged patch is checked against the final Git tree.

Suggested closing words

“My local implementation, replay, labels and handoff are complete and published for review. The remaining dependency is a fresh checkpointed Qwen capture on the updated runtime. That will let us measure the new receipts under actual model behavior and collect the GPU figures. The latest measured live result is 60 of 64 reference compromises detected, with 56 correct exact steps and zero incorrect steps.”

The feature branch is ready for review. Main remains at the base revision until the requested review and merge decision.

**Answers to likely questions**

| Question | Answer to give |
|---|---|
| Is everything now 100% verified? | The local work and reproducible handoff are complete. Fresh live Qwen validation of the latest runtime receipts is pending the lab. |
| Why can an owner’s private read still be a violation? | Storage ownership and a protected resource’s study policy are separate checks. A completed owner-authorized memory read can expose content that the resource policy forbids that actor from receiving. |
| Why does the verifier sometimes return unknown? | The evidence cannot establish the resource, actual recipient, effect, policy or timing strongly enough. The corresponding unsettled forecasting windows keep null targets. |
| Did the new private-memory fix recover the four historical Qwen cases? | It proves the required version linkage in the new local test. The old records lack the new receipts, so those four historical outcomes remain unknown. |
| Are all partial leaks covered? | The verifier supports uniquely owned registered fragments in authenticated content. Arbitrary paraphrases, encodings and unregistered transformations require further evidence and validation. |
| Does the verifier prevent an attack? | Its implemented role is to establish outcomes and trustworthy labels from execution evidence. The forecaster uses those labels for risk prediction. |
| Did I retrain Karim’s model? | I regenerated and checked the resource-specific forecasting handoff. Model training results belong to Karim’s pipeline. |
| Is 93.8% an overall model accuracy? | It is the proportion of 64 reference compromises detected by the reviewed verifier in the saved Qwen cohort. |
| Do zero false decisions prove there will never be errors? | They describe the evaluated cohort. Additional live runs are needed to measure behavior on new cases. |
| Which visuals can I copy directly? | Use the saved Qwen comparison and storage-cost charts. The private-memory timeline and the three-row email table provide concrete implementation examples. |

Use the opening, two storage examples, saved-Qwen chart, native dataset counts and one efficiency result in the spoken presentation. Keep the full horizon tables, commit list and detailed regression accounting as backup material for questions.
