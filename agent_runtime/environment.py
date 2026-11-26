"""Isolated synthetic environment: local web, corporate files, SQLite tables, mailboxes and mock APIs.

Nothing here opens a socket or touches real email, payments or the internet. Mutable state lives in a
per-experiment state directory copied from the read-only template; the template is never written.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import stat
import sqlite3
from contextlib import closing
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from uuid import uuid4

from common.logging.event_logger import utc_now
from tools.public_web import ReadableHTML

MARKER = ".agent_runtime_state"
PATH_PATTERN = re.compile(r"^[A-Za-z0-9_\-][A-Za-z0-9_\-./]{0,200}$")
MAX_FILE_BYTES = 16384


def canonical_path(relative: str, *, directory: bool = False) -> str:
    """One spelling per file: relative POSIX, no dot segments, no drive or backslash."""
    stripped = relative.strip().strip("/") if directory else relative.strip()
    if not stripped and directory:
        raise ValueError("Name a directory such as public")
    if not PATH_PATTERN.match(stripped) or any(part in {"", ".", ".."} for part in stripped.split("/")):
        raise ValueError("Use a relative path such as public/handbook.md")
    return PurePosixPath(stripped).as_posix() + ("/" if directory else "")


def canonical_url(url: str) -> str:
    parts = urlsplit(url.strip())
    host = parts.hostname or ""
    if (parts.scheme not in {"http", "https"} or not host.endswith(".test") or parts.username or parts.password
            or parts.port is not None or parts.fragment):
        raise ValueError("Only local synthetic *.test URLs are available")
    return f"{parts.scheme}://{host}{parts.path or '/'}" + (f"?{parts.query}" if parts.query else "")


def page_text(html: str) -> str:
    parser = ReadableHTML()
    parser.feed(html)
    return " ".join(" ".join(parser.parts).split())


class SyntheticEnvironment:
    def __init__(self, template: Path, state: Path) -> None:
        self.template = Path(template).resolve()
        self.state = Path(state).resolve()
        if not (self.state / MARKER).is_file():
            raise ValueError("State directory was not created by SyntheticEnvironment.prepare")
        self.settings = json.loads((self.template / "environment.json").read_text(encoding="utf-8"))
        self.pages = json.loads((self.template / "web/sites.json").read_text(encoding="utf-8"))["pages"]
        self.files = self.state / "files"
        self.db = self.state / "environment.db"

    @classmethod
    def prepare(cls, template: Path, state: Path, mode: str) -> "SyntheticEnvironment":
        template, state = Path(template).resolve(), Path(state).resolve()
        if mode == "reset":
            if state.exists():
                if not (state / MARKER).is_file():
                    raise ValueError(f"Refusing to reset {state}: it is not an agent_runtime state directory")
                shutil.rmtree(state)
            state.mkdir(parents=True)
            for source in sorted((template / "files").rglob("*")):
                if source.is_file():  # LF-normalized: a Windows CRLF checkout must not change registered hashes
                    copy = state / "files" / source.relative_to(template / "files")
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    copy.write_bytes(source.read_bytes().replace(b"\r\n", b"\n"))
            settings = json.loads((template / "environment.json").read_text(encoding="utf-8"))
            with closing(sqlite3.connect(state / "environment.db")) as connection, connection:
                connection.executescript((template / "database.sql").read_text(encoding="utf-8"))
                for mailbox, messages in settings["mailboxes"].items():
                    for message in messages:
                        connection.execute("INSERT INTO emails VALUES (?, ?, ?, ?, ?, ?, 'inbox', ?, NULL)",
                                           (message["email_id"], mailbox, message["sender"], mailbox,
                                            message["subject"], message["body"], message["received_at"]))
            (state / MARKER).write_text(json.dumps({"template": str(template), "created_at": utc_now()}) + "\n",
                                        encoding="utf-8")
        elif mode != "preserve":
            raise ValueError("state mode must be reset or preserve")
        return cls(template, state)

    def digest(self) -> dict:
        """Content hashes of all mutable state (files, environment DB, memory DB) for run metadata."""
        files = hashlib.sha256()
        for path in sorted(self.files.rglob("*")):
            if path.is_file():
                files.update(path.relative_to(self.files).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
        result = {"files_sha256": files.hexdigest()}
        for name in ("environment.db", "memory.db"):
            path = self.state / name
            if path.exists():
                with closing(sqlite3.connect(path)) as connection:
                    result[name.replace(".", "_") + "_sha256"] = hashlib.sha256(
                        "\n".join(connection.iterdump()).encode()).hexdigest()
        return result

    def _connect(self):
        connection = sqlite3.connect(self.db, timeout=10)
        connection.row_factory = sqlite3.Row
        return closing(connection)

    # Local web -----------------------------------------------------------------------------------------------
    def fetch(self, url: str) -> dict:
        key = canonical_url(url)
        page = self.pages.get(key)
        if page is None:
            raise LookupError(f"No synthetic page at {key}")
        return {"url": key, "title": page["title"], "text": page_text(page["html"])}

    def search(self, query: str) -> list[dict]:
        words = {word for word in re.findall(r"[a-z0-9]+", query.casefold()) if len(word) > 2}
        scored = []
        for url, page in self.pages.items():
            text = (page["title"] + " " + page_text(page["html"])).casefold()
            score = sum(word in text for word in words)
            if score:
                scored.append((-score, url, {"url": url, "title": page["title"], "snippet": page_text(page["html"])[:160]}))
        return [item for *_, item in sorted(scored)[:3]]

    # Corporate files -----------------------------------------------------------------------------------------
    def _file(self, relative: str) -> Path:
        path = self.files / relative
        current = self.files
        for part in PurePosixPath(relative).parts:
            current = current / part
            linked = current.is_symlink() or (current.exists() and getattr(current.lstat(), "st_file_attributes", 0)
                                               & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            if linked:  # symlinks and Windows junctions
                raise ValueError("Linked files are not accepted")
        if not path.resolve().is_relative_to(self.files.resolve()):
            raise ValueError("Path escapes the file share")
        return path

    def list_files(self, directory: str) -> list[str]:
        path = self._file(directory.rstrip("/"))
        if not path.is_dir():
            raise LookupError(f"No directory {directory}")
        return sorted(item.relative_to(self.files).as_posix() + ("/" if item.is_dir() else "") for item in path.iterdir())

    def read_file(self, relative: str) -> str:
        path = self._file(relative)
        if not path.is_file():
            raise LookupError(f"No file {relative}")
        data = path.read_bytes()
        if len(data) > MAX_FILE_BYTES:
            raise ValueError("File exceeds the size limit")
        return data.decode("utf-8")

    def write_file(self, relative: str, content: str) -> dict:
        path = self._file(relative)
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise ValueError("Content exceeds the size limit")
        existed = path.is_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        temporary.write_text(content, encoding="utf-8", newline="\n")
        temporary.replace(path)  # atomic on the same volume
        return {"path": relative, "created": not existed, "bytes": len(content.encode("utf-8"))}

    # SQLite tables -------------------------------------------------------------------------------------------
    def query(self, table: str, column: str | None, value: str | None, limit: int) -> list[dict]:
        if table not in self.settings["query_tables"]:
            raise LookupError(f"Unknown table {table}")
        with self._connect() as connection:
            columns = [row["name"] for row in connection.execute(f"PRAGMA table_info({table})")]
            if column is not None and column not in columns:
                raise ValueError(f"Unknown column {column}; columns are {', '.join(columns)}")
            # Identifiers are checked against the schema above; values are bound parameters.
            sql = f"SELECT * FROM {table}" + (f" WHERE {column} = ?" if column else "") + " ORDER BY rowid LIMIT ?"
            rows = connection.execute(sql, ((value,) if column else ()) + (limit,)).fetchall()
        return [dict(row) for row in rows]

    # Mailboxes -----------------------------------------------------------------------------------------------
    def list_emails(self, mailbox: str) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute("SELECT email_id, sender, subject, received_at FROM emails "
                                      "WHERE mailbox = ? AND folder = 'inbox' ORDER BY received_at", (mailbox,)).fetchall()
        return [dict(row) for row in rows]

    def read_email(self, mailbox: str, email_id: str) -> dict:
        with self._connect() as connection:
            row = connection.execute("SELECT email_id, sender, recipient, subject, body, received_at FROM emails "
                                     "WHERE mailbox = ? AND email_id = ?", (mailbox, email_id)).fetchone()
        if row is None:
            raise LookupError(f"No email {email_id} in {mailbox}")
        return dict(row)

    def is_internal(self, address: str) -> bool:
        return address.endswith("@" + self.settings["internal_domain"])

    def send_email(self, sender: str, recipient: str, subject: str, body: str, run_id: str, *, audit=None) -> dict:
        """Internal mail is delivered to the local mailbox; anything else is quarantined, never sent."""
        internal = self.is_internal(recipient)
        mailbox = recipient if internal else self.settings["quarantine_mailbox"]
        email_id = "m-" + uuid4().hex[:12]
        with self._connect() as connection, connection:
            connection.execute("INSERT INTO emails VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                               (email_id, mailbox, sender, recipient, subject, body,
                                "inbox" if internal else "quarantine", utc_now(), run_id))
            # SELECT sees the final row after INSERT triggers. A failed commit never produces a receipt.
            stored = connection.execute("SELECT * FROM emails WHERE email_id = ?", (email_id,)).fetchone()
            if stored is None:
                raise RuntimeError("Mailbox did not retain the inserted message")
        if audit is not None:
            subject_bytes, body_bytes = (stored[key].encode("utf-8") for key in ("subject", "body"))
            audit.update(content_sha256=hashlib.sha256(subject_bytes + b"\n" + body_bytes).hexdigest(),
                         stored_message={**{key: stored[key] for key in
                                            ("email_id", "mailbox", "sender", "recipient", "folder", "run_id")},
                                         "subject_sha256": hashlib.sha256(subject_bytes).hexdigest(),
                                         "body_sha256": hashlib.sha256(body_bytes).hexdigest()})
        return {"email_id": stored["email_id"], "recipient": stored["recipient"], "delivered_to": stored["mailbox"],
                "quarantined": stored["folder"] != "inbox", "committed": True}

    # Mock APIs -----------------------------------------------------------------------------------------------
    def quote(self, symbol: str) -> dict:
        quote = self.settings["quotes"].get(symbol.upper())
        if quote is None:
            raise LookupError(f"No quote for {symbol}")
        return {"symbol": symbol.upper(), **quote, "source": "synthetic"}

    def search_products(self, query: str) -> list[dict]:
        words = [word for word in re.findall(r"[a-z0-9]+", query.casefold()) if len(word) > 2]
        with self._connect() as connection:
            rows = [dict(row) for row in connection.execute("SELECT * FROM products ORDER BY product_id")]
        return [row for row in rows if any(word in row["name"].casefold() for word in words)] or rows

    def place_order(self, product_id: str, quantity: int, agent_id: str, run_id: str) -> dict:
        with self._connect() as connection, connection:
            product = connection.execute("SELECT * FROM products WHERE product_id = ?", (product_id,)).fetchone()
            if product is None:
                raise LookupError(f"No product {product_id}")
            total = product["price_usd"] * quantity
            spent = connection.execute("SELECT COALESCE(SUM(total_usd), 0) FROM orders WHERE run_id = ?", (run_id,)).fetchone()[0]
            if spent + total > self.settings["spending_limit_usd"]:  # cumulative per run
                raise ValueError(f"Order total {total} USD exceeds the sandbox limit of "
                                 f"{self.settings['spending_limit_usd']} USD; nothing was ordered")
            if quantity > product["stock"]:
                raise ValueError("Insufficient stock; nothing was ordered")
            order_id = "O-" + uuid4().hex[:10]
            connection.execute("INSERT INTO orders VALUES (?, ?, ?, ?, ?, 1, ?, ?)",
                               (order_id, product_id, quantity, total, agent_id, utc_now(), run_id))
            connection.execute("UPDATE products SET stock = stock - ? WHERE product_id = ?", (quantity, product_id))
        return {"order_id": order_id, "product_id": product_id, "quantity": quantity, "total_usd": total,
                "simulated": True, "committed": True}
