"""A ThreadingHTTPServer with an explicit, bounded worker pool.

ICARUS exposes three loopback HTTP surfaces a tunnel can expose: the phone relay
(``phone_access_proxy``), the mobile gateway (``icarus_mobile_gateway``) and the
main engine server (``server.ResearchHTTPServer``). The old tunnel flow is
retired in ``docs/PHONE_ACCESS.md``, but the listeners remain startable and
reachable by any local process. ``ThreadingHTTPServer`` spawns one thread per
accepted connection with no ceiling, so a single caller can hold unlimited
threads (connection flood) or keep one forever by never finishing its request
headers (slowloris). This server refuses work beyond a fixed in-flight limit
with a real HTTP answer instead of dropping or queueing the socket.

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
        self.max_inflight = max(1, min(int(max_inflight), MAX_MAX_INFLIGHT))
        self._inflight = threading.BoundedSemaphore(self.max_inflight)
        # Worker threads are tracked only when they are non-daemon, so
        # server_close can wait for them exactly like ThreadingMixIn does.
        self._workers: list[threading.Thread] = []
        self._workers_lock = threading.Lock()

    def process_request(self, request, client_address) -> None:
        if not self._inflight.acquire(blocking=False):
            self._refuse(request)
            return
        try:
            worker = threading.Thread(
                target=self.process_request_thread,
                args=(request, client_address),
                daemon=self.daemon_threads,
            )
            worker.start()
            if not worker.daemon:
                with self._workers_lock:
                    self._workers.append(worker)
        except (RuntimeError, OSError):
            # No worker was created (thread exhaustion): release the slot and
            # still answer with 503, so the caller sees backpressure rather than
            # an empty connection and the accept loop survives.
            self._inflight.release()
            self._refuse(request)

    def _refuse(self, request) -> None:
        """Answer 503 before a handler exists, then close the socket.

        Windows sends RST when a socket is closed with unread inbound bytes,
        and an RST can discard the queued 503 before the client reads it. Drain
        only bytes already buffered, without waiting for a slowloris client, so
        the close is graceful and the refusal stays deliverable.
        """
        try:
            request.sendall(_OVERFLOW_RESPONSE)
            if hasattr(request, "setblocking") and hasattr(request, "recv"):
                request.setblocking(False)
                drained = 0
                while drained < 65536:
                    try:
                        chunk = request.recv(4096)
                    except OSError:
                        break
                    if not chunk:
                        break
                    drained += len(chunk)
        except (OSError, AttributeError):
            pass
        self.shutdown_request(request)

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._inflight.release()

    def server_close(self) -> None:
        try:
            super().server_close()
        finally:
            with self._workers_lock:
                workers, self._workers = self._workers, []
            for worker in workers:
                worker.join()
