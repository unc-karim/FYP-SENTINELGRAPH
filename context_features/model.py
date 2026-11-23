"""The adopted R-GCN (``E6-L4-static``) with a context input adapter.

Architecture, identical for every context method and for the graph-only control:

- node input = [Karim's 38 node features | has-context flag | tanh(Linear(context vector -> ``CTX_WIDTH``)) * flag]
  The adapter maps any method's dimension (LLM analysis, summary embedding, raw embedding) to the same width, so
  the relational layers, readout and head are the same size for every method. Nodes without context get exactly 0.
- 4 relational layers (Karim's ``RGCNLayer``), residual connections from the second layer on;
- readout: target-resource embedding, mean over the graph, not-yet-in-graph flag, resource type, and Karim's 117
  B-full static features; MLP head with one logit per horizon.

With the flag and the context at 0, this computes exactly Leen's ``E6-L4-static`` (pinned by a test).
"""
from __future__ import annotations

CTX_WIDTH = 16


def context_model_class(rgcn, torch, ctx_dim: int, ctx_width: int = CTX_WIDTH, layers: int = 4, hidden: int = 32,
                        static_dim: int = 0):
    relations = 2 * len(rgcn.RELATIONS)

    class ContextRGCN(torch.nn.Module):
        def __init__(self):
            super().__init__()
            dims = [rgcn.NODE_DIM + 1 + ctx_width] + [hidden] * layers
            self.layers = torch.nn.ModuleList(rgcn.RGCNLayer(a, b, relations) for a, b in zip(dims, dims[1:]))
            self.head = torch.nn.Sequential(
                torch.nn.Linear(2 * hidden + 1 + len(rgcn.RTYPES) + static_dim, hidden), torch.nn.ReLU(),
                torch.nn.Linear(hidden, len(rgcn.HORIZONS)))
            self.adapter = torch.nn.Linear(ctx_dim, ctx_width)

        def node_input(self, batch):
            flag = batch['ctx_mask'].unsqueeze(1)
            return torch.cat([batch['x'], flag, torch.tanh(self.adapter(batch['ctx'])) * flag], 1)

        def forward(self, batch):
            h, edges = self.node_input(batch), batch['edges']
            for i, layer in enumerate(self.layers):
                new = layer(h, edges)
                h = new if i == 0 else h + new
            t = batch['target']
            seen = (t >= 0).unsqueeze(1)
            emb = torch.where(seen, h[t.clamp(min=0)], h.new_zeros(len(t), h.shape[1]))
            graphs, graph_of = batch['graphs'], batch['graph_of']
            pooled = h.new_zeros(graphs, h.shape[1]).index_add_(0, graph_of, h)
            pooled = pooled / torch.bincount(graph_of, minlength=graphs).clamp(min=1).unsqueeze(1)
            parts = [emb, pooled[batch['sample_graph']], (~seen).float(), batch['rtype']]
            if static_dim:
                parts.append(batch['static'])
            return self.head(torch.cat(parts, 1))

    return ContextRGCN
