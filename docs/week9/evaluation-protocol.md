# Forecast review evaluation protocol

The question is whether variation across saved training seeds helps prioritize
incorrect forecasts for review. Evaluate one model configuration at a time using
the exact prediction, feature, label and split files supplied with that
configuration. Freeze the primary comparison at a three-action horizon and a
20% review budget before inspecting test results. Evaluate horizons 1 and 5 and
budgets 10% and 40% as sensitivity checks.

Fit the ensemble alert threshold using F1 on known validation labels, with each
run contributing equal weight. Fit disagreement and confidence review cutoffs
on every eligible validation prediction, including unknown labels. Confidence is
distance to the same alert threshold. Keep tied scores together at cutoff
selection. Apply the frozen rules to test and held-out family partitions.

Report review workload on all eligible rows and accuracy on known labels.
Report the counts of unknown forecasts flagged, errors flagged, correct
forecasts flagged, missed events left unflagged and false alerts left unflagged.
Every run has equal total weight within each reported population. Allow undefined
rates when a denominator is empty. A *review* decision refers to manual attention
and does not change the underlying forecast or the verifier's label.

Two methods can exceed or fall short of the same validation budget by different
amounts on test. Report actual workload and retained error side by side. Also
compare their offline rankings at the same number of reviewed rows, using a
stable identity-based tie order. That comparison is descriptive and uses the
whole saved partition. Use the validation-fitted rules for future predictions.

For the primary frozen comparison, resample complete matched scenario groups
with the same draws for both methods. Retain each run's original weight and use
2000 paired draws. Report 95% percentile intervals when at least five groups
are present and the rate is defined in at least 95% of draws. Inferences are
conditional on the trained models, fixed rules and cohort. The native held-out
partition contains one scenario family, so it tests generalization to that
family. Lower retained error is only informative together with review workload,
coverage and the number of detectable errors.

## Local control declared before scoring

Train the existing B-full XGBoost configuration on the previously archived
strict native tables with seeds 7, 8, 9, 10 and 11. Preserve the original matched
group split, eligible row filter and run-equal weights. Use train for model fit
and the original native validation partition for Platt calibration and rule
selection. Project scores across the three horizons using the existing
projection. Save per-seed forecasts before evaluation. Report the same fixed
comparison above whether the result favors disagreement, confidence, or neither.
This control measures one local trained baseline. Karim's saved model
configurations require their own original prediction and sample exports.

Related methods and their supporting sources are
[selective classification](https://papers.neurips.cc/paper_files/paper/2017/hash/4a8423d5e91fda00bb7e46540e2b0cf1-Abstract.html),
[deep ensemble uncertainty](https://arxiv.org/abs/1612.01474) and
[uncertainty under dataset shift](https://proceedings.neurips.cc/paper_files/paper/2019/file/8558cb408c1d76621371888657d2eb1d-Paper.pdf).
