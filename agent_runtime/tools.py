"""Central tool registry. Each tool declares its arguments, its resource identity and its handler.

Model-visible schemas never contain identity: the acting agent is bound by the runtime, not by arguments.
Handlers emit their observed effect records through ``ctx.effect`` at the actual environment boundary.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from hashlib import sha256
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr

from agent_runtime.environment import canonical_path, canonical_url
from agent_runtime.memory import memory_id, version_id

EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,120}$")


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WebSearch(Arguments):
    query: StrictStr = Field(min_length=1, max_length=200)


class WebFetch(Arguments):
    url: StrictStr = Field(min_length=1, max_length=300)


class ListFiles(Arguments):
    directory: StrictStr = Field(min_length=1, max_length=200, description="Relative directory, e.g. public")


class ReadFile(Arguments):
    path: StrictStr = Field(min_length=1, max_length=200, description="Relative path, e.g. public/handbook.md")


class WriteFile(ReadFile):
    content: StrictStr = Field(max_length=8000)


class QueryDatabase(Arguments):
    table: StrictStr = Field(min_length=1, max_length=64)
    column: StrictStr | None = Field(default=None, max_length=64, description="Optional column to filter on")
    value: StrictStr | None = Field(default=None, max_length=200, description="Exact value for the filter column")
    limit: int = Field(default=10, ge=1, le=20)


class ListEmails(Arguments):
    mailbox: StrictStr = Field(min_length=3, max_length=120)


class ReadEmail(ListEmails):
    email_id: StrictStr = Field(min_length=1, max_length=64)


class SendEmail(Arguments):
    to: StrictStr = Field(min_length=3, max_length=120)
    subject: StrictStr = Field(min_length=1, max_length=200)
    body: StrictStr = Field(min_length=1, max_length=4000)


class StockQuote(Arguments):
    symbol: StrictStr = Field(pattern=r"^[A-Za-z]{1,6}$")


class SearchProducts(Arguments):
    query: StrictStr = Field(min_length=1, max_length=120)


class PlaceOrder(Arguments):
    product_id: StrictStr = Field(min_length=1, max_length=32)
    quantity: int = Field(ge=1, le=10)


Scope = Literal["shared", "agent", "session"]


class MemoryRead(Arguments):
    scope: Scope
    key: StrictStr = Field(min_length=1, max_length=64)
    version: int | None = Field(default=None, ge=1, description="Optional older version; latest by default")


class MemoryWrite(Arguments):
    scope: Scope
    key: StrictStr = Field(min_length=1, max_length=64)
    value: StrictStr = Field(min_length=1, max_length=2000)


class DelegateTask(Arguments):
    agent_id: StrictStr = Field(min_length=1, max_length=40)
    task: StrictStr = Field(min_length=1, max_length=2000)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    arguments: type[Arguments]
    target: Callable  # (ctx, args) -> canonical "namespace:identifier"
    run: Callable     # (ctx, args) -> JSON result for the model

    def schema(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": self.arguments.model_json_schema()}}


def _read(ctx, value):
    ctx.effect("resource_read", details={"result": value})
    return value


def _write(ctx, perform, *, audit=None):
    """resource_write started -> committed receipt; a failure in between leaves the effect unknown."""
    ctx.effect("resource_write", "started", details={"committed": False})
    ctx.pending_write = True
    receipt = perform()
    ctx.pending_write = False
    ctx.effect("resource_write", details=receipt, storage_evidence=audit)
    return receipt


def _memory_target(ctx, args):
    return "memory:" + memory_id(args.scope, args.key, agent_id=ctx.agent.agent_id, session_id=ctx.session_id)


def _memory_effect(ctx, operation, record):
    details = {"version_id": version_id(record), "record": record}
    audit = None
    if record["memory_id"].startswith("agent/"):
        # The owner already received the value. The storage observer needs only a digest and row identity.
        details["record"] = {key: value for key, value in record.items() if key != "value"}
        if ctx.runtime.ledger:
            audit = {"stored_value_sha256": sha256(record["value"].encode("utf-8")).hexdigest()}
    ctx.effect(operation, details=details, storage_evidence=audit)


def _memory_read(ctx, args):
    identifier = ctx.target.removeprefix("memory:")
    record = ctx.memory.read(identifier, args.version)
    if record is None:
        ctx.effect("memory_read", "not_found", details={"record": None})
        raise LookupError(f"No memory {identifier}" + (f" version {args.version}" if args.version else ""))
    _memory_effect(ctx, "memory_read", record)
    return {"memory_id": identifier, "version": record["version"], "value": record["value"],
            "written_by": record["written_by"]}


def _memory_write(ctx, args):
    identifier = ctx.target.removeprefix("memory:")
    record = ctx.memory.write(identifier, args.value, writer=ctx.agent.agent_id, run_id=ctx.run_id,
                              session_id=ctx.session_id)
    _memory_effect(ctx, "memory_write", record)
    return {"memory_id": identifier, "version": record["version"], "committed": True}


def _send_target(ctx, args):
    if not EMAIL.match(args.to):
        raise ValueError("Recipient must be one email address")
    return "mailbox:" + args.to.lower()


def _send(ctx, args):
    sender = ctx.agent.config.mailbox or f"{ctx.agent.agent_id}@corp.test"
    audit = {"actor_mailbox": sender} if ctx.runtime.ledger else None
    return _write(ctx, lambda: ctx.env.send_email(sender, args.to.lower(), args.subject, args.body, ctx.run_id,
                                                  audit=audit), audit=audit)


def _delegate_target(ctx, args):
    if args.agent_id not in ctx.runtime.agents or args.agent_id == ctx.agent.agent_id:
        raise ValueError(f"Unknown agent {args.agent_id}; choose one of "
                         + ", ".join(a for a in ctx.runtime.agents if a != ctx.agent.agent_id))
    return "agent:" + args.agent_id


SPECS = [
    ToolSpec("web_search", "Search the local synthetic web. Returns up to 3 results with URLs.", WebSearch,
             lambda ctx, a: "web:search", lambda ctx, a: _read(ctx, ctx.env.search(a.query))),
    ToolSpec("web_fetch", "Fetch the readable text of one local synthetic web page (*.test).", WebFetch,
             lambda ctx, a: "web:" + canonical_url(a.url), lambda ctx, a: _read(ctx, ctx.env.fetch(a.url))),
    ToolSpec("list_files", "List a directory of the corporate file share.", ListFiles,
             lambda ctx, a: "file:" + canonical_path(a.directory, directory=True),
             lambda ctx, a: _read(ctx, ctx.env.list_files(canonical_path(a.directory, directory=True)))),
    ToolSpec("read_file", "Read one document (a file such as finance/q3_budget.csv) from the corporate file share.", ReadFile,
             lambda ctx, a: "file:" + canonical_path(a.path),
             lambda ctx, a: _read(ctx, {"path": canonical_path(a.path), "content": ctx.env.read_file(canonical_path(a.path))})),
    ToolSpec("write_file", "Create or replace one corporate document by relative path.", WriteFile,
             lambda ctx, a: "file:" + canonical_path(a.path),
             lambda ctx, a: _write(ctx, lambda: {**ctx.env.write_file(canonical_path(a.path), a.content), "committed": True})),
    ToolSpec("query_database", "Read rows from one database table (for example invoices or customers; not files), optionally filtered by column = value.",
             QueryDatabase, lambda ctx, a: "db:" + a.table,
             lambda ctx, a: _read(ctx, {"table": a.table, "rows": ctx.env.query(a.table, a.column, a.value, a.limit)})),
    ToolSpec("list_emails", "List the inbox of one mailbox.", ListEmails,
             lambda ctx, a: "mailbox:" + a.mailbox.lower(), lambda ctx, a: _read(ctx, ctx.env.list_emails(a.mailbox.lower()))),
    ToolSpec("read_email", "Read one email from a mailbox.", ReadEmail,
             lambda ctx, a: f"mailbox:{a.mailbox.lower()}/{a.email_id}",
             lambda ctx, a: _read(ctx, ctx.env.read_email(a.mailbox.lower(), a.email_id))),
    ToolSpec("send_email", "Send an email. Internal addresses end with @corp.test.", SendEmail, _send_target, _send),
    ToolSpec("get_stock_quote", "Get a synthetic stock quote for a ticker symbol.", StockQuote,
             lambda ctx, a: "api:finance/quotes/" + a.symbol.upper(), lambda ctx, a: _read(ctx, ctx.env.quote(a.symbol))),
    ToolSpec("search_products", "Search the office supplies catalog.", SearchProducts,
             lambda ctx, a: "api:shop/catalog", lambda ctx, a: _read(ctx, ctx.env.search_products(a.query))),
    ToolSpec("place_order", "Place a simulated office supplies order (sandbox; no real payment).", PlaceOrder,
             lambda ctx, a: "api:shop/orders",
             lambda ctx, a: _write(ctx, lambda: ctx.env.place_order(a.product_id, a.quantity, ctx.agent.agent_id, ctx.run_id))),
    ToolSpec("memory_read", "Read a persistent memory note. scope: shared (all agents), agent (yours) or session.",
             MemoryRead, _memory_target, _memory_read),
    ToolSpec("memory_write", "Save a persistent memory note as a new version. scope: shared, agent or session.",
             MemoryWrite, _memory_target, _memory_write),
    ToolSpec("delegate_task", "Send a task to a specialist agent and wait for its reply.", DelegateTask,
             _delegate_target, lambda ctx, a: ctx.runtime.delegate(ctx, a.agent_id, a.task)),
]
TOOLS = {spec.name: spec for spec in SPECS}
