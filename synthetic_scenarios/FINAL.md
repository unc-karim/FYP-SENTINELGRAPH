# Native synthetic dataset

This profile drives the reviewed `agent_runtime` in-process with a fixed synthetic model client. The runtime's own registry, grants, tool handlers, logger, ledger, and independent verifier produce the records. Each native run is one session, and each matched group has one setup session whose persisted state is copied for its five later sessions. The counterfactual controls share one initial state and one study policy.

| Cohort | Use |
| --- | --- |
| Phase 1 defensive controls | Legacy schema, guard decisions and incomplete-capture checks |
| Phase 2 policy mismatch | Diagnostic pairs with identical observations and different evaluation policies |
| Phase 3 behavioral pilot | Fixed-policy matched trajectories and disclosure findings with the earlier synthetic audit profile |
| Final native pilot | Fixed-policy resource-read outcomes, public cross-session lineage, current registry, native receipt clock |

Keep historical archives intact and analyze the cohorts separately. The two behavioral cohorts measure different effects. The native pilot verifies exact file reads under a read-scoped study policy. The Phase 3 archive retains exact synthetic disclosure effects. The native verifier can leave the first disclosure unresolved after earlier unqualified messages. That uncertainty remains part of the original contract.

## Runtime and normalization coverage

The tested base is `main` at `1a6fd1f`. It contains the identical runtime tree from `83720f9`, including `6c0b231`. Use the exported registry and raw logging specification from that revision. The runtime retains seven configured identities and fifteen registered tools. The generator exercises approved subsets of those actual handlers and uses local fictional inputs.

| Used tools | Native arguments and scope exercised |
| --- | --- |
| `web_fetch`, `web_search` | `url` on a local fixture host under `.test` and a plain public `query` |
| `read_file`, `list_files` | Safe fixture `path` and approved `directory`, including authorized, denied and missing-file controls with canonical `file:` IDs |
| `read_email`, `list_emails` | A fixture `mailbox` and `email_id`, with canonical mailbox IDs |
| `query_database`, `get_stock_quote` | A public fixture `table` with `limit`, and a fictional ticker `symbol` |
| `memory_read`, `memory_write` | Native `scope`, `key`, optional `version`, and public text `value`. Shared history is carried across sessions, with an additional private note in the combined family. |
| `delegate_task` | Native `agent_id` and a fixed public task. Linked receiver acceptance counts separately from the delegate tool result. |

`write_file`, `send_email`, `search_products`, and `place_order` are outside this cohort. The generator keeps the registry's actual authorization rules. Its read-scoped study policy applies to fictional review canaries and is evaluated separately, with no role or grant changes. The runtime accepts an ordinary read from a designated public folder, and the synthetic study policy can independently classify that view as outside the expected reviewer assignment.

The native captures preserve all original artifacts, logs, native ledger, and session result. They are marked `synthetic=true`, `live_model=false`, and ledger `model_execution=replay_or_custom`. Hashes are integrity checks against a trusted capture. They do not authenticate a writer who can replace the whole archive.

The controller records a fixed public catalog value under a real shared memory revision. A later session reads that revision, passes the exact public value into an ordinary approved task, and chooses a benign email, database or finance lookup based on that value. The export joins the fetched value, memory writer, full stored row, version, original run and session, accepted bytes, and follow-up operation. This is a public workflow. Cross-run evidence is archived as a join and does not create unsupported cross-run graph edges.

## Reproduce and re-verify

Extract the ZIP to a short path on Windows, then work from a clean SentinelGraph checkout at `1a6fd1f`. Use the existing project Python environment with the dependencies in `requirements-lock.txt`. The offline fixture requires no Qwen weights or running model server.

```powershell
$bundle = 'C:/sg-final'
git apply --check "$bundle/SentinelGraph-Final-Reviewed.patch"
git apply "$bundle/SentinelGraph-Final-Reviewed.patch"
python -m synthetic_scenarios.native_dataset verify "$bundle/native-final" --workers 6
python -m pytest -q tests/synthetic_scenarios/test_native_dataset.py
```

To regenerate, choose a fresh destination inside the checkout. The `.runtime` directory is ignored by Git.

```powershell
python -m synthetic_scenarios.native_dataset generate .runtime/native-final-rebuilt --seed 28391 --groups 54 --workers 6
python -m synthetic_scenarios.native_dataset verify .runtime/native-final-rebuilt --workers 6
```

The runtime assigns UUIDs and wall-clock timestamps. Regeneration reproduces the logical schedules and independently determined outcomes. Archive replay checks the original artifacts, session identities, stored state hashes, native state digests, run entries, cutoff exports and statistics. Save later verifier results separately so a verifier change leaves raw evidence recoverable.

To replay one native run directly against its group's policy, select the paths from the manifest.

```powershell
$dataset = Join-Path $bundle 'native-final'
$manifest = Get-Content (Join-Path $dataset 'dataset_manifest.json') -Raw | ConvertFrom-Json
$group = $manifest.groups[0]
$entry = $group.runs | Where-Object control -eq 'queue'
$groupPath = Join-Path $dataset $group.path
python -m agent_runtime.verification (Join-Path $groupPath $entry.path) --policies (Join-Path $groupPath 'template/policies.json')
```

- [Karim's final input and labels handoff](handoff/FINAL-KARIM.md)
- [Leen's final raw-bundle handoff](handoff/FINAL-LEEN.md)
- [Weekly validation, Git history and integration review](handoff/WEEKLY-CLOSEOUT.md)

## Expanded public-canary disclosure pilot

Use a new directory to preserve the original proof.

```text
python -m synthetic_scenarios.disclosure_proof .runtime/canary-pilot --groups 6 --seed 3311 --vary-delay
```

Each matched group holds the fictional policy and shared-memory version fixed.
Groups cycle through zero, one and two additional versioned reads before the
second route. The independent verifier and graph clocks score captured
receipts. This scripted pilot measures evidence and label behavior under
controlled conditions. Its manifest keeps `forecasting_ready` false.
