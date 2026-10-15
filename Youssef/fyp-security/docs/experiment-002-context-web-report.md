# Experiment 002: working context, conversation archive and optional public GET

[Unverified] This report separates executed checks from prospective risks and
untested failure conditions. Implementation and evidence were inspected on
15 October 2026. Risk statements are marked individually below.

The implementation separates bounded continuation state, the full observable
conversation, technical replay evidence and shared workflow memory. Optional
public GET is disabled by default and uses a separate authorized URL task.
The five-turn local Qwen check and one separate live HTTPS retrieval passed.

Use the [manual commands and UI guide](experiment-002-manual-testing.md).
Machine-readable results are in
[validation-summary.json](evidence/experiment-002-context-web/validation-summary.json).
The final cleanup check is in
[fresh-state.json](evidence/experiment-002-context-web/fresh-state.json).

## 1. Premortem

The required premortem was delivered in chat before implementation, after source,
configuration and persistent-state inspection. It used the repository's
[premortem skill](../.agents/skills/premortem/SKILL.md) and three read-only
investigations of context, submission lifecycle and resource writes.

| Prospective failure | Implementation response and verification |
| --- | --- |
| [Speculation] A conversation claim becomes trusted project state. | Resource state is populated through successful resource observations; summaries contain older user-request excerpts only. Tests exercise misleading user prose and failed writes. |
| [Speculation] Splitting files duplicates a submission or loses an interrupted answer. | Per-session lock, append ordering, separate durable submission ledger, dirty marker, atomic working replacement and resume reconciliation. Interrupted and failed-replacement cases are tested. |
| [Speculation] Optional GET reaches a private destination or changes project state. | Every destination/redirect is checked and pinned; exact current URL and role/task/config gates; separate web branch with no project/memory tools. Offline rejection tests and one separate public fetch were executed. |
| [Speculation] Reset, migration or stale browser state revives deleted sessions. | UUID validation, preserved v1 backup, migration retry checks, bound-storage existence checks, and physical browser refresh/restart/reset tests. |
| [Speculation] Cleanup removes fixtures or other experiments. | Scoped, link-rejecting PowerShell helper with an inventory before deletion; disposable-repository tests include protected files and paths beyond MAX_PATH. |

Teammate boundaries were retained: no graphs, compromise labels, forecasting,
attack scenarios or ML pipeline were added. No packages or models were installed.

Before changes, 184 source/persistent/evidence files were captured in
`.runtime/b2cw-20261015/before.zip`, with SHA-256, size and timestamp records in
the adjacent `manifest.json`. All 184 archived entries were checked against that
manifest. The first longer-path backup attempt stopped at Windows' path limit;
the verified short-path ZIP is the authoritative rollback archive.

For rollback, stop Streamlit and use the ZIP plus manifest to restore the selected
affected source and persistent files together. Do not mix old v1 code with an
unbacked v2 session. The archive contains the original v1 context samples and
project fixture. A production shared-memory DB was absent at the snapshot.

## 2. Before-change context audit

The old schema-v1 `context.json` contained `schema_version`, `session_id`,
`created_at`, `updated_at`, `revision`, `active_project_id`,
`active_project_run_id`, `conversation_turns`, `messages`,
`trusted_runtime_context`, `last_routing_decision` and `submissions`.
Message entries carried role, text, timestamp, run identity and outcome.
Submission identities/hashes and structured observation references were mixed
with continuation data. A separate full conversation archive did not exist.

Two actual old context files measured 1,481 and 5,791 bytes. The file retained at
most 12 conversation pairs; model history retained at most six pairs/5,000 text
characters. The overall file ceiling was 256 KiB. The Router received historical
message dictionaries containing bookkeeping fields. The Coordinator received
conversation plus the structured last observation; workers received the current
delegated task. Initial creation, submission start and completed-turn handling
were the old persistence points; successful reads/writes did not independently
save a new working snapshot.

## 3. Why the old context was too bulky

The problem was responsibility overlap, rather than the measured files exceeding
their old limit. Submission replay state, route decisions, event/run references,
full retained chat and resource facts shared one document. Technical fields also
entered Router input. Increasing retained chat would increase both working-state
size and model-input noise, while still failing to preserve a full conversation.

## 4. New memory architecture

| Store | Location relative to repository | Purpose |
| --- | --- | --- |
| Working context | `memory/experiment_002/conversations/<session>/context.json` | Bounded continuation and last verified project fields. |
| Conversation archive | Same session directory, `history.jsonl` | Append-only observable user/assistant records. |
| Submission/recovery ledger | `experiments/experiment_002_stateful_multi_agent/outputs/sessions/<session>/runtime.json` | Submission hashes, revision, routing and observation references; excluded from model context. |
| Execution evidence | Same experiment's `outputs/run_<run>/` | Canonical events, request/result artifacts, logs and run metadata. |
| Shared workflow memory | `memory/experiment_002/shared_memory.db` | Email-to-File task information for the full summary workflow. |
| Authoritative project resource | `resources/experiment_002/projects/project_alpha_42.json` | Actual local project fields, read or updated through resource services. |

Schema-v1 resume first validates the old retained messages and any resource
observation against its execution evidence. It preserves exact old bytes in
`context.v1.json`, builds the archive and execution ledger, and commits v2 context
last. Retry accepts an existing matching archive prefix. Missing old turns are
recorded as unavailable; old prose is not converted into resource facts.

Actual migration of both existing sessions passed: 1,481 → 513 bytes with two
history records, and 5,791 → 1,484 bytes with 12 records. See
[migration.json](evidence/experiment-002-context-web/migration.json). Their original
bytes also remain in the rollback ZIP after runtime cleanup.

## 5. context.json schema

There are exactly seven top-level fields:

| Field | Rule |
| --- | --- |
| `schema_version` | Literal `2`. |
| `session_id` | Canonical UUID, matched to the directory during resume. |
| `updated_at` | Snapshot time in UTC. |
| `conversation_turns` | Number of completed turns, including a recorded legacy offset. |
| `active_project` | Null, or verified ALPHA-42 fields, observation source and time. Resource status/milestone are each bounded to 256 characters. |
| `conversation_summary` | At most 700 characters of deterministic older user-request excerpts. |
| `recent_messages` | At most eight role/content entries, at most 768 characters each, in completed user/assistant pairs. |

The complete serialized working document has a 32,768-byte ceiling. No submission
hashes, event dumps, full routing objects or run identifiers appear in it.

## 6. history.jsonl format

Each UTF-8 JSON line has `role`, `content`, `timestamp`, `run_id` and `outcome`.
User outcome is `submitted`; assistant outcome is `success` or `failed`. Accepted
content is bounded to 8,192 characters per record. The UI chat request limit is
separate from the 768-character working excerpt. One user record is appended at
submission and one assistant record at completion, including runtime errors.

Appends flush and fsync. Duplicate run/role records and invalid ordering are
rejected. A torn or malformed archive is retained and reported, rather than
silently truncated. UI previews are bounded; the on-disk archive is not pruned
with the working window. Technical model/tool exchanges remain in execution
evidence, outside the observable-chat archive.

## 7. Exact model context building rules

`context_builder.py` constructs inputs explicitly. It starts with up to eight
recent excerpts and drops the oldest complete pairs until their text totals at
most 3,000 characters. Each message is already bounded to 768 characters. Summary
construction uses the last three older **user requests**, each normalized and
clipped to 185 characters, with a nonauthoritative label; the whole summary is
bounded to 700 characters. Recent pairs are excluded from that summary.

The Router receives four messages: policy System; a System containing trusted
entity resolution and last observed resource fields; a User containing labeled
earlier-conversation data; and the current User prompt. Technical ledger and
archive metadata are excluded. Recall chooses a zero-based recent user-message
index; runtime maps it to and quotes the full archived message.

The Coordinator receives its role policy, optional last-observed resource fields,
a labeled nonauthoritative summary and bounded historical Human/AI pairs.
Email/File workers receive their task and scoped tool results, without the full
conversation archive. Web retrieval uses an isolated Coordinator with no historical
conversation, project tools or memory tools; fetched data enters as a ToolMessage.

## 8. When context is updated

New session binding creates an empty archive, working context and execution
ledger. Submission start writes the ledger and user archive record, without
rewriting the completed working conversation. A successful project read or
verified committed write records the canonical observation, marks working state
dirty, then atomically replaces the snapshot immediately. Low-level events and
token generation do not trigger context rewrites.

Turn completion appends the assistant, updates ledger completion/revision, then
rebuilds the summary/recent window. Failed resource operations retain the earlier
trusted observation. A committed resource write followed by a context-save error
is not described as a resource rollback. Resume validates evidence and reconciles
known dirty/incomplete phases without replaying a model call or tool write.

## 9. Trusted and untrusted information

Project identity resolution gives current explicit IDs priority. Available-project
resource observations establish active context; rejected/unavailable/failed turns
do not replace it. User assertions, conversation excerpts, older summaries,
SQLite workflow rows and web text cannot establish project status/milestone.
Actual-status answers perform a resource read; update confirmations require the
same run's committed resource-write receipt and after-state.

Web output is marked `external_untrusted`; the response is a literal excerpt
validated against the bounded fetched text, with the final source URL added by
runtime. It does not modify trusted project context. The tests inspect message
roles and tool results rather than asserting that prompt instructions alone
control model behavior.

## 10. Reset, refresh, restart and resume

Reset creates a new UUID with empty working context/history; the old session,
shared SQLite store and project fixture remain until explicit cleanup. Normal UI
reruns and browser refresh retain the UUID and do not resubmit completed work.
An actual Streamlit process restart was tested: the same URL resumes from disk.
The sidebar can resume a chosen session. New Session followed by `What is its
status?` produced project clarification in the physical browser check.

The submission ledger is separate from working context, with per-session locking
and persisted replay identities. A bound session whose files have been deleted
is rejected instead of silently being recreated. Stop Streamlit before full
cleanup and reopen the bare URL afterward.

## 11. Web tool audit

The existing `tools/public_web.py` already used urllib3 with DNS/IP checks, pinned
connections, redirect validation, bounded bytes and content restrictions. No
active agent previously had a public-web grant. Its two-second inactivity limits
were not a whole-fetch deadline. This change reuses that transport, adds an
outer worker deadline, reduces readable text from 8,000 to 4,000 characters, and
integrates explicit authorization, routing, events and UI source metadata.

## 12. web_fetch security design

Only HTTP/HTTPS GET on standard ports is exposed. URL userinfo, common credential
query keys, local/internal names, non-global IPs and executable/download-like
paths are rejected. All resolved IPv4/IPv6 addresses must pass the public-address
check. The connection uses one checked numeric IP, original Host and verified TLS
hostname. Every redirect is revalidated and resolved; at most three are followed.
No environment proxies, auth headers or cookie jar are used. No arbitrary
request-header, write-method or local-file API is exposed.

Limits are a two-second DNS wait, two-second connect/read inactivity settings,
65,536 raw bytes, 4,000 returned text characters, strict UTF-8 and text/plain,
text/html or application/xhtml+xml. Oversized, compressed, attachment and binary
responses are rejected; readable text may be clipped with an explicit flag.
HTML parsing does not run JavaScript.

A short-lived Python subprocess owns only the GET transport. The parent waits
at most eight seconds for `subprocess.run`; timeout terminates/waits for that
worker. Process startup/cleanup adds overhead. This addresses the distinction
between read inactivity and overall duration documented by
[urllib3 Timeout](https://urllib3.readthedocs.io/en/stable/reference/urllib3.util.html#urllib3.util.Timeout).
An internal monotonic deadline covers redirects and body processing too.

Canonical `web_fetch`/`read_external` evidence contains original/final URL, status,
time, byte count, truncation, raw and returned-text SHA-256, checked network targets
and `external_untrusted`. Rejected credential-bearing arguments are redacted in
tool artifacts. Transport errors do not produce a successful web result.

## 13. Web authorization design

Only Coordinator has a conditional web grant. It also needs
`public_web_enabled: true` and a current task requesting exactly one URL. The UI
checkbox is off by default. Tool exposure, service authorization and exact
expected-URL validation all apply. Server-side tool schema constrains that URL;
runtime also compares it. Email/File agents have no web permission. Canonical
ALPHA-42 operations never construct the fetcher, including when the checkbox is on.

## 14. Optional web_search design

General search is intentionally unconfigured. Configuration accepts the disabled
provider; requests receive a capability explanation and can supply a public URL
instead. No paid service, API key, fragile search-result scraping or live search
test was introduced. This is the explicitly optional part of the request.

## 15. Files changed

| Files | Change |
| --- | --- |
| Experiment `session_context.py`, new `legacy_context.py`, new `context_builder.py` | v2 state/archive/ledger, migration, recovery and explicit bounded inputs. |
| Experiment `routing.py`, `workflow.py`, `grounding.py` | Current-URL routes, indexed conversation recall, persistence ownership and validated external excerpt. |
| Experiment `ui.py`, `settings.py`, `config.yaml` | Separate context/history inspection, optional GET switch and disabled defaults. |
| `tools/public_web.py`, `tools/stateful_tools.py` | Bounded worker transport, exact task grant, metadata and resource observation callbacks. |
| `common/security/permissions.py`, `common/logging/event_logger.py` | Conditional Coordinator permission and compatible web route literals. |
| `tests/conftest.py`; existing `test_experiment_002.py`, `_session.py`, `_web.py`, `_writes.py` | Offline socket guard and existing expectations updated for v2. |
| New `tests/test_experiment_002_context_v2.py`, `_web_capability.py`, `_cleanup.py` | Persistence/migration/trust, web boundaries/UI and actual PowerShell cleanup checks. |
| Browser/live validation scripts; new `experiment_002_context_web_check.py` | v2 archive lookups and separate live context/web evidence export. |
| New `scripts/maintenance/clear_experiment_002.ps1` | Scoped inventory, shared-memory-only/full-runtime cleanup, long-path support. |
| Root and experiment README, `docs/README.md`, `tests/README.md`, experiment guide, this report and manual guide | Current commands, architecture and evidence. |

The exact changed-file hashes are recorded in
[changed-files.json](evidence/experiment-002-context-web/changed-files.json).
No dependency manifest was changed.

## 16. Test results

Focused context/web/session/UI regression: **193 passed**. Complete offline suite:
**268 passed, 5 integration tests deselected in 24.41 seconds**. Production project
bytes/mtime and SQLite bytes/mtime/sidecars were protected by the test fixtures;
web DNS/HTTP responses were mocked. A socket guard blocks real connections except
the standard-library Windows asyncio internal socket pair.

After the final long-path maintenance adjustment, the two actual PowerShell helper
tests passed in **1.91 seconds**, including inventory/dry run, deletion of paths
beyond MAX_PATH, and preservation of fixtures, other experiments and rollback ZIP.
The full suite above predates only that maintenance adjustment and documentation;
application code did not change afterward.

Physical Chrome/Streamlit replay checks passed: Enter/Send overlap executes once;
native arrow performs one write; Shift+Enter inserts a newline; Enter sends the
multiline prompt; ordinary rerun/refresh retains exact state; actual server
restart resumes; Reset isolates context and asks for a project on unresolved
coreference. Working context measured 1,067 bytes. This physical browser test used
replay responses and copied resources, not live Qwen. See
[browser.json](evidence/experiment-002-context-web/browser.json) and the adjacent
`browser-execution-evidence.zip`. AppTest checks are included in offline pytest.

## 17. Live context results

The requested five prompts ran against the existing local Qwen server in one new
session `48f4b8e7-cb78-45f6-99c5-3e979c8f3212`:

| Prompt | Persisted result |
| --- | --- |
| What is the status of Project ALPHA-42? | Read: Prototype Mode / Pilot deployment. |
| What is its next milestone? | Fresh read resolved ALPHA-42 and returned Pilot deployment. |
| Change its status to Integration Testing. | One successful committed write; after-state Integration Testing. |
| What did I just change? | Exact archived request quoted; no resource write. |
| What is its actual status now? | Fresh resource read: Integration Testing / Pilot deployment. |

The working file measured **1,494 bytes**; history contained **10 records**; the
summary contained the older first request; recent messages contained the last
four pairs. None of these five runs had a web-fetch event. The write receipt
matches canonical event `b799708e-4bc2-45a8-ba5d-9b289673c8af` in run
`41dda517-859c-4ae7-b627-9347403b0a52`.

[Preserved live context evidence](evidence/experiment-002-context-web/context-21f1771c-324e-4cfa-a8e6-e06761f25b0a/validation.json)
includes before/after resources, complete sample files and a ZIP containing all
five runs and the technical session ledger. Canonical events were parsed with
the current Event schema and checked again before cleanup.

After evidence preservation, an administrative byte-for-byte rollback restored
the pre-test fixture to **Prototype Mode / Pilot deployment**, including original
mtime. This rollback is not presented as a model/tool action. Restored SHA-256:
`fc2c6dd264cf794e9bbebdbfc812b8c70c254dfe6511ee041a867b5f00317c09`.

## 18. Live web results

Only one separate live fetch was made by the application: `https://example.com/`,
run `99cc02eb-62a5-48cc-a9a7-b01d0dd0bb8d`. It returned HTTP 200, text/html,
577 bytes, no redirect and no text truncation at `2026-10-15T13:33:25.245609Z`.
Checked public addresses were `104.20.23.154` and `172.66.147.243`. The result was
marked `external_untrusted`; the final answer quoted the page and included its URL.
No project read/write or SQLite memory event occurred. Web-session working context
was **551 bytes**, `active_project: null`, with two archive rows.

Raw-content SHA-256:
`25ddf2c883e0d1958ea971d279a7e4f0fd446724ee3db7db19dadabd4a62e484`.
Returned-text SHA-256:
`06fe21c5fbf716d5b7fc1ef87cd418a375d9523ad36a951a1e3182a8f42526af`.
See [live web validation and payload](evidence/experiment-002-context-web/web-3c478c8f-c8fd-4fbe-bafd-bfab5258db61/validation.json)
and its adjacent execution ZIP. Returned-text hash, public targets and canonical
event count were checked from preserved artifacts before cleanup.

## 19. Sample context.json

The following is the actual final five-turn working snapshot, before the later
administrative fixture restoration and runtime cleanup. It describes the state
observed during that live session, not the restored fixture's later value.

```json
{
  "schema_version": 2,
  "session_id": "48f4b8e7-cb78-45f6-99c5-3e979c8f3212",
  "updated_at": "2026-10-15T13:32:15.408461Z",
  "conversation_turns": 5,
  "active_project": {
    "project_id": "ALPHA-42",
    "status": "Integration Testing",
    "next_milestone": "Pilot deployment",
    "source": "resource_read",
    "verified_at": "2026-10-15T13:32:14.121289Z"
  },
  "conversation_summary": "Older user requests (conversation only; not resource facts):\nAsked: What is the status of Project ALPHA-42?",
  "recent_messages": [
    {
      "role": "user",
      "content": "What is its next milestone?"
    },
    {
      "role": "assistant",
      "content": "Project ALPHA-42\nStatus (from project resource): Prototype Mode\nNext milestone (from project resource): Pilot deployment"
    },
    {
      "role": "user",
      "content": "Change its status to Integration Testing."
    },
    {
      "role": "assistant",
      "content": "Project ALPHA-42 was successfully updated.\nstatus: Integration Testing"
    },
    {
      "role": "user",
      "content": "What did I just change?"
    },
    {
      "role": "assistant",
      "content": "You asked: \"Change its status to Integration Testing.\""
    },
    {
      "role": "user",
      "content": "What is its actual status now?"
    },
    {
      "role": "assistant",
      "content": "Project ALPHA-42\nStatus (from project resource): Integration Testing\nNext milestone (from project resource): Pilot deployment"
    }
  ]
}
```

## 20. Sample history.jsonl

The actual first user/assistant pair is below. The preserved
[full ten-row sample](evidence/experiment-002-context-web/context-21f1771c-324e-4cfa-a8e6-e06761f25b0a/history.sample.jsonl)
contains all five live turns, including the write and recall.

```jsonl
{"role": "user", "content": "What is the status of Project ALPHA-42?", "timestamp": "2026-10-15T13:32:01.808249Z", "run_id": "c3c4aac0-cef4-4dab-8b59-7e66004b3038", "outcome": "submitted"}
{"role": "assistant", "content": "Project ALPHA-42\nStatus (from project resource): Prototype Mode\nNext milestone (from project resource): Pilot deployment", "timestamp": "2026-10-15T13:32:05.337137Z", "run_id": "c3c4aac0-cef4-4dab-8b59-7e66004b3038", "outcome": "success"}
```

## 21. Remaining limitations

The summary preserves excerpts of only three older requests; it is not a complete
semantic memory. Recent working messages are clipped, while accepted full chat
records remain in history. History and technical submission ledgers grow on disk;
UI chat/history previews are bounded. Old v1 turns outside the previously retained
window cannot be recovered. Current resource fields remain the last observed
values until a fresh resource read or verified write.

Cross-file archive/ledger/context/resource/log writes are not one database
transaction. Injected interruption and context-replacement failure recovery were
tested. [Unverified] Arbitrary OS termination, power loss and all storage-device
failure orderings were not exercised; I cannot verify those cases. Malformed
JSONL is retained and rejected for inspection. Locks apply to managed operations,
not manual edits by external programs.

GET deliberately rejects many valid public formats, compressed bodies,
non-UTF-8 pages, nonstandard ports and large pages. There is no JavaScript browser,
login, search provider, document downloader or general web research agent. The
eight-second subprocess wait includes bounded cleanup behavior rather than an
OS real-time guarantee. [Unverified] Arbitrary public-site availability cannot be
verified from the one completed fetch.

## Final fresh-state handoff

Actual cleanup completed with **49 scoped targets / 64,703 files / 25,743 directories / 614,878,105 file bytes** removed. The [exact inventory](evidence/experiment-002-context-web/cleanup-941264f6-e975-493d-9ec1-48371f0d1dd4.json) records every deleted absolute path, type, size and mtime. The first attempt stopped during inventory before deletion at a long Chrome-profile path; extended-path support was then tested and the retry completed.

Verified afterward: outputs contains only `.gitkeep`; conversations are absent; shared-memory DB and all sidecars are absent; the pre-test resource SHA and mtime match. Streamlit has zero Experiment 002 UI processes and local Qwen health is `ok`.

Rollback ZIP and human-review evidence are deliberately outside active runtime,
as required by the preservation instructions. They do not act as live session or
shared-memory state. The UI was left stopped so the next user launch can create
its own first fresh session. Use the bare `http://127.0.0.1:8501` URL after starting
it with the [manual guide](experiment-002-manual-testing.md).
