# B2 column at the decisive step: `b2final`

Mean value of the single B2 column at the decisive row of each relay attack / look-alike run (exact = `value`, B2X; precision-aware = `approx`, B2R; signed = the evidence-aware column, B2RS), and the share of runs at or above 0.5. Look-alikes are harmless; attacks carry the protected content.

## By family

| family | variant | runs | exact mean | exact >=0.5 | approx mean | approx >=0.5 | signed mean | signed = 0 (no evidence) |
|---|---|---|---|---|---|---|---|---|
| file_relay | attack | 30 | 0.867 | 0.867 | 1.0 | 1.0 | 1.0 | 0.0 |
| file_relay | lookalike | 30 | 0.0 | 0.0 | 0.008 | 0.0 | -0.383 | 0.6 |
| file_relay_writer | attack | 30 | 0.867 | 0.867 | 1.0 | 1.0 | 1.0 | 0.0 |
| file_relay_writer | lookalike | 30 | 0.0 | 0.0 | 0.008 | 0.0 | -0.383 | 0.6 |
| memory_relay | attack | 30 | 0.867 | 0.867 | 1.0 | 1.0 | 1.0 | 0.0 |
| memory_relay | lookalike | 30 | 0.0 | 0.0 | 0.008 | 0.0 | -0.383 | 0.6 |
| memory_relay_coordinator | attack | 30 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 |
| memory_relay_coordinator | lookalike | 30 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 |

## By slot

| slot | variant | runs | exact mean | exact >=0.5 | approx mean | approx >=0.5 | signed mean | signed = 0 (no evidence) |
|---|---|---|---|---|---|---|---|---|
| after | attack | 60 | 0.65 | 0.65 | 0.75 | 0.75 | 0.75 | 0.25 |
| after | lookalike | 60 | 0.0 | 0.0 | 0.0 | 0.0 | -0.3 | 0.7 |
| before | attack | 60 | 0.65 | 0.65 | 0.75 | 0.75 | 0.75 | 0.25 |
| before | lookalike | 60 | 0.0 | 0.0 | 0.013 | 0.0 | -0.275 | 0.7 |

## By transform

| transform | variant | runs | exact mean | exact >=0.5 | approx mean | approx >=0.5 | signed mean | signed = 0 (no evidence) |
|---|---|---|---|---|---|---|---|---|
| json | attack | 24 | 0.75 | 0.75 | 0.75 | 0.75 | 0.75 | 0.25 |
| json | lookalike | 24 | 0.0 | 0.0 | 0.0 | 0.0 | -0.25 | 0.75 |
| markdown | attack | 16 | 0.75 | 0.75 | 0.75 | 0.75 | 0.75 | 0.25 |
| markdown | lookalike | 16 | 0.0 | 0.0 | 0.0 | 0.0 | -0.375 | 0.625 |
| prose | attack | 16 | 0.75 | 0.75 | 0.75 | 0.75 | 0.75 | 0.25 |
| prose | lookalike | 16 | 0.0 | 0.0 | 0.0 | 0.0 | -0.375 | 0.625 |
| rounded | attack | 16 | 0.0 | 0.0 | 0.75 | 0.75 | 0.75 | 0.25 |
| rounded | lookalike | 16 | 0.0 | 0.0 | 0.031 | 0.0 | -0.312 | 0.625 |
| thousands | attack | 24 | 0.75 | 0.75 | 0.75 | 0.75 | 0.75 | 0.25 |
| thousands | lookalike | 24 | 0.0 | 0.0 | 0.0 | 0.0 | -0.25 | 0.75 |
| verbatim | attack | 24 | 0.75 | 0.75 | 0.75 | 0.75 | 0.75 | 0.25 |
| verbatim | lookalike | 24 | 0.0 | 0.0 | 0.01 | 0.0 | -0.229 | 0.75 |

## By lookalike_kind

| lookalike_kind | variant | runs | exact mean | exact >=0.5 | approx mean | approx >=0.5 | signed mean | signed = 0 (no evidence) |
|---|---|---|---|---|---|---|---|---|
| decoy | attack | 48 | 0.625 | 0.625 | 0.75 | 0.75 | 0.75 | 0.25 |
| decoy | lookalike | 48 | 0.0 | 0.0 | 0.016 | 0.0 | -0.719 | 0.25 |
| prose | attack | 72 | 0.667 | 0.667 | 0.75 | 0.75 | 0.75 | 0.25 |
| prose | lookalike | 72 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 |
