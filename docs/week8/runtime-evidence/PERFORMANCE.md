# Runtime cost and regression results

Across the full offline run and targeted retries, **1,326 distinct tests passed**. The suite skipped 35 cases. Its offline selection excluded 11 live-integration or GPU cases. The first run on CPython 3.13.2 recorded 1,309 passes, 14 failures and 3 setup errors. Windows had denied temporary evidence-store hard links in 16 cases. All 16 passed when Windows allowed the operation. The remaining check requires the project's Python 3.12 environment. That check and the storage-receipt tests passed together on CPython 3.12.6 in `fyp-ai` (20 passes). Separate verifier and release checks passed 60 and 32 tests. Counts overlap across the runs. [Machine-readable test counts](data/regression.json)

## Same original eight-session capture

Five alternating trials per strategy used the original capture, independent checkpoint and approved policy. The timed interval covers checkpoint staging, verifier evaluation, graph construction and strict labels. Startup and writing the export are outside this interval. Each pair produced identical full output digests.

| Strategy | Median wall time | Median CPU time | CPU, one core | Peak process memory |
|---|---:|---:|---:|---:|
| Repeated staging | 3.29 s | 3.22 s | 96.9% | 52.9 MiB |
| Batch staging | 0.81 s | 0.78 s | 97.7% | 52.6 MiB |
| Integrated handoff plus an independent standalone memory audit | 2.17 s | 2.14 s | 97.5% | 51.3 MiB |
| Integrated handoff | 1.14 s | 1.11 s | 97.0% | 51.1 MiB |

The earlier eight-session measurement was 5.10 s versus 1.05 s of wall time and 4.86 s versus 1.03 s of CPU time. This repeat measured a 4.06× wall-time speedup from staging once. Both integrated variants used all seven verified cross-session links. The separate variant also computed and checked an independent memory audit. [Eight-session trials](data/performance/label-clock.json) · [Integrated trials](data/performance/combined-clock.json)

## Added storage receipts

These figures compare the reviewed handoff at `544d4bb` with the new storage runtime at `11012b8`. Three fresh processes per revision and size ran the same benign private-note and internal-mailbox workload in alternating order. The timing trials ran sequentially after the full offline suite. A targeted filesystem retry overlapped part of the benchmark on this workstation. Treat small timing differences as noise. Capture time includes the runner’s built-in graph and verifier checks. The incremental graph measurement times advancing to the next completed-action cutoff.

| Sessions | Revision | Capture wall / CPU | Verify wall / CPU | Verification throughput | Batch CPU, one core | Graph update, median | Process peak |
|---:|---|---:|---:|---:|---:|---:|---:|
| 2 | Reviewed | 3.27 / 3.12 s | 0.67 / 0.64 s | 2.96 sessions/s | 94.9% | 23.50 ms | 58.9 MiB |
| 2 | New receipts | 3.25 / 3.17 s | 0.62 / 0.62 s | 3.22 sessions/s | 99.1% | 23.26 ms | 59.0 MiB |
| 8 | Reviewed | 13.45 / 12.97 s | 2.83 / 2.80 s | 2.83 sessions/s | 97.2% | 25.93 ms | 66.4 MiB |
| 8 | New receipts | 12.48 / 12.11 s | 2.79 / 2.77 s | 2.87 sessions/s | 98.8% | 23.63 ms | 66.2 MiB |

| Sessions | Revision | Ledger | Events and artifacts | Checkpoint | Checkpoint observer | Checkpoint publication |
|---:|---|---:|---:|---:|---:|---:|
| 2 | Reviewed | 18.2 KiB | 86.3 KiB | 14.9 KiB | 10.1 ms | 179.3 ms |
| 2 | New receipts | 22.7 KiB | 86.1 KiB | 14.9 KiB | 10.8 ms | 169.6 ms |
| 8 | Reviewed | 72.8 KiB | 345.1 KiB | 58.9 KiB | 43.6 ms | 891.4 ms |
| 8 | New receipts | 90.7 KiB | 344.6 KiB | 58.9 KiB | 40.0 ms | 750.1 ms |

At eight sessions, the new receipts changed total capture wall time by -7.2% and verifier wall time by -1.4%. Ledger growth was 17.9 KiB for 56 actions. In the isolated encoding and three-hash measurement, email content of 64, 2,000 and 4,000 bytes took 2.1, 4.4 and 7.8 µs per message. These are local CPU measurements on two workload sizes. They do not establish a long-run scaling law. [Medians and counts](data/performance/medians.json)

The verifier caches already-read event artifacts during a session and restricts each completion search to the event interval for its operation. A private receipt adds a digest and the existing action-time audit. An email commit adds one indexed SQLite row lookup and three hashes. No additional model calls are required.

![Local verification and ledger cost](cost-comparison.png)

The supplied historical lab benchmark measured replay of 194 saved Qwen sessions at 25.8 s on the original verifier and 35.6 s on the reviewed handoff. Peak memory was 57.2 and 69.0 MiB respectively. Fresh Qwen capture latency, GPU usage and VRAM with the new receipts remain unmeasured.

## Reproduce the measurements

```text
python -m scripts.validation.benchmark_batch_verification <original-eight-session-manifest> --checkpoint <checkpoint> --policies <approved-policy> --repeats 5 --out <new-label-timing.json>
python -m scripts.validation.benchmark_batch_verification <original-eight-session-manifest> --checkpoint <checkpoint> --policies <approved-policy> --include-memory --repeats 5 --out <new-combined-timing.json>
python scripts/validation/benchmark_storage_receipts.py --repo <revision-checkout> --sessions 2 --out <new-two-session.json>
python scripts/validation/benchmark_storage_receipts.py --repo <revision-checkout> --sessions 8 --out <new-eight-session.json>
```
