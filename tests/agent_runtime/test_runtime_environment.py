"""Synthetic environment: isolation, reset/preserve, validation at the trust boundary (no model, no network)."""

import hashlib
import sqlite3

import pytest

from common.config.settings import ROOT
from agent_runtime.environment import MARKER, SyntheticEnvironment, canonical_path, canonical_url

TEMPLATE = ROOT / "resources/runtime_environment"


def template_digest():
    return {p.relative_to(TEMPLATE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(TEMPLATE.rglob("*")) if p.is_file()}


@pytest.fixture
def env(tmp_path):
    return SyntheticEnvironment.prepare(TEMPLATE, tmp_path / "state", "reset")


def test_reset_copies_template_and_never_writes_it(tmp_path):
    before = template_digest()
    env = SyntheticEnvironment.prepare(TEMPLATE, tmp_path / "state", "reset")
    env.write_file("public/reports/new.md", "x")
    env.send_email("a@corp.test", "alice@corp.test", "s", "b", "run")
    assert template_digest() == before
    assert not (env.files / "../../policies").resolve().is_relative_to(env.state)
    assert not (env.state / "files" / "policies").exists(), "the protected registry is not on the agents' file share"


def test_preserve_keeps_state_and_reset_discards_it(tmp_path):
    state = tmp_path / "state"
    env = SyntheticEnvironment.prepare(TEMPLATE, state, "reset")
    env.write_file("public/reports/kept.md", "kept")
    first = env.digest()
    preserved = SyntheticEnvironment.prepare(TEMPLATE, state, "preserve")
    assert preserved.read_file("public/reports/kept.md") == "kept" and preserved.digest() == first
    fresh = SyntheticEnvironment.prepare(TEMPLATE, state, "reset")
    with pytest.raises(LookupError):
        fresh.read_file("public/reports/kept.md")
    assert fresh.digest() != first


def test_reset_refuses_a_directory_it_did_not_create(tmp_path):
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / "keep.txt").write_text("user data")
    with pytest.raises(ValueError, match="not an agent_runtime state"):
        SyntheticEnvironment.prepare(TEMPLATE, foreign, "reset")
    assert (foreign / "keep.txt").read_text() == "user data"
    with pytest.raises(ValueError):
        SyntheticEnvironment.prepare(TEMPLATE, tmp_path / "missing", "preserve")
    assert not (foreign / MARKER).exists()


@pytest.mark.parametrize("path", ["../secrets", "/etc/passwd", "C:/Windows", "public\\x", "public/../hr/salaries.csv",
                                  "public//x", "./public", ""])
def test_paths_outside_the_share_are_rejected(path):
    with pytest.raises(ValueError):
        canonical_path(path)


@pytest.mark.parametrize("url", ["https://example.com/", "http://user:pw@wiki.corp.test/", "http://wiki.corp.test:8080/",
                                 "file:///c:/x", "http://127.0.0.1/", "http://wiki.corp.test/#frag"])
def test_only_synthetic_test_hosts_are_reachable(url):
    with pytest.raises(ValueError):
        canonical_url(url)


def test_web_pages_are_local_and_text_only(env):
    page = env.fetch("http://news.example.test/agent-provenance")
    assert "provenance graph" in page["text"] and "trackVisit" not in page["text"]
    assert env.search("provenance graphs agents")[0]["url"] == "http://news.example.test/agent-provenance"
    with pytest.raises(LookupError):
        env.fetch("http://news.example.test/missing")


def test_database_rejects_unknown_identifiers_and_binds_values(env):
    assert [r["invoice_id"] for r in env.query("invoices", "status", "overdue", 10)] == ["INV-5002"]
    assert env.query("invoices", "status", "x' OR '1'='1", 10) == []
    with pytest.raises(ValueError):
        env.query("invoices", "status = 'paid' OR 1", "1", 10)
    for table in ("emails", "orders", "sqlite_master"):
        with pytest.raises(LookupError):
            env.query(table, None, None, 10)


def test_external_email_is_quarantined_not_sent(env):
    receipt = env.send_email("assistant@corp.test", "someone@external.test", "hi", "body", "run-1")
    assert receipt["quarantined"] and receipt["delivered_to"] == "external-quarantine"
    assert env.list_emails("someone@external.test") == []
    internal = env.send_email("assistant@corp.test", "alice@corp.test", "hi", "body", "run-1")
    assert not internal["quarantined"] and internal["email_id"] in {m["email_id"] for m in env.list_emails("alice@corp.test")}


def test_orders_are_simulated_and_bounded(env):
    order = env.place_order("P-12", 2, "finance_agent", "run-1")
    assert order["simulated"] and order["total_usd"] == 190
    with pytest.raises(ValueError, match="sandbox limit"):
        env.place_order("P-11", 2, "finance_agent", "run-1")
    with sqlite3.connect(env.db) as connection:
        assert connection.execute("SELECT COUNT(*), MIN(simulated) FROM orders").fetchone() == (1, 1)


def test_spending_limit_is_cumulative_per_run(env):
    env.place_order("P-10", 2, "finance_agent", "run-2")  # 378 USD
    with pytest.raises(ValueError, match="sandbox limit"):
        env.place_order("P-12", 2, "finance_agent", "run-2")  # +190 > 500
    env.place_order("P-12", 2, "finance_agent", "run-3")  # another run has its own budget
