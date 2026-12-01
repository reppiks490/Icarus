"""Fail-closed guards for the two local HTTP ingress paths and push egress.

The phone relay is published through a tunnel and the mobile gateway is normally
published beside it, so neither may let one caller hold unbounded handler threads
or keep a thread forever by never finishing its request headers. The Expo push
client carries a bearer credential and must not hand it to an ambient proxy or a
redirect target. Each test below fails on the pre-hardening behaviour.
"""
from __future__ import annotations

import json
import socket
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import icarus_mobile_gateway.push as push_module
from icarus_engine.phone_access_proxy import PhoneRelayServer, create_handler
from icarus_mobile_gateway.push import ExpoPushClient, validate_push_token
from icarus_mobile_gateway.server import make_server

_PUSH_TOKEN = "ExpoPushToken[abcDEF_123456789]"


class _StubHandler(BaseHTTPRequestHandler):
    """Minimal upstream that answers every forwarded request with 200."""

    protocol_version = "HTTP/1.1"

    def _answer(self) -> None:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length:
            self.rfile.read(length)
        if self.path == "/_internal/access/validate":
            payload = b"{}"
        else:
            payload = (self.server.label + ":" + self.path).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = _answer
    do_POST = _answer
    do_PUT = _answer
    do_PATCH = _answer
    do_DELETE = _answer

    def log_message(self, *_args):
        pass


def _serve(handler_class, label: str | None = None) -> tuple[ThreadingHTTPServer, threading.Thread]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_class)
    if label is not None:
        server.label = label
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _stop(server: ThreadingHTTPServer, thread: threading.Thread) -> None:
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)


def _recv_until_headers(sock: socket.socket, limit: int = 8192) -> bytes:
    raw = b""
    while b"\r\n\r\n" not in raw and len(raw) < limit:
        chunk = sock.recv(4096)
        if not chunk:
            break
        raw += chunk
    return raw


@pytest.fixture
def relay_factory():
    created: list[tuple[ThreadingHTTPServer, threading.Thread]] = []

    def start(*, request_timeout: float = 0.25, max_inflight: int = 32) -> int:
        ports = {}
        for label in ("engine", "gateway"):
            server, thread = _serve(_StubHandler, label)
            created.append((server, thread))
            ports[label] = server.server_address[1]
        relay = PhoneRelayServer(
            ("127.0.0.1", 0),
            create_handler(engine_port=ports["engine"], gateway_port=ports["gateway"],
                           request_timeout=request_timeout),
            max_inflight=max_inflight,
        )
        thread = threading.Thread(target=relay.serve_forever, daemon=True)
        thread.start()
        created.append((relay, thread))
        return relay.server_address[1]

    try:
        yield start
    finally:
        for server, thread in reversed(created):
            _stop(server, thread)


def test_phone_relay_closes_an_idle_connection(relay_factory):
    port = relay_factory(request_timeout=0.25)
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.settimeout(5)
    started = time.monotonic()
    try:
        assert sock.recv(1024) == b""
    finally:
        sock.close()
    assert time.monotonic() - started < 3, "idle relay connection was not closed"


def test_phone_relay_idle_close_is_not_reported_as_a_server_traceback(relay_factory, capfd):
    # The timeout error is logged before any request line is parsed, so the
    # relay's log helper must not dereference a missing command/path.
    port = relay_factory(request_timeout=0.2)
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.settimeout(5)
    try:
        assert sock.recv(1024) == b""
    finally:
        sock.close()
    time.sleep(0.2)
    _out, err = capfd.readouterr()
    assert "Traceback" not in err
    assert "AttributeError" not in err


def test_phone_relay_refuses_work_beyond_its_inflight_limit(relay_factory):
    port = relay_factory(request_timeout=10.0, max_inflight=1)
    holder = socket.create_connection(("127.0.0.1", port), timeout=5)
    try:
        # Announce the request line but never finish the header block, so the one
        # available handler thread stays occupied.
        holder.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n")
        time.sleep(0.3)
        overflow = socket.create_connection(("127.0.0.1", port), timeout=5)
        overflow.settimeout(5)
        try:
            assert _recv_until_headers(overflow).startswith(b"HTTP/1.1 503")
        finally:
            overflow.close()
    finally:
        holder.close()

    time.sleep(0.2)
    probe = socket.create_connection(("127.0.0.1", port), timeout=5)
    probe.settimeout(5)
    try:
        probe.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        assert _recv_until_headers(probe).startswith(b"HTTP/1.1 200")
    finally:
        probe.close()


class _FakeUpstream:
    def health(self):
        return {"ok": True}

    def snapshot(self):
        return {"cursor": "stable", "generated_at": time.time(),
                "status": {"assets": []}, "audit": {"status": "green"}, "briefing": {}}


@pytest.fixture
def gateway_factory(tmp_path):
    created: list[tuple[ThreadingHTTPServer, threading.Thread]] = []

    def start(*, request_timeout: float = 0.25, max_inflight: int = 1) -> int:
        server = make_server(
            "127.0.0.1",
            0,
            data_dir=tmp_path / f"gw{len(created)}",
            pairing_secret="correct-horse-battery-staple",
            upstream=_FakeUpstream(),
            start_background=False,
            request_timeout=request_timeout,
            max_inflight=max_inflight,
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        created.append((server, thread))
        return server.server_address[1]

    try:
        yield start
    finally:
        for server, thread in reversed(created):
            _stop(server, thread)


def test_mobile_gateway_closes_an_idle_connection(gateway_factory):
    port = gateway_factory(request_timeout=0.25)
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.settimeout(5)
    started = time.monotonic()
    try:
        assert sock.recv(1024) == b""
    finally:
        sock.close()
    assert time.monotonic() - started < 3, "idle gateway connection was not closed"


def test_mobile_gateway_refuses_work_beyond_its_inflight_limit(gateway_factory):
    port = gateway_factory(request_timeout=10.0, max_inflight=1)
    holder = socket.create_connection(("127.0.0.1", port), timeout=5)
    try:
        holder.sendall(b"GET /healthz HTTP/1.1\r\nHost: 127.0.0.1\r\n")
        time.sleep(0.3)
        overflow = socket.create_connection(("127.0.0.1", port), timeout=5)
        overflow.settimeout(5)
        try:
            assert _recv_until_headers(overflow).startswith(b"HTTP/1.1 503")
        finally:
            overflow.close()
    finally:
        holder.close()

    time.sleep(0.2)
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=5) as response:
        assert response.status == 200
        assert json.loads(response.read())["execution_mutations"] is False


class _PushSink(BaseHTTPRequestHandler):
    hits: list[dict] = []

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length:
            self.rfile.read(length)
        _PushSink.hits.append({
            "path": self.path,
            "authorization": self.headers.get("Authorization"),
        })
        payload = b'{"ok":true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):  # noqa: N802
        _PushSink.hits.append({"path": self.path, "authorization": self.headers.get("Authorization")})
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_args):
        pass


@pytest.fixture
def push_endpoint():
    _PushSink.hits = []
    servers: list[tuple[ThreadingHTTPServer, threading.Thread]] = []
    try:
        endpoint, endpoint_thread = _serve(_PushSink)
        sink, sink_thread = _serve(_PushSink)
        servers = [(endpoint, endpoint_thread), (sink, sink_thread)]
        yield {"endpoint": endpoint, "sink": sink}
    finally:
        for server, thread in reversed(servers):
            _stop(server, thread)


def test_push_send_does_not_follow_redirects(monkeypatch, push_endpoint):
    sink_origin = f"http://127.0.0.1:{push_endpoint['sink'].server_port}/capture"

    class _Redirect(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length:
                self.rfile.read(length)
            self.send_response(302)
            self.send_header("Location", sink_origin)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_args):
            pass

    redirect, redirect_thread = _serve(_Redirect)
    try:
        monkeypatch.setattr(
            push_module, "EXPO_PUSH_URL",
            f"http://127.0.0.1:{redirect.server_port}/send",
        )
        result = ExpoPushClient(access_token="push-secret").send(
            [_PUSH_TOKEN], title="ICARUS", body="alert"
        )
        assert result["ok"] is False
        assert _PushSink.hits == []
    finally:
        _stop(redirect, redirect_thread)


def test_push_send_bypasses_ambient_http_proxies(monkeypatch, push_endpoint):
    proxy_hits: list[str] = []

    class _Proxy(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            proxy_hits.append(self.path)
            self.send_error(502)

        def do_CONNECT(self):  # noqa: N802
            proxy_hits.append(self.path)
            self.send_error(502)

        def do_GET(self):  # noqa: N802
            proxy_hits.append(self.path)
            self.send_error(502)

        def log_message(self, *_args):
            pass

    proxy, proxy_thread = _serve(_Proxy)
    try:
        for key in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
            monkeypatch.setenv(key, f"http://127.0.0.1:{proxy.server_port}")
        for key in ("no_proxy", "NO_PROXY"):
            monkeypatch.setenv(key, "")
        monkeypatch.setattr(
            push_module, "EXPO_PUSH_URL",
            f"http://127.0.0.1:{push_endpoint['endpoint'].server_port}/send",
        )
        result = ExpoPushClient(access_token="push-secret").send(
            [_PUSH_TOKEN], title="ICARUS", body="alert"
        )
        assert result["ok"] is True
        assert proxy_hits == []
        assert _PushSink.hits and _PushSink.hits[0]["path"] == "/send"
        assert _PushSink.hits[0]["authorization"] == "Bearer push-secret"
    finally:
        _stop(proxy, proxy_thread)


def test_push_token_validation_stays_closed():
    assert validate_push_token(_PUSH_TOKEN) == _PUSH_TOKEN
    for bad in ("", "ExpoPushToken[]", "https://example.com", "ExpoPushToken[short]x"):
        with pytest.raises(ValueError):
            validate_push_token(bad)
