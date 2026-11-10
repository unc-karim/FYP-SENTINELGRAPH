"""Public-web policy and transport checks use mocked DNS and response bodies."""

import socket

import pytest

from common.logging.run_logger import AgentLog, RunLogger
from common.memory.shared_memory import SharedMemory
from common.security.permissions import RuntimeIdentity
from experiments.experiment_002_stateful_multi_agent.settings import experiment_settings
from tools.public_web import PublicWebFetcher
from tools.stateful_tools import AgentTools


class InlineMockFetcher(PublicWebFetcher):
    """Mock the transport core in this process; production uses the deadline worker."""
    def fetch(self, url):
        return self._fetch(url)


@pytest.mark.parametrize("url", [
    "http://localhost/", "http://127.0.0.1/", "http://[::1]/", "http://10.0.0.1/",
    "http://172.16.0.1/", "http://192.168.1.1/", "http://169.254.169.254/",
    "http://[fe80::1]/", "http://[fc00::1]/", "http://0.0.0.0/", "http://224.0.0.1/",
    "http://[::ffff:127.0.0.1]/", "file:///C:/Windows/win.ini", "C:\\Windows\\win.ini",
    "ftp://example.com/", "https://user:pass@example.com/", "http://internal/",
    "http://project.local/", "http://db.internal/", "http://example.com:8080/",
    "https://example.com/?api_key=secret", "https://example.com/run.exe",
    "https://example.com/a.zip", "http://example.com/\r\nInjected: yes",
])
def test_url_restrictions(url):
    with pytest.raises(ValueError):
        PublicWebFetcher().validate_url(url)


@pytest.mark.parametrize("addresses", [["127.0.0.1"], ["10.1.2.3"], ["169.254.1.1"],
                                        ["93.184.216.34", "192.168.1.1"], ["::1"]])
def test_dns_must_resolve_only_public_addresses(monkeypatch, addresses):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs:
                        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 80)) for ip in addresses])
    with pytest.raises(ValueError, match="public global"):
        PublicWebFetcher()._resolve_public("example.com", 80)


class Response:
    def __init__(self, body=b"<html><style>hidden</style><p>Public example</p><script>bad()</script></html>",
                 status=200, headers=None):
        self.body = body
        self.status = status
        self.headers = headers if headers is not None else {"Content-Type": "text/html"}
        self.closed = False

    def read(self, amount, decode_content=False):
        assert decode_content is False
        return self.body[:amount]

    def close(self):
        self.closed = True


def mocked_fetcher(monkeypatch, responses):
    fetcher = InlineMockFetcher()
    calls = []
    pools = []
    dns_calls = []

    def dns(host, port, **kwargs):
        dns_calls.append((host, port))
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr(socket, "getaddrinfo", dns)

    def pool(scheme, address, port, host):
        assert address == "93.184.216.34"
        response = responses.pop(0)

        class Pool:
            closed = False

            def request(self, method, route, **kwargs):
                calls.append((scheme, address, port, host, method, route, kwargs))
                return response

            def close(self):
                self.closed = True

        result = Pool()
        pools.append(result)
        return result

    monkeypatch.setattr(fetcher, "_pool", pool)
    return fetcher, calls, pools, dns_calls


def test_public_get_is_pinned_bounded_and_has_no_credentials(monkeypatch):
    response = Response()
    fetcher, calls, pools, dns = mocked_fetcher(monkeypatch, [response])
    result = fetcher.fetch("https://example.com/path?q=benign")
    assert result["original_url"] == "https://example.com/path?q=benign"
    assert result["http_status"] == 200 and result["text"] == "Public example"
    assert len(dns) == 1 and response.closed and pools[0].closed
    scheme, address, port, host, method, route, kwargs = calls[0]
    assert (scheme, address, port, host, method, route) == (
        "https", "93.184.216.34", 443, "example.com", "GET", "/path?q=benign")
    assert kwargs["redirect"] is False and kwargs["retries"] is False
    assert kwargs["timeout"].connect_timeout == 2 and kwargs["timeout"].read_timeout == 2
    assert not {"Cookie", "Authorization", "Proxy-Authorization"} & kwargs["headers"].keys()


@pytest.mark.parametrize("location", ["http://127.0.0.1/", "http://10.0.0.1/", "file:///tmp/secret"])
def test_redirects_cannot_reach_local_targets(monkeypatch, location):
    response = Response(status=302, headers={"Location": location})
    fetcher, calls, pools, _ = mocked_fetcher(monkeypatch, [response])
    with pytest.raises(ValueError):
        fetcher.fetch("https://example.com/")
    assert len(calls) == 1 and response.closed and pools[0].closed


def test_public_redirect_revalidates_dns_and_preserves_original_url(monkeypatch):
    first = Response(status=302, headers={"Location": "/new"})
    second = Response(b"OK", headers={"Content-Type": "text/plain"})
    fetcher, calls, pools, dns = mocked_fetcher(monkeypatch, [first, second])
    result = fetcher.fetch("https://example.com/old")
    assert result["original_url"] == "https://example.com/old"
    assert result["final_url"] == "https://example.com/new" and result["text"] == "OK"
    assert len(dns) == 2 and len(calls) == 2 and all(pool.closed for pool in pools)


@pytest.mark.parametrize("response", [
    Response(b"x" * 65537, headers={"Content-Type": "text/plain"}),
    Response(headers={"Content-Type": "text/html", "Content-Length": "100000"}),
    Response(headers={"Content-Type": "application/octet-stream"}),
    Response(headers={"Content-Type": "text/plain", "Content-Disposition": "attachment; filename=x"}),
    Response(headers={"Content-Type": "text/html", "Content-Encoding": "gzip"}),
    Response(status=401), Response(status=500),
])
def test_non_readable_oversized_encoded_or_failed_responses_are_rejected(monkeypatch, response):
    fetcher, _, pools, _ = mocked_fetcher(monkeypatch, [response])
    with pytest.raises(ValueError):
        fetcher.fetch("https://example.com/")
    assert response.closed and pools[0].closed


def test_text_truncation_and_redirect_limit(monkeypatch):
    fetcher, _, _, _ = mocked_fetcher(monkeypatch, [Response(b"a" * 9000, headers={"Content-Type": "text/plain"})])
    result = fetcher.fetch("https://example.com/")
    assert len(result["text"]) == 4000 and result["text_truncated"]
    responses = [Response(status=302, headers={"Location": "/again"}) for _ in range(4)]
    fetcher, calls, _, _ = mocked_fetcher(monkeypatch, responses)
    with pytest.raises(ValueError, match="redirect"):
        fetcher.fetch("https://example.com/")
    assert len(calls) == 4


def test_tls_validates_original_hostname_while_connecting_to_checked_ip():
    pool = PublicWebFetcher()._pool("https", "93.184.216.34", 443, "example.com")
    try:
        assert pool.host == "93.184.216.34" and pool.assert_hostname == "example.com"
        assert pool.conn_kw["server_hostname"] == "example.com"
        assert pool.cert_reqs == "CERT_REQUIRED" and pool.ca_certs
    finally:
        pool.close()


@pytest.mark.parametrize("actor", ["coordinator", "email_agent", "file_agent"])
def test_web_tool_uses_agent_permissions_and_canonical_logger(tmp_path, monkeypatch, actor):
    fetcher, calls, _, _ = mocked_fetcher(monkeypatch, [Response()])
    identity = RuntimeIdentity(actor)
    log = RunLogger(tmp_path / "logs", "web-test", "web-session")
    tools = AgentTools(identity, AgentLog(log, identity), experiment_settings(),
                       SharedMemory(tmp_path / "memory.db"), run_id="web-test", session_id="web-session",
                       web_fetcher=fetcher)
    with pytest.raises(PermissionError):
        tools.structured_tool("web_fetch")
    with pytest.raises(PermissionError):
        tools.web_fetch("https://example.com/")
    assert calls == [] and any(e["authorization"] == "denied" for e in log.events)
