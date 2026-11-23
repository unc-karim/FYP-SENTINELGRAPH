"""Context-derived node features for the R-GCN (``sg-context-features/0.1``).

The graph export deliberately carries no message or shared-memory payloads. This package turns the *permitted*
textual context visible at a decision step into numerical node features, without changing the graph:

    step-t audit snapshot (the same ``audit_graph_at`` the R-GCN cache is built from)
        -> extract.context_items      permitted message / shared-memory events only, scrubbed of identifiers
        -> a context method           (one per experiment branch) -> one vector per context item
        -> store.ContextStore         per (run, step): node index -> vector row, with a pinned, versioned header
        -> model.ContextRGCN          input adapter (fixed width) next to the existing 38 node features

Shared layer (identical on every context branch): schema, scrubber, extractor, store, adapter/model, training and
comparison harness. Each branch adds exactly one method under ``context_features/methods/``.
"""
