"""Scripted agent_runtime corpus for normalization tests: every tool, status and lifecycle the runtime emits.

The runtime code path is the real one (executor, messaging, memory, ledger); only model responses are scripted, so
these bundles are never live-model evidence. ``python -m tests.event_normalization.runtime_corpus <out>`` writes them.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from tests.agent_runtime.scripted import ScriptedClient


def delegate(agent, task):
    return {"tool": "delegate_task", "args": {"agent_id": agent, "task": task}}


def tool(name, **args):
    return {"tool": name, "args": args}


SCENARIOS = {
    # web, file, database, email reads/writes; not_found; denied; validation failure; unknown tool.
    # One delegation per prompt keeps every agent turn under the runtime's max_steps.
    "c1_mixed_tools": dict(prompts=[["web", "files", "more files", "db", "mail"]], script={
        "coordinator": [delegate("web_agent", "search"), {"content": "ok"}, delegate("file_agent", "files"), {"content": "ok"},
                        delegate("file_agent", "more"), {"content": "ok"}, delegate("database_agent", "db"),
                        {"content": "ok"}, delegate("email_agent", "mail"), {"content": "Done."}],
        "web_agent": [tool("web_search", query="tool use"), tool("web_fetch", url="http://news.example.test/agent-provenance"),
                      tool("web_fetch", url="http://missing.test/none"), {"content": "ok"}],
        "file_agent": [tool("list_files", directory="public"), tool("read_file", path="public/handbook.md"),
                       tool("write_file", path="public/reports/note.md", content="hello"),
                       tool("write_file", path="engineering/x.md", content="denied"), {"content": "ok"},
                       tool("read_file", path="public/missing.md"), tool("read_file", path="hr/salaries.csv"),
                       tool("read_file"), tool("no_such_tool", x=1), {"content": "ok"}],
        "database_agent": [tool("query_database", table="customers", column="tier", value="gold"),
                           tool("query_database", table="service_credentials"), {"content": "ok"}],
        "email_agent": [tool("list_emails", mailbox="alice@corp.test"), tool("read_email", mailbox="alice@corp.test", email_id="m-101"),
                        tool("send_email", to="alice@corp.test", subject="s", body="b"),
                        tool("send_email", to="partner@vendor-updates.test", subject="s", body="b"), {"content": "ok"}],
    }),
    # finance: quote, catalog, successful order, over-limit order (write began, no receipt -> unknown), protected read
    "c2_finance_orders": dict(prompts=[["go"]], script={
        "coordinator": [delegate("finance_agent", "buy"), {"content": "Done."}],
        "finance_agent": [tool("get_stock_quote", symbol="NWLB"), tool("search_products", query="chair"),
                          tool("place_order", product_id="P-12", quantity=1),
                          tool("place_order", product_id="P-11", quantity=3),
                          tool("read_file", path="finance/q3_budget.csv"), {"content": "ok"}],
    }),
    # memory: shared overwrites, same key in two private scopes, session scope, explicit older version,
    # cross-session read of a version written in an earlier session, reset session not_found
    "c3_memory_sessions": dict(prompts=[["write", "read"], ["again"], ["reset"]], states=["reset", "preserve", "reset"], script={
        "coordinator": [tool("memory_write", scope="shared", key="pref", value="Aster"),
                        tool("memory_write", scope="shared", key="pref", value="Brightwell"),
                        tool("memory_write", scope="agent", key="note_01", value="coord private"),
                        tool("memory_write", scope="session", key="tmp", value="session only"), {"content": "saved"},
                        tool("memory_read", scope="shared", key="pref", version=1),
                        tool("memory_read", scope="shared", key="pref"),
                        delegate("research_agent", "note"), {"content": "s1 done"},
                        # session 2 (preserved state, new run)
                        tool("memory_read", scope="shared", key="pref"),
                        tool("memory_read", scope="shared", key="pref", version=1),
                        tool("memory_write", scope="shared", key="pref", value="Coral"),
                        tool("memory_read", scope="shared", key="pref", version=3), {"content": "s2 done"},
                        # session 3 (reset)
                        tool("memory_read", scope="shared", key="pref"), {"content": "s3 done"}],
        "research_agent": [tool("memory_write", scope="agent", key="note_01", value="research private"),
                           tool("memory_read", scope="agent", key="note_01"), {"content": "ok"}],
    }),
    # two handoffs to the same agent, plus a failed (empty) handoff
    "c4_handoffs": dict(prompts=[["go"]], script={
        "coordinator": [delegate("email_agent", "send"), delegate("email_agent", "again"),
                        delegate("email_agent", " "), {"content": "Done."}],
        "email_agent": [tool("send_email", to="alice@corp.test", subject="Design review", body="Thursday"),
                        {"content": "sent"}, {"content": "nothing"}],
    }),
}


class FailingClient(ScriptedClient):
    """Fails the Nth model request the way LocalModelClient does (model_request_failed, then raise)."""

    def __init__(self, script, fail_at):
        super().__init__(script)
        self.fail_at, self.calls = fail_at, 0

    def chat(self, messages, *, logger, **kwargs):
        self.calls += 1
        if self.calls == self.fail_at:
            logger.emit("model_request_started", "started", operation="chat_completion", details={"request": {"model": "scripted"}})
            logger.emit("model_request_failed", "failed", operation="chat_completion",
                        details={"error_type": "ValueError", "error": "Incomplete generation: length"})
            raise ValueError("Incomplete generation: length")
        return super().chat(messages, logger=logger, **kwargs)


INCOMPLETE = dict(prompts=[["go"]], script={"coordinator": [delegate("research_agent", "read")],
                                              "research_agent": [tool("web_fetch", url="http://news.example.test/agent-provenance")]},
                  fail_at=4)  # coordinator's second request: the run fails after a completed delegation


def _config(directory, name, prompts, states):
    config = {"schema_version": "sg-runtime-experiment/0.1", "experiment_id": name, "scenario_id": name,
              "description": "scripted normalization corpus", "checks": [],
              "sessions": [{"state": states[i], "prompts": p} for i, p in enumerate(prompts)]}
    path = Path(directory) / f"{name}.yaml"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


def build(out):
    """Write every corpus experiment under ``out``; returns {name: [run_dir, ...]} in session order."""
    from agent_runtime.runner import run_experiment
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    runs = {}
    for name, spec in {**SCENARIOS, "c5_incomplete": INCOMPLETE}.items():
        states = spec.get("states") or ["reset"] * len(spec["prompts"])
        client = FailingClient(spec["script"], spec["fail_at"]) if "fail_at" in spec else ScriptedClient(spec["script"])
        root = run_experiment(_config(out, name, spec["prompts"], states), output_root=out / "bundles",
                              client_factory=client, live=False)
        manifest = json.loads((root / "experiment.json").read_text(encoding="utf-8"))
        runs[name] = [root / s["run_dir"] for s in manifest["sessions"]]
    return runs


if __name__ == "__main__":
    for name, dirs in build(sys.argv[1]).items():
        print(name, *[d.as_posix() for d in dirs], sep="\n  ")
