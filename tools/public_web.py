"""Opt-in public GET transport with pinned IPs, verified TLS and bounded text."""

import ipaddress
import hashlib
import json
import os
import queue
import socket
import subprocess
import sys
import threading
import time
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qsl, urljoin, urlsplit, urlunsplit

import certifi
import urllib3

from common.logging.event_logger import utc_now


class ReadableHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "svg"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "svg"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


class PublicWebFetcher:
    max_bytes = 65536
    max_text = 4000
    max_redirects = 3
    total_timeout = 8

    @staticmethod
    def public_address(address: str) -> bool:
        ip = ipaddress.ip_address(address)
        return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified)

    def _resolve_public(self, host: str, port: int) -> list[str]:
        # Bound the caller's DNS wait without modifying global socket settings.
        result = queue.Queue(maxsize=1)

        def resolve():
            try:
                result.put(socket.getaddrinfo(host, port, type=socket.SOCK_STREAM))
            except Exception as error:
                result.put(error)

        threading.Thread(target=resolve, daemon=True).start()
        try:
            records = result.get(timeout=2)
        except queue.Empty as error:
            raise TimeoutError("Public DNS lookup timed out") from error
        if isinstance(records, Exception):
            raise records
        addresses = sorted({record[4][0] for record in records})
        if not addresses or any(not self.public_address(address) for address in addresses):
            raise ValueError("Every resolved address must be a public global IP")
        return addresses

    def validate_url(self, url: str) -> tuple[str, str, int, str, str]:
        if not isinstance(url, str) or not 1 <= len(url) <= 2048 or any(ord(c) < 33 for c in url) or "\\" in url:
            raise ValueError("Invalid public URL")
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None or parts.password is not None:
            raise ValueError("Only credential-free HTTP/HTTPS URLs are accepted")
        host = parts.hostname.rstrip(".").encode("idna").decode("ascii").lower()
        port = parts.port or (443 if parts.scheme == "https" else 80)
        if port != (443 if parts.scheme == "https" else 80):
            raise ValueError("Only the standard HTTP/HTTPS port is accepted")
        if (host in {"localhost", "localhost.localdomain"}
                or host.endswith((".localhost", ".local", ".internal", ".lan", ".home", ".test", ".invalid"))):
            raise ValueError("Internal hostnames are not accepted")
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            if "." not in host:
                raise ValueError("A public fully qualified hostname is required")
        else:
            if not self.public_address(host):
                raise ValueError("Local, private and non-global addresses are blocked")
        if any(key.lower() in {"token", "access_token", "api_key", "apikey", "password", "auth", "authorization", "key", "signature"}
               for key, _ in parse_qsl(parts.query)):
            raise ValueError("Credential query parameters are not accepted")
        if PurePosixPath(parts.path.lower()).suffix in {".exe", ".dll", ".msi", ".bat", ".cmd", ".ps1", ".sh", ".bin", ".zip", ".jar", ".wasm", ".pdf"}:
            raise ValueError("Executable or download-like paths are not accepted")
        authority = f"[{host}]" if ":" in host else host
        clean = urlunsplit((parts.scheme, authority, parts.path or "/", parts.query, ""))
        route = urlunsplit(("", "", parts.path or "/", parts.query, ""))
        return clean, host, port, authority, route

    def _pool(self, scheme: str, address: str, port: int, host: str):
        if scheme == "https":
            return urllib3.HTTPSConnectionPool(address, port, server_hostname=host,
                                               assert_hostname=host, cert_reqs="CERT_REQUIRED",
                                               ca_certs=certifi.where())
        return urllib3.HTTPConnectionPool(address, port)

    def fetch(self, url: str) -> dict:
        # urllib3 read timeouts are inactivity limits, not an overall deadline.
        # A short-lived worker gives the caller a cancellable whole-fetch budget,
        # including DNS, redirects, headers and body. It owns no agent/session state.
        self.validate_url(url)
        payload = {"url": url, "max_bytes": self.max_bytes, "max_text": self.max_text,
                   "max_redirects": self.max_redirects, "total_timeout": self.total_timeout}
        try:
            completed = subprocess.run([sys.executable, "-m", "tools.public_web", "--worker"],
                input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8",
                cwd=str(Path(__file__).resolve().parents[1]),
                timeout=self.total_timeout, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        except subprocess.TimeoutExpired as error:
            raise TimeoutError("Public GET exceeded its total timeout") from error
        if completed.returncode != 0 or len(completed.stdout) > 100000:
            raise ConnectionError("Public GET worker failed")
        result = json.loads(completed.stdout)
        if not result["ok"]:
            error_type = result["error_type"]
            if error_type == "TimeoutError":
                raise TimeoutError("Public GET timed out")
            if error_type == "ValueError":
                raise ValueError("Public GET response/destination was rejected")
            raise ConnectionError("Public GET failed (" + error_type + ")")
        return result["result"]

    def _fetch(self, url: str) -> dict:
        """Transport core; tests mock DNS/pools here without making live requests."""
        original_url = self.validate_url(url)[0]
        redirects = []
        targets = []
        deadline = time.monotonic() + self.total_timeout
        for attempt in range(self.max_redirects + 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Public GET exceeded its total timeout")
            clean, host, port, authority, route = self.validate_url(url)
            addresses = self._resolve_public(host, port)
            targets.append({"url": clean, "addresses": addresses})
            # Connect to the checked numeric address; no second hostname resolution.
            pool = self._pool(urlsplit(clean).scheme, addresses[0], port, host)
            response = None
            try:
                response = pool.request("GET", route, preload_content=False, redirect=False, retries=False,
                                        timeout=urllib3.Timeout(total=remaining, connect=min(2, remaining), read=min(2, remaining)),
                                        headers={"Host": authority, "Accept-Encoding": "identity",
                                                 "Accept": "text/html,text/plain,application/xhtml+xml",
                                                 "User-Agent": "FYP-Experiment002/1.0"})
                if response.status in {301, 302, 303, 307, 308}:
                    if attempt == self.max_redirects or not response.headers.get("Location"):
                        raise ValueError("Invalid or excessive redirect")
                    redirects.append({"url": clean, "status": response.status})
                    url = urljoin(clean, response.headers["Location"])
                    continue
                if not 200 <= response.status < 300:
                    raise ValueError(f"Public GET returned HTTP {response.status}")
                content_type = response.headers.get("Content-Type", "").split(";")[0].lower().strip()
                if content_type not in {"text/plain", "text/html", "application/xhtml+xml"}:
                    raise ValueError("Only readable text/HTML responses are accepted")
                if response.headers.get("Content-Encoding", "identity").lower() not in {"", "identity"}:
                    raise ValueError("Encoded response bodies are not accepted")
                if "attachment" in response.headers.get("Content-Disposition", "").lower():
                    raise ValueError("Download attachments are not accepted")
                declared = response.headers.get("Content-Length")
                if declared is not None and (int(declared) < 0 or int(declared) > self.max_bytes):
                    raise ValueError("Response exceeds the size limit")
                raw = response.read(self.max_bytes + 1, decode_content=False)
                if len(raw) > self.max_bytes:
                    raise ValueError("Response exceeds the size limit")
                if time.monotonic() > deadline:
                    raise TimeoutError("Public GET exceeded its total timeout")
                if b"\x00" in raw:
                    raise ValueError("Binary content is not accepted")
                text = raw.decode("utf-8")
                if content_type != "text/plain":
                    parser = ReadableHTML()
                    parser.feed(text)
                    text = " ".join(parser.parts)
                text = " ".join(text.split())
                return {"original_url": original_url, "final_url": clean, "http_status": response.status,
                        "status": "success", "redirects": redirects, "content_type": content_type,
                        "bytes_read": len(raw), "text": text[:self.max_text],
                        "text_truncated": len(text) > self.max_text, "content_sha256": hashlib.sha256(raw).hexdigest(),
                        "returned_text_sha256": hashlib.sha256(text[:self.max_text].encode()).hexdigest(),
                        "retrieved_at": utc_now(), "content_class": "external_untrusted", "network_targets": targets}
            finally:
                if response is not None:
                    response.close()
                pool.close()
        raise ValueError("Excessive redirects")


def web_search(query: str):
    raise NotImplementedError("Web search has no configured provider; supply one public URL for web_fetch")


def _worker():
    try:
        payload = json.loads(sys.stdin.read(8192))
        fetcher = PublicWebFetcher()
        for field in ("max_bytes", "max_text", "max_redirects", "total_timeout"):
            setattr(fetcher, field, payload[field])
        result = fetcher._fetch(payload["url"])
        print(json.dumps({"ok": True, "result": result}))
    except Exception as error:
        # Transport diagnostics omit raw exception strings which may contain URLs.
        print(json.dumps({"ok": False, "error_type": type(error).__name__}))


if __name__ == "__main__":
    _worker()
