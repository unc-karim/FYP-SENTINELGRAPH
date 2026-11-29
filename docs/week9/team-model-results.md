# Week 9 forecast review using Karim's trained models

The remaining team model evaluation was completed on 29 November 2026. The
review tool consumed the original saved probabilities from five seeds per
configuration. The rule uses seed disagreement to request review of a forecast.
The same ensemble also supplies an alert value. Evaluation uses a three-action
horizon and a 20% review budget fitted on validation. Horizons one and five and
budgets 10% and 40% are recorded as sensitivity checks.

## Source and selection

The source is [Karim's shared experiment folder](https://drive.google.com/drive/folders/1PyEJMLNRS3U6lVAgQLe4LJg_nMDS-70Z).
Its notebook names the dynamic bundle and records SHA-256
`876ceb02c2c1238223a1f569b244bb41522e38189b7e5997ff2931d06f8cc845`.
The downloaded bundle matches that digest. It contains the original native and
scripted sample tables. The sample loader and group-split function match the
repository's current implementations. Prepared metadata uses `transfer=False`,
matching the original saved training invocation.

| Configuration | Original code identifier | Eligible rows per seed | Epochs | Why included |
|---|---|---:|---:|---|
| Native L4-flow | `0120e85`, `d97457cfaa315fe8` | 3,333 | 40 | Highest mean projected validation AP at horizon three in the supplied native comparison |
| Scripted L4-flow-pool-static | `0120e85`, `d97457cfaa315fe8` | 56,222 | 25 | Earlier nominated scripted configuration, retained for continuity |
| Scripted L4-static-b1 | `33017b9`, `49839919f729ccaa` | 56,222 | 25 | Highest mean projected validation AP at horizon three in the updated scripted comparison |

Every configuration uses seeds 7 through 11. Model selection uses the supplied
validation results. Test outcomes were examined after choosing the additional
scripted configuration. The two scripted configurations share the same sample
manifest. Every B1 training summary binds that manifest's digest. Native has
its own original manifest. Each model retains its original labels and splits.

## Results at equal review counts

Each row below compares ranking methods on the same saved forecast windows.
The offline diagnostic reviews the first 20% of windows by each method's score.
Unknown targets count toward workload and stay outside error counts.

| Model and partition | Total windows | Known targets | Reviewed windows per method | Known errors in all windows | Errors flagged by disagreement | Errors flagged by confidence |
|---|---:|---:|---:|---:|---:|---:|
| Native L4-flow, familiar test | 526 | 494 | 105 | 132 | 58 | 44 |
| Native L4-flow, held-out family | 1,002 | 950 | 200 | 316 | 105 | 111 |
| Scripted L4-flow-pool-static, test | 11,018 | 6,553 | 2,203 | 402 | 402 | 402 |
| Scripted L4-static-b1, test | 11,018 | 6,553 | 2,203 | 139 | 139 | 133 |

On the familiar native sample, disagreement ranks 14 additional known errors
within the fixed review count. On the held-out family, confidence ranks six
additional errors. The earlier scripted model produces a tie. On the newer
context model, disagreement ranks six additional errors. These are forecast
window counts. Several windows can refer to one resource incident.

Both review rules use the same ensemble probabilities and alert threshold in
each comparison. The different total error counts between the scripted models
come from those models' different forecasts and fitted alert thresholds.
Their errors cannot be treated as one common set. Reviewing a flagged forecast
requires a person or another review process to establish its final decision.

The [native comparison figure](karim/native/overview.png) and
[scripted B1 figure](karim/scripted-b1/overview.png) show the equal-count results
alongside the achieved workload of the frozen rules.

## Results from validation-fitted rules

The deployable rule fits its cutoffs using validation and applies those cutoffs
to later forecasts. The 20% target applies to validation. A changed score
distribution can change the fraction selected on test.

| Model and partition | Disagreement workload | Confidence workload | Disagreement errors flagged | Confidence errors flagged |
|---|---:|---:|---:|---:|
| Native familiar test | 22.6% | 16.7% | 72 | 17 |
| Native held-out family | 30.9% | 9.0% | 154 | 30 |
| Earlier scripted test | 17.8% | 18.0% | 402 | 402 |
| Scripted B1 test | 18.9% | 19.2% | 139 | 133 |

Workload gives each run equal total weight. Accuracy rates give each run equal
weight among its known targets. The diagnostic in the previous table uses
equal raw reviewed counts and also records run-weighted rates in JSON. The
different denominators explain why those workload rates differ.

The paired scenario-group bootstrap uses 2,000 draws with fixed rules and
model predictions. For the newer scripted model, the difference in retained
known-error rate has a 95% interval from -0.244 to 0.000 percentage points.
That interval includes a tie. Native evaluation has ten familiar groups and
nine held-out groups. The held-out partition represents one family.

There are 4,465 unknown scripted test windows at horizon three. A zero count
of unreviewed known errors leaves those unknown windows unresolved. In the
newer scripted model the disagreement rule flags at least one positive window
for every one of the 24 resource incidents with a positive window. If future
integration held flagged alerts for review, all 24 would require that review.
The current export provides the alert and review flag together.

## Processing cost

Seven serial timing trials measured alignment, ensemble mean and deviation,
and applying the fitted rules to all three horizons. Python allocation tracing
was active during the trials. The measurements reuse saved probabilities.

| Configuration | Rows | Median local time | Maximum traced allocation |
|---|---:|---:|---:|
| Native L4-flow | 3,333 | 0.362 s | 2.01 MiB |
| Scripted L4-flow-pool-static | 56,222 | 5.379 s | 30.77 MiB |
| Scripted L4-static-b1 | 56,222 | 3.833 s | 30.77 MiB |

Timing varies with host load. The B1 trials ranged from 1.932 to 5.537 seconds.
These measurements cover review postprocessing. Generating the five input
forecasts adds the existing models' inference cost. The recorded allocation
peak covers Python-traced allocations and has a narrower scope than process
resident memory. Raw timings, CPU times and the environment are retained in
the per-configuration `timing.json` files.

## Verification and handoff

An independent readback reproduced all 105 supplied projected metric rows
across the fifteen seed outputs. It checked 1,736,655 probability values, exact
eligible row identities, group split isolation, ensemble means and deviations,
targets, flags at all three budgets and horizons, validation workload, and the
primary error counts. Applying the frozen rules without labels reproduced
347,331 budget-tagged output rows and preserved their original fit provenance.

The reviewed native evidence archive and the native tables used in these model
exports have different execution identities. The earlier 72-event direct-read
audit describes its own captured archive. These forecast results use the
targets saved with Karim's exports. A fresh model run was unnecessary for this
evaluation because the original per-seed probabilities and matching tables
were available.

The final ZIP contains the original prediction files, summaries, metrics,
sample tables, prepared metadata and full review outputs, together with the
independent readback script. The source download manifest records file hashes
and Drive links. The repository stores summary evidence in [karim/](karim/).
The CLI commands in the main [handoff guide](README.md) reproduce evaluation.

## What to say in the presentation

- “I finished the comparison using Karim's actual saved model predictions. I
  checked that all five seeds used matching data and the original split.”
- “I compared disagreement with the model's confidence at the same number of
  reviewed forecasts. Disagreement found more errors on familiar native cases,
  and confidence found more on the held-out family.”
- “On the newer scripted context model, disagreement flagged all 139 known
  errors, while confidence flagged 133. The unknown windows remained unknown.”
- “The method is useful for deciding what needs attention. The results also
  show its cost. A validation budget of 20 percent can grow on unfamiliar data,
  so I report the actual workload alongside the error counts.”
- “I checked the original metrics and recalculated the review flags directly
  from the saved probabilities. The tool can now apply the fitted rules when
  labels are unavailable, which is how a future run would use it.”
