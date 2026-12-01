"""Fail-closed egress for the Expo push client.

The push client carries a bearer credential, so it must not hand that credential
to an ambient proxy or a redirect target. The engine client in
``icarus_mobile_gateway/proxy.py`` already refuses both for the admin token; these
regressions keep the push path equivalent. Both tests fail on the pre-hardening
behaviour (the redirect target received ``Authorization: Bearer <token>``).
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import icarus_mobile_gateway.push as push_module
from icarus_mobile_gateway.push import ExpoPushClient

_PUSH_TOKEN = "ExpoPushToken[abcDEF_123456789]"


class _Sink(BaseHTTPRequestHandler):
    hits: list[dict] = []

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length:
            self.rfile.read(length)
        _Sink.hits.append({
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
        _Sink.hits.append({"path": self.path, "authorization": self.headers.get("Authorization")})
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_args):
        pass


def _serve(handler_class) -> tuple[ThreadingHTTPServer, threading.Thread]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_class)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _stop(server: ThreadingHTTPServer, thread: threading.Thread) -> None:
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)


@pytest.fixture
def push_endpoint():
    _Sink.hits = []
    servers: list[tuple[ThreadingHTTPServer, threading.Thread]] = []
    try:
        endpoint, endpoint_thread = _serve(_Sink)
        sink, sink_thread = _serve(_Sink)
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
        assert _Sink.hits == []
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
        assert _Sink.hits and _Sink.hits[0]["path"] == "/send"
        assert _Sink.hits[0]["authorization"] == "Bearer push-secret"
    finally:
        _stop(proxy, proxy_thread)
