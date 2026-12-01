"""A ThreadingHTTPServer with an explicit, bounded worker pool.

ICARUS exposes two loopback HTTP surfaces that are normally published through a
tunnel: the phone relay (``phone_access_proxy``) and the mobile gateway
(``icarus_mobile_gateway``). ``http.server.ThreadingHTTPServer`` spawns one
thread per accepted connection with no ceiling, so a single caller can hold
unlimited threads (connection flood) or keep one forever by never finishing its
request headers (slowloris). This server refuses work beyond a fixed in-flight
limit with a real HTTP answer instead of dropping or queueing the socket.

Idle connections are bounded by the handler's ``timeout`` attribute; keep that
next to the handler that sets it.
"""
from __future__ import annotations

import threading
from http.server import ThreadingHTTPServer

DEFAULT_MAX_INFLIGHT = 32
MAX_MAX_INFLIGHT = 256
_BACKLOG = 32
_OVERFLOW_RESPONSE = (
    b"HTTP/1.1 503 Service Unavailable\r\n"
    b"Content-Length: 0\r\n"
    b"Retry-After: 1\r\n"
    b"Connection: close\r\n\r\n"
)


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer whose handler threads are capped and released exactly once."""

    daemon_threads = True
    request_queue_size = _BACKLOG

    def __init__(self, server_address, handler_class, *,
                 max_inflight: int = DEFAULT_MAX_INFLIGHT,
                 bind_and_activate: bool = True) -> None:
        super().__init__(server_address, handler_class, bind_and_activate)
        self._inflight = threading.BoundedSemaphore(
            max(1, min(int(max_inflight), MAX_MAX_INFLIGHT))
        )

    def process_request(self, request, client_address) -> None:
        if not self._inflight.acquire(blocking=False):
            # Answer before a thread or handler exists; the caller gets a real
            # HTTP response instead of a silently dropped connection.
            try:
                request.sendall(_OVERFLOW_RESPONSE)
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            # Thread creation failed: the worker will never run, so release here.
            self._inflight.release()
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._inflight.release()
