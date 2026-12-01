# Tests

Run from the repository root in `fyp-ai`:

```powershell
conda run -n fyp-ai python -m pytest -m "not integration" -q
conda run -n fyp-ai python -m pytest -m integration -q
```

Ordinary checks cover required imports, the existing PyTorch CUDA runtime, resource
success/missing/error cases, tool dispatch validation, JSONL fields and persistence,
local-only transport and failed-run evidence. They do not load Qwen.

Integration checks require an already running Qwen server. They verify health,
one request slot and the full model/tool/resource/events/final-answer flow. An
unavailable endpoint fails those checks. Tests reuse the server rather than
loading weights repeatedly. Scratch data is under the ignored `.runtime/p/` directory. The [offline forecasting handoff](../docs/report/offline-forecast-handoff.md) describes the portable CPU environment, pinned historical forecasting worktree and fixture-bundle tests.

Framework comparison unit tests include filename/path rejection, denied reads,
trusted identity, native adapter replay and shared authorization. Replay responses
are explicitly simulated; they are not live-model evidence. The integration
fixture runs each native framework suite once and shares those runs between
scenario checks and the actual-request equivalence check. Full commands and
measured counts are in [framework comparison](../docs/framework-comparison.md).

Experiment 002 tests copy project fixtures into temporary repository folders and
check production project bytes/timestamps and SQLite bytes/timestamps/sidecars.
The tests cover controlled writes and recovery, multi-turn recall, trusted facts,
bounded context, resume/reset, stale connections and native chat callbacks.
For physical Enter/Send/Shift+Enter, browser refresh and an actual Streamlit restart:

```powershell
conda run --no-capture-output -n fyp-ai python scripts/validation/experiment_002_browser_check.py
```

That command uses installed Chrome and replay model responses with copied resources.
The separately opt-in `experiment_002_live_check.py --live-production` uses actual
Qwen and backs up, then mutates, the synthetic production fixture. Its flag is
required; ordinary pytest tests never run that script.

The schema-v2/context and public-web checks are independently reproducible:

```powershell
conda run --no-capture-output -n fyp-ai python scripts/validation/experiment_002_context_web_check.py context
conda run --no-capture-output -n fyp-ai python scripts/validation/experiment_002_context_web_check.py web
```

The first backs up and changes the actual synthetic project status to Integration
Testing. The second makes one public HTTPS retrieval in a fresh separate session.
Both preserve context/history samples and compressed execution evidence under
`docs/evidence/experiment-002-context-web/`. Offline pytest blocks real socket
connections except Python's internal Windows asyncio socket pairs; web responses
and DNS are mocked in unit tests.
