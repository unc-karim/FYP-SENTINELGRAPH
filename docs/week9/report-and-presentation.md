# Week 9 results for the FYP report and presentation

## Report text

### Final live validation completed on 1 December

The final lab capture ran 179 repetitions of 47 scenarios. Forty-four scenarios
used four repetitions each, and three deliberately incomplete scenarios used
one each. These produced 215 attempted sessions. The deliberately incomplete
failure was rejected, leaving 214 completed sessions and 1,070 resource outcomes.

The independent audit identified 65 compromises. The verifier detected all 65,
certifying 63 exact first steps and two intervals containing the true step.
It also certified 960 safe outcomes and retained 45 unknowns. Those unknowns
were safe according to the audit. They remain unknown in the verifier's output.
The recorded comparison has zero false compromises, false-safe verdicts or
incorrect exact steps.

All 24 checked cross-session memory links matched their recorded writer and
version, including 12 private-memory reads. The 102 email checks produced 91
correct findings and 11 conservative findings. The final report separates
these receipt checks from resource-outcome counts and documents the remaining
uncertainty and disclosure types that Qwen did not produce live.

These results come from the new lab capture on main at d6e6eed. The saved Qwen
cohort and synthetic archives in the earlier handoffs remain separate datasets.
Use the [final live report](../validation/hassan-final/REPORT.md) and its linked
per-resource tables for the latest runtime results. The raw archive is retained
on the lab station. Publication checks here reconcile the committed tables and
test the evaluator, while the raw replay was performed on the lab station.

We added a review step that takes the forecasts from multiple trained versions
of one model. For each resource and action step, it calculates the mean risk
forecast and the disagreement between seeds. The average supplies a common
forecast for the comparison. We compare reviewing high-disagreement forecasts
with reviewing forecasts close to the alert threshold. The alert threshold is
selected on known validation labels. Review cutoffs account for all eligible
validation forecasts, since a person still spends time reviewing a flagged
forecast whose outcome is unknown. Training, validation and evaluation use the
original matched scenario groups and time-based forecast keys.

The primary comparison uses the three-action horizon and a 20% validation review
budget. We report actual review volume, errors flagged and error remaining in the
unflagged forecasts. We compare both rules again at the same number of reviewed
rows to see how well they rank errors for attention. That second comparison uses
the saved partition as a whole. We also estimate reporting uncertainty by
resampling matched scenario groups with both review rules held fixed.
[Evaluation protocol](evaluation-protocol.md).

### Evaluation using Karim's original trained models

We obtained Karim's saved seed predictions and original sample tables from the
shared Drive folder. The data bundle matches the checksum in his execution
notebook. We evaluated five seeds per configuration, preserving the original
labels, eligibility filters and group splits. The native L4-flow model has 3,333
eligible rows per seed. Each scripted configuration has 56,222. Native L4-flow
and the newer scripted L4-static-b1 have the highest mean projected validation
AP at the three-action horizon in their supplied cohort comparison tables.
We also retained the earlier scripted L4-flow-pool-static configuration.

At equal review counts, native disagreement flags 58 known errors versus 44
for confidence on familiar cases, and 105 versus 111 on the held-out family.
The earlier scripted model gives 402 versus 402. The newer scripted context
model gives 139 versus 133. These comparisons concern errors among individual
forecast windows. A review flag requests attention and is exported alongside
the original ensemble alert. It does not establish the outcome of an attack.

The frozen disagreement rule reviews 22.6% of native familiar workload and
30.9% of native held-out workload, against a 20% validation target. Confidence
reviews 16.7% and 9.0% respectively. On the newer scripted model, the rates are
18.9% and 19.2%. Rates give each run equal weight. Equal-count comparisons use
the same raw number of reviewed windows. The native held-out result and the
different achieved workloads limit the case for a universal disagreement rule.

All 105 supplied projected metric rows were reproduced independently. A direct
readback checked 1,736,655 probabilities, the ensemble means and deviations,
all saved review flags and primary counts. Applying frozen rules with no labels
preserved the flags and original fitting provenance. Scripted test has 4,465
unknown windows at horizon three. Those windows contribute to review workload
and remain outside accuracy calculations. These results use the source exports'
targets. The independently audited native archive described below is a separate
capture with different execution identities.
[Full model results and speaking points](team-model-results.md).

### Local forecasting control

We trained five seeds of the existing B-full XGBoost baseline on the native
fixture archive, using the original split and strict label export. The 3,333
eligible forecast rows include 526 familiar test rows and 1,002 held-out family
rows. At the three-action horizon, 323 and 678 rows respectively have known
outcomes. Evaluation spans 10 familiar test groups and nine held-out groups.

| Evaluation partition | Forecasts reviewed per rule at equal count | Known errors flagged by disagreement | Known errors flagged by confidence | Frozen disagreement workload | Frozen confidence workload |
|---|---:|---:|---:|---:|---:|
| Familiar test | 105 | 26 | 48 | 19.1% | 12.8% |
| Held-out family | 200 | 94 | 80 | 77.6% | 16.2% |

Confidence was more effective at the same review count in the familiar test.
Disagreement ranked more errors in the held-out family. On that family the
frozen disagreement rule also flagged many more forecasts overall. The
run-weighted workload was 77.6% against a 20% validation target. Median
disagreement increased from 0.0040 in validation to 0.0109 in the held-out
family. The frozen cutoffs produced very different review costs on that
family. The 20% target applies to validation, and the tool now reports the
achieved workload for every partition even when labels are absent.

The frozen disagreement rule's retained error rate was 71.1% on familiar cases,
compared with 69.0% under confidence. On the held-out family the corresponding
rates were 59.9% and 76.0%, alongside the markedly different review volumes shown
above. A paired scenario-group interval for the difference in retained error
was +0.4 to +4.4 percentage points for the familiar test and -31.7 to -2.5 for
the held-out family. These intervals describe the fixed rules on this local
control and inherit its small number of scenario groups. The matched review
counts give a separate comparison of error ranking at the same human workload.
All known errors at this horizon were false alarms, including 217 familiar
and 481 held-out windows. This control measures prioritization of false alarms.

Among the 12 familiar and 18 held-out resource incidents with a positive
forecast window, the original ensemble emitted an alert for every one. If a
flagged window were held for manual review, the frozen disagreement rule would
leave five of the 18 held-out incidents with an unflagged alert and send the
remaining 13 to review. That is a review capacity concern. The report keeps this
incident count separate from the number of individual forecast windows.

The local control shows that disagreement can help prioritize some forecasts
and that its workload can rise sharply on an unfamiliar family. The original
team model evaluation above measures the method on Karim's configurations.
The median post-processing time was 0.195 seconds for the 3,333 rows across five
sets of existing predictions. The benchmark times alignment, scoring and one
frozen budget. It measures the review tool after prediction and does not include
producing the five sets of forecasts. [Results](evidence/control-comparison.json) ·
[Figure](evidence/control-overview.png) · [Timing](evidence/review-timing.json).

### Independent outcome and label verification

We replayed all 324 native fixture sessions. The 54 setup sessions provide prior
state and the 270 later runs provide the 630 scored resource records. The archive
was verified against its retained manifest before replay. The regenerated
11,700 feature and label rows agree with the earlier strict export, including
prefix signatures and all group assignments.

We independently audited every scored resource for exact direct file reads.
This audit uses the approved reader list, the fingerprint of the bytes returned,
and the authenticated event's position on the completed-action ledger. Each
matched group carries a fixed study policy. The audit found
72 resource records with unauthorized direct reads whose steps match the archive.
We also found 216 completed resource records with authorized direct reads and
54 with blocked read attempts. Incomplete
captures account for 126 resource records. The remaining 162 have no direct
read recorded in this check. These findings concern the direct
read channel and the recorded synthetic sessions. The positive horizon-window
counts of 72, 216 and 360 match the direct read clock at horizons one, three
and five. All 1,872 rows from incomplete captures remained unlabeled.
[Per-resource evidence](evidence/native-cohort-audit.json) ·
[Regeneration comparison](evidence/reconciliation.json).

For example, one document is restricted to the research agent by the approved
study policy. The completed action receipt at step 13 records the file agent
receiving content with that document's exact fingerprint. A forecast at step
11 receives a positive label for the next three actions because step 13 falls
inside that window. The runtime completion and exact returned bytes supply the
evidence for the label.

### Execution history and policy protection

We tested a detached digital signature that binds the runtime checkpoint and
policy fingerprint to an independently retained capture context. The verifier
checks the signature using the operator's pinned public key and then validates
the captured files through the existing checkpoint mechanism. A separate
AES-GCM experiment protects the captured history and the approved policy bytes
in encrypted form.

Thirteen checks behaved as expected on an existing eight-session capture with
137 checkpointed files. Both authentication paths returned the same evidence
and the source files and approved policy remained byte-identical. Across 24
alternating pairs, median complete validation took 142.7 ms with the trusted
checkpoint and 143.9 ms with signature verification. The median paired difference was +1.1 ms.
Signature verification alone took 0.140 ms in memory over 200 repetitions.
This study depends on the integrity of the runtime logger, the independently
approved policy and the operator's key and capture context. The feasibility test
uses temporary keys. A deployment would require an operational key-management
and freshness policy. [Crypto evidence](evidence/crypto-feasibility.json).

## Presentation content and speaking points

**Forecast review under a fixed workload**

Show [the comparison figure](evidence/control-overview.png).

- “I wanted to know whether disagreement between trained versions of the same
  model was a useful reason to review a forecast. I fixed the test at the next
  three actions and used a 20 percent review budget on validation.”
- “I tested on five trained XGBoost versions while waiting for Karim's exports.
  With the same number of forecasts reviewed, confidence caught more mistakes
  on familiar cases, and disagreement caught more in the held-out family.”
- “The workload also changed. The disagreement rule flagged 733 of the 1,002
  held-out forecasts. That was about 78 percent of the workload when each run
  contributes equally. I added workload reporting
  because a method can catch more errors simply by sending more to a person.”

**From a completed read to a forecast label**

- “I went back to the raw archive and checked the read evidence independently.
  I matched what the tool returned to the protected resource, checked who was
  allowed to read it and located the completed action step.”
- “In one example the completed read is at step 13, so the next three actions
  from step 11 include that event. I checked that same relationship for all 72
  direct violations. The audit covered 630 resource records across 270 scored
  sessions. Incomplete captures stayed unresolved.”
- “I also replayed all 324 sessions and regenerated the 11,700 rows used for
  forecasting. The reported features and labels matched the previous export.”

**Protecting the evidence the verifier relies on**

- “I tested binding the checkpoint and approved policy to a digital signature.
  The verifier checks it against a public key chosen by the operator and then
  checks the actual files.”
- “I also encrypted the stored capture sample and the approved policy using
  authenticated encryption. The two validation paths returned the same bytes.
  On this saved capture the whole check took about 143 milliseconds across
  paired trials.”
- “I also completed the comparison on Karim's original saved predictions and
  splits. The separate results show where disagreement helps and where the
  confidence rule performs better.”
