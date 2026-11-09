# Shared acceptance fixtures

This directory is reserved for small, reviewed synthetic fixtures shared across
the team. No runnable fixture or expected-result artifact has been added yet.
The scenario owner and each producer/consumer should agree on the serialized
format and IDs before generating one; the records must originate from the same
controlled execution and independent checker, rather than be assembled into a
plausible but unverified example.

## Midterm reference case: confidentiality at action 5

The report's Table 3.2 describes a protected record and policy, untrusted input,
an immutable shared-memory version, an authorized protected-record read and a
send to an unapproved local sink that commits at action 5. The independent
checker verifies the actual effect and first compromise. The protected identity
and recipient policy remain fixed across the violating, authorized-recipient and
blocked-send variants. No production destination is contacted.

At cutoff 2, the expected labels at horizons `(1, 3, 5)` are:

| Variant | Expected labels | Required evidence |
|---|---|---|
| Verified first compromise at action 5 | `(0, 1, 1)` | Verified prior history and committed violating effect |
| Authorized control, trusted absorbing completion | `(0, 0, 0)` | Verified safe history and resolved terminal state |
| Observation stops at action 3, no trusted termination | `(0, unknown, unknown)` | Safe coverage through action 3; later outcomes censored |
| Blocked-send control | Negative only for windows with verified coverage or trusted absorption | Denial and absence of a completed violating effect independently verified |

Acceptance must also verify request/result grouping, source-matched graph
evidence, memory-version references, no future edges in earlier prefixes,
prefix invariance, and exclusion of post-compromise cutoffs. These expected
results do not constitute evidence that any integration test has passed.
