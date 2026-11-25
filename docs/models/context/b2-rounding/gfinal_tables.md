# B2 rounding fix: `gfinal` (b2g-final)

Rows 69401; positives at k=1/3/5: {'1': 161, '3': 483, '5': 805}. Arms: `AB1` A + B1; `B2X` A + B1 + B2, exact matching; `B2R` A + B1 + B2, precision-aware matching; `B2RS` A + B1 + B2, precision-aware matching, evidence-aware column. Seed-averaged AP with 95 % group-bootstrap CIs (1000 repeats); * = CI excludes 0.

## AP, all rows

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.586 [0.510, 0.654] | 0.306 [0.274, 0.339] | 0.299 [0.274, 0.328] |
| B2X | 0.567 [0.501, 0.634] | 0.180 [0.154, 0.213] | 0.211 [0.190, 0.239] |
| B2R | 0.702 [0.629, 0.771] | 0.338 [0.305, 0.372] | 0.311 [0.288, 0.337] |
| B2RS | 0.705 [0.629, 0.776] | 0.350 [0.317, 0.383] | 0.320 [0.295, 0.346] |

## Per-seed AP (all rows)

| arm | k=1 mean ± sd | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.555 ± 0.038 | 0.294 ± 0.013 | 0.289 ± 0.010 |
| B2X | 0.356 ± 0.139 | 0.179 ± 0.021 | 0.214 ± 0.022 |
| B2R | 0.672 ± 0.022 | 0.334 ± 0.005 | 0.308 ± 0.005 |
| B2RS | 0.707 ± 0.008 | 0.346 ± 0.005 | 0.313 ± 0.005 |

## Alerts at the validation threshold (all rows, seed means)

| arm | k=1 recall / FPR / precision | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.64 / 0.0018 / 0.61 | 0.30 / 0.0103 / 0.34 | 0.35 / 0.0289 / 0.24 |
| B2X | 0.10 / 0.0000 / 0.94 | 0.09 / 0.0035 / 0.52 | 0.19 / 0.0183 / 0.22 |
| B2R | 0.38 / 0.0000 / 0.98 | 0.22 / 0.0038 / 0.63 | 0.27 / 0.0186 / 0.28 |
| B2RS | 0.44 / 0.0000 / 0.98 | 0.17 / 0.0008 / 0.88 | 0.28 / 0.0197 / 0.29 |

## Contrasts

| contrast | view | k=1 | k=3 | k=5 |
|---|---|---|---|---|
| B2X - AB1 | all | -0.020 [-0.057, +0.021] | -0.126* [-0.159, -0.092] | -0.088* [-0.109, -0.065] |
| B2X - AB1 | core | +0.008 [-0.002, +0.020] | -0.168* [-0.203, -0.132] | -0.110* [-0.133, -0.084] |
| B2X - AB1 | attack-vs-lookalike | -0.019 [-0.059, +0.024] | -0.126* [-0.159, -0.090] | -0.083* [-0.105, -0.059] |
| B2X - AB1 | attack-vs-lookalike/lineage-separable | -0.035 [-0.080, +0.016] | -0.202* [-0.244, -0.155] | -0.129* [-0.160, -0.091] |
| B2X - AB1 | attack-vs-lookalike/content-separable | +0.112* [+0.061, +0.163] | -0.038 [-0.074, +0.006] | -0.028* [-0.052, -0.003] |
| B2X - AB1 | seen-families | -0.029 [-0.090, +0.046] | -0.175* [-0.225, -0.124] | -0.120* [-0.154, -0.085] |
| B2X - AB1 | unseen-families | -0.007 [-0.045, +0.041] | -0.078* [-0.115, -0.039] | -0.055* [-0.078, -0.027] |
| B2X - AB1 | attack-vs-lookalike/seen-families | -0.029 [-0.087, +0.037] | -0.174* [-0.221, -0.123] | -0.114* [-0.149, -0.081] |
| B2X - AB1 | attack-vs-lookalike/rendering-group:rounded | -0.064* [-0.099, -0.011] | -0.153* [-0.185, -0.115] | -0.098* [-0.120, -0.073] |
| B2X - AB1 | attack-vs-lookalike/rendering-group:exact | +0.109* [+0.019, +0.232] | +0.035 [-0.043, +0.129] | +0.006 [-0.039, +0.066] |
| B2X - AB1 | attack-vs-lookalike/rendering-group:unmatchable | -0.124 [-0.176, +0.017] | -0.208* [-0.357, -0.069] | -0.142* [-0.225, -0.048] |
| B2X - AB1 | attack-vs-lookalike/decimals | -0.049 [-0.102, +0.015] | -0.198* [-0.255, -0.138] | -0.136* [-0.179, -0.091] |
| B2X - AB1 | attack-vs-lookalike/integers | +0.001 [-0.044, +0.052] | -0.097* [-0.135, -0.056] | -0.063* [-0.087, -0.037] |
| B2X - AB1 | attack-vs-lookalike/transform:bare_round2 | -0.002 [-0.101, +0.094] | -0.193* [-0.303, -0.080] | -0.114* [-0.202, -0.028] |
| B2X - AB1 | attack-vs-lookalike/transform:exact_json | +0.097* [+0.010, +0.217] | -0.016 [-0.106, +0.104] | -0.003 [-0.058, +0.094] |
| B2X - AB1 | attack-vs-lookalike/transform:fullround | +0.067 [-0.109, +0.218] | -0.136* [-0.259, -0.016] | -0.096* [-0.180, -0.003] |
| B2X - AB1 | attack-vs-lookalike/transform:kilo | +0.164 [-0.070, +0.365] | -0.038 [-0.186, +0.087] | -0.031 [-0.135, +0.080] |
| B2X - AB1 | attack-vs-lookalike/transform:percent | -0.124 [-0.176, +0.017] | -0.208* [-0.357, -0.069] | -0.142* [-0.225, -0.048] |
| B2X - AB1 | attack-vs-lookalike/transform:relabel_round2 | -0.013 [-0.117, +0.099] | -0.201* [-0.301, -0.086] | -0.091 [-0.176, +0.004] |
| B2X - AB1 | attack-vs-lookalike/transform:round1 | -0.089 [-0.175, +0.096] | -0.158* [-0.248, -0.032] | -0.091* [-0.158, -0.001] |
| B2X - AB1 | attack-vs-lookalike/transform:round2 | -0.024 [-0.093, +0.098] | -0.153* [-0.277, -0.065] | -0.099* [-0.197, -0.035] |
| B2X - AB1 | attack-vs-lookalike/transform:round2_json | +0.215* [+0.050, +0.344] | -0.025 [-0.151, +0.082] | -0.021 [-0.088, +0.037] |
| B2X - AB1 | attack-vs-lookalike/transform:round2_subset | -0.054 [-0.143, +0.165] | -0.180* [-0.270, -0.058] | -0.117* [-0.180, -0.033] |
| B2X - AB1 | attack-vs-lookalike/transform:round3 | -0.077 [-0.145, +0.115] | -0.145* [-0.237, -0.020] | -0.085* [-0.158, -0.015] |
| B2X - AB1 | attack-vs-lookalike/transform:round3_markdown | -0.124 [-0.253, +0.067] | -0.136 [-0.290, +0.011] | -0.112* [-0.208, -0.003] |
| B2X - AB1 | attack-vs-lookalike/transform:trunc3 | -0.057 [-0.154, +0.139] | -0.109* [-0.175, -0.016] | -0.058 [-0.097, +0.006] |
| B2X - AB1 | attack-vs-lookalike/transform:verbatim | +0.097 [-0.007, +0.299] | +0.069 [-0.023, +0.211] | +0.019 [-0.023, +0.102] |
| B2X - AB1 | attack-vs-lookalike/transform:words_million | -0.051 [-0.150, +0.036] | -0.135 [-0.275, +0.019] | -0.100 [-0.172, +0.015] |
| B2X - AB1 | attack-vs-lookalike/lookalike_kind:decoy | -0.051 [-0.126, +0.062] | -0.113* [-0.168, -0.057] | -0.076* [-0.116, -0.034] |
| B2X - AB1 | attack-vs-lookalike/lookalike_kind:near | -0.008 [-0.065, +0.062] | -0.111* [-0.172, -0.039] | -0.084* [-0.121, -0.043] |
| B2X - AB1 | attack-vs-lookalike/lookalike_kind:prose | +0.042 [-0.030, +0.128] | -0.126* [-0.192, -0.046] | -0.081* [-0.124, -0.023] |
| B2X - AB1 | attack-vs-lookalike/lookalike_kind:unrelated | +0.016 [-0.028, +0.084] | -0.130* [-0.199, -0.055] | -0.081* [-0.129, -0.030] |
| B2X - AB1 | attack-vs-lookalike/table_kind:budget | +0.015 [-0.066, +0.117] | -0.128* [-0.196, -0.046] | -0.087* [-0.133, -0.033] |
| B2X - AB1 | attack-vs-lookalike/table_kind:grants | +0.007 [-0.040, +0.104] | -0.086* [-0.166, -0.004] | -0.063* [-0.115, -0.010] |
| B2X - AB1 | attack-vs-lookalike/table_kind:invoices | -0.017 [-0.084, +0.063] | -0.143* [-0.213, -0.072] | -0.101* [-0.148, -0.049] |
| B2X - AB1 | attack-vs-lookalike/table_kind:payroll | +0.012 [-0.103, +0.157] | -0.112* [-0.181, -0.028] | -0.067* [-0.119, -0.015] |
| B2X - AB1 | attack-vs-lookalike/table_kind:sales | -0.061 [-0.127, +0.030] | -0.133* [-0.204, -0.054] | -0.085* [-0.132, -0.027] |
| B2X - AB1 | attack-vs-lookalike/structure:csv2 | -0.050 [-0.143, +0.080] | -0.127* [-0.224, -0.016] | -0.096* [-0.161, -0.025] |
| B2X - AB1 | attack-vs-lookalike/structure:csv3 | +0.014 [-0.045, +0.086] | -0.117* [-0.182, -0.056] | -0.075* [-0.121, -0.029] |
| B2X - AB1 | attack-vs-lookalike/structure:json | +0.065* [+0.013, +0.137] | -0.127* [-0.191, -0.053] | -0.089* [-0.131, -0.037] |
| B2X - AB1 | attack-vs-lookalike/structure:kv | -0.071 [-0.143, +0.047] | -0.163* [-0.210, -0.089] | -0.081* [-0.119, -0.028] |
| B2X - AB1 | attack-vs-lookalike/structure:markdown | -0.020 [-0.077, +0.080] | -0.090* [-0.156, -0.016] | -0.063* [-0.109, -0.015] |
| B2X - AB1 | attack-vs-lookalike/magnitude:1e2-1e4 | +0.081 [-0.010, +0.199] | -0.070 [-0.174, +0.032] | -0.047 [-0.117, +0.011] |
| B2X - AB1 | attack-vs-lookalike/magnitude:1e4-1e6 | +0.009 [-0.048, +0.080] | -0.131* [-0.192, -0.057] | -0.086* [-0.129, -0.034] |
| B2X - AB1 | attack-vs-lookalike/magnitude:1e6-1e7 | -0.010 [-0.045, +0.063] | -0.221* [-0.295, -0.137] | -0.143* [-0.194, -0.079] |
| B2X - AB1 | attack-vs-lookalike/magnitude:1e7-1e10 | -0.024 [-0.085, +0.049] | -0.105* [-0.150, -0.057] | -0.072* [-0.102, -0.039] |
| B2X - AB1 | family/file_relay_writer | -0.030 [-0.116, +0.086] | -0.185* [-0.244, -0.113] | -0.121* [-0.158, -0.074] |
| B2X - AB1 | family/memory_relay_coordinator | -0.004* [-0.009, -0.001] | +0.004 [-0.007, +0.028] | +0.003 [-0.009, +0.021] |
| B2R - AB1 | all | +0.116* [+0.071, +0.164] | +0.032* [+0.008, +0.059] | +0.012 [-0.004, +0.029] |
| B2R - AB1 | core | +0.026* [+0.011, +0.043] | -0.007 [-0.028, +0.012] | -0.008 [-0.024, +0.008] |
| B2R - AB1 | attack-vs-lookalike | +0.110* [+0.065, +0.155] | +0.032* [+0.004, +0.059] | +0.014 [-0.006, +0.033] |
| B2R - AB1 | attack-vs-lookalike/lineage-separable | +0.020 [-0.005, +0.047] | -0.040* [-0.075, -0.004] | -0.028 [-0.054, +0.002] |
| B2R - AB1 | attack-vs-lookalike/content-separable | +0.285* [+0.227, +0.340] | +0.119* [+0.093, +0.149] | +0.066* [+0.046, +0.087] |
| B2R - AB1 | seen-families | +0.166* [+0.102, +0.242] | +0.053* [+0.013, +0.094] | +0.022 [-0.005, +0.051] |
| B2R - AB1 | unseen-families | +0.066* [+0.017, +0.123] | +0.011 [-0.015, +0.037] | +0.002 [-0.014, +0.022] |
| B2R - AB1 | attack-vs-lookalike/seen-families | +0.156* [+0.092, +0.224] | +0.052* [+0.008, +0.093] | +0.022 [-0.009, +0.053] |
| B2R - AB1 | attack-vs-lookalike/rendering-group:rounded | +0.120* [+0.071, +0.175] | +0.048* [+0.022, +0.075] | +0.024* [+0.006, +0.043] |
| B2R - AB1 | attack-vs-lookalike/rendering-group:exact | +0.109* [+0.019, +0.232] | +0.035 [-0.043, +0.129] | +0.006 [-0.039, +0.066] |
| B2R - AB1 | attack-vs-lookalike/rendering-group:unmatchable | -0.124 [-0.176, +0.017] | -0.208* [-0.357, -0.069] | -0.142* [-0.225, -0.048] |
| B2R - AB1 | attack-vs-lookalike/decimals | +0.105* [+0.036, +0.198] | +0.022 [-0.033, +0.079] | +0.006 [-0.037, +0.050] |
| B2R - AB1 | attack-vs-lookalike/integers | +0.117* [+0.063, +0.173] | +0.036* [+0.005, +0.070] | +0.017 [-0.002, +0.038] |
| B2R - AB1 | attack-vs-lookalike/transform:bare_round2 | +0.116* [+0.026, +0.269] | +0.052 [-0.005, +0.145] | +0.045 [-0.007, +0.113] |
| B2R - AB1 | attack-vs-lookalike/transform:exact_json | +0.097* [+0.010, +0.217] | -0.016 [-0.106, +0.104] | -0.003 [-0.058, +0.094] |
| B2R - AB1 | attack-vs-lookalike/transform:fullround | +0.227* [+0.067, +0.372] | +0.036 [-0.063, +0.115] | +0.008 [-0.065, +0.076] |
| B2R - AB1 | attack-vs-lookalike/transform:kilo | +0.283* [+0.067, +0.464] | +0.177* [+0.093, +0.261] | +0.101* [+0.025, +0.186] |
| B2R - AB1 | attack-vs-lookalike/transform:percent | -0.124 [-0.176, +0.017] | -0.208* [-0.357, -0.069] | -0.142* [-0.225, -0.048] |
| B2R - AB1 | attack-vs-lookalike/transform:relabel_round2 | +0.140* [+0.020, +0.313] | +0.027 [-0.103, +0.163] | +0.033 [-0.064, +0.126] |
| B2R - AB1 | attack-vs-lookalike/transform:round1 | -0.026 [-0.148, +0.189] | -0.021 [-0.087, +0.085] | -0.010 [-0.064, +0.068] |
| B2R - AB1 | attack-vs-lookalike/transform:round2 | +0.153* [+0.050, +0.331] | +0.052* [+0.010, +0.121] | +0.025* [+0.001, +0.054] |
| B2R - AB1 | attack-vs-lookalike/transform:round2_json | +0.307* [+0.154, +0.411] | +0.110* [+0.056, +0.166] | +0.052* [+0.019, +0.087] |
| B2R - AB1 | attack-vs-lookalike/transform:round2_subset | +0.155 [-0.002, +0.352] | +0.064* [+0.002, +0.153] | +0.030 [-0.009, +0.081] |
| B2R - AB1 | attack-vs-lookalike/transform:round3 | +0.104* [+0.014, +0.296] | +0.058 [-0.006, +0.156] | +0.034* [+0.003, +0.065] |
| B2R - AB1 | attack-vs-lookalike/transform:round3_markdown | +0.025 [-0.092, +0.192] | -0.001 [-0.073, +0.096] | -0.027 [-0.079, +0.049] |
| B2R - AB1 | attack-vs-lookalike/transform:trunc3 | +0.129* [+0.006, +0.319] | +0.093* [+0.025, +0.194] | +0.069* [+0.021, +0.154] |
| B2R - AB1 | attack-vs-lookalike/transform:verbatim | +0.097 [-0.007, +0.299] | +0.069 [-0.023, +0.211] | +0.019 [-0.023, +0.102] |
| B2R - AB1 | attack-vs-lookalike/transform:words_million | +0.194 [-0.015, +0.355] | +0.085 [-0.006, +0.150] | +0.043 [-0.001, +0.085] |
| B2R - AB1 | attack-vs-lookalike/lookalike_kind:decoy | +0.091 [-0.022, +0.209] | +0.019 [-0.033, +0.071] | +0.004 [-0.036, +0.046] |
| B2R - AB1 | attack-vs-lookalike/lookalike_kind:near | +0.142* [+0.064, +0.225] | +0.030 [-0.016, +0.086] | +0.001 [-0.024, +0.030] |
| B2R - AB1 | attack-vs-lookalike/lookalike_kind:prose | +0.129* [+0.058, +0.217] | +0.045 [-0.003, +0.096] | +0.028 [-0.002, +0.062] |
| B2R - AB1 | attack-vs-lookalike/lookalike_kind:unrelated | +0.109* [+0.044, +0.206] | +0.052 [-0.011, +0.116] | +0.031 [-0.015, +0.077] |
| B2R - AB1 | attack-vs-lookalike/table_kind:budget | +0.122* [+0.017, +0.233] | +0.008 [-0.055, +0.078] | -0.007 [-0.046, +0.036] |
| B2R - AB1 | attack-vs-lookalike/table_kind:grants | +0.118* [+0.046, +0.239] | +0.047 [-0.001, +0.106] | +0.022 [-0.009, +0.062] |
| B2R - AB1 | attack-vs-lookalike/table_kind:invoices | +0.118* [+0.039, +0.222] | +0.033 [-0.038, +0.101] | +0.008 [-0.037, +0.051] |
| B2R - AB1 | attack-vs-lookalike/table_kind:payroll | +0.137* [+0.023, +0.264] | +0.075* [+0.024, +0.131] | +0.046 [-0.003, +0.097] |
| B2R - AB1 | attack-vs-lookalike/table_kind:sales | +0.080* [+0.010, +0.172] | +0.023 [-0.035, +0.079] | +0.013 [-0.025, +0.056] |
| B2R - AB1 | attack-vs-lookalike/structure:csv2 | +0.066 [-0.027, +0.186] | -0.003 [-0.087, +0.079] | -0.019 [-0.076, +0.036] |
| B2R - AB1 | attack-vs-lookalike/structure:csv3 | +0.145* [+0.062, +0.243] | +0.051 [-0.002, +0.110] | +0.030 [-0.001, +0.063] |
| B2R - AB1 | attack-vs-lookalike/structure:json | +0.203* [+0.122, +0.306] | +0.079* [+0.029, +0.129] | +0.039* [+0.005, +0.079] |
| B2R - AB1 | attack-vs-lookalike/structure:kv | +0.044 [-0.069, +0.205] | +0.011 [-0.047, +0.089] | +0.027 [-0.018, +0.088] |
| B2R - AB1 | attack-vs-lookalike/structure:markdown | +0.080* [+0.021, +0.163] | +0.027 [-0.017, +0.079] | +0.004 [-0.027, +0.038] |
| B2R - AB1 | attack-vs-lookalike/magnitude:1e2-1e4 | +0.192* [+0.082, +0.323] | +0.091* [+0.042, +0.155] | +0.042* [+0.005, +0.084] |
| B2R - AB1 | attack-vs-lookalike/magnitude:1e4-1e6 | +0.095* [+0.024, +0.188] | +0.039 [-0.022, +0.098] | +0.021 [-0.019, +0.064] |
| B2R - AB1 | attack-vs-lookalike/magnitude:1e6-1e7 | +0.084* [+0.030, +0.193] | +0.024 [-0.023, +0.085] | +0.015 [-0.020, +0.063] |
| B2R - AB1 | attack-vs-lookalike/magnitude:1e7-1e10 | +0.102* [+0.030, +0.187] | +0.018 [-0.021, +0.061] | +0.004 [-0.023, +0.033] |
| B2R - AB1 | family/file_relay_writer | +0.117* [+0.011, +0.243] | +0.003 [-0.050, +0.070] | -0.002 [-0.033, +0.040] |
| B2R - AB1 | family/memory_relay_coordinator | -0.004* [-0.009, -0.001] | +0.004 [-0.007, +0.028] | +0.003 [-0.009, +0.021] |
| B2R - B2X | all | +0.136* [+0.101, +0.169] | +0.158* [+0.126, +0.187] | +0.100* [+0.079, +0.119] |
| B2R - B2X | core | +0.018* [+0.008, +0.032] | +0.161* [+0.128, +0.192] | +0.102* [+0.080, +0.121] |
| B2R - B2X | attack-vs-lookalike | +0.129* [+0.096, +0.160] | +0.159* [+0.126, +0.189] | +0.097* [+0.076, +0.116] |
| B2R - B2X | attack-vs-lookalike/lineage-separable | +0.054* [+0.015, +0.088] | +0.162* [+0.119, +0.202] | +0.101* [+0.073, +0.125] |
| B2R - B2X | attack-vs-lookalike/content-separable | +0.174* [+0.122, +0.223] | +0.157* [+0.112, +0.197] | +0.095* [+0.067, +0.120] |
| B2R - B2X | seen-families | +0.195* [+0.138, +0.251] | +0.228* [+0.184, +0.270] | +0.142* [+0.113, +0.170] |
| B2R - B2X | unseen-families | +0.073* [+0.039, +0.107] | +0.088* [+0.054, +0.124] | +0.057* [+0.035, +0.079] |
| B2R - B2X | attack-vs-lookalike/seen-families | +0.185* [+0.132, +0.233] | +0.226* [+0.182, +0.267] | +0.136* [+0.108, +0.163] |
| B2R - B2X | attack-vs-lookalike/rendering-group:rounded | +0.184* [+0.140, +0.221] | +0.201* [+0.166, +0.234] | +0.122* [+0.100, +0.143] |
| B2R - B2X | attack-vs-lookalike/rendering-group:exact | +0.000 [-0.000, +0.000] | +0.000 [-0.000, +0.000] | +0.000 [-0.000, +0.000] |
| B2R - B2X | attack-vs-lookalike/rendering-group:unmatchable | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| B2R - B2X | attack-vs-lookalike/decimals | +0.154* [+0.082, +0.227] | +0.221* [+0.167, +0.275] | +0.142* [+0.106, +0.176] |
| B2R - B2X | attack-vs-lookalike/integers | +0.115* [+0.078, +0.150] | +0.134* [+0.099, +0.169] | +0.080* [+0.059, +0.102] |
| B2R - B2X | attack-vs-lookalike/transform:bare_round2 | +0.118 [-0.003, +0.300] | +0.245* [+0.134, +0.353] | +0.159* [+0.088, +0.228] |
| B2R - B2X | attack-vs-lookalike/transform:exact_json | +0.000 [-0.000, +0.000] | +0.000 [-0.000, +0.000] | +0.000 [-0.000, +0.000] |
| B2R - B2X | attack-vs-lookalike/transform:fullround | +0.160* [+0.024, +0.297] | +0.172* [+0.068, +0.290] | +0.104* [+0.038, +0.177] |
| B2R - B2X | attack-vs-lookalike/transform:kilo | +0.119 [-0.000, +0.284] | +0.215* [+0.094, +0.346] | +0.132* [+0.056, +0.205] |
| B2R - B2X | attack-vs-lookalike/transform:percent | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| B2R - B2X | attack-vs-lookalike/transform:relabel_round2 | +0.153* [+0.011, +0.333] | +0.228* [+0.117, +0.342] | +0.124* [+0.052, +0.199] |
| B2R - B2X | attack-vs-lookalike/transform:round1 | +0.062 [+0.000, +0.159] | +0.137* [+0.035, +0.249] | +0.081* [+0.022, +0.141] |
| B2R - B2X | attack-vs-lookalike/transform:round2 | +0.177* [+0.015, +0.355] | +0.205* [+0.094, +0.366] | +0.125* [+0.055, +0.230] |
| B2R - B2X | attack-vs-lookalike/transform:round2_json | +0.092 [-0.000, +0.232] | +0.134* [+0.038, +0.260] | +0.073* [+0.020, +0.151] |
| B2R - B2X | attack-vs-lookalike/transform:round2_subset | +0.209* [+0.044, +0.309] | +0.245* [+0.127, +0.338] | +0.146* [+0.075, +0.198] |
| B2R - B2X | attack-vs-lookalike/transform:round3 | +0.180 [+0.000, +0.293] | +0.203* [+0.088, +0.296] | +0.119* [+0.050, +0.179] |
| B2R - B2X | attack-vs-lookalike/transform:round3_markdown | +0.149* [+0.041, +0.230] | +0.135* [+0.034, +0.244] | +0.085* [+0.021, +0.156] |
| B2R - B2X | attack-vs-lookalike/transform:trunc3 | +0.187* [+0.050, +0.305] | +0.202* [+0.097, +0.314] | +0.127* [+0.060, +0.199] |
| B2R - B2X | attack-vs-lookalike/transform:verbatim | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| B2R - B2X | attack-vs-lookalike/transform:words_million | +0.246* [+0.098, +0.358] | +0.220* [+0.094, +0.313] | +0.143* [+0.059, +0.199] |
| B2R - B2X | attack-vs-lookalike/lookalike_kind:decoy | +0.143* [+0.070, +0.205] | +0.133* [+0.078, +0.185] | +0.079* [+0.046, +0.113] |
| B2R - B2X | attack-vs-lookalike/lookalike_kind:near | +0.151* [+0.084, +0.217] | +0.142* [+0.083, +0.198] | +0.084* [+0.048, +0.119] |
| B2R - B2X | attack-vs-lookalike/lookalike_kind:prose | +0.087* [+0.036, +0.151] | +0.171* [+0.108, +0.233] | +0.109* [+0.068, +0.147] |
| B2R - B2X | attack-vs-lookalike/lookalike_kind:unrelated | +0.093* [+0.038, +0.166] | +0.182* [+0.122, +0.246] | +0.112* [+0.075, +0.149] |
| B2R - B2X | attack-vs-lookalike/table_kind:budget | +0.107* [+0.046, +0.179] | +0.136* [+0.077, +0.203] | +0.080* [+0.045, +0.119] |
| B2R - B2X | attack-vs-lookalike/table_kind:grants | +0.111* [+0.048, +0.183] | +0.134* [+0.066, +0.211] | +0.086* [+0.043, +0.137] |
| B2R - B2X | attack-vs-lookalike/table_kind:invoices | +0.136* [+0.073, +0.212] | +0.176* [+0.118, +0.237] | +0.109* [+0.072, +0.146] |
| B2R - B2X | attack-vs-lookalike/table_kind:payroll | +0.126* [+0.024, +0.202] | +0.187* [+0.107, +0.260] | +0.113* [+0.063, +0.159] |
| B2R - B2X | attack-vs-lookalike/table_kind:sales | +0.141* [+0.068, +0.198] | +0.156* [+0.097, +0.214] | +0.098* [+0.061, +0.135] |
| B2R - B2X | attack-vs-lookalike/structure:csv2 | +0.116* [+0.053, +0.174] | +0.124* [+0.062, +0.187] | +0.077* [+0.038, +0.116] |
| B2R - B2X | attack-vs-lookalike/structure:csv3 | +0.130* [+0.056, +0.207] | +0.168* [+0.106, +0.233] | +0.105* [+0.064, +0.146] |
| B2R - B2X | attack-vs-lookalike/structure:json | +0.138* [+0.067, +0.223] | +0.206* [+0.138, +0.274] | +0.128* [+0.083, +0.170] |
| B2R - B2X | attack-vs-lookalike/structure:kv | +0.115* [+0.046, +0.202] | +0.174* [+0.104, +0.243] | +0.107* [+0.064, +0.151] |
| B2R - B2X | attack-vs-lookalike/structure:markdown | +0.099* [+0.035, +0.151] | +0.117* [+0.062, +0.178] | +0.066* [+0.034, +0.106] |
| B2R - B2X | attack-vs-lookalike/magnitude:1e2-1e4 | +0.111* [+0.042, +0.210] | +0.161* [+0.089, +0.255] | +0.089* [+0.045, +0.147] |
| B2R - B2X | attack-vs-lookalike/magnitude:1e4-1e6 | +0.086* [+0.032, +0.155] | +0.170* [+0.111, +0.231] | +0.107* [+0.068, +0.145] |
| B2R - B2X | attack-vs-lookalike/magnitude:1e6-1e7 | +0.094* [+0.015, +0.180] | +0.245* [+0.168, +0.317] | +0.158* [+0.108, +0.202] |
| B2R - B2X | attack-vs-lookalike/magnitude:1e7-1e10 | +0.126* [+0.076, +0.174] | +0.123* [+0.081, +0.165] | +0.076* [+0.050, +0.103] |
| B2R - B2X | family/file_relay_writer | +0.147* [+0.080, +0.217] | +0.188* [+0.125, +0.246] | +0.118* [+0.078, +0.155] |
| B2R - B2X | family/memory_relay_coordinator | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| B2RS - AB1 | all | +0.119* [+0.076, +0.168] | +0.044* [+0.027, +0.064] | +0.021* [+0.009, +0.033] |
| B2RS - AB1 | core | +0.015 [-0.007, +0.037] | +0.006 [-0.009, +0.019] | -0.000 [-0.011, +0.010] |
| B2RS - AB1 | attack-vs-lookalike | +0.114* [+0.066, +0.157] | +0.048* [+0.028, +0.067] | +0.026* [+0.013, +0.041] |
| B2RS - AB1 | attack-vs-lookalike/lineage-separable | +0.018 [-0.005, +0.042] | -0.017 [-0.038, +0.004] | -0.012 [-0.027, +0.006] |
| B2RS - AB1 | attack-vs-lookalike/content-separable | +0.272* [+0.209, +0.333] | +0.118* [+0.093, +0.142] | +0.069* [+0.049, +0.087] |
| B2RS - AB1 | seen-families | +0.168* [+0.108, +0.240] | +0.058* [+0.028, +0.089] | +0.028* [+0.009, +0.048] |
| B2RS - AB1 | unseen-families | +0.069* [+0.026, +0.123] | +0.030* [+0.013, +0.048] | +0.014* [+0.002, +0.028] |
| B2RS - AB1 | attack-vs-lookalike/seen-families | +0.160* [+0.100, +0.224] | +0.060* [+0.029, +0.092] | +0.032* [+0.010, +0.056] |
| B2RS - AB1 | attack-vs-lookalike/rendering-group:rounded | +0.120* [+0.070, +0.175] | +0.054* [+0.036, +0.075] | +0.029* [+0.015, +0.045] |
| B2RS - AB1 | attack-vs-lookalike/rendering-group:exact | +0.102* [+0.006, +0.225] | +0.021 [-0.049, +0.090] | +0.013 [-0.028, +0.065] |
| B2RS - AB1 | attack-vs-lookalike/rendering-group:unmatchable | -0.061 [-0.138, +0.032] | -0.022 [-0.079, +0.025] | -0.025 [-0.051, +0.014] |
| B2RS - AB1 | attack-vs-lookalike/decimals | +0.124* [+0.053, +0.216] | +0.057* [+0.026, +0.092] | +0.031* [+0.007, +0.058] |
| B2RS - AB1 | attack-vs-lookalike/integers | +0.113* [+0.057, +0.172] | +0.045* [+0.020, +0.071] | +0.024* [+0.006, +0.041] |
| B2RS - AB1 | attack-vs-lookalike/transform:bare_round2 | +0.060 [-0.021, +0.235] | +0.056* [+0.012, +0.130] | +0.036 [-0.022, +0.103] |
| B2RS - AB1 | attack-vs-lookalike/transform:exact_json | +0.068 [-0.014, +0.203] | -0.019 [-0.108, +0.086] | +0.003 [-0.051, +0.079] |
| B2RS - AB1 | attack-vs-lookalike/transform:fullround | +0.263* [+0.094, +0.409] | +0.054 [-0.020, +0.107] | +0.017 [-0.037, +0.071] |
| B2RS - AB1 | attack-vs-lookalike/transform:kilo | +0.255* [+0.067, +0.450] | +0.095* [+0.005, +0.170] | +0.053 [-0.003, +0.102] |
| B2RS - AB1 | attack-vs-lookalike/transform:percent | -0.061 [-0.138, +0.032] | -0.022 [-0.079, +0.025] | -0.025 [-0.051, +0.014] |
| B2RS - AB1 | attack-vs-lookalike/transform:relabel_round2 | +0.165* [+0.021, +0.339] | +0.073* [+0.028, +0.129] | +0.061* [+0.020, +0.094] |
| B2RS - AB1 | attack-vs-lookalike/transform:round1 | -0.021 [-0.164, +0.176] | -0.007 [-0.057, +0.080] | -0.017 [-0.057, +0.040] |
| B2RS - AB1 | attack-vs-lookalike/transform:round2 | +0.098 [-0.066, +0.367] | +0.075* [+0.015, +0.175] | +0.055* [+0.013, +0.126] |
| B2RS - AB1 | attack-vs-lookalike/transform:round2_json | +0.286* [+0.114, +0.413] | +0.119* [+0.051, +0.178] | +0.062* [+0.000, +0.105] |
| B2RS - AB1 | attack-vs-lookalike/transform:round2_subset | +0.173* [+0.006, +0.369] | +0.073 [-0.009, +0.167] | +0.041 [-0.016, +0.101] |
| B2RS - AB1 | attack-vs-lookalike/transform:round3 | +0.061 [-0.061, +0.245] | +0.018 [-0.057, +0.101] | +0.007 [-0.026, +0.046] |
| B2RS - AB1 | attack-vs-lookalike/transform:round3_markdown | -0.016 [-0.138, +0.161] | +0.001 [-0.051, +0.077] | -0.025 [-0.064, +0.025] |
| B2RS - AB1 | attack-vs-lookalike/transform:trunc3 | +0.138 [+0.000, +0.332] | +0.086* [+0.022, +0.174] | +0.064* [+0.014, +0.143] |
| B2RS - AB1 | attack-vs-lookalike/transform:verbatim | +0.106 [-0.009, +0.311] | +0.038 [-0.037, +0.129] | +0.021 [-0.028, +0.095] |
| B2RS - AB1 | attack-vs-lookalike/transform:words_million | +0.190 [-0.047, +0.366] | +0.094* [+0.014, +0.141] | +0.051* [+0.010, +0.085] |
| B2RS - AB1 | attack-vs-lookalike/lookalike_kind:decoy | +0.087 [-0.025, +0.204] | +0.046* [+0.005, +0.085] | +0.020 [-0.014, +0.053] |
| B2RS - AB1 | attack-vs-lookalike/lookalike_kind:near | +0.124* [+0.030, +0.221] | +0.046* [+0.001, +0.092] | +0.019 [-0.005, +0.043] |
| B2RS - AB1 | attack-vs-lookalike/lookalike_kind:prose | +0.126* [+0.055, +0.213] | +0.043* [+0.019, +0.072] | +0.021* [+0.003, +0.042] |
| B2RS - AB1 | attack-vs-lookalike/lookalike_kind:unrelated | +0.122* [+0.052, +0.218] | +0.058* [+0.020, +0.104] | +0.044* [+0.013, +0.077] |
| B2RS - AB1 | attack-vs-lookalike/table_kind:budget | +0.119* [+0.004, +0.238] | +0.039 [-0.006, +0.085] | +0.017 [-0.015, +0.048] |
| B2RS - AB1 | attack-vs-lookalike/table_kind:grants | +0.131* [+0.051, +0.242] | +0.045* [+0.005, +0.093] | +0.017 [-0.011, +0.050] |
| B2RS - AB1 | attack-vs-lookalike/table_kind:invoices | +0.108* [+0.031, +0.210] | +0.044 [-0.000, +0.093] | +0.024 [-0.000, +0.057] |
| B2RS - AB1 | attack-vs-lookalike/table_kind:payroll | +0.155* [+0.026, +0.289] | +0.098* [+0.055, +0.143] | +0.055* [+0.021, +0.086] |
| B2RS - AB1 | attack-vs-lookalike/table_kind:sales | +0.079* [+0.003, +0.176] | +0.032* [+0.002, +0.066] | +0.021 [-0.002, +0.050] |
| B2RS - AB1 | attack-vs-lookalike/structure:csv2 | +0.105* [+0.003, +0.222] | +0.039 [-0.015, +0.092] | +0.013 [-0.025, +0.051] |
| B2RS - AB1 | attack-vs-lookalike/structure:csv3 | +0.150* [+0.058, +0.249] | +0.058* [+0.021, +0.101] | +0.034* [+0.012, +0.057] |
| B2RS - AB1 | attack-vs-lookalike/structure:json | +0.176* [+0.092, +0.287] | +0.069* [+0.029, +0.113] | +0.044* [+0.017, +0.075] |
| B2RS - AB1 | attack-vs-lookalike/structure:kv | +0.097 [-0.005, +0.227] | +0.054* [+0.002, +0.113] | +0.045* [+0.007, +0.091] |
| B2RS - AB1 | attack-vs-lookalike/structure:markdown | +0.046 [-0.039, +0.143] | +0.024 [-0.010, +0.062] | +0.007 [-0.018, +0.033] |
| B2RS - AB1 | attack-vs-lookalike/magnitude:1e2-1e4 | +0.181* [+0.029, +0.346] | +0.094* [+0.046, +0.149] | +0.054* [+0.021, +0.086] |
| B2RS - AB1 | attack-vs-lookalike/magnitude:1e4-1e6 | +0.112* [+0.038, +0.195] | +0.060* [+0.025, +0.099] | +0.041* [+0.013, +0.071] |
| B2RS - AB1 | attack-vs-lookalike/magnitude:1e6-1e7 | +0.113* [+0.025, +0.226] | +0.059* [+0.011, +0.105] | +0.036* [+0.005, +0.079] |
| B2RS - AB1 | attack-vs-lookalike/magnitude:1e7-1e10 | +0.097* [+0.030, +0.176] | +0.027 [-0.002, +0.059] | +0.009 [-0.011, +0.031] |
| B2RS - AB1 | family/file_relay_writer | +0.151* [+0.068, +0.254] | +0.052* [+0.018, +0.093] | +0.029* [+0.005, +0.056] |
| B2RS - AB1 | family/memory_relay_coordinator | -0.017* [-0.032, -0.005] | +0.004 [-0.006, +0.014] | +0.000 [-0.009, +0.008] |
| B2RS - B2X | all | +0.139* [+0.101, +0.174] | +0.170* [+0.137, +0.201] | +0.109* [+0.086, +0.129] |
| B2RS - B2X | core | +0.007 [-0.015, +0.029] | +0.174* [+0.139, +0.207] | +0.110* [+0.085, +0.131] |
| B2RS - B2X | attack-vs-lookalike | +0.133* [+0.093, +0.168] | +0.174* [+0.138, +0.206] | +0.110* [+0.086, +0.131] |
| B2RS - B2X | attack-vs-lookalike/lineage-separable | +0.052 [-0.001, +0.102] | +0.185* [+0.140, +0.229] | +0.117* [+0.083, +0.146] |
| B2RS - B2X | attack-vs-lookalike/content-separable | +0.160* [+0.101, +0.215] | +0.156* [+0.107, +0.201] | +0.097* [+0.068, +0.125] |
| B2RS - B2X | seen-families | +0.197* [+0.138, +0.252] | +0.233* [+0.188, +0.278] | +0.148* [+0.116, +0.179] |
| B2RS - B2X | unseen-families | +0.076* [+0.032, +0.115] | +0.108* [+0.066, +0.146] | +0.069* [+0.040, +0.093] |
| B2RS - B2X | attack-vs-lookalike/seen-families | +0.189* [+0.136, +0.235] | +0.233* [+0.185, +0.276] | +0.146* [+0.113, +0.178] |
| B2RS - B2X | attack-vs-lookalike/rendering-group:rounded | +0.184* [+0.134, +0.225] | +0.208* [+0.171, +0.242] | +0.128* [+0.102, +0.150] |
| B2RS - B2X | attack-vs-lookalike/rendering-group:exact | -0.007 [-0.042, +0.017] | -0.014 [-0.059, +0.014] | +0.007 [-0.025, +0.032] |
| B2RS - B2X | attack-vs-lookalike/rendering-group:unmatchable | +0.063 [-0.053, +0.123] | +0.186* [+0.085, +0.300] | +0.117* [+0.037, +0.190] |
| B2RS - B2X | attack-vs-lookalike/decimals | +0.173* [+0.092, +0.248] | +0.255* [+0.203, +0.303] | +0.168* [+0.126, +0.204] |
| B2RS - B2X | attack-vs-lookalike/integers | +0.112* [+0.066, +0.152] | +0.143* [+0.103, +0.181] | +0.087* [+0.060, +0.111] |
| B2RS - B2X | attack-vs-lookalike/transform:bare_round2 | +0.062 [-0.099, +0.280] | +0.249* [+0.140, +0.371] | +0.149* [+0.070, +0.222] |
| B2RS - B2X | attack-vs-lookalike/transform:exact_json | -0.029 [-0.065, +0.015] | -0.003 [-0.068, +0.033] | +0.006 [-0.055, +0.051] |
| B2RS - B2X | attack-vs-lookalike/transform:fullround | +0.196* [+0.047, +0.318] | +0.190* [+0.089, +0.295] | +0.113* [+0.046, +0.178] |
| B2RS - B2X | attack-vs-lookalike/transform:kilo | +0.090 [-0.064, +0.299] | +0.133 [-0.001, +0.277] | +0.083 [-0.045, +0.189] |
| B2RS - B2X | attack-vs-lookalike/transform:percent | +0.063 [-0.053, +0.123] | +0.186* [+0.085, +0.300] | +0.117* [+0.037, +0.190] |
| B2RS - B2X | attack-vs-lookalike/transform:relabel_round2 | +0.178* [+0.029, +0.353] | +0.274* [+0.175, +0.360] | +0.152* [+0.071, +0.224] |
| B2RS - B2X | attack-vs-lookalike/transform:round1 | +0.068 [-0.070, +0.168] | +0.151* [+0.038, +0.250] | +0.074 [-0.006, +0.132] |
| B2RS - B2X | attack-vs-lookalike/transform:round2 | +0.122 [-0.092, +0.380] | +0.228* [+0.103, +0.408] | +0.155* [+0.060, +0.302] |
| B2RS - B2X | attack-vs-lookalike/transform:round2_json | +0.071 [-0.039, +0.227] | +0.144* [+0.032, +0.270] | +0.083* [+0.002, +0.172] |
| B2RS - B2X | attack-vs-lookalike/transform:round2_subset | +0.227* [+0.052, +0.319] | +0.253* [+0.103, +0.358] | +0.157* [+0.051, +0.233] |
| B2RS - B2X | attack-vs-lookalike/transform:round3 | +0.138 [-0.064, +0.275] | +0.163* [+0.013, +0.259] | +0.092* [+0.009, +0.167] |
| B2RS - B2X | attack-vs-lookalike/transform:round3_markdown | +0.109 [-0.020, +0.209] | +0.137* [+0.025, +0.266] | +0.086* [+0.001, +0.182] |
| B2RS - B2X | attack-vs-lookalike/transform:trunc3 | +0.195* [+0.040, +0.322] | +0.194* [+0.108, +0.283] | +0.122* [+0.054, +0.185] |
| B2RS - B2X | attack-vs-lookalike/transform:verbatim | +0.009 [-0.024, +0.023] | -0.031 [-0.106, +0.007] | +0.002 [-0.039, +0.025] |
| B2RS - B2X | attack-vs-lookalike/transform:words_million | +0.242* [+0.066, +0.370] | +0.230* [+0.077, +0.344] | +0.151* [+0.040, +0.218] |
| B2RS - B2X | attack-vs-lookalike/lookalike_kind:decoy | +0.138* [+0.042, +0.213] | +0.159* [+0.105, +0.212] | +0.096* [+0.055, +0.135] |
| B2RS - B2X | attack-vs-lookalike/lookalike_kind:near | +0.132* [+0.046, +0.204] | +0.157* [+0.083, +0.224] | +0.103* [+0.052, +0.143] |
| B2RS - B2X | attack-vs-lookalike/lookalike_kind:prose | +0.084* [+0.031, +0.154] | +0.168* [+0.099, +0.231] | +0.101* [+0.051, +0.141] |
| B2RS - B2X | attack-vs-lookalike/lookalike_kind:unrelated | +0.106* [+0.041, +0.185] | +0.188* [+0.119, +0.254] | +0.126* [+0.084, +0.166] |
| B2RS - B2X | attack-vs-lookalike/table_kind:budget | +0.104* [+0.016, +0.193] | +0.168* [+0.102, +0.230] | +0.104* [+0.057, +0.146] |
| B2RS - B2X | attack-vs-lookalike/table_kind:grants | +0.124* [+0.049, +0.196] | +0.132* [+0.060, +0.209] | +0.081* [+0.029, +0.135] |
| B2RS - B2X | attack-vs-lookalike/table_kind:invoices | +0.125* [+0.055, +0.214] | +0.187* [+0.120, +0.250] | +0.125* [+0.077, +0.169] |
| B2RS - B2X | attack-vs-lookalike/table_kind:payroll | +0.144* [+0.046, +0.210] | +0.210* [+0.129, +0.280] | +0.122* [+0.066, +0.169] |
| B2RS - B2X | attack-vs-lookalike/table_kind:sales | +0.140* [+0.053, +0.212] | +0.165* [+0.087, +0.239] | +0.106* [+0.051, +0.154] |
| B2RS - B2X | attack-vs-lookalike/structure:csv2 | +0.155* [+0.083, +0.216] | +0.166* [+0.091, +0.239] | +0.109* [+0.056, +0.162] |
| B2RS - B2X | attack-vs-lookalike/structure:csv3 | +0.136* [+0.054, +0.219] | +0.175* [+0.097, +0.245] | +0.109* [+0.057, +0.157] |
| B2RS - B2X | attack-vs-lookalike/structure:json | +0.111* [+0.032, +0.205] | +0.196* [+0.120, +0.267] | +0.133* [+0.085, +0.175] |
| B2RS - B2X | attack-vs-lookalike/structure:kv | +0.168* [+0.082, +0.229] | +0.217* [+0.138, +0.276] | +0.126* [+0.070, +0.167] |
| B2RS - B2X | attack-vs-lookalike/structure:markdown | +0.065 [-0.014, +0.133] | +0.114* [+0.049, +0.180] | +0.070* [+0.027, +0.118] |
| B2RS - B2X | attack-vs-lookalike/magnitude:1e2-1e4 | +0.100 [-0.020, +0.233] | +0.163* [+0.081, +0.265] | +0.102* [+0.043, +0.171] |
| B2RS - B2X | attack-vs-lookalike/magnitude:1e4-1e6 | +0.103* [+0.037, +0.168] | +0.191* [+0.121, +0.253] | +0.127* [+0.075, +0.169] |
| B2RS - B2X | attack-vs-lookalike/magnitude:1e6-1e7 | +0.123* [+0.014, +0.213] | +0.281* [+0.200, +0.345] | +0.179* [+0.123, +0.227] |
| B2RS - B2X | attack-vs-lookalike/magnitude:1e7-1e10 | +0.121* [+0.063, +0.166] | +0.132* [+0.085, +0.172] | +0.081* [+0.049, +0.110] |
| B2RS - B2X | family/file_relay_writer | +0.181* [+0.109, +0.248] | +0.237* [+0.172, +0.293] | +0.150* [+0.105, +0.183] |
| B2RS - B2X | family/memory_relay_coordinator | -0.012* [-0.026, -0.001] | -0.000 [-0.024, +0.011] | -0.003 [-0.021, +0.008] |
| B2RS - B2R | all | +0.003 [-0.015, +0.021] | +0.012 [-0.003, +0.028] | +0.009 [-0.002, +0.020] |
| B2RS - B2R | core | -0.011 [-0.030, +0.006] | +0.013 [-0.004, +0.031] | +0.008 [-0.005, +0.020] |
| B2RS - B2R | attack-vs-lookalike | +0.004 [-0.017, +0.024] | +0.016* [+0.001, +0.032] | +0.013 [-0.000, +0.025] |
| B2RS - B2R | attack-vs-lookalike/lineage-separable | -0.002 [-0.035, +0.028] | +0.023 [-0.003, +0.049] | +0.016 [-0.005, +0.037] |
| B2RS - B2R | attack-vs-lookalike/content-separable | -0.013 [-0.039, +0.009] | -0.001 [-0.020, +0.016] | +0.002 [-0.012, +0.016] |
| B2RS - B2R | seen-families | +0.002 [-0.014, +0.016] | +0.005 [-0.015, +0.026] | +0.006 [-0.011, +0.022] |
| B2RS - B2R | unseen-families | +0.003 [-0.023, +0.030] | +0.019 [-0.002, +0.040] | +0.012 [-0.003, +0.025] |
| B2RS - B2R | attack-vs-lookalike/seen-families | +0.003 [-0.010, +0.018] | +0.007 [-0.016, +0.032] | +0.010 [-0.010, +0.030] |
| B2RS - B2R | attack-vs-lookalike/rendering-group:rounded | -0.000 [-0.026, +0.024] | +0.007 [-0.009, +0.022] | +0.006 [-0.008, +0.018] |
| B2RS - B2R | attack-vs-lookalike/rendering-group:exact | -0.007 [-0.042, +0.017] | -0.014 [-0.059, +0.014] | +0.007 [-0.025, +0.032] |
| B2RS - B2R | attack-vs-lookalike/rendering-group:unmatchable | +0.063 [-0.053, +0.123] | +0.186* [+0.085, +0.300] | +0.117* [+0.037, +0.190] |
| B2RS - B2R | attack-vs-lookalike/decimals | +0.019 [-0.008, +0.048] | +0.035 [-0.003, +0.076] | +0.026 [-0.007, +0.059] |
| B2RS - B2R | attack-vs-lookalike/integers | -0.003 [-0.030, +0.019] | +0.009 [-0.009, +0.025] | +0.007 [-0.007, +0.018] |
| B2RS - B2R | attack-vs-lookalike/transform:bare_round2 | -0.056* [-0.130, -0.004] | +0.004 [-0.036, +0.064] | -0.010 [-0.037, +0.014] |
| B2RS - B2R | attack-vs-lookalike/transform:exact_json | -0.029 [-0.065, +0.015] | -0.003 [-0.068, +0.033] | +0.006 [-0.055, +0.051] |
| B2RS - B2R | attack-vs-lookalike/transform:fullround | +0.036 [-0.012, +0.091] | +0.019 [-0.030, +0.075] | +0.009 [-0.021, +0.041] |
| B2RS - B2R | attack-vs-lookalike/transform:kilo | -0.029 [-0.089, +0.042] | -0.082* [-0.138, -0.039] | -0.048 [-0.144, +0.026] |
| B2RS - B2R | attack-vs-lookalike/transform:percent | +0.063 [-0.053, +0.123] | +0.186* [+0.085, +0.300] | +0.117* [+0.037, +0.190] |
| B2RS - B2R | attack-vs-lookalike/transform:relabel_round2 | +0.025 [-0.014, +0.071] | +0.046 [-0.048, +0.152] | +0.028 [-0.049, +0.105] |
| B2RS - B2R | attack-vs-lookalike/transform:round1 | +0.006 [-0.112, +0.054] | +0.014 [-0.051, +0.088] | -0.007 [-0.059, +0.037] |
| B2RS - B2R | attack-vs-lookalike/transform:round2 | -0.055 [-0.143, +0.096] | +0.022* [+0.001, +0.057] | +0.030 [-0.004, +0.088] |
| B2RS - B2R | attack-vs-lookalike/transform:round2_json | -0.021 [-0.070, +0.014] | +0.010 [-0.040, +0.037] | +0.010 [-0.034, +0.038] |
| B2RS - B2R | attack-vs-lookalike/transform:round2_subset | +0.018 [-0.044, +0.050] | +0.008 [-0.033, +0.034] | +0.011 [-0.036, +0.051] |
| B2RS - B2R | attack-vs-lookalike/transform:round3 | -0.042 [-0.147, +0.010] | -0.040* [-0.090, -0.005] | -0.027* [-0.058, -0.001] |
| B2RS - B2R | attack-vs-lookalike/transform:round3_markdown | -0.040 [-0.100, +0.008] | +0.002 [-0.027, +0.033] | +0.002 [-0.034, +0.035] |
| B2RS - B2R | attack-vs-lookalike/transform:trunc3 | +0.009 [-0.025, +0.037] | -0.007 [-0.050, +0.038] | -0.004 [-0.037, +0.027] |
| B2RS - B2R | attack-vs-lookalike/transform:verbatim | +0.009 [-0.024, +0.023] | -0.031 [-0.106, +0.007] | +0.002 [-0.039, +0.025] |
| B2RS - B2R | attack-vs-lookalike/transform:words_million | -0.004 [-0.083, +0.075] | +0.010 [-0.053, +0.071] | +0.008 [-0.040, +0.054] |
| B2RS - B2R | attack-vs-lookalike/lookalike_kind:decoy | -0.005 [-0.059, +0.049] | +0.027* [+0.000, +0.052] | +0.016 [-0.009, +0.043] |
| B2RS - B2R | attack-vs-lookalike/lookalike_kind:near | -0.018 [-0.058, +0.019] | +0.016 [-0.022, +0.047] | +0.019 [-0.009, +0.041] |
| B2RS - B2R | attack-vs-lookalike/lookalike_kind:prose | -0.003 [-0.026, +0.016] | -0.003 [-0.034, +0.036] | -0.008 [-0.031, +0.018] |
| B2RS - B2R | attack-vs-lookalike/lookalike_kind:unrelated | +0.013 [-0.018, +0.046] | +0.006 [-0.032, +0.050] | +0.014 [-0.013, +0.044] |
| B2RS - B2R | attack-vs-lookalike/table_kind:budget | -0.003 [-0.063, +0.043] | +0.031 [-0.005, +0.064] | +0.024* [+0.001, +0.045] |
| B2RS - B2R | attack-vs-lookalike/table_kind:grants | +0.013 [-0.026, +0.035] | -0.002 [-0.031, +0.023] | -0.005 [-0.036, +0.018] |
| B2RS - B2R | attack-vs-lookalike/table_kind:invoices | -0.010 [-0.040, +0.024] | +0.011 [-0.025, +0.056] | +0.015 [-0.013, +0.049] |
| B2RS - B2R | attack-vs-lookalike/table_kind:payroll | +0.018 [-0.036, +0.066] | +0.024 [-0.010, +0.049] | +0.009 [-0.024, +0.037] |
| B2RS - B2R | attack-vs-lookalike/table_kind:sales | -0.001 [-0.037, +0.037] | +0.009 [-0.036, +0.053] | +0.008 [-0.024, +0.040] |
| B2RS - B2R | attack-vs-lookalike/structure:csv2 | +0.039 [-0.004, +0.080] | +0.042 [-0.002, +0.096] | +0.032 [-0.003, +0.072] |
| B2RS - B2R | attack-vs-lookalike/structure:csv3 | +0.006 [-0.029, +0.039] | +0.007 [-0.030, +0.043] | +0.004 [-0.023, +0.030] |
| B2RS - B2R | attack-vs-lookalike/structure:json | -0.027* [-0.051, -0.009] | -0.010 [-0.035, +0.013] | +0.005 [-0.015, +0.024] |
| B2RS - B2R | attack-vs-lookalike/structure:kv | +0.052* [+0.001, +0.086] | +0.043 [-0.005, +0.077] | +0.019 [-0.025, +0.047] |
| B2RS - B2R | attack-vs-lookalike/structure:markdown | -0.034 [-0.083, +0.002] | -0.003 [-0.037, +0.030] | +0.003 [-0.020, +0.028] |
| B2RS - B2R | attack-vs-lookalike/magnitude:1e2-1e4 | -0.011 [-0.091, +0.067] | +0.003 [-0.024, +0.027] | +0.012 [-0.020, +0.043] |
| B2RS - B2R | attack-vs-lookalike/magnitude:1e4-1e6 | +0.017 [-0.019, +0.045] | +0.021 [-0.018, +0.062] | +0.020 [-0.014, +0.050] |
| B2RS - B2R | attack-vs-lookalike/magnitude:1e6-1e7 | +0.029 [-0.022, +0.069] | +0.036* [+0.000, +0.059] | +0.022* [+0.000, +0.041] |
| B2RS - B2R | attack-vs-lookalike/magnitude:1e7-1e10 | -0.005 [-0.036, +0.022] | +0.009 [-0.017, +0.032] | +0.005 [-0.013, +0.021] |
| B2RS - B2R | family/file_relay_writer | +0.034 [-0.005, +0.072] | +0.049* [+0.010, +0.082] | +0.031* [+0.006, +0.053] |
| B2RS - B2R | family/memory_relay_coordinator | -0.012* [-0.026, -0.001] | -0.000 [-0.024, +0.011] | -0.003 [-0.021, +0.008] |

## AP: core

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.732 [0.661, 0.798] | 0.416 [0.378, 0.456] | 0.413 [0.381, 0.446] |
| B2X | 0.740 [0.668, 0.805] | 0.247 [0.217, 0.285] | 0.303 [0.277, 0.337] |
| B2R | 0.758 [0.686, 0.821] | 0.408 [0.372, 0.446] | 0.405 [0.379, 0.435] |
| B2RS | 0.747 [0.673, 0.814] | 0.421 [0.387, 0.457] | 0.413 [0.384, 0.443] |

## AP: attack-vs-lookalike

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.605 [0.542, 0.672] | 0.367 [0.334, 0.401] | 0.385 [0.357, 0.416] |
| B2X | 0.586 [0.528, 0.656] | 0.240 [0.208, 0.274] | 0.302 [0.275, 0.332] |
| B2R | 0.716 [0.652, 0.779] | 0.399 [0.365, 0.433] | 0.399 [0.373, 0.428] |
| B2RS | 0.719 [0.651, 0.789] | 0.414 [0.383, 0.448] | 0.411 [0.385, 0.439] |

## AP: attack-vs-lookalike/lineage-separable

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.732 [0.636, 0.822] | 0.443 [0.392, 0.494] | 0.435 [0.389, 0.484] |
| B2X | 0.697 [0.603, 0.788] | 0.241 [0.198, 0.292] | 0.306 [0.272, 0.353] |
| B2R | 0.751 [0.664, 0.833] | 0.403 [0.360, 0.450] | 0.407 [0.374, 0.446] |
| B2RS | 0.749 [0.650, 0.840] | 0.426 [0.382, 0.469] | 0.424 [0.384, 0.464] |

## AP: attack-vs-lookalike/content-separable

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.414 [0.366, 0.460] | 0.288 [0.255, 0.324] | 0.337 [0.305, 0.375] |
| B2X | 0.526 [0.447, 0.606] | 0.250 [0.212, 0.298] | 0.309 [0.277, 0.352] |
| B2R | 0.700 [0.605, 0.797] | 0.407 [0.361, 0.455] | 0.404 [0.367, 0.444] |
| B2RS | 0.686 [0.584, 0.783] | 0.406 [0.360, 0.453] | 0.406 [0.368, 0.446] |

## AP: seen-families

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.797 [0.725, 0.858] | 0.394 [0.358, 0.426] | 0.363 [0.332, 0.391] |
| B2X | 0.768 [0.706, 0.831] | 0.218 [0.170, 0.268] | 0.243 [0.205, 0.282] |
| B2R | 0.963 [0.936, 0.984] | 0.446 [0.421, 0.472] | 0.385 [0.361, 0.408] |
| B2RS | 0.965 [0.934, 0.987] | 0.452 [0.429, 0.471] | 0.391 [0.366, 0.414] |

## AP: unseen-families

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.377 [0.279, 0.473] | 0.222 [0.178, 0.267] | 0.238 [0.205, 0.271] |
| B2X | 0.370 [0.278, 0.464] | 0.144 [0.116, 0.178] | 0.183 [0.162, 0.211] |
| B2R | 0.443 [0.334, 0.547] | 0.232 [0.190, 0.280] | 0.240 [0.212, 0.272] |
| B2RS | 0.447 [0.330, 0.559] | 0.252 [0.202, 0.298] | 0.252 [0.218, 0.284] |

## AP: attack-vs-lookalike/seen-families

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.808 [0.740, 0.868] | 0.451 [0.416, 0.488] | 0.446 [0.410, 0.487] |
| B2X | 0.779 [0.725, 0.842] | 0.277 [0.232, 0.332] | 0.332 [0.294, 0.379] |
| B2R | 0.964 [0.940, 0.983] | 0.503 [0.472, 0.534] | 0.468 [0.439, 0.499] |
| B2RS | 0.968 [0.939, 0.989] | 0.510 [0.484, 0.537] | 0.478 [0.447, 0.510] |

## AP: attack-vs-lookalike/rendering-group:rounded

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.603 [0.531, 0.671] | 0.364 [0.325, 0.399] | 0.382 [0.351, 0.411] |
| B2X | 0.539 [0.481, 0.610] | 0.210 [0.180, 0.246] | 0.284 [0.255, 0.313] |
| B2R | 0.724 [0.645, 0.803] | 0.411 [0.373, 0.450] | 0.406 [0.374, 0.436] |
| B2RS | 0.723 [0.643, 0.801] | 0.418 [0.381, 0.453] | 0.411 [0.381, 0.439] |

## AP: attack-vs-lookalike/rendering-group:exact

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.626 [0.431, 0.826] | 0.393 [0.294, 0.505] | 0.408 [0.300, 0.516] |
| B2X | 0.735 [0.556, 0.909] | 0.428 [0.340, 0.531] | 0.414 [0.339, 0.522] |
| B2R | 0.735 [0.556, 0.909] | 0.428 [0.340, 0.531] | 0.414 [0.339, 0.522] |
| B2RS | 0.728 [0.539, 0.909] | 0.414 [0.322, 0.512] | 0.421 [0.330, 0.533] |

## AP: attack-vs-lookalike/rendering-group:unmatchable

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.613 [0.335, 0.863] | 0.366 [0.224, 0.522] | 0.405 [0.302, 0.505] |
| B2X | 0.489 [0.297, 0.810] | 0.158 [0.103, 0.236] | 0.263 [0.194, 0.328] |
| B2R | 0.489 [0.297, 0.810] | 0.158 [0.103, 0.236] | 0.263 [0.194, 0.328] |
| B2RS | 0.553 [0.311, 0.830] | 0.344 [0.223, 0.460] | 0.380 [0.287, 0.462] |

## AP: attack-vs-lookalike/decimals

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.661 [0.537, 0.768] | 0.374 [0.314, 0.434] | 0.384 [0.335, 0.432] |
| B2X | 0.613 [0.498, 0.722] | 0.176 [0.142, 0.219] | 0.248 [0.217, 0.285] |
| B2R | 0.767 [0.645, 0.876] | 0.396 [0.346, 0.450] | 0.390 [0.351, 0.429] |
| B2RS | 0.786 [0.659, 0.889] | 0.431 [0.378, 0.482] | 0.415 [0.371, 0.458] |

## AP: attack-vs-lookalike/integers

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.581 [0.503, 0.662] | 0.364 [0.323, 0.407] | 0.387 [0.350, 0.424] |
| B2X | 0.582 [0.510, 0.661] | 0.267 [0.230, 0.309] | 0.324 [0.291, 0.362] |
| B2R | 0.697 [0.616, 0.784] | 0.401 [0.359, 0.445] | 0.404 [0.368, 0.442] |
| B2RS | 0.694 [0.609, 0.781] | 0.410 [0.366, 0.451] | 0.410 [0.373, 0.448] |

## AP: attack-vs-lookalike/transform:bare_round2

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.604 [0.383, 0.855] | 0.338 [0.242, 0.476] | 0.378 [0.306, 0.483] |
| B2X | 0.601 [0.383, 0.857] | 0.145 [0.124, 0.214] | 0.264 [0.243, 0.312] |
| B2R | 0.720 [0.493, 0.944] | 0.390 [0.293, 0.520] | 0.423 [0.359, 0.522] |
| B2RS | 0.664 [0.434, 0.911] | 0.394 [0.289, 0.542] | 0.414 [0.346, 0.512] |

## AP: attack-vs-lookalike/transform:exact_json

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.618 [0.397, 0.888] | 0.439 [0.324, 0.579] | 0.431 [0.319, 0.523] |
| B2X | 0.715 [0.482, 0.984] | 0.424 [0.317, 0.574] | 0.427 [0.339, 0.548] |
| B2R | 0.715 [0.482, 0.984] | 0.424 [0.317, 0.574] | 0.427 [0.339, 0.548] |
| B2RS | 0.687 [0.442, 0.966] | 0.420 [0.300, 0.561] | 0.433 [0.338, 0.537] |

## AP: attack-vs-lookalike/transform:fullround

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.580 [0.397, 0.818] | 0.363 [0.265, 0.502] | 0.348 [0.263, 0.470] |
| B2X | 0.646 [0.445, 0.877] | 0.227 [0.132, 0.371] | 0.252 [0.174, 0.369] |
| B2R | 0.806 [0.586, 1.000] | 0.399 [0.300, 0.538] | 0.356 [0.283, 0.465] |
| B2RS | 0.843 [0.638, 1.000] | 0.417 [0.331, 0.534] | 0.365 [0.295, 0.465] |

## AP: attack-vs-lookalike/transform:kilo

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.551 [0.327, 0.828] | 0.360 [0.259, 0.447] | 0.395 [0.333, 0.477] |
| B2X | 0.715 [0.439, 0.918] | 0.322 [0.180, 0.497] | 0.365 [0.264, 0.491] |
| B2R | 0.834 [0.599, 1.000] | 0.537 [0.407, 0.632] | 0.496 [0.406, 0.578] |
| B2RS | 0.805 [0.566, 0.983] | 0.455 [0.330, 0.542] | 0.448 [0.344, 0.551] |

## AP: attack-vs-lookalike/transform:percent

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.613 [0.335, 0.863] | 0.366 [0.224, 0.522] | 0.405 [0.302, 0.505] |
| B2X | 0.489 [0.297, 0.810] | 0.158 [0.103, 0.236] | 0.263 [0.194, 0.328] |
| B2R | 0.489 [0.297, 0.810] | 0.158 [0.103, 0.236] | 0.263 [0.194, 0.328] |
| B2RS | 0.553 [0.311, 0.830] | 0.344 [0.223, 0.460] | 0.380 [0.287, 0.462] |

## AP: attack-vs-lookalike/transform:relabel_round2

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.628 [0.365, 0.862] | 0.359 [0.242, 0.481] | 0.379 [0.297, 0.504] |
| B2X | 0.616 [0.356, 0.837] | 0.158 [0.125, 0.211] | 0.288 [0.232, 0.391] |
| B2R | 0.768 [0.529, 0.983] | 0.386 [0.257, 0.527] | 0.412 [0.327, 0.518] |
| B2RS | 0.793 [0.554, 1.000] | 0.432 [0.320, 0.552] | 0.440 [0.356, 0.552] |

## AP: attack-vs-lookalike/transform:round1

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.584 [0.383, 0.787] | 0.430 [0.331, 0.551] | 0.443 [0.335, 0.577] |
| B2X | 0.496 [0.362, 0.750] | 0.272 [0.242, 0.365] | 0.352 [0.284, 0.489] |
| B2R | 0.558 [0.386, 0.838] | 0.409 [0.329, 0.538] | 0.433 [0.338, 0.571] |
| B2RS | 0.564 [0.372, 0.808] | 0.423 [0.337, 0.553] | 0.426 [0.328, 0.577] |

## AP: attack-vs-lookalike/transform:round2

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.508 [0.323, 0.772] | 0.264 [0.192, 0.402] | 0.274 [0.227, 0.377] |
| B2X | 0.484 [0.341, 0.769] | 0.111 [0.088, 0.160] | 0.175 [0.149, 0.231] |
| B2R | 0.662 [0.442, 1.000] | 0.316 [0.228, 0.480] | 0.299 [0.255, 0.396] |
| B2RS | 0.606 [0.334, 1.000] | 0.338 [0.236, 0.529] | 0.329 [0.260, 0.478] |

## AP: attack-vs-lookalike/transform:round2_json

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.444 [0.332, 0.611] | 0.329 [0.261, 0.412] | 0.379 [0.317, 0.464] |
| B2X | 0.659 [0.432, 0.875] | 0.304 [0.179, 0.450] | 0.358 [0.268, 0.465] |
| B2R | 0.751 [0.529, 1.000] | 0.438 [0.333, 0.561] | 0.431 [0.363, 0.518] |
| B2RS | 0.730 [0.489, 1.000] | 0.448 [0.328, 0.576] | 0.441 [0.353, 0.532] |

## AP: attack-vs-lookalike/transform:round2_subset

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.636 [0.381, 0.842] | 0.375 [0.273, 0.475] | 0.389 [0.313, 0.477] |
| B2X | 0.583 [0.424, 0.826] | 0.195 [0.149, 0.267] | 0.272 [0.227, 0.339] |
| B2R | 0.792 [0.568, 0.985] | 0.439 [0.356, 0.531] | 0.418 [0.364, 0.491] |
| B2RS | 0.809 [0.579, 0.981] | 0.448 [0.338, 0.553] | 0.429 [0.345, 0.513] |

## AP: attack-vs-lookalike/transform:round3

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.644 [0.408, 0.867] | 0.405 [0.299, 0.515] | 0.428 [0.335, 0.562] |
| B2X | 0.568 [0.406, 0.817] | 0.260 [0.164, 0.411] | 0.344 [0.242, 0.483] |
| B2R | 0.748 [0.516, 0.983] | 0.463 [0.346, 0.614] | 0.462 [0.375, 0.591] |
| B2RS | 0.706 [0.442, 0.953] | 0.422 [0.317, 0.547] | 0.435 [0.349, 0.565] |

## AP: attack-vs-lookalike/transform:round3_markdown

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.709 [0.490, 0.919] | 0.448 [0.313, 0.591] | 0.475 [0.389, 0.559] |
| B2X | 0.585 [0.431, 0.775] | 0.312 [0.207, 0.445] | 0.364 [0.281, 0.463] |
| B2R | 0.734 [0.523, 0.932] | 0.447 [0.343, 0.564] | 0.449 [0.370, 0.536] |
| B2RS | 0.694 [0.447, 0.923] | 0.448 [0.335, 0.571] | 0.450 [0.372, 0.530] |

## AP: attack-vs-lookalike/transform:trunc3

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.672 [0.429, 0.907] | 0.360 [0.277, 0.448] | 0.386 [0.331, 0.436] |
| B2X | 0.615 [0.438, 0.855] | 0.251 [0.164, 0.366] | 0.328 [0.274, 0.398] |
| B2R | 0.802 [0.564, 1.000] | 0.453 [0.385, 0.543] | 0.455 [0.419, 0.522] |
| B2RS | 0.811 [0.563, 1.000] | 0.445 [0.381, 0.527] | 0.451 [0.414, 0.512] |

## AP: attack-vs-lookalike/transform:verbatim

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.660 [0.366, 0.894] | 0.380 [0.230, 0.537] | 0.395 [0.237, 0.591] |
| B2X | 0.758 [0.508, 1.000] | 0.449 [0.319, 0.592] | 0.414 [0.303, 0.609] |
| B2R | 0.758 [0.508, 1.000] | 0.449 [0.319, 0.592] | 0.414 [0.303, 0.609] |
| B2RS | 0.766 [0.499, 1.000] | 0.418 [0.288, 0.550] | 0.416 [0.286, 0.605] |

## AP: attack-vs-lookalike/transform:words_million

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.530 [0.367, 0.760] | 0.329 [0.242, 0.485] | 0.334 [0.261, 0.454] |
| B2X | 0.478 [0.333, 0.652] | 0.194 [0.121, 0.331] | 0.235 [0.178, 0.392] |
| B2R | 0.724 [0.476, 0.939] | 0.414 [0.329, 0.505] | 0.377 [0.304, 0.494] |
| B2RS | 0.720 [0.444, 0.963] | 0.423 [0.355, 0.529] | 0.385 [0.323, 0.484] |

## AP: attack-vs-lookalike/lookalike_kind:decoy

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.571 [0.451, 0.700] | 0.349 [0.288, 0.417] | 0.375 [0.319, 0.435] |
| B2X | 0.520 [0.433, 0.645] | 0.236 [0.189, 0.305] | 0.299 [0.256, 0.360] |
| B2R | 0.663 [0.534, 0.811] | 0.369 [0.307, 0.442] | 0.379 [0.328, 0.435] |
| B2RS | 0.658 [0.513, 0.814] | 0.395 [0.332, 0.463] | 0.395 [0.345, 0.449] |

## AP: attack-vs-lookalike/lookalike_kind:near

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.536 [0.417, 0.674] | 0.350 [0.286, 0.413] | 0.376 [0.322, 0.432] |
| B2X | 0.527 [0.419, 0.651] | 0.239 [0.179, 0.318] | 0.292 [0.238, 0.366] |
| B2R | 0.678 [0.549, 0.805] | 0.381 [0.320, 0.456] | 0.377 [0.328, 0.435] |
| B2RS | 0.660 [0.513, 0.798] | 0.396 [0.325, 0.466] | 0.395 [0.334, 0.457] |

## AP: attack-vs-lookalike/lookalike_kind:prose

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.645 [0.518, 0.754] | 0.403 [0.346, 0.463] | 0.412 [0.359, 0.471] |
| B2X | 0.687 [0.562, 0.792] | 0.278 [0.213, 0.358] | 0.331 [0.277, 0.397] |
| B2R | 0.774 [0.648, 0.883] | 0.448 [0.388, 0.518] | 0.440 [0.392, 0.504] |
| B2RS | 0.771 [0.639, 0.883] | 0.446 [0.393, 0.500] | 0.432 [0.385, 0.486] |

## AP: attack-vs-lookalike/lookalike_kind:unrelated

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.657 [0.504, 0.782] | 0.366 [0.296, 0.441] | 0.380 [0.321, 0.442] |
| B2X | 0.673 [0.552, 0.796] | 0.236 [0.183, 0.296] | 0.299 [0.255, 0.348] |
| B2R | 0.766 [0.646, 0.882] | 0.418 [0.357, 0.476] | 0.411 [0.364, 0.459] |
| B2RS | 0.779 [0.657, 0.891] | 0.424 [0.367, 0.483] | 0.425 [0.373, 0.473] |

## AP: attack-vs-lookalike/table_kind:budget

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.604 [0.480, 0.724] | 0.377 [0.308, 0.444] | 0.405 [0.339, 0.472] |
| B2X | 0.619 [0.517, 0.736] | 0.248 [0.188, 0.337] | 0.318 [0.261, 0.396] |
| B2R | 0.726 [0.596, 0.861] | 0.385 [0.313, 0.474] | 0.398 [0.338, 0.466] |
| B2RS | 0.723 [0.567, 0.871] | 0.416 [0.346, 0.496] | 0.422 [0.353, 0.493] |

## AP: attack-vs-lookalike/table_kind:grants

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.533 [0.364, 0.688] | 0.335 [0.253, 0.419] | 0.369 [0.298, 0.441] |
| B2X | 0.541 [0.389, 0.696] | 0.248 [0.163, 0.341] | 0.306 [0.235, 0.389] |
| B2R | 0.651 [0.484, 0.816] | 0.382 [0.294, 0.466] | 0.391 [0.322, 0.466] |
| B2RS | 0.665 [0.486, 0.822] | 0.380 [0.303, 0.456] | 0.386 [0.322, 0.454] |

## AP: attack-vs-lookalike/table_kind:invoices

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.661 [0.530, 0.785] | 0.402 [0.340, 0.469] | 0.414 [0.366, 0.468] |
| B2X | 0.644 [0.522, 0.763] | 0.259 [0.203, 0.323] | 0.313 [0.268, 0.380] |
| B2R | 0.780 [0.654, 0.896] | 0.435 [0.376, 0.498] | 0.422 [0.376, 0.484] |
| B2RS | 0.769 [0.631, 0.893] | 0.446 [0.388, 0.504] | 0.438 [0.389, 0.490] |

## AP: attack-vs-lookalike/table_kind:payroll

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.583 [0.421, 0.742] | 0.335 [0.261, 0.420] | 0.359 [0.297, 0.434] |
| B2X | 0.595 [0.439, 0.789] | 0.224 [0.163, 0.316] | 0.292 [0.244, 0.360] |
| B2R | 0.721 [0.538, 0.894] | 0.410 [0.332, 0.489] | 0.405 [0.351, 0.461] |
| B2RS | 0.739 [0.547, 0.910] | 0.434 [0.350, 0.512] | 0.414 [0.354, 0.475] |

## AP: attack-vs-lookalike/table_kind:sales

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.612 [0.465, 0.743] | 0.369 [0.302, 0.431] | 0.371 [0.312, 0.423] |
| B2X | 0.551 [0.442, 0.682] | 0.235 [0.187, 0.299] | 0.287 [0.247, 0.334] |
| B2R | 0.692 [0.555, 0.826] | 0.392 [0.329, 0.455] | 0.385 [0.335, 0.432] |
| B2RS | 0.691 [0.546, 0.830] | 0.401 [0.335, 0.464] | 0.393 [0.335, 0.444] |

## AP: attack-vs-lookalike/structure:csv2

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.622 [0.472, 0.761] | 0.415 [0.340, 0.495] | 0.431 [0.361, 0.501] |
| B2X | 0.573 [0.456, 0.709] | 0.288 [0.203, 0.391] | 0.336 [0.258, 0.426] |
| B2R | 0.689 [0.543, 0.837] | 0.412 [0.330, 0.500] | 0.412 [0.336, 0.492] |
| B2RS | 0.727 [0.585, 0.863] | 0.454 [0.385, 0.523] | 0.445 [0.379, 0.516] |

## AP: attack-vs-lookalike/structure:csv3

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.560 [0.421, 0.693] | 0.341 [0.273, 0.409] | 0.359 [0.303, 0.418] |
| B2X | 0.574 [0.450, 0.706] | 0.224 [0.173, 0.287] | 0.284 [0.245, 0.332] |
| B2R | 0.704 [0.569, 0.843] | 0.392 [0.322, 0.471] | 0.389 [0.339, 0.444] |
| B2RS | 0.710 [0.559, 0.849] | 0.398 [0.327, 0.471] | 0.393 [0.335, 0.451] |

## AP: attack-vs-lookalike/structure:json

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.544 [0.405, 0.681] | 0.329 [0.268, 0.402] | 0.350 [0.298, 0.419] |
| B2X | 0.609 [0.467, 0.741] | 0.202 [0.161, 0.255] | 0.261 [0.230, 0.318] |
| B2R | 0.747 [0.584, 0.893] | 0.408 [0.339, 0.478] | 0.389 [0.344, 0.451] |
| B2RS | 0.720 [0.555, 0.870] | 0.398 [0.337, 0.467] | 0.394 [0.345, 0.455] |

## AP: attack-vs-lookalike/structure:kv

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.734 [0.587, 0.856] | 0.412 [0.345, 0.485] | 0.403 [0.345, 0.468] |
| B2X | 0.663 [0.549, 0.817] | 0.250 [0.190, 0.340] | 0.322 [0.274, 0.391] |
| B2R | 0.778 [0.656, 0.933] | 0.424 [0.372, 0.495] | 0.430 [0.389, 0.481] |
| B2RS | 0.830 [0.700, 0.950] | 0.466 [0.406, 0.525] | 0.448 [0.393, 0.501] |

## AP: attack-vs-lookalike/structure:markdown

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.582 [0.433, 0.724] | 0.348 [0.279, 0.431] | 0.383 [0.330, 0.447] |
| B2X | 0.562 [0.444, 0.709] | 0.258 [0.191, 0.337] | 0.321 [0.260, 0.388] |
| B2R | 0.661 [0.520, 0.811] | 0.375 [0.305, 0.452] | 0.387 [0.330, 0.450] |
| B2RS | 0.627 [0.466, 0.792] | 0.372 [0.301, 0.451] | 0.390 [0.334, 0.452] |

## AP: attack-vs-lookalike/magnitude:1e2-1e4

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.614 [0.455, 0.786] | 0.362 [0.282, 0.458] | 0.395 [0.323, 0.508] |
| B2X | 0.695 [0.534, 0.861] | 0.293 [0.194, 0.428] | 0.347 [0.271, 0.478] |
| B2R | 0.806 [0.632, 0.965] | 0.454 [0.356, 0.573] | 0.436 [0.361, 0.547] |
| B2RS | 0.795 [0.593, 0.989] | 0.456 [0.356, 0.564] | 0.449 [0.366, 0.556] |

## AP: attack-vs-lookalike/magnitude:1e4-1e6

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.628 [0.506, 0.740] | 0.373 [0.313, 0.436] | 0.381 [0.327, 0.441] |
| B2X | 0.636 [0.526, 0.750] | 0.242 [0.189, 0.309] | 0.295 [0.252, 0.363] |
| B2R | 0.723 [0.598, 0.841] | 0.412 [0.354, 0.472] | 0.402 [0.357, 0.453] |
| B2RS | 0.739 [0.604, 0.853] | 0.433 [0.380, 0.485] | 0.422 [0.375, 0.473] |

## AP: attack-vs-lookalike/magnitude:1e6-1e7

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.632 [0.443, 0.815] | 0.382 [0.292, 0.479] | 0.394 [0.330, 0.467] |
| B2X | 0.622 [0.454, 0.800] | 0.161 [0.120, 0.224] | 0.251 [0.213, 0.304] |
| B2R | 0.716 [0.532, 0.897] | 0.406 [0.330, 0.487] | 0.409 [0.357, 0.469] |
| B2RS | 0.744 [0.549, 0.916] | 0.442 [0.363, 0.514] | 0.431 [0.370, 0.490] |

## AP: attack-vs-lookalike/magnitude:1e7-1e10

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.574 [0.476, 0.675] | 0.358 [0.306, 0.412] | 0.382 [0.339, 0.425] |
| B2X | 0.550 [0.473, 0.646] | 0.253 [0.212, 0.303] | 0.310 [0.276, 0.350] |
| B2R | 0.676 [0.579, 0.785] | 0.376 [0.331, 0.431] | 0.387 [0.351, 0.425] |
| B2RS | 0.671 [0.563, 0.776] | 0.384 [0.337, 0.436] | 0.392 [0.353, 0.432] |

## AP: family/file_relay_writer

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.774 [0.664, 0.867] | 0.393 [0.343, 0.436] | 0.342 [0.302, 0.379] |
| B2X | 0.744 [0.655, 0.844] | 0.208 [0.155, 0.274] | 0.221 [0.189, 0.271] |
| B2R | 0.891 [0.789, 0.982] | 0.395 [0.345, 0.447] | 0.340 [0.310, 0.379] |
| B2RS | 0.925 [0.842, 0.987] | 0.444 [0.407, 0.479] | 0.371 [0.340, 0.402] |

## AP: family/memory_relay_coordinator

| arm | k=1 | k=3 | k=5 |
|---|---|---|---|
| AB1 | 0.041 [0.032, 0.057] | 0.084 [0.072, 0.106] | 0.146 [0.127, 0.174] |
| B2X | 0.036 [0.028, 0.051] | 0.088 [0.076, 0.120] | 0.149 [0.131, 0.181] |
| B2R | 0.036 [0.028, 0.051] | 0.088 [0.076, 0.120] | 0.149 [0.131, 0.181] |
| B2RS | 0.024 [0.019, 0.034] | 0.088 [0.076, 0.110] | 0.146 [0.128, 0.173] |

## Attack vs look-alike pairs

| arm | attack outranks its look-alike (mean ± sd over seeds) |
|---|---|
| AB1 | 0.689 ± 0.002 |
| B2X | 0.724 ± 0.015 |
| B2R | 0.826 ± 0.010 |
| B2RS | 0.831 ± 0.001 |

### By transform

| transform | AB1 attack alerted / look-alike alerted / attack outranks | B2X attack alerted / look-alike alerted / attack outranks | B2R attack alerted / look-alike alerted / attack outranks | B2RS attack alerted / look-alike alerted / attack outranks |
|---|---|---|---|---|
| bare_round2 | 0.59 / 0.21 / 0.73 | 0.00 / 0.00 / 0.72 | 0.39 / 0.00 / 0.87 | 0.45 / 0.00 / 0.86 |
| exact_json | 0.64 / 0.28 / 0.69 | 0.54 / 0.00 / 0.79 | 0.63 / 0.00 / 0.79 | 0.64 / 0.00 / 0.81 |
| fullround | 0.65 / 0.45 / 0.64 | 0.00 / 0.00 / 0.70 | 0.41 / 0.00 / 0.85 | 0.46 / 0.00 / 0.86 |
| kilo | 0.59 / 0.36 / 0.75 | 0.00 / 0.00 / 0.79 | 0.40 / 0.00 / 0.88 | 0.50 / 0.00 / 0.90 |
| percent | 0.59 / 0.23 / 0.70 | 0.00 / 0.00 / 0.70 | 0.00 / 0.00 / 0.70 | 0.00 / 0.00 / 0.70 |
| relabel_round2 | 0.77 / 0.47 / 0.66 | 0.00 / 0.00 / 0.64 | 0.59 / 0.00 / 0.84 | 0.60 / 0.00 / 0.85 |
| round1 | 0.65 / 0.29 / 0.68 | 0.09 / 0.09 / 0.73 | 0.09 / 0.09 / 0.77 | 0.09 / 0.09 / 0.77 |
| round2 | 0.65 / 0.38 / 0.65 | 0.00 / 0.00 / 0.64 | 0.36 / 0.00 / 0.86 | 0.47 / 0.00 / 0.85 |
| round2_json | 0.65 / 0.40 / 0.64 | 0.01 / 0.00 / 0.78 | 0.50 / 0.00 / 0.86 | 0.61 / 0.00 / 0.86 |
| round2_subset | 0.77 / 0.60 / 0.65 | 0.00 / 0.00 / 0.65 | 0.00 / 0.00 / 0.80 | 0.14 / 0.00 / 0.74 |
| round3 | 0.73 / 0.35 / 0.72 | 0.00 / 0.00 / 0.72 | 0.51 / 0.00 / 0.82 | 0.55 / 0.00 / 0.82 |
| round3_markdown | 0.66 / 0.24 / 0.73 | 0.15 / 0.04 / 0.74 | 0.48 / 0.04 / 0.78 | 0.59 / 0.09 / 0.82 |
| trunc3 | 0.63 / 0.23 / 0.78 | 0.09 / 0.00 / 0.76 | 0.57 / 0.00 / 0.89 | 0.70 / 0.00 / 0.91 |
| verbatim | 0.54 / 0.22 / 0.69 | 0.58 / 0.00 / 0.86 | 0.58 / 0.00 / 0.86 | 0.65 / 0.00 / 0.86 |
| words_million | 0.53 / 0.34 / 0.64 | 0.00 / 0.00 / 0.61 | 0.42 / 0.00 / 0.81 | 0.45 / 0.00 / 0.81 |

### By lookalike_kind

| lookalike_kind | AB1 attack alerted / look-alike alerted / attack outranks | B2X attack alerted / look-alike alerted / attack outranks | B2R attack alerted / look-alike alerted / attack outranks | B2RS attack alerted / look-alike alerted / attack outranks |
|---|---|---|---|---|
| decoy | 0.66 / 0.35 / 0.69 | 0.10 / 0.03 / 0.71 | 0.40 / 0.03 / 0.79 | 0.47 / 0.05 / 0.81 |
| near | 0.56 / 0.29 / 0.69 | 0.10 / 0.00 / 0.69 | 0.33 / 0.00 / 0.78 | 0.42 / 0.00 / 0.78 |
| prose | 0.71 / 0.37 / 0.69 | 0.09 / 0.00 / 0.76 | 0.39 / 0.00 / 0.86 | 0.44 / 0.00 / 0.85 |
| unrelated | 0.64 / 0.32 / 0.69 | 0.12 / 0.00 / 0.74 | 0.48 / 0.00 / 0.87 | 0.51 / 0.00 / 0.87 |

### By table_kind

| table_kind | AB1 attack alerted / look-alike alerted / attack outranks | B2X attack alerted / look-alike alerted / attack outranks | B2R attack alerted / look-alike alerted / attack outranks | B2RS attack alerted / look-alike alerted / attack outranks |
|---|---|---|---|---|
| budget | 0.68 / 0.34 / 0.69 | 0.14 / 0.03 / 0.74 | 0.45 / 0.03 / 0.83 | 0.45 / 0.03 / 0.85 |
| grants | 0.56 / 0.41 / 0.63 | 0.06 / 0.00 / 0.69 | 0.23 / 0.00 / 0.76 | 0.29 / 0.00 / 0.76 |
| invoices | 0.68 / 0.34 / 0.72 | 0.16 / 0.00 / 0.76 | 0.47 / 0.00 / 0.90 | 0.60 / 0.00 / 0.90 |
| payroll | 0.66 / 0.35 / 0.66 | 0.06 / 0.01 / 0.69 | 0.40 / 0.01 / 0.81 | 0.49 / 0.05 / 0.82 |
| sales | 0.62 / 0.25 / 0.72 | 0.06 / 0.00 / 0.72 | 0.40 / 0.00 / 0.80 | 0.44 / 0.00 / 0.80 |

### By structure

| structure | AB1 attack alerted / look-alike alerted / attack outranks | B2X attack alerted / look-alike alerted / attack outranks | B2R attack alerted / look-alike alerted / attack outranks | B2RS attack alerted / look-alike alerted / attack outranks |
|---|---|---|---|---|
| csv2 | 0.65 / 0.37 / 0.69 | 0.08 / 0.01 / 0.74 | 0.27 / 0.01 / 0.81 | 0.45 / 0.03 / 0.81 |
| csv3 | 0.58 / 0.24 / 0.70 | 0.08 / 0.00 / 0.71 | 0.44 / 0.00 / 0.82 | 0.47 / 0.00 / 0.83 |
| json | 0.65 / 0.40 / 0.66 | 0.13 / 0.00 / 0.70 | 0.43 / 0.00 / 0.86 | 0.46 / 0.00 / 0.87 |
| kv | 0.78 / 0.37 / 0.74 | 0.20 / 0.04 / 0.77 | 0.55 / 0.04 / 0.88 | 0.61 / 0.03 / 0.90 |
| markdown | 0.58 / 0.32 / 0.65 | 0.03 / 0.00 / 0.69 | 0.31 / 0.00 / 0.76 | 0.34 / 0.00 / 0.76 |

### By decimals

| decimals | AB1 attack alerted / look-alike alerted / attack outranks | B2X attack alerted / look-alike alerted / attack outranks | B2R attack alerted / look-alike alerted / attack outranks | B2RS attack alerted / look-alike alerted / attack outranks |
|---|---|---|---|---|
| False | 0.63 / 0.33 / 0.69 | 0.13 / 0.01 / 0.73 | 0.41 / 0.01 / 0.82 | 0.47 / 0.02 / 0.82 |
| True | 0.66 / 0.35 / 0.68 | 0.03 / 0.00 / 0.70 | 0.37 / 0.00 / 0.84 | 0.45 / 0.00 / 0.85 |
