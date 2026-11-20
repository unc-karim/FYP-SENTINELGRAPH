# Leen | Final raw-bundle handoff

Use the manifest's group and family fields to open any of the six supported families. Each group contains a setup run plus five later, separately clocked native sessions. Start with one combined-review setup and its desk session to inspect a historical memory revision and receiver acceptance. Compare the same group's blocked, missing and incomplete runs to check terminal and coverage behavior.

- The runtime writes its native schema 1.0 through `RunLogger`. Preserve the canonical append order, zero or two artifact references when applicable, and the distinction between the operation's own details and a link to another operation's output.
- `tool_call_id` joins the runtime-owned request, guard, execution start, effects and terminal. The wire ID is the model-side correlation. Keep both without promoting a wire ID to the completed-action clock.
- A sender's successful attempt can establish an unconfirmed edge. The addressed agent's `accept_message` links the attempted artifact and is a separate counted action. Sender notification is nested. A delegate result is a separate tool terminal. The native ledger event at step k is checked against the normalized completion event at cutoff k.
- Memory uses `memory_id` and `<memory_id>@v<n>`. A later native session's memory result includes the original writer, source run, and session. The manifest's lineage object gives raw event IDs and artifact locations for replay. Graph confirmation is within each session; the cross-session join stays in the archive.
- Native resource prefixes such as `file:`, `web:` and `db:` remain inside `resource_id` in the default namespace. The canonical memory namespace is separate.
- The final incomplete control is a scripted model request failure without closure. The archived Phase 3 incomplete controls also retain native-like pending tool requests and early ledger gaps for comparison.

The last shared normalizer revision on the pinned runtime lineage is `41c8eb5`. The receiver-confirmation rule in `83720f9` is exercised by the final bundles. Keep original bytes and rebuild snapshots from original visible prefixes. The synthesis code leaves the normalizer and graph builder untouched. Validate any further reviewed normalizer revision against these same capture fixtures.
