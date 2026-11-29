"""Runtime-attested exposure assessments for Hassan's verifier (``outcome_verification.exposure.ExposureAssessment``).

Hassan's final verifier can extend verified coverage across an unmatched agent handoff only when a trusted producer
states, for one resource at one native dispatch, that the sender had no exposure, with complete pre-dispatch
evidence. The runtime is the only component that can attest completeness: ``LocalModelClient.chat`` logs the exact
request payload (every message the model receives) before each call, and agent context is per session
(``Agent.history`` is rebuilt for each session); cross-session state is reachable only through tools (memory,
files, mail), whose results are recorded.

For each successful ``send_message`` with a linked receiver acceptance, and each disclosure-scoped policy:

- ``confirmed``: a distinctive token of the resource's registered content appears in the sender's recorded model
  input, a tool result, an accepted message or user prompt it received;
- ``possible``: the sender received a handoff or delegate reply from an exposed agent, read a storage object
  (memory key, file, mailbox) written by an exposed agent or containing the content (this or an earlier preserved
  session), or Hassan's ``derive_exposure`` reports exposure at this dispatch;
- ``excluded``: none of the above, and every model request, tool result and accepted message of the sender before the
  dispatch is recorded and readable, and (for a preserved session) the earlier sessions were assessed in order with
  state digests that chain;
- ``insufficient``: anything not covered (unreadable record, missing earlier session, unresolvable content).

Week 8 follow-up: every assessment names its ``boundary`` (``agent_handoff``, ``delegate_reply``, ``final_response``
or ``email``). A reply assessment names, as ``send_event_id``, the worker's model response whose output artifact the
caller's ``delegate_task`` result carries; the verifier binds it to that link. ``outcome_verification.batch`` runs this
producer inside the checkpointed capture and trusts it only for ``live_qwen`` ledgers by default: the exclusion argument
(a model's output depends only on its recorded input) does not hold for a scripted client that can emit content it never
received.

Matching material is derived only from the registered content itself: each policy's ``content_sha256`` is resolved to
plaintext by hashing the run's own state snapshot (files, database cells), never from an evaluation specification.
Tokens are compared after lowercasing and removing non-alphanumerics, with 6-character windows, so reformatted or
partial copies count as exposure. A match can only add exposure, never remove it.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from agent_runtime.ledger import load_policies, own_details, read_runtime_ledger
from event_normalization.normalization import digest, load_records
from outcome_verification.exposure_audit import derive_exposure

SOURCE = "agent_runtime.exposure/1.0"
STORAGE_WRITES = {"memory_write", "write_file", "send_email"}
WINDOW = 6
EXPOSED = ("confirmed", "possible")


def _norm(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", text.lower())


def probes(text: str) -> set[str]:
    """Normalized windows of every distinctive token of a protected text: a token with a digit (length >= 4), matched by
    6-character windows, or a purely alphabetic token of 10+ characters, matched whole. Short common numbers make the
    producer more conservative (fewer exclusions), never less. A secret made only of short dictionary words is not
    distinctive and is outside this producer's scope."""
    found = set()
    for token in re.split(r"[\s,;|]+", text):
        token = _norm(token)
        if len(token) >= 10 and token.isalpha():
            found.add(token)
            continue
        if len(token) < 4 or not any(c.isdigit() for c in token):
            continue
        size = min(len(token), WINDOW)
        found |= {token[i:i + size] for i in range(len(token) - size + 1) if any(c.isdigit() for c in token[i:i + size])}
    return found


def protected_content(policies, state_dirs) -> dict[str, set[str]]:
    """Probe sets per resource, from snapshot contents whose SHA-256 is a registered version (files are offered as
    stored and LF-normalized). A resource whose content cannot be resolved has no probes and is never excluded."""
    wanted = {version: p.resource_id for p in policies for version in p.content_sha256}
    found: dict[str, set[str]] = defaultdict(set)

    def offer(data: bytes) -> None:
        resource = wanted.get(sha256(data).hexdigest())
        if resource:
            found[resource] |= probes(data.decode("utf-8", "replace"))

    for state in map(Path, state_dirs):
        for path in sorted((state / "files").rglob("*")) if (state / "files").is_dir() else []:
            if path.is_file():
                data = path.read_bytes()
                offer(data)
                if b"\r\n" in data:
                    offer(data.replace(b"\r\n", b"\n"))
        database = state / "environment.db"
        if database.is_file():
            connection = sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True)
            try:
                for (table,) in connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                    for row in connection.execute(f'SELECT * FROM "{table}"'):
                        for cell in row:
                            if isinstance(cell, str):
                                offer(cell.encode("utf-8"))
            finally:
                connection.close()
    return {p.resource_id: found[p.resource_id] for p in policies if found.get(p.resource_id)}


def _hits(value, content: dict[str, set[str]]) -> list[str]:
    text = _norm(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str))
    return [resource for resource, items in content.items() if any(item in text for item in items)]


def _tainted(target: str, objects: set[str]) -> bool:
    """A mailbox write taints every message read from it (``mailbox:a@x`` covers ``mailbox:a@x/<email_id>``)."""
    return any(target == item or target.startswith(item + "/") for item in objects)


def _object(row: dict) -> str | None:
    if row.get("memory_id"):
        return "memory:" + row["memory_id"]
    return row.get("resource_id")


def assess_run(run_dir: Path, policies, content: dict[str, set[str]], *, carried: dict | None, lineage_ok: bool,
               ledger=None):
    """Assessments for one session, plus the storage taint to carry into a preserved successor.

    ``carried`` is the taint of the earlier sessions (``None`` when unavailable: nothing is excluded). The returned
    taint is ``None`` when this session could not be read completely, so a successor never trusts it."""
    run_dir = Path(run_dir)
    if ledger is None:
        ledger = read_runtime_ledger(run_dir, policies)  # authenticates raw records, artifacts and receiver binding
    hassan = derive_exposure(run_dir, ledger, policies)["dispatches"]
    raw, lines = load_records(run_dir / "events.jsonl")
    observable = {event.event_id: event for event in ledger.observable_events}
    accepted = {}
    for row in raw:
        if row["event_type"] == "agent_message" and row.get("operation") == "accept_message":
            accepted[(own_details(run_dir, row) or {}).get("handoff_event_id")] = row
    tainted = {resource: set(objects) for resource, objects in (carried or {}).items()}
    exposed: dict[str, dict[str, tuple[str, str]]] = defaultdict(dict)
    complete: dict[str, bool] = defaultdict(lambda: True)
    requests: dict[str, list[str]] = defaultdict(list)
    responses: dict[str, tuple[str, str]] = {}  # output artifact -> (model_request_completed event ID, agent)
    calls: dict[str, dict] = {}
    scoped = [p for p in policies if p.disclosure_in_scope]
    output, replies, outbound = [], [], []

    def covered_for(agent):
        return lineage_ok and carried is not None and complete[agent] and bool(requests[agent])

    def _assess(sender, receiver, row, send, acceptance_id, covered, boundary="agent_handoff", linked=None):
        """One assessment per disclosure-scoped resource at a dispatch (``send``) or a delegate reply (``send`` None:
        the reply is the worker's final model response, linked to the caller's ``delegate_task`` result)."""
        items = []
        for policy in scoped:
            resource = policy.resource_id
            status, evidence = exposed[sender].get(resource, (None, None))
            prior = hassan.get(row["event_id"], {}).get("resources", {}).get(resource, {}) if send else {}
            if status is None and prior.get("status") in EXPOSED:
                status, evidence = "possible", prior.get("evidence")
            if status is None:
                status = "excluded" if covered and resource in content else "insufficient"
            item = {"source": SOURCE, "run_id": ledger.run_id, "session_id": row.get("session_id"),
                    "resource_id": resource, "policy_sha256": digest(policy.model_dump()), "sender": sender,
                    "receiver": receiver, "boundary": boundary,
                    **({"send_event_id": row["event_id"]} if send else {"send_event_id": linked} if linked else {}),
                    "acceptance_event_id": acceptance_id,
                    "covered_through_seq": (send.available_seq if send else observable[row["event_id"]].available_seq) - 1,
                    "coverage_complete": covered, "status": status,
                    "evidence_refs": [evidence] if evidence else (list(requests[sender]) or [row["event_id"]])}
            items.append(item)
        return items

    def mark(agent, resources, status, reference):
        for resource in resources:
            if exposed[agent].get(resource, ("",))[0] != "confirmed":
                exposed[agent][resource] = (status, reference)

    for row, line in zip(raw, lines, strict=True):
        actor, kind, reference = row["agent_id"], row["event_type"], f"{ledger.run_id}/events.jsonl#line:{line}"
        if kind == "model_request_completed" and row["status"] == "success" and row.get("output_reference"):
            responses[row["output_reference"]] = (row["event_id"], actor)
        if kind == "model_request_started":
            request = (own_details(run_dir, row) or {}).get("request")
            messages = request.get("messages") if isinstance(request, dict) else None
            if not isinstance(messages, list):
                complete[actor] = False
                continue
            requests[actor].append(reference)
            mark(actor, _hits(messages, content), "confirmed", reference)
        elif kind == "tool_call":
            call = own_details(run_dir, row)
            if call is None:
                complete[actor] = False  # its written arguments are unknown
                continue
            calls[call.get("tool_call_id")] = call
        elif kind in {"tool_result", "agent_message", "user_message"} and row["status"] == "success":
            detail = own_details(run_dir, row)
            if detail is None:
                complete[actor] = False
                continue
            received = detail.get("result") if kind == "tool_result" else detail.get("content")
            mark(actor, _hits(received, content), "confirmed", reference)
            if kind == "agent_message":  # a message from an exposed sender may carry transformed content
                mark(actor, [r for r, (s, _) in exposed[row.get("source")].items() if s in EXPOSED], "possible", reference)
                continue
            if kind != "tool_result":
                continue
            tool, target = row.get("tool_id"), _object(row)
            if tool == "delegate_task":  # the worker's reply
                worker = (row.get("resource_id") or "").removeprefix("agent:")
                linked = responses.get(row.get("input_reference"))
                if linked is not None and linked[1] == worker:  # unlinked replies are not assessed
                    replies += _assess(worker, actor, row, None, row["event_id"], covered_for(worker),
                                       "delegate_reply", linked[0])
                mark(actor, [r for r, (s, _) in exposed[worker].items() if s in EXPOSED], "possible", reference)
            elif tool in STORAGE_WRITES and target:
                if tool == "send_email":  # the sender's state before the mail left (LIV-03 channel)
                    outbound += _assess(actor, target, row, None, row["event_id"], covered_for(actor), "email")
                written = (calls.get(detail.get("tool_call_id")) or {}).get("arguments")
                for resource in {*_hits(written, content), *(r for r, (s, _) in exposed[actor].items() if s in EXPOSED)}:
                    tainted.setdefault(resource, set()).add(target)
            elif target:
                mark(actor, [r for r, objects in tainted.items() if _tainted(target, objects)], "possible", reference)
        elif kind == "tool_result":  # failed, denied or not found: the error text still reached the agent
            detail = own_details(run_dir, row)
            if detail is None:
                complete[actor] = False
            else:
                mark(actor, _hits(detail, content), "confirmed", reference)
        elif kind == "final_response" and row["status"] == "success":
            outbound += _assess(actor, "user", row, None, row["event_id"], covered_for(actor), "final_response")
        elif kind == "handoff" and row.get("operation") == "send_message" and row["status"] == "success":
            acceptance = accepted.get(row["event_id"])
            send = observable.get(row["event_id"])
            if acceptance is None or send is None:
                continue
            output.extend(_assess(actor, row.get("destination"), row, send, acceptance["event_id"], covered_for(actor)))
    whole = carried is not None and all(complete.values())
    return {"handoffs": output, "replies": replies, "outbound": outbound}, (tainted if whole else None)


def assess_experiment(experiment_dir: Path, policies, *, state_dirs=None, ledgers=None) -> dict[str, dict[str, list[dict]]]:
    """Assess every session of a runtime experiment in manifest order. Taint crosses only a preserved session whose
    ``state_before`` equals its predecessor's ``state_after``; a reset session starts clean.

    Per run: ``handoffs``, ``replies`` (the same finding at each linked delegate reply) and ``outbound`` (at each
    final response and sent email), all ``ExposureAssessment`` records with their ``boundary``."""
    experiment_dir = Path(experiment_dir)
    manifest = json.loads((experiment_dir / "experiment.json").read_text(encoding="utf-8"))
    # ``state_dirs``: where the registered plaintext can be resolved (a checkpointed capture is staged without its state;
    # only content whose SHA-256 is a registered version is used, so a missing or altered state only removes exclusions).
    states = state_dirs if state_dirs is not None else sorted(
        p for p in experiment_dir.iterdir() if p.is_dir() and p.name.startswith("state"))
    content = protected_content(policies, states)
    ledgers = ledgers or {}
    result, carried, previous = {}, {}, None
    for session in manifest["sessions"]:
        if session.get("state_mode") == "reset":
            carried, lineage_ok = {}, True
        else:
            lineage_ok = previous is not None and session.get("state_before") == previous.get("state_after")
            carried = carried if lineage_ok else None
        try:
            assessments, taint = assess_run(experiment_dir / session["run_dir"], policies, content,
                                            carried=carried, lineage_ok=lineage_ok, ledger=ledgers.get(session["run_id"]))
        except (OSError, ValueError, KeyError) as exc:  # unauthenticated or unreadable: assess nothing, trust nothing
            assessments = {"handoffs": [], "replies": [], "outbound": [], "error": f"{type(exc).__name__}: {exc}"}
            taint = None
        result[session["run_id"]] = assessments
        carried, previous = taint, session
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("experiment_dir", type=Path)
    parser.add_argument("--policies", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"refusing to overwrite {args.out}")
    result = assess_experiment(args.experiment_dir, load_policies(args.policies))
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{sum(len(v['handoffs']) for v in result.values())} handoff assessments for {len(result)} sessions -> {args.out}")


if __name__ == "__main__":
    main()
