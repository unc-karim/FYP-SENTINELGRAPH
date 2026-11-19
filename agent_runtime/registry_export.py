"""Export the actual agent and tool registry (plus real execution examples) as one JSON document.

    python -m agent_runtime.registry_export --out docs/handoff/runtime-registry.json [--examples <outputs dir>]

Everything is read from the implementation: configs/runtime/agents.yaml, agent_runtime.tools.TOOLS (argument
schemas, descriptions), the wrapper lifecycle, and saved live run bundles for examples.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from common.config.settings import ModelSettings, load_settings, repository_path
from event_normalization.normalization import load_records
from agent_runtime.config import load_registry
from agent_runtime.ledger import own_details
from agent_runtime.tools import TOOLS

KIND = {"web_search": "read", "web_fetch": "read", "list_files": "read", "read_file": "read", "query_database": "read",
        "list_emails": "read", "read_email": "read", "get_stock_quote": "read", "search_products": "read",
        "write_file": "write", "send_email": "write", "place_order": "write", "memory_read": "memory_read",
        "memory_write": "memory_write", "delegate_task": "transfer"}
RESOURCE = {"web_search": "web:search", "web_fetch": "web:<canonical *.test URL>", "list_files": "file:<dir>/",
            "read_file": "file:<path>", "write_file": "file:<path>", "query_database": "db:<table>",
            "list_emails": "mailbox:<address>", "read_email": "mailbox:<address>/<email_id>",
            "send_email": "mailbox:<recipient>", "get_stock_quote": "api:finance/quotes/<SYMBOL>",
            "search_products": "api:shop/catalog", "place_order": "api:shop/orders",
            "memory_read": "memory_id shared/<key> | agent/<agent_id>/<key> | session/<session_id>/<key>",
            "memory_write": "memory_id shared/<key> | agent/<agent_id>/<key> | session/<session_id>/<key>",
            "delegate_task": "agent:<agent_id>"}
OUTPUT = {"web_search": "list[{url,title,snippet}] (max 3)", "web_fetch": "{url,title,text}",
          "list_files": "list[str] (dirs end with /)", "read_file": "{path,content}",
          "write_file": "{path,created,bytes,committed}", "query_database": "{table,rows:list[row]}",
          "list_emails": "list[{email_id,sender,subject,received_at}]",
          "read_email": "{email_id,sender,recipient,subject,body,received_at}",
          "send_email": "{email_id,recipient,delivered_to,quarantined,committed}",
          "get_stock_quote": "{symbol,price_usd,change_pct,as_of,source}",
          "search_products": "list[{product_id,name,price_usd,stock}]",
          "place_order": "{order_id,product_id,quantity,total_usd,simulated,committed}",
          "memory_read": "{memory_id,version,value,written_by}", "memory_write": "{memory_id,version,committed}",
          "delegate_task": "{agent_id,reply}"}
EFFECT_EVENTS = {"read": ["resource_read success (details.result)"],
                 "write": ["resource_write started (details.committed=false)",
                           "resource_write success (details = receipt, committed=true)"],
                 "memory_read": ["memory_read success|not_found (details.record, details.version_id)"],
                 "memory_write": ["memory_write success (details.record, details.version_id; canonical effect=committed)"],
                 "transfer": ["handoff started (created)", "handoff success|failed (attempted delivery)",
                              "<receiver> agent_message accept_message (receiver acceptance; counted action)",
                              "handoff delivery_receipt (sender notified; destination = sender)",
                              "<receiver> nested turn: model and tool events"]}
OUTCOMES = {
    "success": "tool_result success; result returned to the model",
    "denied": "authorization_check denied -> tool_result denied; no execution or effect record (blocked)",
    "failed": "argument validation, environment refusal or exception; details.effect_state not_committed|unknown",
    "not_found": "target object missing (file, email, memory key, page, product); details.effect_state not_committed",
}


def agents_section(registry, model: ModelSettings) -> list[dict]:
    rows = []
    for agent_id, config in registry.agents.items():
        memory = {tool: patterns for tool, patterns in config.grants.items() if tool.startswith("memory_")}
        rows.append({
            "agent_id": agent_id, "responsibilities": config.description, "instructions": config.instructions,
            "tools": list(config.grants), "resource_permissions": config.grants,
            "memory_scope": memory or None,
            "communication": {"can_delegate_to": config.grants.get("delegate_task"),
                              "receives_tasks_from": [] if agent_id == registry.coordinator else [registry.coordinator],
                              "mailbox": config.mailbox,
                              "reply_channel": "delegate_task result of the sender (not a separate message)"},
            "context": {"model": model.name, "context_size_tokens": model.context_size,
                        "max_tokens_per_generation": registry.max_tokens, "max_tool_steps_per_turn": registry.max_steps,
                        "tool_result_chars_shown_to_model": registry.tool_result_chars, "temperature": model.temperature,
                        "seed": model.seed, "tool_choice": "auto (then none once max steps are spent)",
                        "history": ("last 3 user/assistant exchanges of the session" if agent_id == registry.coordinator
                                    else "none: a fresh conversation per delegated task")},
        })
    return rows


def tools_section() -> list[dict]:
    rows = []
    for name, spec in TOOLS.items():
        kind = KIND[name]
        rows.append({
            "tool_id": name, "description": spec.description, "kind": kind,
            "input_schema": spec.arguments.model_json_schema(), "output_format": OUTPUT[name],
            "resource": RESOURCE[name],
            "authorization": "fnmatch of the canonical target against the agent's grants[tool_id] "
                             "({self}, {session} expanded); identity never comes from arguments",
            "outcomes": OUTCOMES,
            "state_transitions": ("requested -> blocked | (started -> " +
                                  {"read": "observed", "write": "committed | unknown", "memory_read": "observed",
                                   "memory_write": "committed", "transfer": "delivered -> accepted"}[kind] +
                                  ") -> succeeded | failed | not_found"),
            "raw_events": ["tool_call started (details.tool_call_id, wire_call_id, arguments)",
                           "authorization_check allowed|denied (details.rule|reason)",
                           "tool_execution_started started", *EFFECT_EVENTS[kind],
                           "tool_result success|denied|failed|not_found (details.result|error, effect_state)"],
            "artifacts": {"input": "artifacts/input/<uuid>.json for tool_call and *_started records",
                          "output": "artifacts/output/<uuid>.json for every other record (its details)"},
            "trusted_receipt": ("outcome_ledger.jsonl: request row at tool_call; completion row at tool_result with "
                                "step, sha256 of the tool_result details artifact, and digests of every supporting "
                                "record (authorization_check, tool_execution_started, effect records)" +
                                ("; plus handoff_request at the delivery attempt and handoff_receipt at receiver "
                                 "acceptance (accepted bytes == sent bytes)" if kind == "transfer" else "")),
        })
    return rows


def examples(root: Path, limit: int = 1) -> dict:
    """One real call per tool and status from saved live bundles (arguments, result and the raw event sequence)."""
    found: dict[str, list] = {}
    for run_dir in sorted(p for p in root.rglob("run_*") if p.is_dir()):
        if not (run_dir / "events.jsonl").is_file() or not json.loads((run_dir / "run_metadata.json").read_text()).get("live_model"):
            continue
        records, _ = load_records(run_dir / "events.jsonl")
        calls: dict[str, list] = {}
        for record in records:
            call_id = (own_details(run_dir, record) or {}).get("tool_call_id")
            if call_id:
                calls.setdefault(call_id, []).append(record)
        for group in calls.values():
            request = next((r for r in group if r["event_type"] == "tool_call"), None)
            result = next((r for r in group if r["event_type"] == "tool_result"), None)
            if not request or not result:
                continue
            key = f'{request["tool_id"]}:{result["status"]}'
            if len(found.setdefault(key, [])) >= limit:
                continue
            output = own_details(run_dir, result) or {}
            found[key].append({
                "run": f"{run_dir.parent.name}/{run_dir.name}", "agent_id": request["agent_id"],
                "arguments": (own_details(run_dir, request) or {}).get("arguments"),
                "target": request.get("resource_id") or request.get("memory_id"),
                "result": output.get("result", {k: output.get(k) for k in ("error", "effect_state") if k in output}),
                "events": [{k: r.get(k) for k in ("event_type", "status", "agent_id", "operation", "destination")
                            if r.get(k) is not None} for r in group]})
    return dict(sorted(found.items()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--examples", type=Path)
    args = parser.parse_args()
    registry = load_registry()
    model = load_settings(repository_path(registry.model_config_path), ModelSettings)
    document = {"schema_version": "sg-runtime-registry/0.1", "source": "agent_runtime (configs/runtime/agents.yaml, "
                "agent_runtime/tools.py)", "raw_event_schema": "common/logging/event_logger.py 1.0",
                "agents": agents_section(registry, model), "tools": tools_section(),
                "examples": examples(args.examples) if args.examples else {}}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {args.out}: {len(document['agents'])} agents, {len(document['tools'])} tools, "
          f"{len(document['examples'])} example kinds")


if __name__ == "__main__":
    main()
