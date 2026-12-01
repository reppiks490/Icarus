"""Fail-closed guards for the two local HTTP ingress paths.

The phone relay and the mobile gateway are loopback listeners a tunnel can
expose, so neither may let one caller hold unbounded handler threads or keep a
thread forever by never finishing its request headers. A disconnect must stay a
normal client event rather than a server traceback. The idle, flood and abort
tests fail on the pre-hardening behaviour; the long-poll test only proves the cap
still serves a legitimate wait.
"""
from __future__ import annotations

import json
import socket
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from icarus_engine.phone_access_proxy import PhoneRelayServer, create_handler
from icarus_mobile_gateway.server import make_server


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
        self._write(200, payload)

    def _write(self, status: int, payload: bytes) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except OSError:
            pass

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


class _BrokenSocket:
    def write(self, _data):
        raise ConnectionResetError("peer reset")


def _unparsed_handler(**headers):
    handler_class = create_handler(engine_port=1, gateway_port=2)
    handler = handler_class.__new__(handler_class)
    handler.request_version = "HTTP/1.1"
    handler.requestline = "GET / HTTP/1.1"
    handler.command = "GET"
    handler.headers = dict(headers)
    handler._headers_buffer = []
    handler.close_connection = False
    handler.wfile = _BrokenSocket()
    return handler


def test_phone_relay_response_send_absorbs_a_client_abort():
    # A tunnel client can abort between the routed request and the answer. The
    # 502 path also runs inside an except block, so a raise here would escape as
    # an unhandled server error and be logged as a traceback. The sender must
    # absorb it exactly as the engine and gateway senders do.
    handler = _unparsed_handler()
    handler._respond(200, b"payload")
    assert handler.close_connection is True


def test_phone_relay_preflight_send_absorbs_a_client_abort():
    handler = _unparsed_handler(
        Host="127.0.0.1",
        Origin="https://icarus-command-center-mobile.cloudyrook1.chatgpt.site",
        **{"Access-Control-Request-Method": "GET"},
    )
    handler.command = "OPTIONS"
    handler._preflight()
    assert handler.close_connection is True


def test_phone_relay_answers_503_when_no_worker_thread_can_start(monkeypatch):
    # Thread exhaustion must still produce an explicit answer for the caller
    # instead of an empty connection, and must not kill the accept loop.
    server = PhoneRelayServer(("127.0.0.1", 0), create_handler(engine_port=1, gateway_port=2), max_inflight=2)
    try:
        import types

        import icarus_engine.bounded_http as bounded

        def _exhausted(*_args, **_kwargs):
            raise RuntimeError("can't start new thread")

        # Patch only the module reference, never the global threading module.
        monkeypatch.setattr(bounded, "threading", types.SimpleNamespace(Thread=_exhausted))
        request = _AcceptedSocket()
        server.process_request(request, ("127.0.0.1", 1))
        assert request.sent.startswith(b"HTTP/1.1 503")
        assert request.closed is True
        # The slot was released, so a normal request still gets through.
        assert server._inflight.acquire(blocking=False) is True
        server._inflight.release()
    finally:
        server.server_close()


class _AcceptedSocket:
    def __init__(self) -> None:
        self.sent = b""
        self.closed = False

    def sendall(self, data: bytes) -> None:
        self.sent += data

    def shutdown(self, _how) -> None:
        pass

    def close(self) -> None:
        self.closed = True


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


def _post_json(url: str, body: dict) -> tuple[int, dict]:
    raw = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        url, data=raw, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as ex:
        return ex.code, json.loads(ex.read())


def test_mobile_gateway_long_poll_still_works_with_the_cap_in_place(gateway_factory):
    # /v1/events legitimately holds one slot for its wait window; the cap and the
    # idle timeout must not turn a normal long-poll into a 503 or a dropped socket.
    port = gateway_factory(request_timeout=10.0, max_inflight=2)
    code, paired = _post_json(
        f"http://127.0.0.1:{port}/v1/pair",
        {"pairing_secret": "correct-horse-battery-staple", "device_name": "pytest"},
    )
    assert code == 201 and paired["session_token"]
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/events?cursor=starting&wait=1",
        headers={"Authorization": "Bearer " + paired["session_token"]},
    )
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            long_poll_status = response.status
    except urllib.error.HTTPError as ex:
        long_poll_status = ex.code
    assert long_poll_status == 204
    assert time.monotonic() - started >= 0.8, "long-poll returned before its wait window"
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=5) as health:
        assert health.status == 200
