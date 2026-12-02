# Development screening (live validation partition)

Development result, not a generalisation estimate: the live validation partition (lineage d of the new live cohorts + the historical validation families) selects the epoch of arms E–Hm and every arm's thresholds, so these numbers are optimistic for all arms alike. The sealed test is not captured yet. Arms trained with 3 seeds (ensemble = seed-mean probability); frozen bundles A and B are the 1 Dec artefacts unchanged, with operating points re-derived on the same partition (same protocol for all).

Forecast rows: eligible rows with a known label (interval / unknown onsets censored), run-equal weights (each run sums to 1; "AP rows" = unweighted row-level AP, the metric the trainer uses to pick the epoch). At k = 5 the coverage requirement censors most rows of benign runs, so the weighted prevalence is high and AP must be read against it. AP 95 % CI: bootstrap over whole families. Precision / recall / FPR at the F1-optimal threshold and at the 5 % and 1 % FPR operating points. "Anticipated" = exact-onset compromises with an alert in [C − k, C); post-compromise alerts are never counted. The F1 threshold is the bundle's own (mean of the members' validation F1 thresholds); for A and B that is the threshold deployed on 1 Dec, so their F1 column is the shipped behaviour. The FPR thresholds are re-derived on this partition for every arm. XGBoost: not run (xgboost is not installed in the experiment environment).

## k = 1  (positives 107, prevalence 0.007, 419 runs)

| arm | AP [95 % CI] | AP rows | AUROC | F1-thr P / R / FPR | 5 % FPR: P / R / FPR | 1 % FPR: P / R / FPR | anticipated @5 % FPR |
|---|---|---|---|---|---|---|---|
| B frozen B1 (current default) | 0.008 [0.003, 0.016] | 0.007 | 0.560 | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.05 | 0.00 / 0.00 / 0.01 | 0/107 (0 %) |
| A frozen graph-only | 0.008 [0.004, 0.014] | 0.009 | 0.567 | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.05 | 0.00 / 0.00 / 0.01 | 0/107 (0 %) |
| registry rule | 0.104 [0.017, 0.233] | 0.152 | 0.864 | 0.13 / 0.76 / 0.03 | 0.13 / 0.76 / 0.03 | 0.00 / 0.00 / 0.00 | 91/107 (85 %) |
| C scripted + B1 | 0.028 [0.009, 0.075] | 0.049 | 0.780 | 0.02 / 0.62 / 0.19 | 0.02 / 0.02 / 0.01 | 0.02 / 0.02 / 0.01 | 5/107 (5 %) |
| D scripted + B1r | 0.276 [0.072, 0.747] | 0.465 | 0.918 | 0.42 / 0.61 / 0.01 | 0.10 / 0.82 / 0.05 | 0.34 / 0.61 / 0.01 | 99/107 (93 %) |
| E live, graph only | 0.085 [0.012, 0.228] | 0.085 | 0.844 | 0.41 / 0.15 / 0.00 | 0.12 / 0.19 / 0.01 | 0.12 / 0.19 / 0.01 | 20/107 (19 %) |
| F0 live + B1 (control) | 0.095 [0.019, 0.231] | 0.100 | 0.884 | 0.15 / 0.15 / 0.01 | 0.06 / 0.30 / 0.03 | 0.10 / 0.17 / 0.01 | 49/107 (46 %) |
| F live + B1r | 0.518 [0.227, 0.889] | 0.699 | 0.978 | 0.54 / 0.61 / 0.00 | 0.24 / 0.82 / 0.02 | 0.35 / 0.78 / 0.01 | 98/107 (92 %) |
| G scripted+live, graph only | 0.074 [0.017, 0.224] | 0.091 | 0.859 | 0.30 / 0.16 / 0.00 | 0.22 / 0.22 / 0.01 | 0.22 / 0.22 / 0.01 | 35/107 (33 %) |
| H scripted+live + B1r | 0.477 [0.201, 0.851] | 0.671 | 0.985 | 0.54 / 0.61 / 0.00 | 0.20 / 0.82 / 0.02 | 0.34 / 0.76 / 0.01 | 98/107 (92 %) |
| Hm H matched size | 0.358 [0.129, 0.683] | 0.578 | 0.972 | 0.43 / 0.76 / 0.01 | 0.15 / 0.78 / 0.03 | 0.34 / 0.76 / 0.01 | 96/107 (90 %) |

## k = 3  (positives 263, prevalence 0.031, 390 runs)

| arm | AP [95 % CI] | AP rows | AUROC | F1-thr P / R / FPR | 5 % FPR: P / R / FPR | 1 % FPR: P / R / FPR | anticipated @5 % FPR |
|---|---|---|---|---|---|---|---|
| B frozen B1 (current default) | 0.128 [0.034, 0.287] | 0.158 | 0.547 | 0.00 / 0.00 / 0.00 | 0.06 / 0.10 / 0.04 | 0.42 / 0.10 / 0.00 | 18/107 (17 %) |
| A frozen graph-only | 0.113 [0.032, 0.276] | 0.142 | 0.452 | 0.00 / 0.00 / 0.00 | 0.15 / 0.10 / 0.02 | 0.32 / 0.10 / 0.01 | 18/107 (17 %) |
| registry rule | 0.192 [0.039, 0.482] | 0.347 | 0.738 | 0.35 / 0.51 / 0.03 | 0.35 / 0.51 / 0.03 | 0.00 / 0.00 / 0.00 | 91/107 (85 %) |
| C scripted + B1 | 0.082 [0.032, 0.179] | 0.112 | 0.489 | 1.00 / 0.05 / 0.00 | 0.06 / 0.05 / 0.02 | 0.18 / 0.05 / 0.01 | 18/107 (17 %) |
| D scripted + B1r | 0.245 [0.099, 0.509] | 0.391 | 0.856 | 0.35 / 0.51 / 0.03 | 0.27 / 0.51 / 0.04 | 0.27 / 0.07 / 0.01 | 96/107 (90 %) |
| E live, graph only | 0.161 [0.060, 0.328] | 0.207 | 0.729 | 1.00 / 0.10 / 0.00 | 0.16 / 0.15 / 0.03 | 0.27 / 0.12 / 0.01 | 39/107 (36 %) |
| F0 live + B1 (control) | 0.143 [0.032, 0.320] | 0.181 | 0.625 | 1.00 / 0.09 / 0.00 | 0.14 / 0.16 / 0.03 | 0.26 / 0.11 / 0.01 | 46/107 (43 %) |
| F live + B1r | 0.409 [0.188, 0.734] | 0.609 | 0.923 | 0.36 / 0.51 / 0.03 | 0.29 / 0.59 / 0.05 | 0.50 / 0.32 / 0.01 | 103/107 (96 %) |
| G scripted+live, graph only | 0.153 [0.042, 0.346] | 0.224 | 0.673 | 1.00 / 0.10 / 0.00 | 0.36 / 0.13 / 0.01 | 0.36 / 0.13 / 0.01 | 39/107 (36 %) |
| H scripted+live + B1r | 0.393 [0.182, 0.728] | 0.617 | 0.921 | 0.37 / 0.51 / 0.03 | 0.31 / 0.59 / 0.04 | 0.50 / 0.32 / 0.01 | 103/107 (96 %) |
| Hm H matched size | 0.404 [0.195, 0.733] | 0.642 | 0.919 | 0.38 / 0.51 / 0.03 | 0.33 / 0.56 / 0.04 | 0.54 / 0.33 / 0.01 | 96/107 (90 %) |

## k = 5  (positives 342, prevalence 0.200, 179 runs)

| arm | AP [95 % CI] | AP rows | AUROC | F1-thr P / R / FPR | 5 % FPR: P / R / FPR | 1 % FPR: P / R / FPR | anticipated @5 % FPR |
|---|---|---|---|---|---|---|---|
| B frozen B1 (current default) | 0.255 [0.137, 0.461] | 0.161 | 0.570 | 0.00 / 0.00 / 0.00 | 0.58 / 0.04 / 0.01 | 0.58 / 0.04 / 0.01 | 18/107 (17 %) |
| A frozen graph-only | 0.204 [0.125, 0.376] | 0.163 | 0.375 | 0.00 / 0.00 / 0.00 | 0.38 / 0.04 / 0.02 | 0.66 / 0.04 / 0.01 | 18/107 (17 %) |
| registry rule | 0.804 [0.312, 0.972] | 0.557 | 0.881 | 0.99 / 0.76 / 0.00 | 0.99 / 0.76 / 0.00 | 0.99 / 0.76 / 0.00 | 91/107 (85 %) |
| C scripted + B1 | 0.278 [0.140, 0.509] | 0.166 | 0.618 | 0.26 / 0.97 / 0.70 | 0.24 / 0.04 / 0.03 | 0.54 / 0.04 / 0.01 | 18/107 (17 %) |
| D scripted + B1r | 0.885 [0.500, 0.985] | 0.650 | 0.958 | 0.98 / 0.79 / 0.00 | 0.80 / 0.79 / 0.05 | 0.95 / 0.79 / 0.01 | 96/107 (90 %) |
| E live, graph only | 0.344 [0.216, 0.556] | 0.300 | 0.711 | 0.30 / 0.96 / 0.57 | 0.29 / 0.07 / 0.04 | 0.61 / 0.06 / 0.01 | 39/107 (36 %) |
| F0 live + B1 (control) | 0.345 [0.205, 0.580] | 0.250 | 0.724 | 0.30 / 0.99 / 0.59 | 0.27 / 0.07 / 0.05 | 0.54 / 0.05 / 0.01 | 46/107 (43 %) |
| F live + B1r | 0.909 [0.541, 0.995] | 0.684 | 0.974 | 0.99 / 0.78 / 0.00 | 0.80 / 0.82 / 0.05 | 0.96 / 0.79 / 0.01 | 103/107 (96 %) |
| G scripted+live, graph only | 0.344 [0.202, 0.577] | 0.277 | 0.725 | 0.31 / 0.95 / 0.53 | 1.00 / 0.05 / 0.00 | 1.00 / 0.05 / 0.00 | 39/107 (36 %) |
| H scripted+live + B1r | 0.930 [0.584, 0.999] | 0.741 | 0.978 | 1.00 / 0.78 / 0.00 | 0.85 / 0.82 / 0.04 | 0.95 / 0.79 / 0.01 | 103/107 (96 %) |
| Hm H matched size | 0.931 [0.587, 0.998] | 0.713 | 0.980 | 1.00 / 0.78 / 0.00 | 0.82 / 0.80 / 0.04 | 0.98 / 0.79 / 0.00 | 101/107 (94 %) |

## Seed variability (single seeds, live validation AP)

| arm | train runs | AP k=1 mean ± sd | AP k=3 mean ± sd | AP k=3 range | AP k=5 mean ± sd | best epochs |
|---|---|---|---|---|---|---|
| C | 1050 | 0.030 ± 0.004 | 0.092 ± 0.020 | 0.080–0.116 | 0.288 ± 0.023 | 23, 21, 22 |
| D | 1050 | 0.300 ± 0.057 | 0.261 ± 0.038 | 0.227–0.303 | 0.886 ± 0.006 | 25, 22, 20 |
| E | 869 | 0.080 ± 0.005 | 0.151 ± 0.002 | 0.148–0.153 | 0.328 ± 0.017 | 3, 2, 1 |
| F0 | 869 | 0.070 ± 0.029 | 0.146 ± 0.004 | 0.141–0.148 | 0.327 ± 0.039 | 3, 10, 1 |
| F | 869 | 0.452 ± 0.049 | 0.396 ± 0.012 | 0.383–0.406 | 0.907 ± 0.033 | 22, 17, 18 |
| G | 1919 | 0.058 ± 0.030 | 0.150 ± 0.014 | 0.134–0.160 | 0.337 ± 0.009 | 23, 21, 14 |
| H | 1919 | 0.391 ± 0.056 | 0.394 ± 0.014 | 0.378–0.405 | 0.925 ± 0.006 | 25, 24, 7 |
| Hm | 913 | 0.311 ± 0.027 | 0.386 ± 0.013 | 0.372–0.394 | 0.933 ± 0.007 | 25, 6, 3 |

## Shortlist (PROTOCOL.md section 3, rule 2)

Screening metric = ensemble live-validation AP at k = 3. Main hypotheses F and H, plus the best other trained arm: **Hm** (0.404). Shortlist: F, H, Hm — retrained with seeds 7–16 before the recommended system is chosen (rule 3).

Against the current default B (AP k=3 0.128): A -0.014, rule +0.065, C -0.046, D +0.117, E +0.033, F0 +0.016, F +0.281, G +0.026, H +0.265, Hm +0.276.

No change is promoted from this screening: the production default remains B until the sealed test.
