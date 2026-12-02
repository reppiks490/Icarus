"""Adversarial request-boundary tests for the loopback phone relay.

A tunnel can expose ``phone_access_proxy`` to arbitrary clients, so the relay
must not forward a request whose framing, identity or target it could interpret
differently from the engine. The pre-hardening relay forwarded the raw request
target, silently used the first of duplicate ``Content-Length`` values, dropped
``Transfer-Encoding``, and validated one ``Authorization`` value while
forwarding the last one. Every test here fails on that code.
"""
from __future__ import annotations

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from icarus_engine.phone_access_proxy import PhoneRelayServer, create_handler

PHONE_ORIGIN = "https://icarus-command-center-mobile.cloudyrook1.chatgpt.site"


class _RecordingUpstream(BaseHTTPRequestHandler):
    """Records the request the relay actually forwarded and answers 200."""

    protocol_version = "HTTP/1.1"

    def _record(self) -> None:
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = self.rfile.read(length) if length else b""
        self.server.records.append({
            "requestline": self.requestline,
            "path": self.path,
            "headers": list(self.headers.items()),
            "body": body,
        })
        payload = b"ok"
        try:
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except OSError:
            pass

    do_GET = _record
    do_POST = _record
    do_PUT = _record
    do_PATCH = _record
    do_DELETE = _record

    def log_message(self, *_args):
        pass


class _Relay:
    def __init__(self) -> None:
        self.upstream = ThreadingHTTPServer(("127.0.0.1", 0), _RecordingUpstream)
        self.upstream.records = []
        self.upstream_thread = threading.Thread(target=self.upstream.serve_forever, daemon=True)
        self.upstream_thread.start()
        self.server = PhoneRelayServer(
            ("127.0.0.1", 0),
            create_handler(
                engine_port=self.upstream.server_address[1],
                gateway_port=self.upstream.server_address[1],
            ),
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def port(self) -> int:
        return self.server.server_address[1]

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.upstream.shutdown()
        self.upstream.server_close()
        self.upstream_thread.join(timeout=3)


@pytest.fixture
def relay():
    instance = _Relay()
    try:
        yield instance
    finally:
        instance.close()


def _raw(port: int, request: bytes) -> tuple[int, bytes]:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    try:
        sock.sendall(request)
        raw = b""
        while b"\r\n\r\n" not in raw and len(raw) < 16384:
            chunk = sock.recv(4096)
            if not chunk:
                break
            raw += chunk
    finally:
        sock.close()
    status_line, _, remainder = raw.partition(b"\r\n")
    status = int(status_line.split(b" ")[1]) if b" " in status_line else 0
    return status, remainder


def _request(method: str, path: str, *, host: str = "127.0.0.1", headers=()) -> bytes:
    lines = [f"{method} {path} HTTP/1.1", f"Host: {host}", "Connection: close"]
    lines.extend(headers)
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


def test_absolute_form_target_is_forwarded_as_origin_form(relay):
    status, _headers = _raw(
        relay.port,
        _request("GET", "http://evil.example/x?q=1&next=%2Fadmin"),
    )

    assert status == 200
    record = relay.upstream.records[-1]
    assert record["requestline"] == "GET /x?q=1&next=%2Fadmin HTTP/1.1"
    assert record["path"] == "/x?q=1&next=%2Fadmin"


def test_absolute_form_without_path_is_rejected(relay):
    status, _headers = _raw(relay.port, _request("GET", "http://evil.example"))

    assert status == 400
    assert relay.upstream.records == []


@pytest.mark.parametrize(
    "framing",
    [
        ("Content-Length: 5", "Content-Length: 9"),
        ("Content-Length: 5", "Transfer-Encoding: chunked"),
        ("Transfer-Encoding: chunked",),
        ("Transfer-Encoding: identity",),
    ],
)
def test_rejects_ambiguous_request_framing(relay, framing):
    raw = _request("POST", "/", headers=framing) + b"HELLO"
    status, _headers = _raw(relay.port, raw)

    assert status == 400
    assert relay.upstream.records == []


def test_rejects_duplicate_authorization(relay):
    status, _headers = _raw(
        relay.port,
        _request(
            "GET", "/status/public",
            headers=("Authorization: Bearer first", "Authorization: Bearer second"),
        ),
    )

    assert status == 400
    assert relay.upstream.records == []


def test_rejects_duplicate_host(relay):
    status, _headers = _raw(
        relay.port,
        _request("GET", "/", headers=("Host: 127.0.0.1",)),
    )

    assert status == 400
    assert relay.upstream.records == []


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1:8791@evil.example",
        "127.0.0.1:00000",
        "127.0.0.1:99999",
        "127.0.0.1:8791 extra",
        "[::2]",
        "127.0.0.1.evil",
    ],
)
def test_rejects_non_loopback_host_variants(relay, host):
    status, _headers = _raw(relay.port, _request("GET", "/", host=host))

    assert status == 400
    assert relay.upstream.records == []


def test_accepts_bracketed_ipv6_loopback_host(relay):
    status, _headers = _raw(relay.port, _request("GET", "/", host="[::1]:8790"))

    assert status == 200
    assert relay.upstream.records[-1]["path"] == "/"


@pytest.mark.parametrize(
    "path",
    [
        "/status/public/../admin/secret",
        "/api/./state",
        "/status/public/%2e%2e/admin",
        "/status/public/.%2E/admin",
        "/api%2fstate",
        "/api%5cstate",
    ],
)
def test_rejects_ambiguous_paths(relay, path):
    status, _headers = _raw(relay.port, _request("GET", path))

    assert status == 400
    assert relay.upstream.records == []


def test_strips_forwarding_headers_from_the_forwarded_request(relay):
    status, _headers = _raw(
        relay.port,
        _request(
            "GET", "/",
            headers=(
                "Forwarded: for=203.0.113.9",
                "X-Forwarded-Proto: https",
                "X-Original-URL: /admin",
                "X-Rewrite-URL: /admin",
            ),
        ),
    )

    assert status == 200
    forwarded = {key.lower() for key, _value in relay.upstream.records[-1]["headers"]}
    assert not {"forwarded", "x-forwarded-proto", "x-original-url", "x-rewrite-url"} & forwarded


def test_preflight_still_rejects_foreign_origin(relay):
    status, _headers = _raw(
        relay.port,
        _request(
            "OPTIONS", "/command",
            headers=(
                "Origin: https://evil.example",
                "Access-Control-Request-Method: POST",
            ),
        ),
    )

    assert status == 403
    assert relay.upstream.records == []
