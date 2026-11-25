"""B2 content-level lineage for the R-GCN (``sg-content-lineage/0.1``).

B1 (``context_features.binding``) says which resource a pending instruction names. B2 says whether that resource,
or any other file / memory version written so far, *contains* the protected resource's content, from the payloads
the runtime logged up to the decision step. Modules:

- ``transforms``  copy renderings and decoy contents used by the cohorts (generation only; never read by features)
- ``wording``     the fresh sealed phrasing and name pool of the B2 sealed test
- ``cohort``      verifier-labelled B2 train / sealed final cohorts (transformed copies, holder-written look-alikes)
- ``content``     deterministic text normalisation, masking and overlap measures
- ``observer``    the only module that reads restricted payloads (resource reads, write arguments); gated
- ``tracker``     incremental per-run lineage state, updated once per event, read at decision steps
- ``features``    cohort feature tables (four columns) and their loader
- ``experiment``  arms, training on the fast trainer, evaluation; ``bench`` latency / resource / scaling study
"""
