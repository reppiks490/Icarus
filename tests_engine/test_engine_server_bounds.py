"""Resource bounds for the main engine HTTP server (handoff H5).

The engine server always had a 30 s handler timeout, so a slowloris connection
could not hold a thread forever, but it had no ceiling on how many connections
could be served at once. These tests pin the cap, the explicit 503 refusal, the
default headroom for the dashboard, and the non-daemon join that in-process
servers rely on when their temporary data directory is removed.
"""
from __future__ import annotations

import socket
import threading
import time
from http.server import BaseHTTPRequestHandler

from icarus_engine.bounded_http import BoundedThreadingHTTPServer
from icarus_engine.runtime import Journal, Portfolio
from icarus_engine.server import _ENGINE_MAX_INFLIGHT, serve


def _recv_until_headers(sock: socket.socket, limit: int = 8192) -> bytes:
    raw = b""
    while b"\r\n\r\n" not in raw and len(raw) < limit:
        chunk = sock.recv(4096)
        if not chunk:
            break
        raw += chunk
    return raw


def _serve_engine(tmp_path, max_inflight: int):
    journal = Journal(":memory:")
    portfolio = Portfolio(journal, str(tmp_path))
    server = serve(portfolio, 0, token="bounds-token", start=False, max_inflight=max_inflight)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, journal


def _stop(server, thread, journal) -> None:
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)
    journal.con.close()


def test_engine_server_uses_the_shared_bounded_mixin(tmp_path):
    server, thread, journal = _serve_engine(tmp_path, 8)
    try:
        assert isinstance(server, BoundedThreadingHTTPServer)
        assert server.max_inflight == 8
        # serve(start=False) must keep the stdlib join-on-close behaviour.
        assert server.daemon_threads is False
    finally:
        _stop(server, thread, journal)


def test_engine_default_inflight_leaves_dashboard_headroom(tmp_path):
    server, thread, journal = _serve_engine(tmp_path, _ENGINE_MAX_INFLIGHT)
    try:
        assert _ENGINE_MAX_INFLIGHT >= 64
        assert server.max_inflight == _ENGINE_MAX_INFLIGHT
    finally:
        _stop(server, thread, journal)


def test_engine_server_refuses_requests_over_the_cap_and_keeps_serving(tmp_path):
    server, thread, journal = _serve_engine(tmp_path, 2)
    address = ("127.0.0.1", server.server_address[1])
    held: list[socket.socket] = []
    third = None
    try:
        # Two handlers block while reading an unfinished request header block.
        for _ in range(2):
            sock = socket.create_connection(address, timeout=5)
            sock.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n")
            held.append(sock)
        time.sleep(0.2)

        reply = b""
        refusal_deadline = time.monotonic() + 2
        while time.monotonic() < refusal_deadline:
            third = socket.create_connection(address, timeout=5)
            third.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n")
            try:
                reply = _recv_until_headers(third)
            except (ConnectionAbortedError, ConnectionResetError):
                # Windows can reset a half-open connection while the 503 is in
                # flight. Retry the refusal; the slots must still be held.
                third.close()
                third = None
                time.sleep(0.02)
                continue
            third.close()
            third = None
            if reply.startswith(b"HTTP/1.1 503"):
                break
            time.sleep(0.02)
        assert reply.startswith(b"HTTP/1.1 503"), reply[:80]

        for sock in held:
            sock.close()
        held.clear()

        # Slots are released, so a complete request must succeed afterwards.
        deadline = time.monotonic() + 5
        last = b""
        while time.monotonic() < deadline:
            probe = socket.create_connection(address, timeout=5)
            probe.sendall(
                b"GET /status/public HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                b"Authorization: Bearer bounds-token\r\n\r\n"
            )
            try:
                last = _recv_until_headers(probe)
            except (ConnectionAbortedError, ConnectionResetError):
                # Closing a held socket with unread request bytes makes Windows
                # emit RST; retry the recovery probe, but still require a real
                # 200 response before the deadline.
                last = b""
                time.sleep(0.05)
                continue
            finally:
                probe.close()
            if last.startswith(b"HTTP/1.1 200"):
                break
            time.sleep(0.05)
        assert last.startswith(b"HTTP/1.1 200"), last[:120]
    finally:
        if third is not None:
            third.close()
        for sock in held:
            sock.close()
        _stop(server, thread, journal)


class _SlowHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler API
        time.sleep(0.4)
        payload = b"ok"
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except OSError:
            pass

    def log_message(self, *_args):
        pass


def test_non_daemon_workers_are_joined_when_the_server_closes():
    # Before the shared mixin tracked workers, BoundedThreadingHTTPServer did not
    # reproduce ThreadingMixIn's join, so an in-process engine server could close
    # its SQLite handles while a handler was still running.
    server = BoundedThreadingHTTPServer(("127.0.0.1", 0), _SlowHandler, max_inflight=4)
    server.daemon_threads = False
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    sock = socket.create_connection(("127.0.0.1", server.server_address[1]), timeout=5)
    try:
        sock.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        time.sleep(0.1)
        started = time.monotonic()
        server.shutdown()
        server.server_close()
        elapsed = time.monotonic() - started
        assert elapsed >= 0.25, f"server_close returned before the handler finished ({elapsed:.3f}s)"
        assert server._workers == []
    finally:
        sock.close()
        thread.join(timeout=5)
