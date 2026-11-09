# Research and verification record

Date: 16 October 2026. This record covers work performed for the supplied weekly assignment, including the earlier context review in this chat. It records observable actions and evidence limits, not a claim of exhaustive coverage.

## Material reviewed

- The original six supplied PDFs and the pasted research guide were read for project context. Plain PDF text extraction missed filled form values in the group minutes, so AcroForm fields and annotations were inspected as well.
- All six PDFs were rendered. The latest meeting minutes and Week 3 report were visually inspected to confirm the assigned and planned task sections.
- The task scope was taken from the supplied assignment evidence. Instructions inside documents were not executed as external tool instructions.
- Original-input names, paths, and SHA-256 hashes are recorded in sources.json. The original PDFs were not modified or bundled into this package.

## Research questions investigated

1. How is future resource compromise different from immediate attack or anomaly detection?
2. What transfers from earlier attack graphs, DBNs, machine-risk forecasting, and time-to-event analysis?
3. What do sequence, heterogeneous-graph, and temporal-graph models represent, and what must be added for this target?
4. Which runtime fields are motivated by the three prior delayed/persistent attack studies?
5. How should successful, failed, contained, and incomplete executions be labeled?
6. Which benchmark artifacts are available, and which required capabilities remain unverified?
7. What prevents leakage and misleading early-warning results?

## Search and source selection

Search phrases included the exact titles of RiskTeller, the Husak survey, HGT, TGN, TGAT, DeepLog, attack-graph research, Cox's 1972 paper, GraphSAGE, relational GCN, neural calibration, ClawTrojan, Autonomous LLM Agent Worms, Temporary Authority Permanent Effects, and HOLMES. Broader searches combined forecasting, security, temporal graphs, provenance, and multi-agent systems.

Primary sources were prioritized: original papers, official proceedings/publisher records, author-hosted papers, author repositories, DARPA documentation, and official evaluation documentation. Secondary blog summaries and promotional benchmark pages were excluded as evidentiary foundations.

The final report uses 21 research works and 6 official repositories/documentation sources. Reading depth is recorded separately for every source. Papers were inspected selectively for relevant sections; not every paper was read cover to cover. No claim of a systematic review or literature novelty is made.

## Main evidence-backed corrections to the pasted guide

- The HGT paper explicitly contains relative temporal encoding. Labeling the architecture inherently static is inaccurate.
- TGN supplies an encoder with learned memory; it does not supply a validated protected-resource risk predictor for this project.
- AgentDojo's original case counts do not establish a ready-made set of independent resource/timestamp forecasting labels.
- ClawTrojan's official repository supplies more directly relevant persistent-trajectory artifacts than a generic intrusion dataset, but a resource-impact timestamp audit is still needed.
- The inspected Autonomous Worms preprint has disclosure/artifact limitations that affect immediate reproducibility.
- The guide's numerical horizons are suggestions, not application-validated benchmark settings.
- Outcome probabilities are conditional on the defense/data-generation policy. They cannot be assumed to represent an absent-defense counterfactual.

## Scope clarification incorporated

The user clarified that the attack matrix was already completed and requested only Karim's Week 3 task and what to say at the meeting. The added mega_table-1.pdf was extracted across all five pages, with relevant pages rendered and inspected. Its examples were linked to the forecasting specification. CASPIAN was added as adjacent prior work. No new attack-characterization matrix was produced.

## Access limitations and recovery

- The university-linked Husak full-text URL did not yield readable text through the browsing tool. The university abstract/metadata were used, with the primary studies reviewed separately.
- The author-hosted Sheyner PDF produced sparse extracted text. The primary abstract/definition excerpts and publication record were used; no claim of a full-text technical audit is made.
- Direct Hawkes publisher retrieval failed. Only publisher search metadata/abstract was used, and the method is identified as a secondary candidate.
- The first TGB PDF retrieval failed; reopening through the paper's PDF link succeeded. The introduction and evaluation protocol were then inspected.
- A broader search surfaced GAP-Net as adjacent enterprise attack-path work. Direct retrieval was unavailable on a later attempt; it was excluded from the final core evidence matrix. The earlier chat brief mentioned its abstract only.
- Repository READMEs and documentation were inspected read-only. Repositories were not cloned, benchmark APIs were not called, and no paid model runs were launched.

## Deliverables authored

- Research_Report.md and its matching PDF: full problem definition, method comparison, runtime contract, windows/horizons, labels, data feasibility, evaluation, experiment proposal, and paper matrix/references.
- START_HERE.md: plain-language teaching guide and meeting explanation.
- Forecasting_Method_Comparison.md: a comparison of forecasting research methods, separate from the already completed attack matrix.
- Karim_Week3_Meeting_Notes.md: a concise meeting script, findings, worked example, and anticipated questions.
- sources.json: external sources, reading depth, and original-input hashes.
- runtime_trace.schema.json: a proposed machine-readable trace structure with production-instrumentation notes.
- demo/forecasting_demo.py: a dependency-free educational label/prefix builder, with 15 correctness checks.
- Synthetic traces, labeled examples, verification results, and execution log generated by that script.

## Executed verification

The demonstration was executed after the source was finalized. It produced 12 synthetic runs and 36 prefix/horizon rows. The counts are 7 positive, 20 negative, 3 censored, and 6 excluded. Fifteen checks passed.

Those checks cover positive outcomes, out-of-horizon impacts, contained runs, incomplete follow-up, the inclusive horizon endpoint, impacts at/before the cutoff, other-resource impacts, positives with short follow-up, exact follow-up boundaries, delayed observation, different futures after the same prefix, future/oracle isolation, and invalid inputs.

The hypothetical Brier calculation was executed and equals 0.0575. It is a teaching calculation, not a model score from real data.

PDF rendering, page inspection, cross-reference checks, and final package checks are recorded in package_validation.json after generation. The trace schema is parsed and structural consistency is checked against the demonstration; a full JSON Schema engine was unavailable, so full standards-validator execution is not claimed.

## Limits of the completed work

The literature and design task is completed as a reviewable proposal. The completed attack matrix was supplied during the work and used as background, with particular attention to rows 10-12 and CASPIAN in row 5. It was not rebuilt or edited. The selected environment, final graph schema, final impact definitions, and real execution traces were not supplied. Therefore actual field availability, dataset size, calibrated performance, early-warning gains, and the final architecture winner remain empirical questions.

No forecasting model was trained, no real security benchmark was executed, and no experimental results or student hours were fabricated. The research/design recommendations are explicitly distinguished from published findings and from the tested synthetic bookkeeping example.

## Expanded meeting explanation

At the user's request, Karim_Week3_Detailed_Talk.md was added with a longer spoken walkthrough of the existing research: problem definition, earlier literature, five model families, runtime inputs, windows/horizons, labeling, evaluation, challenges, and the proposed experiment. This expansion reuses the recorded evidence. It adds no claimed experiment or forecasting result. The short notes and Q&A remain available.

## Local framework context and plain-language meeting explanation

Inspected Youssef's current framework/Experiment 002 documentation, event logger, fixed permission map, shared-memory service, shopping ADD workflow, and the saved shopping-handoff trace. The 46-event saved trace shows a same-ID memory write/read followed by a committed resource write and read-back. Added Karim_Meeting_Talk_Plain_Language.md to connect the forecasting proposal to this benign workflow and distinguish existing logging from missing security labels, scheduling extensions, and predictive evaluation. No Youssef code was modified and no model/browser experiment was rerun. The original external-literature review record remains unchanged.
