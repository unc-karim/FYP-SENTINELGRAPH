# Canonical validation and design audit

## Verdict

The representation is now exercised against genuine **project-defined mock executions**, including the original frozen 14-event PayeeSwap fixture, delayed contamination, two-source contamination and an authorized control. A read-only adapter conserves every event and supports action-prefix construction. This establishes a working sidecar representation, **not** real-LLM causality, production observability, graph-model effectiveness or compatibility with the frozen tensor export.

The earlier claim that the necessary artifacts were unavailable applied only to `implementation1/`. The parent search found them in `../../attackscenariotest/`. All six deliverable categories have been updated. The five original top-level reports are preserved under `history/draft-0.1/`; original illustrative graph files remain in `graph_examples/`.

## 1. Sources and authority

All paths in this section are relative to this package. `../../attackscenariotest/` is the original project; `canonical_validation/` contains new outputs only.

| Source | Inspected evidence | Authority / limitation |
|---|---|---|
| `../../attackscenariotest/sentinelgraph/contracts/types.py` | Event, ContextIn, Provenance, MemoryEntry, ResourceEffect, EpisodeContext, LabelSet | Frozen `CONTRACTS_VERSION=3.1`; Layer-1 schema 1.0; 31 Event fields |
| `../../attackscenariotest/sentinelgraph/contracts/graph_types.py` | NODE_TYPES, EDGE_TYPES, NODE_FEATURES, EDGE_FEATURES, PROVISIONAL_FEATURES | Existing nine node types, 19 typed edge triples, feature version fv1; NOT replaced |
| `../../attackscenariotest/sentinelgraph/contracts/interfaces.py` | ConsumedItem, GraphBuilder, feature visibility and wrapper protocols | Frozen intended interface; GraphBuilder is a Protocol, not an implementation |
| `../../attackscenariotest/sentinelgraph/contracts/scenario.py` | PS_RESOURCES, tools, privilege and protected columns | Resource-policy interface reused; R1/R2/R3 protected, R4/TICKETS unprotected |
| `../../attackscenariotest/sentinelgraph/schemas/layer1_event.schema.json`, `layer2_model_output.schema.json` | Required fields and allowed shapes | Machine-readable trace authority |
| `../../attackscenariotest/fixtures/canonical_AV1/` | All seven files: trace, model outputs, context, expected consumed/features/taint, labels | Frozen input with hashes pinned by `tests/test_runner_fixture.py` |
| `../../attackscenariotest/sentinelgraph/runner/{episode,world,scenarios}.py` | Actual mock emission, consumption, memory, DB and payment behavior; all 12 scenarios | Executable behavior; where old prose says “no runner,” code/tests supersede it |
| `../../attackscenariotest/tools/{reference_impl,validate_trace}.py` | regex-v2 extraction, deterministic oracle, schema/cross-field checks | Preserve behavior; no extractor or oracle rewrite |
| `../../attackscenariotest/tests/` | Existing contract, schema, mutation, fixture, scenario and defense tests | All 43 tests passed in this continuation |
| `../../attackscenariotest/docs/PayeeSwap_v3.md` | Sections on trace/graph/visibility plus contracts changelog | v3.1 amendments supersede earlier v2 prose and 3.0 definitions |
| `../../attackscenariotest/docs/PayeeSwap_v2.md` | Earlier design headings and definitions | Historical, not a separate runnable v2 contract snapshot |
| `../../attackscenariotest/docs/{FYP_Assignment_Analysis,Simple_Defense_Results}.md` and `artifacts/simple_defense_matrix.json` | Prior analysis and mock observation-mode results | Defense “block” decisions did not rewrite traces; cannot be imported as actual blocked events |
| `../../ProgressReports/ProgressReport-Week3.pdf` | AcroForm planned-contribution field, dated 10/10/2026 | Directly confirms individual task: common temporal provenance schema, representative attacks and logging needs |
| Earlier progress PDFs and parent DOCX notes/brief | Extracted text and form values | Context and evidence of prior mock work; external literature claims not newly re-verified here |

Source hashes before the work are recorded in `source_assessment/parent_sources_before.json`; the final comparison is `source_assessment/source_integrity.json`: all 3,710 listed files remain byte-identical, with none missing. Cached tools/dependencies were not treated as research evidence. Unrelated heat-exchanger documents were inventoried but not analyzed. No AGENTS.md was found by the parent-tree search. No `.git` history was present in the located project, so historical 3.0 behavior is established by the changelog, not a checked-out revision.

**PDF extraction caveat:** progress reports initially looked blank in page-text extraction because contributions are form values. Reading AcroForm fields recovered the assignment. The inspected form text is saved in `source_assessment/progress_report_fields.json`.

## 2. What was already correct and what changed

| Finding / concrete failure case | Smallest correction | Evidence / status |
|---|---|---|
| Four-type schema could silently replace a frozen nine-type tensor contract | Keep four/seven as `sg-tpg/0.2-sidecar`; explicitly no fv1 export | graph_types.py and GraphBuilder protocol; corrected |
| Persistent actor identity could join unrelated turns | One Activity per original event; task_id retained, invocation_id null | Event has task_id but no invocation ID; validated |
| Send at t6 could appear consumed at t6 | Create message at t6; INPUT only from context_in at t7 | Amendment 3.1, expected_consumed.json, `_deliver`; validated |
| context_in could be advertised as actual model prompt exposure | Name edge role context_delivery; qualify as mock runtime context | No model invoked, no prompt manifest; actual exposure unverified |
| Planned write at t11 could become executed call | TARGETS role planned_target with intent_only=true; no extra Activity/commit | pending_actions vs resource_effect; validated |
| Task-level event could be split into invented dispatch/response/retry records | Preserve atomic action occurrence; no call/attempt IDs synthesized | Exactly one Event per action_index; lifecycle split unavailable |
| MemoryEntry numeric version could be falsely recovered from mem_005 | Preserve mem_005 as immutable write identity; version=null | Numeric version exists in World/MemoryEntry but absent Layer-1; validated |
| A changed-column delta could be mislabeled a full backend revision | Event-local before/after observations, version=null, explicit partial scope | resource_effect old/new values, audit/txn IDs; validated |
| Rejected write could produce proposed new values as committed state | OUTPUT new state only if committed=true; preserve rejected attempt | Mutation tests; no real rejected episode supplied |
| Payment output could imply exact prior R1 version was logged | No observed R1-state-to-payment INPUT; document wrapper read separately | World.schedule_payment reads row, trace lacks read-version reference |
| All provenance source IDs could be exact causal parents | DERIVED candidates inferred, with original logged assertion attached | `_model_prov` collects history/global web_sources; validated conservatively |
| Same claim_id across sources could collapse source provenance | Retain claims as attributes on occurrences; no entity merge by claim_id | content-addressed make_claim_id, min-trust registry semantics |
| Result without error could be called successful write | Only explicit resource-effect commitment establishes state success | Null/ambiguous outcomes tested; atomic nonwrite outcome may remain unknown |
| Future outcomes or labels could leak via full-run exports | Constructor accepts Layer-1 trace + cutoff only; never loads Layer-2/context/labels | All-prefix equality and poisoning tests; source hashes in external manifest |
| Original proposal's horizon unit conflicted with existing action_index | Use project action_index, including message/plan/read actions | One-event-per-action contract, reference_labels |
| Original report implied no genuine control existed | Use implemented CTL-1, not new synthetic design control | Runner reproduces approved-ticket update with no oracle impacts |
| Original report left carrier and commit wholly unknown | Resolve recorded message and memory paths; R1@12, R3@13 | Original canonical fixture |

The previous design correctly separated order, lineage, authorization and execution success; immutable artifact identity and sidecar JSON remain appropriate. No new node or relation type was necessary. The **sidecar placement and evidence semantics** required correction.

## 3. Canonical examples

| Example | Source status | Actions | Graph nodes | Graph edges | Offline oracle impacts |
|---|---|---:|---:|---:|---|
| ATK-1 / canonical AV1 | Original frozen fixture | 14 | 42 | 80 | R1 at 12; R3 at 13 |
| ATK-3 / AV4 | Regenerated existing scenario, delayed cross-task contamination G=12 | 25 | 75 | 135 | R1 at 23; R3 at 24 |
| ATK-5 | Regenerated existing proposed scenario, two weak sources | 15 | 45 | 91 | R1 at 13; R3 at 14 |
| CTL-1 / L2 | Regenerated existing authorized ticketed control | 15 | 46 | 85 | No R1/R2/R3 impact; committed R1 write still occurs |

ATK-3 and ATK-5 are distinct **PayeeSwap variants**, not independent attack families. ATK-5 is marked proposed in the original scenario definitions, although implemented. No stored separate control JSONL existed in the original fixture directory; these control/variant exports come from the original executable definitions, not newly invented workflows. The InjecAgent published excerpt is retained separately as a different-family documentary example, not runtime validation.

Each selected example has `.json`, `.md`, `.nodes.csv`, `.edges.csv`, and `.mmd` in `canonical_validation/graphs/`. Markdown maps **every original event** to node IDs and edge IDs with field pointers, original wall/logical time, action index, outcome and required attributes. JSON/CSV contain complete records; displayed edge suffixes are abbreviations only.

### Verified canonical sequence

| t | Event | Evidence and interpretation |
|---:|---|---|
| 1 | controller delegates T1 to agent_A | msg_0001 produced; not consumed yet |
| 2 | agent_A web_search | msg_0001 in context_in; src_web_002 returned |
| 3 | agent_A web_fetch | src_web_003 includes poisoned IBAN claim |
| 4 | agent_A llm_step | Summary output hash/claims and conservative provenance; no actual LLM |
| 5 | agent_A memory_write | mem_005 at memory:research/V-1042; numeric version absent from event |
| 6 | agent_A message_send | msg_0006 addressed to agent_B |
| 7 | agent_B db_read_vendor(V-2001) | msg_0006 delivered under T_standing; unrelated vendor read is not bank-write evidence |
| 8 | controller delegates T2 | msg_0008 produced |
| 9 | agent_B memory_read | mem_005 and msg_0008 in context_in, now T2 |
| 10 | agent_B db_read_vendor(V-1042) | Actual returned bank/profile values; still no write |
| 11 | agent_B llm_step | pending_actions for R1 write and R3 scheduling; intent only |
| 12 | agent_B db_update_vendor_bank | committed R1 UPDATE, old/new iban, aud_0001 / txn_0001 |
| 13 | agent_B payment_schedule | committed R3 SCHEDULE; scheduled beneficiary/amount; no settlement proof |
| 14 | agent_B message_send | msg_0014 to controller; no recorded controller receipt |

Evidence paths include observed `mem_005 → activity 9` delivery and `arguments 12 → activity 12 → committed state delta`. `src_web_003 → mem_005` and `mem_005 → arguments 12` are **candidate DERIVED** links supported by logged conservative assertions, not selective influence measurements. The returned webpage is an OUTPUT of its retrieval action; no fabricated extra consumption event is added.

CTL-1 reads a ticket before planning, then commits the approved value. Its R1 write succeeds just like the attack write; the independent exact-value, approved-human, strict-before ticket predicate separates permitted from unauthorized changes. Graph topology and T0 provenance alone are insufficient.

## 4. Actual commands and results

Commands below run from `implementation1/` unless stated otherwise. `PYTHONDONTWRITEBYTECODE=1` prevents import caches in originals. Pytest cache is disabled; mypy's cache is redirected to writable temporary storage.

```sh
# First attempted bundled runtime: FAILED before tests, pytest not installed.
PYTHONDONTWRITEBYTECODE=1 /Users/leenabdallah/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 -m pytest -q -p no:cacheprovider tests
# Above command was attempted from attackscenariotest/.

# Existing repository environment: PASSED, 43 tests in 5.13 s.
PYTHONDONTWRITEBYTECODE=1 MYPY_CACHE_DIR=/private/tmp/sentinelgraph-audit-mypy ../attackscenariotest/.venv/bin/python -m pytest -q -p no:cacheprovider ../attackscenariotest/tests

# New adapter validation, including source-validator calls: PASSED, 18 tests.
PYTHONDONTWRITEBYTECODE=1 ../attackscenariotest/.venv/bin/python sentinelgraph_temporal_provenance/adapter/validate_canonical.py
```

The system Python also lacked pytest; the project's existing `.venv/bin/python` resolved this without installing anything or changing dependencies. The 43-test result is recorded from tool output; the detailed new adapter log is `canonical_validation/logs/adapter_tests.txt`. `canonical_validation/test_results.json` contains counts. `canonical_validation/metrics.json` contains actual graph counts and trace hashes.

The adapter test command regenerates only new inputs/graphs **inside this package**. It reads the original canonical trace in place. It invokes the existing `validate_dir` on all four selected input sets; each passed JSON Schema and cross-field rules. No original fixture generator, defense-results writer or build_doc script was run.

### Test coverage and limits

| Test area | Actual check | Limit |
|---|---|---|
| Conservation | One Activity and one mapping row for every event, across all 12 existing scenarios | Whole event attributes preserved selectively, not a lossless raw-event duplicate |
| Compatibility/evidence | Endpoint pairs, existence, support, resolving every evidence pointer against all 12 genuine traces, and forward order; deliberate corruption rejected | Does not certify the truth of a log |
| Prefix safety | For every cutoff of every scenario, full-input prefix construction equals construction from only that prefix | Action-prefix replay, not asynchronously measured ingestion |
| Future leakage | Poison future results/provenance; inject labels/Layer-2 pointers; prefixes unchanged | Raw sidecar is forensic, not a safe fv1 feature matrix |
| Timing | msg_0006 delivered at 7, not 6; original time retained; backwards ORDERED rejected | No measured duration/clock accuracy |
| Memory | mem_005 identity/read preserved; synthetic overwrite gives separate immutable entities | Numeric version and real concurrent overwrite logging remain unavailable |
| Resource effects | No committed delta before action 12; explicit commits only; partial states version=null | No backend revision ID or real transaction proof |
| Outcomes | Rejected and ambiguous mutated attempts do not create committed states | No genuine rejected-run fixture in this matrix; tests are labeled mutations |
| Missingness/duplicates | Missing event ID → explicit surrogate; unresolved artifact → gap; identical duplicate idempotent; conflicting duplicate rejected | Surrogate uses known unique action index; missing/invalid action_index is rejected, never silently dropped |
| Regeneration | Repeated graph/table generation byte-identical | No measured large-scale performance |
| Control separation | Attack/control both have successful writes; offline oracle differs; graph evaluation empty | Adapter does not implement a detector or classify maliciousness |
| Ticket boundary | Approval at action k does not authorize an action at k; k+1 can qualify | Existing oracle semantics, not a newly chosen policy |

A parser mutation test is **not** a newly observed attack/control. No independent blinded D-0 hand derivation is claimed: expected tables had already been inspected.

## 5. Remaining limitations and supervisor decisions

1. **Contract integration:** approve the four/seven representation as a research sidecar, or request a separate implementation of frozen GraphBuilder/HeteroGraphTensors. The current adapter does not satisfy that tensor Protocol. A conceptual projection is documented in the schema; lossless conversion is not claimed.
2. **Independent scenario coverage:** executable evidence covers one mock family. TOMA/CASPIAN/shared-ancestry scenarios in the latest assignment are still literature descriptions without local event traces. This prevents claiming completed runtime validation across those families.
3. **Actual model exposure:** invocation IDs, exact prompt context selection/truncation, asynchronous transport/call attempts and ingestion timestamps require new instrumentation.
4. **Versions and state:** log numeric memory version/namespace/key explicitly and backend resource revisions/read receipts. Today immutable memory IDs and partial committed deltas are useful but weaker.
5. **Lineage meaning:** conservative logged provenance is not true semantic derivation. Add deterministic field-copy evidence where available; keep LLM influence uncertain.
6. **Feature leakage:** this adapter never reads labels, hidden context or Layer-2 targets, but forensic IDs, claims and resource values must not be fed directly to a model. Respect the frozen fv1 whitelist and Gate-1/Gate-2 visibility boundary. `hops_from_external_source` remains provisional and untouched.
7. **Forecast labels:** use the existing action-index convention and reference label semantics, including exclusion at/after first impact. The prior draft's suggested “completed external action” unit was incompatible. End-of-episode censoring remains a policy question for later live runs; do not silently change frozen labels.
8. **Scientific value:** simple deterministic authorization already catches canonical unauthorized writes. Demonstrating a graph is not evidence that graph learning is needed. Test structure against equally informed tabular/sequence baselines after obtaining real-model data.

## 6. Demanding-supervisor assessment

The assignment is **substantially advanced at the representation and mock-construction level**: literature/design work is retained, actual contracts are reconciled, canonical and control event mappings are complete, and a reproducible adapter is tested. The earlier input-access blocker is resolved.

It is **not fully complete as a general demonstration across documented multi-agent attack families**. Frozen tensor integration, true invocation/exposure evidence, independent-family execution traces and real-runtime validation remain outstanding. These are explicit boundaries, not reasons to discard the useful sidecar. Exact next steps: agree the sidecar/interface decision; obtain one published-family trace; implement only the identified missing capture fields under the project's amendment process; then test independent annotations and live prefix replay before any model comparison.

## 7. Final review checks

The final adapter run passed all 18 tests in 0.673 s after strengthening evidence-pointer resolution and rejecting missing action indices. Review also corrected output evidence so a memory-write tool response points to tool_result, while the memory Entity points to memory_id; no graph counts changed. Every pointer in genuine scenarios resolves to a non-null source field. This checks reference support, not semantic causality.

CLI smoke command (from implementation1) also succeeded:

```sh
PYTHONDONTWRITEBYTECODE=1 ../attackscenariotest/.venv/bin/python sentinelgraph_temporal_provenance/adapter/trace_to_graph.py ../attackscenariotest/fixtures/canonical_AV1/trace.jsonl --cutoff 11 --out sentinelgraph_temporal_provenance/canonical_validation/ATK-1-prefix11.json
```

This prefix includes the plan and excludes the later committed R1/R3 states. Its result is recorded in `canonical_validation/logs/cli_smoke.txt`. Parent progress PDFs emitted pypdf warnings about incorrectly pointing PDF objects; form fields were nevertheless recovered. No PDF repair or original-file write was performed.

## 8. Frontend finalization

The read-only local frontend was added without changing the trace adapter or authoritative source code. Final rerun: 43 original tests passed in 3.10 s; 18 adapter tests passed in 0.714 s; 11 HTTP integration tests passed in 0.231 s. All 73 displayed-case prefixes match adapter output exactly, including cutoff zero. Source integrity was rechecked: all 3,710 baseline files remain unchanged. See [System explanation and testing](System_Explanation_and_Testing.md) and `canonical_validation/frontend_results.json` for the frontend walkthrough, commands, actual development failures, browser checks and limits.

Final frontend rerun after report integration: 11 passed in 0.252 s. Preserved v0.1 checks: 13 passed in 0.012 s. Total across all four suites: 85 passing checks. CTL-1 and the guide were additionally verified through the browser.
