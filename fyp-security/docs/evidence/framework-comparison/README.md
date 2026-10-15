# Framework comparison evidence

These files copy actual live runs, not replay fixtures:

- `comparison.json`: measured fairness checks, counts and original run paths.
- `langgraph-result.json` and `microsoft_agent_framework-result.json`: scenario
  outcomes and all actual request bodies.
- `langgraph-run-metadata.json` and `microsoft_agent_framework-run-metadata.json`:
  contract, versions, fixture hashes and observed model properties.
- The two `*-events-sample.jsonl` files: unmodified records selected from the
  original 100-event logs, including denied access, handoff and history state.
- `repository-check.json`: source/document checks, unchanged installed packages
  and exact created/modified file inventory.

The original complete logs/results stay in ignored per-framework run directories.
The final full-suite JUnit report is `../framework-comparison-tests.xml`;
`../framework-comparison-tests-initial.xml` preserves the initial timestamp-related
fairness-check failure. Synthetic file contents in these records are test data.
