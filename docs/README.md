# Documentation index

Read in this order:

0. [Project handoff](project-handoff.md): current stage, completed work, folder tree and how to run the existing experiments.
1. [Environment audit](environment-audit.md): initial hardware, packages and gaps.
2. [Setup guide](setup-guide.md): exact Windows preparation and run commands.
3. [Local model](local-model.md): pinned artifact, launcher arguments and GPU evidence.
4. [Project structure](project-structure.md): responsibilities and deliberate reservations.
5. [Framework dependencies](framework-dependencies.md): official sources, versions and installation scope.
6. [Logging schema](logging-schema.md): event fields and ordering.
7. [Experiment 001](experiment-001-tool-call.md): execution path, results and limits.
8. [Troubleshooting](troubleshooting.md): observed workstation problems.
9. [Implementation report](implementation-report.md): final tree, tests, GPU measurements and sample events.
10. [Framework comparison](framework-comparison.md): native two-agent feasibility tests, fairness, recommendation and PowerShell commands.
11. [Experiment 002](experiment-002-stateful-multi-agent.md): local three-agent workflow, SQLite inspection, raw logs, UI and commands.
12. [Experiment 002 runtime cleanup](experiment-002-runtime-cleanup.json): exact removed paths and separately preserved historical evidence.
13. [Experiment 002 upgrade report](experiment-002-upgrade-report.md): controlled writes, persistent visible context, native chat input, offline/browser/live evidence and exact backup paths.
14. [Experiment 002 context/web report](experiment-002-context-web-report.md): schema-v2 working memory, full archive, migration, optional public GET and final cleanup evidence.
15. [Experiment 002 manual testing](experiment-002-manual-testing.md): startup, prompts, state inspection, shared-memory-only deletion and full runtime cleanup.
16. [Multi-agent runtime and synthetic environment](runtime-environment.md): configurable agents, tool registry, execution wrapper, synthetic environment, versioned memory, message lifecycle, config-driven runner and live smoke results.
17. [Runtime and verifier integration](runtime-verification-integration.md): trusted completed-action ledger on Hassan's recorder, receiver-confirmed delivery in the graph, live validation, handoffs for Leen, Hassan and Karim.
18. [Final live forecasting validation](validation/final-live-forecasting/README.md): frozen B1 and graph-only forecasters on 424 verified live Qwen sessions (accuracy, early warning), live overhead benchmark, model artifact manifest, evidence backup and restoration.
19. [Forecasting recovery](validation/forecasting-recovery/REPORT.md): registry-aware B1r and live-trained F10, pre-registered and scored once on a sealed live Qwen test; F10 is the default advisory forecaster (`models/forecasting/`), with FYP II gaps in [FYP-II.md](validation/forecasting-recovery/FYP-II.md).

`environment-freeze.txt` is the earlier environment snapshot; Experiment 002
dependency pins are recorded in the current requirements files.
`evidence/` contains small machine-readable results; large model/server files and
ordinary experiment logs remain ignored by Git.
