# Forecasting method evidence comparison

This compares forecasting research methods; it does not recreate the completed attack matrix.


Each entry separates the original contribution from this report's proposed adaptation. Reading-depth details are in sources.json. Publication status is stated where relevant.

| Reference | Original contribution/task | Transfer and boundary |
| --- | --- | --- |
| R01: Husak et al., 2019 | Survey distinguishes attack projection, intention recognition, intrusion prediction, and security-situation forecasting. | Organizes the review. University abstract inspected; not an exhaustive full-text survey replication. |
| R02: Sheyner et al., 2002 | Automated attack-graph construction and analysis. | Structural foundation; possible transitions differ from observed runtime provenance. |
| R03: Frigault et al., 2008 | DBN incorporates changing exploit/patch conditions in network-security measurement. | Interpretable temporal risk candidate; probabilities and dependencies need adaptation. |
| R04: Bilge et al., 2017 | Machine profiles predict subsequent infection evidence. | Precedent for historical features/future labels; different entities and compromise mechanism. |
| R05: Cox, 1972 | Regression for censored failure times. | Time-to-impact foundation; proportional hazards and censoring assumptions require checking. |
| R06: Hawkes, 1971 | Foundational self-/mutually exciting point-process theory. | Secondary event-intensity candidate; intensity alone is not resource-impact probability. Publisher search abstract only. |
| R07: Du et al., 2017 | LSTM-based system-log anomaly detection and diagnosis. | Sequence-model inspiration; original output is not future resource impact. |
| R08: Hamilton et al., 2017 | Inductive node representations through sampled neighborhood aggregation. | Graph foundation; time and relation semantics need explicit treatment. |
| R09: Schlichtkrull et al., 2017 preprint | Relation-aware graph convolution for relational data. | Typed provenance baseline candidate; forecasting output and temporal treatment must be added. |
| R10: Hu et al., 2020 | Type-dependent attention and relative temporal encoding for heterogeneous graphs. | Appropriate typed-graph candidate; not inherently a static architecture. |
| R11: Xu et al., 2020 | Temporal attention and time encoding for inductive temporal graph representations. | Historical interaction candidate; a resource-impact head and labels are still needed. |
| R12: Rossi et al., 2020 | Event-driven graph representation learning with node memory. | Temporal-stream candidate; application memory, relation types, and episode state require explicit design. |
| R13: Huang et al., 2023 | Temporal datasets and realistic evaluation protocols; simple methods can be strong on some tasks. | Evaluation reference; results do not identify the winner for this project. |
| R14: Davis and Goadrich, 2006 | Relationship and important differences between PR and ROC analysis. | Supports reporting PR performance under class skew; metric implementation must be named. |
| R15: Guo et al., 2017 | Studies neural confidence calibration and post-hoc temperature scaling. | Calibration reference; findings do not guarantee the same method works best here. |
| R16: Debenedetti et al., 2024 | Tool-agent prompt-injection evaluation environment. | Candidate controlled task source; instrumentation and resource-impact timing still need auditing. |
| R17: Milajerdi et al., 2019 | HOLMES correlates suspicious information flows for real-time APT detection. | Provenance motivation; detection is not a validated future-impact forecast. |
| R18: Tan et al., 2026 preprint | ClawTrojan persistent-workspace attack benchmark and DASGuard defense. | Candidate delayed-attack source; reported ASR is not forecasting accuracy. |
| R19: Zha and Wang, 2026 preprint | Persistent-carrier re-entry and agent-worm propagation/defense. | Temporal feature motivation; inspected artifact-release limitations affect reuse. |
| R20: Santos-Grueiro, 2026 preprint | Commit-time authorization under temporary authority. | Witness/expiry feature motivation; stress-test findings are not deployment prevalence. |
| R21: Venkatesh et al., 2026 preprint | Cross-channel cascade detection and attribution with early-detection evaluation. | Adjacent comparator; resource-conditioned future-impact probabilities require a different target. |


Source details are in Research_Report.md and sources.json.
